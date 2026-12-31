#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""口播视频剪辑入口（海盐蓝 / 雾玫粉 / 杏桃香槟 / 薰衣月砂 / 森雾亚麻 / 晴空柔黄 / 竹月茶金七套配色包）。

流程：
    python3 render_preview.py --plan plan.json --text-plan 文案方案.md
    python3 render_preview.py --plan plan.json --apply-text 文案方案.md
    python3 render_preview.py --plan plan.json --stills 关键画面
    python3 render_preview.py --plan plan.json                    # 出成片

新方案只写内容字段（style/start/end/text/sfx 等），外观、字体、颜色、动画全部由锁定样式决定。
七套配色渲染由 premium_pack.py 完成；本章只保留共用工具、白名单校验、文案稿导出/回写和命令入口。
"""
import argparse
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw

from chapter_overlay import (
    draw_progress_frame,
    fmt_ts,
    parse_chapters_value,
    parse_ts,
    resolve_chapters,
)

# ---------- 配色包与锁定动画 ----------
from style_palettes import STYLE_PACKS
_ANIM = {
        "caption_fade": (80, 120),        # 固定口播条：淡入/淡出，不位移
        "item_fade": (160, 180),          # 列点、说明文字逐条淡变
        "item_slide": 14,                 # 说明文字/找位列表的轻微上移距离
        "grow_from": 97,                  # 大标题只做极轻放大
        "grow_in": 240, "grow_out": 180,
        "key_fade": (160, 200),           # 大字强调、结尾、金句
        "panel_fade": (160, 200),         # 编号说明卡标题
        "title_fade": (200, 180),         # 上下分行标题
        "md_fade": (240, 200),            # 显示md文档文件名与正文
        "videodoc_fade": (240, 200),      # 视频讲解标题
        "fx_in": 240, "fx_out": 200,      # 画框/图片/文档卡淡入淡出
        "fx_shift_y": 0,
        "fx_zoom": 1.0,
        "pip_delay": 0,
        "shift_ease": 0.28,
}
PACK_ANIM = {name: dict(_ANIM) for name in STYLE_PACKS}

# ---------- 12 个可调用样式（七套配色包共用） ----------
STYLE_NAMES = (
    "固定口播条", "编号说明卡", "说明文字", "上下分行标题", "大字强调", "结尾", "居中图片",
    "显示md文档", "视频讲解", "钩子", "金句", "结尾卡片",
)
STYLE_ALIASES = {"大头伸出": "钩子"}
# 成片最后 2 秒固定为片尾：结尾花字 + 固定口播条字幕，文案由用户锁定，不再依赖口播。
ENDING_SECONDS = 2.0
ENDING_TEXT = "我是雨小洛，下期视频见"

TEXT_STYLES = {
    "固定口播条": {"kind": "caption"},
    "编号说明卡": {"kind": "panel"},
    "说明文字": {"kind": "emphasis"},
    "上下分行标题": {"kind": "title2"},
    "大字强调": {"kind": "key", "_split": True},
    "结尾": {"kind": "key"},
    "居中图片": {"kind": "image"},
    "显示md文档": {"kind": "mddoc"},
    "视频讲解": {"kind": "videodoc"},
    "钩子": {"kind": "hook"},
    "金句": {"kind": "jinju"},
    "结尾卡片": {"kind": "ending_card"},
}

CONTENT_KEYS = {
    "style", "start", "end", "text", "sfx", "item_starts", "pos", "x", "y",
    "circle_x", "circle_y", "image", "md", "clip", "title",
    "subtitle", "eyebrow", "badge_label", "rows",
}
ROW_KEYS = ("name", "tag", "what", "fit", "boundary")
INTERNAL_KEYS = {"_style", "kind"}


def expand_plan(plan):
    """按样式名展开预设，并拆出大字强调的左右两条。"""
    out = dict(plan)
    items = []
    for raw in plan["items"]:
        raw_name = raw.get("style")
        name = STYLE_ALIASES.get(raw_name, raw_name)
        if name not in TEXT_STYLES:
            raise ValueError("未识别的样式「%s」；可用样式：%s" % (raw_name, " / ".join(STYLE_NAMES)))
        preset = TEXT_STYLES[name]
        bad = set(raw) - CONTENT_KEYS
        if bad:
            raise ValueError("「%s」是锁定样式，不允许自定义外观或动效字段：%s" % (
                name, ", ".join(sorted(bad))))
        base = {k: v for k, v in preset.items() if not k.startswith("_")}
        common = {k: v for k, v in raw.items() if k in CONTENT_KEYS and k not in ("x", "y")}
        common["style"] = name
        txt = raw.get("text", "")
        pieces = txt.split("\n") if preset.get("_split") and "\n" in txt else [txt]
        for idx, part in enumerate(pieces):
            it = dict(base, **common)
            it["_style"] = name
            it["text"] = part
            if preset.get("_split"):
                it["pos"] = "left" if idx % 2 == 0 else "right"
                it["x"] = 0.19 if idx % 2 == 0 else 0.81
            for k, v in raw.items():
                if k in ("x", "y") and not preset.get("_split"):
                    it[k] = v
            items.append(it)
    out["items"] = items
    return out


def reserve_ending(plan, duration):
    """成片最后 2 秒固定为片尾，返回 (plan, 被截断/替换的条目数)。

    在探片拿到时长后、expand_plan 之前调用（传入原始方案）。片尾窗口里只保留
    「结尾」花字与「固定口播条」字幕，两者文案固定为 ENDING_TEXT，不写入或依赖
    口播转写。任何伸进最后 2 秒的正文条目都截到片尾窗口之前，避免压住片尾。
    """
    duration = float(duration)
    if duration <= ENDING_SECONDS + 0.05:
        raise ValueError("视频时长 %.2fs 过短，无法保留 %.1f 秒片尾" % (duration, ENDING_SECONDS))
    tail_start = duration - ENDING_SECONDS
    kept, touched = [], 0
    for it in plan.get("items") or []:
        s, e = float(it["start"]), float(it["end"])
        if e <= tail_start + 0.02:
            kept.append(it)
            continue
        touched += 1
        if s < tail_start - 0.02:
            new = dict(it)
            new["end"] = round(tail_start, 3)
            if float(new["end"]) - s > 0.02:
                kept.append(new)
    start = round(tail_start, 3)
    end = round(duration, 3)
    plan["items"] = kept + [
        {"style": "结尾", "start": start, "end": end, "text": ENDING_TEXT},
        {"style": "固定口播条", "start": start, "end": end, "text": ENDING_TEXT},
    ]
    return plan, touched


def _require_str(errs, value, label):
    if not isinstance(value, str) or not value.strip():
        errs.append("%s不能为空" % label)
        return False
    return True


def validate_plan(plan):
    """严格校验：只接受七套配色包共用的 12 个锁定样式与内容字段。"""
    errs = []
    if plan.get("video_fx"):
        errs.append("新方案不写 video_fx；画面处理由样式名自动联动")

    ending_cards = []
    for k, it in enumerate(plan["items"]):
        name = it.get("_style")
        if name not in TEXT_STYLES:
            errs.append("第 %d 条文案未使用白名单样式，必须写 style 且取值为：%s" % (
                k + 1, " / ".join(STYLE_NAMES)))
            continue
        bad = set(it) - CONTENT_KEYS - INTERNAL_KEYS
        if bad:
            errs.append("第 %d 条含未知字段: %s" % (k + 1, ", ".join(sorted(bad))))
        try:
            s, e = float(it["start"]), float(it["end"])
            if e <= s + 0.02:
                errs.append("第 %d 条（%s）的 end 必须晚于 start" % (k + 1, name))
        except Exception:
            errs.append("第 %d 条（%s）必须写 start / end 秒数" % (k + 1, name))
        if name != "结尾卡片" and any(f in it for f in ("rows", "subtitle", "eyebrow", "badge_label")):
            errs.append("第 %d 条（%s）只有「结尾卡片」可使用 subtitle / eyebrow / badge_label / rows" % (
                k + 1, name))

        if name == "居中图片":
            p = str(it.get("image") or "")
            if not p:
                errs.append("第 %d 条（居中图片）必须写 image（图片绝对路径）" % (k + 1))
            elif not os.path.isfile(p):
                errs.append("第 %d 条（居中图片）找不到图片文件: %s" % (k + 1, p))
        elif name == "显示md文档":
            p = str(it.get("md") or "")
            if not p:
                errs.append("第 %d 条（显示md文档）必须写 md（.md 文件绝对路径）" % (k + 1))
            elif not os.path.isfile(p):
                errs.append("第 %d 条（显示md文档）找不到文档: %s" % (k + 1, p))
        elif name == "视频讲解":
            p = str(it.get("clip") or "")
            if not p:
                errs.append("第 %d 条（视频讲解）必须写 clip（讲解视频绝对路径）" % (k + 1))
            elif not os.path.isfile(p):
                errs.append("第 %d 条（视频讲解）找不到讲解视频: %s" % (k + 1, p))
            if not str(it.get("title") or "").strip():
                errs.append("第 %d 条（视频讲解）必须写 title（顶部标题文案）" % (k + 1))
        elif name == "结尾卡片":
            ending_cards.append((k, it))
            _require_str(errs, it.get("title"), "第 %d 条（结尾卡片）title " % (k + 1))
            rows = it.get("rows")
            if not isinstance(rows, list) or not (2 <= len(rows) <= 5):
                errs.append("第 %d 条（结尾卡片）rows 必须为 2–5 行的数组" % (k + 1))
            else:
                for j, row in enumerate(rows, 1):
                    if not isinstance(row, dict):
                        errs.append("第 %d 条（结尾卡片）第 %d 行必须是对象" % (k + 1, j))
                        continue
                    extra = set(row) - set(ROW_KEYS)
                    if extra:
                        errs.append("第 %d 条（结尾卡片）第 %d 行含未知字段: %s" % (
                            k + 1, j, ", ".join(sorted(extra))))
                    for key in ROW_KEYS:
                        _require_str(errs, row.get(key), "第 %d 条（结尾卡片）第 %d 行 %s " % (
                            k + 1, j, key))
        elif name == "金句":
            rows = [r for r in str(it.get("text") or "").replace("\\N", "\n").split("\n") if r.strip()]
            if not rows:
                errs.append("第 %d 条（金句）必须写 text（金句文案，可用换行分 1–3 行）" % (k + 1))
            elif len(rows) > 3:
                errs.append("第 %d 条（金句）最多 3 行（当前 %d 行），过长请精简文案" % (k + 1, len(rows)))
        elif name not in ("固定口播条", "结尾"):
            if not str(it.get("text") or "").strip():
                errs.append("第 %d 条（%s）必须写 text" % (k + 1, name))

    if len(ending_cards) > 1:
        errs.append("「结尾卡片」全片只能写一条")

    # 金句段内只能叠固定口播条
    for k, it in enumerate(plan["items"]):
        if it.get("_style") != "金句":
            continue
        s, e = float(it["start"]), float(it["end"])
        for o in plan["items"]:
            if o is it or o.get("_style") in ("固定口播条", "金句"):
                continue
            if float(o["start"]) < e - 1e-6 and float(o["end"]) > s + 1e-6:
                errs.append("「金句」段内只能叠「固定口播条」字幕，不能与「%s」同时出现" % o.get("_style"))

    # 结尾卡片是整屏内容：段内不能再叠任何其他样式，也不叠固定口播条
    for _, it in ending_cards:
        s, e = float(it["start"]), float(it["end"])
        for o in plan["items"]:
            if o is it:
                continue
            if float(o["start"]) < e - 1e-6 and float(o["end"]) > s + 1e-6:
                errs.append("「结尾卡片」段内不能再叠「%s」；卡片自带全部文案，口播字幕也不叠加" % o.get("_style"))

    hooks = [it for it in plan["items"] if it.get("_style") == "钩子"]
    if len(hooks) > 1:
        errs.append("「钩子」只能写一条（视频开头钩子）")
    for it in hooks:
        s, e = float(it["start"]), float(it["end"])
        if s > 0.02:
            errs.append("「钩子」必须从片头 0 秒开始（当前 %.2fs）" % s)
        if e - s < 5.0 - 1e-6:
            errs.append("「钩子」开头钩子段至少停留 5 秒（当前 %.2fs）" % (e - s))
        for o in plan["items"]:
            if o is it or o.get("_style") in ("固定口播条", "钩子"):
                continue
            if float(o["start"]) < e - 1e-6 and float(o["end"]) > s + 1e-6:
                errs.append("「钩子」段内只能叠「固定口播条」字幕，不能与「%s」同时出现" % o.get("_style"))

    if "chapters" in plan:
        raw_ch = plan.get("chapters")
        try:
            chs = parse_chapters_value(raw_ch)
        except Exception:
            errs.append("chapters 格式有误，应写 [{\"name\": \"章节名\", \"start\": 起始秒}, ...] 或 \"名称:秒,名称:秒\"")
        else:
            if not chs:
                errs.append("chapters 不能为空：至少写 2 个章节，如 [{\"name\": \"开头\", \"start\": 0}, {\"name\": \"结尾\", \"start\": 30}]")
            for nm, st in chs:
                if not nm:
                    errs.append("chapters 里有章节名为空")
                if st < 0:
                    errs.append("章节「%s」起始时间不能为负（%.2fs）" % (nm, st))
            starts = [st for _, st in chs]
            if any(b <= a + 1e-6 for a, b in zip(starts, starts[1:])):
                errs.append("chapters 起始时间必须严格递增（从 0 开始按口播顺序写）")
    if errs:
        raise ValueError("方案不符合锁定的样式：\n  - " + "\n  - ".join(errs))
    return plan


# ---------- 共用工具 ----------
EMOJI = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\u20E3]")
SR = 44100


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
    err = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", err)
    duration = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", err)
    if not m:
        sys.exit("没有在文件里找到视频流: %s" % path)
    return duration, int(m[1]), int(m[2]), "Audio:" in err


def probe_fps(exe, path):
    err = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    m = re.search(r"(\d+(?:\.\d+)?)\s*fps", err)
    return float(m.group(1)) if m else 25.0


def pick_keyframes(plan, duration):
    """挑出每种样式的代表时间点。"""
    picks = []
    caps = [i for i in plan["items"] if i.get("kind") == "caption"]
    if caps:
        t = min(float(caps[0]["start"]) + 0.4, max(0.0, duration - 0.1))
        picks.append((round(t, 2), "固定口播条", caps[0].get("text", "")[:22]))
    groups = {}
    for it in plan["items"]:
        name = it.get("_style") or it.get("kind")
        if not name or name in ("caption", "固定口播条"):
            continue
        key = (name, round(float(it["start"]), 2), round(float(it["end"]), 2))
        g = groups.setdefault(key, {"name": name, "start": key[1], "end": key[2], "items": []})
        g["items"].append(it)
    for g in sorted(groups.values(), key=lambda z: z["start"]):
        starts = [float(t) for it in g["items"] for t in (it.get("item_starts") or [])]
        if not starts and g["name"] in ("编号说明卡", "说明文字"):
            starts = [float(t) for it in g["items"] for t in panel_item_times(it)[1]]
        t = max(starts) + 0.45 if starts else g["start"] + min(1.0, (g["end"] - g["start"]) * 0.5)
        t = min(max(t, g["start"] + 0.1), max(g["start"] + 0.1, g["end"] - 0.1), max(0.0, duration - 0.1))
        if g["name"] == "结尾卡片":
            label = str(g["items"][0].get("title") or "")[:24]
        else:
            label = " / ".join(str(it.get("text", "")).replace("\n", " / ").replace("|", "")[:24]
                               for it in g["items"][:2])
        picks.append((round(t, 2), g["name"], label))
    picks.sort()
    out = []
    for p in picks:
        if out and p[0] - out[-1][0] < 0.5:
            continue
        out.append(p)
    return out[:18]


def contact_sheet(paths, labels, out, cols=3, cell=(480, 270)):
    """把关键画面截图拼成一张确认图。"""
    rows = max(1, (len(paths) + cols - 1) // cols)
    sheet = Image.new("RGB", (cols * cell[0], rows * (cell[1] + 30)), "#F4F3EE")
    draw = ImageDraw.Draw(sheet)
    label_font = None
    try:
        from PIL import ImageFont
        from add_progress_bar import find_font
        label_font = ImageFont.truetype(find_font(), 19)
    except Exception:
        label_font = None
    for i, (p, lab) in enumerate(zip(paths, labels)):
        im = Image.open(p).convert("RGB")
        im.thumbnail(cell)
        x, y = (i % cols) * cell[0], (i // cols) * (cell[1] + 30)
        sheet.paste(im, (x + (cell[0] - im.width) // 2, y + (cell[1] - im.height) // 2))
        text = str(lab)
        if label_font is not None:
            while text and draw.textlength(text, font=label_font) > cell[0] - 16:
                text = text[:-2] + "…" if len(text) > 2 else ""
            draw.text((x + 8, y + cell[1] + 5), text, fill="#2B2823", font=label_font)
        else:
            draw.text((x + 8, y + cell[1] + 7), lab, fill="#2B2823")
    sheet.save(out, quality=90)


def ass_color(hexcolor, alpha=0.0):
    h = hexcolor.lstrip("#")
    return "&H%02X%s%s%s" % (int(round(alpha * 255)), h[4:6], h[2:4], h[0:2])


def ass_time(t):
    t = max(0.0, t)
    return "%d:%02d:%05.2f" % (int(t // 3600), int(t % 3600 // 60), t % 60)


def clean(text):
    text = EMOJI.sub("", text)
    return text.replace("\\", "＼").replace("{", "｛").replace("}", "｝").replace("\n", "\\N").strip()


def rounded_bar(x, y, w, h, r):
    """以 (x, y) 为中心、宽 w 高 h、圆角半径 r 的圆角矩形 ASS 绘图指令。"""
    x0, y0, x1, y1 = x - w / 2, y - h / 2, x + w / 2, y + h / 2
    r = max(0, min(r, w / 2, h / 2))
    return ("m %.1f %.1f l %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f l %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f "
            "l %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f l %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f") % (
        x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x1 - r, y1,
        x0 + r, y1, x0, y1, x0, y1 - r, x0, y1 - r, x0, y0 + r, x0, y0, x0 + r, y0, x0 + r, y0)


# ---------- 音效合成 ----------
def _sweep(f0, f1, dur):
    n = int(SR * dur)
    return np.sin(2 * np.pi * np.cumsum(np.linspace(f0, f1, n)) / SR)


def _noise(n):
    return np.random.default_rng(7).standard_normal(n)


def sfx_pop():
    return _sweep(520, 180, 0.12) * np.exp(-np.arange(int(SR * 0.12)) / (SR * 0.035))


def sfx_ding():
    t = np.arange(int(SR * 0.8)) / SR
    x = np.sin(2 * np.pi * 1568 * t) + 0.5 * np.sin(2 * np.pi * 2349 * t) + 0.25 * np.sin(2 * np.pi * 3136 * t)
    return x * np.exp(-t / 0.22)


def sfx_click():
    t = np.arange(int(SR * 0.05)) / SR
    return _noise(len(t)) * np.exp(-t / 0.003) + 0.5 * np.sin(2 * np.pi * 900 * t) * np.exp(-t / 0.012)


def sfx_shutter():
    c, x = sfx_click(), np.zeros(int(SR * 0.14))
    x[: len(c)] += c
    x[int(SR * 0.07): int(SR * 0.07) + len(c)] += c
    return x


def _swish(n, smooth):
    x = np.convolve(np.diff(_noise(n + 1)), np.ones(smooth) / smooth, mode="same")
    return x * np.hanning(n)


def sfx_whoosh():
    return _swish(int(SR * 0.38), 6)


def sfx_page():
    return _swish(int(SR * 0.22), 3)


def sfx_bubble():
    x = np.zeros(int(SR * 0.34))
    for t0, f0, f1 in ((0, 260, 720), (0.09, 320, 900), (0.19, 420, 1150)):
        seg = _sweep(f0, f1, 0.09) * np.exp(-np.arange(int(SR * 0.09)) / (SR * 0.05))
        i = int(t0 * SR)
        x[i:i + len(seg)] += seg
    return x


def sfx_hit():
    t = np.arange(int(SR * 0.2)) / SR
    return np.sin(2 * np.pi * (95 - 30 * t / 0.2) * t) * np.exp(-t / 0.07) + _noise(len(t)) * np.exp(-t / 0.01) * 0.4


def sfx_spring():
    t = np.arange(int(SR * 0.38)) / SR
    f = 420 + 170 * np.sin(2 * np.pi * 21 * t)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.14)


def sfx_type(count):
    x = np.zeros(int(SR * (0.09 * count + 0.1)))
    c = sfx_click()
    for i in range(count):
        j = int(i * 0.09 * SR)
        x[j:j + len(c)] += c
    return x


SFX = {"pop": sfx_pop, "ding": sfx_ding, "click": sfx_click, "shutter": sfx_shutter, "whoosh": sfx_whoosh,
       "page": sfx_page, "bubble": sfx_bubble, "hit": sfx_hit, "spring": sfx_spring, "type": None}
SFX_ALIAS = {
    "pop": "pop", "pop2": "pop", "啵": "pop", "啵2": "pop", "气泡音": "bubble", "轻气泡音3": "bubble",
    "ding": "ding", "叮": "ding", "叮咚": "ding", "click": "click", "单击": "click", "单击(4)": "click",
    "鼠标单击": "click", "鼠标敲击声": "click", "shutter": "shutter", "相机快门": "shutter", "照相机": "shutter",
    "whoosh": "whoosh", "嗖": "whoosh", "唰": "whoosh", "page": "page", "翻页": "page", "翻页声": "page",
    "bubble": "bubble", "冒泡": "bubble", "冒泡2": "bubble", "综艺冒泡": "bubble", "可爱弹簧音": "spring",
    "spring": "spring", "hit": "hit", "击打头声": "hit", "type": "type", "打字光标": "type",
    "键盘慢速打字": "type", "扩音器": "hit",
}


def resolve_sfx(name):
    if not name or str(name).strip() in ("无", "none", ""):
        return None
    return SFX_ALIAS.get(str(name).strip().lower())


def panel_item_times(it):
    """返回 (标题出现时间, 各条要点的出现时间)。未给 item_starts 时在时段内均匀排开。"""
    start, end = float(it["start"]), float(it["end"])
    n = max(0, it.get("text", "").count("\n"))
    given = it.get("item_starts")
    if given:
        return start, [float(t) for t in given][:n]
    return start, [start + (end - start) * (0.22 + 0.56 * (i + 1) / n) for i in range(n)]


def build_sfx_track(items, duration):
    track = np.zeros(int(duration * SR) + SR)
    for it in items:
        key = resolve_sfx(it.get("sfx"))
        if not key:
            continue
        raw = sfx_type(len(it.get("text", ""))) if key == "type" else SFX[key]()
        raw = raw / (np.abs(raw).max() + 1e-9) * 0.5
        i = int(it["start"] * SR)
        raw = raw[: max(0, len(track) - i)]
        track[i:i + len(raw)] += raw
        ikey = resolve_sfx(it.get("item_sfx")) if it.get("kind") == "panel" else None
        if ikey:
            for t in panel_item_times(it)[1]:
                j = int(t * SR)
                track[j:j + len(raw)] += raw[: max(0, len(track) - j)] * 0.6
    return track


# ---------- Markdown 文案方案：读表/回写 ----------
def _md_cell(text):
    return str(text).replace("|", "\\|").replace("\n", "<br>")


def _md_undo(cell):
    return re.sub(r"<br\s*/?>", "\n", cell.strip(), flags=re.I).replace("\\|", "|")


def _md_rows(md, section):
    lines = md.splitlines()
    inside = False
    rows = []
    for line in lines:
        if line.startswith("## "):
            inside = line.startswith("## " + section)
            continue
        if not inside or not line.startswith("|"):
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]]
        if not cells or not cells[0].isdigit():
            continue
        rows.append((int(cells[0]), cells[1:]))
    return rows


def export_text_plan(plan, out, src_name=None):
    """出图/动视频之前给用户确认的 .md 文案方案（七套配色包共用）。"""
    import premium_pack
    premium_pack.RP = sys.modules[__name__]
    return premium_pack.export_text_plan(plan, out, src_name)


def apply_text_plan(plan, md):
    """把 .md 里改过的文本/素材/章节写回方案，不改样式与外观。"""
    items = sorted(plan["items"], key=lambda i: float(i["start"]))
    changed = 0
    for section, cols, keys in (
        ("二、花字文本", 4, ("text",)),
        ("三、口播文稿", 3, ("text",)),
        ("四、图片素材（居中图片）", 4, ("image",)),
        ("五、文档素材（显示md文档）", 4, ("md",)),
        ("六、视频素材（视频讲解）", 5, ("title", "clip")),
    ):
        want_style = {"image": "居中图片", "md": "显示md文档", "clip": "视频讲解"}.get(keys[-1])
        for idx, cells in _md_rows(md, section):
            if len(cells) != cols - 1 or not (1 <= idx <= len(items)):
                continue
            raw_style = STYLE_ALIASES.get(items[idx - 1].get("style"), items[idx - 1].get("style"))
            if raw_style == "结尾卡片":
                continue
            if want_style and raw_style != want_style:
                continue
            for key, cell in zip(keys, cells[-len(keys):]):
                val = _md_undo(cell)
                if items[idx - 1].get(key) != val:
                    items[idx - 1][key] = val
                    changed += 1

    # 结尾卡片：标题信息（八）+ 对照行（九）
    cards = [it for it in items if STYLE_ALIASES.get(it.get("style"), it.get("style")) == "结尾卡片"]
    if cards:
        card = cards[0]
        meta_map = {"标题": "title", "副题": "subtitle", "眉题（可选）": "eyebrow", "徽标说明（可选）": "badge_label"}
        defaults = {"eyebrow": "ENDING NOTES  /  DSH MODES", "badge_label": "MODES TOTAL"}
        for idx, cells in _md_rows(md, "八、结尾卡片标题信息"):
            if len(cells) < 2:
                continue
            field, value = cells[0].strip(), _md_undo(cells[1])
            key = meta_map.get(field)
            if not key or card.get(key) == value:
                continue
            if key in defaults and key not in card and (not value.strip() or value == defaults[key]):
                continue
            if key in ("eyebrow", "badge_label") and not value.strip():
                card.pop(key, None)
            else:
                card[key] = value
            changed += 1
        rows = card.get("rows")
        if isinstance(rows, list):
            for idx, cells in _md_rows(md, "九、结尾卡片对照行"):
                if len(cells) < 5:
                    continue
                vals = [_md_undo(c) for c in cells[:5]]
                keys = ["name", "tag", "what", "fit", "boundary"]
                row = {k: v for k, v in zip(keys, vals)}
                if 1 <= idx <= len(rows):
                    if rows[idx - 1] != row and any(v.strip() for v in vals):
                        rows[idx - 1] = row
                        changed += 1
                elif idx == len(rows) + 1 and len(rows) < 5 and all(v.strip() for v in vals):
                    rows.append(row)
                    changed += 1
    plan["items"] = items

    ch_rows = _md_rows(md, "七、章节划分")
    if ch_rows:
        new_ch = []
        for idx, cells in ch_rows:
            if len(cells) < 2:
                continue
            try:
                start = parse_ts(cells[0])
            except Exception:
                continue
            name = _md_undo(cells[1]).strip()
            if not name:
                continue
            new_ch.append({"name": name, "start": start})
        if new_ch:
            new_ch.sort(key=lambda x: x["start"])
            if new_ch != plan.get("chapters"):
                plan["chapters"] = new_ch
                changed += len(new_ch)
    return plan, changed


# ---------- 命令入口 ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--style-pack", choices=STYLE_PACKS, default=None,
                    help="配色包；仅在 --stills / 出成片时必填，并需先经用户确认，文案稿阶段先不选")
    ap.add_argument("--output", default=None)
    ap.add_argument("--no-sfx", action="store_true")
    ap.add_argument("--sfx-volume", type=float, default=0.6)
    ap.add_argument("--stills", default=None, metavar="DIR",
                    help="只输出带剪辑效果的关键画面截图到 DIR，不渲染视频（推荐用 scripts/render_stills_windowed.py）")
    ap.add_argument("--stills-times", default=None,
                    help="手动指定关键画面时间点，逗号分隔；不填则按每个样式段自动挑")
    ap.add_argument("--no-progress", action="store_true",
                    help="不叠加章节进度条（默认方案写了 chapters 时，截图与成片都自动叠加）")
    ap.add_argument("--no-auto-ending", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--text-plan", default=None, metavar="MD",
                    help="先导出「样式表名字＋文本」的 .md 文案方案，不生成图片/视频，等用户改完文字稿再出图")
    ap.add_argument("--apply-text", default=None, metavar="MD",
                    help="把用户改过的 .md 文案写回方案（配合 --out-plan 指定输出 json，默认覆盖 --plan）")
    ap.add_argument("--out-plan", default=None, metavar="JSON", help="--apply-text 的输出方案路径")
    a = ap.parse_args()

    try:
        plan = json.load(open(a.plan, encoding="utf-8"))
    except json.JSONDecodeError as e:
        sys.exit("plan.json 格式有误（第 %d 行第 %d 列）：%s" % (e.lineno, e.colno, e.msg))
    if a.text_plan:
        out = os.path.abspath(a.text_plan)
        export_text_plan(plan, out, os.path.basename(a.plan))
        print("已导出文案方案: %s（未生成图片或视频，请修改文字稿后再出图）" % out)
        return
    if a.apply_text:
        md = open(a.apply_text, encoding="utf-8").read()
        plan, n = apply_text_plan(plan, md)
        out = os.path.abspath(a.out_plan or a.plan)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=2)
        print("已把 %d 处文案改动写回方案: %s" % (n, out))
        return

    if not a.style_pack:
        sys.exit("尚未选择配色包：请先根据画面、穿衣颜色与视频内容推荐，并经用户确认后再传入 --style-pack 出图或渲染")
    src = os.path.abspath(plan["video"])
    if not os.path.isfile(src):
        sys.exit("找不到视频: " + src)
    exe = get_ffmpeg()
    duration, W, H, has_audio = probe(exe, src)
    if not a.no_auto_ending:
        try:
            plan, n_tail = reserve_ending(plan, duration)
        except (KeyError, TypeError, ValueError) as e:
            sys.exit("片尾保留失败：%s" % e)
        if n_tail:
            print("片尾固定保留最后 %.1f 秒：已截断/替换与片尾重叠的 %d 个条目，并自动叠加结尾花字与字幕" % (
                min(ENDING_SECONDS, duration), n_tail))
    try:
        plan = expand_plan(plan)
        validate_plan(plan)
    except ValueError as e:
        sys.exit(str(e))
    chapters = resolve_chapters(plan, numbered=True)
    if chapters:
        for nm, st in chapters:
            if st >= duration - 0.05:
                sys.exit("章节「%s」起始 %.2fs 超过视频时长 %.2fs，请修改 chapters" % (nm, st, duration))
    elif not a.no_progress:
        print("提示：方案未写 chapters（章节划分），本次截图与成片不叠加章节进度条")

    import premium_pack
    return premium_pack.run(plan, a, sys.modules[__name__], src, duration, W, H,
                            has_audio, chapters, exe)


if __name__ == "__main__":
    main()
