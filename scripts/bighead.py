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

# ---- 1080p 基准几何（按 min(W/1920, H/1080) 等比缩放）----
HEAD_TOP = 248.0        # 头顶发顶落点 y（1080p 基准）
HEAD_W_TARGET = 560.0   # 缩放后头部（发丝最宽）目标宽度
CIRCLE_CY = 650.0       # 圆窗圆心 y（有锚点时按未裁线动态对齐洞口底边）
CIRCLE_R = 380.0        # 圆窗半径
HOLE_LIP = 28.0         # 洞口底边相对未裁线上移量（撕纸毛边余量 + 洞底对齐）
SHOULDER_PAD = 0.12     # 未裁线（肩膀露出量）：下巴下方 = 该系数 × 缩放后头宽
UNCUT_Y = 1057.0        # 未裁线兜底值（无锚点时用）
CAPTION_TOP = 902.0     # 1080p 固定口播条字幕顶（y=H-150s、字高 56s、视觉顶 = 930-28），贴纸底边必须让开它
FADE_LEN = 0.18         # 质感：肩膀下缘柔化淡出长度 = 该系数 × 缩放后头宽
TORN_AMP = 22.0         # 撕纸感：肩膀下缘撕纸毛边幅度（px，1080p 基准）

# ---- 整体运动（1080p 基准，位移按 sc 等比）----
# 「圆窗＋探出的头＋描边/白边＋投影」当一张贴纸整体做 缩放(绕圆窗圆心) + 垂直位移 + 透明度：
# 进入（回弹放大落位）→ 停留（持续缩小并向上移动，始终不挡字幕）→ 退出（加速缩小上移并淡出）
BASE_K = 0.82           # 落位缩放：整块缩到 0.82
BASE_DY = -168.0        # 落位上移（px）：落位贴纸底边约 830、头顶约 152，让开字幕与顶部进度条
ENTER_K = 0.80          # 入场起始：比落位再小 20%
ENTER_DY = -72.0        # 入场起始：比落位再高 72px
ENTER_BACK = 1.70158    # 落位回弹幅度（back-out）
ENTER_OVERSHOOT = 1.02  # 回弹峰值放大系数（底边最高约 840，仍不碰字幕）
HOLD_K = 0.90           # 停留期间缩到落位的 90%
HOLD_DY = -50.0         # 停留期间再上移 50px
EXIT_K = 0.78           # 退出缩到落位的 78%
EXIT_DY = -150.0        # 退出再上移 150px
ENTER_T = 0.60          # 入场动画时长（秒，最长）
EXIT_T = 0.55           # 退出动画时长（秒，最长）
ENTER_FADE = 0.24       # 入场透明度淡入（秒）
EXIT_FADE = 0.40        # 退出透明度淡出（秒）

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


# ------------------------------------------------------------------ 运动曲线
def _ease_out_cubic(p):
    return 1.0 - (1.0 - p) ** 3


def _ease_out_back(p, s=ENTER_BACK):
    q = p - 1.0
    return 1.0 + (s + 1.0) * q ** 3 + s * q ** 2


def _ease_in_quad(p):
    return p * p


def _ease_in_out(p):
    return p * p * (3.0 - 2.0 * p)


def motion_at(t, T, sc):
    """钩子段 t 秒时的整块变换 (K, dy, alpha)。

    进入：从「偏小偏高」回弹放大落位（0.24s 内淡入）；
    停留：持续缓慢缩小并向上移动（缩小 10%、上移 50px），全程让开底部字幕；
    退出：加速缩小上移（再缩 13%、上移 100px）并在最后 0.40s 淡出。
    """
    T = max(0.2, float(T))
    en = min(ENTER_T, 0.30 * T)
    ex = min(EXIT_T, 0.30 * T)
    k0, d0 = BASE_K, BASE_DY * sc
    ks, ds = k0 * ENTER_K, d0 + ENTER_DY * sc
    kh, dh = k0 * HOLD_K, d0 + HOLD_DY * sc
    kx, dx = k0 * EXIT_K, d0 + EXIT_DY * sc
    if t < en:
        p = min(1.0, max(0.0, t / max(1e-3, en)))
        # 缩放走 back-out 回弹（峰值限幅到 ENTER_OVERSHOOT），位移走 ease-out 落位
        K = ks + (k0 - ks) * _ease_out_back(p)
        K = min(K, k0 * ENTER_OVERSHOOT)
        dy = ds + (d0 - ds) * _ease_out_cubic(p)
        fd = min(ENTER_FADE, en * 0.8)
        alpha = min(1.0, max(0.0, t / max(1e-3, fd)) ** 0.8)
    elif t <= T - ex:
        span = max(1e-3, T - ex - en)
        p = min(1.0, max(0.0, (t - en) / span))
        ps = _ease_in_out(p)
        K = k0 + (kh - k0) * ps
        dy = d0 + (dh - d0) * ps
        alpha = 1.0
    else:
        p = min(1.0, max(0.0, (t - (T - ex)) / max(1e-3, ex)))
        pe = _ease_in_quad(p)
        K = kh + (kx - kh) * pe
        dy = dh + (dx - dh) * pe
        alpha = min(1.0, max(0.0, (T - t) / max(1e-3, min(EXIT_FADE, ex * 0.9))))
    return K, dy, alpha


