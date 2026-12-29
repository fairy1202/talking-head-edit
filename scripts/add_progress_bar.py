#!/usr/bin/env python3
"""Add the fixed-style translucent chapter progress bar with a cartoon avatar cursor."""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np
from PIL import ImageColor

DEFAULT_AVATAR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "assets", "cartoon-avatar.png"
)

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


def played_bar_raw_row(path, width, duration, rgb, alpha, fps=30):
    """预生成 1920×1 的已播 RGBA 条（ffmpeg 中竖向放大后叠加）。

    原来的 drawbox 宽度表达式 w='iw*t/duration' 在 ffmpeg 7.1 里不会逐帧增长，
    会把整条进度条一次性涂黑；改为 numpy 预生成固定尺寸的逐帧已播条，再直接 overlay。
    """
    frames = int(math.ceil((duration + 2.0) * fps))
    alpha = int(round(max(0.0, min(1.0, float(alpha))) * 255))
    color = np.array(rgb[:3], dtype=np.uint8)
    empty = np.zeros((1, width, 4), dtype=np.uint8)
    with open(path, "wb") as fh:
        for n in range(frames):
            t = n / float(fps)
            played = min(1.0, max(0.0, t / max(duration, 1e-6)))
            x_end = min(width, int(math.ceil(width * played)))
            frame = empty.copy()
            if x_end > 0:
                frame[0, :x_end, :3] = color
                frame[0, :x_end, 3] = alpha
            fh.write(frame.tobytes())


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
    """spec: '名称:秒,名称:秒,...' or '@/path/to/chapters.json'."""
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
    """Match the confirmed look: '1. 背景' ... '5. 如何选择', with '结尾' unnumbered."""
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
    ap = argparse.ArgumentParser(description="按所选风格包给视频添加章节进度条")
    ap.add_argument("--style-pack", choices=["质感", "撕纸感", "高级感"], default="质感",
                    help="风格包：质感＝72px 磨砂条；撕纸感＝116px 撕纸带；高级感＝极简海盐进度条（默认质感）")
    ap.add_argument("--input", required=True, help="输入视频路径")
    ap.add_argument("--chapters", required=True, help="章节: '名称:起始秒,...' 或 '@chapters.json'")
    ap.add_argument("--output", help="输出视频路径，默认在输入同目录追加 _章节进度条")
    ap.add_argument("--avatar", default=DEFAULT_AVATAR, help="圆形卡通头像 PNG 路径")
    ap.add_argument("--font", help="中文字体文件路径")
    ap.add_argument("--played-color", default="black@0.48",
                    help="已播区间叠加色（默认 black@0.48，在白色底条上呈偏黑的深色带）")
    ap.add_argument("--position", choices=["top", "bottom"], default="top",
                    help="进度条位置，默认 top（画面顶部）")
    ap.add_argument("--no-numbering", action="store_true",
                    help="关闭自动章节编号（默认按成片风格自动加 'N. ' 前缀）")
    args = ap.parse_args()

    if args.style_pack == "撕纸感":
        if args.position == "bottom":
            sys.exit("撕纸感进度条按锁定规格仅支持顶部（上缘齐平、下缘毛边），不支持 --position bottom")
        if args.played_color != "black@0.48":
            sys.exit("撕纸感进度条样式锁定，不支持 --played-color")
        from add_torn_progress_bar import main as torn_main
        torn_argv = ["--input", args.input, "--chapters", args.chapters, "--avatar", args.avatar]
        if args.output:
            torn_argv += ["--output", args.output]
        if args.font:
            torn_argv += ["--font", args.font]
        if args.no_numbering:
            torn_argv += ["--no-numbering"]
        return torn_main(torn_argv)

    if args.style_pack == "高级感":
        if args.position == "bottom":
            sys.exit("高级感进度条按锁定规格仅支持顶部，不支持 --position bottom")
        if args.played_color != "black@0.48":
            sys.exit("高级感进度条样式锁定，不支持 --played-color")
        from add_premium_progress_bar import main as premium_main
        premium_argv = ["--input", args.input, "--chapters", args.chapters, "--avatar", args.avatar]
        if args.output:
            premium_argv += ["--output", args.output]
        if args.font:
            premium_argv += ["--font", args.font]
        if args.no_numbering:
            premium_argv += ["--no-numbering"]
        return premium_main(premium_argv)

    exe = get_ffmpeg()
    src = os.path.abspath(args.input)
    if not os.path.exists(src):
        sys.exit("输入视频不存在: " + src)
    avatar = os.path.abspath(args.avatar)
    if not os.path.exists(avatar):
        sys.exit("头像图片不存在: " + avatar)

    duration, vw, vh = probe(exe, src)
    chapters = parse_chapters(args.chapters, duration)
    if args.no_numbering:
        pass
    else:
        chapters = auto_number(chapters)
    font = args.font or find_font()
    out = args.output or os.path.join(
        os.path.dirname(src), os.path.splitext(os.path.basename(src))[0] + "_章节进度条.mp4"
    )
    out = os.path.abspath(out)

    # All geometry scales with width relative to the 1920x1080 reference design.
    sf = vw / 1920.0
    bar_h = round(72 * sf)
    bar_y = 0 if args.position == "top" else vh - bar_h
    line_w = max(1, round(2 * sf))
    line_h = round(44 * sf)
    line_y = bar_y + round(14 * sf)
    fontsize = max(12, round(26 * sf))
    text_y = bar_y + round(24 * sf)
    text_offset = round(40 * sf)
    avatar_size = max(24, round(56 * sf))
    # Cursor floats on the outer edge of the bar so it never covers chapter text.
    avatar_y = (bar_y + bar_h - round(22 * sf)) if args.position == "top" else (bar_y - round(34 * sf))

    starts = [s for _, s in chapters]
    ends = starts[1:] + [duration + 1.0]
    xs = [s / duration * vw for s in starts]
    played_base, _, played_a = args.played_color.partition("@")
    try:
        played_alpha = float(played_a) if played_a else 1.0
    except ValueError:
        played_alpha = 1.0
    try:
        played_rgb = ImageColor.getrgb(played_base)
    except ValueError:
        played_rgb = (0, 0, 0)

    with tempfile.TemporaryDirectory(prefix="chapter_bar_") as tmp:
        played_raw = os.path.join(tmp, "played_bar.raw")
        played_bar_raw_row(played_raw, vw, duration, played_rgb, played_alpha)
        parts = []
        for x in xs[1:]:
            parts.append(
                f"drawbox=x={x:.1f}:y={line_y}:w={line_w}:h={line_h}:color=white@0.45:t=fill"
            )
        for i, ((name, s), e, x) in enumerate(zip(chapters, ends, xs)):
            tf = os.path.join(tmp, f"label_{i}.txt")
            with open(tf, "w", encoding="utf-8") as fh:
                fh.write(name)
            # 当前章高亮 0.2s 缓入/缓出，避免章节切换时文字亮度硬跳
            alpha_expr = (
                f"if(lt(t,{s:.3f}),0.85,"
                f"if(lt(t,{s + 0.2:.3f}),0.85+0.15*(t-{s:.3f})/0.2,"
                f"if(lt(t,{e:.3f}),1,"
                f"if(lt(t,{e + 0.2:.3f}),1-0.15*(t-{e:.3f})/0.2,0.85))))"
            )
            parts.append(
                f"drawtext=fontfile='{font}':textfile='{tf}':fontsize={fontsize}:"
                f"fontcolor=white:alpha='{alpha_expr}':"
                f"shadowcolor=black@0.15:shadowx=1:shadowy=1:x={x + text_offset:.1f}:y={text_y}"
            )
        marks = ",".join(parts)
        white_bar = f"drawbox=x=0:y={bar_y}:w=iw:h={bar_h}:color=white@0.22:t=fill"
        base_chain = f"[0:v]{white_bar}[bg];"
        played_chain = (
            f"[2:v]scale=iw:{bar_h}:flags=neighbor,format=rgba[pbar];"
            f"[bg][pbar]overlay=0:{bar_y}:eof_action=repeat[played];"
        )
        marks_chain = f"[played]{marks}[base];" if marks else "[played]null[base];"
        fc = (
            base_chain
            + played_chain
            + marks_chain
            + "[1:v]scale="
            + f"{avatar_size}:{avatar_size}[av];"
            + "[base][av]overlay="
            + f"x='max(0,min(main_w-overlay_w,main_w*t/{duration:.3f}-overlay_w/2))':"
            + f"y={avatar_y}:format=auto[v]"
        )
        cmd = [
            exe, "-hide_banner", "-loglevel", "warning", "-y",
            "-i", src,
            "-loop", "1", "-framerate", "30", "-i", avatar,
            "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{vw}x1", "-r", "30",
            "-i", played_raw,
            "-filter_complex", fc,
            "-map", "[v]", "-map", "0:a?",
            "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", "-shortest", out,
        ]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            sys.exit("ffmpeg 渲染失败:\n" + p.stderr[-3000:])
    print("已生成:", out)


if __name__ == "__main__":
    main()
