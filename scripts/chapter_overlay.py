#!/usr/bin/env python3
"""章节划分解析 + 给静态关键画面截图叠加章节进度条（质感 72px 磨砂条 / 撕纸感 116px 撕纸带）。

方案 JSON 顶层写 chapters（两种写法都支持）：
    "chapters": [{"name": "背景", "start": 0}, {"name": "大语言模型", "start": 30.79}, ...]
    "chapters": "背景:0,大语言模型:30.79,..."
起始秒按口播定位；首章不是 0 时自动补「开头:0」。进度条外观与 add_progress_bar.py
（成片叠加脚本）保持一致：自动编号规则相同，游标位置、当前章高亮都按截图时间点 t 渲染。
"""
import json
import os
import re

from PIL import Image, ImageDraw, ImageFont

from add_progress_bar import DEFAULT_AVATAR, auto_number, find_font

HERE = os.path.dirname(os.path.abspath(__file__))

_FONT_CACHE = {}
_TORN_BASE_CACHE = {}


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
    """方案里的 chapters → 按起始秒排序、首章对齐 0、按需自动编号（与成片进度条完全一致）。"""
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


def _font(path, size):
    key = (path, size)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ImageFont.truetype(path, size)
    return _FONT_CACHE[key]


def _avatar(path, size):
    return Image.open(path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)


def _label_alpha(t, s, e):
    """与 add_progress_bar.py 的 drawtext alpha 表达式一致：当前章 1.0，其余 0.85，切换 0.2s 缓入缓出。"""
    if t < s:
        return 0.85
    if t < s + 0.2:
        return 0.85 + 0.15 * (t - s) / 0.2
    if t < e:
        return 1.0
    if t < e + 0.2:
        return 1.0 - 0.15 * (t - e) / 0.2
    return 0.85


def _quality_frame(base, t, duration, chapters, avatar_path):
    """质感：72px 白色磨砂底条＋已播黑色 0.48＋段首竖线＋26px 白字＋56px 头像游标。"""
    W, H = base.size
    sf = W / 1920.0
    bar_h = max(1, round(72 * sf))
    frac = max(0.0, min(1.0, t / max(duration, 1e-6)))

    bar = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(bar).rectangle((0, 0, W, bar_h), fill=(255, 255, 255, round(255 * 0.22)))
    pw = int(round(W * frac))
    if pw > 0:
        played = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(played).rectangle((0, 0, pw, bar_h), fill=(0, 0, 0, round(255 * 0.48)))
        bar = Image.alpha_composite(bar, played)
    d = ImageDraw.Draw(bar)

    starts = [s for _, s in chapters]
    ends = starts[1:] + [duration + 1.0]
    xs = [s / max(duration, 1e-6) * W for s in starts]
    lw = max(1, round(2 * sf))
    lh = round(44 * sf)
    ly = round(14 * sf)
    for x in xs[1:]:
        xi = int(round(x))
        d.rectangle((xi, ly, xi + lw - 1, ly + lh - 1), fill=(255, 255, 255, round(255 * 0.45)))

    font = _font(find_font(), max(12, round(26 * sf)))
    ty = round(24 * sf)
    off = round(40 * sf)
    sh = max(1, round(sf))
    for (name, s), e, x in zip(chapters, ends, xs):
        a = _label_alpha(t, s, e)
        tx = int(round(x + off))
        d.text((tx + sh, ty + sh), name, font=font, fill=(0, 0, 0, round(255 * 0.15 * a)), anchor="la")
        d.text((tx, ty), name, font=font, fill=(255, 255, 255, round(255 * a)), anchor="la")

    out = Image.alpha_composite(base, bar)
    av_size = max(24, round(56 * sf))
    av = _avatar(avatar_path, av_size)
    ax = int(round(max(0, min(W - av.width, W * frac - av.width / 2))))
    ay = max(0, bar_h - round(22 * sf))
    out.alpha_composite(av, (ax, ay))
    return out


def _torn_frame(base, t, duration, chapters, avatar_path):
    """撕纸感：116px 撕纸纸带＋黑线圆点＋当前章白色胶囊＋56px 头像游标（复用成片脚本的纸面与图层）。"""
    import add_torn_progress_bar as T

    W, H = base.size
    sf = W / T.W0
    font = _font(find_font(), 21)
    font_bold = _font(T.find_bold_font(), 22)
    font_time = _font(find_font(), 20)

    key = (round(duration, 3), id(font), id(font_time))
    if key not in _TORN_BASE_CACHE:
        _TORN_BASE_CACHE[key] = T.paper_base(font, font_time, duration)
    paper = _TORN_BASE_CACHE[key]

    starts = [s for _, s in chapters]
    xs = [T.LEFT + (s / max(duration, 1e-6)) * (T.RIGHT - T.LEFT) for s in starts]
    cur = 0
    for i, s in enumerate(starts):
        if s <= t + 1e-6:
            cur = i
    layer = T.chapter_layer(paper, chapters, cur, t, font, font_bold, xs)
    d = ImageDraw.Draw(layer)
    span = T.RIGHT - T.LEFT
    x_prog = T.LEFT + max(0.0, min(1.0, t / max(duration, 1e-6))) * span
    if x_prog > xs[cur]:
        d.line([(xs[cur], T.LINE_Y), (x_prog, T.LINE_Y)], fill=(16, 16, 16, 255), width=int(T.LINE_W))
    if t < 0.30:
        a = max(0.0, min(1.0, t / 0.30))
        layer.putalpha(layer.getchannel("A").point(lambda v: int(v * a)))

    layer_h = round(T.H0 * sf)
    if abs(sf - 1.0) > 1e-6:
        layer = layer.resize((W, layer_h), Image.Resampling.LANCZOS)
    out = base.copy()
    out.alpha_composite(layer, (0, 0))

    cur_img = T.cursor_image(avatar_path or DEFAULT_AVATAR)
    if abs(sf - 1.0) > 1e-6:
        cur_img = cur_img.resize(
            (max(2, round(cur_img.width * sf)), max(2, round(cur_img.height * sf))),
            Image.Resampling.LANCZOS,
        )
    cx = int(round(max(0, min(W - cur_img.width, x_prog * sf - cur_img.width / 2))))
    cy = max(0, round(T.LINE_Y * sf - (T.CURSOR_PAD + T.AVATAR_SIZE / 2) * sf))
    out.alpha_composite(cur_img, (cx, cy))
    return out


def draw_progress_frame(img, t, duration, chapters, style_pack="质感", avatar_path=None):
    """给单帧截图按时间点 t 叠加章节进度条，返回 RGBA 图像。chapters 需已 resolve_chapters。"""
    if not chapters:
        return img.convert("RGBA")
    avatar_path = avatar_path or DEFAULT_AVATAR
    base = img.convert("RGBA")
    if style_pack == "撕纸感":
        return _torn_frame(base, t, duration, chapters, avatar_path)
    if style_pack == "高级感":
        from premium_progress import draw_frame
        return draw_frame(base, t, duration, chapters, avatar_path)
    return _quality_frame(base, t, duration, chapters, avatar_path)
