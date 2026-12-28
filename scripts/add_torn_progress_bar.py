#!/usr/bin/env python3
"""撕纸感风格包：顶部齐平、仅下缘毛边的章节进度条＋黑线圆点＋卡通头像游标。"""
import argparse
import math
import os
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from add_progress_bar import (
    DEFAULT_AVATAR,
    auto_number,
    find_font,
    get_ffmpeg,
    parse_chapters,
    probe,
)

# 1920x1080 基准设计尺寸；其余分辨率按宽度等比缩放
W0 = 1920
H0 = 172                 # 纸带 116 + 纤维/投影余量
BAND_H = 116.0
PAPER = (247.0, 244.0, 238.0)
LEFT, RIGHT = 42.0, 1768.0   # 右端留出总时长文字的位置
LINE_Y, LINE_W = 72.0, 6.0
CUR_BOX_Y0, CUR_BOX_Y1 = 8, 44
AVATAR_SIZE = 56
CURSOR_PAD = 16
FONT_BOLD_CANDIDATES = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]


def find_bold_font():
    for f in FONT_BOLD_CANDIDATES:
        if os.path.exists(f):
            return f
    return find_font()


def fractal_edge(width, base, seed=0, sign=1):
    """Natural torn paper edge: broad waves + small irregular notches + fine fibers."""
    r = np.random.default_rng(seed)
    x = np.arange(width, dtype=np.float64)
    y = np.full(width, base, dtype=np.float64)
    for freq, amp in [(1.7, 5.5), (4.3, 3.4), (11.0, 2.1), (29.0, 1.1)]:
        phase = r.uniform(0, 2 * math.pi)
        y += amp * np.sin(2 * math.pi * freq * x / width + phase)
    fine = r.normal(0, 1.0, width)
    fine = np.convolve(fine, np.array([0.25, 0.5, 0.25]), mode="same")
    y += fine * 1.8
    spikes = r.choice([-1, 0, 1], size=width, p=[0.009, 0.982, 0.009])
    y += sign * spikes * r.uniform(2.0, 4.0, width)
    return y


