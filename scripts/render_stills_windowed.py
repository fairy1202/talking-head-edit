#!/usr/bin/env python3
"""窗口化关键画面渲染（推荐的 --stills 快速实现）。

不再把整段成片跑进完整滤镜图（字幕多时图层可达上百个，整段渲染很慢），
而是为每个截图时间点只截取它附近的一个小窗口（默认 t-3s ~ t+1s）：
  * 只把该时刻真正生效的字幕、花字和联动画面效果放进这个窗口的滤镜图；
  * 在截取窗口里按原时间相位完成动效，再在窗口内单独抽取一帧；
  * 最后用原视频的真实时间点叠加所选配色包的章节进度条（132px 顶部安全区）。
开头钩子「钩子」（旧名「大头伸出」）必须在 0 秒开始且至少 5 秒，单独按原片从 0 秒渲染该段，
不在时间上裁剪钩子段。

用法与 render_preview.py --stills 类似：
    python3 scripts/render_stills_windowed.py \
        --plan plan.json --style-pack 海盐蓝 --stills "关键画面"

    # 指定截图时间点（原视频秒数）
    python3 scripts/render_stills_windowed.py ... --stills-times "3.0,27.8,67.8"

    # 额外增加核对帧（例如片尾最后 2 秒）
    python3 scripts/render_stills_windowed.py ... --extra-times "243.8,245.3"

输出：<目录>/NN_XXXXXs_<样式>.jpg 与 contact.jpg；不生成、不修改视频文件。
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import render_preview as rp  # noqa: E402
from chapter_overlay import draw_progress_frame  # noqa: E402


def parse_times(spec):
    if not spec:
        return []
    return [float(x) for x in str(spec).split(",") if x.strip()]


def auto_picks(expanded_plan, duration):
    """为口播字幕和每个样式段各选一个代表时间点（不限制 18 张）。"""
    caps = [i for i in expanded_plan["items"] if i.get("kind") == "caption"]
    others = [i for i in expanded_plan["items"] if i.get("kind") != "caption"]
    picks = []
    if caps:
        decor_intervals = [(float(i["start"]), float(i["end"])) for i in others]

        def is_clean(t):
            return not any(a < t < b for a, b in decor_intervals)

        chosen = None
        for c in caps:
            t = min(float(c["start"]) + 0.4, max(0.0, duration - 0.1))
            if is_clean(t):
                chosen = t
                break
        if chosen is None:
            chosen = min(float(caps[0]["start"]) + 0.4, max(0.0, duration - 0.1))
        picks.append({"t": round(chosen, 2), "style": "固定口播条", "label": "口播字幕示例"})

    groups = {}
    for it in others:
        name = it.get("_style") or it.get("kind")
        if not name:
            continue
        key = (name, round(float(it["start"]), 2), round(float(it["end"]), 2))
        groups.setdefault(key, []).append(it)

    for g in sorted(groups.values(), key=lambda z: (float(z[0]["start"]), z[0].get("_style", ""))):
        s, e = float(g[0]["start"]), float(g[0]["end"])
        starts = [float(t) for it in g for t in (it.get("item_starts") or [])]
        if not starts and g[0].get("_style") in ("编号说明卡", "说明文字"):
            starts = [float(t) for it in g for t in rp.panel_item_times(it)[1]]
        t = max(starts) + 0.45 if starts else s + min(1.0, (e - s) * 0.5)
        t = min(max(t, s + 0.1), max(s + 0.1, e - 0.1), max(0.0, duration - 0.1))
        if g[0].get("_style") == "结尾卡片":
            label = str(g[0].get("title") or "")[:24]
        else:
            label = g[0].get("text", "").replace("\n", " / ").replace("|", "")[:24]
        picks.append({"t": round(t, 2), "style": g[0].get("_style", ""), "label": label})
    return picks


def main():
    ap = argparse.ArgumentParser(description="窗口化关键画面渲染：只为每个截图点附近几秒建立滤镜图，字幕很多也很快")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--style-pack", choices=rp.STYLE_PACKS, required=True,
                    help="配色包；先经用户确认，再出关键画面")
    ap.add_argument("--stills", required=True, metavar="DIR")
    ap.add_argument("--stills-times", default=None, help="指定截图时间点（原视频秒数，逗号分隔）；不填则自动挑选")
    ap.add_argument("--extra-times", default=None, help="在自动/指定截图点之外额外增加的核对帧时间点（秒，逗号分隔）")
    ap.add_argument("--pre", type=float, default=3.0, help="截取窗口向前预卷秒数，默认 3.0")
    ap.add_argument("--post", type=float, default=1.0, help="截取窗口向后延伸秒数，默认 1.0")
    ap.add_argument("--no-progress", action="store_true", help="不叠加章节进度条")
    ap.add_argument("--keep-windows", action="store_true", help="保留临时窗口文件（调试用）")
    a = ap.parse_args()

    plan = json.load(open(a.plan, encoding="utf-8"))
    ff = rp.get_ffmpeg()
    src = os.path.abspath(plan["video"])
    if not os.path.isfile(src):
        sys.exit("找不到视频: " + src)
    duration, W, H, has_audio = rp.probe(ff, src)
    # 成片最后 2 秒固定为结尾页 + 片尾字幕；窗口子渲染不再重复注入
    try:
        plan, n_tail = rp.reserve_ending(plan, duration)
    except (KeyError, TypeError, ValueError) as e:
        sys.exit("片尾保留失败：%s" % e)
    expanded = rp.expand_plan(plan)
    rp.validate_plan(expanded)
    chapters = [] if a.no_progress else rp.resolve_chapters(plan, numbered=True)

    explicit = parse_times(a.stills_times)
    picks = []
    if explicit:
        for t in explicit:
            picks.append({"t": round(t, 2), "style": "指定", "label": ""})
    else:
        picks = auto_picks(expanded, duration)
    for t in parse_times(a.extra_times):
        picks.append({"t": round(t, 2), "style": "额外核对", "label": "固定署名/结尾核对"})
    picks.sort(key=lambda p: p["t"])

    outdir = os.path.abspath(a.stills)
    os.makedirs(outdir, exist_ok=True)
    tmp_root = tempfile.mkdtemp(prefix="windowed_stills_")
    finals = []
    try:
        for idx, pk in enumerate(picks, 1):
            t = float(pk["t"])
            if t < 0 or t > duration:
                sys.exit("截图时间 %.2fs 超出视频时长 %.2fs" % (t, duration))
            work = os.path.join(tmp_root, "%03d" % idx)
            os.makedirs(work)
            shots_dir = os.path.join(work, "shots")

            # 找到该时刻生效的原始方案条目
            active = [it for it in plan["items"] if float(it["start"]) <= t < float(it["end"])]
            hook_active = any(rp.STYLE_ALIASES.get(it.get("style"), it.get("style")) == "钩子" for it in active)

            if hook_active:
                # 钩子必须从 0 开始且至少 5 秒：不裁剪时间轴，直接用原片渲染该窗口
                base = src
                local_t = t
                items = [dict(it) for it in active]
            else:
                t0 = max(0.0, t - a.pre)
                t1 = min(duration, t + a.post)
                win = t1 - t0
                clip = os.path.join(work, "window.mp4")
                # 用准确 seek 重新编码一个短窗口，只带窗口内生效的条目
                r = subprocess.run(
                    [ff, "-y", "-v", "error", "-ss", "%.3f" % t0, "-i", src,
                     "-t", "%.3f" % win, "-an", "-c:v", "libx264", "-preset", "ultrafast",
                     "-crf", "18", "-pix_fmt", "yuv420p", clip],
                    capture_output=True, text=True,
                )
                if r.returncode != 0:
                    sys.exit("窗口裁片失败（%.2fs）：%s" % (t, r.stderr[-800:]))
                base = clip
                local_t = t - t0
                items = []
                for it in active:
                    if rp.STYLE_ALIASES.get(it.get("style"), it.get("style")) == "钩子":
                        continue
                    s, e = float(it["start"]), float(it["end"])
                    ni = dict(it)
                    ni["start"] = round(max(0.0, s - t0), 3)
                    ni["end"] = round(min(win, e - t0), 3)
                    if "item_starts" in it:
                        ni["item_starts"] = [round(max(0.0, float(x) - t0), 3)
                                             for x in it["item_starts"]]
                    if ni["end"] - ni["start"] <= 0.05:
                        continue
                    items.append(ni)

            subplan = {"video": base, "items": items}
            if plan.get("caption_style"):
                subplan["caption_style"] = plan["caption_style"]
            sp = os.path.join(work, "plan.json")
            json.dump(subplan, open(sp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

            cmd = [sys.executable, os.path.join(HERE, "render_preview.py"), "--plan", sp,
                   "--style-pack", a.style_pack, "--stills", shots_dir,
                   "--stills-times", "%.3f" % local_t, "--no-progress", "--no-auto-ending"]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                sys.exit("窗口关键画面渲染失败（%.2fs）：\n%s" % (t, r.stderr[-2500:]))
            shots = sorted(glob.glob(os.path.join(shots_dir, "*.jpg")))
            if not shots:
                sys.exit("窗口关键画面没有产出（%.2fs）" % t)
            im = Image.open(shots[0]).convert("RGBA")
            if chapters:
                im = draw_progress_frame(im, t, duration, chapters, a.style_pack)
            style = str(pk["style"]).replace("/", "_")
            dst = os.path.join(outdir, "%02d_%05.1fs_%s.jpg" % (idx, t, style))
            im.convert("RGB").save(dst, quality=95)
            finals.append(dict(pk, path=dst))
            print("%02d  %6.2fs  %-14s %s" % (idx, t, style, pk.get("label", "")), flush=True)

        rp.contact_sheet([p["path"] for p in finals],
                         ["%.1fs %s · %s" % (p["t"], p["style"], p.get("label", "")) for p in finals],
                         os.path.join(outdir, "contact.jpg"), cols=4)
        print("已输出 %d 张关键画面截图及拼图: %s（窗口化渲染，未生成或修改视频）" % (len(finals), outdir))
        if n_tail:
            print("片尾固定保留最后 %.1f 秒：已截断/替换与片尾重叠的 %d 个条目" % (
                min(rp.ENDING_SECONDS, duration), n_tail))
        if chapters:
            print("已叠加章节进度条（%s）：%s" % (a.style_pack, "｜".join(
                "%s %s" % (rp.fmt_ts(st), nm) for nm, st in chapters)))
    finally:
        if not a.keep_windows:
            shutil.rmtree(tmp_root, ignore_errors=True)
        else:
            print("临时窗口保留在:", tmp_root)


if __name__ == "__main__":
    main()
