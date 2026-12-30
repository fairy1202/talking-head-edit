#!/usr/bin/env python3
"""海盐蓝 / 雾玫粉 / 杏桃香槟 / 薰衣月砂 / 森雾亚麻 / 晴空柔黄 / 竹月茶金：章节进度条的静帧绘制与公共几何。

七套配色包共用同一套几何；颜色与同色系罗盘游标按配色包切换。
- 单帧截图：chapter_overlay.draw_progress_frame(..., "海盐蓝"|"雾玫粉")
- 成片叠加：add_premium_progress_bar.py 用同一套几何预渲染 PNG 后用 ffmpeg 叠加
"""
import glob
import math
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from style_palettes import PALETTES

AVATAR_SIZE = 64.0          # 1080p 基准
X0, X1 = 74.0, 1774.0
TRACK_Y = 86.0
LABEL_Y = 36.0
AVATAR_Y = 89.0
TOTAL_Y = 86.0

COLOR_INK = (39, 58, 70)
COLOR_MUTED = (113, 136, 149)
COLOR_MUTED_LIGHT = (146, 168, 179)
COLOR_TRACK = (204, 221, 227)
COLOR_PAIR = (251, 253, 248)
COLOR_PILL_LINE = (174, 199, 211)


def set_style_pack(name):
    """切换本进程的章节条颜色（只改变颜色，不改几何）。"""
    if name not in PALETTES:
        raise ValueError("未知配色包：%s" % name)
    p = PALETTES[name]
    g = globals()
    g["INK"] = p["INK"]
    g["MUTED"] = p["MUTED"]
    g["MUTED_LIGHT"] = p["MUTED_LIGHT"]
    g["TRACK"] = p["TRACK"]
    g["WHITE"] = p["WHITE"]
    g["SHADOW"] = p["SHADOW"]
    g["COLOR_INK"] = p["INK"]
    g["COLOR_MUTED"] = p["MUTED"]
    g["COLOR_MUTED_LIGHT"] = p["MUTED_LIGHT"]
    g["COLOR_TRACK"] = p["TRACK"]
    g["COLOR_PAIR"] = p["WHITE"]
    g["BAR_FILL"] = p["BAR_FILL"]
    g["BAR_OUTLINE"] = p["BAR_OUTLINE"]
    g["BAR_LINE"] = p["BAR_LINE"]
    g["PILL_FILL"] = p["PILL_FILL"]
    g["PILL_OUTLINE"] = p["PILL_OUTLINE"]
    g["CURSOR_SHADOW"] = p["CURSOR_SHADOW"]


set_style_pack("海盐蓝")


def _first(patterns, fallback=None):
    for pat in patterns:
        hit = sorted(glob.glob(pat))
        if hit:
            return hit[0]
    if fallback:
        return fallback
    raise FileNotFoundError(patterns[0] if patterns else "font")


_PF = _first([
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "C:\\Windows\\Fonts\\msyh.ttc",
], fallback="/System/Library/Fonts/Supplemental/Arial Unicode.ttf")
_HN = _first([
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:\\Windows\\Fonts\\arial.ttf",
], fallback=_PF)

_CACHE = {}


def _open(path, size, weight="regular", family="pf"):
    key = (path, int(round(size)), weight)
    if key in _CACHE:
        return _CACHE[key]
    face = None
    if "PingFang" in path or "Hiragino" in path:
        for i in range(20):
            try:
                f = ImageFont.truetype(path, int(round(size)), index=i)
            except Exception:
                break
            name = (f.getname()[0] + " " + f.getname()[1]).lower()
            if "sc" not in name and "hiragino" not in name:
                continue
            if weight == "semibold" and ("semibold" in name or "w6" in name):
                face = f
                break
            if weight == "medium" and ("medium" in name or "w6" in name):
                face = f
                break
            if weight == "regular" and ("regular" in name or "w3" in name):
                face = f
                break
    if face is None:
        # 非 macOS 直接按文件读常规字重，避免索引差异
        try:
            face = ImageFont.truetype(path, int(round(size)))
        except Exception:
            face = ImageFont.load_default()
    _CACHE[key] = face
    return face


