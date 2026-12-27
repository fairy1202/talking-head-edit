#!/usr/bin/env python3
"""探片：按固定间隔抽帧，统计画面明暗、饱和度和主色，供构图与可读性检查。

用法：
    python3 analyze_video.py --input 视频路径 [--every 2] [--out 输出目录]

默认把结果写到当前工作目录下的 <视频名>_探片/，不往视频所在目录写文件。
新视频的文字、动效与画面处理已锁定为 14 个命名样式（见 SKILL.md 与 references/style_whitelist.md）；
本脚本只给出时长、画幅、底部亮度、是否明暗混杂与画面主色等事实，不给花字配色建议，口播字幕样式见 analysis.json 的 caption_style。

输出：
    <out>/analysis.json   分段背景亮度、主色与固定口播字幕样式（仅构图与亮度参考）
    <out>/contact.jpg     抽帧缩略图拼版，每格标时间和背景明暗
依赖 numpy、Pillow，ffmpeg 取 imageio-ffmpeg 自带的或系统 PATH 中的。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw

# 口播字幕唯一固定样式（用户记下来的样式），不随背景改变
CAPTION_STYLE = {"text_color": "#FFFFFF", "box_color": "#1E1C18", "box_alpha": 0.18, "font": "regular",
                 "size": 56, "bar_height": 1.65, "pad_x": 0.55, "radius": 0.12}

TONES = {"dark": "偏暗", "light": "偏亮", "warm": "暖调", "mid": "中间调"}


def get_ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        exe = shutil.which("ffmpeg")
        if not exe:
            sys.exit("缺少 ffmpeg: 请先执行 python3 -m pip install imageio-ffmpeg")
        return exe


def probe(exe, path):
    p = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, text=True)
    err = p.stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", err)
    duration = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", err)
    if not m:
        sys.exit("没有在文件里找到视频流: %s" % path)
    return duration, int(m[1]), int(m[2]), "Audio:" in err


def grab_frames(exe, path, every, w, h):
    cmd = [exe, "-v", "error", "-i", path, "-vf", "fps=1/%g,scale=%d:%d" % (every, w, h),
           "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    n = len(raw) // (w * h * 3)
    return np.frombuffer(raw[: n * w * h * 3], dtype=np.uint8).reshape(n, h, w, 3).astype(np.float32) / 255.0


def frame_stats(fr):
    lum = 0.2126 * fr[..., 0] + 0.7152 * fr[..., 1] + 0.0722 * fr[..., 2]
    h = fr.shape[0]
    bottom = lum[int(h * 0.66):int(h * 0.96)]
    center = lum[int(h * 0.2):int(h * 0.7), int(fr.shape[1] * 0.35):int(fr.shape[1] * 0.65)]
    mx, mn = fr.max(-1), fr.min(-1)
    sat = float((((mx - mn) / np.maximum(mx, 1e-6))).mean())
    warm = float((fr[..., 0] - fr[..., 2]).mean())
    # 底部区域 8x8 方块的明暗差，衡量字幕区的复杂程度
    bh, bw = bottom.shape[0] // 8, bottom.shape[1] // 8
    blocks = bottom[: bh * 8, : bw * 8].reshape(bh, 8, bw, 8).mean((1, 3))
    return {
        "lum": round(float(lum.mean()), 3),
        "lum_bottom": round(float(bottom.mean()), 3),
        "lum_center": round(float(center.mean()), 3),
        "sat": round(sat, 3),
        "warm": round(warm, 3),
        "spread_bottom": round(float(blocks.std()), 3),
    }


def classify(st):
    if st["lum_bottom"] < 0.30:
        scheme = "dark"
    elif st["lum_bottom"] > 0.62:
        scheme = "light"
    elif st["sat"] > 0.22 and st["warm"] > 0.07:
        scheme = "warm"
    else:
        scheme = "mid"
    # 只看字幕区自身：底部明暗块差异大，说明字幕会压到人或明暗交界上
    mixed = st["spread_bottom"] > 0.16
    return scheme, bool(mixed)


def dominant_color(fr):
    q = (fr * 24).astype(int)
    flat = q[..., 0] * 65536 + q[..., 1] * 256 + q[..., 2]
    vals, counts = np.unique(flat, return_counts=True)
    v = int(vals[counts.argmax()])
    rgb = [(v // 65536 % 256), (v // 256 % 256), (v % 256)]
    return "#%02X%02X%02X" % tuple(min(255, int(c * 255 / 24 + 5)) for c in rgb)


def contact_sheet(frames, labels, path, cols=5):
    h, w = frames.shape[1:3]
    tw = 256
    th = int(h * tw / w)
    rows = (len(frames) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + 22)), (245, 243, 238))
    d = ImageDraw.Draw(sheet)
    for i, fr in enumerate(frames):
        im = Image.fromarray((fr * 255).astype(np.uint8)).resize((tw, th))
        x, y = (i % cols) * tw, (i // cols) * (th + 22)
        sheet.paste(im, (x, y))
        d.rectangle([x, y + th, x + tw, y + th + 22], fill=(40, 36, 30))
        d.text((x + 6, y + th + 5), labels[i], fill=(246, 235, 199))
    sheet.save(path, quality=88)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--every", type=float, default=2.0, help="抽帧间隔秒数，默认 2")
    ap.add_argument("--out", default=None, help="输出目录，默认在当前工作目录新建 <视频名>_探片")
    a = ap.parse_args()

    exe = get_ffmpeg()
    src = os.path.abspath(a.input)
    if not os.path.isfile(src):
        sys.exit("找不到视频: " + src)
    out = a.out or os.path.join(os.getcwd(), os.path.splitext(os.path.basename(src))[0] + "_探片")
    os.makedirs(out, exist_ok=True)

    duration, W, H, has_audio = probe(exe, src)
    every = a.every
    if duration and duration / every < 6:
        every = max(duration / 6, 0.5)
    w = 320
    h = max(2, int(round(w * H / W / 2)) * 2)
    frames = grab_frames(exe, src, every, w, h)
    if len(frames) == 0:
        sys.exit("没有抽到任何帧，文件可能已损坏")

    stats = [frame_stats(f) for f in frames]
    kinds = [classify(s) for s in stats]

    # 把相邻的同类帧合并成段
    segs = []
    for i, (sc, mx) in enumerate(kinds):
        t = i * every
        if segs and segs[-1]["scheme"] == sc and segs[-1]["mixed"] == mx:
            segs[-1]["frames"].append(i)
        else:
            segs.append({"scheme": sc, "mixed": mx, "frames": [i]})
    # 不足两帧的零碎段并入前一段
    merged = []
    for s in segs:
        if merged and len(s["frames"]) < 2:
            merged[-1]["frames"].extend(s["frames"])
        else:
            merged.append(s)

    result = []
    for s in merged:
        idx = s["frames"]
        sc = s["scheme"]
        bg = dominant_color(frames[idx[len(idx) // 2]])
        seg = {
            "start": round(idx[0] * every, 2),
            "end": round(min((idx[-1] + 1) * every, duration or (idx[-1] + 1) * every), 2),
            "tone": TONES[sc],
            "mixed": s["mixed"],
            "avg": {k: round(float(np.mean([stats[i][k] for i in idx])), 3)
                    for k in ("lum_bottom", "lum_center", "sat", "warm", "spread_bottom")},
            "bg_hex": bg,
        }
        result.append(seg)

    info = {
        "video": src,
        "duration": duration,
        "width": W,
        "height": H,
        "orientation": "portrait" if H > W else "landscape",
        "has_audio": has_audio,
        "sample_every": every,
        "sample_count": int(len(frames)),
        "caption_style": dict(CAPTION_STYLE),
        "segments": result,
    }
    with open(os.path.join(out, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    labels = ["%ss %s%s" % (int(i * every), TONES[kinds[i][0]], " 混杂" if kinds[i][1] else "") for i in range(len(frames))]
    contact_sheet(frames, labels, os.path.join(out, "contact.jpg"))

    print("%s  %dx%s  时长 %.1fs  音轨:%s  抽帧 %d 张" % (src, W, H, duration, "有" if has_audio else "无", len(frames)))
    print("口播字幕固定样式（全片统一，不按背景换）: %s 常规黑体 / 字色 %s / 底条 %s %.0f%%" % (
        CAPTION_STYLE["size"], CAPTION_STYLE["text_color"], CAPTION_STYLE["box_color"], CAPTION_STYLE["box_alpha"] * 100))
    print("%-14s %-8s %-8s %-9s %s" % ("时间段", "背景明暗", "明暗混杂", "底部亮度", "画面主色"))
    for seg, s in zip(result, merged):
        seg_lum = float(np.mean([stats[i]["lum_bottom"] for i in s["frames"]]))
        print("%-14s %-11s %-9s %-10.2f %s" % (
            "%.1f-%.1fs" % (seg["start"], seg["end"]), seg["tone"],
            "是" if seg["mixed"] else "否", seg_lum, seg["bg_hex"]))
    print("提示：探片只给画幅/构图/亮度参考，不给配色建议；样式只能从 14 个命名样式里选。")
    print("\n已输出: " + out)


if __name__ == "__main__":
    main()