# ------------------------------------------------------------------ 逐帧合成
class HookRenderer:
    def __init__(self, W, H, style_pack, S, ox, oy, uncut=None, hw_out=None):
        self.W, self.H = W, H
        self.style_pack = style_pack
        self.torn = (style_pack == "撕纸感")
        self.S, self.ox, self.oy = S, ox, oy
        sc = min(W / 1920.0, H / 1080.0)
        self.sc = sc
        self.cx, self.r = W / 2.0, CIRCLE_R * sc
        self.uncut = float(uncut) if uncut is not None else UNCUT_Y * sc
        self.hw = float(hw_out) if hw_out is not None else HEAD_W_TARGET * sc
        # 圆窗底边对齐未裁线：洞口（r+8）底边在未裁线上方 20px，肩膀毛边不会露出洞口残片
        self.cy = (self.uncut - (CIRCLE_R + HOLE_LIP) * sc) if uncut is not None else CIRCLE_CY * sc
        yy = np.arange(H, dtype=np.float32)[:, None]
        xx = np.arange(W, dtype=np.float32)[None, :]
        self.yy, self.xx = yy, xx
        dist = np.sqrt((xx - self.cx) ** 2 + (yy - self.cy) ** 2)
        soft = max(1.2, 1.6 * sc)
        self.cm = np.clip((self.r - dist) / soft + 0.5, 0, 1).astype(np.float32)
        # 整头+肩膀抠像区（bust）：未裁线＝下巴下方 SHOULDER_PAD×头宽（整个头+一点肩膀不裁切）
        if self.torn:
            # 撕纸感：下缘撕纸毛边（1D 噪声，沿 x 固定），白边沿整块外轮廓走
            rng = np.random.default_rng(37)
            x = np.arange(W, dtype=np.float32)
            n = np.zeros(W, dtype=np.float32)
            for wl, amp in ((190.0, 1.0), (74.0, 0.55), (26.0, 0.30), (9.0, 0.18)):
                k = max(2, int(round(wl * sc)))
                pts = rng.normal(0, 1, max(2, W // k + 2)).astype(np.float32)
                xi = np.linspace(0, len(pts) - 1, W)
                n += amp * np.interp(xi, np.arange(len(pts)), pts)
            n = n / max(1e-3, float(np.abs(n).max())) if np.abs(n).max() > 0 else n
            ycut = self.uncut + TORN_AMP * sc * n[None, :]
            self.bust = np.clip((ycut - yy) / max(1.0, 1.6 * sc), 0, 1).astype(np.float32)
            self.fade_full = None
        else:
            # 质感：整头+肩膀抠像区裁到未裁线，底部整块贴纸（圆窗画面＋人＋描边）统一柔化淡出
            self.bust = (yy < self.uncut).astype(np.float32) * np.ones((1, W), dtype=np.float32)
            fade = max(8.0, FADE_LEN * self.hw)
            t = np.clip((self.uncut - yy) / fade, 0, 1)
            self.fade_full = ((t * t * (3.0 - 2.0 * t)).astype(np.float32)) * np.ones((1, W), dtype=np.float32)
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
        # 背景＝静态满屏米白纸（压暗 10% 的底色）；洞口卷边高光、外圈提亮、洞内画面与人物随贴纸一起运动
        paper = _paper_bg(W, H)
        parr = np.asarray(paper).astype(np.float32)
        self.paper_bg = Image.fromarray(np.clip(parr * 0.90, 0, 255).astype(np.uint8), "RGB")
        rim = np.exp(-((dist - rad) / (5.0 * sc)) ** 2) * (1 - hole)
        ring_sh = _blur(1 - hole, 10.0 * sc, half=True)
        rs = (ring_sh * (1 - hole)).astype(np.float32)
        # 纸面侧相对底色的提亮（卷边高光 + 洞口一圈较亮的过渡），用暖白叠加层还原
        side = (parr + 26.0 * rim[..., None]) * (1.0 - 0.10 * rs[..., None])
        delta = np.clip(side - parr * 0.90, 0.0, None)
        hl_c = np.array([255.0, 250.0, 240.0], dtype=np.float32)
        ov_a = np.clip(np.max(delta / np.maximum(hl_c - parr * 0.90, 1.0), axis=2), 0, 1)
        self.rim_alpha = (ov_a * (1.0 - hole)).astype(np.float32)
        self.rim_color = (255, 250, 240)
        self.hole_L = Image.fromarray((np.clip(hole, 0, 1) * 255).astype(np.uint8), "L")
        inner_shadow = np.clip(_blur(hole, 22.0 * sc, half=True) - hole, 0, 1)
        self.content_mult = (1.0 - 0.58 * inner_shadow).astype(np.float32)[..., None]
        self.not_hole = (1 - hole).astype(np.float32)[..., None]
        self.halo_n = (_smooth_noise(H, W, max(2, int(round(7 * sc))), 1.0, 98)
                       + 0.6 * _smooth_noise(H, W, max(2, int(round(19 * sc))), 1.0, 99)
                       + 0.35 * _smooth_noise(H, W, max(2, int(round(3 * sc))), 1.0, 100)).astype(np.float32)
        self.halo_tex = np.asarray(_paper_surface(W, H, TORN_PAPER, 102)).astype(np.float32)

    def process(self, frame, mask_img, t=0.0, T=None):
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
        # 画面层（圆内画面与压暗背景）按边缘延展补边，缩小时不会把画幅外的黑边拉进画面
        pad = int(round(512 * sc))
        padded = np.pad(np.asarray(frame), ((pad, pad), (pad, pad), (0, 0)), mode="edge")
        content = _scale_into(Image.fromarray(padded), S, ox - S * pad, oy - S * pad, W, H)
        # 整块贴纸运动：进入回弹 → 停留缩小上移 → 退出缩小上移淡出
        K, dy, alpha = motion_at(t, T if T is not None else max(1.0, t + 1.0), sc)
        if self.torn:
            bg, bg_small, st = self._torn_layers(cutout, vis, content)
        else:
            bg, bg_small, st = self._quality_layers(cutout, vis, content)
        return self._compose(bg, bg_small, st, K, dy, alpha)

    def _compose(self, bg, bg_small, st, K, dy, alpha):
        """把贴纸按 (K, dy, alpha) 绕圆窗圆心缩放、垂直位移、调透明度后贴回背景。
        bg_small 不为 None 时（质感）把压暗模糊背景按同一变换重采样，背景与贴纸一起缩放上移。"""
        W, H = self.W, self.H
        if bg_small is not None:
            bw, bh = bg_small.size
            pad = max(bw, bh) // 2
            arr = np.pad(np.asarray(bg_small), ((pad, pad), (pad, pad), (0, 0)), mode="edge")
            padded = Image.fromarray(arr)
            sx, sy = bw / float(W), bh / float(H)
            inv = 1.0 / K
            tx = self.cx * sx * (1.0 - inv) + pad
            ty = self.cy * sy * (1.0 - inv) - dy * sy * inv + pad
            bg = padded.transform((bw, bh), Image.Transform.AFFINE,
                                  (inv, 0.0, tx, 0.0, inv, ty),
                                  resample=Image.Resampling.BICUBIC)
            bg = bg.resize((W, H), Image.Resampling.BICUBIC)
        res = np.asarray(bg).astype(np.float32)
        bbox = st.getchannel("A").getbbox()
        if bbox is None or alpha <= 0.002:
            return Image.fromarray(np.clip(res, 0, 255).astype(np.uint8), "RGB")
        x0, y0, x1, y1 = bbox
        dx0 = int(math.floor(self.cx + K * (x0 - self.cx)))
        dy0 = int(math.floor(self.cy + K * (y0 - self.cy) + dy))
        dx1 = int(math.ceil(self.cx + K * (x1 - self.cx)))
        dy1 = int(math.ceil(self.cy + K * (y1 - self.cy) + dy))
        cx0, cy0, cx1, cy1 = max(0, dx0), max(0, dy0), min(W, dx1), min(H, dy1)
        if cx1 <= cx0 or cy1 <= cy0:
            return Image.fromarray(np.clip(res, 0, 255).astype(np.uint8), "RGB")
        # 预乘 alpha 后再变换，避免透明区颜色渗进边缘
        sub = np.asarray(st.crop(bbox)).astype(np.float32)
        al = sub[..., 3:4] / 255.0
        pm = np.empty(sub.shape, dtype=np.uint8)
        pm[..., :3] = np.clip(sub[..., :3] * al, 0, 255).astype(np.uint8)
        pm[..., 3] = sub[..., 3].astype(np.uint8)
        im = Image.fromarray(pm, "RGBA")
        inv = 1.0 / K
        tx = self.cx * (1.0 - inv) + dx0 * inv - x0
        ty = self.cy * (1.0 - inv) - dy * inv + dy0 * inv - y0
        out = im.transform((dx1 - dx0, dy1 - dy0), Image.Transform.AFFINE,
                           (inv, 0.0, tx, 0.0, inv, ty), resample=Image.Resampling.BICUBIC)
        o = np.asarray(out).astype(np.float32)
        o = o[cy0 - dy0:cy1 - dy0, cx0 - dx0:cx1 - dx0]
        oa = (o[..., 3:4] / 255.0) * alpha
        rgb = np.where(o[..., 3:4] > 0.5, o[..., :3] * (255.0 / np.maximum(o[..., 3:4], 1.0)), 0.0)
        region = res[cy0:cy1, cx0:cx1]
        region[:] = region * (1.0 - oa) + np.clip(rgb, 0, 255) * oa
        return Image.fromarray(np.clip(res, 0, 255).astype(np.uint8), "RGB")

    # ---- 质感：粉边 ----
    def _quality_layers(self, cutout, vis, content):
        W, H, sc = self.W, self.H, self.sc
        # 圆外背景：同一缩放画面压暗 + 轻模糊（与圆内画面对齐，不出现重影）；随贴纸一起缩放上移
        bw, bh = max(2, W // 4), max(2, H // 4)
        small = content.resize((bw, bh), Image.Resampling.BILINEAR)
        small = ImageEnhance.Brightness(small).enhance(0.15)
        small = small.filter(ImageFilter.GaussianBlur(max(0.5, 13.0 * sc / 4.0)))
        # 贴纸：圆内画面 + 抠像整头/肩膀（圆内 + 未裁线以上不裁切）+ 粉色粉笔边
        vis2 = vis * np.maximum(self.cm, self.bust)
        st = content.convert("RGBA")
        st.putalpha(Image.fromarray((np.clip(self.cm, 0, 1) * 255).astype(np.uint8)))
        cut = cutout.copy()
        cut.putalpha(Image.fromarray((np.clip(vis2, 0, 1) * 255).astype(np.uint8)))
        st.alpha_composite(cut)
        st.alpha_composite(self._chalk(vis2))
        if self.fade_full is not None:
            al = np.asarray(st.getchannel("A")).astype(np.float32) * self.fade_full
            st.putalpha(Image.fromarray(np.clip(al, 0, 255).astype(np.uint8), "L"))
        return None, small, st

    def _chalk(self, vis):
        W, H, sc = self.W, self.H, self.sc
        outer = (_dilate(vis, 64.0 * sc) > 0.5).astype(np.float32)
        inner = (_dilate(vis, 18.0 * sc) > 0.5).astype(np.float32)
        band = np.clip(outer - inner, 0, 1)
        band = _blur(band, 2.2 * sc, half=False)
        tex = 0.62 + 0.38 * self.n_mid + 0.24 * self.n_low + 0.30 * self.n_fine
        a = band * np.clip(tex, 0, 1)
        a = np.clip((a - 0.14) / 0.52, 0, 1)
        a = a * (242.0 / 255.0)
        a_img = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8), "L").filter(
            ImageFilter.GaussianBlur(max(0.4, 0.9 * sc)))
        rgba = Image.new("RGBA", (W, H), PINK + (0,))
        rgba.putalpha(a_img)
        return rgba

    # ---- 撕纸感：白边 ----
    def _torn_layers(self, cutout, vis, content):
        W, H, sc = self.W, self.H, self.sc
        arr = np.asarray(content).astype(np.float32) * self.content_mult
        content_dark = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
        # 贴纸：洞内画面 + 洞口卷边高光/外圈提亮 + 头部投影 + 抠像头 + 撕纸白边（整块随运动变换）
        st = content_dark.convert("RGBA")
        st.putalpha(self.hole_L)
        ov = Image.new("RGBA", (W, H), self.rim_color + (0,))
        ov.putalpha(Image.fromarray((np.clip(self.rim_alpha, 0, 1) * 255).astype(np.uint8)))
        st.alpha_composite(ov)
        # 抠像整头/肩膀：洞口内是原画面，越出洞口压在纸面上；未裁线以上不裁切
        vis2 = vis * np.maximum(self.hole, self.bust)
        # 头在纸面上的柔和投影（只落在纸上）
        vh = _blur(vis2, 14.0 * sc, half=True)
        dy = int(round(10 * sc))
        sh = np.zeros_like(vh)
        if dy > 0:
            sh[dy:, :] = vh[:-dy, :]
        else:
            sh = vh
        sa = np.clip(sh * 0.55 * self.not_hole[..., 0], 0, 1)
        shadow = Image.new("RGBA", (W, H), (20, 15, 10, 0))
        shadow.putalpha(Image.fromarray((sa * 255).astype(np.uint8)))
        st.alpha_composite(shadow)
        cut = cutout.copy()
        cut.putalpha(Image.fromarray((np.clip(vis2, 0, 1) * 255).astype(np.uint8)))
        st.alpha_composite(cut)
        st.alpha_composite(self._halo(vis2))
        return self.paper_bg, None, st

    def _halo(self, vis):
        W, H, sc = self.W, self.H, self.sc
        outer = _dilate(vis, 44.0 * sc)
        inner = (_dilate(vis, 8.0 * sc) > 0.5).astype(np.float32)
        outer_rag = ((outer + 0.22 * self.halo_n) > 0.5).astype(np.float32)
        band = np.clip(outer_rag - inner, 0, 1)
        band = _blur(band, 1.0 * sc, half=False)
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
    """从抽样帧取头顶点 y、头部宽度（发丝最宽）、头部中心 x、下巴 y，中位数防抖。"""
    n = len(frames)
    picks = sorted(set(int(round(k * (n - 1) / 4.0)) for k in range(5))) if n > 1 else [0]
    tops, widths, cxs, chins = [], [], [], []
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
        face_bottom = None
        if face:
            fx, fy, fw, fh = [float(v) for v in face]
            fcx = fx + fw / 2.0
            y_end = min(H - 1, int(round(fy + fh * 0.55)))
            face_bottom = fy + fh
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
        hw = float(np.percentile(ws, 95))
        # 下巴：优先人脸框底边（≈下巴），否则按头高/头宽 ≈ 1.32 估算；再按比例夹紧防误检
        chin = face_bottom if face_bottom is not None else top + 1.32 * hw
        chin = min(max(chin, top + 0.95 * hw), top + 1.70 * hw)
        tops.append(float(top))
        widths.append(hw)
        cxs.append(float(fcx))
        chins.append(float(chin))
    if not tops:
        return None
    return (float(np.median(tops)), float(np.median(widths)), float(np.median(cxs)),
            float(np.median(chins)))


def _transform(anchors, W, H):
    top, head_w, head_cx = anchors[0], anchors[1], anchors[2]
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
    top, head_w, head_cx, chin = anchors
    S, ox, oy, sc = _transform(anchors, W, H)
    hw_out = head_w * S
    chin_out = HEAD_TOP * sc + (chin - top) * S
    uncut = min(chin_out + SHOULDER_PAD * hw_out, H * 0.99)   # 近景下巴超出画面时兜底，圆窗仍留在画面内
    rnd = HookRenderer(W, H, style_pack, S, ox, oy, uncut=uncut, hw_out=hw_out)
    log("  · 大头伸出构图：头顶 y=%.0f、头宽 %.0f、下巴 y=%.0f → 放大 %.2f×，圆窗 (%d,%d) r=%d，未裁线 y=%.0f" % (
        top, head_w, chin, S, int(round(rnd.cx)), int(round(rnd.cy)), int(round(rnd.r)), uncut))
    t0 = time.time()
    total = n / float(fps)
    for i, fp in enumerate(frames):
        frame = Image.open(fp).convert("RGB")
        mp = os.path.join(mdir, "m_%05d.png" % i)
        mask = Image.open(mp).convert("L") if os.path.isfile(mp) else Image.new("L", (W, H), 0)
        out = rnd.process(frame, mask, i / float(fps), total)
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
