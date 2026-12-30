#!/usr/bin/env python3
"""给已有视频叠加章节进度条（海盐蓝 / 雾玫粉 / 杏桃香槟 / 薰衣月砂 / 森雾亚麻 / 晴空柔黄 / 竹月茶金，顶部 132px 安全区）。

- 固定全宽浅色圆角带，颜色由所选配色包决定；
- 已播/未播细轨、章节节点、当前章浅色细边胶囊、右上角总时长；
- 游标配色由所选配色包决定（海盐蓝 / 雾玫粉 / 杏桃香槟 / 薰衣月砂 / 森雾亚麻 / 晴空柔黄 / 竹月茶金同款罗盘造型）；
- 全部几何与 premium_progress.py 的截图版共用，当前章切换约 0.2s 缓入缓出。
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw

from add_progress_bar import DEFAULT_AVATARS, auto_number, parse_chapters, probe
from style_palettes import STYLE_PACKS

import premium_progress as PP


def _write_played_raw(path, W, line_h, x0, x1, y, color, duration, fps=30):
    frames = int(np.ceil((duration + 1.0) * fps))
    base_alpha = np.zeros((line_h, W, 4), dtype=np.uint8)
    with open(path, "wb") as fh:
        for n in range(frames):
            t = n / float(fps)
            frac = max(0.0, min(1.0, t / max(duration, 1e-6)))
            xe = int(round(x0 + (x1 - x0) * frac))
            frame = base_alpha.copy()
            if xe > int(round(x0)):
                frame[:, int(round(x0)):xe, :3] = color
                frame[:, int(round(x0)):xe, 3] = 255
            fh.write(frame.tobytes())


def main(argv=None):
    ap = argparse.ArgumentParser(description="章节进度条叠加（按所选配色包换色）")
    ap.add_argument("--style-pack", choices=STYLE_PACKS, required=True, help="配色包；先向用户确认后再传")
    ap.add_argument("--input", required=True)
    ap.add_argument("--chapters", required=True)
    ap.add_argument("--output", default=None)
    ap.add_argument("--avatar", default=None, help="圆形游标 PNG 路径；默认按所选配色包")
    ap.add_argument("--font", default=None, help="保留统一 CLI 兼容；字重由预设锁定")
    ap.add_argument("--played-color", default="black@0.48", help=argparse.SUPPRESS)
    ap.add_argument("--position", default="top", help=argparse.SUPPRESS)
    ap.add_argument("--no-numbering", action="store_true")
    args = ap.parse_args(argv)
    if args.position != "top":
        sys.exit("章节进度条锁定为顶部，不支持 --position bottom")
    if args.played_color != "black@0.48":
        sys.exit("章节进度条样式锁定，不支持 --played-color")
    PP.set_style_pack(args.style_pack)
    if not args.avatar:
        args.avatar = DEFAULT_AVATARS[args.style_pack]

    from add_progress_bar import get_ffmpeg
    exe = get_ffmpeg()
    src = os.path.abspath(args.input)
    if not os.path.isfile(src):
        sys.exit("输入视频不存在: " + src)
    avatar_path = os.path.abspath(args.avatar)
    if not os.path.isfile(avatar_path):
        sys.exit("游标图片不存在: " + avatar_path)
    duration, W, H = probe(exe, src)
    chapters = parse_chapters(args.chapters, duration)
    if not args.no_numbering:
        chapters = auto_number(chapters)
    out = os.path.abspath(args.output or os.path.join(
        os.path.dirname(src), os.path.splitext(os.path.basename(src))[0] + "_%s章节进度条.mp4" % args.style_pack))
    if out == src:
        sys.exit("输出路径不能与输入视频相同")

    with tempfile.TemporaryDirectory(prefix="premium_bar_") as tmp:
        header, m, xs = PP.static_header(W, H, chapters, duration)
        header_path = os.path.join(tmp, "header.png")
        header.save(header_path)

        pill_paths = []
        for i, ((name, _), nx) in enumerate(zip(chapters, xs)):
            im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            PP.draw_active_pill(im, W, H, name, nx)
            path = os.path.join(tmp, "pill_%02d.png" % i)
            im.save(path)
            pill_paths.append(path)

        line_h = max(2, int(round(4 * m["sy"])))
        raw_path = os.path.join(tmp, "played.rgba")
        _write_played_raw(raw_path, W, line_h, m["x0"], m["x1"], m["y"], PP.COLOR_INK, duration)
        line_y = int(round(m["y"] - line_h / 2.0))
        av_size = m["avatar_px"]
        av_y = int(round(m["avatar_y"] - av_size / 2.0))

        # 输入顺序：0 视频，1 header 静态 PNG，2 已播横向 raw，3..N 当前章胶囊 PNG，最后同色系罗盘游标
        cmd = [exe, "-hide_banner", "-loglevel", "warning", "-y", "-i", src,
               "-loop", "1", "-framerate", "30", "-t", "%.3f" % duration, "-i", header_path,
               "-f", "rawvideo", "-pix_fmt", "rgba", "-s", "%dx%d" % (W, line_h), "-r", "30", "-i", raw_path]
        for p in pill_paths:
            cmd += ["-loop", "1", "-framerate", "30", "-t", "%.3f" % duration, "-i", p]
        av_idx = 3 + len(pill_paths)
        cmd += ["-loop", "1", "-framerate", "30", "-t", "%.3f" % duration, "-i", avatar_path]

        fc = (f"[0:v][1:v]overlay=0:0:format=auto[h0];"
              f"[2:v]format=rgba[pl];"
              f"[h0][pl]overlay=x=0:y={line_y}:enable='between(t,0,{duration:.3f})':eof_action=pass[h1];")
        cur = "h1"
        starts = [float(st) for _, st in chapters]
        for i, p in enumerate(pill_paths):
            idx = 3 + i
            s = starts[i]
            e = starts[i + 1] if i + 1 < len(starts) else duration
            fin = min(0.20, max(0.02, e - s))
            fout = min(0.20, max(0.02, e - s))
            nxt = "hp%d" % i
            fc += (f"[{idx}:v]format=rgba,fade=t=in:st={s:.3f}:d={fin:.3f}:alpha=1,"
                   f"fade=t=out:st={max(s, e - fout):.3f}:d={fout:.3f}:alpha=1[p{i}];"
                   f"[{cur}][p{i}]overlay=0:0:enable='between(t,{s:.3f},{e:.3f})':eof_action=pass[{nxt}];")
            cur = nxt
        x_expr = (f"max(0,min(main_w-overlay_w,{m['x0']:.1f}-overlay_w/2"
                  f"+(t/{duration:.3f})*({m['x1'] - m['x0']:.1f})))")
        fc += (f"[{av_idx}:v]scale={av_size}:{av_size},format=rgba[av];[{cur}][av]overlay=x='{x_expr}':y={av_y}:"
               f"enable='between(t,0,{duration:.3f})':eof_action=pass,format=yuv420p[v]")

        cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "0:a?",
                "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p",
                "-c:a", "copy", "-movflags", "+faststart", "-t", "%.3f" % duration, out]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            sys.exit("ffmpeg 渲染失败:\n" + p.stderr[-3000:])
    print("已生成:", out)


if __name__ == "__main__":
    main()
