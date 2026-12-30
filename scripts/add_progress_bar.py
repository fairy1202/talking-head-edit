#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""章节进度条入口（海盐蓝 / 雾玫粉 / 杏桃香槟 / 薰衣月砂 / 森雾亚麻 / 晴空柔黄 / 竹月茶金七套配色的 132px 顶部章节带）。

同时提供各脚本共用的小工具：FFmpeg 路径、时长/分辨率探测、章节解析与自动编号、中文字体查找。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

from style_palettes import CURSOR_FILES, STYLE_PACKS

_ASSETS_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets"))
DEFAULT_AVATARS = {name: os.path.join(_ASSETS_DIR, fn) for name, fn in CURSOR_FILES.items()}
DEFAULT_AVATAR = DEFAULT_AVATARS["海盐蓝"]  # 兼容旧引用；新代码按所选配色包取游标

FONT_CANDIDATES = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
]


def get_ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
        sys.exit("缺少 ffmpeg: 请先执行 python3 -m pip install imageio-ffmpeg")


def probe(exe, path):
    p = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, text=True)
    info = p.stderr
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", info)
    if not m:
        sys.exit("无法读取视频时长: " + path)
    duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", info)
    if not m:
        sys.exit("无法读取视频分辨率: " + path)
    return duration, int(m.group(1)), int(m.group(2))


def find_font():
    for f in FONT_CANDIDATES:
        if os.path.exists(f):
            return f
    sys.exit("找不到中文字体，请通过 --font 指定一个支持中文的字体文件路径")


def parse_chapters(spec, duration):
    """spec: '名称:秒,名称:秒,...' 或 '@/path/to/chapters.json'。"""
    if spec.startswith("@"):
        with open(spec[1:], "r", encoding="utf-8") as fh:
            data = json.load(fh)
        chapters = [(str(x["name"]), float(x["start"])) for x in data]
    else:
        chapters = []
        for item in spec.split(","):
            name, start = item.strip().rsplit(":", 1)
            chapters.append((name.strip(), float(start)))
    if not chapters:
        sys.exit("章节列表为空")
    chapters.sort(key=lambda x: x[1])
    if chapters[0][1] > 0.01:
        chapters.insert(0, ("开头", 0.0))
    if chapters[0][1] != 0.0:
        chapters[0] = (chapters[0][0], 0.0)
    return chapters


def auto_number(chapters):
    """自动编号：'1. 背景' ...；首章「开头」与末章「结尾/收束/总结」不编号。"""
    if any(re.match(r"^\s*\d+[\.、]", n) for n, _ in chapters):
        return chapters
    out = []
    idx = 0
    for i, (name, start) in enumerate(chapters):
        special = (i == 0 and name == "开头") or (
            i == len(chapters) - 1 and name in ("结尾", "收束", "总结")
        )
        if special:
            out.append((name, start))
        else:
            idx += 1
            out.append((f"{idx}. {name}", start))
    return out


def main():
    ap = argparse.ArgumentParser(description="给视频叠加章节进度条（按所选配色包换色）")
    ap.add_argument("--style-pack", choices=STYLE_PACKS, required=True,
                    help="配色包；先向用户确认配色，不可默认套用")
    ap.add_argument("--input", required=True, help="输入视频路径")
    ap.add_argument("--chapters", required=True, help="章节: '名称:起始秒,...' 或 '@chapters.json'")
    ap.add_argument("--output", help="输出视频路径，默认在输入同目录追加 _<配色包>章节进度条")
    ap.add_argument("--avatar", default=None, help="圆形游标 PNG 路径；默认按所选配色包")
    ap.add_argument("--font", help="保留统一 CLI；字重由预设锁定")
    ap.add_argument("--played-color", default="black@0.48", help=argparse.SUPPRESS)
    ap.add_argument("--position", choices=["top", "bottom"], default="top",
                    help="固定为顶部；bottom 仅为明确提示而保留")
    ap.add_argument("--no-numbering", action="store_true", help="关闭自动章节编号")
    args = ap.parse_args()
    if args.position != "top":
        sys.exit("章节进度条按锁定规格仅支持顶部，不支持 --position bottom")
    if args.played_color != "black@0.48":
        sys.exit("章节进度条样式锁定，不支持 --played-color")

    from add_premium_progress_bar import main as premium_main
    argv = ["--input", args.input, "--chapters", args.chapters, "--style-pack", args.style_pack]
    if args.avatar:
        argv += ["--avatar", args.avatar]
    if args.output:
        argv += ["--output", args.output]
    if args.font:
        argv += ["--font", args.font]
    if args.no_numbering:
        argv += ["--no-numbering"]
    return premium_main(argv)


if __name__ == "__main__":
    main()
