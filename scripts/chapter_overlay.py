#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""章节划分解析 + 给静态关键画面截图叠加章节进度条（海盐蓝 / 雾玫粉 / 杏桃香槟 / 薰衣月砂 / 森雾亚麻 / 晴空柔黄 / 竹月茶金）。

方案 JSON 顶层写 chapters（数组或 "名称:秒,..."）。首章不是 0 时自动补「开头:0」。
进度条与成片叠加脚本共用 premium_progress.py 的几何与同色系罗盘游标。
"""
import json
import re

from PIL import Image

from add_progress_bar import DEFAULT_AVATARS, auto_number


def parse_chapters_value(spec):
    """把 chapters 字段解析成 [(name, start_sec), ...]（保持原顺序，不做补全/编号）。"""
    if spec is None:
        return []
    if isinstance(spec, str):
        spec = spec.strip()
        if not spec:
            return []
        if spec.startswith("@"):
            with open(spec[1:], "r", encoding="utf-8") as fh:
                spec = json.load(fh)
        else:
            data = []
            for part in spec.split(","):
                part = part.strip()
                if not part:
                    continue
                name, start = part.rsplit(":", 1)
                data.append({"name": name.strip(), "start": float(start)})
            spec = data
    if not isinstance(spec, list):
        raise ValueError("chapters 必须是数组或 '名称:秒,...' 字符串")
    out = []
    for item in spec:
        if isinstance(item, dict):
            name = str(item.get("name", "")).strip()
            start = float(item.get("start", 0))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            name = str(item[0]).strip()
            start = float(item[1])
        else:
            raise ValueError("chapters 每一项应为 {\"name\": \"章节名\", \"start\": 起始秒}")
        out.append((name, start))
    return out


def resolve_chapters(plan, numbered=True):
    """方案里的 chapters → 按起始秒排序、首章对齐 0、按需自动编号。"""
    chapters = parse_chapters_value(plan.get("chapters"))
    if not chapters:
        return []
    chapters.sort(key=lambda x: x[1])
    if chapters[0][1] > 0.01:
        chapters.insert(0, ("开头", 0.0))
    if chapters[0][1] != 0.0:
        chapters[0] = (chapters[0][0], 0.0)
    if numbered:
        chapters = auto_number(chapters)
    return chapters


def fmt_ts(sec):
    """秒 → 分:秒（mm:ss，向下取整）。"""
    sec = max(0, int(sec))
    return "%02d:%02d" % (sec // 60, sec % 60)


def parse_ts(text):
    """分:秒（00:30 / 1:05）或纯秒数 → 秒。"""
    text = str(text).strip()
    m = re.match(r"^(\d+):(\d{1,2}(?:\.\d+)?)$", text)
    if m:
        return int(m.group(1)) * 60 + float(m.group(2))
    return float(text)


def draw_progress_frame(img, t, duration, chapters, style_pack, avatar_path=None):
    """按所选配色包给单帧截图叠章节进度条。chapters 需已 resolve_chapters。"""
    if style_pack not in DEFAULT_AVATARS:
        raise ValueError("未知配色包：%r（可选：%s）" % (style_pack, " / ".join(DEFAULT_AVATARS)))
    if not chapters:
        return img.convert("RGBA")
    from premium_progress import draw_frame
    return draw_frame(img.convert("RGBA"), t, duration, chapters,
                      avatar_path or DEFAULT_AVATARS[style_pack], style_pack)