def smooth_noise(h, w, scale, amp, seed):
    r = np.random.default_rng(seed)
    small = r.normal(0, 1, (max(2, h // scale), max(2, w // scale))).astype(np.float32)
    img = Image.fromarray(((small + 3) / 6 * 255).clip(0, 255).astype(np.uint8))
    img = img.resize((w, h), Image.Resampling.BICUBIC)
    return (np.array(img, dtype=np.float32) / 255.0 - 0.5) * 2 * amp


def make_paper(ybot):
    """Top edge flush at y=0; only lower edge is torn with fibers."""
    rng = np.random.default_rng(20261227)
    h = H0
    yy, xx = np.mgrid[0:h, 0:W0]
    bot = ybot[None, :]
    alpha = np.where(yy <= bot, np.clip(bot - yy + 0.5, 0, 1), 0.0)
    base = np.zeros((h, W0, 3), dtype=np.float32)
    base[..., 0], base[..., 1], base[..., 2] = PAPER
    grain = rng.normal(0, 1.8, (h, W0)).astype(np.float32)
    pulp = (
        smooth_noise(h, W0, 18, 2.8, 11)
        + smooth_noise(h, W0, 60, 5.0, 22)
        + smooth_noise(h, W0, 160, 3.6, 33)
    )
    warp = smooth_noise(h, W0, 90, 6.0, 44)
    crease = smooth_noise(h, W0, 70, 5.5, 55) * np.cos(
        (xx * 0.004 + yy * 0.012) + warp * 0.25
    )
    d_bot = np.clip((bot - yy) / 14.0, 0, 1)
    base += (grain + pulp + crease - 7.0 * (1 - d_bot))[..., None]
    rgba = np.dstack([np.clip(base, 0, 255), alpha * 255]).astype(np.uint8)
    paper = Image.fromarray(rgba, "RGBA")

    fib = Image.new("RGBA", (W0, h), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fib)
    for x in range(0, W0, 2):
        edge_y = ybot[x]
        if rng.random() < 0.42:
            length = rng.uniform(1.0, 3.8)
            dx = rng.uniform(-2.0, 2.0)
            c = int(rng.integers(228, 252))
            fd.line(
                [(x, edge_y), (x + dx, edge_y + length)],
                fill=(c, c - 3, c - 7, int(rng.integers(60, 145))),
                width=1,
            )
    return Image.alpha_composite(paper, fib), alpha


def paper_base(font, font_time, duration):
    """Static paper strip: torn lower edge + soft shadow + grey track + total time."""
    ybot = fractal_edge(W0, BAND_H, seed=9, sign=-1)
    paper, alpha = make_paper(ybot)
    mask = Image.fromarray((alpha * 255).astype(np.uint8), "L")

    shadow = Image.new("RGBA", (W0, H0), (0, 0, 0, 0))
    shadow.paste(Image.new("RGBA", (W0, paper.height), (28, 22, 15, 130)), (0, 0), mask)
    shadow = shadow.filter(ImageFilter.GaussianBlur(12))
    lifted = Image.new("RGBA", (W0, H0), (0, 0, 0, 0))
    lifted.alpha_composite(shadow, (0, 9))
    canvas = lifted
    canvas.alpha_composite(paper, (0, 0))

    draw = ImageDraw.Draw(canvas)
    draw.line([(LEFT, LINE_Y), (RIGHT, LINE_Y)], fill=(214, 209, 202, 255), width=int(LINE_W))
    mm, ss = divmod(int(round(duration)), 60)
    draw.text(
        (RIGHT + 80, LINE_Y - 12), f"{mm}:{ss:02d}", font=font_time,
        fill=(148, 143, 136, 255), anchor="ra",
    )
    return canvas


def chapter_layer(base, chapters, cur_idx, t, font, font_bold, xs):
    """Static per-chapter layer: played line up to chapter start, labels, dots."""
    canvas = base.copy()
    draw = ImageDraw.Draw(canvas)
    x_start = xs[cur_idx]
    draw.line(
        [(LEFT, LINE_Y), (x_start, LINE_Y)],
        fill=(16, 16, 16, 255), width=int(LINE_W),
    )
    for i, (name, s) in enumerate(chapters):
        lx = xs[i]
        is_cur = (i == cur_idx)
        tw = draw.textbbox((0, 0), name, font=font_bold if is_cur else font)[2]
        if is_cur:
            box = (lx - 20, CUR_BOX_Y0, lx + tw + 22, CUR_BOX_Y1)
            draw.rounded_rectangle(
                box, radius=18, fill=(255, 253, 249, 200),
                outline=(202, 196, 187, 225), width=2,
            )
            draw.text((lx, 14), name, font=font_bold, fill=(24, 23, 22, 255))
        else:
            draw.text((lx, 18), name, font=font, fill=(92, 88, 83, 235))
    for i, (_, s) in enumerate(chapters):
        r = 10 if i == 0 else (7 if s <= t else 5)
        col = (14, 14, 14, 255) if s <= t else (38, 38, 38, 255)
        draw.ellipse((xs[i] - r, LINE_Y - r, xs[i] + r, LINE_Y + r), fill=col)
    return canvas


def cursor_image(avatar_path):
    av = Image.open(avatar_path).convert("RGBA").resize(
        (AVATAR_SIZE, AVATAR_SIZE), Image.Resampling.LANCZOS
    )
    size = AVATAR_SIZE + 2 * CURSOR_PAD
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sh = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    m = Image.new("L", (AVATAR_SIZE, AVATAR_SIZE), 0)
    ImageDraw.Draw(m).ellipse((8, 8, AVATAR_SIZE - 8, AVATAR_SIZE - 8), fill=255)
    sh.paste((24, 18, 12, 85), (CURSOR_PAD, CURSOR_PAD + 5), m)
    sh = sh.filter(ImageFilter.GaussianBlur(6))
    canvas = Image.alpha_composite(canvas, sh)
    canvas.alpha_composite(av, (CURSOR_PAD, CURSOR_PAD))
    return canvas


def played_bar_raw(path, width, height, left_px, right_px, duration, fps=30):
    """预生成随播放生长的已播黑线 RGBA 条，供 ffmpeg 直接叠加。

    不使用 scale/drawbox 的宽度表达式（实测不会随帧时间增长），也不用逐像素 geq
    （在这台机器上过慢）；numpy 只写 1920×6 级别的小条，全片约几百 MB 临时文件，
    生成只要几秒，ffmpeg 直接按固定尺寸 RGBA 视频叠加。
    """
    frames = int(math.ceil((duration + 2.0) * fps))
    x_start = int(round(left_px))
    span = right_px - left_px
    base = np.zeros((height, width, 4), dtype=np.uint8)
    base[:, :, 0:3] = 16
    with open(path, "wb") as fh:
        for n in range(frames):
            t = n / float(fps)
            played = min(1.0, max(0.0, t / max(duration, 1e-6)))
            x_end = min(width, int(math.ceil(left_px + played * span)))
            frame = base.copy()
            if x_end > x_start:
                frame[:, x_start:x_end, 3] = 255
            fh.write(frame.tobytes())


def main(argv=None):
    ap = argparse.ArgumentParser(description="按撕纸感风格包给视频添加章节进度条")
    ap.add_argument("--input", required=True, help="输入视频路径")
    ap.add_argument("--chapters", required=True, help="章节: '名称:起始秒,...' 或 '@chapters.json'")
    ap.add_argument("--output", help="输出视频路径，默认在输入同目录追加 _撕纸感章节进度条.mp4")
    ap.add_argument("--avatar", default=DEFAULT_AVATAR, help="圆形卡通头像 PNG 路径")
    ap.add_argument("--font", help="中文字体文件路径")
    ap.add_argument("--no-numbering", action="store_true", help="关闭自动章节编号")
    args = ap.parse_args(argv)

    exe = get_ffmpeg()
    src = os.path.abspath(args.input)
    if not os.path.exists(src):
        sys.exit("输入视频不存在: " + src)
    avatar = os.path.abspath(args.avatar)
    if not os.path.exists(avatar):
        sys.exit("头像图片不存在: " + avatar)

    duration, vw, vh = probe(exe, src)
    chapters = parse_chapters(args.chapters, duration)
    if not args.no_numbering:
        chapters = auto_number(chapters)
    font_path = args.font or find_font()
    bold_path = find_bold_font()
    font = ImageFont.truetype(font_path, 21)
    font_bold = ImageFont.truetype(bold_path, 22)
    font_time = ImageFont.truetype(font_path, 20)
    sf = vw / W0
    layer_h = round(H0 * sf)
    line_w = max(1, round(LINE_W * sf))
    cursor_y = round(LINE_Y * sf - (CURSOR_PAD + AVATAR_SIZE / 2) * sf)

    starts = [s for _, s in chapters]
    ends = starts[1:] + [duration + 1.0]
    xs = [LEFT + (s / duration) * (RIGHT - LEFT) for s in starts]
    span = RIGHT - LEFT

    out = args.output or os.path.join(
        os.path.dirname(src),
        os.path.splitext(os.path.basename(src))[0] + "_撕纸感章节进度条.mp4",
    )
    out = os.path.abspath(out)

    with tempfile.TemporaryDirectory(prefix="torn_chapter_bar_") as tmp:
        base = paper_base(font, font_time, duration)
        layer_paths = []
        for i, (_, s) in enumerate(chapters):
            layer = chapter_layer(base, chapters, i, s, font, font_bold, xs)
            if abs(sf - 1.0) > 1e-6:
                layer = layer.resize((vw, layer_h), Image.Resampling.LANCZOS)
            p = os.path.join(tmp, f"bar_{i:02d}.png")
            layer.save(p)
            layer_paths.append(p)
        cur = cursor_image(avatar)
        if abs(sf - 1.0) > 1e-6:
            cur = cur.resize((max(2, round(cur.width * sf)), max(2, round(cur.height * sf))),
                             Image.Resampling.LANCZOS)
        cursor_path = os.path.join(tmp, "cursor.png")
        cur.save(cursor_path)

        # 已播黑线：预生成 RGBA 条（numpy 写，固定尺寸小条），避免 ffmpeg 宽度表达式不生效
        played_raw = os.path.join(tmp, "played_bar.rgba")
        played_bar_raw(played_raw, vw, line_w, LEFT * sf, RIGHT * sf, duration)

        # Build filter graph: chapter paper strip + growing black line + moving avatar
        inputs = ["-i", src]
        for p in layer_paths:
            inputs += ["-loop", "1", "-framerate", "30", "-i", p]
        inputs += ["-i", cursor_path]
        cursor_idx = 1 + len(layer_paths)
        played_idx = cursor_idx + 1
        inputs += [
            "-f", "rawvideo", "-pix_fmt", "rgba", "-s", "%dx%d" % (vw, line_w),
            "-r", "30", "-i", played_raw,
        ]

        fc = ["[0:v]format=rgba[v0]"]
        prev = "v0"
        for i, (_, s) in enumerate(chapters):
            idx = 1 + i
            en = f"gte(t,{s:.3f})*lt(t,{ends[i]:.3f})"
            nxt = f"c{i}"
            # 首段纸带 0.30s 淡入；后续章节纸带 0.20s 淡入覆盖前一段，
            # 胶囊与圆点在当前 chapter 切换时平滑交叉淡变，不硬跳
            fade_in = 0.30 if i == 0 else 0.20
            fc.append(
                f"[{idx}:v]format=rgba,fade=t=in:st=0:d={fade_in:.2f}:alpha=1[lay{i}];"
                f"[{prev}][lay{i}]overlay=0:0:eof_action=repeat:enable='{en}'[{nxt}]"
            )
            prev = nxt

        # 已播黑线画在所有章节纸带之上、头像之下；RGBA 条自带逐帧长度
        line_y = round((LINE_Y - LINE_W / 2) * sf)
        fc.append(
            f"[{prev}][{played_idx}:v]overlay=x=0:y={line_y}:eof_action=repeat[played]"
        )
        prev = "played"
        x_expr = (
            f"max(0,min(main_w-overlay_w,"
            f"({LEFT:.2f}+t/{duration:.3f}*{span:.2f})*{sf:.5f}-overlay_w/2))"
        )
        fc.append(
            f"[{prev}][{cursor_idx}:v]overlay=x='{x_expr}':y={cursor_y}:"
            f"eof_action=repeat,format=yuv420p[v]"
        )
        cmd = [
            exe, "-hide_banner", "-loglevel", "warning", "-y",
            *inputs,
            "-filter_complex", ";".join(fc),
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
