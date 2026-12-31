#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""海盐蓝 / 雾玫粉 / 杏桃香槟 / 薰衣月砂 / 森雾亚麻 / 晴空柔黄 / 竹月茶金七套配色包的渲染实现。

由 render_preview.py 在 --style-pack 海盐蓝|雾玫粉|杏桃香槟|薰衣月砂|森雾亚麻|晴空柔黄|竹月茶金 时调用；复用主脚本的白名单展开、校验、
文案方案、口播字幕几何与音效合成，仅替换画面与文字排版：
  七套配色共用同一套 12 个样式、几何与动画，只替换颜色与同色系罗盘游标；
  固定口播条采用 D 方案：深色半透明圆角框＋浅色细描边＋浅色字，无前置标记；
  05/06/08/09/11 的人物取景全部为正方形；
  「钩子」（旧名大头伸出）为居中的圆角矩形视频框，不做抠像。
"""
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from style_palettes import PALETTES

RP = None

# ---------- 配色包默认值（set_style_pack 会按配色包覆盖） ----------
SEA_WHITE = (248, 249, 244)
SEA_BLUE = (168, 195, 214)
SEA_MIST = (219, 233, 234)
SEA_CREAM = (243, 233, 221)
SEA_TOP = SEA_MIST
SEA_MID = SEA_WHITE
SEA_BOTTOM = SEA_CREAM
INK = (39, 58, 70)
INK_SOFT = (56, 78, 91)
BODY = (71, 93, 106)
MUTED = (113, 136, 149)
MUTED_LIGHT = (146, 168, 179)
ACCENT = SEA_BLUE
HAIRLINE = (193, 212, 220)
TRACK = (204, 221, 227)
WHITE = (251, 253, 248)
SHADOW = (29, 46, 57)
GRAPHITE = (47, 67, 80)
HEX_INK = "#273A46"
HEX_MUTED = "#718895"
HEX_MUTED_LIGHT = "#92A8B3"
HEX_WHITE = "#FBFDF8"
# 以下默认值会在 set_style_pack() 中被七套配色覆盖
HEX_INK_SOFT = "#384E5B"
HEX_BODY = "#475D6A"
HEX_ACCENT = "#A8C3D6"
HEX_ACCENT_LIGHT = "#BAD2DD"
HEX_KEY_LEFT = "#415869"
HEX_CAPTION_SHADOW = "#172B37"
SCRIM = (29, 47, 59)
DOC_OUTLINE = (210, 224, 228)
DOC_TITLE_BG = (237, 245, 247)
DOC_LINE = (204, 221, 227)
DOC_DOTS = (168, 195, 214)


def set_style_pack(name):
    """切换当前进程使用的配色包（只改颜色，不改版式）。"""
    if name not in PALETTES:
        raise ValueError("未知配色包：%s（可选：%s）" % (name, " / ".join(PALETTES)))
    globals().update(PALETTES[name])


set_style_pack("海盐蓝")

WINDOW_RADIUS = 38
CARD_SHADOW_BLUR = 30
CARD_SHADOW_OPACITY = 46

# ---------- 字体（量字与生成静态素材） ----------
def _first(patterns):
    for pat in patterns:
        hit = sorted(glob.glob(pat))
        if hit:
            return hit[0]
    raise FileNotFoundError(patterns[0])


_PF = _first([
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "C:\\Windows\\Fonts\\msyh.ttc",
])
_HN = _first([
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:\\Windows\\Fonts\\arial.ttf",
])
_MONO = _first([
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Supplemental/Courier New.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "C:\\Windows\\Fonts\\consola.ttf",
])
_PF_INDEX = {"light": 15, "regular": 3, "medium": 7, "semibold": 11}
_HN_INDEX = {"light": 7, "regular": 0, "medium": 10, "semibold": 10}
# Windows/Linux Pillow 字体没有 PingFang 的索引，按常规字重回退
_IS_MAC_PF = "PingFang" in _PF


@lru_cache(maxsize=512)
def _pf(size, weight="regular"):
    if _IS_MAC_PF:
        return ImageFont.truetype(_PF, max(1, int(round(size))), index=_PF_INDEX[weight])
    try:
        return ImageFont.truetype(_PF, max(1, int(round(size))))
    except Exception:
        return ImageFont.load_default()


@lru_cache(maxsize=128)
def _hn(size, weight="regular"):
    if "Helvetica" in _HN:
        try:
            return ImageFont.truetype(_HN, max(1, int(round(size))), index=_HN_INDEX[weight])
        except Exception:
            pass
    try:
        return ImageFont.truetype(_HN, max(1, int(round(size))))
    except Exception:
        return ImageFont.load_default()


@lru_cache(maxsize=64)
def _mono(size):
    try:
        return ImageFont.truetype(_MONO, max(1, int(round(size))))
    except Exception:
        return ImageFont.load_default()


def _has_cjk(text):
    return any(ord(c) > 0x2E7F for c in text)


def _text_w(text, em, kind="regular"):
    if kind.startswith("hn_"):
        fam, weight = _hn, kind[3:]
    elif kind.startswith("mono_"):
        fam, weight = _mono, "regular"
    else:
        fam, weight = _pf, kind
    try:
        return max(fam(em, weight).getlength(line) for line in text.split("\\N"))
    except Exception:
        return len(text) * em


def _fit(text, base, max_w, kind, min_em=12.0):
    em = float(base)
    if not text:
        return em
    w = max(_text_w(line, em, kind) for line in text.split("\\N"))
    if w > max_w and w > 0:
        em *= max_w / w
    return max(min_em, em)


def _is_numeric(text):
    t = text.replace(" ", "")
    return bool(t) and all(c.isdigit() or c in ".,%+-–—/" for c in t)


def _ease_bg(w, h, seed=7):
    u = np.linspace(0, 1, h, dtype=np.float32)
    top = np.array(SEA_TOP, dtype=np.float32)
    mid = np.array(SEA_MID, dtype=np.float32)
    bottom = np.array(SEA_BOTTOM, dtype=np.float32)
    split = 0.44
    w1 = np.clip(u / split, 0, 1)[:, None, None]
    w2 = np.clip((u - split) / (1 - split), 0, 1)[:, None, None]
    upper = top[None, None, :] * (1 - w1) + mid[None, None, :] * w1
    lower = mid[None, None, :] * (1 - w2) + bottom[None, None, :] * w2
    arr = np.where((u < split)[:, None, None], upper, lower)
    arr = np.repeat(arr, w, axis=1)
    rng = np.random.default_rng(seed)
    grain = rng.normal(0, 0.85, (h, w, 1)).astype(np.float32)
    return Image.fromarray(np.clip(arr + grain, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


# ---------- 几何/时间 ----------
def _merge(intervals):
    out = []
    for s, e in sorted((float(a), float(b)) for a, b in intervals if b > a):
        if out and s <= out[-1][1] + 1e-6:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out


def _subtract(base_intervals, cover_intervals):
    base = _merge(base_intervals)
    cover = _merge(cover_intervals)
    out = []
    for s, e in base:
        cur = s
        for cs, ce in cover:
            if ce <= cur + 1e-6 or cs >= e - 1e-6:
                continue
            if cs > cur + 1e-6:
                out.append((cur, min(cs, e)))
            cur = max(cur, ce)
            if cur >= e - 1e-6:
                break
        if cur < e - 1e-6:
            out.append((cur, e))
    return out


def _overlap_style(it, plan):
    """固定口播条所属版式：与其时间重叠最多的非口播样式；没有则为默认 01 满幅视频。"""
    s, e = float(it["start"]), float(it["end"])
    best, best_ov = "固定口播条", 0.0
    for o in plan.get("items") or []:
        if o.get("kind") == "caption":
            continue
        ov = min(e, float(o["end"])) - max(s, float(o["start"]))
        if ov > best_ov + 1e-6:
            best_ov = ov
            best = o.get("_style") or o.get("style") or "固定口播条"
    return best


# ---------- 静态素材：圆角、边框、阴影 ----------
def _rounded_mask(w, h, r, ss=3):
    m = Image.new("L", (max(1, w * ss), max(1, h * ss)), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=max(0, int(round(r * ss))), fill=255)
    return m.resize((max(1, w), max(1, h)), Image.Resampling.LANCZOS)


def _shadow_alpha(W, H, mask, x, y, blur, dy, opacity, subtract_mask=None):
    sh = Image.new("L", (W, H), 0)
    sh.paste(mask, (int(round(x)), int(round(y + dy))))
    sh = sh.filter(ImageFilter.GaussianBlur(max(0.5, blur))).point(lambda v: int(v * opacity / 255.0))
    arr = np.asarray(sh).astype(np.float32)
    if subtract_mask is not None:
        arr *= (1.0 - np.asarray(subtract_mask).astype(np.float32) / 255.0)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "L")


def _box(sx, sy, x, y, w, h):
    X, Y = int(round(x * sx)), int(round(y * sy))
    Wd, Hd = int(round(w * sx / 2.0) * 2), int(round(h * sy / 2.0) * 2)
    return X, Y, max(2, Wd), max(2, Hd)


# ---------- 窗口/卡片素材工厂 ----------
class AssetFactory:
    def __init__(self, W, H, work):
        self.W, self.H, self.work = W, H, work
        self.seq = 0

    def _path(self, tag, ext="png"):
        self.seq += 1
        return os.path.join(self.work, "p_%03d_%s.%s" % (self.seq, tag, ext))

    def mask(self, w, h, r):
        p = self._path("mask")
        _rounded_mask(w, h, r).save(p)
        return p

    def window_frame(self, box, r, border, blur, dy, opacity):
        W, H = self.W, self.H
        x, y, w, h = box
        outer = _rounded_mask(w, h, r, ss=4)
        full = Image.new("L", (W, H), 0)
        full.paste(outer, (x, y))
        out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh = _shadow_alpha(W, H, outer, x, y, blur, dy, opacity, subtract_mask=full)
        lay = Image.new("RGBA", (W, H), SHADOW + (0,))
        lay.putalpha(sh)
        out.alpha_composite(lay)
        d = ImageDraw.Draw(out, "RGBA")
        d.rounded_rectangle((x, y, x + w - 1, y + h - 1), radius=r,
                            outline=WHITE + (255,), width=max(1, int(round(border))))
        p = self._path("frame")
        out.save(p)
        return p

    def scrim(self, box, r, border, alpha=142):
        W, H = self.W, self.H
        x, y, w, h = box
        inset = int(round(border))
        m = _rounded_mask(max(2, w - 2 * inset), max(2, h - 2 * inset), max(0, r - inset), ss=3)
        mm = Image.new("L", (W, H), 0)
        mm.paste(m, (x + inset, y + inset))
        lay = Image.new("RGBA", (W, H), SCRIM + (0,))
        lay.putalpha(mm.point(lambda v: int(v * alpha / 255.0)))
        p = self._path("scrim")
        lay.save(p)
        return p

    def doc_card(self, box, r, border, title_h):
        W, H = self.W, self.H
        x, y, w, h = box
        outer = _rounded_mask(w, h, r, ss=4)
        full = Image.new("L", (W, H), 0)
        full.paste(outer, (x, y))
        out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh = _shadow_alpha(W, H, outer, x, y, 30, 18, 42, subtract_mask=full)
        lay = Image.new("RGBA", (W, H), SHADOW + (0,))
        lay.putalpha(sh)
        out.alpha_composite(lay)
        d = ImageDraw.Draw(out, "RGBA")
        d.rounded_rectangle((x, y, x + w - 1, y + h - 1), radius=r, fill=WHITE + (255,),
                            outline=DOC_OUTLINE + (255,), width=max(1, int(round(border))))
        # 标题栏：顶部圆角 + 底部直角
        d.rounded_rectangle((x + 1, y + 1, x + w - 1, y + title_h), radius=max(1, r - 1),
                            fill=DOC_TITLE_BG + (255,))
        d.rectangle((x + 1, y + r, x + w - 1, y + title_h), fill=DOC_TITLE_BG + (255,))
        d.line((x, y + title_h, x + w, y + title_h), fill=DOC_LINE + (255,), width=max(1, int(round(border))))
        for i in range(3):
            cx = x + 34 + i * 25
            cy = y + title_h / 2.0 - 1
            rr = max(3, 6)
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=DOC_DOTS + (255,))
        p = self._path("doccard")
        out.save(p)
        return p

    def clip_card(self, box, r, border):
        W, H = self.W, self.H
        x, y, w, h = box
        outer = _rounded_mask(w, h, r, ss=4)
        full = Image.new("L", (W, H), 0)
        full.paste(outer, (x, y))
        out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh = _shadow_alpha(W, H, outer, x, y, 32, 20, 48, subtract_mask=full)
        lay = Image.new("RGBA", (W, H), SHADOW + (0,))
        lay.putalpha(sh)
        out.alpha_composite(lay)
        d = ImageDraw.Draw(out, "RGBA")
        d.rounded_rectangle((x, y, x + w - 1, y + h - 1), radius=r, fill=GRAPHITE + (255,),
                            outline=WHITE + (255,), width=max(1, int(round(border))))
        p = self._path("clipcard")
        out.save(p)
        return p

    def image_card(self, src_path, max_w, max_h, cx, cy, r, border):
        W, H = self.W, self.H
        iw0, ih0 = Image.open(src_path).size
        sc = min(max_w / float(iw0), max_h / float(ih0))
        iw, ih = max(2, int(round(iw0 * sc / 2.0) * 2)), max(2, int(round(ih0 * sc / 2.0) * 2))
        x, y = int(round(cx - iw / 2.0)), int(round(cy - ih / 2.0))
        outer = _rounded_mask(iw, ih, r, ss=4)
        full = Image.new("L", (W, H), 0)
        full.paste(outer, (x, y))
        out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh = _shadow_alpha(W, H, outer, x, y, 32, 18, 46, subtract_mask=full)
        lay = Image.new("RGBA", (W, H), SHADOW + (0,))
        lay.putalpha(sh)
        out.alpha_composite(lay)
        # 白色边框在外，照片/图片原样不压暗
        b = max(1, int(round(border)))
        d = ImageDraw.Draw(out, "RGBA")
        d.rounded_rectangle((x, y, x + iw - 1, y + ih - 1), radius=r, fill=WHITE + (255,))
        img = Image.open(src_path).convert("RGB").resize((iw - 2 * b, ih - 2 * b), Image.Resampling.LANCZOS)
        m = _rounded_mask(iw - 2 * b, ih - 2 * b, max(0, r - b), ss=3)
        out.paste(img, (x + b, y + b), m)
        p = self._path("imagecard")
        out.save(p)
        return p, (x, y, iw, ih)

    def ending_card(self, it):
        """整屏「结尾卡片」：海盐渐变＋标题＋圆角对照表，一次性渲染成一张静态图。"""
        p = self._path("endingcard")
        _render_ending_card(it, self.W, self.H).save(p)
        return p


# ---------- 结尾卡片（方案 A · 一页总表） ----------
_CARD_ASCII = r"[A-Za-z0-9_][A-Za-z0-9_./+\-()]*"
_CARD_TOKEN_RE = re.compile(_CARD_ASCII + r"| +|.", re.S)
_CARD_NO_START = set("，。；：、！？）】》」』”’…—")
_CARD_NO_END = set("（【《「『“‘")


def _card_font(size, weight="regular", family="pf"):
    if family == "hn":
        return _hn(size, weight)
    if family == "mono":
        return _mono(size)
    return _pf(size, weight)


def _card_tracked_width(text, font, tracking):
    return sum(font.getlength(ch) for ch in text) + tracking * max(0, len(text) - 1)


def _card_draw_tracked(draw, x, y, text, font, fill, tracking, anchor="l"):
    total = _card_tracked_width(text, font, tracking)
    if anchor == "r":
        x -= total
    elif anchor == "m":
        x -= total / 2.0
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill, anchor="ls")
        x += font.getlength(ch) + tracking


def _card_para_wrap(text, font, max_w):
    """中文逐字可断、英文词不拆、标点不悬在行首的均衡断行。"""
    tokens = _CARD_TOKEN_RE.findall(text)
    if not tokens:
        return [""]
    n = len(tokens)
    greedy, cur = [], ""
    for t in tokens:
        if font.getlength(cur + t) <= max_w or not cur.strip():
            cur += t
        else:
            greedy.append(cur.strip())
            cur = t.lstrip()
    if cur.strip():
        greedy.append(cur.strip())
    nlines = len(greedy)
    if nlines == 1:
        return greedy
    inf = float("inf")
    dp = [[inf] * (n + 1) for _ in range(nlines + 1)]
    prev = [[-1] * (n + 1) for _ in range(nlines + 1)]
    dp[0][0] = 0.0
    for k in range(1, nlines + 1):
        for j in range(1, n + 1):
            for i in range(j - 1, -1, -1):
                ln = "".join(tokens[i:j]).strip()
                if not ln:
                    continue
                w = font.getlength(ln)
                if w > max_w + 0.25:
                    continue
                if ln[0] in _CARD_NO_START or ln[-1] in _CARD_NO_END:
                    continue
                if dp[k - 1][i] == inf:
                    continue
                rag = (max_w - w) ** 2
                bonus = -120.0 if (j < n and ln[-1] in "，。；：、") else 0.0
                cost = dp[k - 1][i] + rag + bonus
                if cost < dp[k][j]:
                    dp[k][j] = cost
                    prev[k][j] = i
    if dp[nlines][n] == inf:
        return greedy
    out, j = [], n
    for k in range(nlines, 0, -1):
        i = prev[k][j]
        if i < 0:
            return greedy
        out.append("".join(tokens[i:j]).strip())
        j = i
    return list(reversed(out))


def _card_cell_lines(text, font, max_w):
    raw = str(text or "").replace("\\N", "\n").replace("\\n", "\n")
    out = []
    for para in raw.split("\n"):
        out.extend(_card_para_wrap(para, font, max_w) if para.strip() else [""])
    return out


def _render_ending_card(it, W, H):
    """按 1920×1080 基准等比绘制；卡片自带渐变底，随后由 ffmpeg 按时间淡入。"""
    if abs(W / float(H) - 16 / 9.0) > 0.025:
        raise ValueError("结尾卡片仅支持 16:9 画幅（当前 %dx%d）" % (W, H))
    s = W / 1920.0
    img = _ease_bg(W, H, seed=7)
    d = ImageDraw.Draw(img, "RGBA")
    px = lambda v: v * s

    def fit_font(text, base, minimum, max_w, weight="regular", family="pf"):
        size = float(base)
        while size > minimum:
            f = _card_font(size * s, weight, family)
            if f.getlength(text) <= max_w * s:
                return f, size
            size -= 1
        f = _card_font(size * s, weight, family)
        if f.getlength(text) > max_w * s:
            raise ValueError("结尾卡片文字过长，无法放入锁定版式：%s" % text[:36])
        return f, size

    title = " ".join(str(it.get("title") or "").split())
    subtitle = " ".join(str(it.get("subtitle") or "").split())
    rows = it.get("rows") or []
    if not title:
        raise ValueError("结尾卡片缺少标题")
    if not (2 <= len(rows) <= 5):
        raise ValueError("结尾卡片 rows 必须为 2–5 行")
    eyebrow = it.get("eyebrow")
    if eyebrow is None:
        eyebrow = "ENDING NOTES  /  DSH MODES"
    eyebrow = str(eyebrow)
    badge_label = it.get("badge_label")
    if badge_label is None or not str(badge_label).strip():
        badge_label = "MODES TOTAL"
    badge_label = str(badge_label)

    # 顶部：小眉题 / 主标题 / 副题 / 右侧大号数量
    if eyebrow.strip():
        fam = "pf" if _has_cjk(eyebrow) else "hn"
        f, size = fit_font(eyebrow, 21, 11, 1100, "regular", fam)
        _card_draw_tracked(d, px(96), px(181), eyebrow, f, (MUTED + (255,)),
                           px(2.4 if fam == "hn" else 1.0))
    f, tsize = fit_font(title, 70, 30, 1460, "semibold", "pf")
    d.text((px(94), px(260)), title, font=f, fill=INK, anchor="ls")
    if subtitle:
        f, _ = fit_font(subtitle, 28, 18, 1460, "regular", "pf")
        d.text((px(97), px(309)), subtitle, font=f, fill=MUTED, anchor="ls")
    count_text = "%02d" % len(rows)
    d.text((px(1834), px(266)), count_text, font=_hn(120 * s, "light"),
           fill=SEA_BLUE + (235,), anchor="rs")
    if badge_label.strip():
        fam = "pf" if _has_cjk(badge_label) else "hn"
        f, _ = fit_font(badge_label, 17, 10, 260, "regular", fam)
        _card_draw_tracked(d, px(1834), px(302), badge_label, f, (MUTED + (255,)),
                           px(1.9 if fam == "hn" else 0.6), anchor="r")

    # 白卡与柔和投影
    box = (int(round(px(84))), int(round(px(346))), int(round(px(1836))), int(round(px(1028))))
    radius = max(2, int(round(px(34))))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (box[0], box[1] + int(round(px(16))), box[2], box[3] + int(round(px(16)))),
        radius=radius, fill=SHADOW + (40,))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(max(1.0, px(30)))))
    panel = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(panel).rounded_rectangle(
        box, radius=radius, fill=WHITE + (158,), outline=(255, 255, 255, 215),
        width=max(1, int(round(px(2)))))
    img.alpha_composite(panel)
    d = ImageDraw.Draw(img, "RGBA")

    x_idx, x_name = 128, 168
    seps = [434, 1088, 1422]
    cols = [
        (460, 610, "它是什么  /  PM 视角"),
        (1114, 304, "适合场景"),
        (1448, 350, "边界 / 提醒"),
    ]
    header_y = 386
    d.text((px(124), px(header_y)), "模式", font=_pf(21 * s, "semibold"), fill=MUTED, anchor="lm")
    for x, _mw, label in cols:
        d.text((px(x), px(header_y)), label, font=_pf(21 * s, "semibold"), fill=MUTED, anchor="lm")
        d.line((px(x), px(header_y - 25), px(x + 26), px(header_y - 25)),
               fill=SEA_BLUE + (220,), width=max(1, int(round(px(3)))))
    top, bottom = 408, 1010
    row_h = (bottom - top) / float(len(rows))
    d.line((px(124), px(top - 1), px(1796), px(top - 1)), fill=HAIRLINE + (150,),
           width=max(1, int(round(px(2)))))
    for sx in seps:
        d.line((px(sx), px(366), px(sx), px(bottom)), fill=HAIRLINE + (72,),
               width=max(1, int(round(px(1)))))

    # 先确认字号能让所有行放进各自行高（5 行时与原方案一致为 30px）
    body_size = None
    body_font = None
    body_line_h = None
    cell_cache = None
    for candidate in range(30, 19, -1):
        f = _pf(candidate * s, "regular")
        lh = candidate * 1.43
        cache = []
        fits = True
        for row in rows:
            row_cache = []
            for key, width in (("what", 610), ("fit", 304), ("boundary", 350)):
                lines = _card_cell_lines(row.get(key, ""), f, px(width))
                row_cache.append(lines)
                text_h = (len(lines) - 1) * px(lh) + px(candidate * 1.30)
                if text_h > px(row_h - 8):
                    fits = False
            cache.append(row_cache)
        if fits:
            body_size, body_font, body_line_h, cell_cache = candidate, f, lh, cache
            break
    if body_font is None:
        raise ValueError("结尾卡片正文过长，已超出锁定版式的可读字号范围")

    for i, row in enumerate(rows):
        cy = top + (i + 0.5) * row_h
        if i:
            d.line((px(124), px(top + i * row_h), px(1796), px(top + i * row_h)),
                   fill=HAIRLINE + (112,), width=max(1, int(round(px(1)))))
        d.text((px(x_idx), px(cy + 2)), "%02d" % (i + 1), font=_hn(22 * s, "light"),
               fill=MUTED_LIGHT, anchor="lm")
        # 模式名（超长时只缩字号，不换行不截断）
        name = str(row.get("name") or "").strip()
        name_size = 38
        while name_size > 18 and _pf(name_size * s, "semibold").getlength(name) > px(244):
            name_size -= 1
        if _pf(name_size * s, "semibold").getlength(name) > px(244):
            raise ValueError("结尾卡片模式名过长：%s" % name)
        d.text((px(x_name), px(cy - 13)), name, font=_pf(name_size * s, "semibold"),
               fill=INK, anchor="lm")
        tag = str(row.get("tag") or "").strip()
        tag_size = 19
        while tag_size > 11 and _mono(tag_size * s).getlength(tag) > px(244):
            tag_size -= 1
        if _mono(tag_size * s).getlength(tag) > px(244):
            raise ValueError("结尾卡片英文标识过长：%s" % tag)
        d.text((px(x_name + 2), px(cy + 29)), tag, font=_mono(tag_size * s),
               fill=MUTED_LIGHT, anchor="lm")
        for (x, _mw, _label), lines in zip(cols, cell_cache[i]):
            yy = cy - (len(lines) - 1) * body_line_h / 2.0
            for line in lines:
                d.text((px(x), px(yy)), line, font=body_font, fill=BODY, anchor="lm")
                yy += body_line_h
    return img


# ---------- ASS ----------
class Ctx:
    def __init__(self, plan, W, H, anim, platform, duration=None):
        self.plan, self.W, self.H = plan, W, H
        self.sx, self.sy = W / 1920.0, H / 1080.0
        self.s = self.sy
        self.anim = anim
        self.platform = platform
        self.duration = duration

    def X(self, v):
        return v * self.sx

    def Y(self, v):
        return v * self.sy

    def S(self, v):
        return v * self.sy


def _is_mac(platform):
    return platform == "darwin"


def _ass_fs(em, style, platform):
    if style in ("F_regular", "F_semibold", "F_light"):
        return em * (1.4 if _is_mac(platform) else 1.0)
    if style == "F_mono":
        return em * (1.2 if _is_mac(platform) else 1.0)
    return em


def _ass_styles(platform):
    if platform == "darwin":
        return [("F_regular", "PingFang SC", 0), ("F_semibold", "PingFang SC", -1),
                ("F_light", "Hiragino Sans GB", 0),
                ("F_num_light", "Helvetica Neue", 0), ("F_num_med", "Helvetica Neue", -1),
                ("F_mono", "Menlo", 0)]
    if platform == "win32":
        return [("F_regular", "Microsoft YaHei", 0), ("F_semibold", "Microsoft YaHei", -1),
                ("F_light", "Microsoft YaHei Light", 0),
                ("F_num_light", "Arial", 0), ("F_num_med", "Arial", -1), ("F_mono", "Consolas", 0)]
    return [("F_regular", "Noto Sans CJK SC", 0), ("F_semibold", "Noto Sans CJK SC", -1),
            ("F_light", "Noto Sans CJK SC Light", 0),
            ("F_num_light", "DejaVu Sans", 0), ("F_num_med", "DejaVu Sans", -1),
            ("F_mono", "DejaVu Sans Mono", 0)]


def _clean_lines(text):
    raw = str(text or "").replace("\\N", "\n")
    return [RP.clean(line) for line in raw.split("\n") if line.strip()]


def _at(s, e, style, tags, text):
    return "Dialogue: 0,%s,%s,%s,,0,0,0,,{%s}%s" % (RP.ass_time(s), RP.ass_time(e), style, tags, text)


def _fad(pair, no_out=False):
    return "\\fad(%d,%d)" % (int(pair[0]), 0 if no_out else int(pair[1]))


def _col(hexcolor):
    return "\\1c%s" % RP.ass_color(hexcolor)


def _shape(cx, cy, w, h, r, color_hex, s, e, pair, layer=-1, no_out=False):
    path = RP.rounded_bar(cx, cy, w, h, r)
    tags = ("\\an7\\pos(0,0)%s\\p1\\bord0\\shad0%s" % (_fad(pair, no_out), _col(color_hex)))
    return "Dialogue: %d,%s,%s,F_regular,,0,0,0,,{%s}%s{\\p0}" % (
        layer, RP.ass_time(s), RP.ass_time(e), tags, path)


def _line_dialogue(x, y, text, em, style, color, fade, platform, anchor="la",
                   slide=0, duration_ms=260, bline=False, clip=None):
    """x/y 是 ASS 锚点坐标（已经缩放）。slide>0 时先下移再上移落定。"""
    fs = _ass_fs(em, style, platform)
    a = {"la": 7, "lm": 4, "ma": 8, "mm": 5, "ra": 6, "rm": 6}[anchor]
    pos = "\\an%d\\pos(%.1f,%.1f)" % (a, x, y)
    if slide:
        pos = "\\an%d\\move(%.1f,%.1f,%.1f,%.1f,0,%d)" % (a, x, y + slide, x, y, duration_ms)
    t = "{\\%s\\fs%.1f\\bord0\\shad0%s" % (pos[1:], fs, fade) if False else "{\\%s\\fs%.1f\\bord0\\shad0%s%s}" % (
        pos[1:], fs, _col(color), fade)
    return t + text


def _add_lines(out, s, e, bgfade, x, y, text, em, style, color, platform, anchor="la", slide=0, alpha=False):
    # helper unused for now
    return out


def _caption_specs():
    return {
        "固定口播条": (960, 926, 58, True, 1720),
        "编号说明卡": (1273, 930, 52, True, 1040),
        "说明文字": (960, 926, 54, True, 1700),
        "上下分行标题": (1378, 894, 44, True, 880),
        "大字强调": (960, 1014, 44, False, 1600),
        "结尾": (960, 1014, 44, False, 1600),
        "居中图片": (960, 1014, 42, False, 1560),
        "显示md文档": (960, 1018, 40, False, 1600),
        "视频讲解": (960, 960, 44, True, 1180),
        "钩子": (960, 990, 52, True, 1500),
        "金句": (960, 1018, 44, False, 1600),
    }


def _ass_caption(it, ctx):
    """固定口播条 D 方案：深海蓝半透明圆角框＋雾白细描边＋雾白字；无前置标记。"""
    a = ctx.anim
    act = _overlap_style(it, ctx.plan)
    cx0, cy0, base, _light, max_w0 = _caption_specs().get(act, _caption_specs()["固定口播条"])
    text = RP.clean(it.get("text") or "")
    if not text:
        return []
    lines = [ln for ln in text.split("\\N")]
    em = max(40 * ctx.s, base * ctx.s - 6 * ctx.s)
    padx = lambda e: max(28.0 * ctx.s, 0.62 * e)
    pady = lambda e: max(12.0 * ctx.s, 0.26 * e)
    max_w = max_w0 * ctx.sx
    for _ in range(6):
        tw = max(_text_w(line, em, "semibold") for line in lines)
        bw = tw + 2 * padx(em)
        if bw <= max_w + 0.5:
            break
        scale = max(0.45, (max_w - 2 * padx(em)) / max(1.0, tw))
        em *= scale
    px, py = padx(em), pady(em)
    tw = max(_text_w(line, em, "semibold") for line in lines)
    bw = int(round(tw + 2 * px))
    bh = int(round(em * 1.34 * max(1, len(lines)) + 2 * py))
    cx, cy = ctx.X(cx0), ctx.Y(cy0)
    if act == "钩子":
        # 硬保证：钩子字幕框完全位于视频画框（底边 y=908）之下、画面底边之上。
        top_limit, bot_limit = ctx.Y(932), ctx.Y(1062)
        if bh > bot_limit - top_limit:
            k = (bot_limit - top_limit) / float(bh)
            em *= k
            px, py = padx(em), pady(em)
            tw = max(_text_w(line, em, "semibold") for line in lines)
            bw = int(round(tw + 2 * px))
            bh = int(round(em * 1.34 * max(1, len(lines)) + 2 * py))
        cy = max(cy, top_limit + bh / 2.0)
    r = max(6.0, 20.0 * ctx.s)
    s, e = float(it["start"]), float(it["end"])
    fade = _fad(a["caption_fade"])
    out = []
    # 轻微底部投影，增强半透框在人物与亮背景上的层次
    shadow_path = RP.rounded_bar(cx, cy + 5 * ctx.s, bw, bh, r)
    out.append("Dialogue: 0,%s,%s,F_regular,,0,0,0,,{\\an7\\pos(0,0)\\p1\\bord0\\shad0\\blur%.1f\\1c%s\\1a&H9E&%s}%s{\\p0}" % (
        RP.ass_time(s), RP.ass_time(e), max(2.0, 7.0 * ctx.s), RP.ass_color(HEX_CAPTION_SHADOW), fade, shadow_path))
    # D 方案框体：深海蓝半透明 + 雾白 2px 描边（ASS α 值：0=不透明，255=全透明）
    box_path = RP.rounded_bar(cx, cy, bw, bh, r)
    out.append("Dialogue: 1,%s,%s,F_regular,,0,0,0,,{\\an7\\pos(0,0)\\p1\\bord%.1f\\shad0\\1c%s\\1a&H85&\\3c%s\\3a&H09&%s}%s{\\p0}" % (
        RP.ass_time(s), RP.ass_time(e), max(1.0, 2.0 * ctx.s), RP.ass_color(HEX_INK), RP.ass_color(HEX_WHITE),
        fade, box_path))
    fs = _ass_fs(em, "F_semibold", ctx.platform)
    out.append("Dialogue: 2,%s,%s,F_semibold,,0,0,0,,{\\an5\\pos(%.1f,%.1f)\\fs%.1f\\bord0\\shad0\\1c%s%s}%s" % (
        RP.ass_time(s), RP.ass_time(e), cx, cy, fs, RP.ass_color(HEX_WHITE), fade, text))
    return out

def _ass_panel(it, ctx):
    a = ctx.anim
    rows = _clean_lines(it.get("text") or "")
    if not rows:
        return []
    title, body = rows[0], rows[1:]
    s, e = float(it["start"]), float(it["end"])
    n = len(body)
    shift = max(0, n - 2) * 58 * ctx.s
    tx, ty = ctx.X(132), ctx.Y(414) - shift
    title_em = _fit(title, 58 * ctx.s, 510 * ctx.sx, "semibold", 28 * ctx.s)
    out = []
    fs_t = _ass_fs(title_em, "F_semibold", ctx.platform)
    out.append("Dialogue: 1,%s,%s,F_semibold,,0,0,0,,{\\an7\\pos(%.1f,%.1f)\\fs%.1f\\bord0\\shad0%s%s}%s" % (
        RP.ass_time(s), RP.ass_time(e), tx, ty, fs_t, _col(HEX_INK), _fad(a["panel_fade"]), title))
    _, times = RP.panel_item_times(it)
    circles = "①②③④⑤⑥⑦⑧⑨⑩"
    fit_em = 43 * ctx.s
    if body:
        longest = max(body, key=lambda x: _text_w(x, 1.0, "regular"))
        fit_em = _fit(longest, fit_em, 455 * ctx.sx, "regular", 24 * ctx.s)
    fs_b = _ass_fs(fit_em, "F_regular", ctx.platform)
    for k, row in enumerate(body):
        t = float(times[k]) if k < len(times) else s
        t = min(max(t, s), e)
        cy = ctx.Y(590) - shift + k * ctx.Y(114)
        cy = min(cy, ctx.Y(990))
        num = circles[k] if k < len(circles) else str(k + 1)
        fade = _fad(a["item_fade"])
        num_em = ctx.S(43)
        out.append("Dialogue: 1,%s,%s,F_regular,,0,0,0,,{\\an4\\move(%.1f,%.1f,%.1f,%.1f,0,240)\\fs%.1f\\bord0\\shad0%s%s}%s" % (
            RP.ass_time(t), RP.ass_time(e), ctx.X(134), cy + 14 * ctx.s, ctx.X(134), cy,
            _ass_fs(num_em, "F_regular", ctx.platform), _col(HEX_MUTED), fade, num))
        out.append("Dialogue: 1,%s,%s,F_regular,,0,0,0,,{\\an4\\move(%.1f,%.1f,%.1f,%.1f,0,240)\\fs%.1f\\bord0\\shad0%s%s}%s" % (
            RP.ass_time(t), RP.ass_time(e), ctx.X(207), cy + 14 * ctx.s, ctx.X(207), cy,
            fs_b, _col(HEX_INK_SOFT), fade, row))
    return out

def _ass_emphasis(it, ctx):
    a = ctx.anim
    rows = _clean_lines(it.get("text") or "")
    if not rows:
        return []
    s, e = float(it["start"]), float(it["end"])
    _, times = RP.panel_item_times(it)
    left_base, right_base = 62 * ctx.s, 62 * ctx.s
    out = []
    for k, row in enumerate(rows):
        side_left = (k % 2 == 0)
        max_w = (650 if side_left else 730) * ctx.sx
        raw = row
        em = _fit(raw.replace("|", ""), (left_base if side_left else right_base), max_w, "regular", 28 * ctx.s)
        x = ctx.X(110 if side_left else 1080)
        y = ctx.Y(482 + (k // 2) * 122)
        t = s if k == 0 else (float(times[k - 1]) if k - 1 < len(times) else s)
        t = min(max(t, s), e)
        fade = _fad(a["item_fade"])
        pos = "\\an7\\move(%.1f,%.1f,%.1f,%.1f,0,280)" % (x, y + 14 * ctx.s, x, y)
        fs = _ass_fs(em, "F_regular", ctx.platform)
        if "|" in raw:
            soft, strong = raw.split("|", 1)
            body = soft + "{\\b1}" + strong + "{\\b0}"
        else:
            body = ("{\\b1}" + raw + "{\\b0}") if not side_left else raw
        out.append("Dialogue: 1,%s,%s,F_regular,,0,0,0,,{%s\\fs%.1f\\bord0\\shad0%s%s}%s" % (
            RP.ass_time(t), RP.ass_time(e), pos, fs, _col(HEX_WHITE), fade, body))
    return out


def _ass_title2(it, ctx):
    a = ctx.anim
    rows = _clean_lines(it.get("text") or "")
    if not rows:
        return []
    s, e = float(it["start"]), float(it["end"])
    small = rows[0] if len(rows) >= 2 else ""
    if len(rows) <= 2:
        big = rows[1:] if len(rows) > 1 else rows
        hint = None
    else:
        big = rows[1:-1]
        hint = rows[-1]
    if not big:
        big = [""]
    maxw = 680 * ctx.sx
    small_em = _fit(small, 35 * ctx.s, maxw, "regular", 20 * ctx.s) if small else 0
    big_em_base = 104 * ctx.s
    big_em = big_em_base
    for row in big:
        big_em = min(big_em, _fit(row, big_em_base, maxw, "semibold", 40 * ctx.s))
    hint_em = _fit(hint, 32 * ctx.s, maxw, "regular", 18 * ctx.s) if hint else 0
    small_h = small_em * 1.28 if small else 0
    big_h = big_em * 1.28
    hint_h = hint_em * 1.4 if hint else 0
    total = small_h + (32 * ctx.s if small else 0) + (24 * ctx.s if big else 0) + len(big) * big_h + (
        (28 * ctx.s + hint_h) if hint else 0)
    top = ctx.Y(606) - total / 2.0
    out = []
    y = top
    out.append(_shape(ctx.X(175), y + small_h + 18 * ctx.s, 62 * ctx.sx, 3 * ctx.s, 1.5 * ctx.s,
                      HEX_ACCENT, s, e, a["title_fade"], no_out=False))
    if small:
        fs = _ass_fs(small_em, "F_regular", ctx.platform)
        out.append("Dialogue: 1,%s,%s,F_regular,,0,0,0,,{\\an7\\pos(%.1f,%.1f)\\fs%.1f\\bord0\\shad0%s%s}%s" % (
            RP.ass_time(s), RP.ass_time(e), ctx.X(140), y, fs, _col(HEX_MUTED), _fad(a["title_fade"]), small))
        y += small_h + 32 * ctx.s
    y += 24 * ctx.s
    for row in big:
        fs = _ass_fs(big_em, "F_semibold", ctx.platform)
        out.append("Dialogue: 1,%s,%s,F_semibold,,0,0,0,,{\\an7\\pos(%.1f,%.1f)\\fs%.1f\\bord0\\shad0%s%s}%s" % (
            RP.ass_time(s), RP.ass_time(e), ctx.X(134), y, fs, _col(HEX_INK), _fad(a["key_fade"]), row))
        y += big_h
    if hint:
        y += 28 * ctx.s
        fs = _ass_fs(hint_em, "F_regular", ctx.platform)
        out.append("Dialogue: 1,%s,%s,F_regular,,0,0,0,,{\\an7\\pos(%.1f,%.1f)\\fs%.1f\\bord0\\shad0%s%s}%s" % (
            RP.ass_time(s), RP.ass_time(e), ctx.X(140), y, fs, _col(HEX_BODY), _fad(a["item_fade"]), hint))
    return out


def _ass_key(it, ctx):
    a = ctx.anim
    rows = _clean_lines(it.get("text") or "")
    if not rows:
        return []
    s, e = float(it["start"]), float(it["end"])
    # 大字强调在 expand_plan 中已按左右拆成两条：每条只负责自己一侧。
    if len(rows) >= 2:
        entries = [(rows[0], True), (rows[1], False)]
    else:
        entries = [(rows[0], (it.get("pos") or "left") != "right")]
    out = []
    # 上下细线只画在本条目负责的一侧
    xsides = [342, 1584] if len(entries) > 1 else ([342] if entries[0][1] else [1584])
    for cx in xsides:
        out.append(_shape(ctx.X(cx), ctx.Y(388), 168 * ctx.sx, 3 * ctx.s, 1.5 * ctx.s, HEX_ACCENT, s, e, a["key_fade"], -1))
        out.append(_shape(ctx.X(cx), ctx.Y(734), 168 * ctx.sx, 2 * ctx.s, 1 * ctx.s, HEX_ACCENT_LIGHT, s, e, a["key_fade"], -1))
    for row, left in entries:
        cx = ctx.X(342 if left else 1584)
        cy = ctx.Y(562)
        if _is_numeric(row):
            fam, kind = ("F_num_light", "hn_light") if left else ("F_num_med", "hn_medium")
            base = (176 if left else 182) * ctx.s
        else:
            fam, kind = ("F_light", "light") if left else ("F_semibold", "semibold")
            base = (150 if left else 160) * ctx.s
        em = _fit(row, base, 545 * ctx.sx, kind, 40 * ctx.s)
        fs = _ass_fs(em, fam, ctx.platform)
        out.append("Dialogue: 1,%s,%s,%s,,0,0,0,,{\\an5\\pos(%.1f,%.1f)\\fs%.1f\\bord0\\shad0%s%s}%s" % (
            RP.ass_time(s), RP.ass_time(e), fam, cx, cy, fs,
            _col(HEX_INK if not left else HEX_KEY_LEFT), _fad(a["key_fade"]), row))
    return out

def _ass_ending(it, ctx):
    a = ctx.anim
    rows = _clean_lines(it.get("text") or "")
    text = "".join(rows)
    s, e = float(it["start"]), float(it["end"])
    out = [_shape(ctx.X(960), ctx.Y(882), 336 * ctx.sx, 2 * ctx.s, 1 * ctx.s, HEX_ACCENT, s, e,
                  a["key_fade"], -1, no_out=True)]
    if not text:
        return out
    cut = (len(text) + 1) // 2
    left, right = text[:cut], text[cut:]
    for part, cx in ((left, 382), (right, 1540)):
        if not part:
            continue
        em = _fit(part, 172 * ctx.s, 500 * ctx.sx, "semibold", 50 * ctx.s)
        fs = _ass_fs(em, "F_semibold", ctx.platform)
        out.append("Dialogue: 1,%s,%s,F_semibold,,0,0,0,,{\\an5\\pos(%.1f,%.1f)\\fs%.1f\\bord0\\shad0%s%s}%s" % (
            RP.ass_time(s), RP.ass_time(e), ctx.X(cx), ctx.Y(574), fs, _col(HEX_INK),
            _fad(a["key_fade"], no_out=True), part))
    return out


def _ass_jinju(it, ctx):
    a = ctx.anim
    rows = _clean_lines(it.get("text") or "")
    if not rows:
        return []
    rows = rows[:3]
    s, e = float(it["start"]), float(it["end"])
    out = [_shape(ctx.X(960), ctx.Y(426), 192 * ctx.sx, 2 * ctx.s, 1 * ctx.s, HEX_ACCENT, s, e, a["key_fade"], -1)]
    base = (88 if len(rows) <= 2 else 80) * ctx.s
    for j, row in enumerate(rows):
        base = min(base, _fit(row, base, 0.84 * ctx.W, "semibold" if j == 1 else "regular", 44 * ctx.s))
    ys = {1: [606], 2: [552, 682], 3: [498, 620, 742]}[len(rows)]
    for k, (row, yy) in enumerate(zip(rows, ys)):
        style = "F_semibold" if k % 2 == 1 else "F_regular"
        fs = _ass_fs(base, style, ctx.platform)
        out.append("Dialogue: 1,%s,%s,%s,,0,0,0,,{\\an5\\pos(%.1f,%.1f)\\fs%.1f\\bord0\\shad0%s%s}%s" % (
            RP.ass_time(s), RP.ass_time(e), style, ctx.X(960), ctx.Y(yy), fs, _col(HEX_INK),
            _fad(a["key_fade"]), row))
    return out


def _md_doc_geometry(W, H):
    sx, sy = W / 1920.0, H / 1080.0
    return (int(round(174 * sx)), int(round(156 * sy)), int(round(1572 * sx)), int(round(800 * sy)),
            int(round(30 * min(sx, sy))), int(round(64 * sy)), max(1, int(round(2 * sy))))


def _md_read_raw(path):
    try:
        raw = open(path, encoding="utf-8").read()
    except OSError:
        return []
    out = []
    for line in raw.splitlines():
        s = line.rstrip()
        if not s.strip():
            continue
        if re.match(r"^\s*```", s):
            continue
        heading = bool(re.match(r"^\s{0,3}#{1,6}\s+", s))
        s = re.sub(r"^\s{0,3}#{1,6}\s+", "", s)
        s = re.sub(r"^\s*[-*]\s+", "· ", s)
        s = s.replace("**", "").replace("__", "").replace("`", "")
        out.append((s, heading))
    return out


def _wrap_text(text, em, max_w, kind="regular"):
    if not text:
        return [""]
    if _text_w(text, em, kind) <= max_w:
        return [text]
    out, cur = [], ""
    for ch in text:
        if cur and _text_w(cur + ch, em, kind) > max_w:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


def _ass_mddoc(it, ctx):
    a = ctx.anim
    x, y, w, h, r, title_h, border = _md_doc_geometry(ctx.W, ctx.H)
    s, e = float(it["start"]), float(it["end"])
    out = []
    filename = os.path.basename(str(it.get("md") or "document.md"))
    fs_name = _ass_fs(24 * ctx.s, "F_mono", ctx.platform)
    out.append("Dialogue: 1,%s,%s,F_mono,,0,0,0,,{\\an4\\pos(%.1f,%.1f)\\fs%.1f\\bord0\\shad0%s%s}%s" % (
        RP.ass_time(s), RP.ass_time(e), x + 132 * ctx.sx, y + title_h / 2.0, fs_name,
        _col(HEX_MUTED), _fad(a["md_fade"]), filename))
    rows = _md_read_raw(str(it.get("md") or ""))
    if not rows:
        return out
    vx = x + 104 * ctx.sx
    vy = y + title_h + 24 * ctx.s
    ve = y + h - 26 * ctx.s
    vw = w - 104 * ctx.sx - 56 * ctx.sx
    body_em = 27 * ctx.s
    line_h = 40 * ctx.s
    fs_body = _ass_fs(body_em, "F_regular", ctx.platform)
    pref_no = _pf(body_em, "regular").getlength("00  ")
    lines = []
    for i, (row, heading) in enumerate(rows, 1):
        prefix = "%02d  " % i
        cont = " " * 4
        avail = max(60 * ctx.sx, vw - pref_no)
        wraps = _wrap_text(row, body_em, avail, "regular")
        for j, part in enumerate(wraps):
            lead = prefix if j == 0 else cont
            if heading:
                lines.append(lead + "{\\b1}" + part + "{\\b0}")
            else:
                lines.append(lead + part)
    # Markdown 标题只保留加粗，不改变行距；原始标题标记已剥掉。普通正文保持常规字重。
    # 全角/半角混排时用统一行高估算滚动量，CSS 式的字体高度差异对滚动安全没有补益。
    body = "\\N".join(lines)
    total_h = len(lines) * line_h
    view_h = ve - vy
    scroll = max(0.0, total_h - view_h)
    dur = max(1, int(round((e - s) * 1000)))
    clip = "\\clip(%.0f,%.0f,%.0f,%.0f)" % (vx, vy - 2 * ctx.s, vx + vw, ve)
    if scroll > 0.5:
        pos = "\\move(%.1f,%.1f,%.1f,%.1f,0,%d)" % (vx, vy, vx, vy - scroll, dur)
    else:
        pos = "\\pos(%.1f,%.1f)" % (vx, vy)
    tags = "\\an7%s%s\\fs%.1f\\bord0\\shad0%s%s" % (pos, clip, fs_body, _col(HEX_BODY), _fad(a["md_fade"]))
    out.append("Dialogue: 1,%s,%s,F_regular,,0,0,0,,{%s}%s" % (RP.ass_time(s), RP.ass_time(e), tags, body))
    return out


def _ass_videodoc(it, ctx):
    a = ctx.anim
    s, e = float(it["start"]), float(it["end"])
    out = []
    label_em = 26 * ctx.s
    out.append("Dialogue: 1,%s,%s,F_regular,,0,0,0,,{\\an7\\pos(%.1f,%.1f)\\fs%.1f\\bord0\\shad0%s%s}视频讲解" % (
        RP.ass_time(s), RP.ass_time(e), ctx.X(282), ctx.Y(184), _ass_fs(label_em, "F_regular", ctx.platform),
        _col(HEX_MUTED), _fad(a["videodoc_fade"])))
    title = RP.clean(" ".join(str(it.get("title") or "").split()))
    if title:
        em = _fit(title, 51 * ctx.s, 1170 * ctx.sx, "semibold", 30 * ctx.s)
        out.append("Dialogue: 1,%s,%s,F_semibold,,0,0,0,,{\\an7\\pos(%.1f,%.1f)\\fs%.1f\\bord0\\shad0%s%s}%s" % (
            RP.ass_time(s), RP.ass_time(e), ctx.X(278), ctx.Y(220), _ass_fs(em, "F_semibold", ctx.platform),
            _col(HEX_INK), _fad(a["title_fade"]), title))
    return out


def build_ass(plan, W, H, anim, platform):
    ctx = Ctx(plan, W, H, anim, platform)
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: %d" % W, "PlayResY: %d" % H,
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
    ]
    for name, fam, bold in _ass_styles(platform):
        lines.append("Style: %s,%s,54,&H00FFFFFF,&H00FFFFFF,&H00000000,&H60000000,%d,0,0,0,100,100,0,0,1,0,0,5,10,10,10,1"
                     % (name, fam, bold))
    lines += ["", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for it in sorted(plan["items"], key=lambda i: float(i["start"])):
        kind = it.get("kind", "caption")
        if kind == "caption":
            lines += _ass_caption(it, ctx)
            continue
        style = it.get("_style") or it.get("style")
        if style == "编号说明卡":
            lines += _ass_panel(it, ctx)
        elif style == "说明文字":
            lines += _ass_emphasis(it, ctx)
        elif style == "上下分行标题":
            lines += _ass_title2(it, ctx)
        elif style == "大字强调":
            lines += _ass_key(it, ctx)
        elif style == "结尾":
            lines += _ass_ending(it, ctx)
        elif style == "金句":
            lines += _ass_jinju(it, ctx)
        elif style == "显示md文档":
            lines += _ass_mddoc(it, ctx)
        elif style == "视频讲解":
            lines += _ass_videodoc(it, ctx)
        # 固定口播条 / 居中图片 / 钩子：没有独立花字（钩子的字幕由固定口播条逐句给出）
    return "\n".join(lines) + "\n"


# ---------- 场景：窗口、文档、图片、视频讲解 ----------
def _fade_dur(ctx, T, no_out=False):
    fin = min(ctx.anim["fx_in"] / 1000.0, max(0.06, T * 0.35))
    fout = 0.0 if no_out else min(ctx.anim["fx_out"] / 1000.0, max(0.06, T * 0.35))
    return fin, fout


def _win_block(factory, ctx, base_box, s, e, r=38, border=4, blur=30, dy=18, opacity=46,
               no_out=False, scrim=False):
    x, y, w, h = _box(ctx.sx, ctx.sy, *base_box)
    rr = max(2, int(round(r * ctx.s)))
    bb = max(2, int(round(border * ctx.s)))
    mask = factory.mask(w, h, rr)
    frame = factory.window_frame((x, y, w, h), rr, bb, blur * ctx.s, dy * ctx.s, opacity)
    T = max(0.02, e - s)
    fin, fout = _fade_dur(ctx, T, no_out)
    layers = [dict(kind="window", s=s, e=e, x=x, y=y, w=w, h=h, mask=mask,
                   fin=fin, fout=fout, no_out=no_out)]
    if scrim:
        layers.append(dict(kind="static", s=s, e=e, path=factory.scrim((x, y, w, h), rr, bb),
                           fin=fin, fout=fout, no_out=False))
    layers.append(dict(kind="static", s=s, e=e, path=frame, fin=fin, fout=fout, no_out=no_out))
    return layers


_CLIP_DUR = {}


def _probe_clip(exe, path):
    if path not in _CLIP_DUR:
        _CLIP_DUR[path] = RP.probe(exe, path)
    return _CLIP_DUR[path]


def _doc_base_geom(ctx):
    x, y, w, h, r, th, b = _md_doc_geometry(ctx.W, ctx.H)
    return (x, y, w, h), r, th, b


def _clip_base_geom(ctx):
    sx, sy = ctx.sx, ctx.sy
    x, y, w, h = _box(sx, sy, 282, 304, 1356, 762)
    r = max(2, int(round(38 * ctx.s)))
    b = max(2, int(round(4 * ctx.s)))
    return (x, y, w, h), r, b


def _prepare_layers(ctx, factory, exe):
    layers = []
    seen_visual = set()
    for it in sorted(ctx.plan["items"], key=lambda i: float(i["start"])):
        style = it.get("_style") or it.get("style")
        kind = it.get("kind", "caption")
        s, e = float(it["start"]), float(it["end"])
        if kind == "caption":
            continue
        if style == "大字强调":
            vk = (style, round(s, 3), round(e, 3))
            if vk in seen_visual:
                continue
            seen_visual.add(vk)
        no_out = (style == "结尾") or (
            style == "结尾卡片" and ctx.duration is not None and e >= float(ctx.duration) - 0.08)
        if style == "编号说明卡":
            layers += _win_block(factory, ctx, (682, 150, 1182, 902), s, e, r=36, border=4, blur=30, dy=18, opacity=46)
        elif style == "说明文字":
            layers += _win_block(factory, ctx, (44, 152, 1832, 896), s, e, r=38, border=4, blur=30, dy=18,
                                 opacity=48, scrim=True)
        elif style == "上下分行标题":
            layers += _win_block(factory, ctx, (892, 204, 972, 804), s, e, r=38, border=4, blur=30, dy=18, opacity=48)
        elif style == "大字强调":
            layers += _win_block(factory, ctx, (650, 252, 620, 620), s, e, r=30, border=4, blur=30, dy=18, opacity=44)
        elif style == "结尾":
            layers += _win_block(factory, ctx, (676, 292, 568, 568), s, e, r=28, border=7, blur=30, dy=18,
                                 opacity=54, no_out=True)
        elif style == "结尾卡片":
            T = max(0.02, e - s)
            fin, fout = _fade_dur(ctx, T, no_out)
            path = factory.ending_card(it)
            layers.append(dict(kind="static", s=s, e=e, path=path, fin=fin, fout=fout, no_out=no_out))
        elif style == "金句":
            layers += _win_block(factory, ctx, (878, 222, 164, 164), s, e, r=16, border=5, blur=20, dy=13, opacity=38)
        elif style == "钩子":
            # 画面缩为 1280×720 并上移；下方 (960,990) 留给 D 口播条，字幕不压画面
            layers += _win_block(factory, ctx, (320, 188, 1280, 720), s, e, r=36, border=4, blur=34, dy=22, opacity=54)
        elif style == "居中图片":
            T = max(0.02, e - s)
            fin, fout = _fade_dur(ctx, T)
            p = os.path.abspath(str(it.get("image") or ""))
            path, dims = factory.image_card(p, 0.61 * ctx.W, 0.72 * ctx.H, ctx.W / 2.0, ctx.Y(568), 30 * ctx.s, 4 * ctx.s)
            layers.append(dict(kind="static", s=s, e=e, path=path, fin=fin, fout=fout, no_out=False))
        elif style == "显示md文档":
            T = max(0.02, e - s)
            fin, fout = _fade_dur(ctx, T)
            (dx, dy, dw, dh), rr, th, bb = _doc_base_geom(ctx)
            path = factory.doc_card((dx, dy, dw, dh), rr, bb, th)
            layers.append(dict(kind="static", s=s, e=e, path=path, fin=fin, fout=fout, no_out=False))
            # PIP 方形小窗固定在文档右上角，与文档顶部对齐并略压在角上
            layers += _win_block(factory, ctx, (1497, 163, 246, 246), s, e, r=24, border=8, blur=24, dy=13, opacity=54)
        elif style == "视频讲解":
            T = max(0.02, e - s)
            fin, fout = _fade_dur(ctx, T)
            (cx, cy, cw, ch), rr, bb = _clip_base_geom(ctx)
            path = factory.clip_card((cx, cy, cw, ch), rr, bb)
            layers.append(dict(kind="static", s=s, e=e, path=path, fin=fin, fout=fout, no_out=False))
            clip = os.path.abspath(str(it.get("clip") or ""))
            if os.path.isfile(clip):
                cd, cw0, ch0, _ha = _probe_clip(exe, clip)
                iw, ih = max(2, cw - 2 * bb), max(2, ch - 2 * bb)
                sc = min(iw / float(cw0), ih / float(ch0))
                ow = max(2, int(round(cw0 * sc / 2.0)) * 2)
                oh = max(2, int(round(ch0 * sc / 2.0)) * 2)
                ox, oy = cx + (cw - ow) // 2, cy + (ch - oh) // 2
                mask = factory.mask(ow, oh, max(0, rr - bb))
                layers.append(dict(kind="clip", s=s, e=e, x=ox, y=oy, w=ow, h=oh, mask=mask,
                                   clip=clip, clip_dur=cd, fin=fin, fout=fout, no_out=False))
            layers += _win_block(factory, ctx, (1536, 192, 216, 216), s, e, r=22, border=8, blur=26, dy=13, opacity=56)
        # 固定口播条 本身不需要独立花字图层；只在没有其他版式的间隙用默认 01 满幅视频
    # 口播条只覆盖、没有其他版式的时间段：显示默认 01 视频画幅（D 方案口播条样式）
    caps = [(float(it["start"]), float(it["end"])) for it in ctx.plan["items"] if it.get("kind") == "caption"]
    cover = [(float(it["start"]), float(it["end"])) for it in ctx.plan["items"] if it.get("kind") != "caption"]
    for gs, ge in _subtract(caps, cover):
        if ge - gs > 0.02:
            layers += _win_block(factory, ctx, (44, 152, 1832, 896), gs, ge, r=38, border=4, blur=30, dy=18, opacity=48)
    return layers


def _collect_layers(layers):
    """给图层登记静态 PNG 输入与 clip 输入槽位，避免同一路输入被重复消费。"""
    statics, clips = [], []
    for L in layers:
        if L["kind"] == "static":
            L["_path_slot"] = len(statics)
            statics.append(L["path"])
        elif L["kind"] in ("window", "clip"):
            L["_mask_slot"] = len(statics)
            statics.append(L["mask"])
            if L["kind"] == "clip":
                L["_clip_slot"] = len(clips)
                clips.append(L["clip"])
    return statics, clips


def _filtergraph(layers, static_base, clip_base, ass_path, still_picks=None, fps=30):
    """生成 ffmpeg 滤镜图。返回 (filtergraph, 输出标签)。输入 0=海盐渐变底，1=原视频。"""
    parts, last, n = [], "0:v", 0
    for L in layers:
        s, e = float(L["s"]), float(L["e"])
        d = max(0.02, e - s)
        fin = max(0.02, min(L["fin"], d * 0.48))
        fout = 0.0 if L.get("no_out") else max(0.02, min(L["fout"], d * 0.48))
        fade_in = f"fade=t=in:st=0:d={fin:.3f}:alpha=1"
        fade_out = "" if L.get("no_out") else f",fade=t=out:st={max(0.0, d - fout):.3f}:d={fout:.3f}:alpha=1"
        gb_in = f"fade=t=in:st={s:.3f}:d={fin:.3f}:alpha=1"
        gb_out = "" if L.get("no_out") else f",fade=t=out:st={max(s, e - fout):.3f}:d={fout:.3f}:alpha=1"
        if L["kind"] == "static":
            idx = static_base + L["_path_slot"]
            parts.append(f"[{idx}:v]format=rgba,{gb_in}{gb_out}[s{n}];")
            parts.append(f"[{last}][s{n}]overlay=0:0:enable='between(t,{s:.3f},{e:.3f})':eof_action=pass[v{n}];")
        elif L["kind"] == "window":
            mi = static_base + L["_mask_slot"]
            w, h, x, y = L["w"], L["h"], L["x"], L["y"]
            parts.append(f"[1:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS,"
                         f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,format=rgb24[wr{n}];")
            parts.append(f"[{mi}:v]format=gray,trim=duration={d:.3f},setpts=PTS-STARTPTS[wm{n}];")
            parts.append(f"[wr{n}][wm{n}]alphamerge,{fade_in}{fade_out},setpts=PTS+{s:.3f}/TB[wl{n}];")
            parts.append(f"[{last}][wl{n}]overlay=x={x}:y={y}:enable='between(t,{s:.3f},{e:.3f})':eof_action=pass[v{n}];")
        elif L["kind"] == "clip":
            mi = static_base + L["_mask_slot"]
            ci = clip_base + L["_clip_slot"]
            w, h, x, y = L["w"], L["h"], L["x"], L["y"]
            cd = float(L.get("clip_dur") or 0.0)
            pd = min(cd, d) if cd > 0 else d
            hold = max(0.0, d - pd)
            hold_tag = f"tpad=stop_mode=clone:stop_duration={hold:.3f}," if hold > 0.01 else ""
            parts.append(f"[{ci}:v]setpts=PTS-STARTPTS,trim=start=0:end={pd:.3f},setpts=PTS-STARTPTS,"
                         f"scale={w}:{h},setsar=1,{hold_tag}trim=duration={d:.3f},setpts=PTS-STARTPTS,format=rgb24[cr{n}];")
            parts.append(f"[{mi}:v]format=gray,trim=duration={d:.3f},setpts=PTS-STARTPTS[cm{n}];")
            parts.append(f"[cr{n}][cm{n}]alphamerge,{fade_in}{fade_out},setpts=PTS+{s:.3f}/TB[cl{n}];")
            parts.append(f"[{last}][cl{n}]overlay=x={x}:y={y}:enable='between(t,{s:.3f},{e:.3f})':eof_action=pass[v{n}];")
        last, n = f"v{n}", n + 1
    # fps 归一 + ASS；截图时在 ASS 之后按帧号 select，避免文字时间轴被截断
    if still_picks:
        frames = [max(0, int(round(t * fps))) for t in still_picks]
        expr = "+".join("eq(n\\,%d)" % f for f in frames)
        tail = (f"[{last}]fps={fps},ass='{ass_path}',select='{expr}',setpts=PTS-STARTPTS,format=rgb24[v]")
    else:
        tail = f"[{last}]fps={fps},ass='{ass_path}',format=yuv420p[v]"
    parts.append(tail)
    return ";".join(p.rstrip(";") for p in parts), "v"


# ---------- 渲染入口 ----------
def _input_args(exe, bg_path, src, statics, clips, duration, sfx_path=None):
    args = [exe, "-hide_banner", "-loglevel", "error", "-y",
            "-filter_complex_threads", "1", "-filter_threads", "1",
            "-loop", "1", "-framerate", "30", "-t", "%.3f" % duration, "-i", bg_path,
            "-i", src]
    for p in statics:
        args += ["-loop", "1", "-framerate", "30", "-t", "%.3f" % duration, "-i", p]
    for p in clips:
        args += ["-i", p]
    if sfx_path:
        args += ["-i", sfx_path]
    return args


def _select_stills(plan, duration, stills_times):
    if stills_times:
        picks = [(round(float(t), 2), "指定", "") for t in str(stills_times).split(",") if t.strip()]
    else:
        picks = RP.pick_keyframes(plan, duration)
    return sorted(picks, key=lambda z: z[0])


def _print_table(items):
    print("%-13s %-14s %-10s %s" % ("时间", "样式", "字体", "文案"))
    for it in items:
        kind = it.get("kind", "caption")
        style = it.get("_style") or kind
        label = str(it.get("text") or "").replace("\n", " / ").replace("|", "")
        if kind == "image":
            label += " [图片:%s]" % os.path.basename(str(it.get("image", "")))
        if kind == "mddoc":
            label += " [md:%s]" % os.path.basename(str(it.get("md", "")))
        if kind == "videodoc":
            label += " [视频:%s · 标题:%s]" % (os.path.basename(str(it.get("clip", ""))), it.get("title", ""))
        if style == "结尾卡片":
            label = "%s（%d 行）" % (it.get("title", ""), len(it.get("rows") or []))
        print("%-13s %-14s %-10s %s" % ("%.1f-%.1fs" % (float(it["start"]), float(it["end"])),
                                         style, "PingFang", label))


def run(plan, args, rp, src, duration, W, H, has_audio, chapters, exe):
    """配色包主入口；plan 已经 expand_plan + validate_plan。"""
    global RP
    RP = rp
    pack = getattr(args, "style_pack", None)
    if not pack:
        sys.exit("尚未选择配色包：请先根据画面、穿衣颜色与视频内容推荐，并经用户确认后再传入")
    set_style_pack(pack)
    anim = rp.PACK_ANIM[pack]
    platform = "darwin" if sys.platform == "darwin" else "win32" if sys.platform.startswith("win") else "linux"
    if any((it.get("_style") == "结尾卡片") for it in plan.get("items", [])) and abs(W / float(H) - 16 / 9.0) > 0.025:
        sys.exit("「结尾卡片」仅支持 16:9 画幅（当前 %dx%d）" % (W, H))
    ctx = Ctx(plan, W, H, anim, platform, duration=duration)
    work = tempfile.mkdtemp(prefix="premium_pack_")
    try:
        bg_path = os.path.join(work, "bg.png")
        _ease_bg(W, H).convert("RGB").save(bg_path)
        ass_path = os.path.join(work, "sub.ass")
        with open(ass_path, "w", encoding="utf-8") as fh:
            fh.write(build_ass(plan, W, H, anim, platform))
        factory = AssetFactory(W, H, work)
        try:
            layers = _prepare_layers(ctx, factory, exe)
        except ValueError as e:
            sys.exit("结尾卡片渲染失败：%s" % e)
        statics, clips = _collect_layers(layers)

        if args.stills:
            picks = _select_stills(plan, duration, args.stills_times)
            if not picks:
                sys.exit("方案里没有可截图的关键样式段")
            outdir = os.path.abspath(args.stills)
            os.makedirs(outdir, exist_ok=True)
            graph, _ = _filtergraph(layers, 2, 2 + len(statics), ass_path,
                                    still_picks=[t for t, _, _ in picks], fps=30)
            cmd = _input_args(exe, bg_path, src, statics, clips, duration)
            cmd += ["-filter_complex", graph, "-map", "[v]", "-fps_mode", "vfr"]
            if len(picks) == 1:
                cmd += ["-frames:v", "1"]
            cmd += [os.path.join(outdir, "kf_%02d.jpg")]
            p = subprocess.run(cmd, capture_output=True, text=True)
            if p.returncode != 0:
                sys.exit("%s关键画面渲染失败:\n%s" % (pack, p.stderr[-3500:]))
            shots = sorted(glob.glob(os.path.join(outdir, "kf_*.jpg")))
            if chapters and not args.no_progress:
                from chapter_overlay import draw_progress_frame
                for shot, (t, _, _) in zip(shots, picks):
                    im = Image.open(shot).convert("RGBA")
                    im = draw_progress_frame(im, t, duration, chapters, pack)
                    im.convert("RGB").save(shot, quality=95)
            named = []
            for i, (shot, (t, name, label)) in enumerate(zip(shots, picks), 1):
                dst = os.path.join(outdir, "%02d_%05.1fs_%s.jpg" % (i, t, name))
                os.replace(shot, dst)
                named.append(dst)
                print("%02d  %5.1fs  %-14s %s" % (i, t, name, label))
            if named:
                rp.contact_sheet(named, ["%.1fs %s" % (t, name) for t, name, _ in picks[:len(named)]],
                                 os.path.join(outdir, "contact.jpg"))
            if chapters and not args.no_progress:
                print("已叠加章节进度条（%s）：%s" % (pack, "｜".join(
                    "%s %s" % (rp.fmt_ts(st), nm) for nm, st in chapters)))
            print("已输出 %d 张关键画面截图及拼图: %s（未生成或修改视频）" % (len(named), outdir))
            return

        base_name = os.path.splitext(os.path.basename(src))[0]
        output = os.path.abspath(args.output) if args.output else os.path.join(
            os.getcwd(), base_name + "_" + pack + "字幕预览.mp4")
        if output == src:
            sys.exit("输出路径不能与原片相同，原片始终保留")
        if args.output and os.path.dirname(os.path.abspath(args.output)):
            os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)

        # 音效轨（共用合成器）；不提供 --no-sfx 时使用
        sfx_path = None
        if not args.no_sfx:
            track = rp.build_sfx_track(sorted(plan["items"], key=lambda i: float(i["start"])), duration)
            if np.abs(track).max() > 0:
                sfx_path = os.path.join(work, "sfx.wav")
                pcm = (np.clip(track[: int(duration * rp.SR)], -1, 1) * 32767).astype("<i2")
                with wave.open(sfx_path, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(rp.SR)
                    wf.writeframes(pcm.tobytes())
        graph, _ = _filtergraph(layers, 2, 2 + len(statics), ass_path, still_picks=None, fps=30)
        if sfx_path:
            sidx = 2 + len(statics) + len(clips)
            if has_audio:
                graph += (";[1:a]volume=1.0[sa];[%d:a]volume=%.2f[sb];"
                          "[sa][sb]amix=inputs=2:duration=first:normalize=0[a]" % (sidx, args.sfx_volume))
            else:
                graph += ";[%d:a]volume=%.2f,apad[a]" % (sidx, args.sfx_volume)
        cmd = _input_args(exe, bg_path, src, statics, clips, duration, sfx_path)
        with_bar = bool(chapters) and not args.no_progress
        raw_out = os.path.join(work, "preview_no_bar.mp4") if with_bar else output
        cmd += ["-t", "%.3f" % duration, "-filter_complex", graph, "-map", "[v]"]
        if sfx_path:
            cmd += ["-map", "[a]"]
        elif has_audio:
            cmd += ["-map", "1:a?"]
        cmd += ["-c:v", "libx264", "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p"]
        cmd += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", raw_out]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            sys.exit("%s视频渲染失败:\n%s" % (pack, p.stderr[-3500:]))
        if with_bar:
            ch_json = os.path.join(work, "chapters.json")
            with open(ch_json, "w", encoding="utf-8") as fh:
                json.dump([{"name": nm, "start": st} for nm, st in chapters], fh, ensure_ascii=False, indent=2)
            bar_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "add_progress_bar.py")
            p2 = subprocess.run([sys.executable, bar_script, "--style-pack", pack, "--input", raw_out,
                                 "--chapters", "@" + ch_json, "--output", output],
                                capture_output=True, text=True)
            if p2.returncode != 0:
                sys.exit("%s章节进度条叠加失败:\n%s" % (pack, (p2.stderr or p2.stdout)[-3500:]))
        print("已输出: %s  (%dx%d, %.1fs)" % (output, W, H, duration))
        if with_bar:
            print("已叠加章节进度条（%s）：%s" % (pack, "｜".join(
                "%s %s" % (rp.fmt_ts(st), nm) for nm, st in chapters)))
        _print_table(sorted(plan["items"], key=lambda i: float(i["start"])))
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------- 文案方案（--text-plan，七套配色包共用的样式表） ----------
def export_text_plan(plan, out, src_name=None):
    items = sorted(plan["items"], key=lambda i: float(i["start"]))
    name_of = lambda n: RP.STYLE_ALIASES.get(n, n)
    chapters = RP.resolve_chapters(plan, numbered=False)
    ch_summary = "｜".join("%s %s" % (RP.fmt_ts(st), nm) for nm, st in chapters)
    lines = [
        "# 剪辑文案方案（待确认）", "",
        "- 视频：`%s`" % os.path.basename(str(plan.get("video", ""))),
        "- 方案：`%s`" % (src_name or "剪辑方案.json"),
        "- 配色包：待定（剪辑方案确认后，按画面、穿衣颜色与视频内容推荐，经你确认后才出图）",
        "- 章节划分：%s" % (ch_summary if chapters else "未填写 chapters（请在方案 JSON 顶层补上，截图与成片会自动叠加章节进度条）"),
        "- 口播字幕：`固定口播条`（全片统一采用 D 方案：深色半透明圆角框＋浅色 2px 细描边＋浅色 semibold 字，无前置方块标记；按所在版式自动落位，字号过长自动缩）",
        "- 片尾（成片最后 2 秒固定，自动叠加、不可改）：`结尾` 花字＋`固定口播条` 字幕，文案均为「%s」；正文、花字与结尾卡片请在「视频时长 − 2 秒」前收束，最后 2 秒不再口播。" % RP.ENDING_TEXT,
        "", "## 一、样式表（锁定，只有名字和文本可改）", "",
        "| 样式名 | 用途 | 锁定版式（海盐蓝 / 雾玫粉 / 杏桃香槟 / 薰衣月砂 / 森雾亚麻 / 晴空柔黄 / 竹月茶金共用） |", "|---|---|---|",
        "| 固定口播条 | 逐句口播字幕 | D 方案：深色半透圆角框＋浅色边＋浅色字；无前置标记；按所在版式自动落位；钩子下方落位不压画面 |",
        "| 编号说明卡 | 一个主题＋2–5 条并列要点 | 浅色画布左文右画幅；标题＋①②③ 要点 |",
        "| 说明文字 | 长句解释、分步骤、总结 | 满幅视频压暗；两行分列人物左右 |",
        "| 上下分行标题 | 章节、概念标题 | 小引题＋大标题＋可选步骤提示；右侧圆角白边视频 |",
        "| 大字强调 | 左右两组短字概括 | 中间正方形人像；两侧大号文字/数字 |",
        "| 结尾 | 片尾肖像页（最后 2 秒由脚本自动生成；`text` 固定「我是雨小洛，下期视频见」） | 配色包浅色渐变底；正方形肖像居中＋主色细线；花字分列两侧；同段叠同文 `固定口播条` 字幕 |",
        "| 居中图片 | 重点展示一张图片（方案 A：压暗＋中央 60%） | 浅色画册页；图片加白边居中，不压暗图片 |",
        "| 显示md文档 | 播放一段 .md 提示词（文字较多） | 浅色文档窗；右上正方形真人小窗；正文按时间段匀速滚动 |",
        "| 视频讲解 | 播放一段讲解视频（顶部标题栏显示标题文案） | 浅色画布；16:9 圆角讲解画幅；右上正方形真人小窗 |",
        "| 钩子 | 视频开头钩子（旧名「大头伸出」；必须 0 秒开始、至少 5 秒，段内只叠固定口播条） | 不做抠像；视频缩小到居中的圆角矩形白边框 |",
        "| 金句 | 一句金句，1–3 行 | 配色包浅色渐变底；上方正方形小像＋居中深色大字 |",
        "| 结尾卡片 | 全屏收束页：标题＋副题＋2–5 行对照表（标题信息与对照行在第八、九节修改；段内不再叠口播条） | 配色包浅色渐变底；大标题＋右上总数；圆角浅色卡内四栏对照表；22px 语义断行不拆词，按内容自动缩字号 |",
        "", "> 钩子：旧方案写「大头伸出」仍可识别，新方案统一写「钩子」。",
        "> 上下分行标题：第 1 行＝小引题；最后 1 行（仅 3 行以上时）＝步骤提示；中间行＝大标题（可多行）。",
        "> 文档/图片/讲解视频的素材路径与标题在下方第四～六节修改；外观一律由锁定样式决定。",
        "", "## 二、花字文本（按时间顺序）", "",
        "> 直接改「文本」列；换行写 `<br>`，`说明文字` 里细体/粗体可用 `|` 分隔。结尾卡片内容在第八、九节修改。", "",
        "| 序号 | 时间 | 样式名 | 文本 |", "|---|---|---|---|",
    ]
    for idx, it in enumerate(items, 1):
        n = name_of(it.get("style"))
        if n in ("固定口播条", "结尾卡片"):
            continue
        lines.append("| %d | %.2f–%.2f | %s | %s |" % (
            idx, float(it["start"]), float(it["end"]), n, RP._md_cell(it.get("text", ""))))
    lines += ["", "## 三、口播文稿（固定口播条）", "",
              "> 口播文案同样可改；样式固定为 D 方案：深海蓝半透框＋雾白边＋雾白字、无前置标记，落点随版式自动切换。", "",
              "| 序号 | 时间 | 文本 |", "|---|---|---|"]
    for idx, it in enumerate(items, 1):
        if name_of(it.get("style")) != "固定口播条":
            continue
        lines.append("| %d | %.2f–%.2f | %s |" % (
            idx, float(it["start"]), float(it["end"]), RP._md_cell(it.get("text", ""))))
    lines += ["", "> 片尾最后 2 秒不口播也不在上表；脚本会自动叠加「%s」作为片尾字幕（同时叠「结尾」花字）。" % RP.ENDING_TEXT]
    lines += ["", "## 四、图片素材（居中图片）", "",
              "> 只改「图片路径」列（绝对路径）；出现时间由「时间」列决定。",
              "", "| 序号 | 时间 | 样式名 | 图片路径 |", "|---|---|---|---|"]
    n_img = 0
    for idx, it in enumerate(items, 1):
        if name_of(it.get("style")) != "居中图片":
            continue
        n_img += 1
        lines.append("| %d | %.2f–%.2f | 居中图片 | %s |" % (
            idx, float(it["start"]), float(it["end"]), RP._md_cell(it.get("image", ""))))
    if not n_img:
        lines.append("> 当前方案暂无「居中图片」段：需要展示图片时，告诉我图片路径和想放的时间段，我会加一段并重新导出本方案。")
    lines += ["", "## 五、文档素材（显示md文档）", "",
              "> 只改「文档路径」列（.md 绝对路径）；匀速滚动速度由「时间」列自动决定。",
              "", "| 序号 | 时间 | 样式名 | 文档路径 |", "|---|---|---|---|"]
    n_doc = 0
    for idx, it in enumerate(items, 1):
        if name_of(it.get("style")) != "显示md文档":
            continue
        n_doc += 1
        lines.append("| %d | %.2f–%.2f | 显示md文档 | %s |" % (
            idx, float(it["start"]), float(it["end"]), RP._md_cell(it.get("md", ""))))
    if not n_doc:
        lines.append("> 当前方案暂无「显示md文档」段：要播放 .md 提示词时，告诉我文档路径与想放的时间段。")
    lines += ["", "## 六、视频素材（视频讲解）", "",
              "> 只改「标题文案」和「视频路径」两列；出现时间由「时间」列决定。",
              "", "| 序号 | 时间 | 样式名 | 标题文案 | 视频路径 |", "|---|---|---|---|---|"]
    n_clip = 0
    for idx, it in enumerate(items, 1):
        if name_of(it.get("style")) != "视频讲解":
            continue
        n_clip += 1
        lines.append("| %d | %.2f–%.2f | 视频讲解 | %s | %s |" % (
            idx, float(it["start"]), float(it["end"]), RP._md_cell(it.get("title", "")),
            RP._md_cell(it.get("clip", ""))))
    if not n_clip:
        lines.append("> 当前方案暂无「视频讲解」段：要播讲解视频时，告诉我标题文案、视频路径与想放的时间段。")
    lines += ["", "## 七、章节划分（分:秒，截图与成片自动叠加章节进度条）", ""]
    if chapters:
        lines += [
            "> 改「开始时间」或「章节名」即可；时间写分:秒（如 00:00、00:30、01:05）。首章从 00:00 开始；"
            "进度条会自动编号（1. 2. …，开头/结尾不编号）。改完回复「文字稿改好了」，配色推荐与截图会在剪辑方案确认后进行。",
            "", "| 序号 | 开始时间 | 章节名 |", "|---|---|---|",
        ]
        for idx, (nm, st) in enumerate(chapters, 1):
            lines.append("| %d | %s | %s |" % (idx, RP.fmt_ts(st), RP._md_cell(nm)))
    else:
        lines.append(
            "> 当前方案未写章节划分：请在方案 JSON 顶层加 `\"chapters\": [{\"name\": \"章节名\", \"start\": 0}, ...]`（起始秒），"
            "或直接告诉我章节名与分秒时间点。写了 chapters 之后，关键画面截图与成片都会自动叠加章节进度条。")
    cards = [it for it in items if name_of(it.get("style")) == "结尾卡片"]
    if cards:
        card = cards[0]
        lines += ["", "## 八、结尾卡片标题信息（可直接改「内容」列）", "",
                  "> 标题、副题保持单行；副题留空则不显示。眉题与徽标说明留空时使用默认装饰文案。",
                  "", "| 序号 | 字段 | 内容 |", "|---|---|---|"]
        meta = [("标题", card.get("title", "")), ("副题", card.get("subtitle", "")),
                ("眉题（可选）", card.get("eyebrow", "ENDING NOTES  /  DSH MODES")),
                ("徽标说明（可选）", card.get("badge_label", "MODES TOTAL"))]
        for i, (field, val) in enumerate(meta, 1):
            lines.append("| %d | %s | %s |" % (i, field, RP._md_cell(val)))
        lines += ["", "## 九、结尾卡片对照行（只改内容，不增删列）", "",
                  "> 行内换行写 `<br>`；可修改已有内容，也可在末尾追加一行（最多 5 行）。需要删除行或大改结构请直接告诉我。",
                  "", "| 序号 | 模式 | 英文标识 | 它是什么 | 适合场景 | 边界 / 提醒 |",
                  "|---|---|---|---|---|---|"]
        for i, row in enumerate(card.get("rows") or [], 1):
            lines.append("| %d | %s | %s | %s | %s | %s |" % (
                i, RP._md_cell(row.get("name", "")), RP._md_cell(row.get("tag", "")),
                RP._md_cell(row.get("what", "")), RP._md_cell(row.get("fit", "")),
                RP._md_cell(row.get("boundary", ""))))
    lines += ["", "---", "",
              "确认方式：改完文字后回复「文字稿改好了」，我先回写方案；然后会根据画面、穿衣颜色与视频内容推荐最合适的配色包，",
              "经你确认配色后再出关键画面截图（每张都带所选配色包的章节进度条）；截图确认后才渲染视频。"]
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return out
