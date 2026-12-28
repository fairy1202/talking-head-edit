#!/usr/bin/env python3
"""大头伸出（视频开头钩子）渲染器。

质感  ＝ 圆窗大头 + 粉色手绘粉笔描边（圆外同一画面压暗轻模糊）
撕纸感＝ 满屏米白撕纸 + 撕纸洞口 + 头顶探出纸面 + 撕纸白边（无墨线）

用法（独立出钩子片段，供调试）：
  python3 bighead.py --video /path/src.mp4 --style-pack 撕纸感 --end 5.5 --out hook.mp4
"""
import argparse
import glob
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
SWIFT_SRC = os.path.join(HERE, "personmask_batch.swift")

# ---- 1120/1080p 基准几何（按 min(W/1920, H/1080) 等比缩放）----
HEAD_TOP = 248.0        # 头顶发顶落点 y（1080p 基准，圆窗顶 392 上方 144px）
HEAD_W_TARGET = 650.0   # 缩放后头部（发丝最宽）目标宽度
CIRCLE_CY = 752.0       # 圆窗圆心 y
CIRCLE_R = 360.0        # 圆窗半径
UNCUT_Y = 588.0         # 未裁线：该行以上不参与圆形裁切（仅头部）
UNCUT_OFF = UNCUT_Y - HEAD_TOP   # 未裁线在头顶下方 340px

PINK = (244, 161, 181)          # 质感粉边
TORN_PAPER = (247, 244, 238)    # 暖白纸 #F7F4EE
TORN_CREAM = (241, 230, 216)    # 米白纸 #F1E6D8

S_MIN, S_MAX = 1.15, 2.20


# ------------------------------------------------------------------ ffmpeg
def _ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
        raise RuntimeError("找不到 ffmpeg（请安装 imageio-ffmpeg：python3 -m pip install imageio-ffmpeg）")


def _probe_size(exe, path):
    p = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, text=True)
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", p.stderr)
    if not m:
        raise RuntimeError("无法读取视频尺寸: " + path)
    return int(m.group(1)), int(m.group(2))