def pf_font(size, weight="regular"):
    return _open(_PF, size, weight)


def hn_font(size, weight="regular"):
    return _open(_HN, size, weight)


def metrics(W, H):
    sx, sy = W / 1920.0, H / 1080.0
    return {
        "sx": sx, "sy": sy,
        "x0": X0 * sx, "x1": X1 * sx, "y": TRACK_Y * sy,
        "label_y": LABEL_Y * sy, "avatar_y": AVATAR_Y * sy,
        "total_y": TOTAL_Y * sy,
        "label_px": max(14, 24 * sy), "time_px": max(14, 25 * sy),
        "pill_h": 44 * sy, "pill_r": 22 * sy,
        "avatar_px": max(28, int(round(AVATAR_SIZE * sy))),
        "line_w": max(2, int(round(4 * sy))),
    }


def _node_xs(chapters, duration, m):
    return [m["x0"] + max(0.0, min(1.0, float(st) / max(duration, 1e-6))) * (m["x1"] - m["x0"])
            for _, st in chapters]


def _active_index(chapters, t):
    cur = 0
    for i, (_, st) in enumerate(chapters):
        if float(st) <= t + 1e-6:
            cur = i
    return cur


def static_header(W, H, chapters, duration):
    """返回 (RGBA 整帧, metrics, node_xs, active index 不填；仅静态层)。包含：底带、标签(全灰)、未播轨、节点、总时长。"""
    m = metrics(W, H)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    sx, sy = m["sx"], m["sy"]
    d.rounded_rectangle((12 * sx, 9 * sy, W - 13 * sx, 131 * sy), radius=30 * sy,
                        fill=BAR_FILL, outline=BAR_OUTLINE, width=max(1, round(sx)))
    d.line((44 * sx, 132 * sy, W - 44 * sx, 132 * sy), fill=BAR_LINE, width=max(1, round(sy)))
    xs = _node_xs(chapters, duration, m)
    # 未播轨
    d.line((m["x0"], m["y"], m["x1"], m["y"]), fill=COLOR_TRACK + (235,), width=max(2, round(3 * sy)))
    # 节点
    if chapters:
        r0 = max(2, round(8 * sy))
        d.ellipse((xs[0] - r0, m["y"] - r0, xs[0] + r0, m["y"] + r0), fill=COLOR_INK + (255,))
        for nx in xs[1:]:
            r = max(2, round(4.5 * sy))
            d.ellipse((nx - r, m["y"] - r, nx + r, m["y"] + r), fill=COLOR_INK + (255,))
    # 灰标签（当前章的灰字会被上层激活胶囊盖住/替换）
    for i, ((name, _), nx) in enumerate(zip(chapters, xs)):
        f = pf_font(m["label_px"], "regular")
        d.text((nx - 5 * sx, m["label_y"]), str(name), font=f, fill=COLOR_MUTED + (255,), anchor="lm")
    # 总时长
    total = "%02d:%02d" % (int(max(0, duration) // 60), int(max(0, duration) % 60))
    d.text((W - 64 * sx, m["total_y"]), total, font=hn_font(m["time_px"], "regular"),
           fill=COLOR_MUTED_LIGHT + (255,), anchor="rm")
    return layer, m, xs


def draw_played(base, chapters, duration, t, W, H):
    """在 base（RGBA）上画已播段；起点为第一节点，终点按真实时间比例。"""
    m = metrics(W, H)
    xs = _node_xs(chapters, duration, m)
    if not xs:
        return
    cur_x = xs[0] + max(0.0, min(1.0, float(t) / max(duration, 1e-6))) * (m["x1"] - m["x0"])
    cur_x = max(xs[0], min(cur_x, m["x1"]))
    d = ImageDraw.Draw(base, "RGBA")
    d.line((xs[0], m["y"], cur_x, m["y"]), fill=COLOR_INK + (255,), width=m["line_w"])
    # 重新补画节点，避免已播细线盖住节点中心（观感与参考图一致）
    r0 = max(2, round(8 * m["sy"]))
    d.ellipse((xs[0] - r0, m["y"] - r0, xs[0] + r0, m["y"] + r0), fill=COLOR_INK + (255,))
    for nx in xs[1:]:
        r = max(2, round(4.5 * m["sy"]))
        d.ellipse((nx - r, m["y"] - r, nx + r, m["y"] + r), fill=COLOR_INK + (255,))


def _pill_geom(W, H, label, node_x):
    m = metrics(W, H)
    f = pf_font(m["label_px"], "semibold")
    tw = f.getlength(str(label))
    lx = node_x - 5 * m["sx"]
    padx = 19 * m["sx"]
    return lx, m["label_y"], tw, f, (lx - padx, m["label_y"] - m["pill_h"] / 2,
                                      lx + tw + padx, m["label_y"] + m["pill_h"] / 2)


def draw_active_pill(base, W, H, label, node_x):
    lx, ly, tw, f, (x0, y0, x1, y1) = _pill_geom(W, H, label, node_x)
    d = ImageDraw.Draw(base, "RGBA")
    d.rounded_rectangle((x0, y0, x1, y1), radius=metrics(W, H)["pill_r"],
                        fill=PILL_FILL, outline=PILL_OUTLINE, width=max(1, round(metrics(W, H)["sx"])))
    d.text((lx, ly), str(label), font=f, fill=COLOR_INK + (255,), anchor="lm")


def _avatar_shadow(W, H, xs, duration, t, avatar_px, avatar_path):
    m = metrics(W, H)
    cur_x = xs[0] + max(0.0, min(1.0, float(t) / max(duration, 1e-6))) * (m["x1"] - m["x0"])
    av = Image.open(avatar_path).convert("RGBA").resize((avatar_px, avatar_px), Image.Resampling.LANCZOS)
    return av, cur_x


def draw_avatar(base, W, H, chapters, duration, t, avatar_path):
    """同色系罗盘圆形游标（带轻投影），圆心对真实播放进度。"""
    m = metrics(W, H)
    xs = _node_xs(chapters, duration, m)
    if not xs:
        return
    av, cur_x = _avatar_shadow(W, H, xs, duration, t, m["avatar_px"], avatar_path)
    ax = int(round(max(0, min(W - av.width, cur_x - av.width / 2))))
    ay = int(round(m["avatar_y"] - av.height / 2))
    msk = Image.new("L", (W, H), 0)
    msk.paste(av.getchannel("A"), (ax, ay))
    sh = msk.filter(ImageFilter.GaussianBlur(max(3, 9 * m["sy"]))).point(lambda v: int(v * 0.17))
    layer = Image.new("RGBA", (W, H), CURSOR_SHADOW + (0,))
    layer.putalpha(sh)
    base.alpha_composite(layer)
    base.alpha_composite(av, (ax, ay))


def draw_frame(base, t, duration, chapters, avatar_path, style_pack="海盐蓝"):
    """把所选配色包的章节进度条叠到一帧 RGBA 图像上；供 chapter_overlay 调用。"""
    set_style_pack(style_pack)
    W, H = base.size
    if not chapters:
        return base
    layer, m, xs = static_header(W, H, chapters, duration)
    out = Image.alpha_composite(base, layer)
    draw_played(out, chapters, duration, t, W, H)
    cur = _active_index(chapters, t)
    if xs:
        draw_active_pill(out, W, H, chapters[cur][0], xs[cur])
        draw_avatar(out, W, H, chapters, duration, t, avatar_path)
    return out