# ------------------------------------------------------------------ Vision 工具
def _swift_bin(log=print):
    if sys.platform != "darwin":
        raise RuntimeError("「大头伸出」需要 macOS Vision 人像分割，仅支持 macOS")
    if not os.path.isfile(SWIFT_SRC):
        raise RuntimeError("缺少人像分割工具: %s" % SWIFT_SRC)
    swiftc = shutil.which("swiftc")
    if not swiftc:
        raise RuntimeError("找不到 swiftc（需要 Xcode Command Line Tools，先执行 xcode-select --install）")
    src = open(SWIFT_SRC, "rb").read()
    h = hashlib.md5(src).hexdigest()[:10]
    cache = os.path.join(os.path.expanduser("~"), "Library", "Caches", "talking-head-edit")
    os.makedirs(cache, exist_ok=True)
    binp = os.path.join(cache, "personmask_batch_" + h)
    if os.path.isfile(binp) and os.access(binp, os.X_OK):
        return binp
    tmp = binp + ".build"
    log("  · 编译人像分割工具（首次需要几秒）…")
    p = subprocess.run([swiftc, "-O", SWIFT_SRC, "-o", tmp], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("编译人像分割工具失败:\n" + (p.stderr or p.stdout)[-2000:])
    os.replace(tmp, binp)
    return binp


# ------------------------------------------------------------------ 纹理 / 模糊辅助
def _smooth_noise(h, w, scale, amp, seed):
    r = np.random.default_rng(seed)
    scale = max(1.5, float(scale))
    sh, sw = max(2, int(round(h / scale))), max(2, int(round(w / scale)))
    small = r.normal(0, 1, (sh, sw)).astype(np.float32)
    img = Image.fromarray(((small + 3) / 6 * 255).clip(0, 255).astype(np.uint8))
    img = img.resize((w, h), Image.Resampling.BICUBIC)
    return (np.asarray(img, dtype=np.float32) / 255.0 - 0.5) * 2 * amp


def _paper_surface(w, h, base, seed):
    rng = np.random.default_rng(seed)
    k = max(0.25, w / 1920.0)
    arr = np.zeros((h, w, 3), dtype=np.float32)
    arr[..., 0], arr[..., 1], arr[..., 2] = base
    grain = rng.normal(0, 1.7, (h, w)).astype(np.float32)
    s = lambda px: max(2.0, px * k)
    pulp = (_smooth_noise(h, w, s(18), 2.6, seed + 11) + _smooth_noise(h, w, s(60), 4.6, seed + 22)
            + _smooth_noise(h, w, s(160), 3.4, seed + 33))
    warp = _smooth_noise(h, w, s(90), 6.0, seed + 44)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cr = _smooth_noise(h, w, s(70), 5.2, seed + 55) * np.cos(
        ((xx / k) * 0.004 + (yy / k) * 0.012) + warp * 0.25)
    arr += (grain + pulp + cr)[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _paper_bg(w, h):
    base = _paper_surface(w, h, TORN_CREAM, 301)
    arr = np.asarray(base).astype(np.float32)
    arr[..., 0] *= 1.012
    arr[..., 2] *= 0.972
    g = np.random.default_rng(308).normal(0, 2.2, (h, w)).astype(np.float32)
    arr += g[..., None]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    v = 1.0 - 0.035 * (((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
    arr = arr * v[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _blur(a, radius, half=True):
    """浮点 0..1 单通道高斯模糊；half=True 时在半分辨率做（大半径用，快 4 倍）。"""
    if radius <= 0.05:
        return np.clip(a, 0, 1).astype(np.float32)
    H, W = a.shape
    u8 = (np.clip(a, 0, 1) * 255).astype(np.uint8)
    if half and min(W, H) >= 64 and radius >= 1.5:
        im = Image.fromarray(u8).resize((max(1, W // 2), max(1, H // 2)), Image.Resampling.BILINEAR)
        im = im.filter(ImageFilter.GaussianBlur(max(0.3, radius * 0.5)))
        im = im.resize((W, H), Image.Resampling.BILINEAR)
    else:
        im = Image.fromarray(u8).filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(im).astype(np.float32) / 255.0


def _dilate_full(a, r):
    """全分辨率解析阈值膨胀（小半径用，边缘准确）。"""
    if r <= 0.5:
        return np.clip(a, 0, 1).astype(np.float32)
    sigma = max(1.0, r * 0.5)
    b = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8), "L")
    b = b.filter(ImageFilter.GaussianBlur(sigma))
    v = np.asarray(b).astype(np.float32) / 255.0
    thr = 0.5 * (1.0 - math.erf(r / (sigma * math.sqrt(2.0))))
    return np.clip((v - thr) / 0.22, 0, 1).astype(np.float32)


def _dilate(a, r):
    """半分辨率解析阈值膨胀（描边/白边 16–64px 大半径用）。"""
    if r <= 0.5:
        return np.clip(a, 0, 1).astype(np.float32)
    H, W = a.shape
    small = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).resize(
        (max(1, W // 2), max(1, H // 2)), Image.Resampling.BILINEAR)
    r2 = r * 0.5
    sigma = max(1.0, r2 * 0.5)
    b = small.filter(ImageFilter.GaussianBlur(sigma))
    v = np.asarray(b).astype(np.float32) / 255.0
    thr = 0.5 * (1.0 - math.erf(r2 / (sigma * math.sqrt(2.0))))
    out = np.clip((v - thr) / 0.22, 0, 1)
    back = Image.fromarray((out * 255).astype(np.uint8)).resize((W, H), Image.Resampling.BILINEAR)
    return np.asarray(back).astype(np.float32) / 255.0


def _torn_radius_lut(base_r, seed, n=2048):
    rng = np.random.default_rng(seed)
    k = base_r / 368.0
    th = np.linspace(0, 2 * math.pi, n, endpoint=False)
    rad = np.full(n, base_r, dtype=np.float64)
    for freq, amp in ((3, 7.0), (7, 4.2), (13, 2.6), (29, 1.5), (61, 0.9), (127, 0.6)):
        rad += amp * k * np.sin(freq * th + rng.uniform(0, 2 * math.pi))
    fine = rng.normal(0, 1.0, n)
    fine = np.convolve(fine, np.ones(3) / 3, mode="same")
    rad += fine * 2.8 * k
    spikes = rng.choice([-1, 0, 1], size=n, p=[0.01, 0.98, 0.01])
    rad += spikes * rng.uniform(2.0, 5.0, n) * k
    return rad


def _torn_hole_masks(w, h, cx, cy, base_r, seed=39):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    theta = np.arctan2(dy, dx) % (2 * math.pi)
    lut = _torn_radius_lut(base_r, seed)
    idx = (theta / (2 * math.pi) * len(lut)).astype(np.int32) % len(lut)
    rad = lut[idx].astype(np.float32)
    dist = np.sqrt(dx * dx + dy * dy)
    hole = np.clip((rad - dist) / max(0.8, 1.4 * (base_r / 368.0)) + 0.5, 0, 1).astype(np.float32)
    return hole, rad, dist


def _scale_into(im, S, ox, oy, W, H, resample=Image.Resampling.LANCZOS):
    """把整帧按 S 放大、平移 (ox,oy) 贴到 W×H 画布（画布外裁掉），RGB/RGBA 均可。"""
    rgba = (im.mode == "RGBA")
    x0 = max(0, int(math.floor(-ox / S)))
    y0 = max(0, int(math.floor(-oy / S)))
    x1 = min(im.width, int(math.ceil((W - ox) / S)))
    y1 = min(im.height, int(math.ceil((H - oy) / S)))
    mode = im.mode
    canvas = Image.new(mode, (W, H), (0, 0, 0, 0) if rgba else (0, 0, 0))
    if x1 <= x0 or y1 <= y0:
        return canvas
    crop = im.crop((x0, y0, x1, y1))
    nw, nh = max(1, int(round((x1 - x0) * S))), max(1, int(round((y1 - y0) * S)))
    rs = crop.resize((nw, nh), resample)
    dx, dy = int(round(ox + x0 * S)), int(round(oy + y0 * S))
    sx, sy = max(0, -dx), max(0, -dy)
    cx, cy = max(0, dx), max(0, dy)
    w, h = min(nw - sx, W - cx), min(nh - sy, H - cy)
    if w > 0 and h > 0:
        piece = rs.crop((sx, sy, sx + w, sy + h))
        if rgba:
            canvas.alpha_composite(piece, (cx, cy))
        else:
            canvas.paste(piece, (cx, cy))
    return canvas


# ------------------------------------------------------------------ 逐帧合成
class HookRenderer:
    def __init__(self, W, H, style_pack, S, ox, oy):
        self.W, self.H = W, H
        self.style_pack = style_pack
        self.torn = (style_pack == "撕纸感")
        self.S, self.ox, self.oy = S, ox, oy
        sc = min(W / 1920.0, H / 1080.0)
        self.sc = sc
        self.cx, self.cy, self.r = W / 2.0, CIRCLE_CY * sc, CIRCLE_R * sc
        self.uncut = UNCUT_Y * sc
        yy = np.arange(H, dtype=np.float32)[:, None]
        xx = np.arange(W, dtype=np.float32)[None, :]
        self.yy, self.xx = yy, xx
        dist = np.sqrt((xx - self.cx) ** 2 + (yy - self.cy) ** 2)
        soft = max(1.2, 1.6 * sc)
        self.cm = np.clip((self.r - dist) / soft + 0.5, 0, 1).astype(np.float32)
        self.above = (yy < self.uncut).astype(np.float32)
        self.ramp_stroke = np.clip((self.uncut + 30 * sc - yy) / (44.0 * sc), 0, 1).astype(np.float32)
        self.prev_raw = None
        # 粉笔颗粒
        self.n_low = _smooth_noise(H, W, max(2, int(round(90 * sc))), 1.0, 72)
        self.n_mid = _smooth_noise(H, W, max(2, int(round(26 * sc))), 1.0, 73)
        self.n_fine = np.random.default_rng(74).normal(0, 1, (H, W)).astype(np.float32)
        if self.torn:
            self._init_torn()

    def _init_torn(self):
        H, W, sc, cx, cy, r = self.H, self.W, self.sc, self.cx, self.cy, self.r
        hole, rad, dist = _torn_hole_masks(W, H, cx, cy, r + 8 * sc, seed=39)
        self.hole = hole
        paper = _paper_bg(W, H)
        parr = np.asarray(paper).astype(np.float32)
        rim = np.exp(-((dist - rad) / (5.0 * sc)) ** 2) * (1 - hole)
        parr = parr + 26.0 * rim[..., None]
        ring_sh = _blur(1 - hole, 10.0 * sc, half=True)
        rs = ring_sh * (1 - hole)
        parr = parr * (1 - 0.10 * rs[..., None])
        self.paper2 = Image.fromarray(np.clip(parr, 0, 255).astype(np.uint8), "RGB")
        self.hole_L = Image.fromarray((np.clip(hole, 0, 1) * 255).astype(np.uint8), "L")
        inner_shadow = np.clip(_blur(hole, 22.0 * sc, half=True) - hole, 0, 1)
        self.content_mult = (1.0 - 0.58 * inner_shadow).astype(np.float32)[..., None]
        self.not_hole = (1 - hole).astype(np.float32)[..., None]
        self.halo_n = (_smooth_noise(H, W, max(2, int(round(7 * sc))), 1.0, 98)
                       + 0.6 * _smooth_noise(H, W, max(2, int(round(19 * sc))), 1.0, 99)
                       + 0.35 * _smooth_noise(H, W, max(2, int(round(3 * sc))), 1.0, 100)).astype(np.float32)
        self.halo_tex = np.asarray(_paper_surface(W, H, TORN_PAPER, 102)).astype(np.float32)
        self.yramp = np.clip((self.uncut + 6 * sc - self.yy) / (44.0 * sc), 0, 1).astype(np.float32)

    def process(self, frame, mask_img):
        W, H, S, ox, oy, sc = self.W, self.H, self.S, self.ox, self.oy, self.sc
        raw = np.asarray(mask_img.resize((W, H), Image.Resampling.LANCZOS)).astype(np.float32) / 255.0
        # 时间平滑：抑制 Vision 逐帧抖动（静态噪声用固定种子，轮廓不闪）
        prev = self.prev_raw
        raw = raw if prev is None else (0.62 * raw + 0.38 * prev)
        self.prev_raw = raw
        a = (raw > 0.60).astype(np.float32)
        # 内缩 5px，去掉抠像边缘带出的亮背景白边
        a = 1.0 - _dilate_full(1.0 - a, 5.0 * sc)
        a = _blur(a, 1.0 * sc, half=False)
        # 发丝边缘压暗去白边：只作用于抠像内部靠近轮廓的一圈
        d = _blur(a, 3.2 * sc, half=(sc < 0.8))
        rim = np.clip((d - 0.5) / 0.30, 0, 1)
        factor = np.where(a > 0.5, 0.50 + 0.50 * rim, 1.0).astype(np.float32)
        arr = np.asarray(frame).astype(np.float32) * factor[..., None]
        cut_rgb = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
        cut = cut_rgb.convert("RGBA")
        cut.putalpha(Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)))
        cutout = _scale_into(cut, S, ox, oy, W, H)
        vis = np.asarray(cutout.getchannel("A")).astype(np.float32) / 255.0
        content = _scale_into(frame, S, ox, oy, W, H)
        if self.torn:
            return self._torn(cutout, vis, content)
        return self._quality(cutout, vis, content)

    # ---- 质感：粉边 ----
    def _quality(self, cutout, vis, content):
        W, H, sc = self.W, self.H, self.sc
        # 圆外背景：同一缩放画面压暗 + 轻模糊（与圆内画面对齐，不出现重影）
        bw, bh = max(2, W // 4), max(2, H // 4)
        small = content.resize((bw, bh), Image.Resampling.BILINEAR)
        small = ImageEnhance.Brightness(small).enhance(0.15)
        small = small.filter(ImageFilter.GaussianBlur(max(0.5, 13.0 * sc / 4.0)))
        dark = np.asarray(small.resize((W, H), Image.Resampling.BICUBIC)).astype(np.float32)
        cm = self.cm[..., None]
        comp = dark * (1 - cm) + np.asarray(content).astype(np.float32) * cm
        canvas = Image.fromarray(np.clip(comp, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
        # 抠像大头：圆内 + 未裁线以上不裁切
        vis = vis * np.maximum(self.cm, self.above)
        cut = cutout.copy()
        cut.putalpha(Image.fromarray((np.clip(vis, 0, 1) * 255).astype(np.uint8)))
        canvas.alpha_composite(cut)
        canvas.alpha_composite(self._chalk(vis))
        return canvas.convert("RGB")

    def _chalk(self, vis):
        W, H, sc = self.W, self.H, self.sc
        outer = (_dilate(vis, 64.0 * sc) > 0.5).astype(np.float32)
        inner = (_dilate(vis, 18.0 * sc) > 0.5).astype(np.float32)
        band = np.clip(outer - inner, 0, 1)
        band = _blur(band, 2.2 * sc, half=False)
        tex = 0.62 + 0.38 * self.n_mid + 0.24 * self.n_low + 0.30 * self.n_fine
        a = band * np.clip(tex, 0, 1)
        a = np.clip((a - 0.14) / 0.52, 0, 1)
        a = a * (242.0 / 255.0) * self.ramp_stroke
        a_img = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8), "L").filter(
            ImageFilter.GaussianBlur(max(0.4, 0.9 * sc)))
        rgba = Image.new("RGBA", (W, H), PINK + (0,))
        rgba.putalpha(a_img)
        return rgba

    # ---- 撕纸感：白边 ----
    def _torn(self, cutout, vis, content):
        W, H, sc = self.W, self.H, self.sc
        arr = np.asarray(content).astype(np.float32) * self.content_mult
        content_dark = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
        canvas = self.paper2.copy().convert("RGBA")
        canvas.paste(content_dark, (0, 0), self.hole_L)
        # 抠像大头：洞口内是原画面，越出洞口压在纸面上；未裁线以上不裁切
        vis = vis * np.maximum(self.hole, self.above)
        # 头在纸面上的柔和投影（只落在纸上）
        vh = _blur(vis, 14.0 * sc, half=True)
        dy = int(round(10 * sc))
        sh = np.zeros_like(vh)
        if dy > 0:
            sh[dy:, :] = vh[:-dy, :]
        else:
            sh = vh
        sa = np.clip(sh * 0.55 * self.not_hole[..., 0], 0, 1)
        shadow = Image.new("RGBA", (W, H), (20, 15, 10, 0))
        shadow.putalpha(Image.fromarray((sa * 255).astype(np.uint8)))
        canvas.alpha_composite(shadow)
        cut = cutout.copy()
        cut.putalpha(Image.fromarray((np.clip(vis, 0, 1) * 255).astype(np.uint8)))
        canvas.alpha_composite(cut)
        canvas.alpha_composite(self._halo(vis))
        return canvas.convert("RGB")

    def _halo(self, vis):
        W, H, sc = self.W, self.H, self.sc
        outer = _dilate(vis, 44.0 * sc)
        inner = (_dilate(vis, 8.0 * sc) > 0.5).astype(np.float32)
        outer_rag = ((outer + 0.22 * self.halo_n) > 0.5).astype(np.float32)
        band = np.clip(outer_rag - inner, 0, 1)
        band = _blur(band, 1.0 * sc, half=False) * self.yramp
        rgba = Image.fromarray(np.dstack([self.halo_tex, band * 255.0]).clip(0, 255).astype(np.uint8), "RGBA")
        # 白边投影
        dy = int(round(8 * sc))
        sh = np.zeros_like(band)
        if dy > 0:
            sh[dy:] = band[:-dy]
        else:
            sh = band
        sha = _blur(sh, 9.0 * sc, half=True) * 0.35
        shadow = Image.new("RGBA", (W, H), (20, 15, 10, 0))
        shadow.putalpha(Image.fromarray((np.clip(sha, 0, 1) * 255).astype(np.uint8)))
        return Image.alpha_composite(shadow, rgba)


# ------------------------------------------------------------------ 锚点
def _read_anchors(frames, masks_dir, faces, W, H):
    """从抽样帧取头顶点 y、头部宽度（发丝最宽）、头部中心 x，中位数防抖。"""
    n = len(frames)
    picks = sorted(set(int(round(k * (n - 1) / 4.0)) for k in range(5))) if n > 1 else [0]
    tops, widths, cxs = [], [], []
    for i in picks:
        mp = os.path.join(masks_dir, "m_%05d.png" % i)
        if not os.path.isfile(mp):
            continue
        a = np.asarray(Image.open(mp).convert("L").resize((W, H), Image.Resampling.BILINEAR)).astype(np.float32) / 255.0
        a = a > 0.6
        rows = a.sum(axis=1)
        ys = np.where(rows >= max(4, int(round(W * 0.004))))[0]
        if len(ys) == 0:
            continue
        top = int(ys[0])
        face = faces.get(str(i)) if isinstance(faces, dict) else None
        if face is None and isinstance(faces, list) and i < len(faces):
            face = faces[i]
        if face:
            fx, fy, fw, fh = [float(v) for v in face]
            fcx = fx + fw / 2.0
            y_end = min(H - 1, int(round(fy + fh * 0.55)))
        else:
            fcx = None
            y_end = min(H - 1, top + int(round(0.26 * H)))
        if fcx is None:
            yy2, xx2 = np.where(a[top:min(H, top + int(round(0.25 * H)))])
            if len(xx2) == 0:
                continue
            fcx = float(np.median(xx2))
        band = a[top:max(top + 1, y_end + 1)]
        ws = []
        for r in band[::4]:
            xw = np.where(r)[0]
            if len(xw):
                ws.append(xw[-1] - xw[0] + 1)
        if not ws:
            continue
        tops.append(float(top))
        widths.append(float(np.percentile(ws, 95)))
        cxs.append(float(fcx))
    if not tops:
        return None
    return float(np.median(tops)), float(np.median(widths)), float(np.median(cxs))


def _transform(anchors, W, H):
    top, head_w, head_cx = anchors
    sc = min(W / 1920.0, H / 1080.0)
    S = min(S_MAX, max(S_MIN, (HEAD_W_TARGET * sc) / max(1.0, head_w)))
    ox = W / 2.0 - S * head_cx
    oy = HEAD_TOP * sc - S * top
    return S, ox, oy, sc


# ------------------------------------------------------------------ 入口
def render_hook(src, out_path, style_pack, end, W, H, work, fps=30, max_frames=None, log=print):
    """生成 [0, end] 的大头伸出钩子片段（opaque H.264 mp4，30fps，无音轨）。
    返回 (out_path, 片段时长秒)。"""
    exe = _ffmpeg()
    end = max(0.1, float(end))
    N = max(1, int(round(end * fps)))
    if max_frames:
        N = min(N, int(max_frames))
    hd = os.path.join(work, "hook")
    fdir = os.path.join(hd, "frames")
    mdir = os.path.join(hd, "masks")
    odir = os.path.join(hd, "out")
    for d in (fdir, mdir, odir):
        os.makedirs(d, exist_ok=True)
    cmd = [exe, "-y", "-v", "error", "-i", src, "-vf", "fps=%d,scale=%d:%d" % (fps, W, H),
           "-frames:v", str(N), "-start_number", "0", os.path.join(fdir, "f_%05d.png")]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("大头伸出抽帧失败:\n" + p.stderr[-1500:])
    frames = sorted(glob.glob(os.path.join(fdir, "f_*.png")))
    n = len(frames)
    if n == 0:
        raise RuntimeError("大头伸出抽帧为空")
    log("  · 大头伸出：逐帧人像分割（%d 帧）…" % n)
    binp = _swift_bin(log)
    faces_path = os.path.join(hd, "faces.json")
    p = subprocess.run([binp, fdir, mdir, faces_path], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("人像分割失败:\n" + (p.stderr or p.stdout)[-1500:])
    try:
        faces = json.load(open(faces_path, encoding="utf-8"))
    except Exception:
        faces = {}
    anchors = _read_anchors(frames, mdir, faces, W, H)
    if anchors is None:
        raise RuntimeError("大头伸出：没有在画面里检测到人物，无法抠像")
    top, head_w, head_cx = anchors
    S, ox, oy, sc = _transform(anchors, W, H)
    log("  · 大头伸出构图：头顶 y=%.0f、头宽 %.0f → 放大 %.2f×，圆窗 (%d,%d) r=%d" % (
        top, head_w, S, int(round(W / 2.0)), int(round(CIRCLE_CY * sc)), int(round(CIRCLE_R * sc))))
    rnd = HookRenderer(W, H, style_pack, S, ox, oy)
    t0 = time.time()
    for i, fp in enumerate(frames):
        frame = Image.open(fp).convert("RGB")
        mp = os.path.join(mdir, "m_%05d.png" % i)
        mask = Image.open(mp).convert("L") if os.path.isfile(mp) else Image.new("L", (W, H), 0)
        out = rnd.process(frame, mask)
        out.save(os.path.join(odir, "o_%05d.png" % i))
        if (i + 1) % 15 == 0 or i + 1 == n:
            el = time.time() - t0
            log("  · 大头伸出合成 %d/%d 帧（%.0fs，约 %.2fs/帧）" % (i + 1, n, el, el / (i + 1)))
    cmd = [exe, "-y", "-v", "error", "-framerate", str(fps), "-i", os.path.join(odir, "o_%05d.png"),
           "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", out_path]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("大头伸出片段编码失败:\n" + p.stderr[-1500:])
    return out_path, n / float(fps)


def main():
    ap = argparse.ArgumentParser(description="大头伸出（开头钩子）独立渲染，调试用")
    ap.add_argument("--video", required=True)
    ap.add_argument("--style-pack", choices=("质感", "撕纸感"), default="质感")
    ap.add_argument("--end", type=float, default=5.0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-frames", type=int, default=None)
    a = ap.parse_args()
    exe = _ffmpeg()
    W, H = _probe_size(exe, a.video)
    work = tempfile.mkdtemp(prefix="bighead_")
    try:
        out, dur = render_hook(a.video, os.path.abspath(a.out), a.style_pack, a.end, W, H, work,
                               max_frames=a.max_frames)
        print("已输出: %s（%s，%.2fs，%dx%d）" % (out, a.style_pack, dur, W, H))
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
