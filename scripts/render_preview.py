#!/usr/bin/env python3
"""把剪辑方案渲染成预览样片：烧入字幕动效、按点位混入音效。

用法：
    python3 render_preview.py --plan plan.json --text-plan 文案方案.md          # 先出 .md 文案方案，等用户改文字稿
    python3 render_preview.py --plan plan.json --apply-text 文案方案.md          # 把改好的文字写回方案
    python3 render_preview.py --plan plan.json --stills 截图目录                # 文字稿确认后：只出关键画面截图（自动叠章节进度条），不动视频
    python3 render_preview.py --plan plan.json [--output 成片.mp4] [--no-sfx]  # 截图确认后再渲染视频（自动连同章节进度条一起生成）

plan.json 结构（新方案只允许写 style 名字，不写字体/颜色/动画等外观字段）：
{
  "video": "原片路径",
  "chapters": [
    {"name": "背景", "start": 0},
    {"name": "大语言模型", "start": 30.79},
    {"name": "结尾", "start": 309.95}
  ],
  "items": [
    {"start": 1.0, "end": 3.2, "style": "固定口播条", "text": "这一句只出口播字幕"},
    {"start": 3.2, "end": 6.1, "style": "编号说明卡", "text": "主题\\n要点一\\n要点二",
     "item_starts": [3.6, 4.8], "sfx": "鼠标单击"},
    {"start": 6.1, "end": 9.0, "style": "大字强调", "text": "记 做\\n连 造"},
    {"start": 9.0, "end": 12.5, "style": "居中图片", "text": "看这张架构图",
     "image": "/绝对路径/架构图.png"},
    {"start": 12.5, "end": 20.0, "style": "显示md文档", "text": "播放这份提示词",
     "md": "/绝对路径/prompt.md"},
    {"start": 20.0, "end": 28.0, "style": "视频讲解", "text": "看这段讲解",
     "title": "顶部标题文案", "clip": "/绝对路径/讲解视频.mp4"}
  ]
}
10 个锁定文字样式（STYLE_NAMES），每个都绑定唯一的联动画面处理，不可拆分、不可在 video_fx 单独调用：
  固定口播条     → 无（卡片段自动避让）
  编号说明卡     → 左卡右视频分栏（内容区 1/3 卡片＋2/3 视频，间距 24px；暖灰/米色画布底色，视频等比 cover）
                   ＋切场时整张分栏画面与卡片一起从左到右推入；米白圆角卡（质感）/四边撕纸卡（撕纸感），文字块垂直居中
  说明文字       → 压暗衬字（dim 0.6），无卡片，人物不右移；1 行放单侧，2 行及以上自动分列人物两侧
  上下分行标题   → 压暗衬字（dim 0.6）
  大字强调       → 缩幅底色带（inset 0.80 / 原画面压暗 0.45 / 严格居中叠一层当前画面），白字 50% 透明＋灰色细描边
  结尾           → 圆形居中像（circle 0.62 / #F1E6D8 / circle_dim 0.78，圆顶低于顶部大字）；白字 50% 透明＋灰色细描边
                   （撕纸感：满屏米白撕纸底＋深藏青字 #2A2F4C，无描边；文字均分到圆头像左右两侧、与圆心同高）
  居中图片       → 压暗衬字（dim 0.6）＋图片素材层：图片等比缩到 60% 画幅宽（高不过 0.72H）严格居中叠加，
                   主画面压暗衬托；方案里写 image（图片绝对路径），text 只作方案标注、不烧成字幕
  显示md文档     → 文档窗口（doc 0.80 / doc_h 0.76 / doc_y 0.10 / #F1E6D8 / pip 0.14）：米白满屏底、
                   80%宽×76%高居中白色文档纸面＋1px 灰细边框＋标题栏，右上角圆形人物小窗压在文档角上；
                   .md 正文用等宽字体＋行号显示，在 start–end 内按 (文档总高−视窗高)/(end−start) 匀速上移
                   （clip 固定视窗、move 走整段），方案里只写 md（.md 绝对路径）与 start/end，不写速度
  视频讲解       → 文档窗口（满屏卡片：doc 1.0 / doc_h 1.0 / doc_y 0.0，白纸面铺满整屏、无米白边距/圆角/阴影/外框，
                   只留横贯顶部的标题栏与分隔线，右上圆形人物小窗）；
                   标题栏不显示文件名，改为显示 title（你给的单行标题文案）；标题栏下方内容区放 clip
                   （讲解视频绝对路径），等比缩放完整显示、在内容区居中；段内从视频第 0 秒起播，
                   视频比段落长只播到段尾，比段落短停在最后一帧；讲解视频默认静音（不混入原声）
金句           → 金句底幕（quote）：全屏压暗＋轻模糊衬托整屏正中的清晰大字（质感 0.42/1.2 白字特黑体＋柔和投影＋上方奶油短线；
                   撕纸感 0.55/4.0 逐行暖白撕纸便签条＋深藏青字）；text 换行分 1–3 行、自动缩字号，段内只叠固定口播条
说明文字每行用 | 分隔细体与粗体两段，如 "先让 Agent |记住你"；多行时偶数行在左、奇数行在右，
按口播逐条出现；pos 可写 both（强制双侧）或 left/right/center（强制单侧），y 调首行高度。
大字强调用换行分左右两条；人物不在画面正中时用 circle_x/circle_y 对准人脸。
画面处理一律由文字样式自动生成，video_fx 必须留空。
除 start/end/text/sfx/item_starts/pos/x/y/circle_x/circle_y 和素材字段 image / md / clip / title 外，
任何自定义外观或动效字段都会在 validate_plan 中报错，确保新视频只能按这套联动样式剪辑。重渲染旧方案时加 --allow-legacy。
口播字幕固定为白色常规黑体、字号 56，逐句直切无动画；质感风格包为 18% 半透明深色圆角底条
（仅极亮背景可在顶层写 "caption_style": {"box_alpha": 0.3} 把底条提到 30%）；
撕纸感风格包去掉圆角底条与底部撕纸线，改为白字＋柔和深色投影，文字前加 42×52 撕纸笔记本小图标（随字高缩放），图标＋文字整体居中。
成片默认写到当前工作目录下的 <视频名>_字幕预览.mp4。原片始终保留，不覆盖。
章节划分：方案顶层 chapters 写 [{name, start 秒}, ...]（或 "名称:秒,..."）；首章不是 0 自动补「开头」。
  - --text-plan 导出的 .md 里「章节划分」按分:秒（mm:ss）列出，可直接改章节名与时间，--apply-text 写回；
  - --stills 的每张截图与 contact.jpg 都按该帧时间点叠加所选风格包的章节进度条；
  - 渲染成片时自动连同章节进度条一起生成（质感 72px 磨砂条 / 撕纸感 116px 撕纸带，自动编号规则与 add_progress_bar.py 一致）；
  - 加 --no-progress 可关闭截图/成片的章节进度条；方案没写 chapters 时不叠加并提示。
"""
import argparse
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

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from chapter_overlay import (
    draw_progress_frame,
    fmt_ts,
    parse_chapters_value,
    parse_ts,
    resolve_chapters,
)

FONTS = {
    "darwin": {"heavy": ("PingFang SC", -1), "light": ("Hiragino Sans GB", 0),
               "serif": ("Songti SC", -1), "kai": ("Kaiti SC", 0), "regular": ("PingFang SC", 0),
               "mono": ("Menlo", 0)},
    "win32": {"heavy": ("Microsoft YaHei", -1), "light": ("Microsoft YaHei Light", 0),
              "serif": ("SimSun", 0), "kai": ("KaiTi", 0), "regular": ("Microsoft YaHei", 0),
              "mono": ("Consolas", 0)},
    "linux": {"heavy": ("Noto Sans CJK SC", -1), "light": ("Noto Sans CJK SC Light", 0),
              "serif": ("Noto Serif CJK SC", -1), "kai": ("Noto Serif CJK SC", 0),
              "regular": ("Noto Sans CJK SC", 0), "mono": ("DejaVu Sans Mono", 0)},
}
# 量文字宽度用的字体文件（与上面各平台对应），找不到时按字符数估算
MEASURE_FILES = {
    "darwin": {"heavy": ("/System/Library/Fonts/PingFang.ttc", "Semibold"),
               "light": ("/System/Library/Fonts/Hiragino Sans GB.ttc", "W3"),
               "regular": ("/System/Library/Fonts/PingFang.ttc", "Regular"),
               "serif": ("/System/Library/Fonts/Supplemental/Songti.ttc", "Bold"),
               "kai": ("/System/Library/Fonts/Kaiti.ttc", "Regular")},
}
# 苹方、楷体在部分系统里放在资源目录下，路径不固定，运行时再找
ALT_FONT_DIRS = ("/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData/",)


def find_font_file(path):
    """字体文件不在固定路径时，到备选目录里按文件名找一次。"""
    if os.path.isfile(path):
        return path
    import glob as _g
    for pat in ALT_FONT_DIRS:
        hits = sorted(_g.glob(pat + os.path.basename(path)))
        if hits:
            return hits[0]
    return path


# 这台机器的字幕引擎按「上伸＋下伸」解释字号，苹方的上伸下伸合计 1.4 个字高，
# 所以要得到真正的字高，字号要乘 1.4；细体（冬青黑体）不需要
SIZE_FACTOR = {"darwin": {"regular": 1.4, "heavy": 1.4, "serif": 1.4, "kai": 1.4, "mono": 1.2}}

# 口播字幕的唯一固定样式（用户记下来的样式）：白色常规字重黑体，无描边无投影，
# 后面一条很淡的半透明深色圆角底条。全片所有 caption 强制使用，不允许按背景或单句更换。
CAPTION_STYLE = {"text_color": "#FFFFFF", "box_color": "#1E1C18", "box_alpha": 0.18, "font": "regular",
                 "size": 56, "bar_height": 1.65, "pad_x": 0.55, "radius": 0.12}

# 各类字幕的基准字号（以画面高 1080 为基准）
SIZE = {"caption": 56, "key": 104, "quote": 96, "light": 64, "tag": 40, "list": 52, "card": 60,
         "panel_title": 56, "panel_item": 42, "jinju": 108}
DEFAULT_FONT = {"caption": "regular", "key": "heavy", "quote": "serif", "light": "light",
                "tag": "heavy", "list": "heavy", "card": "kai", "panel": "kai",
                "title2": "heavy", "dlist": "heavy", "videodoc": "regular", "jinju": "heavy"}
# 花字落点（占画面宽、高的比例）；口播字幕固定在底部或顶部
POS = {"center": (0.5, 0.44), "left": (0.21, 0.5), "right": (0.79, 0.5),
       "tl": (0.24, 0.2), "tr": (0.76, 0.2), "bl": (0.24, 0.8), "br": (0.76, 0.8)}
DEFAULT_POS = {"key": "center", "quote": "center", "light": "center", "tag": "tr",
               "list": "left", "card": "center"}
DEFAULT_COLOR = {"panel": "#3B352A", "title2": "#F6EBC7", "dlist": "#F6EBC7", "emphasis": "#F7EBCB", "caption": "#FFFFFF", "key": "#FFFFFF", "quote": "#F6EBC7", "light": "#FFFFFF",
                 "tag": "#FFFFFF", "list": "#FFFFFF", "card": "#7A4032", "videodoc": "#2A2F4C"}
DEFAULT_BOX = {"caption": ("#1E1C18", 0.18), "tag": ("#1E1C18", 1.0), "card": ("#E8D2AE", 1.0)}
ANIMS = ("none", "fade", "slide_up", "slide_down", "slide_left", "slide_right", "grow", "pop", "type")

# ---------- 两套风格包各自锁定的入场/出场动画参数（方案 JSON 不开放动画字段） ----------
# 质感：克制的淡入淡出＋轻微位移/缩放，保留编号说明卡的推进转场；
# 撕纸感：统一淡变基础上加纸面轻落/揭开与中央画幅轻微展开；结尾段只入场不出场。
STYLE_PACKS = ("质感", "撕纸感", "高级感")
PACK_ANIM = {
    "质感": {
        "caption_fade": (80, 120),        # 口播条文字与圆角底条同步
        "item_fade": (140, 180),          # 说明文字、编号要点逐条
        "item_slide": 24,                 # 上滑像素
        "grow_from": 88,                  # 放大类起始百分比（替代 0→100 硬弹）
        "grow_in": 260, "grow_out": 200,
        "key_fade": (120, 200),           # 大字强调、结尾
        "panel_fade": (120, 200),         # 编号说明卡卡片/标题
        "title_fade": (250, 200),         # 上下分行标题
        "md_fade": (260, 220),            # 显示md文档文件名与正文
        "videodoc_fade": (280, 220),      # 视频讲解标题
        "fx_in": 250, "fx_out": 220,      # 联动画面层淡入淡出
        "fx_shift_y": 0,                  # 画面层轻落位移
        "fx_zoom": 1.0,                   # 中央画幅展开起点
        "pip_delay": 0,                   # 圆窗延迟淡入
        "shift_ease": 0.25,               # 主体右置缓入/缓出
    },
    "撕纸感": {
        "caption_fade": (80, 120),
        "item_fade": (140, 180),
        "item_slide": 24,
        "grow_from": 92,
        "grow_in": 280, "grow_out": 220,
        "key_fade": (140, 220),
        "panel_fade": (140, 220),
        "title_fade": (260, 200),
        "md_fade": (320, 240),
        "videodoc_fade": (320, 240),
        "fx_in": 300, "fx_out": 240,
        "fx_shift_y": 14,                 # 纸面自上而下轻落/揭开
        "fx_zoom": 0.96,                  # 中央亮画幅轻微展开
        "pip_delay": 100,                 # 圆窗比纸面晚 100ms 淡入
        "shift_ease": 0.30,
    },
    "高级感": {
        "caption_fade": (80, 120),        # 固定口播条：淡入/淡出，不位移
        "item_fade": (160, 180),          # 列点、说明文字逐条淡变
        "item_slide": 14,                 # 说明文字/找位列表的轻微上移距离
        "grow_from": 97,                  # 大标题只做极轻放大
        "grow_in": 240, "grow_out": 180,
        "key_fade": (160, 200),           # 大字强调、结尾、金句
        "panel_fade": (160, 200),         # 编号说明卡标题
        "title_fade": (200, 180),         # 上下分行标题
        "md_fade": (240, 200),            # 显示md文档文件名与正文
        "videodoc_fade": (240, 200),      # 视频讲解标题
        "fx_in": 240, "fx_out": 200,      # 画框/图片/文档卡淡入淡出
        "fx_shift_y": 0,                  # 海盐版画框不做纸面下落
        "fx_zoom": 1.0,
        "pip_delay": 0,
        "shift_ease": 0.28,
    },
}
DEFAULT_ANIM = PACK_ANIM["质感"]


def fade_tag(anim, pair, no_out=False):
    """生成 ASS 淡入淡出标签；结尾段按约定只入场不出场。"""
    fi, fo = pair
    return "\\fad(%d,%d)" % (fi, 0 if no_out else fo)

# ---------- 样式白名单：用户锁定的 14 个命名样式，新视频只能用这些，不能另造 ----------
# 方案 4「显示md文档」/「视频讲解」：文档卡片窗口 + 右上圆形人物小窗
#   显示md文档 → 80% 宽 × 76% 高卡片居中（米白边距、圆角、浅灰细边框与阴影）；标题栏显示文件名、内容区匀速滚动 Markdown 正文
#   视频讲解   → 同一套窗口但卡片占满整屏（无米白边距、无圆角/阴影/外框）；标题栏显示你给的标题文案、内容区播讲解视频
DOC_FX = {"doc": 0.80, "doc_h": 0.76, "doc_y": 0.10, "doc_bg": "#F1E6D8",
          "pip": 0.14, "pip_right": 0.06, "pip_top": 0.05}
# 「视频讲解」满屏卡片：几何参数完全相同，只是纸面铺满整屏（doc=1.0、doc_h=1.0、doc_y=0.0）
VDOC_FX = {"doc": 1.0, "doc_h": 1.0, "doc_y": 0.0, "doc_bg": "#F1E6D8",
           "pip": 0.14, "pip_right": 0.06, "pip_top": 0.05}
# 圆窗取景：先按人脸中心裁一块能容纳整个头部的方形，再缩小到圆窗直径（不裁局部，避免只拍到鼻子）
PIP_VIEW = 0.72          # 取景方形边长 = 0.72 * H
PIP_FACE_X = 0.42        # 默认人脸中心（可用内容字段 circle_x / circle_y 微调）
PIP_FACE_Y = 0.52
DOC_BORDER = 1           # 文档窗口浅灰细边框厚度（1080p 基准，随分辨率缩放）
DOC_TITLE_H = 0.09       # 标题栏高度占纸面高度比例
DOC_LINE = "#A9A69C"     # 边框/分隔线/阴影/标题栏淡底统一的浅灰（沿用编号说明卡阴影色）
DOC_LINE_A = 0.55        # 边框与分隔线淡化到更浅（叠在白纸/米白底上）
DOC_TITLE_A = 0.08       # 标题栏淡底
DOC_LINE_RGB = (208, 206, 201)  # DOC_LINE 以 DOC_LINE_A 淡化后的等效浅灰，用于圆角弧线
DOC_SHADOW = 8           # 阴影左上偏移（1080p 基准，随分辨率缩放；「小一点」）
DOC_RADIUS = 24          # 文档纸面圆角半径（1080p 基准，随分辨率缩放）
CLIP_PAD = 24            # 「视频讲解」视频区相对纸面的内边距（1080p 基准，随分辨率缩放）
PANEL_MARGIN = 48        # 编号说明卡分栏：左右外边距（1080p 基准）
PANEL_GAP = 24           # 编号说明卡分栏：卡片与视频之间的间距（1080p 基准）
PANEL_TOP = 132          # 内容区顶边，避开章节进度条与安全区（1080p 基准）
PANEL_BOTTOM = 48        # 内容区底边留白（1080p 基准）
PANEL_RADIUS = 44        # 质感卡四角圆角半径（1080p 基准）
PANEL_VIDEO_RADIUS = 34  # 右侧视频窗圆角半径（1080p 基准）
PANEL_BG_QUALITY = "#A8A195"  # 编号说明卡分栏：质感画布底色（暖灰）
PANEL_BG_TORN = "#E8DCC8"     # 编号说明卡分栏：撕纸感画布底色（米色，比米白卡片略深）
# 编号说明卡 · 找位列表（list-reveal）锁定参数（两套风格包共用；2026-12-29 固化）
LIST_REVEAL_MS = 240               # 每条要点找位时长（ms）
LIST_REVEAL_PEAK_MS = 170          # 软过冲到达峰值的时间点（ms）
LIST_REVEAL_SCALE_FROM = 78        # 起始缩放（%）
LIST_REVEAL_SCALE_PEAK = 101       # 过冲峰值（%），随后回落到 100
LIST_REVEAL_RISE = 14              # 要点入场时额外上移落定距离（1080p 基准 px）
LIST_REVEAL_DRIFT = 32             # 标题＋要点整块在段内缓慢上移总距离（+16→−16，1080p 基准 px）
STYLE_NAMES = (
    "固定口播条", "编号说明卡", "说明文字", "上下分行标题", "大字强调", "结尾", "居中图片", "显示md文档", "视频讲解",
    "钩子", "金句", "缩幅底色带", "主体右置", "压暗衬字", "圆形居中像", "文档窗口", "金句底幕",
)
# 旧名兼容：2026-12-27 用户统一改了样式名，旧方案写旧名仍按新样式展开
STYLE_ALIASES = {
    "大头伸出": "钩子", "灰绿编号卡": "编号说明卡", "编号卡": "编号说明卡",
    "圆点轻重大字": "说明文字", "双行章节标": "上下分行标题",
    "双侧四字诀": "大字强调", "顶部署名大字": "结尾",
}
TEXT_STYLES = {
    "固定口播条": {"kind": "caption"},
    "编号说明卡": {"kind": "panel", "panel_style": "numbered", "panel_color": "#F1E6D8",
               "text_color": "#2A2F4C", "panel_width": 0.3125, "item_anim": "list_reveal",
               "gap": 0.10, "_fx": {"panel_split": 1}},
    "说明文字": {"kind": "emphasis", "text_color": "#F7EBCB",
              "y": 0.28, "gap": 0.15, "size": 1.0, "_fx": {"dim": 0.6}},
    "上下分行标题": {"kind": "title2", "small": 40, "big": 76, "_fx": {"dim": 0.6}},
    "大字强调": {"kind": "key", "font": "heavy", "anim": "grow", "text_color": "#FFFFFF",
              "text_alpha": 0.5, "outline_color": "#9A9A96", "outline": 1.6,
              "y": 0.5, "size": 2.89, "_split": True,
              "_fx": {"inset": 0.80, "inset_dim": 0.45}},
    "结尾": {"kind": "key", "font": "heavy", "anim": "grow", "text_color": "#FFFFFF",
            "text_alpha": 0.5, "outline_color": "#9A9A96", "outline": 1.6,
            "x": 0.5, "y": 0.085, "size": 1.615, "letter_spacing": 60,
            "_fx": {"circle": 0.62, "circle_bg": "#F1E6D8", "circle_dim": 0.78}},
    # 方案 A「压暗＋居中图片」：图片素材层 + 压暗衬字，不新增配色/字体/动画
    "居中图片": {"kind": "image", "image_scale": 0.60, "image_max_h": 0.72,
              "_fx": {"dim": 0.6}},
    "显示md文档": {"kind": "mddoc", "_fx": DOC_FX},
    # 「视频讲解」：同一套窗口，纸面占满整屏（VDOC_FX），标题栏显示 title，内容区播放 clip 讲解视频
    "视频讲解": {"kind": "videodoc", "_fx": VDOC_FX},
    # 「钩子」（旧名「大头伸出」）：视频开头钩子（0 秒起、至少 5 秒），只叠固定口播条字幕；
    # 质感＝圆窗大头＋粉边，撕纸感＝撕纸洞口＋白边；text 只作方案标注
    "钩子": {"kind": "hook", "_fx": {"hook": 1}},
    # 「金句」：口播里的一句话金句，整屏正中清晰大字（质感＝压暗＋居中白字＋奶油短线；撕纸感＝压暗＋逐行暖白撕纸便签条＋深藏青字）
    "金句": {"kind": "jinju", "font": "heavy", "size": 1.0, "letter_spacing": 8,
            "text_color": "#FFFFFF", "_fx": {"quote": 1}},
}
FX_STYLES = {
    "钩子": {"hook": 1},
    "缩幅底色带": {"inset": 0.80, "inset_dim": 0.45},
    # 编号说明卡的联动画面效果：左 1/3 编号卡＋右 2/3 视频分栏（画布底色/视频 cover 由风格包决定）
    "主体右置": {"panel_split": 1},
    "压暗衬字": {"dim": 0.6},
    "圆形居中像": {"circle": 0.62, "circle_bg": "#F1E6D8", "circle_dim": 0.78},
    "文档窗口": DOC_FX,
    "金句底幕": {"quote": 1},
}
# 允许随文案/人物位置变化的内容字段，其余外观字段一律由预设决定
CONTENT_KEYS = {"style", "_style", "start", "end", "text", "sfx", "item_starts", "pos", "x", "y",
                "circle_x", "circle_y", "image", "md", "clip", "title"}
STYLE_KEYS = {"kind", "font", "anim", "text_color", "box_color", "box_alpha", "size", "letter_spacing",
              "panel_style", "panel_color", "panel_width", "panel_side", "item_anim", "small", "big",
              "gap", "pad", "text_alpha", "outline_color", "outline", "image_scale", "image_max_h",
              "doc", "doc_h", "doc_y", "doc_bg", "pip", "pip_right", "pip_top"}


def fx_style_name(d):
    for name, preset in FX_STYLES.items():
        if all(d.get(k) == v for k, v in preset.items()):
            return name
    return None


def expand_plan(plan):
    """按样式名字展开预设参数，并自动补上配套的 video_fx。"""
    out = dict(plan)
    items, fxs = [], []
    for f in plan.get("video_fx") or []:
        g = dict(f)
        if g.get("style"):
            raise ValueError("画面效果「%s」不能单独使用，必须由对应的文字样式联动触发" % g["style"])
        g["_style"] = fx_style_name(g)
        g["_auto"] = False
        fxs.append(g)
    for raw in plan["items"]:
        raw_name = raw.get("style")
        name = STYLE_ALIASES.get(raw_name, raw_name)
        if not name or name not in TEXT_STYLES:
            items.append(dict(raw))
            continue
        preset = TEXT_STYLES[name]
        bad = set(raw) - CONTENT_KEYS
        if bad:
            raise ValueError("「%s」是锁定样式，不允许自定义外观或动效字段：%s" % (name, ", ".join(sorted(bad))))
        base = {k: v for k, v in preset.items() if not k.startswith("_")}
        base["_style"] = name
        common = {k: v for k, v in raw.items() if k in CONTENT_KEYS and k not in ("x", "y")}
        common["style"] = name
        for k in CONTENT_KEYS:
            if k in raw and k in ("x", "y") and not preset.get("_split"):
                base[k] = raw[k]
        txt = raw.get("text", "")
        pieces = txt.split("\n") if preset.get("_split") and "\n" in txt else [txt]
        for idx, part in enumerate(pieces):
            it = dict(base, **common)
            it["text"] = part
            if preset.get("_split"):
                it["pos"] = "left" if idx % 2 == 0 else "right"
                it["x"] = 0.19 if idx % 2 == 0 else 0.81
            items.append(it)
        fx = dict(preset.get("_fx") or {})
        if fx:
            fx.update({"start": float(raw["start"]), "end": float(raw["end"])})
            for k in ("circle_x", "circle_y"):
                if k in raw:
                    fx[k] = raw[k]
            fx["_style"] = fx_style_name(fx)
            if fx["_style"] is None and fx.get("doc"):
                fx["_style"] = "文档窗口"  # 视频讲解的满屏卡片与显示md文档共用联动效果名「文档窗口」
            fx["_auto"] = True
            if not any(f.get("start") == fx["start"] and f.get("end") == fx["end"]
                       and f.get("_style") == fx["_style"]
                       and f.get("doc") == fx.get("doc") and f.get("doc_h") == fx.get("doc_h")
                       for f in fxs):
                fxs.append(fx)
    out["items"] = items
    out["video_fx"] = fxs
    return out


def validate_plan(plan):
    """严格校验：所有文字与画面效果必须来自 14 个命名样式，不允许自定义外观或动效。"""
    errs = []
    if any(not f.get("_auto") for f in (plan.get("video_fx") or [])):
        errs.append("画面处理不能单独写在 video_fx 里，必须由对应文字样式自动联动生成")
    cs = plan.get("caption_style") or {}
    if cs and (set(cs) - {"box_alpha"} or float(cs.get("box_alpha", 0.18)) not in (0.18, 0.3)):
        errs.append("caption_style 只接受 {\"box_alpha\": 0.18 或 0.3}")
    for k, it in enumerate(plan["items"]):
        name = it.get("_style")
        if name not in TEXT_STYLES:
            errs.append("第 %d 条文案未使用白名单样式，必须写 style 且取值为：%s" % (k + 1, " / ".join(STYLE_NAMES)))
            continue
        preset = TEXT_STYLES[name]
        bad = set(it) - CONTENT_KEYS - STYLE_KEYS
        if bad:
            errs.append("第 %d 条含未知字段: %s" % (k + 1, ", ".join(sorted(bad))))
        for key, want in preset.items():
            if key.startswith("_"):
                continue
            if key == "kind" and name == "固定口播条":
                continue
            if it.get(key) != want:
                errs.append("第 %d 条（%s）的 %s 必须是 %r，实际 %r" % (k + 1, name, key, want, it.get(key)))
        extra = set(it) & STYLE_KEYS - set(preset) - {"kind"}
        if extra:
            errs.append("第 %d 条（%s）不允许自定义: %s" % (k + 1, name, ", ".join(sorted(extra))))
        if name == "居中图片":
            p = str(it.get("image") or "")
            if not p:
                errs.append("第 %d 条（居中图片）必须写 image（图片绝对路径）" % (k + 1))
            elif not os.path.isfile(p):
                errs.append("第 %d 条（居中图片）找不到图片文件: %s" % (k + 1, p))
        if name == "显示md文档":
            p = str(it.get("md") or "")
            if not p:
                errs.append("第 %d 条（显示md文档）必须写 md（.md 文件绝对路径）" % (k + 1))
            elif not os.path.isfile(p):
                errs.append("第 %d 条（显示md文档）找不到文档: %s" % (k + 1, p))
        if name == "视频讲解":
            p = str(it.get("clip") or "")
            if not p:
                errs.append("第 %d 条（视频讲解）必须写 clip（讲解视频绝对路径）" % (k + 1))
            elif not os.path.isfile(p):
                errs.append("第 %d 条（视频讲解）找不到讲解视频: %s" % (k + 1, p))
            if not str(it.get("title") or "").strip():
                errs.append("第 %d 条（视频讲解）必须写 title（顶部标题文案）" % (k + 1))
    for k, it in enumerate(plan["items"]):
        if it.get("_style") != "金句":
            continue
        rows = [r for r in str(it.get("text") or "").replace("\\N", "\n").split("\n") if r.strip()]
        if not rows:
            errs.append("第 %d 条（金句）必须写 text（金句文案，可用换行分 1–3 行）" % (k + 1))
        elif len(rows) > 3:
            errs.append("第 %d 条（金句）最多 3 行（当前 %d 行），过长请精简文案" % (k + 1, len(rows)))
        s, e = float(it["start"]), float(it["end"])
        for o in plan["items"]:
            if o is it or o.get("_style") in ("固定口播条", "金句"):
                continue
            if float(o["start"]) < e - 1e-6 and float(o["end"]) > s + 1e-6:
                errs.append("「金句」段内只能叠「固定口播条」字幕，不能与「%s」同时出现" % o.get("_style"))
    hooks = [it for it in plan["items"] if it.get("_style") == "钩子"]
    if len(hooks) > 1:
        errs.append("「钩子」只能写一条（视频开头钩子）")
    for it in hooks:
        s, e = float(it["start"]), float(it["end"])
        if s > 0.02:
            errs.append("「钩子」必须从片头 0 秒开始（当前 %.2fs）" % s)
        if e - s < 5.0 - 1e-6:
            errs.append("「钩子」开头钩子段至少停留 5 秒（当前 %.2fs），用来在开头钩住观众" % (e - s))
        for o in plan["items"]:
            if o is it or o.get("_style") in ("固定口播条", "钩子"):
                continue
            if float(o["start"]) < e - 1e-6 and float(o["end"]) > s + 1e-6:
                errs.append("「钩子」段内只能叠「固定口播条」字幕，不能与「%s」同时出现"
                            % o.get("_style"))
    for k, f in enumerate(plan.get("video_fx") or []):
        name = f.get("_style")
        if name not in FX_STYLES:
            errs.append("第 %d 段画面处理未使用白名单样式，必须写 style 且取值为：%s" % (
                k + 1, " / ".join(STYLE_NAMES)))
            continue
        preset = FX_STYLES[name]
        allowed = set(preset) | {"start", "end", "_style", "_auto", "circle_x", "circle_y"}
        bad = set(f) - allowed
        if bad:
            errs.append("第 %d 段画面处理（%s）含不允许的参数: %s" % (k + 1, name, ", ".join(sorted(bad))))
        # 「文档窗口」联动效果有两种锁定预设：显示md文档的窄卡片 DOC_FX、视频讲解的满屏卡片 VDOC_FX
        orbit = [DOC_FX, VDOC_FX] if name == "文档窗口" else [preset]
        if not any(all(f.get(key) == want for key, want in p.items()) for p in orbit):
            errs.append("第 %d 段画面处理（%s）的参数不符合锁定预设" % (k + 1, name))
    if "chapters" in plan:
        raw_ch = plan.get("chapters")
        try:
            chs = parse_chapters_value(raw_ch)
        except Exception:
            errs.append("chapters 格式有误，应写 [{\"name\": \"章节名\", \"start\": 起始秒}, ...] 或 \"名称:秒,名称:秒\"")
        else:
            if not chs:
                errs.append("chapters 不能为空：至少写 2 个章节，如 [{\"name\": \"开头\", \"start\": 0}, {\"name\": \"结尾\", \"start\": 30}]")
            for nm, st in chs:
                if not nm:
                    errs.append("chapters 里有章节名为空")
                if st < 0:
                    errs.append("章节「%s」起始时间不能为负（%.2fs）" % (nm, st))
            starts = [st for _, st in chs]
            if any(b <= a + 1e-6 for a, b in zip(starts, starts[1:])):
                errs.append("chapters 起始时间必须严格递增（从 0 开始按口播顺序写）")
    if errs:
        raise ValueError("样式不符合锁定的 16 个命名样式：\n  - " + "\n  - ".join(errs))


EMOJI = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\u20E3]")
SR = 44100


def get_ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        exe = shutil.which("ffmpeg")
        if not exe:
            sys.exit("缺少 ffmpeg: 请先执行 python3 -m pip install imageio-ffmpeg")
        return exe


def probe(exe, path):
    err = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", err)
    duration = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", err)
    if not m:
        sys.exit("没有在文件里找到视频流: %s" % path)
    return duration, int(m[1]), int(m[2]), "Audio:" in err


def probe_fps(exe, path):
    err = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    m = re.search(r"(\d+(?:\.\d+)?)\s*fps", err)
    return float(m.group(1)) if m else 25.0


def pick_keyframes(plan, duration):
    """挑出每种文字样式/画面效果的代表时间点，用于渲染前给用户确认。"""
    picks = []
    caps = [i for i in plan["items"] if i.get("kind") == "caption"]
    if caps:
        t = min(float(caps[0]["start"]) + 0.4, max(0.0, duration - 0.1))
        picks.append((round(t, 2), "固定口播条", caps[0]["text"][:22]))
    groups = {}
    for it in plan["items"]:
        name = it.get("_style") or it.get("kind")
        if not name or name in ("caption", "固定口播条"):
            continue
        key = (name, round(float(it["start"]), 2), round(float(it["end"]), 2))
        g = groups.setdefault(key, {"name": name, "start": key[1], "end": key[2], "items": []})
        g["items"].append(it)
    for g in sorted(groups.values(), key=lambda z: z["start"]):
        starts = [float(t) for it in g["items"] for t in (it.get("item_starts") or [])]
        t = max(starts) + 0.45 if starts else g["start"] + min(1.0, (g["end"] - g["start"]) * 0.5)
        t = min(max(t, g["start"] + 0.1), max(g["start"] + 0.1, g["end"] - 0.1), max(0.0, duration - 0.1))
        label = " / ".join(it["text"].replace("\n", " / ").replace("|", "")[:24] for it in g["items"][:2])
        picks.append((round(t, 2), g["name"], label))
    picks.sort()
    out = []
    for p in picks:
        if out and p[0] - out[-1][0] < 0.5:
            continue
        out.append(p)
    return out[:18]


def contact_sheet(paths, labels, out, cols=3, cell=(480, 270)):
    """把关键画面截图拼成一张确认图，每格标出时间与样式名。"""
    rows = max(1, (len(paths) + cols - 1) // cols)
    sheet = Image.new("RGB", (cols * cell[0], rows * (cell[1] + 30)), "#F4F3EE")
    draw = ImageDraw.Draw(sheet)
    # 拼图标签必须能显示中文；此前用 Pillow 默认字体，在 macOS 上会把中文画成方框。
    label_font = None
    try:
        from PIL import ImageFont
        from add_progress_bar import find_font
        label_font = ImageFont.truetype(find_font(), 19)
    except Exception:
        label_font = None
    for i, (p, lab) in enumerate(zip(paths, labels)):
        im = Image.open(p).convert("RGB")
        im.thumbnail(cell)
        x, y = (i % cols) * cell[0], (i // cols) * (cell[1] + 30)
        sheet.paste(im, (x + (cell[0] - im.width) // 2, y + (cell[1] - im.height) // 2))
        text = str(lab)
        if label_font is not None:
            # 单行标签过长时按像素宽度截断，保留识别性
            while text and draw.textlength(text, font=label_font) > cell[0] - 16:
                text = text[:-2] + "…" if len(text) > 2 else ""
            draw.text((x + 8, y + cell[1] + 5), text, fill="#2B2823", font=label_font)
        else:
            draw.text((x + 8, y + cell[1] + 7), lab, fill="#2B2823")
    sheet.save(out, quality=90)


def ass_color(hexcolor, alpha=0.0):
    h = hexcolor.lstrip("#")
    return "&H%02X%s%s%s" % (int(round(alpha * 255)), h[4:6], h[2:4], h[0:2])


def ass_time(t):
    t = max(0.0, t)
    return "%d:%02d:%05.2f" % (int(t // 3600), int(t % 3600 // 60), t % 60)


def clean(text):
    text = EMOJI.sub("", text)
    return text.replace("\\", "＼").replace("{", "｛").replace("}", "｝").replace("\n", "\\N").strip()


# ---------- 音效合成 ----------
def _sweep(f0, f1, dur):
    n = int(SR * dur)
    return np.sin(2 * np.pi * np.cumsum(np.linspace(f0, f1, n)) / SR)


def _noise(n):
    return np.random.default_rng(7).standard_normal(n)


def sfx_pop():
    return _sweep(520, 180, 0.12) * np.exp(-np.arange(int(SR * 0.12)) / (SR * 0.035))


def sfx_ding():
    t = np.arange(int(SR * 0.8)) / SR
    x = np.sin(2 * np.pi * 1568 * t) + 0.5 * np.sin(2 * np.pi * 2349 * t) + 0.25 * np.sin(2 * np.pi * 3136 * t)
    return x * np.exp(-t / 0.22)


def sfx_click():
    t = np.arange(int(SR * 0.05)) / SR
    return _noise(len(t)) * np.exp(-t / 0.003) + 0.5 * np.sin(2 * np.pi * 900 * t) * np.exp(-t / 0.012)


def sfx_shutter():
    c, x = sfx_click(), np.zeros(int(SR * 0.14))
    x[: len(c)] += c
    x[int(SR * 0.07): int(SR * 0.07) + len(c)] += c
    return x


def _swish(n, smooth):
    x = np.convolve(np.diff(_noise(n + 1)), np.ones(smooth) / smooth, mode="same")
    return x * np.hanning(n)


def sfx_whoosh():
    return _swish(int(SR * 0.38), 6)


def sfx_page():
    return _swish(int(SR * 0.22), 3)


def sfx_bubble():
    x = np.zeros(int(SR * 0.34))
    for t0, f0, f1 in ((0, 260, 720), (0.09, 320, 900), (0.19, 420, 1150)):
        seg = _sweep(f0, f1, 0.09) * np.exp(-np.arange(int(SR * 0.09)) / (SR * 0.05))
        i = int(t0 * SR)
        x[i:i + len(seg)] += seg
    return x


def sfx_hit():
    t = np.arange(int(SR * 0.2)) / SR
    return np.sin(2 * np.pi * (95 - 30 * t / 0.2) * t) * np.exp(-t / 0.07) + _noise(len(t)) * np.exp(-t / 0.01) * 0.4


def sfx_spring():
    t = np.arange(int(SR * 0.38)) / SR
    f = 420 + 170 * np.sin(2 * np.pi * 21 * t)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.14)


def sfx_type(count):
    x = np.zeros(int(SR * (0.09 * count + 0.1)))
    c = sfx_click()
    for i in range(count):
        j = int(i * 0.09 * SR)
        x[j:j + len(c)] += c
    return x


SFX = {"pop": sfx_pop, "ding": sfx_ding, "click": sfx_click, "shutter": sfx_shutter, "whoosh": sfx_whoosh,
       "page": sfx_page, "bubble": sfx_bubble, "hit": sfx_hit, "spring": sfx_spring, "type": None}
# 教程里的剪映音效名到可合成音效的对应；对应不上的只在方案里列出，不合成
SFX_ALIAS = {
    "pop": "pop", "pop2": "pop", "啵": "pop", "啵2": "pop", "气泡音": "bubble", "轻气泡音3": "bubble",
    "ding": "ding", "叮": "ding", "叮咚": "ding", "click": "click", "单击": "click", "单击(4)": "click",
    "鼠标单击": "click", "鼠标敲击声": "click", "shutter": "shutter", "相机快门": "shutter", "照相机": "shutter",
    "whoosh": "whoosh", "嗖": "whoosh", "唰": "whoosh", "page": "page", "翻页": "page", "翻页声": "page",
    "bubble": "bubble", "冒泡": "bubble", "冒泡2": "bubble", "综艺冒泡": "bubble", "可爱弹簧音": "spring",
    "spring": "spring", "hit": "hit", "击打头声": "hit",
    "type": "type", "打字光标": "type", "键盘慢速打字": "type", "扩音器": "hit",
}


def resolve_sfx(name):
    if not name or str(name).strip() in ("无", "none", ""):
        return None
    return SFX_ALIAS.get(str(name).strip().lower())


def build_sfx_track(items, duration):
    track = np.zeros(int(duration * SR) + SR)
    for it in items:
        key = resolve_sfx(it.get("sfx"))
        if not key:
            continue
        raw = sfx_type(len(it["text"])) if key == "type" else SFX[key]()
        raw = raw / (np.abs(raw).max() + 1e-9) * 0.5
        i = int(it["start"] * SR)
        raw = raw[: max(0, len(track) - i)]
        track[i:i + len(raw)] += raw
        # 面板：每条要点出现时各配一次 item_sfx
        ikey = resolve_sfx(it.get("item_sfx")) if it.get("kind") == "panel" else None
        if ikey:
            for t in panel_item_times(it)[1]:
                j = int(t * SR)
                track[j:j + len(raw)] += raw[: max(0, len(track) - j)] * 0.6
    return track


def panel_item_times(it):
    """返回 (标题出现时间, 各条要点的出现时间)。未给 item_starts 时在时段内均匀排开。"""
    start, end = float(it["start"]), float(it["end"])
    n = max(0, it["text"].count("\n"))
    given = it.get("item_starts")
    if given:
        return start, [float(t) for t in given][:n]
    return start, [start + (end - start) * (0.22 + 0.56 * (i + 1) / n) for i in range(n)]


# ---------- ASS 字幕 ----------
def slide_tags(anim, x, y, s, an, a=None):
    a = a or DEFAULT_ANIM
    dx, dy = {"slide_up": (0, 90), "slide_down": (0, -90), "slide_left": (150, 0), "slide_right": (-150, 0)}[anim]
    return "\\an%d\\move(%.0f,%.0f,%.0f,%.0f,0,350)%s" % (
        an, x + dx * s, y + dy * s, x, y, fade_tag(a, a["item_fade"]))


def scale_tags(anim, a=None):
    a = a or DEFAULT_ANIM
    g = a["grow_from"]
    if anim == "grow":
        return "\\an5\\fscx%d\\fscy%d\\t(0,%d,\\fscx100\\fscy100)" % (g, g, a["grow_in"])
    if anim == "pop":
        return ("\\an5\\fscx%d\\fscy%d\\t(0,170,\\fscx114\\fscy114)\\t(170,300,\\fscx95\\fscy95)"
                "\\t(300,400,\\fscx100\\fscy100)" % (g, g))
    return None


def numbered_panel_layout(W, H):
    """编号说明卡新分栏（1920×1080 基准：卡 600×900 / 视频 1200×900 / 间距 24 / 外边距 48 / 顶边 132）。"""
    sf = H / 1080.0
    margin = int(round(PANEL_MARGIN * sf))
    gap = int(round(PANEL_GAP * sf))
    top = int(round(PANEL_TOP * sf))
    bottom = int(round(PANEL_BOTTOM * sf))
    content_w = W - 2 * margin - gap
    content_w -= content_w % 2
    card_w = int(round((content_w / 3.0) / 2.0)) * 2
    card_w = max(2, min(card_w, content_w - 2))
    video_w = content_w - card_w
    if video_w % 2:
        card_w += 2
        video_w -= 2
    content_h = H - top - bottom
    content_h -= content_h % 2
    content_h = max(2, content_h)
    card = (margin, top, card_w, content_h)
    video = (margin + card_w + gap, top, video_w, content_h)
    return {"s": sf, "margin": margin, "gap": gap, "top": top, "bottom": bottom,
            "card": card, "video": video}


def rounded_rect_path(w, h, r):
    """四角都圆角的矩形 ASS 绘图路径。"""
    r = max(0.0, min(float(r), w / 2.0, h / 2.0))
    if r <= 0:
        return "m 0 0 l %.1f 0 l %.1f %.1f l 0 %.1f" % (w, w, h, h)
    return ("m %.1f 0 l %.1f 0 b %.1f 0 %.1f %.1f %.1f %.1f l %.1f %.1f "
            "b %.1f %.1f %.1f %.1f %.1f %.1f l %.1f %.1f "
            "b 0 %.1f 0 %.1f 0 %.1f l 0 %.1f b 0 0 %.1f 0 %.1f 0") % (
        r, w - r,
        w, w, r, w, r,
        w, h - r,
        w, h, w - r, h, w - r, h,
        r, h,
        h, h - r, h - r,
        r,
        r, r)


def panel_lines(it, text, W, H, s, fonts, a=None, torn=False):
    """面板绘制：「编号说明卡」用米白圆角卡片（首行粗体标题＋圈数字要点，见下方 numbered 分支）；
    其余分支仅用于 --allow-legacy 兼容 14 样式锁定前的旧方案。"""
    rows = text.split("\\N")
    title, items = rows[0], rows[1:]
    numbered = it.get("panel_style") == "numbered"
    if numbered:
        lay = numbered_panel_layout(W, H)
        x0, cy0, pw, ch = lay["card"]
    else:
        side = it.get("panel_side", "left")
        pw = float(it.get("panel_width", 0.44)) * W
        x0 = 0 if side == "left" else W - pw
        cy0, ch = 0.0, float(H)
    fill = it.get("panel_color") or "#F6E8A8"
    color = ass_color(it.get("text_color") or DEFAULT_COLOR["panel"])
    start, end = float(it["start"]), float(it["end"])
    anim = it.get("anim", "none")
    a = a or DEFAULT_ANIM
    out = []

    # 底色块：编号说明卡是米白圆角浮起卡片（四角圆角＋浅灰柔和阴影），
    # 其余面板沿用整块矩形。阴影与卡片同形状，仅向右下偏移并加模糊，层级低于文字。
    if numbered:
        pd_ms = int(round(min(0.45, max(0.2, (end - start) * 0.4)) * 1000))
        pf = fade_tag(a, a["panel_fade"])
        if not torn:
            rad = PANEL_RADIUS * s
            dx, dy = 12 * s, 12 * s
            shape = rounded_rect_path(pw, ch, rad)
            # 切到编号说明卡时整张卡片与右侧视频分栏同步从左到右推入（同移动画面宽 W）
            out.append("Dialogue: -2,%s,%s,F_kai,,0,0,0,,{\\an7\\move(%.0f,%.0f,%.0f,%.0f,0,%d)%s\\p1\\bord0\\shad0"
                       "\\blur10\\1c%s\\1a&H78&}%s{\\p0}" % (
                           ass_time(start), ass_time(end), x0 - W + dx, cy0 + dy, x0 + dx, cy0 + dy, pd_ms,
                           pf, ass_color("#A9A69C"), shape))
            out.append("Dialogue: -1,%s,%s,F_kai,,0,0,0,,{\\an7\\move(%.0f,%.0f,%.0f,%.0f,0,%d)%s\\p1\\bord0\\shad0"
                       "\\1c%s}%s{\\p0}" % (
                           ass_time(start), ass_time(end), x0 - W, cy0, x0, cy0, pd_ms, pf, ass_color(fill), shape))
    else:
        shape = "m 0 0 l %.0f 0 l %.0f %.0f l 0 %.0f" % (pw, pw, H, H)
        pos = "\\an7\\pos(%.0f,0)" % x0
        if anim == "slide_left":
            pos = "\\an7\\move(%.0f,0,%.0f,0,0,350)" % (x0 - pw, x0)
        elif anim == "slide_right":
            pos = "\\an7\\move(%.0f,0,%.0f,0,0,350)" % (x0 + pw, x0)
        pos += fade_tag(a, a["panel_fade"])
        out.append("Dialogue: 0,%s,%s,F_kai,,0,0,0,,{%s\\p1\\bord0\\shad0\\c%s}%s{\\p0}" % (
            ass_time(start), ass_time(end), pos, ass_color(fill), shape))

    if numbered:
        # 卡片底色＋首行粗体标题（无编号）＋圈数字细体清单，按口播逐条出现。
        # 2026-12-29 固化 list-reveal（找位列表）：每条要点 0.24s 内从 78% 软过冲到 101% 再回 100%
        # 并上移 14px 落定；首行标题与全部要点作为同一容器，在段内从 +16px 缓慢上移到 −16px。
        pad = float(it.get("pad", 0.07)) * pw
        inner = pw - 2 * pad
        num_font = it.get("item_font") or "light"
        num_color = ass_color(it.get("text_color") or "#F7EBCB")
        gap = float(it.get("gap", 0.10)) * H
        body = rows[1:]
        longest = max([len(r) for r in body] or [1]) + 2.2
        em = min(float(it.get("size", 1)) * 46 * s, inner / longest)
        # 标题＋要点整块在卡片内垂直居中：按要点条数估算整块高度，反推首行位置；
        # 方案显式写 y 时按 y 覆盖（仅用于微调，不改字号、颜色与动画）
        block_h = gap * (len(body) + 0.25) + em
        y0 = cy0 + (ch - block_h) / 2.0 if "y" not in it else float(it["y"]) * H
        title_em = min(float(it.get("size", 1)) * 52 * s, (inner - 8 * s) / max(1, len(rows[0]) + 0.6))
        T = max(0.02, end - start)
        pd = min(pd_ms / 1000.0, T)

        def _ly(t):
            """段内容器纵向偏移（px）：段落起点 +16，终点 −16，线性上移 32px。"""
            return LIST_REVEAL_DRIFT * s * (0.5 - (t - start) / T)

        title_fs = "\\fs%.0f\\bord0\\shad0\\1c%s" % (title_em, num_color)
        pfade = a["panel_fade"]
        if T - pd > 0.02:
            # 标题：切场推入（0→pd）的同时，随容器开始缓慢上移；之后只做匀速上移。
            d0, d1, dend = _ly(start), _ly(start + pd), _ly(end)
            out.append("Dialogue: 1,%s,%s,F_heavy,,0,0,0,,{\\an7\\move(%.0f,%.0f,%.0f,%.0f,0,%d)\\fad(%d,0)%s}%s" % (
                ass_time(start), ass_time(start + pd), x0 + pad - W, y0 + d0, x0 + pad, y0 + d1,
                pd_ms, pfade[0], title_fs, rows[0]))
            dur2 = max(1, int(round((T - pd) * 1000)))
            out.append("Dialogue: 1,%s,%s,F_heavy,,0,0,0,,{\\an7\\move(%.0f,%.0f,%.0f,%.0f,0,%d)\\fad(0,%d)%s}%s" % (
                ass_time(start + pd), ass_time(end), x0 + pad, y0 + d1, x0 + pad, y0 + dend,
                dur2, pfade[1], title_fs, rows[0]))
        else:
            # 极短卡片：单段呈现，仍沿用推入与淡变，避免零时长段。
            out.append("Dialogue: 1,%s,%s,F_heavy,,0,0,0,,{\\an7\\move(%.0f,%.0f,%.0f,%.0f,0,%d)%s%s}%s" % (
                ass_time(start), ass_time(end), x0 + pad - W, y0 + _ly(start), x0 + pad, y0 + _ly(end),
                pd_ms, fade_tag(a, pfade), title_fs, rows[0]))
        circles = "①②③④⑤⑥⑦⑧⑨⑩"
        _, times = panel_item_times(it)
        for k, row in enumerate(body):
            t = times[k] if k < len(times) else start
            t = min(max(float(t), start), end)
            y = y0 + gap * (k + 1.25)
            tag = (circles[k] + " ") if k < len(circles) else ("%d " % (k + 1))
            i_anim = it.get("item_anim", "list_reveal")
            fs_item = "\\fs%.0f\\bord0\\shad0\\1c%s" % (em, num_color)
            if i_anim == "list_reveal":
                in_s = LIST_REVEAL_MS / 1000.0
                t1 = min(t + in_s, end)
                # 阶段 1：找位入场（scale 78→101→100 软过冲；纵向 14px 上移落定；容器继续缓慢上移）
                d0 = _ly(t) + LIST_REVEAL_RISE * s
                d1 = _ly(t1)
                dur1 = max(1, int(round((t1 - t) * 1000)))
                scale = ("\\fscx%d\\fscy%d\\t(0,%d,\\fscx%d\\fscy%d)\\t(%d,%d,\\fscx100\\fscy100)" % (
                    LIST_REVEAL_SCALE_FROM, LIST_REVEAL_SCALE_FROM, LIST_REVEAL_PEAK_MS,
                    LIST_REVEAL_SCALE_PEAK, LIST_REVEAL_SCALE_PEAK, LIST_REVEAL_PEAK_MS,
                    LIST_REVEAL_MS))
                out.append("Dialogue: 1,%s,%s,F_%s,,0,0,0,,{\\an7\\move(%.0f,%.0f,%.0f,%.0f,0,%d)\\fad(%d,0)%s%s}%s%s" % (
                    ass_time(t), ass_time(t1), num_font, x0 + pad, y + d0, x0 + pad, y + d1,
                    dur1, a["item_fade"][0], scale, fs_item, tag, row))
                # 阶段 2：落定后保持 100% 大小，只随容器匀速上移，到段尾按 item_fade[1] 淡出。
                if end - t1 > 0.01:
                    dend = _ly(end)
                    dur2 = max(1, int(round((end - t1) * 1000)))
                    out.append("Dialogue: 1,%s,%s,F_%s,,0,0,0,,{\\an7\\move(%.0f,%.0f,%.0f,%.0f,0,%d)\\fad(0,%d)%s}%s%s" % (
                        ass_time(t1), ass_time(end), num_font, x0 + pad, y + d1, x0 + pad, y + dend,
                        dur2, a["item_fade"][1], fs_item, tag, row))
            else:
                # 旧 item_anim（slide_up / none）兼容保留（当前预设已统一为 list_reveal）。
                i_pos = "\\an7\\pos(%.0f,%.0f)" % (x0 + pad, y)
                if i_anim == "slide_up":
                    i_pos = "\\an7\\move(%.0f,%.0f,%.0f,%.0f,0,300)" % (
                        x0 + pad, y + a["item_slide"] * s, x0 + pad, y)
                if i_anim != "none":
                    i_pos += fade_tag(a, a["item_fade"])
                out.append("Dialogue: 1,%s,%s,F_%s,,0,0,0,,{%s%s}%s%s" % (
                    ass_time(t), ass_time(end), num_font, i_pos, fs_item, tag, row))
        return out

    pad = 0.11 * pw
    inner = pw - 2 * pad  # 文字可用宽度，超出时按比例缩小字号
    t_font = it.get("title_font") or "kai"
    t_size = min(SIZE["panel_title"] * s, inner / max(1, len(title))) * float(it.get("size", 1.0))
    t_y = float(it.get("y", 0.22)) * H
    t_pos = "\\an7\\pos(%.0f,%.0f)%s" % (x0 + pad, t_y, fade_tag(a, a["title_fade"]))
    out.append("Dialogue: 1,%s,%s,F_%s,,0,0,0,,{%s\\fs%.0f\\bord0\\shad0\\1c%s}%s" % (
        ass_time(start), ass_time(end), t_font, t_pos, t_size, color, title))

    i_font = it.get("item_font") or "light"
    longest = max([len(r) for r in items] or [1]) + 1.6
    i_size = min(SIZE["panel_item"] * s, inner / longest) * float(it.get("size", 1.0))
    i_color = ass_color(it.get("item_color") or it.get("text_color") or DEFAULT_COLOR["panel"])
    gap = float(it.get("gap", 0.095)) * H
    i_anim = it.get("item_anim", "fade")
    for k, (t, row) in enumerate(zip(panel_item_times(it)[1], items)):
        y = t_y + float(it.get("first_gap", 0.2)) * H + gap * k
        i_pos = "\\an7\\pos(%.0f,%.0f)" % (x0 + pad, y)
        if i_anim == "slide_up":
            i_pos = "\\an7\\move(%.0f,%.0f,%.0f,%.0f,0,300)" % (x0 + pad, y + a["item_slide"] * s, x0 + pad, y)
        if i_anim != "none":
            i_pos += fade_tag(a, a["item_fade"])
        bullet = it.get("bullet", "□ ")
        body = "{\\u1}%s" % row
        out.append("Dialogue: 1,%s,%s,F_%s,,0,0,0,,{%s\\fs%.0f\\bord0\\shad0\\1c%s}%s%s" % (
            ass_time(t), ass_time(end), i_font, i_pos, i_size, i_color, bullet, body))
    return out


def text_width(text, size, key, platform):
    """一行文字在画面里的宽度。能找到字体文件就用它量，否则按字符类型估算。"""
    try:
        from PIL import ImageFont
        path, want = MEASURE_FILES[platform][key]
        path = find_font_file(path)
        face = None
        for i in range(12):
            try:
                f = ImageFont.truetype(path, 100, index=i)
            except Exception:
                break
            if want.lower() in f.getname()[1].lower() or (want == "Bold" and "bold" in f.getname()[1].lower()):
                face = f
                break
        if face is None:
            raise KeyError(path)
        return max(face.getlength(line) for line in text.split("\\N")) * size / 100.0
    except Exception:
        def w(line):
            total = 0.0
            for ch in line:
                o = ord(ch)
                total += 0.3 if ch == " " else 1.0 if o > 0x2E80 else 0.62 if ch.isdigit() else \
                    0.66 if ch.isupper() else 0.56 if ch.isalpha() else 0.4
            return total
        return max(w(line) for line in text.split("\\N")) * size


def right_rounded_panel(w, h, r):
    """左侧贴边、右上与右下圆角的卡片，返回 ASS 绘图指令（相对左上角 0,0）。"""
    r = max(0, min(r, w / 2, h / 2))
    return ("m 0 0 l %.1f 0 b %.1f 0 %.1f %.1f %.1f %.1f l %.1f %.1f "
            "b %.1f %.1f %.1f %.1f %.1f %.1f l 0 %.1f") % (
        w - r, w, w, r, w, r,
        w, h - r, w, h, w - r, h, w - r, h, h)


def rounded_bar(x, y, w, h, r):
    """以 (x, y) 为中心、宽 w 高 h、圆角半径 r 的圆角矩形，返回 ASS 绘图指令。"""
    x0, y0, x1, y1 = x - w / 2, y - h / 2, x + w / 2, y + h / 2
    r = max(0, min(r, w / 2, h / 2))
    return ("m %.1f %.1f l %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f l %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f "
            "l %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f l %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f") % (
        x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x1 - r, y1,
        x0 + r, y1, x0, y1, x0, y1 - r, x0, y1 - r, x0, y0 + r, x0, y0, x0 + r, y0, x0 + r, y0)


def caption_style(plan, it=None):
    """口播字幕只有一套固定样式；唯一例外是整片在极亮背景时把底条不透明度提到 0.30。"""
    st = dict(CAPTION_STYLE)
    plan_st = plan.get("caption_style", {}) or {}
    if plan_st.get("box_alpha") is not None:
        st["box_alpha"] = min(0.30, max(0.18, float(plan_st["box_alpha"])))
    return st


def real_font_size(em, font, platform):
    """想要的真实字高换算成写入指令的字号。"""
    return em * SIZE_FACTOR.get(platform, {}).get(font, 1.0)


def two_line_title(it, text, W, H, s, platform, color, a=None):
    """两行标题：上面一行小字说明（细体），下面一行大字（特黑体），左对齐，放在人物一侧。"""
    a = a or DEFAULT_ANIM
    rows = text.split("\\N")
    small = float(it.get("small", 36)) * s * float(it.get("size", 1.0))
    big = float(it.get("big", 66)) * s * float(it.get("size", 1.0))
    x = float(it.get("x", 0.045 if it.get("pos", "left") == "left" else 0.955)) * W
    an = 4 if it.get("pos", "left") == "left" else 6
    y = float(it.get("y", 0.5)) * H
    start, end = ass_time(float(it["start"])), ass_time(float(it["end"]))
    out = []
    if len(rows) > 1:
        y1 = y - big / 2 - 10 * s - small / 2
        out.append("Dialogue: 1,%s,%s,F_light,,0,0,0,,{\\an%d\\pos(%.0f,%.0f)\\fs%.0f\\bord0\\shad0\\1c%s%s}%s" % (
            start, end, an, x, y1, real_font_size(small, "light", platform), color,
            fade_tag(a, a["title_fade"]), rows[0]))
    y2 = y + (small / 2 + 10 * s if len(rows) > 1 else 0)
    if it.get("anim", "grow") == "grow":
        g = a["grow_from"]
        grow = "\\fscx%d\\fscy%d\\t(0,%d,\\fscx100\\fscy100)%s" % (
            g, g, a["grow_in"], fade_tag(a, a["key_fade"]))
    else:
        grow = fade_tag(a, a["title_fade"])
    out.append("Dialogue: 1,%s,%s,F_heavy,,0,0,0,,{\\an%d\\pos(%.0f,%.0f)\\fs%.0f\\bord0\\shad0\\1c%s%s}%s" % (
        start, end, an, x, y2, real_font_size(big, "heavy", platform), color, grow, rows[-1]))
    return out


def dot_list(it, text, W, H, s, platform, color, a=None):
    """旧方案兼容（--allow-legacy）：带圆点的粗体清单，每行前一个小圆点，逐行出现、左对齐。"""
    rows = text.split("\\N")
    em = float(it.get("big", 54)) * s * float(it.get("size", 1.0))
    x = float(it.get("x", 0.045)) * W
    y0 = float(it.get("y", 0.34)) * H
    start, end = float(it["start"]), float(it["end"])
    n = len(rows)
    given = it.get("item_starts")
    times = [float(t) for t in given][:n] if given else [start + (end - start) * (0.1 + 0.7 * i / max(1, n - 1)) for i in range(n)]
    out = []
    for k, (t, row) in enumerate(zip(times, rows)):
        y = y0 + 1.7 * em * k
        for dx, part in ((0, "•"), (0.9 * em, row)):
            out.append("Dialogue: 1,%s,%s,F_heavy,,0,0,0,,{\\an4\\pos(%.0f,%.0f)\\fs%.0f\\bord0\\shad0\\1c%s%s}%s" % (
                ass_time(t), ass_time(end), x + dx, y, real_font_size(em, "heavy", platform), color,
                fade_tag(a or DEFAULT_ANIM, (a or DEFAULT_ANIM)["item_fade"]), part))
    return out


def emphasis_layout(it, text, W, H, s, platform):
    """说明文字每行的落点、字号与出现时间（两套风格包共用；撕纸感据此生成便签纸条）。"""
    rows = text.split("\\N")
    pos = it.get("pos") or ("both" if len(rows) > 1 else "left")
    both = pos == "both"
    em = float(it.get("size", 1.0)) * 60 * s
    # 双侧时两列都左对齐：左列贴画面左边、右列贴人物右侧，中间留出人物；单侧时按留白放宽
    avail = (0.27 if both else (0.88 if pos == "center" else 0.36)) * W
    longest = max(text_width(r.replace("|", ""), em, "heavy", platform) for r in rows)
    if longest > avail:
        em *= avail / longest
    gap = float(it.get("gap", 0.15)) * H
    y0 = float(it.get("y", 0.28)) * H
    start, end = float(it["start"]), float(it["end"])
    _, times = panel_item_times(it)
    out = []
    for k, row in enumerate(rows):
        side = ("left" if k % 2 == 0 else "right") if both else pos
        if both:
            # 两列都左对齐，右列从人物右侧起排，避免文字向人物方向延伸
            an = 7
            x = 0.65 * W if side == "right" else 0.05 * W
        else:
            an = 9 if side == "right" else (8 if side == "center" else 7)
            x = float(it["x"]) * W if "x" in it else (
                0.95 * W if side == "right" else (0.5 * W if side == "center" else 0.05 * W))
        t = start if k == 0 else times[k - 1]
        y = y0 + gap * (k // 2 if both else k)
        out.append({"k": k, "row": row, "an": an, "x": x, "y": y, "t": t, "side": side})
    return out, pos, em, start, end


def emphasis_lines(it, text, W, H, s, platform, color, a=None, torn=False):
    """说明文字：小圆点＋前半细体、后半粗体的长句解释说明，无卡片底色。
    只有 1 行时按画面留白放单侧（默认左侧，pos 可写 left/right/center）；
    2 行及以上自动分列人物两侧：偶数行在左、奇数行在右，同侧依次向下排、按口播逐条出现。
    pos 也可显式写 both 强制双侧，或写 left/right/center 强制单侧；配压暗衬字，人物不移动。
    撕纸感：每行文字换成深藏青 #2A2F4C，垫一张独立暖白撕纸便签条（纸条由 torn_paper_layers 生成）。
    """
    a = a or DEFAULT_ANIM
    if torn:
        color = ass_color(TORN_INK_HEX)
    infos, pos, em, start, end = emphasis_layout(it, text, W, H, s, platform)
    dot = it.get("bullet", "· ")
    out = []
    for info in infos:
        k, row = info["k"], info["row"]
        x, y = info["x"], info["y"]
        i_pos = "\\an%d\\pos(%.0f,%.0f)" % (info["an"], x, y)
        if it.get("item_anim", "slide_up") == "slide_up":
            i_pos = "\\an%d\\move(%.0f,%.0f,%.0f,%.0f,0,300)" % (
                info["an"], x, y + a["item_slide"] * s, x, y)
        i_pos += fade_tag(a, a["item_fade"])
        soft, sep, strong = row.partition("|")
        if not sep:
            soft, strong = "", row
        head = "{\\fs%.0f}%s{\\fs%.0f}%s" % (em * 0.8, dot, em, soft)
        tail = ("{\\rF_heavy\\fs%.0f\\bord0\\shad0\\1c%s}%s" % (em, color, strong)) if strong else ""
        out.append("Dialogue: 1,%s,%s,F_light,,0,0,0,,{%s\\fs%.0f\\bord0\\shad0\\1c%s}%s%s" % (
            ass_time(info["t"]), ass_time(end), i_pos, em, color, head, tail))
    return out


def caption_geometry(it, plan, W, H, s, platform):
    """固定口播条的落点与字号（ASS 文字与撕纸感图标组共用同一套结果，保证图标＋文字整体居中）。
    返回 (an, x, y, size, text)：size 为真实字高（未乘 SIZE_FACTOR）。"""
    cs = caption_style(plan)
    text = clean(it.get("text") or "")
    size = float(cs["size"]) * s
    an = 8 if it.get("pos") == "top" else 5
    x = float(it["x"]) * W if "x" in it else W / 2
    y = float(it["y"]) * H if "y" in it else (170 * s if an == 8 else H - 150 * s)
    if an == 8:
        y += 0.7 * size
    # 画面上有面板时，口播字幕默认挪到面板之外的画面上，并缩小到放得下为止
    ordered = sorted(plan.get("items") or [], key=lambda i: i["start"])
    panels = [p for p in ordered if p.get("kind") == "panel"]
    start, end = float(it["start"]), float(it["end"])
    over = [p for p in panels if p is not it and float(p["start"]) < end and float(p["end"]) > start]
    if over and "x" not in it and it.get("panel_caption", True):
        p0 = over[0]
        if p0.get("panel_style") == "numbered":
            vx, _, vw, _ = numbered_panel_layout(W, H)["video"]
            x = vx + vw / 2.0
            avail = max(80.0, vw - 70 * s)
        else:
            pw = float(p0.get("panel_width", 0.44)) * W
            x = pw + (W - pw) / 2 if p0.get("panel_side", "left") == "left" else (W - pw) / 2
            avail = W - pw - 70 * s
        # 放不下时按比例缩小：文字加两侧底条内边距，并在面板旁留出一段间距
        tw, pad = text_width(text, size, cs["font"], platform), float(cs["pad_x"]) * size
        if tw + 2 * pad + 40 * s > avail:
            size = size * max(40.0, avail - 40 * s) / (tw + 2 * pad)
    return an, x, y, size, text


def torn_caption_icon_layout(it, plan, W, H, s, platform):
    """撕纸感·固定口播条：文字前的撕纸笔记本图标几何。

    图标尺寸随字幕字号同比缩放；图标 + 间距 + 文字作为一个整体，以 caption_geometry
    返回的中心 x 为组中心。返回图标位置/尺寸与文字中心 x，供 ASS 与图标图层共用。
    """
    an, cx, cy, size, ctext = caption_geometry(it, plan, W, H, s, platform)
    cs = caption_style(plan)
    tw = text_width(ctext, size, cs["font"], platform)
    scale = size / float(SIZE["caption"])
    iw = max(1, int(round(CAPTION_ICON_W * scale)))
    ih = max(1, int(round(CAPTION_ICON_H * scale)))
    gap = CAPTION_ICON_GAP * scale
    total = iw + gap + tw
    icon_x = cx - total / 2.0
    text_x = cx + (iw + gap) / 2.0
    if an == 5:
        icon_cy = cy
    else:
        fs = size * SIZE_FACTOR.get(platform, {}).get(cs["font"], 1.0)
        icon_cy = cy + fs / 2.0
    return {"icon_x": icon_x, "icon_y": icon_cy - ih / 2.0,
            "icon_w": iw, "icon_h": ih, "scale": scale,
            "text_x": text_x, "center_x": cx, "center_y": cy, "an": an}


def torn_note_rect(info, em, s, platform, dot="· "):
    """撕纸感·说明文字 A：一行文字的便签纸条矩形 (x, y, w, h)，左右各留 TORN_NOTE_PAD。"""
    soft, sep, strong = info["row"].partition("|")
    if not sep:
        soft, strong = "", info["row"]
    tw = (text_width(dot, em * 0.8, "light", platform)
          + text_width(soft, em, "light", platform)
          + text_width(strong, em, "heavy", platform))
    px = TORN_NOTE_PAD * s
    w = max(2, int(round(tw + 2 * px)))
    h = max(2, int(round(em * TORN_NOTE_H + 16 * s)))
    # 按文字锚点对齐纸条：an7 左对齐、an8 居中、an9 右对齐
    if info["an"] == 8:
        sx = int(round(info["x"] - w / 2.0))
    elif info["an"] == 9:
        sx = int(round(info["x"] - w + px))
    else:
        sx = int(round(info["x"] - px))
    sy = int(round(info["y"] - (h - em) / 2.0 + 4 * s))
    return sx, sy, w, h


def torn_title_line_rect(it, text, W, H, s, platform):
    """撕纸感·上下分行标题 C：标题下方细撕纸横带的矩形 (x, y, w, h)。"""
    rows = text.split("\\N")
    small = float(it.get("small", 36)) * s * float(it.get("size", 1.0))
    big = float(it.get("big", 66)) * s * float(it.get("size", 1.0))
    left = it.get("pos", "left") == "left"
    x = float(it.get("x", 0.045 if left else 0.955)) * W
    y = float(it.get("y", 0.5)) * H
    y2 = y + (small / 2 + 10 * s if len(rows) > 1 else 0)
    tw = text_width(rows[-1], big, "heavy", platform)
    w = max(int(round(tw + 160 * s)), int(round(480 * s)))
    h = max(2, int(round(TORN_TITLE_LINE_H * s)))
    sx = int(round(x - 8 * s)) if left else int(round(x - w + 8 * s))
    sy = int(round(y2 + big / 2 + 40 * s))
    return sx, sy, w, h


def jinju_layout(it, text, W, H, s, platform, torn=False):
    """金句：整屏正中逐行居中，自动缩字号保证单行不超 0.84W、整块不超 0.62H。
    质感行距 1.42em、上方留奶油短线；撕纸感每行一张暖白便签条（高 1.62em、条间距 30px）。
    ASS 文字与撕纸便签条共用这套结果，保证字始终落在纸条正中。"""
    rows = [r for r in text.split("\\N") if r.strip()] or [text]
    n = len(rows)
    base = SIZE["jinju"] * s * float(it.get("size", 1.0))
    sp = float(it.get("letter_spacing", 0)) * s
    avail_w = JINJU_MAX_W * W
    longest = max(text_width(r, base, "heavy", platform) + max(0, len(r) - 1) * sp for r in rows)
    if torn:
        block_h = n * base * TORN_JINJU_H + (n - 1) * TORN_JINJU_GAP * s
    else:
        block_h = (n - 1) * base * JINJU_LINE_GAP + base
    fit = min(1.0, avail_w / max(1.0, longest), JINJU_MAX_H * H / max(1.0, block_h))
    em = base * fit
    if torn:
        strip_h = em * TORN_JINJU_H
        step = strip_h + TORN_JINJU_GAP * s
        ys = [H / 2.0 + (i - (n - 1) / 2.0) * step for i in range(n)]
        strips = []
        for r, y in zip(rows, ys):
            tw = text_width(r, em, "heavy", platform) + max(0, len(r) - 1) * sp
            w = max(2, int(round(tw + 2 * TORN_JINJU_PAD * s)))
            h = max(2, int(round(strip_h)))
            strips.append((int(round(W / 2.0 - w / 2.0)), int(round(y - h / 2.0)), w, h))
        return {"rows": rows, "em": em, "ys": ys, "strips": strips, "accent_y": None}
    step = em * JINJU_LINE_GAP
    ys = [H / 2.0 + (i - (n - 1) / 2.0) * step for i in range(n)]
    accent_y = ys[0] - 0.46 * em - JINJU_ACCENT_GAP * s - JINJU_ACCENT_H * s
    return {"rows": rows, "em": em, "ys": ys, "strips": [], "accent_y": accent_y}


def jinju_lines(it, text, W, H, s, platform, a=None, torn=False):
    """金句：整屏正中清晰大字。质感＝白色特黑体＋柔和深色投影（单独一层，不糊字）＋上方奶油短线，
    淡入＋97%→100% 轻放大；撕纸感＝深藏青特黑体压在逐行暖白撕纸便签条上，文字随纸条同上滑 24px。"""
    a = a or DEFAULT_ANIM
    lay = jinju_layout(it, text, W, H, s, platform, torn)
    em, rows = lay["em"], lay["rows"]
    start, end = ass_time(float(it["start"])), ass_time(float(it["end"]))
    fs = real_font_size(em, "heavy", platform)
    sp = float(it.get("letter_spacing", 0)) * s
    sp_tag = ("\\fsp%.0f" % sp) if sp else ""
    out = []
    if torn:
        color = ass_color(TORN_INK_HEX)
        for row, y in zip(rows, lay["ys"]):
            pos = "\\an5\\move(%.0f,%.0f,%.0f,%.0f,0,300)%s" % (
                W / 2.0, y + a["item_slide"] * s, W / 2.0, y, fade_tag(a, a["item_fade"]))
            out.append("Dialogue: 1,%s,%s,F_heavy,,0,0,0,,{%s\\fs%.0f\\bord0\\shad0\\1c%s%s}%s" % (
                start, end, pos, fs, color, sp_tag, row))
        return out
    # 质感：上方奶油短线（矢量圆角条，独立一层，与文字同节奏淡入淡出）
    w, h = JINJU_ACCENT_W * s, JINJU_ACCENT_H * s
    ay = lay["accent_y"] + h / 2.0
    bar = rounded_bar(0, 0, w, h, h / 2.0)
    out.append("Dialogue: -1,%s,%s,F_heavy,,0,0,0,,{\\an5\\pos(%.0f,%.0f)%s\\p1\\bord0\\shad0\\1c%s}%s{\\p0}" % (
        start, end, W / 2.0, ay, fade_tag(a, a["key_fade"]), ass_color(JINJU_ACCENT_COLOR), bar))
    color = ass_color(it.get("text_color") or "#FFFFFF")
    grow = "\\fscx97\\fscy97\\t(0,%d,\\fscx100\\fscy100)" % a["grow_in"]
    fade = fade_tag(a, a["key_fade"])
    for row, y in zip(rows, lay["ys"]):
        # 柔和深色投影单独一层（只模糊投影，白字本身保持锐利）
        out.append("Dialogue: 0,%s,%s,F_heavy,,0,0,0,,{\\an5\\pos(%.0f,%.0f)%s%s\\fs%.0f\\bord0\\shad0\\blur%.0f\\1c&H000000&\\1a&H%02X&%s}%s" % (
            start, end, W / 2.0, y + 5 * s, grow, fade, fs, 12 * s, JINJU_SHADOW_A, sp_tag, row))
        out.append("Dialogue: 1,%s,%s,F_heavy,,0,0,0,,{\\an5\\pos(%.0f,%.0f)%s%s\\fs%.0f\\bord0\\shad0\\1c%s%s}%s" % (
            start, end, W / 2.0, y, grow, fade, fs, color, sp_tag, row))
    return out


def push_windows(plan):
    """编号说明卡切场的左→右推进窗口：按段落 start 去重，时长 min(0.45, 段长*0.4)。"""
    pushes, seen = [], set()
    for it in sorted(plan.get("items") or [], key=lambda i: float(i.get("start", 0))):
        if (it.get("_style") or it.get("style")) not in ("编号说明卡", "编号卡", "灰绿编号卡"):
            continue
        s = round(float(it["start"]), 3)
        if s in seen:
            continue
        seen.add(s)
        d = min(0.45, max(0.2, (float(it["end"]) - s) * 0.4))
        pushes.append((s, round(s + d, 3)))
    return pushes


def image_layers(plan, offset, W, H, framed=None):
    """图片素材层：返回 (叠加段列表, 去重后的图片路径列表)。

    每个「居中图片」段落把图片作为额外 -i 输入（同一路径复用一路），
    等比缩到 image_scale*W 宽、不超过 image_max_h*H 高，严格居中叠加在段落时间窗内。
    framed：撕纸感下由 torn_framed_images 预合成的「撕纸纸衬＋图片」PNG 映射
    （原图绝对路径 → (合成图路径, 宽, 高)），有映射时直接用合成图与合成尺寸。
    """
    out, paths = [], []
    for it in sorted(plan.get("items") or [], key=lambda i: float(i.get("start", 0))):
        if it.get("kind") != "image" or not it.get("image"):
            continue
        p = os.path.abspath(it["image"])
        src = framed[p][0] if (framed and p in framed) else p
        if src not in paths:
            paths.append(src)
        idx = offset + paths.index(src)
        if framed and p in framed:
            out.append((idx, float(it["start"]), float(it["end"]), framed[p][1], framed[p][2]))
            continue
        iw0, ih0 = Image.open(p).size
        w = W * float(it.get("image_scale", 0.60))
        h = ih0 * (w / iw0)
        max_h = H * float(it.get("image_max_h", 0.72))
        if h > max_h:
            h, w = max_h, iw0 * (max_h / ih0)
        iw, ih = int(round(w / 2) * 2), int(round(h / 2) * 2)
        out.append((idx, float(it["start"]), float(it["end"]), iw, ih))
    return out, paths


def video_clips(plan, offset, W, H):
    """「视频讲解」的讲解视频素材层：返回 (叠加段列表, 去重后的视频路径列表)。

    每个「视频讲解」段落把 clip 作为额外 -i 输入（同一路径复用一路），等比缩放
    （contain，不裁切不变形）完整放进文档卡片标题栏下方的内容区并居中；
    只在段落 start–end 内显示，段内从视频第 0 秒起播。讲解视频默认静音。
    """
    out, paths, meta = [], [], {}
    exe = None
    fx = VDOC_FX  # 视频讲解卡片占满整屏
    for it in sorted(plan.get("items") or [], key=lambda i: float(i.get("start", 0))):
        if it.get("kind") != "videodoc" or not it.get("clip"):
            continue
        p = os.path.abspath(it["clip"])
        if not os.path.isfile(p):
            continue
        if exe is None:
            exe = get_ffmpeg()
        if p not in meta:
            cd, cw, ch, _ha = probe(exe, p)
            meta[p] = (cd, cw, ch)
        if p not in paths:
            paths.append(p)
        idx = offset + paths.index(p)
        s, e = float(it["start"]), float(it["end"])
        dw = int(round(W * float(fx["doc"]) / 2) * 2)
        dh = int(round(H * float(fx["doc_h"]) / 2) * 2)
        dx, dy = int(round((W - dw) / 2)), int(round(H * float(fx["doc_y"])))
        tbh = int(round(DOC_TITLE_H * dh))
        pad = int(round(CLIP_PAD * H / 1080.0))
        vx, vy, vw, vh = dx + pad, dy + tbh + pad, dw - 2 * pad, dh - tbh - 2 * pad
        cd, cw, ch = meta[p]
        scale = min(vw / float(cw), vh / float(ch))
        ow = max(2, int(round(cw * scale / 2) * 2))
        oh = max(2, int(round(ch * scale / 2) * 2))
        ox = vx + (vw - ow) // 2
        oy = vy + (vh - oh) // 2
        out.append({"idx": idx, "s": s, "e": e, "x": ox, "y": oy, "w": ow, "h": oh, "dur": cd})
    return out, paths


# ---------- 撕纸感风格包：纸面几何与毛边纹理（1920×1080 基准，按高度等比缩放） ----------
TORN_PAPER = (247, 244, 238)   # 暖白纸 #F7F4EE
TORN_CREAM = (241, 230, 216)   # 米白纸 #F1E6D8
# 撕纸感专用几何（与 references/style_packs.md §2–4 及定稿预览图逐项对齐）
TORN_DOC_BOX = (192, 148, 1728, 929)       # 显示md文档：左/右/下缘撕边、顶边直
TORN_DOC_TITLE_H = 74                      # 矮标题栏高度
TORN_VDOC_BOX = (60, 132, 1800, 948)       # 视频讲解纸照片：仅左右缘撕边、上下齐平
TORN_PIP_DOC = (1536, 660, 269)            # 显示md文档右下圆窗（x, y, 直径）
TORN_PIP_VDOC = (1560, 680, 269)           # 视频讲解右下圆窗
TORN_ENDING_CIRCLE = (960, 573, 640)       # 结尾居中圆头像（cx, cy, 直径）
TORN_FACE_VIEW = 820                       # 圆形人物统一取景边长
TORN_FACE_CENTER = (805, 470)              # 圆形人物统一人脸中心
# 撕纸感·说明文字 A（便签纸条）：每行一张暖白撕纸小纸条，左右撕边、贴合文字
TORN_INK = (42, 47, 76)                    # 纸面上的深藏青字 #2A2F4C
TORN_INK_HEX = "#2A2F4C"
TORN_NOTE_PAD = 42                         # 便签纸条左右留白（1080p 基准）
TORN_NOTE_H = 1.9                          # 便签纸条高 = 字号 × 1.9 + 16
# 撕纸感·上下分行标题 C（撕纸横线）：标题下方一条细撕纸横带
TORN_TITLE_LINE_H = 28                     # 横带高度（1080p 基准）
# 撕纸感·居中图片 A（拍立得纸衬）：图片贴在四边撕边的暖白纸上
TORN_IMG_MARGINS = (40, 40, 40, 76)        # 左 / 右 / 上 / 下 留白（1080p 基准）
TORN_IMG_TOP_SAFE = 130                    # 纸衬顶边不压进顶部进度条（1080p 基准）
# 撕纸感·固定口播条：白字保持＋柔和投影；文字前加一个四边撕纸的笔记本纸张小图标，不再画底部撕纸细线
CAPTION_ICON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "assets", "caption_notebook_torn.png")
CAPTION_ICON_W = 42                        # 图标宽（1080p 基准，随字高同比缩放）
CAPTION_ICON_H = 52                        # 图标高（1080p 基准）
CAPTION_ICON_GAP = 13                      # 图标与文字间距（1080p 基准）
TORN_CAPTION_SHADOW_A = 150                # 白字柔和深色投影透明度（0–255）
# 金句（整屏正中清晰大字）：质感＝压暗 0.42＋轻模糊 1.2、白字特黑体＋奶油短线；撕纸感＝压暗 0.55＋模糊 4.0、逐行暖白撕纸便签条＋深藏青字
JINJU_MAX_W = 0.84                         # 单行文字最大宽（占画面宽），超出自动缩字号
JINJU_MAX_H = 0.62                         # 文字块最大高（占画面高）
JINJU_LINE_GAP = 1.42                      # 质感行距 = 字号 × 1.42
JINJU_ACCENT_W = 76                        # 质感·文字上方奶油短线宽（1080p 基准）
JINJU_ACCENT_H = 6                         # 短线高
JINJU_ACCENT_GAP = 64                      # 短线底边距首行字视觉顶边
JINJU_ACCENT_COLOR = "#F7EBCB"             # 奶油色（与说明文字/上下分行标题同色）
JINJU_DIM_QUALITY = 0.42                   # 质感底幕：画面亮度保留比例
JINJU_BLUR_QUALITY = 1.2                   # 质感底幕：轻模糊 sigma（1080p 基准）
JINJU_DIM_TORN = 0.55                      # 撕纸感底幕：画面亮度保留比例
JINJU_BLUR_TORN = 4.0                      # 撕纸感底幕：模糊 sigma（1080p 基准）
JINJU_SHADOW_A = 0x84                      # 质感白字柔和深色投影透明度（0x00 不透明–0xFF 全透明）
TORN_JINJU_PAD = 64                        # 撕纸感·金句便签条左右留白（1080p 基准）
TORN_JINJU_H = 1.62                        # 便签条高 = 字号 × 1.62
TORN_JINJU_GAP = 30                        # 相邻便签条间距（1080p 基准）
TORN_JINJU_AMP = 0.9                       # 便签条左右撕边幅度


def _torn_noise(h, w, scale, amp, seed):
    r = np.random.default_rng(seed)
    small = r.normal(0, 1, (max(2, h // scale), max(2, w // scale))).astype(np.float32)
    img = Image.fromarray(((small + 3) / 6 * 255).clip(0, 255).astype(np.uint8))
    img = img.resize((w, h), Image.Resampling.BICUBIC)
    return (np.array(img, dtype=np.float32) / 255.0 - 0.5) * 2 * amp


def _torn_edge(length, base, seed=0, amp=1.0, sign=1):
    r = np.random.default_rng(seed)
    x = np.arange(length, dtype=np.float64)
    y = np.full(length, base, dtype=np.float64)
    for freq, a in [(1.7, 5.0), (4.3, 3.2), (11.0, 2.0), (29.0, 1.0)]:
        y += a * amp * np.sin(2 * math.pi * freq * x / max(1, length) + r.uniform(0, 2 * math.pi))
    fine = np.convolve(r.normal(0, 1.0, length), np.array([0.25, 0.5, 0.25]), mode="same")
    y += fine * 1.7 * amp
    spikes = r.choice([-1, 0, 1], size=length, p=[0.009, 0.982, 0.009])
    y += sign * spikes * r.uniform(2.0, 4.0, length) * amp
    return y


def _torn_surface(w, h, base=TORN_PAPER, seed=1):
    """暖白纸纹理：纸浆颗粒＋柔和折痕。"""
    r = np.random.default_rng(seed + 900)
    yy, xx = np.mgrid[0:h, 0:w]
    arr = np.zeros((h, w, 3), dtype=np.float32)
    arr[..., 0], arr[..., 1], arr[..., 2] = base
    grain = r.normal(0, 1.7, (h, w)).astype(np.float32)
    pulp = (_torn_noise(h, w, 18, 2.6, seed + 11) + _torn_noise(h, w, 60, 4.6, seed + 22)
            + _torn_noise(h, w, 160, 3.4, seed + 33))
    warp = _torn_noise(h, w, 90, 6.0, seed + 44)
    cr = _torn_noise(h, w, 70, 5.2, seed + 55) * np.cos((xx * 0.004 + yy * 0.012) + warp * 0.25)
    arr += (grain + pulp + cr)[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _torn_patch(w, h, edges, base, seed, pad=16, amp=1.0):
    """生成带指定撕边的 RGBA 纸片，返回 (含 pad 的纸片, pad)。amp 控制毛边幅度。"""
    ph, pw = h + 2 * pad, w + 2 * pad
    yy, xx = np.mgrid[0:ph, 0:pw]
    left = np.zeros(ph) if "left" not in edges else _torn_edge(ph, pad, seed + 1, amp=amp, sign=1)
    right = np.full(pw, pw - 1) if "right" not in edges else _torn_edge(ph, pw - 1 - pad, seed + 2, amp=amp, sign=-1)
    top = np.zeros(pw) if "top" not in edges else _torn_edge(pw, pad, seed + 3, amp=amp, sign=1)
    bot = np.full(pw, ph - 1) if "bottom" not in edges else _torn_edge(pw, ph - 1 - pad, seed + 4, amp=amp, sign=-1)
    # 未撕的边对齐到「预期矩形」的边界（patch 的 pad 处），避免纸面整体外扩 pad 像素：
    # 如显示md文档顶边应正好在 y=148、视频讲解纸照片顶边应正好在 y=132。
    L = left[yy] if "left" in edges else pad
    R = right[yy] if "right" in edges else pad + w - 1
    T = top[xx] if "top" in edges else pad
    B = bot[xx] if "bottom" in edges else pad + h - 1
    alpha = np.where((xx >= L) & (xx <= R) & (yy >= T) & (yy <= B), 1.0, 0.0)
    edge_d = np.minimum.reduce([
        np.where("left" in edges, np.clip((xx - L) / 14, 0, 1), 1),
        np.where("right" in edges, np.clip((R - xx) / 14, 0, 1), 1),
        np.where("top" in edges, np.clip((yy - T) / 14, 0, 1), 1),
        np.where("bottom" in edges, np.clip((B - yy) / 14, 0, 1), 1)])
    tex = np.array(_torn_surface(pw, ph, base, seed), dtype=np.float32)
    tex += (-7.0 * (1 - edge_d))[..., None]
    patch = Image.fromarray(np.dstack([np.clip(tex, 0, 255), alpha * 255]).astype(np.uint8), "RGBA")
    r = np.random.default_rng(seed + 77)
    fib = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fib)
    for x in range(0, pw, 2):
        if "bottom" in edges and r.random() < 0.4:
            c = int(r.integers(226, 252))
            fd.line([(x, bot[x]), (x + r.uniform(-2, 2), bot[x] + r.uniform(1, 4))],
                    fill=(c, c - 3, c - 7, int(r.integers(60, 145))), width=1)
        if "top" in edges and r.random() < 0.4:
            c = int(r.integers(226, 252))
            fd.line([(x, top[x]), (x + r.uniform(-2, 2), top[x] - r.uniform(1, 4))],
                    fill=(c, c - 3, c - 7, int(r.integers(60, 145))), width=1)
    for y in range(0, ph, 2):
        if "right" in edges and r.random() < 0.4:
            c = int(r.integers(226, 252))
            fd.line([(right[y], y), (right[y] + r.uniform(1, 4), y + r.uniform(-2, 2))],
                    fill=(c, c - 3, c - 7, int(r.integers(60, 145))), width=1)
        if "left" in edges and r.random() < 0.4:
            c = int(r.integers(226, 252))
            fd.line([(left[y], y), (left[y] - r.uniform(1, 4), y + r.uniform(-2, 2))],
                    fill=(c, c - 3, c - 7, int(r.integers(60, 145))), width=1)
    return Image.alpha_composite(patch, fib), pad


def _torn_paste_shadowed(canvas, patch, x, y, shadow=(0, 8, 90)):
    if shadow:
        dx, dy, alpha = shadow
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        layer.alpha_composite(patch, (x, y))
        sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        sh.paste(Image.new("RGBA", canvas.size, (28, 22, 15, alpha)), (0, 0), layer.getchannel("A"))
        sh = sh.filter(ImageFilter.GaussianBlur(10))
        shifted = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        shifted.alpha_composite(sh, (dx, dy))
        canvas.alpha_composite(shifted)
    canvas.alpha_composite(patch, (x, y))


def torn_paper_png(kind, W, H, path):
    """按定稿规格预渲染一段撕纸感的静态纸面 RGBA 覆盖层（全分辨率）。"""
    s = H / 1080.0
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pad = max(4, int(round(16 * s)))
    if kind == "panel_numbered":
        # 编号说明卡新分栏：左侧三分之一是独立悬浮的米白撕纸卡，四边撕边
        x0, y0, pw, ph = numbered_panel_layout(W, H)["card"]
        patch, off = _torn_patch(pw, ph, {"left", "right", "top", "bottom"}, TORN_CREAM, 31, pad=pad)
        _torn_paste_shadowed(canvas, patch, x0 - off, y0 - off,
                             shadow=(int(round(12 * s)), int(round(10 * s)), 105))
    elif kind == "emphasis":
        # 中央 80% 缩幅亮画面左右撕纸毛边＋细白纸衬边；外围压暗 55%，中央留空露出亮画面
        x0, x1 = int(round(0.10 * W)), int(round(0.90 * W))
        y0, y1 = int(round(0.10 * H)), int(round(0.90 * H))
        dark = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dd = ImageDraw.Draw(dark)
        dd.rectangle((0, 0, W, y0), fill=(0, 0, 0, 140))
        dd.rectangle((0, y1, W, H), fill=(0, 0, 0, 140))
        dd.rectangle((0, y0, x0, y1), fill=(0, 0, 0, 140))
        dd.rectangle((x1, y0, W, y1), fill=(0, 0, 0, 140))
        canvas.alpha_composite(dark)
        bp = max(8, int(round(18 * s)))
        ew = max(4, int(round(14 * s)))
        ph, pw = (y1 - y0) + 2 * bp, (x1 - x0) + 2 * bp
        L = _torn_edge(ph, bp, seed=61, sign=1)
        R = _torn_edge(ph, pw - 1 - bp, seed=62, sign=-1)
        yy, xx = np.mgrid[0:ph, 0:pw]
        tex = np.array(_torn_surface(pw, ph, TORN_PAPER, 73), dtype=np.uint8)
        left_band = (xx >= L[yy] - ew) & (xx <= bp)
        right_band = (xx >= pw - 1 - bp) & (xx <= R[yy] + ew)
        b_alpha = np.where(left_band | right_band, 255, 0).astype(np.uint8)
        backing = Image.fromarray(np.dstack([tex, b_alpha]), "RGBA")
        r = np.random.default_rng(74)
        fd = ImageDraw.Draw(backing)
        for y in range(4, ph - 4, 3):
            c = 240
            if r.random() < 0.35:
                fd.line([(L[y], y), (L[y] - r.uniform(1, 4), y + r.uniform(-2, 2))],
                        fill=(c, c - 4, c - 10, 130), width=1)
            if r.random() < 0.35:
                fd.line([(R[y], y), (R[y] + r.uniform(1, 4), y + r.uniform(-2, 2))],
                        fill=(c, c - 4, c - 10, 130), width=1)
        _torn_paste_shadowed(canvas, backing, x0 - bp, y0 - bp,
                             shadow=(0, int(round(6 * s)), 70))
    elif kind == "ending":
        canvas = _torn_surface(W, H, TORN_CREAM, 82).convert("RGBA")
    elif kind == "mddoc":
        canvas = _torn_surface(W, H, TORN_CREAM, 92).convert("RGBA")
        dx0, dy0, dx1, dy1 = TORN_DOC_BOX
        dx0, dx1 = int(round(dx0 * W / 1920.0)), int(round(dx1 * W / 1920.0))
        dy0, dy1 = int(round(dy0 * s)), int(round(dy1 * s))
        patch, off = _torn_patch(dx1 - dx0, dy1 - dy0, {"left", "right", "bottom"},
                                 TORN_PAPER, 93, pad=pad)
        _torn_paste_shadowed(canvas, patch, dx0 - off, dy0 - off,
                             shadow=(int(round(8 * s)), int(round(10 * s)), 95))
        tbh = int(round(TORN_DOC_TITLE_H * s))
        # 标题栏与分隔线按纸片 alpha 裁切，跟随左右撕边，不溢出到纸外
        tbar = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        td = ImageDraw.Draw(tbar)
        td.rectangle((dx0, dy0, dx1, dy0 + tbh), fill=(240, 238, 234, 240))
        td.line((dx0, dy0 + tbh, dx1, dy0 + tbh), fill=(185, 182, 175, 140), width=max(1, int(round(s))))
        paper_mask = Image.new("L", (W, H), 0)
        paper_mask.paste(patch.getchannel("A"), (dx0 - off, dy0 - off))
        ta = np.minimum(np.array(tbar.getchannel("A")), np.array(paper_mask))
        tbar.putalpha(Image.fromarray(ta.astype(np.uint8)))
        canvas.alpha_composite(tbar)
    elif kind == "videodoc":
        canvas = _torn_surface(W, H, TORN_PAPER, 102).convert("RGBA")
        px0, py0, pw, ph = TORN_VDOC_BOX
        px0 = int(round(px0 * W / 1920.0))
        pw = int(round(pw * W / 1920.0))
        py0 = int(round(py0 * s))
        ph = max(2, H - py0)
        patch, off = _torn_patch(pw, ph, {"left", "right"}, TORN_PAPER, 93, pad=pad)
        _torn_paste_shadowed(canvas, patch, px0 - off, py0 - off,
                             shadow=(int(round(8 * s)), int(round(10 * s)), 100))
    canvas.save(path)
    return path


def _torn_platform():
    return "darwin" if sys.platform == "darwin" else "win32" if sys.platform.startswith("win") else "linux"


def _torn_strip_png(W, H, path, sx, sy, sw, sh, edges, base, seed, shadow, s, amp=1.0):
    """单张撕纸条（说明文字便签条 / 标题下划横带）：全画幅 RGBA 覆盖层。"""
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pad = max(4, int(round(16 * s)))
    patch, off = _torn_patch(sw, sh, edges, base, seed, pad=pad, amp=amp)
    _torn_paste_shadowed(canvas, patch, sx - off, sy - off, shadow=shadow)
    canvas.save(path)
    return path


def _caption_icon_png(W, H, path, src, x, y, w, h, scale):
    """撕纸感固定口播条：把高清撕纸笔记本图标缩放、加柔和投影后放到全画幅透明图层。"""
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    icon = Image.open(src).convert("RGBA").resize((max(1, int(w)), max(1, int(h))),
                                                 Image.Resampling.LANCZOS)
    # 柔和深色投影，和样图保持一致（按 1080p 基准缩放）
    sh = Image.new("RGBA", icon.size, (0, 0, 0, 0))
    sh.putalpha(icon.getchannel("A").point(lambda a: int(a * 0.68)))
    sx = int(round(x)) + max(1, int(round(3 * scale)))
    sy = int(round(y)) + max(1, int(round(4 * scale)))
    canvas.alpha_composite(sh, (sx, sy))
    canvas = canvas.filter(ImageFilter.GaussianBlur(max(1.0, 3.0 * scale)))
    canvas.alpha_composite(icon, (int(round(x)), int(round(y))))
    canvas.save(path)
    return path


def torn_paper_layers(plan, W, H, work):
    """为撕纸感各样式段生成纸面 PNG，返回 [(start, end, kind, path), ...]。"""
    out = []
    seen = set()
    for f in plan.get("video_fx", []):
        s, e = float(f["start"]), float(f["end"])
        if f.get("inset"):
            kind = "emphasis"
        elif f.get("circle"):
            kind = "ending"
        elif f.get("doc"):
            # 显示md文档窄卡片与视频讲解满屏卡片共用「文档窗口」效果名，按 doc 宽度区分
            kind = "mddoc" if float(f["doc"]) < 0.95 else "videodoc"
        elif f.get("panel_split") and (s, e) not in seen:
            # 仅编号说明卡段需要左 1/3 的四边撕纸卡
            kinds = set((it.get("_style") for it in plan["items"]
                         if float(it["start"]) == s and float(it["end"]) == e))
            if "编号说明卡" in kinds:
                kind = "panel_numbered"
            else:
                continue
        else:
            continue
        key = (kind, s, e)
        if key in seen:
            continue
        seen.add(key)
        path = os.path.join(work, "torn_%s_%d.png" % (kind, len(out)))
        torn_paper_png(kind, W, H, path)
        out.append((s, e, kind, path))
    # 固定口播条的撕纸笔记本图标、说明文字 A（便签纸条）与上下分行标题 C（撕纸横线）：按条目逐张生成
    platform, s = _torn_platform(), H / 1080.0
    for it in sorted(plan.get("items") or [], key=lambda i: float(i.get("start", 0))):
        style, kind = it.get("_style"), it.get("kind")
        text = clean(it.get("text") or "")
        if not text:
            continue
        if style == "固定口播条" and kind == "caption":
            lay = torn_caption_icon_layout(it, plan, W, H, s, platform)
            path = os.path.join(work, "torn_caption_icon_%d.png" % len(out))
            _caption_icon_png(W, H, path, CAPTION_ICON, lay["icon_x"], lay["icon_y"],
                              lay["icon_w"], lay["icon_h"], lay["scale"])
            out.append((float(it["start"]), float(it["end"]), "caption_icon", path))
        elif style == "说明文字" and kind == "emphasis":
            infos, _, em, start, end = emphasis_layout(it, text, W, H, s, platform)
            dot = it.get("bullet", "· ")
            for info in infos:
                sx, sy, sw, sh = torn_note_rect(info, em, s, platform, dot)
                path = os.path.join(work, "torn_note_%d.png" % len(out))
                _torn_strip_png(W, H, path, sx, sy, sw, sh, {"left", "right"}, TORN_PAPER,
                                210 + 7 * len(out), (0, int(round(7 * s)), 85), s)
                out.append((info["t"], end, "note_strip", path))
        elif style == "金句" and kind == "jinju":
            lay = jinju_layout(it, text, W, H, s, platform, True)
            for i, (sx, sy, sw, sh) in enumerate(lay["strips"]):
                path = os.path.join(work, "torn_jinju_%d.png" % len(out))
                _torn_strip_png(W, H, path, sx, sy, sw, sh, {"left", "right"}, TORN_PAPER,
                                831 + 7 * i, (0, int(round(8 * s)), 105), s, amp=TORN_JINJU_AMP)
                out.append((float(it["start"]), float(it["end"]), "jinju_strip", path))
        elif style == "上下分行标题" and kind == "title2":
            sx, sy, sw, sh = torn_title_line_rect(it, text, W, H, s, platform)
            path = os.path.join(work, "torn_titleline_%d.png" % len(out))
            _torn_strip_png(W, H, path, sx, sy, sw, sh, {"left", "right"}, TORN_PAPER,
                            333, (0, int(round(6 * s)), 80), s)
            out.append((float(it["start"]), float(it["end"]), "title_line", path))
    return out


def torn_framed_images(plan, W, H, work):
    """撕纸感·居中图片 A：图片贴在四边撕边的暖白纸衬上（左/右/上 40、下 76，带投影）。
    返回 {原图绝对路径: (合成图路径, 宽, 高)}，供 image_layers 直接叠加。"""
    s = H / 1080.0
    out = {}
    for it in sorted(plan.get("items") or [], key=lambda i: float(i.get("start", 0))):
        if it.get("kind") != "image" or not it.get("image"):
            continue
        p = os.path.abspath(it["image"])
        if p in out:
            continue
        iw0, ih0 = Image.open(p).size
        w = W * float(it.get("image_scale", 0.60))
        h = ih0 * (w / iw0)
        # 纸衬总高 = 图片高 + 上 40 + 下 76；顶边不得压进顶部进度条，据此收紧图片高度上限
        margin_v = (TORN_IMG_MARGINS[2] + TORN_IMG_MARGINS[3]) * s
        max_h = min(H * float(it.get("image_max_h", 0.72)), H - 2 * TORN_IMG_TOP_SAFE * s - margin_v)
        if h > max_h:
            h, w = max_h, iw0 * (max_h / ih0)
        iw, ih = int(round(w / 2) * 2), int(round(h / 2) * 2)
        im = Image.open(p).convert("RGB").resize((iw, ih), Image.Resampling.LANCZOS)
        ml, mr, mt, mb = [int(round(v * s)) for v in TORN_IMG_MARGINS]
        pw, ph = iw + ml + mr, ih + mt + mb
        pad = max(4, int(round(16 * s)))
        patch, off = _torn_patch(pw, ph, {"left", "right", "top", "bottom"}, TORN_PAPER,
                                 410 + 7 * len(out), pad=pad)
        sp = int(round(40 * s))  # 画布四周留白，容纳投影
        canvas = Image.new("RGBA", (pw + 2 * sp, ph + 2 * sp), (0, 0, 0, 0))
        _torn_paste_shadowed(canvas, patch, sp - off, sp - off,
                             shadow=(0, int(round(10 * s)), 100))
        canvas.paste(im, (sp + ml, sp + mt))
        path = os.path.join(work, "torn_img_%d.png" % len(out))
        canvas.save(path)
        out[p] = (path, canvas.size[0], canvas.size[1])
    return out


def _torn_face_ge_eq(dia, s):
    """圆形透明蒙版表达式（居中于输入块）。"""
    r = dia / 2.0
    return "r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='if(lte(pow(X-%.1f,2)+pow(Y-%.1f,2),%.1f),255,0)'" % (r, r, r * r)


def _torn_face_crop(W, H, dia, s, cx_frac=None, cy_frac=None):
    """以人脸中心裁 TORN_FACE_VIEW 见方，再缩到 dia×dia；cx_frac/cy_frac 可微调取景中心。"""
    view = int(round(min(TORN_FACE_VIEW * s, W, H) / 2) * 2)
    cx = W * (float(cx_frac) if cx_frac is not None else TORN_FACE_CENTER[0] / 1920.0)
    cy = H * (float(cy_frac) if cy_frac is not None else TORN_FACE_CENTER[1] / 1080.0)
    x0 = min(max(0, int(round(cx - view / 2))), W - view)
    y0 = min(max(0, int(round(cy - view / 2))), H - view)
    d = max(2, int(round(dia / 2) * 2))
    return view, x0, y0, d


def video_fx_chain(plan, W, H, img_offset=2, clips=None, a=None, torn=False, papers=None, paper_offset=0,
                   framed=None, hook=None):
    """画面处理：shift 整体右移（占画面宽的比例），dim 压暗（保留的亮度比例），
    circle 把人物裁成圆形居中（直径占画面高的比例，四周铺 circle_bg 底色），
    inset 把当前画面等比缩小、在整个画面严格居中（左右与垂直均居中），叠在压暗到 inset_dim 的原画面上（不用底色填充）。
    「居中图片」的图片素材层在压暗等处理之后叠加，图片本身不被压暗。
    所有画面层用「淡入淡出壳」过渡：只淡叠加层，不淡主画面人物。

    返回 (滤镜链, 最后一路的标签)；没有需要处理的时间段时返回 (None, None)。
    """
    a = a or DEFAULT_ANIM
    shifts, dims, circles, insets, docs, quotes, panels = {}, {}, [], [], [], [], []
    for f in plan.get("video_fx", []):
        if f.get("shift"):
            shifts.setdefault(round(float(f["shift"]), 3), []).append(f)
        if f.get("dim"):
            dims.setdefault(round(float(f["dim"]), 3), []).append(f)
        if f.get("circle"):
            circles.append(f)
        if f.get("inset"):
            insets.append(f)
        if f.get("doc"):
            docs.append(f)
        if f.get("quote"):
            quotes.append(f)
        if f.get("panel_split"):
            panels.append(f)
    # 编号说明卡切场窗口（卡片/文字与整张分栏画面的推入时长）
    pushes = push_windows(plan)
    imgs, _ = image_layers(plan, img_offset, W, H, framed)
    if not shifts and not dims and not circles and not insets and not panels and not imgs and not docs \
            and not papers and not hook and not quotes:
        return None, None
    if torn:
        circles, insets, docs = [], [], []

    chain, last, n = "", "0:v", 0
    if hook:
        # 钩子：整帧钩子片段（opaque H.264，30fps）在片头叠加，入场 0.20s 淡入、结束前 0.30s 淡出回原片；
        # 只在此处叠一次，后面的字幕细线/纸条与 ASS 字幕仍在它之上
        hi, ht = hook
        chain += ("[%d:v]setpts=PTS-STARTPTS,format=yuva420p,"
                  "fade=t=in:st=0:d=0.20:alpha=1,"
                  "fade=t=out:st=%.3f:d=0.30:alpha=1[hk0];"
                  "[0:v][hk0]overlay=x=0:y=0:enable='between(t,0,%.3f)':eof_action=pass[v0];"
                  % (hi, max(0.0, float(ht) - 0.30), float(ht)))
        last, n = "v0", 1

    def soft_window(from_label, eff_chain, s, e, no_out=False, fin=None, fout=None):
        """给一段画面效果包淡入淡出壳：主链分直通路，效果路整体 alpha 渐入渐出后叠加。
        eff_chain 以 [efN] 为输入、以 [evN] 输出。"""
        nonlocal chain, n
        idx = n
        fin = a["fx_in"] / 1000.0 if fin is None else fin
        fout = a["fx_out"] / 1000.0 if fout is None else fout
        d = max(0.02, e - s)
        # 只把段内帧送进 RGBA 淡变，避免全片逐帧转换拖慢渲染
        fade = (f"trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS,"
                f"format=rgba,fade=t=in:st=0:d={fin:.3f}:alpha=1")
        if not no_out:
            fade += f",fade=t=out:st={max(0.0, d - fout):.3f}:d={fout:.3f}:alpha=1"
        fade += f",setpts=PTS+{s:.3f}/TB"
        chain += (f"[{from_label}]split=2[pl{idx}][ef{idx}];"
                  f"{eff_chain}"
                  f"[ev{idx}]{fade}[ea{idx}];"
                  f"[pl{idx}][ea{idx}]overlay=0:0:enable='between(t,{s:.3f},{e:.3f})':eof_action=pass[v{idx}];")
        n = idx + 1
        return f"v{idx}"
    # 编号说明卡新分栏：左 1/3 卡片由 ASS（质感）/撕纸纸片（撕纸感）绘制；
    # 这里把原片等比 cover 到右 2/3 视频窗，四周铺暖灰（质感）/米色（撕纸感）画布底色，
    # 整张分栏画面在切场时从左→右推入。
    sf = H / 1080.0
    for f in panels:
        s, e = float(f["start"]), float(f["end"])
        d = max(0.02, e - s)
        idx = n
        lay = numbered_panel_layout(W, H)
        vx, vy, vw, vh = lay["video"]
        # cover：等比放大到刚好铺满视频窗，再居中裁切（不改原片文件）
        sc = max(vw / float(W), vh / float(H))
        sw = max(vw, int(math.ceil(W * sc / 2.0)) * 2)
        sh = max(vh, int(math.ceil(H * sc / 2.0)) * 2)
        cx = (sw - vw) // 2
        cy = (sh - vh) // 2
        bg = PANEL_BG_TORN if torn else PANEL_BG_QUALITY
        bgname = "0x" + bg.lstrip("#")
        q_r, q_g, q_b = (int(bg[i:i + 2], 16) for i in (1, 3, 5))
        branch = (f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS,"
                  f"scale={sw}:{sh}:flags=lanczos,setsar=1,crop={vw}:{vh}:{cx}:{cy},"
                  f"pad={W}:{H}:{vx}:{vy}:color={bgname},format=rgb24[pp{idx}];")
        # 视频窗四角圆角：裁出四个角，用画布底色盖住圆角外的部分
        rad = max(0, int(round(PANEL_VIDEO_RADIUS * sf)))
        if rad > 1:
            x0, y0, x1, y1 = vx, vy, vx + vw, vy + vh
            corners = [(x0, y0, rad, rad), (x1 - rad, y0, 0, rad),
                       (x0, y1 - rad, rad, 0), (x1 - rad, y1 - rad, 0, 0)]
            branch += f"[pp{idx}]split=5[pm{idx}]" + "".join(f"[pk{idx}_{j}]" for j in range(1, 5)) + ";"
            prev = f"pm{idx}"
            for j, (ax, ay, ccx, ccy) in enumerate(corners, 1):
                branch += (f"[pk{idx}_{j}]crop={rad}:{rad}:{ax}:{ay},format=rgba,"
                           f"geq=r='{q_r}':g='{q_g}':b='{q_b}':"
                           f"a='if(gte(pow(X-{ccx},2)+pow(Y-{ccy},2),{rad * rad}),255,0)'[pra{idx}_{j}];")
                branch += f"[{prev}][pra{idx}_{j}]overlay=x={ax}:y={ay}:eof_action=pass[pro{idx}_{j}];"
                prev = f"pro{idx}_{j}"
            out_label = prev
        else:
            out_label = f"pp{idx}"
        fout = a["fx_out"] / 1000.0
        branch += (f"[{out_label}]format=rgba,"
                   f"fade=t=out:st={max(0.0, d - fout):.3f}:d={fout:.3f}:alpha=1,"
                   f"setpts=PTS+{s:.3f}/TB[pf{idx}];")
        push = next(((ps, pe) for ps, pe in pushes if abs(ps - s) < 1e-6), None)
        if push:
            ps, pe = push
            pd = max(0.02, pe - ps)
            xexpr = f"'-{W}*(1-min(1,max(0,(t-{ps:.3f})/{pd:.3f})))'"
        else:
            xexpr = "0"
        chain += branch
        chain += (f"[{last}][pf{idx}]overlay=x={xexpr}:y=0:enable='between(t,{s:.3f},{e:.3f})':"
                  f"eof_action=pass[v{idx}];")
        last, n = f"v{idx}", idx + 1
    for dx, lst in shifts.items():
        # 段首缓入、段尾缓出，推进窗口内用 0→1 缓动把右移量一起带过去，避免硬跳位
        ease = a["shift_ease"]
        factor = "0"
        for f in sorted(lst, key=lambda x: float(x["start"])):
            fs, fe = float(f["start"]), float(f["end"])
            seg = "min(1,max(0,min((t-%.3f)/%.3f,(%.3f-t)/%.3f)))" % (fs, ease, fe, ease)
            factor = "if(between(t,%.3f,%.3f),%s,%s)" % (fs, fe, seg, factor)
        for ps, pe in pushes:
            factor = "if(between(t,%.3f,%.3f),(t-%.3f)/%.3f,%s)" % (ps, pe, ps, pe - ps, factor)
        chain += "[%s]split=2[b%d][t%d];[b%d][t%d]overlay=x='%.1f*(%s)':y=0:eof_action=repeat[v%d];" % (
            last, n, n, n, n, dx * W, factor, n)
        last, n = "v%d" % n, n + 1
    for k, lst in dims.items():
        for f in sorted(lst, key=lambda x: float(x["start"])):
            s, e = float(f["start"]), float(f["end"])
            eff = ("[ef%d]colorchannelmixer=rr=%.2f:gg=%.2f:bb=%.2f:"
                   "enable='between(t,%.3f,%.3f)'[ev%d];" % (n, k, k, k, s, e, n))
            last = soft_window(last, eff, s, e)
    for f in quotes:
        # 金句底幕：全屏压暗＋轻模糊衬托正中大字（质感 0.42/1.2，撕纸感 0.55/4.0；模糊按分辨率等比）
        s, e = float(f["start"]), float(f["end"])
        k = JINJU_DIM_TORN if torn else JINJU_DIM_QUALITY
        sig = (JINJU_BLUR_TORN if torn else JINJU_BLUR_QUALITY) * (H / 1080.0)
        eff = ("[ef%d]gblur=sigma=%.2f,colorchannelmixer=rr=%.2f:gg=%.2f:bb=%.2f:"
               "enable='between(t,%.3f,%.3f)'[ev%d];" % (n, sig, k, k, k, s, e, n))
        last = soft_window(last, eff, s, e)
    for c in circles:
        s, e = float(c["start"]), float(c["end"])
        dia = int(round(min(float(c["circle"]) * H, W, H)))
        r = dia / 2.0
        cx = min(max(float(c.get("circle_x", 0.5)) * W, r), W - r)
        cy = min(max(float(c.get("circle_y", 0.5)) * H, r), H - r)
        x0, y0 = int(round(cx - r)), int(round(cy - r))
        bg = "#" + str(c.get("circle_bg") or "#BABBA1").lstrip("#")
        dim = c.get("circle_dim")
        dim_tag = ""
        if dim:
            k = float(dim)
            dim_tag = "colorchannelmixer=rr=%.2f:gg=%.2f:bb=%.2f," % (k, k, k)
        # 撕纸感：圆头像入场轻放大（0.94→1.0）；质感保持原尺寸
        portrait_scale = ""
        if a["fx_shift_y"]:
            portrait_scale = (",scale=w='2*floor(iw*(0.94+0.06*min(1,t/0.4))/2)':"
                              "h='2*floor(ih*(0.94+0.06*min(1,t/0.4))/2)':eval=frame")
        idx = n
        # 只裁剪结尾这一小段，再还原到主时间线上叠加，避免整片做 geq 运算；结尾只入场不出场
        eff = ("[0:v]trim=start=%.3f:end=%.3f,setpts=PTS-STARTPTS,"
               "crop=%d:%d:%d:%d,scale=%d:%d,%sformat=rgba,"
               "geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='if(lte(pow(X-%.1f,2)+pow(Y-%.1f,2),%.1f),255,0)'%s[c%d];"
               "[c%d]setpts=PTS+%.3f/TB[cs%d];"
               "[ef%d]drawbox=x=0:y=0:w=iw:h=ih:color=%s@1:t=fill[b%d];"
               "[b%d][cs%d]overlay=x=(W-w)/2:y=(H-h)/2:enable='between(t,%.3f,%.3f)'[ev%d];") % (
            s, e, dia, dia, x0, y0, dia, dia, dim_tag, r, r, r * r, portrait_scale, idx,
            idx, s, idx, idx, bg, idx, idx, idx, s, e, idx)
        last = soft_window(last, eff, s, e, no_out=True, fin=a["fx_in"] / 1000.0 + 0.10)
    for f in insets:
        s, e = float(f["start"]), float(f["end"])
        k = float(f["inset"])
        sw = int(round(W * k / 2) * 2)
        sh = int(round(H * k / 2) * 2)
        dim = float(f.get("inset_dim") or 0.45)
        z = a["fx_zoom"]
        sm_scale = ("scale=%d:%d" % (sw, sh) if z >= 1.0 else
                    "scale=w='2*floor(%d*(%.3f+(1-%.3f)*min(1,t/0.30))/2)':"
                    "h='2*floor(%d*(%.3f+(1-%.3f)*min(1,t/0.30))/2)':eval=frame" % (sw, z, z, sh, z, z))
        fy = a["fx_shift_y"]
        oy = "(H-h)/2" if not fy else "(H-h)/2+%.1f*(1-min(1,(t-%.3f)/0.30))" % (fy, s)
        idx = n
        # 不用底色填充：原地画面压暗做底，中央再叠一层当前画面（正常亮度、缩到 inset 宽）
        eff = ("[0:v]trim=start=%.3f:end=%.3f,setpts=PTS-STARTPTS,%s[sm%d];"
               "[sm%d]setpts=PTS+%.3f/TB[sms%d];"
               "[ef%d]colorchannelmixer=rr=%.2f:gg=%.2f:bb=%.2f[bi%d];"
               "[bi%d][sms%d]overlay=x=(W-w)/2:y='%s':enable='between(t,%.3f,%.3f)'[ev%d];") % (
            s, e, sm_scale, idx, idx, s, idx, idx, dim, dim, dim, idx, idx, idx, oy, s, e, idx)
        last = soft_window(last, eff, s, e)
    # 显示md文档 / 视频讲解：文档卡片窗口 + 标题栏 + 右上圆形人物小窗。
    # 显示md文档 = 米白满屏底 + 80%宽居中圆角卡片与浅灰细边框；视频讲解 = 满屏卡片（白纸面铺满、无圆角/阴影/外框）。
    # 圆窗从第二路原片输入 [1:v] 取画面，压在卡片右上角（层级最高）；
    # 「显示md文档」正文滚动由 ASS 的 clip+move 完成，「视频讲解」的讲解视频在圆窗之前叠进内容区（圆窗盖住它）。
    clips = clips or []
    def corner_geq(cx, cy, rad, border, rgb):
        """圆角小块：圆角内且非边框处透明露出纸面，圆弧带画浅灰边线，圆角外恢复带阴影的底图。"""
        d2 = f"pow(X-{cx},2)+pow(Y-{cy},2)"
        inside = f"lte({d2},{rad}*{rad})"
        return (f"geq=r='if({inside},{rgb[0]},r(X,Y))'"
                f":g='if({inside},{rgb[1]},g(X,Y))'"
                f":b='if({inside},{rgb[2]},b(X,Y))'"
                f":a='if(gte({d2},({rad}-{border})*({rad}-{border})),255,0)'")

    for f in docs:
        s, e = float(f["start"]), float(f["end"])
        dw = int(round(W * float(f["doc"]) / 2) * 2)
        dh = int(round(H * float(f["doc_h"]) / 2) * 2)
        dx, dy = int(round((W - dw) / 2)), int(round(H * float(f["doc_y"])))
        bg = "#" + str(f.get("doc_bg") or "#F1E6D8").lstrip("#")
        tbh = int(round(DOC_TITLE_H * dh))
        dia = int(round(W * float(f["pip"]) / 2) * 2)
        px = int(round(W * (1 - float(f["pip_right"])) - dia))
        py = int(round(H * float(f["pip_top"])))
        r = dia / 2.0
        border = max(1, int(round(DOC_BORDER * H / 1080.0)))
        off = max(4, int(round(DOC_SHADOW * H / 1080.0)))
        # 圆窗取景中心默认对准人脸，可用内容字段 circle_x / circle_y 微调（与「结尾」一致）
        view = int(round(H * PIP_VIEW / 2) * 2)
        view = min(view, W, H)
        cx, cy = W * float(f.get("circle_x", PIP_FACE_X)), H * float(f.get("circle_y", PIP_FACE_Y))
        x0 = min(max(0, int(round(cx - view / 2))), W - view)
        y0 = min(max(0, int(round(cy - view / 2))), H - view)
        en = f"enable='between(t,{s:.3f},{e:.3f})'"
        # 满屏卡片（「视频讲解」）：白纸面直接铺满整屏，不画米白底、圆角、阴影与外框，
        # 只保留横贯顶部的标题栏淡底与分隔线；「显示md文档」等非满屏预设仍走圆角卡片流程
        full = dx <= 0 and dy <= 0 and dx + dw >= W and dy + dh >= H
        if full:
            parts = [
                f"[ef{n}]drawbox=x=0:y=0:w=iw:h=ih:color=#FFFFFF@1:t=fill:{en}[mp{n}];",
                f"[mp{n}]drawbox=x=0:y=0:w=iw:h={tbh}:color={DOC_LINE}@{DOC_TITLE_A}:t=fill:{en}[mt{n}];",
                f"[mt{n}]drawbox=x=0:y={tbh}:w=iw:h={border}:color={DOC_LINE}@{DOC_LINE_A}:t=fill:{en}[ms{n}];",
            ]
            prev = f"ms{n}"
        else:
            rad = max(4, int(round(DOC_RADIUS * H / 1080.0)))
            # 四角圆角块：圆心 (cx,cy) 在角块内的坐标，角块内容取自带阴影的底图
            corners = [(dx, dy, rad, rad), (dx + dw - rad, dy, 0, rad),
                       (dx, dy + dh - rad, rad, 0), (dx + dw - rad, dy + dh - rad, 0, 0)]
            # 阴影：与纸面同圆角形状的一级浅灰投影，向左上偏移（更小）；
            # 先画阴影矩形，再用 4 个米白圆角块把阴影四角削圆，最后才铺纸面与纸面圆角块
            sx, sy = dx - off, dy - off
            scorners = [(sx, sy, rad, rad), (sx + dw - rad, sy, 0, rad),
                        (sx, sy + dh - rad, rad, 0), (sx + dw - rad, sy + dh - rad, 0, 0)]
            parts = [
                f"[ef{n}]drawbox=x=0:y=0:w=iw:h=ih:color={bg}@1:t=fill:{en}[dbg{n}];",
                f"[dbg{n}]split=5[sh{n}]" + "".join(f"[s{n}_{j}]" for j in range(1, 5)) + ";",
            ]
            for j, (ax, ay, ccx, ccy) in enumerate(scorners, 1):
                ax, ay = min(max(0, ax), W - rad), min(max(0, ay), H - rad)
                parts.append(f"[s{n}_{j}]crop={rad}:{rad}:{ax}:{ay},format=rgba,"
                             f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='if(gte(pow(X-{ccx},2)+pow(Y-{ccy},2),{rad}*{rad}),255,0)'[sa{n}_{j}];")
            parts.append(f"[sh{n}]drawbox=x={sx}:y={sy}:w={dw}:h={dh}:color={DOC_LINE}@0.14:t=fill:{en}[shd{n}];")
            prev = f"shd{n}"
            for j, (ax, ay, _, _) in enumerate(scorners, 1):
                ax, ay = min(max(0, ax), W - rad), min(max(0, ay), H - rad)
                tag = f"so{n}_{j}"
                parts.append(f"[{prev}][sa{n}_{j}]overlay=x={ax}:y={ay}[{tag}];")
                prev = tag
            parts.append(f"[{prev}]split=5[m{n}]" + "".join(f"[q{n}_{j}]" for j in range(1, 5)) + ";")
            for j, (ax, ay, ccx, ccy) in enumerate(corners, 1):
                parts.append(f"[q{n}_{j}]crop={rad}:{rad}:{ax}:{ay},format=rgba,"
                             f"{corner_geq(ccx, ccy, rad, border, DOC_LINE_RGB)}[a{n}_{j}];")
            parts += [
                f"[m{n}]drawbox=x={dx}:y={dy}:w={dw}:h={dh}:color=#FFFFFF@1:t=fill:{en}[mp{n}];",
                f"[mp{n}]drawbox=x={dx}:y={dy}:w={dw}:h={tbh}:color={DOC_LINE}@{DOC_TITLE_A}:t=fill:{en}[mt{n}];",
                f"[mt{n}]drawbox=x={dx}:y={dy + tbh}:w={dw}:h={border}:color={DOC_LINE}@{DOC_LINE_A}:t=fill:{en}[ms{n}];",
                f"[ms{n}]drawbox=x={dx}:y={dy}:w={dw}:h={dh}:color={DOC_LINE}@{DOC_LINE_A}:t={border}:{en}[mb{n}];",
            ]
            prev = f"mb{n}"
            for j, (ax, ay, _, _) in enumerate(corners, 1):
                tag = f"o{n}_{j}"
                parts.append(f"[{prev}][a{n}_{j}]overlay=x={ax}:y={ay}[{tag}];")
                prev = tag
        # 「视频讲解」：把讲解视频叠进标题栏下方的内容区（先于圆窗，保证圆窗压在最上层）
        cp = next((c for c in clips if abs(c["s"] - s) < 1e-6 and abs(c["e"] - e) < 1e-6), None)
        if cp:
            d = e - s
            pd = min(cp["dur"], d) if cp["dur"] > 0 else d
            hold = max(0.0, d - pd)
            hold_tag = f"tpad=stop_mode=clone:stop_duration={hold:.3f}," if hold > 0.01 else ""
            # 撕纸感：讲解视频比纸面晚 100ms 淡入，形成层次
            clip_fade = (",fade=t=in:st=%.3f:d=0.25:alpha=1" % (s + a["pip_delay"] / 1000.0)
                         if a["pip_delay"] else "")
            parts.append(
                f"[{cp['idx']}:v]setpts=PTS-STARTPTS,trim=start=0:end={pd:.3f},setpts=PTS-STARTPTS,"
                f"scale={cp['w']}:{cp['h']},setsar=1,{hold_tag}trim=duration={d:.3f},"
                f"setpts=PTS+{s:.3f}/TB{clip_fade}[cl{n}];")
            parts.append(
                f"[{prev}][cl{n}]overlay=x={cp['x']}:y={cp['y']}:{en}:eof_action=pass[clv{n}];")
            prev = f"clv{n}"
        # 撕纸感：圆窗比纸面晚 200ms 淡入
        pip_fade = (",fade=t=in:st=%.3f:d=0.25:alpha=1" % (s + 2 * a["pip_delay"] / 1000.0)
                    if a["pip_delay"] else "")
        parts += [
            f"[1:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS,"
            f"crop={view}:{view}:{x0}:{y0},scale={dia}:{dia},format=rgba,"
            f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='if(lte(pow(X-{r:.1f},2)+pow(Y-{r:.1f},2),{r*r:.1f}),255,0)'[dc{n}];",
            f"[dc{n}]setpts=PTS+{s:.3f}/TB{pip_fade}[dcs{n}];",
            f"[{prev}][dcs{n}]overlay=x={px}:y={py}:{en}[ev{n}];",
        ]
        last = soft_window(last, "".join(parts), s, e)
    # ---------- 撕纸感：撕纸样式的纸面几何与动态元素 ----------
    if torn and papers:
        sf = H / 1080.0
        pdelay = a["pip_delay"] / 1000.0
        clips = clips or []
        for pi, (s, e, kind, _) in enumerate(papers):
            s, e = float(s), float(e)
            d = max(0.02, e - s)
            idx, pidx = n, paper_offset + pi
            en = f"enable='between(t,{s:.3f},{e:.3f})'"
            psrc = f"[{pidx}:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS,format=rgba[pa{idx}];"
            no_out = (kind == "ending")
            if kind == "caption_icon":
                # 固定口播条前的撕纸笔记本图标：输入只覆盖本句时长（不按全片时长解码），
                # 与文字同节奏淡入淡出（caption_fade），不位移
                fin, fout = a["caption_fade"][0] / 1000.0, a["caption_fade"][1] / 1000.0
                chain += (f"[{pidx}:v]setpts=PTS-STARTPTS,format=rgba,"
                          f"fade=t=in:st=0:d={fin:.3f}:alpha=1,"
                          f"fade=t=out:st={max(0.0, d - fout):.3f}:d={fout:.3f}:alpha=1,"
                          f"setpts=PTS+{s:.3f}/TB[pa{idx}];"
                          f"[{last}][pa{idx}]overlay=x=0:y=0:enable='between(t,{s:.3f},{e:.3f})':"
                          f"eof_action=pass[v{idx}];")
                last = f"v{idx}"
                n = idx + 1
                continue
            if kind in ("note_strip", "title_line", "jinju_strip"):
                # 便签纸条 / 标题下划横带：作为独立 alpha 层直接叠在 last 上，
                # 只淡纸条本身（不带动主画面，也不影响同段其它纸条的淡变）
                if kind in ("note_strip", "jinju_strip"):
                    fin, fout = a["item_fade"][0] / 1000.0, a["item_fade"][1] / 1000.0
                    slide = a["item_slide"] * sf
                    yexpr = f"y='{slide:.1f}*(1-min(1,(t-{s:.3f})/0.30))'"
                else:
                    fin, fout = a["fx_in"] / 1000.0, a["fx_out"] / 1000.0
                    yexpr = "y=0"
                chain += (f"[{pidx}:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS,format=rgba,"
                          f"fade=t=in:st=0:d={fin:.3f}:alpha=1,"
                          f"fade=t=out:st={max(0.0, d - fout):.3f}:d={fout:.3f}:alpha=1,"
                          f"setpts=PTS+{s:.3f}/TB[pa{idx}];"
                          f"[{last}][pa{idx}]overlay=x=0:{yexpr}:enable='between(t,{s:.3f},{e:.3f})':"
                          f"eof_action=pass[v{idx}];")
                last = f"v{idx}"
                n = idx + 1
                continue
            if kind == "panel_numbered":
                # 四边撕纸卡与 ASS 标题、右侧视频分栏同距推入（推进窗口同 push_windows，移动画面宽 W）
                ps = next((p[0] for p in push_windows(plan) if abs(p[0] - s) < 1e-6), None)
                if ps is not None:
                    pd = next(p[1] - p[0] for p in push_windows(plan) if abs(p[0] - s) < 1e-6)
                    px_expr = f"'-{W}*(1-min(1,max(0,(t-{ps:.3f})/{pd:.3f})))'"
                    eff = psrc + f"[ef{idx}][pa{idx}]overlay=x={px_expr}:y=0:{en}[ev{idx}];"
                else:
                    eff = psrc + f"[ef{idx}][pa{idx}]overlay=0:0[ev{idx}];"
            elif kind == "emphasis":
                # 中央 80% 缩幅亮画面（0.96→1.0 轻展开）＋左右撕纸衬边；
                # 外围压暗 45% 由纸面层的半透明黑遮罩完成，不再叠 colorchannelmixer（避免二次压暗）
                sw = int(round(W * 0.80 / 2) * 2)
                sh = int(round(H * 0.80 / 2) * 2)
                z = a["fx_zoom"]
                sm_scale = ("scale=%d:%d" % (sw, sh) if z >= 1.0 else
                            "scale=w='2*floor(%d*(%.3f+(1-%.3f)*min(1,t/0.30))/2)':"
                            "h='2*floor(%d*(%.3f+(1-%.3f)*min(1,t/0.30))/2)':eval=frame" % (sw, z, z, sh, z, z))
                eff = (f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS,{sm_scale}[sm{idx}];"
                       f"[sm{idx}]setpts=PTS+{s:.3f}/TB[sms{idx}];"
                       f"[ef{idx}][sms{idx}]overlay=x=(W-w)/2:y=(H-h)/2:{en}[bo{idx}];"
                       + psrc + f"[bo{idx}][pa{idx}]overlay=0:0[ev{idx}];")
            elif kind == "ending":
                # 满屏米白撕纸底 ＋ 居中圆头像（脸居中、取景放宽露出肩膀背景，只入场不出场）
                cx, cy, dia0 = TORN_ENDING_CIRCLE
                dia = int(round(dia0 * sf / 2) * 2)
                efs = next((f for f in plan.get("video_fx", [])
                            if f.get("circle") and abs(float(f["start"]) - s) < 1e-6
                            and abs(float(f["end"]) - e) < 1e-6), {})
                view, x0, y0, d = _torn_face_crop(W, H, dia, sf, efs.get("circle_x"), efs.get("circle_y"))
                eff = (psrc
                       + f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS,"
                         f"crop={view}:{view}:{x0}:{y0},scale={d}:{d},format=rgba,"
                         f"geq={_torn_face_ge_eq(d, sf)},"
                         f"scale=w='2*floor(iw*(0.94+0.06*min(1,t/0.4))/2)':"
                         f"h='2*floor(ih*(0.94+0.06*min(1,t/0.4))/2)':eval=frame,"
                         f"fade=t=in:st=0.10:d=0.30:alpha=1,setpts=PTS+{s:.3f}/TB[fc{idx}];"
                         f"[ef{idx}][pa{idx}]overlay=0:0[ep{idx}];"
                         f"[ep{idx}][fc{idx}]overlay=x={int(round(cx * W / 1920.0 - d / 2))}:"
                         f"y={int(round(cy * sf - d / 2))}:{en}[ev{idx}];")
            elif kind in ("mddoc", "videodoc"):
                px0, py0, pdia = TORN_PIP_DOC if kind == "mddoc" else TORN_PIP_VDOC
                px = int(round(px0 * W / 1920.0))
                py = int(round(py0 * sf))
                pdia = int(round(pdia * sf / 2) * 2)
                pfx = next((f for f in plan.get("video_fx", [])
                            if f.get("doc") and abs(float(f["start"]) - s) < 1e-6
                            and abs(float(f["end"]) - e) < 1e-6), {})
                view, x0, y0, d = _torn_face_crop(W, H, pdia, sf, pfx.get("circle_x"), pfx.get("circle_y"))
                dw = d + max(2, int(round(8 * sf)))
                rw = dw / 2.0 - 1.0
                parts = [psrc, f"[ef{idx}][pa{idx}]overlay=0:0[ep{idx}];"]
                prev = f"ep{idx}"
                if kind == "videodoc":
                    # 讲解视频在纸照片内等比 contain 放到最大，字幕允许叠在视频上
                    bx0, by0, bw0, bh0 = TORN_VDOC_BOX
                    mx0 = int(round((bx0 + 20) * W / 1920.0))
                    my0 = int(round((by0 + 20) * sf))
                    mw = int(round((bw0 - 40) * W / 1920.0))
                    mh = max(2, H - my0 - int(round(20 * sf)))
                    cp = next((c for c in clips if abs(c["s"] - s) < 1e-6 and abs(c["e"] - e) < 1e-6), None)
                    if cp:
                        pd = min(cp["dur"], d) if cp["dur"] > 0 else d
                        hold = max(0.0, d - pd)
                        hold_tag = f"tpad=stop_mode=clone:stop_duration={hold:.3f}," if hold > 0.01 else ""
                        parts.append(
                            f"[{cp['idx']}:v]setpts=PTS-STARTPTS,trim=start=0:end={pd:.3f},setpts=PTS-STARTPTS,"
                            f"scale={mw}:{mh}:force_original_aspect_ratio=decrease,setsar=1,"
                            f"{hold_tag}trim=duration={d:.3f},setpts=PTS+{s:.3f}/TB,"
                            f"fade=t=in:st={s + pdelay:.3f}:d=0.25:alpha=1[cl{idx}];")
                        parts.append(
                            f"[{prev}][cl{idx}]overlay=x={mx0}+({mw}-w)/2:y={my0}+({mh}-h)/2:"
                            f"{en}:eof_action=pass[clv{idx}];")
                        prev = f"clv{idx}"
                # 右下圆形人物小窗：白色细描边＋统一取景（脸居中、露肩膀背景）
                parts += [
                    f"color=c=white:s={dw}x{dw}:r=30:d={d:.3f},format=rgba,"
                    f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='if(lte(pow(X-{rw:.1f},2)+pow(Y-{rw:.1f},2),{rw*rw:.1f}),255,0)',"
                    f"setpts=PTS+{s:.3f}/TB,fade=t=in:st={s + 2 * pdelay:.3f}:d=0.25:alpha=1[wb{idx}];",
                    f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS,"
                    f"crop={view}:{view}:{x0}:{y0},scale={d}:{d},format=rgba,"
                    f"geq={_torn_face_ge_eq(d, sf)},"
                    f"setpts=PTS+{s:.3f}/TB,fade=t=in:st={s + 2 * pdelay:.3f}:d=0.25:alpha=1[pc{idx}];",
                    f"[{prev}][wb{idx}]overlay=x={px - (dw - d) // 2}:y={py - (dw - d) // 2}:{en}[epw{idx}];",
                    f"[epw{idx}][pc{idx}]overlay=x={px}:y={py}:{en}[ev{idx}];",
                ]
                eff = "".join(parts)
            else:
                eff = psrc + f"[ef{idx}][pa{idx}]overlay=0:0[ev{idx}];"
            last = soft_window(last, eff, s, e, no_out=no_out,
                               fin=a["fx_in"] / 1000.0 + 0.10 if no_out else None)
            n = idx + 1
    # 图片素材层放在最后：主画面已压暗，图片按原亮度严格居中叠加，口播字幕由 ASS 之后再烧
    byidx = {}
    for idx, s, e, iw, ih in imgs:
        byidx.setdefault(idx, []).append((s, e, iw, ih))
    pads = {}
    for idx, segs in byidx.items():
        if len(segs) == 1:
            pads[idx] = ["[%d:v]" % idx]
        else:
            chain += "[%d:v]split=%d%s;" % (
                idx, len(segs), "".join("[sp%d_%d]" % (idx, j) for j in range(len(segs))))
            pads[idx] = ["[sp%d_%d]" % (idx, j) for j in range(len(segs))]
    for idx, s, e, iw, ih in imgs:
        d = e - s
        src = pads[idx].pop(0)
        fin, fout = a["fx_in"] / 1000.0, a["fx_out"] / 1000.0
        iy = "(H-h)/2" if not a["fx_shift_y"] else "(H-h)/2+%.1f*(1-min(1,(t-%.3f)/0.30))" % (a["fx_shift_y"], s)
        chain += ("%sscale=%d:%d,setsar=1,trim=duration=%.3f,setpts=PTS+%.3f/TB,"
                  "format=rgba,fade=t=in:st=%.3f:d=%.3f:alpha=1,"
                  "fade=t=out:st=%.3f:d=%.3f:alpha=1[im%d];"
                  "[%s][im%d]overlay=x=(W-w)/2:y='%s':enable='between(t,%.3f,%.3f)':"
                  "eof_action=pass[v%d];") % (
            src, iw, ih, d, s, s, fin, max(s, e - fout), fout, n,
            last, n, iy, s, e, n)
        last, n = "v%d" % n, n + 1
    return chain, last



def doc_windows(plan):
    """「显示md文档」段落联动出来的文档窗口画面处理段。"""
    return [f for f in (plan.get("video_fx") or []) if f.get("doc")]


def md_doc_lines(it, plan, W, H, s, a=None, torn=False):
    """显示md文档：标题栏 + 等宽 Markdown 正文（带行号），在 start–end 内匀速上移。

    视窗几何与 video_fx_chain 的文档窗口完全一致：宽 doc*W、高 doc_h*H、顶部 doc_y*H。
    滚动距离 = 文档总高 - 视窗高，时长 = end - start，由 ASS 的 clip（固定视窗）
    + move（整段线性移动）实现匀速，方案里不需要写速度或关键帧。
    """
    fx = None
    for f in doc_windows(plan):
        if float(f["start"]) == float(it["start"]) and float(f["end"]) == float(it["end"]):
            fx = f
            break
    if not fx:
        return []
    if torn:
        dx0, dy0, dx1, dy1 = TORN_DOC_BOX
        dx, dx1 = int(round(dx0 * W / 1920.0)), int(round(dx1 * W / 1920.0))
        dy, dy1 = int(round(dy0 * s)), int(round(dy1 * s))
        dw, dh = dx1 - dx, dy1 - dy
        tbh = int(round(TORN_DOC_TITLE_H * s))
    else:
        dw = int(round(W * float(fx["doc"]) / 2) * 2)
        dh = int(round(H * float(fx["doc_h"]) / 2) * 2)
        dx, dy = int(round((W - dw) / 2)), int(round(H * float(fx["doc_y"])))
        tbh = int(round(DOC_TITLE_H * dh))
    pad = int(round(24 * s))
    vx0, vy0 = dx + pad, dy + tbh + pad
    vx1, vy1 = dx + dw - pad, dy + dh - pad
    view_h = vy1 - vy0
    # 等宽字体写入 ASS 的字号 = 真实字高 * 1.2，换行行距约等于写入字号
    line_h = 27.0 * s
    fs = 22.0 * s * 1.2
    a = a or DEFAULT_ANIM
    color = ass_color("#2A2F4C")
    start, end = float(it["start"]), float(it["end"])
    md_fade = fade_tag(a, a["md_fade"])
    out = [
        "Dialogue: 0,%s,%s,F_mono,,0,0,0,,{\\an7\\pos(%.0f,%.0f)%s\\fs%.0f\\bord0\\shad0\\1c%s}%s" % (
            ass_time(start), ass_time(end), dx + pad, dy + (tbh - fs) / 2, md_fade, fs, color,
            os.path.basename(str(it.get("md") or "document.md"))),
    ]
    p = str(it.get("md") or "")
    if not os.path.isfile(p):
        return out
    try:
        raw = open(p, encoding="utf-8").read()
    except OSError:
        return out
    rows = [r.rstrip() for r in raw.splitlines()]
    while rows and not rows[0]:
        rows.pop(0)
    while rows and not rows[-1]:
        rows.pop()
    if not rows:
        return out
    # 先逐行转义，再用 \N 连接；否则换行符会被当成普通反斜杠一起替换掉
    rows = [EMOJI.sub("", r).replace("\\", "＼").replace("{", "｛").replace("}", "｝") for r in rows]
    body = "\\N".join("%3d  %s" % (i + 1, r) for i, r in enumerate(rows))
    total_h = len(rows) * line_h
    scroll = max(0.0, total_h - view_h)
    dur = max(1, int(round((end - start) * 1000)))
    tags = "\\an7\\clip(%.0f,%.0f,%.0f,%.0f)" % (vx0, vy0, vx1, vy1)
    if scroll > 0:
        tags += "\\move(%.0f,%.0f,%.0f,%.0f,0,%d)" % (vx0, vy0, vx0, vy0 - scroll, dur)
    else:
        tags += "\\pos(%.0f,%.0f)" % (vx0, vy0)
    tags += md_fade + "\\fs%.0f\\bord0\\shad0\\1c%s" % (fs, color)
    out.append("Dialogue: 0,%s,%s,F_mono,,0,0,0,,{%s}%s" % (
        ass_time(start), ass_time(end), tags, body))
    return out


def video_doc_lines(it, plan, W, H, s, a=None, torn=False):
    """视频讲解：卡片标题栏显示 title（单行、常规黑体、深藏青 #2A2F4C，过长自动缩字号避免压到圆窗）。

    内容区的讲解视频由 video_fx_chain 用 ffmpeg overlay 叠加，这里只画顶部标题文案。
    撕纸感风格包已去掉视频标题区，返回空。"""
    if torn:
        return []
    fx = None
    for f in doc_windows(plan):
        if float(f["start"]) == float(it["start"]) and float(f["end"]) == float(it["end"]):
            fx = f
            break
    if not fx:
        return []
    platform = "darwin" if sys.platform == "darwin" else "win32" if sys.platform.startswith("win") else "linux"
    dw = int(round(W * float(fx["doc"]) / 2) * 2)
    dh = int(round(H * float(fx["doc_h"]) / 2) * 2)
    dx, dy = int(round((W - dw) / 2)), int(round(H * float(fx["doc_y"])))
    tbh = int(round(DOC_TITLE_H * dh))
    pad = int(round(24 * s))
    dia = int(round(W * float(fx["pip"]) / 2) * 2)
    px = int(round(W * (1 - float(fx["pip_right"])) - dia))
    # 标题只显示单行：换行/多空格压成单个空格，去掉 emoji 与 ASS 控制字符
    title = EMOJI.sub("", " ".join(str(it.get("title") or "").split()))
    if not title:
        return []
    title = title.replace("\\", "＼").replace("{", "｛").replace("}", "｝")
    em = 27.0 * s
    avail = max(120.0, px - (dx + pad) - 24.0 * s)
    w = text_width(title, em, "regular", platform)
    if w > avail:
        em = max(15.0 * s, em * avail / w)
    fs = em * SIZE_FACTOR.get(platform, {}).get("regular", 1.0)
    color = ass_color("#2A2F4C")
    a = a or DEFAULT_ANIM
    return [
        "Dialogue: 0,%s,%s,F_regular,,0,0,0,,{\\an7\\pos(%.0f,%.0f)%s\\fs%.0f\\bord0\\shad0\\1c%s}%s" % (
            ass_time(float(it["start"])), ass_time(float(it["end"])),
            dx + pad, dy + (tbh - fs) / 2.0, fade_tag(a, a["videodoc_fade"]), fs, color, title),
    ]


def build_ass(plan, W, H, a=None, torn=False):
    a = a or DEFAULT_ANIM
    s = H / 1080.0
    platform = "darwin" if sys.platform == "darwin" else "win32" if sys.platform.startswith("win") else "linux"
    fonts = FONTS[platform]
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: %d" % W, "PlayResY: %d" % H,
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
    ]
    for key, (family, bold) in fonts.items():
        lines.append("Style: F_%s,%s,54,&H00FFFFFF,&H00FFFFFF,&H00000000,&H60000000,%d,0,0,0,100,100,0,0,1,2,2,5,10,10,10,1"
                     % (key, family, bold))
    lines += ["", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]

    ordered = sorted(plan["items"], key=lambda i: i["start"])
    panels = [p for p in ordered if p.get("kind") == "panel"]

    for it in ordered:
        kind = it.get("kind", "caption")
        if kind == "image":
            continue  # 图片素材层由 ffmpeg overlay 叠加，text 只作方案标注
        if kind == "mddoc":
            lines.extend(md_doc_lines(it, plan, W, H, s, a, torn))
            continue  # 文档窗口与滚动正文由 ASS 绘制，text 只作方案/执行表标注
        if kind == "videodoc":
            lines.extend(video_doc_lines(it, plan, W, H, s, a, torn))
            continue  # 视频讲解的标题由 ASS 绘制、讲解视频由 ffmpeg 叠进内容区，text 只作方案标注
        if kind == "hook":
            continue  # 钩子：画面由 bighead.py 逐帧合成，text 只作方案标注
        text = clean(it["text"])
        if not text:
            continue
        start, end = float(it["start"]), float(it["end"])
        if kind == "jinju":
            lines.extend(jinju_lines(it, text, W, H, s, platform, a, torn))
            continue  # 金句：整屏正中清晰大字，逐行居中（可用换行分 1–3 行）

        if kind == "panel":
            lines.extend(panel_lines(it, text, W, H, s, fonts, a, torn))
            continue
        if kind == "emphasis":
            lines.extend(emphasis_lines(it, text, W, H, s, platform,
                                        ass_color(it.get("text_color") or "#F7EBCB"), a, torn))
            continue
        if kind in ("title2", "dlist"):
            lines.extend((two_line_title if kind == "title2" else dot_list)(
                it, text, W, H, s, platform, ass_color(it.get("text_color") or DEFAULT_COLOR[kind]), a))
            continue
        cs = caption_style(plan) if kind == "caption" else None
        if cs:
            # 口播字幕外观全部来自固定样式，方案里的单句覆盖字段一律不生效
            font = cs["font"]
            size = float(cs["size"]) * s
            zoom = 1.0
            anim = "none"
            color = cs["text_color"]
            box, box_alpha = cs["box_color"], cs["box_alpha"]
        else:
            font = it.get("font") or DEFAULT_FONT.get(kind, "heavy")
            zoom = float(it.get("size", 1.0))
            size = SIZE.get(kind, 54) * s * zoom
            anim = it.get("anim", "none")
            if anim not in ANIMS:
                anim = "none"
            color = it.get("text_color") or DEFAULT_COLOR.get(kind, "#FFFFFF")
            box, box_alpha = it.get("box_color"), it.get("box_alpha")
            if box is None and kind in DEFAULT_BOX:
                box, box_alpha = DEFAULT_BOX[kind]
            if box_alpha is None:
                box_alpha = 1.0
        start, end = float(it["start"]), float(it["end"])

        # 底条用 BorderStyle=3：底条取描边色，阴影色全透明
        if torn and it.get("_style") == "结尾":
            # 撕纸感结尾：满屏米白纸底上用深藏青字 #2A2F4C，不再用白字半透明＋灰描边
            tags = "\\fs%.0f\\bord0\\shad0\\1c%s" % (size, ass_color(TORN_INK_HEX))
        elif box:
            tags = "\\fs%.0f\\bord%.0f\\shad0\\3c%s\\4a&HFF&\\1c%s" % (
                size, (16 if kind == "caption" else 14) * s * zoom, ass_color(box, 1 - box_alpha), ass_color(color))
        elif it.get("outline_color"):
            # 细灰描边 + 半透明填充：填充色、填充透明度、描边色分开写，合成一个标签会画成白色
            tags = "\\fs%.0f\\bord%.1f\\shad0\\3c%s\\1c%s\\1a&H%02X&" % (
                size, float(it.get("outline", 1.6)) * s, ass_color(it["outline_color"]),
                ass_color(color), int(round(float(it.get("text_alpha", 0.0)) * 255)))
        else:
            tags = "\\fs%.0f\\bord0\\shad%.0f\\blur%.0f\\4c&H80000000\\1c%s" % (size, 4 * s, 5 * s, ass_color(color))
        if kind == "card":
            tags += "\\frz-3"
        if it.get("letter_spacing"):
            tags += "\\fsp%.0f" % (float(it["letter_spacing"]) * s)

        if torn and it.get("_style") == "结尾":
            # 撕纸感结尾：避开顶部章节进度条，把文字均分到圆头像左右两侧，
            # 与圆心同高；四字「谢谢观看」即左侧「谢谢」、右侧「观看」。
            plain = text.replace("\\N", "")
            cut = (len(plain) + 1) // 2
            for side_x, part in ((1 / 6 * W, plain[:cut]), (5 / 6 * W, plain[cut:])):
                if not part:
                    continue
                side_y = 0.53 * H
                side_pos = "\\an5\\pos(%.0f,%.0f)" % (side_x, side_y)
                if anim.startswith("slide"):
                    side_pos = slide_tags(anim, side_x, side_y, s, 5, a)
                elif scale_tags(anim, a):
                    side_pos += scale_tags(anim, a) + fade_tag(a, a["key_fade"], no_out=True)
                elif anim != "type":
                    side_pos += fade_tag(a, a["key_fade"], no_out=True)
                lines.append("Dialogue: 0,%s,%s,F_%s,,0,0,0,,{%s%s}%s" % (
                    ass_time(start), ass_time(end), font, tags, side_pos, part))
            continue

        if kind == "caption":
            # 落点与字号由 caption_geometry 统一计算；撕纸感再把“图标＋间距＋文字”整体居中
            an, x, y, size, _ctext = caption_geometry(it, plan, W, H, s, platform)
            if torn and cs:
                icon_lay = torn_caption_icon_layout(it, plan, W, H, s, platform)
                text_x = icon_lay["text_x"]
            else:
                text_x = x
            pos = "\\an%d\\pos(%.0f,%.0f)%s" % (an, text_x, y, fade_tag(a, a["caption_fade"]))

            if torn and cs:
                # 撕纸感：去掉圆角底条和底部撕纸细线，白字保持清晰；柔和深色投影单独叠一层，
                # 文字前的撕纸笔记本图标由 torn_paper_layers 生成、随文字同节奏淡入淡出
                fs = size * SIZE_FACTOR.get(platform, {}).get(font, 1.0)
                tags = "\\fs%.0f\\bord0\\shad0\\1c%s" % (fs, ass_color(color))
            elif box and cs:
                # 圆角底条单独画在下层：高度按字高，宽度按文字实际宽度加左右内边距，左上角定位。
                # 文字本身不带描边。size 是真实字高，写入指令的字号要乘上系数
                em = size
                bh = float(cs["bar_height"]) * em
                bw = min(text_width(text, em, font, platform) + 2 * float(cs["pad_x"]) * em, W - 24 * s)
                r = float(cs["radius"]) * bh
                bx, by = x - bw / 2, y - bh / 2
                bar_pos = "\\an7\\pos(%.0f,%.0f)%s" % (bx, by, fade_tag(a, a["caption_fade"]))
                # 图形的颜色和透明度要分两个标签写，合在一起会被画成白色
                lines.append("Dialogue: -1,%s,%s,F_%s,,0,0,0,,{%s\\p1\\bord0\\shad0\\1c%s\\1a%s}%s{\\p0}" % (
                    ass_time(start), ass_time(end), font, bar_pos, ass_color(box),
                    "&H%02X&" % int(round((1 - box_alpha) * 255)), rounded_bar(bw / 2, bh / 2, bw, bh, r)))
                size = em * SIZE_FACTOR.get(platform, {}).get(font, 1.0)
                tags = "\\fs%.0f\\bord0\\shad0\\1c%s" % (size, ass_color(color))
        else:
            fx, fy = POS.get(it.get("pos") or DEFAULT_POS.get(kind, "center"), POS["center"])
            x = float(it.get("x", fx)) * W
            y = float(it.get("y", fy)) * H
            no_out = (it.get("_style") == "结尾")  # 结尾段允许只入场不出场
            pos = "\\an5\\pos(%.0f,%.0f)" % (x, y)
            if kind == "list" and anim != "type":
                pos = "\\an4\\pos(%.0f,%.0f)" % (x - 0.17 * W, y)
            if anim.startswith("slide"):
                pos = slide_tags(anim, x, y, s, 5, a)
            elif scale_tags(anim, a):
                pos += scale_tags(anim, a) + fade_tag(a, a["key_fade"], no_out=no_out)
            elif anim != "type":
                pos += fade_tag(a, a["key_fade"], no_out=no_out)

        if anim == "type":
            plain = text.replace("\\N", "")
            step = min(0.11, max(0.035, (end - start) * 0.6 / max(1, len(plain))))
            for i in range(1, len(plain) + 1):
                t0, t1 = start + (i - 1) * step, start + i * step
                lines.append("Dialogue: 0,%s,%s,F_%s,,0,0,0,,{%s%s}%s" % (
                    ass_time(t0), ass_time(min(t1, end) if i < len(plain) else end), font, tags, pos, plain[:i]))
        else:
            if torn and kind == "caption" and cs:
                # 白字下的柔和深色投影单独一层：\blur 只作用于这一层，不把白字本身糊灰
                sh_pos = "\\an%d\\pos(%.0f,%.0f)%s" % (an, text_x, y + 2 * s, fade_tag(a, a["caption_fade"]))
                sh_tags = ("\\fs%.0f\\bord0\\shad0\\blur%.0f\\1c&H000000&\\1a&H%02X&"
                           % (fs, max(2, int(round(5 * s))), 255 - TORN_CAPTION_SHADOW_A))
                lines.append("Dialogue: 0,%s,%s,F_%s,,0,0,0,,{%s%s}%s" % (
                    ass_time(start), ass_time(end), font, sh_tags, sh_pos, text))
            lines.append("Dialogue: 0,%s,%s,F_%s,,0,0,0,,{%s%s}%s" % (
                ass_time(start), ass_time(end), font, tags, pos, text))
    return "\n".join(lines) + "\n"


def _md_cell(text):
    """把方案文本转成 markdown 表格单元格：换行用 <br>，竖线转义。"""
    return str(text).replace("|", "\\|").replace("\n", "<br>")


def _md_undo(cell):
    # 编辑器可能把 <br> 格式化成 <br />，两种写法都要还原成换行
    return re.sub(r"<br\s*/?>", "\n", cell.strip(), flags=re.I).replace("\\|", "|")


def _md_rows(md, section):
    """读取指定小节里的表格数据行，返回 [(序号, 单元格列表)]。"""
    lines = md.splitlines()
    inside = False
    rows = []
    for line in lines:
        if line.startswith("## "):
            inside = line.startswith("## " + section)
            continue
        if not inside or not line.startswith("|"):
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]]
        if not cells or not cells[0].isdigit():
            continue
        rows.append((int(cells[0]), cells[1:]))
    return rows


def export_text_plan(plan, out, src_name=None, style_pack="质感"):
    """出图/动视频之前先给用户确认的 .md 文案方案：样式表名字＋每段文本。"""
    if style_pack == "高级感":
        import premium_pack
        premium_pack.RP = sys.modules[__name__]
        return premium_pack.export_text_plan(plan, out, src_name)
    items = sorted(plan["items"], key=lambda i: float(i["start"]))
    name_of = lambda n: STYLE_ALIASES.get(n, n)
    vedio = os.path.basename(str(plan.get("video", "")))
    chapters = resolve_chapters(plan, numbered=False)
    ch_summary = "｜".join("%s %s" % (fmt_ts(st), nm) for nm, st in chapters)
    lines = [
        "# 剪辑文案方案（待确认）", "",
        "- 视频：`%s`" % vedio,
        "- 方案：`%s`" % (src_name or "剪辑方案.json"),
        "- 风格包：`%s`" % style_pack,
        "- 章节划分：%s" % (ch_summary if chapters else "未填写 chapters（请在方案 JSON 顶层补上，截图与成片会自动叠加章节进度条）"),
        ("- 口播字幕：`固定口播条`（全片统一，白字＋柔和深色投影，文字前带撕纸笔记本小图标；无底部撕纸线、不铺圆角底条）"
         if style_pack == "撕纸感" else
         "- 口播字幕：`固定口播条`（全片统一，白字＋18% 深色圆角底条，不随背景变化）"),
        "", "## 一、样式表（锁定，只有名字和文本可改）", "",
        "| 样式名 | 用途 | 联动的画面处理 |", "|---|---|---|",
        "| 固定口播条 | 逐句口播字幕 | 无 |",
        "| 编号说明卡 | 一个主题＋2–5 条并列要点 | 左卡（约 1/3）＋右视频（约 2/3）分栏，视频等比铺满裁切；画布底色 "
        + (PANEL_BG_TORN if style_pack == "撕纸感" else PANEL_BG_QUALITY) + "；切场左→右推入 |",
        "| 说明文字 | 长句解释、分步骤、总结 | 压暗衬字（1 行单侧，多行可分列两侧） |",
        "| 上下分行标题 | 章节、概念标题（上行小字＋下行大字） | 压暗衬字 |",
        "| 大字强调 | 左右两组短字概括 | 缩幅压暗衬底（原画面压暗 45%＋中央叠一层当前画面）；白字 50% 透明＋灰细描边 |",
        ("| 结尾 | 结尾大字 | 圆形居中像，满屏米白 `#F1E6D8` 撕纸底；深藏青字 `#2A2F4C` 均分到圆头像左右两侧、与圆心同高 |"
         if style_pack == "撕纸感" else
         "| 结尾 | 结尾大字 | 圆形居中像，底色 `#F1E6D8`；白字 50% 透明＋灰细描边 |"),
        "| 居中图片 | 重点展示一张图片（方案 A：压暗＋中央 60%） | 压暗衬字；图片素材层严格居中叠加 |",
        "| 显示md文档 | 播放一段 .md 提示词（文字较多） | 文档窗口：米白 `#F1E6D8` 底、80%宽文档纸面＋细边框、右上圆形人物小窗；正文按时间段匀速上下滚动 |",
        "| 视频讲解 | 播放一段讲解视频（顶部标题栏显示标题文案） | 文档窗口：卡片占满整屏（仅横贯顶部的标题栏＋右上圆形人物小窗）；讲解视频等比完整显示、在内容区居中播放 |",
        ("| 钩子 | 视频开头钩子（旧名「大头伸出」；必须 0 秒开始、至少 5 秒，段内只叠固定口播条） | 钩子：质感＝圆窗整头＋粉色手绘粉笔描边；撕纸感＝米白撕纸底＋整头肩膀贴纸＋撕纸白边 |"),
        ("| 金句 | 口播里的一句话金句，整屏正中清晰大字（1–3 行，自动缩字号） | "
         + ("金句底幕：画面压暗 55%＋模糊，逐行暖白撕纸便签条＋深藏青字，纸条随文字轻落淡入"
            if style_pack == "撕纸感" else
            "金句底幕：画面压暗 42%＋轻模糊，居中白色特黑体大字＋柔和投影＋上方奶油短线，淡入轻放大")),
        "", "> 撕纸感风格包下：编号说明卡/大字强调/结尾/显示md文档/视频讲解换成撕纸纸面（满屏纸底、撕边、无视频标题栏），结尾大字改深藏青字并均分到圆头像左右两侧、与圆心同高；说明文字每行垫暖白便签纸条（深藏青字）；上下分行标题下方加撕纸横带；居中图片垫四边撕边拍立得纸衬；固定口播条改为白字＋柔和投影＋文字前的撕纸笔记本小图标（无底部撕纸细线）；钩子（旧名「大头伸出」）改为米白撕纸底＋整头肩膀贴纸＋撕纸白边（不开洞口）；金句改为逐行暖白撕纸便签条＋深藏青字。详见 `references/style_packs.md`。"
        if style_pack == "撕纸感" else "> 画面外观按「质感」风格包执行，详见 `references/style_whitelist.md`。",
        "", "## 二、花字文本（按时间顺序）", "",
        "> 直接改「文本」列；换行写 `<br>`，`说明文字` 里细体/粗体用 `|` 分隔。改完告诉我再出图片。", "",
        "| 序号 | 时间 | 样式名 | 文本 |", "|---|---|---|---|",
    ]
    for idx, it in enumerate(items, 1):
        n = name_of(it.get("style"))
        if n == "固定口播条":
            continue
        lines.append("| %d | %.2f–%.2f | %s | %s |" % (
            idx, float(it["start"]), float(it["end"]), n, _md_cell(it.get("text", ""))))
    lines += ["", "## 三、口播文稿（固定口播条）", "",
              "> 口播文案同样可改；样式始终固定，不会随背景换色或改字体。", "",
              "| 序号 | 时间 | 文本 |", "|---|---|---|"]
    for idx, it in enumerate(items, 1):
        if name_of(it.get("style")) != "固定口播条":
            continue
        lines.append("| %d | %.2f–%.2f | %s |" % (
            idx, float(it["start"]), float(it["end"]), _md_cell(it.get("text", ""))))
    lines += ["", "## 四、图片素材（居中图片）", "",
              "> 只改「图片路径」列（绝对路径）；出现时间由「时间」列决定，尺寸与位置由锁定样式决定。",
              "", "| 序号 | 时间 | 样式名 | 图片路径 |", "|---|---|---|---|"]
    n_img = 0
    for idx, it in enumerate(items, 1):
        if name_of(it.get("style")) != "居中图片":
            continue
        n_img += 1
        lines.append("| %d | %.2f–%.2f | 居中图片 | %s |" % (
            idx, float(it["start"]), float(it["end"]), _md_cell(it.get("image", ""))))
    if not n_img:
        lines.append("> 当前方案暂无「居中图片」段：需要展示图片时，告诉我图片路径和想放的时间段，我会加一段并重新导出本方案。")
    lines += ["", "## 五、文档素材（显示md文档）", "",
              "> 只改「文档路径」列（.md 绝对路径）；出现时间与匀速滚动速度由「时间」列自动决定。",
              "", "| 序号 | 时间 | 样式名 | 文档路径 |", "|---|---|---|---|"]
    n_doc = 0
    for idx, it in enumerate(items, 1):
        if name_of(it.get("style")) != "显示md文档":
            continue
        n_doc += 1
        lines.append("| %d | %.2f–%.2f | 显示md文档 | %s |" % (
            idx, float(it["start"]), float(it["end"]), _md_cell(it.get("md", ""))))
    if not n_doc:
        lines.append("> 当前方案暂无「显示md文档」段：要播放 .md 提示词时，告诉我文档路径与想放的时间段。")
    lines += ["", "## 六、视频素材（视频讲解）", "",
              "> 只改「标题文案」和「视频路径」两列（路径写绝对路径）；出现时间由「时间」列决定，窗口尺寸、圆角、阴影、圆窗与播放规则由锁定样式决定。",
              "", "| 序号 | 时间 | 样式名 | 标题文案 | 视频路径 |", "|---|---|---|---|---|"]
    n_clip = 0
    for idx, it in enumerate(items, 1):
        if name_of(it.get("style")) != "视频讲解":
            continue
        n_clip += 1
        lines.append("| %d | %.2f–%.2f | 视频讲解 | %s | %s |" % (
            idx, float(it["start"]), float(it["end"]), _md_cell(it.get("title", "")),
            _md_cell(it.get("clip", ""))))
    if not n_clip:
        lines.append("> 当前方案暂无「视频讲解」段：要播讲解视频时，告诉我标题文案、视频路径与想放的时间段。")
    lines += ["", "## 七、章节划分（分:秒，截图与成片自动叠加章节进度条）", ""]
    if chapters:
        lines += [
            "> 改「开始时间」或「章节名」即可；时间写分:秒（如 00:00、00:30、01:05）。首章从 00:00 开始；"
            "进度条会自动编号（1. 2. …，开头/结尾不编号）。改完回复「文字稿改好了」，关键画面截图和成片都会按这里自动叠加"
            + ("撕纸感 116px 撕纸进度条" if style_pack == "撕纸感" else "质感 72px 磨砂进度条") + "。",
            "", "| 序号 | 开始时间 | 章节名 |", "|---|---|---|",
        ]
        for idx, (nm, st) in enumerate(chapters, 1):
            lines.append("| %d | %s | %s |" % (idx, fmt_ts(st), _md_cell(nm)))
    else:
        lines.append(
            "> 当前方案未写章节划分：请在方案 JSON 顶层加 `\"chapters\": [{\"name\": \"章节名\", \"start\": 0}, ...]`（起始秒），"
            "或直接告诉我章节名与分秒时间点。写了 chapters 之后，关键画面截图与成片都会自动叠加章节进度条。")
    lines += ["", "---", "", "确认方式：改完文字后回复「文字稿改好了」，我再按这份方案生成关键画面截图（每张都带章节进度条）；",
              "截图确认后才渲染视频（成片连同章节进度条一起生成）。"]
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return out


def apply_text_plan(plan, md):
    """把用户在 .md 里改过的文本写回方案（按序号定位，只改文本，不动样式和外观）。"""
    items = sorted(plan["items"], key=lambda i: float(i["start"]))
    changed = 0
    for section, cols, keys in (("二、花字文本", 4, ("text",)), ("三、口播文稿", 3, ("text",)),
                              ("四、图片素材（居中图片）", 4, ("image",)),
                              ("五、文档素材（显示md文档）", 4, ("md",)),
                              ("六、视频素材（视频讲解）", 5, ("title", "clip"))):
        want_style = {"image": "居中图片", "md": "显示md文档", "clip": "视频讲解"}.get(keys[-1])
        for idx, cells in _md_rows(md, section):
            if len(cells) != cols - 1 or not (1 <= idx <= len(items)):
                continue
            if want_style and items[idx - 1].get("style") != want_style:
                continue
            for key, cell in zip(keys, cells[-len(keys):]):
                val = _md_undo(cell)
                if items[idx - 1].get(key) != val:
                    items[idx - 1][key] = val
                    changed += 1
    plan["items"] = items
    # 七、章节划分（分:秒）：把改过的章节名/开始时间写回方案
    ch_rows = _md_rows(md, "七、章节划分")
    if ch_rows:
        new_ch = []
        for idx, cells in ch_rows:
            if len(cells) < 2:
                continue
            try:
                start = parse_ts(cells[0])
            except Exception:
                continue
            name = _md_undo(cells[1]).strip()
            if not name:
                continue
            new_ch.append({"name": name, "start": start})
        if new_ch:
            new_ch.sort(key=lambda x: x["start"])
            if new_ch != plan.get("chapters"):
                plan["chapters"] = new_ch
                changed += len(new_ch)
    return plan, changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--style-pack", choices=STYLE_PACKS, default="质感",
                    help="风格包：质感（克制淡变）、撕纸感（纸面淡变＋轻落/展开）或高级感（极简海盐，默认质感）")
    ap.add_argument("--output", default=None)
    ap.add_argument("--no-sfx", action="store_true")
    ap.add_argument("--sfx-volume", type=float, default=0.6)
    ap.add_argument("--allow-legacy", action="store_true",
                    help="仅用于重渲染样式白名单锁定前的旧方案；新方案一律强制白名单")
    ap.add_argument("--stills", default=None, metavar="DIR",
                    help="只输出带剪辑效果的关键画面截图到 DIR，不渲染视频（旧入口：整段滤镜图，字幕多时很慢；推荐用 scripts/render_stills_windowed.py）")
    ap.add_argument("--stills-times", default=None,
                    help="手动指定关键画面时间点，逗号分隔；不填则按每个样式段自动挑")
    ap.add_argument("--no-progress", action="store_true",
                    help="不叠加章节进度条（默认方案写了 chapters 时，截图与成片都自动叠加所选风格包的章节进度条）")
    ap.add_argument("--text-plan", default=None, metavar="MD",
                    help="先导出「样式表名字＋文本」的 .md 文案方案，不生成图片/视频，等用户改完文字稿再出图")
    ap.add_argument("--apply-text", default=None, metavar="MD",
                    help="把用户改过的 .md 文案写回方案（配合 --out-plan 指定输出 json，默认覆盖 --plan）")
    ap.add_argument("--out-plan", default=None, metavar="JSON", help="--apply-text 的输出方案路径")
    a = ap.parse_args()

    try:
        plan = json.load(open(a.plan, encoding="utf-8"))
    except json.JSONDecodeError as e:
        sys.exit("plan.json 格式有误（第 %d 行第 %d 列）：%s" % (e.lineno, e.colno, e.msg))
    if a.text_plan:
        out = os.path.abspath(a.text_plan)
        export_text_plan(plan, out, os.path.basename(a.plan), a.style_pack)
        print("已导出文案方案: %s（未生成图片或视频，请修改文字稿后再出图）" % out)
        return
    if a.apply_text:
        md = open(a.apply_text, encoding="utf-8").read()
        plan, n = apply_text_plan(plan, md)
        out = os.path.abspath(a.out_plan or a.plan)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=2)
        print("已把 %d 处文案改动写回方案: %s" % (n, out))
        return
    plan = expand_plan(plan)
    if not a.allow_legacy:
        try:
            validate_plan(plan)
        except ValueError as e:
            sys.exit(str(e))
    src = os.path.abspath(plan["video"])
    if not os.path.isfile(src):
        sys.exit("找不到视频: " + src)
    exe = get_ffmpeg()
    duration, W, H, has_audio = probe(exe, src)
    chapters = resolve_chapters(plan, numbered=True)
    if chapters:
        for nm, st in chapters:
            if st >= duration - 0.05:
                sys.exit("章节「%s」起始 %.2fs 超过视频时长 %.2fs，请修改 chapters" % (nm, st, duration))
    elif not a.no_progress:
        print("提示：方案未写 chapters（章节划分），本次截图与成片不叠加章节进度条")
    if a.style_pack == "高级感":
        # 第三套风格包：极简海盐（独立滤镜链 + ASS 排版；不经过撕纸/质感旧管线）
        import premium_pack
        return premium_pack.run(plan, a, sys.modules[__name__], src, duration, W, H,
                                has_audio, chapters, exe)
    anim_p = PACK_ANIM[a.style_pack]
    torn = (a.style_pack == "撕纸感")
    items = sorted(plan["items"], key=lambda i: i["start"])
    cs = caption_style(plan)
    if torn:
        print("口播字幕样式（固定）: %s 字重，字号 %.0f，字色 %s，文字前带撕纸笔记本小图标（无底部撕纸线、无圆角底条，全片统一）" % (
            cs["font"], float(cs["size"]), cs["text_color"]))
    else:
        print("口播字幕样式（固定）: %s 字重，字号 %.0f，字色 %s，圆角底条 %s %d%%（全片统一，不随背景或单句改变）" % (
            cs["font"], float(cs["size"]), cs["text_color"], cs["box_color"], round(cs["box_alpha"] * 100)))

    base = os.path.splitext(os.path.basename(src))[0]
    output = os.path.abspath(a.output) if a.output else os.path.join(
        os.getcwd(), base + ("_撕纸感字幕预览.mp4" if torn else "_字幕预览.mp4"))
    if output == src:
        sys.exit("输出路径不能与原片相同，原片始终保留")

    work = tempfile.mkdtemp(prefix="editplan_")
    ass_path = os.path.join(work, "sub.ass")
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(build_ass(plan, W, H, anim_p, torn))

    # 只有文档窗口的圆形人物小窗需要第二路原片；编号说明卡的分栏画面直接从 [0:v] 取片
    use_second = bool(doc_windows(plan))
    clip_offset = 2 if use_second else 1
    clips, clip_paths = video_clips(plan, clip_offset, W, H)
    img_offset = clip_offset + len(clip_paths)
    framed = torn_framed_images(plan, W, H, work) if torn else None
    _, img_paths = image_layers(plan, img_offset, W, H, framed)
    torn_papers = torn_paper_layers(plan, W, H, work) if torn else []
    paper_offset = img_offset + len(img_paths)
    paper_inputs = [(s, e, kind, paper_offset + i) for i, (s, e, kind, _) in enumerate(torn_papers)]
    # 「钩子」（旧名大头伸出）：逐帧人像分割 + 逐帧合成钩子片段（独立输入叠在片头）
    hook_plan = next((f for f in plan["video_fx"] if f.get("hook")), None)
    hook_path, hook_dur, hook_idx = None, None, None
    if hook_plan:
        hend = float(hook_plan["end"])
        if hend > duration + 0.02:
            shutil.rmtree(work, ignore_errors=True)
            sys.exit("「钩子」结束时间 %.2fs 超过视频时长 %.2fs" % (hend, duration))
        import bighead
        print("钩子（%s）：正在生成开头钩子段 0–%.2fs（逐帧抠像）…" % (a.style_pack, hend))
        try:
            hook_path, hook_dur = bighead.render_hook(
                src, os.path.join(work, "hook.mp4"), a.style_pack, hend, W, H, work)
        except Exception as e:
            shutil.rmtree(work, ignore_errors=True)
            sys.exit("钩子渲染失败: %s" % e)
        hook_idx = paper_offset + len(torn_papers)
    pre, last = video_fx_chain(plan, W, H, img_offset, clips, anim_p,
                               torn=torn, papers=paper_inputs, paper_offset=paper_offset,
                               framed=framed, hook=((hook_idx, hook_dur) if hook_path else None))

    def hook_args():
        return ["-i", hook_path] if hook_path else []

    def clip_args():
        return [a for p in clip_paths for a in ("-i", p)]

    def image_args():
        args = []
        for p in img_paths:
            args += ["-loop", "1", "-framerate", "30", "-t", "%.3f" % duration, "-i", p]
        return args

    def paper_args():
        args = []
        for ps, pe, kind, p in torn_papers:
            # 口播图标数量多（每条字幕一张），只按本句时长给帧，避免整片时长空转解码
            dur = max(0.04, float(pe) - float(ps)) if kind == "caption_icon" else duration
            args += ["-loop", "1", "-framerate", "30", "-t", "%.3f" % dur, "-i", p]
        return args

    if a.stills:
        # 只出关键画面截图：select 放在画面处理之后、ASS 之前，保持原始时间轴，不动视频文件
        outdir = os.path.abspath(a.stills)
        os.makedirs(outdir, exist_ok=True)
        if a.stills_times:
            picks = [(round(float(t), 2), "指定", "") for t in a.stills_times.split(",") if t.strip()]
        else:
            picks = pick_keyframes(plan, duration)
        if not picks:
            sys.exit("方案里没有可截图的关键样式段")
        # ffmpeg 的 select 按时间轴顺序出帧，指定时间点也要升序才能与命名/标签一一对应
        picks.sort(key=lambda p: p[0])
        # 原片可能是变帧率，先 fps=30 规整时间轴，再按帧号精确选点
        fps = 30.0
        frames = [min(max(0, int(round(t * fps))), max(0, int(duration * fps) - 1)) for t, _, _ in picks]
        expr = "+".join("eq(n\\,%d)" % n for n in frames)
        chain = "%s[%s]fps=%.0f,select='%s',ass=%s,setpts=PTS-STARTPTS[v]" % (
            pre or "", last or "0:v", fps, expr, ass_path)
        # 大量撕纸图层会创建很多自动缩放滤镜；限制滤镜线程，避免超出系统线程上限（EAGAIN）
        cmd = [exe, "-v", "error", "-y", "-filter_complex_threads", "1", "-filter_threads", "1", "-i", src]
        if use_second:
            cmd += ["-i", src]
        cmd += clip_args()
        cmd += image_args()
        cmd += paper_args()
        cmd += hook_args()
        cmd += ["-filter_complex", chain,
                "-map", "[v]", "-fps_mode", "vfr"]
        if a.stills_times and len(picks) == 1:
            cmd += ["-frames:v", "1"]
        cmd += [os.path.join(outdir, "kf_%02d.jpg")]
        p = subprocess.run(cmd, capture_output=True, text=True)
        shutil.rmtree(work, ignore_errors=True)
        if p.returncode != 0:
            sys.exit("关键画面渲染失败:\n" + p.stderr[-3000:])
        shots = sorted(glob.glob(os.path.join(outdir, "kf_*.jpg")))
        if chapters and not a.no_progress:
            # 每张关键画面按该帧时间点叠加章节进度条（与成片同一套外观与编号）
            for shot, (t, _, _) in zip(shots, picks):
                im = Image.open(shot).convert("RGBA")
                im = draw_progress_frame(im, t, duration, chapters, a.style_pack)
                im.convert("RGB").save(shot, quality=95)
        named = []
        for i, (shot, (t, name, label)) in enumerate(zip(shots, picks), 1):
            dst = os.path.join(outdir, "%02d_%05.1fs_%s.jpg" % (i, t, name))
            os.replace(shot, dst)
            named.append(dst)
            print("%02d  %5.1fs  %-14s %s" % (i, t, name, label))
        if named:
            contact_sheet(named, ["%.1fs %s" % (t, name) for t, name, _ in picks[:len(named)]],
                          os.path.join(outdir, "contact.jpg"))
        if chapters and not a.no_progress:
            print("已叠加章节进度条（%s）：%s" % (a.style_pack, "｜".join(
                "%s %s" % (fmt_ts(st), nm) for nm, st in chapters)))
        print("已输出 %d 张关键画面截图及拼图: %s（未生成或修改视频）" % (len(named), outdir))
        return

    wav = None
    if not a.no_sfx:
        track = build_sfx_track(items, duration)
        if np.abs(track).max() > 0:
            wav = os.path.join(work, "sfx.wav")
            pcm = (np.clip(track[: int(duration * SR)], -1, 1) * 32767).astype("<i2")
            with wave.open(wav, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(SR)
                wf.writeframes(pcm.tobytes())

    # 大量撕纸图层会创建很多自动缩放滤镜；限制滤镜线程，避免超出系统线程上限（EAGAIN）
    cmd = [exe, "-v", "error", "-y", "-filter_complex_threads", "1", "-filter_threads", "1", "-i", src]
    if use_second:
        cmd += ["-i", src]
    cmd += clip_args()
    cmd += image_args()
    cmd += paper_args()
    cmd += hook_args()
    maps = []
    head = "%s[%s]ass=%s[v]" % (pre or "", last or "0:v", ass_path)
    if wav:
        cmd += ["-i", wav]
        wav_idx = paper_offset + len(torn_papers) + (1 if hook_path else 0)
        chain = head + ";[%d:a]volume=%.2f[s]" % (wav_idx, a.sfx_volume)
        chain += ";[0:a][s]amix=inputs=2:duration=first:normalize=0[a]" if has_audio else ";[s]apad[a]"
        maps = ["-map", "[v]", "-map", "[a]"]
    else:
        chain = head
        maps = ["-map", "[v]"] + (["-map", "0:a?"] if has_audio else [])
    with_bar = bool(chapters) and not a.no_progress
    raw_out = os.path.join(work, "preview_no_bar.mp4") if with_bar else output
    cmd += ["-filter_complex", chain] + maps + ["-c:v", "libx264", "-crf", "18", "-preset", "fast",
                                             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                                             "-movflags", "+faststart", raw_out]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        shutil.rmtree(work, ignore_errors=True)
        sys.exit("ffmpeg 渲染失败:\n" + p.stderr[-3000:])

    if with_bar:
        # 确认剪辑后：连同所选风格包的章节进度条一起生成（与 add_progress_bar.py 完全同一套样式）
        ch_json = os.path.join(work, "chapters.json")
        with open(ch_json, "w", encoding="utf-8") as f:
            json.dump([{"name": nm, "start": st} for nm, st in chapters], f, ensure_ascii=False, indent=2)
        bar_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "add_progress_bar.py")
        p2 = subprocess.run(
            [sys.executable, bar_script, "--style-pack", a.style_pack, "--input", raw_out,
             "--chapters", "@" + ch_json, "--output", output],
            capture_output=True, text=True)
        if p2.returncode != 0:
            shutil.rmtree(work, ignore_errors=True)
            sys.exit("章节进度条叠加失败:\n" + (p2.stderr or p2.stdout)[-3000:])
    shutil.rmtree(work, ignore_errors=True)

    print("已输出: %s  (%dx%d, %.1fs)" % (output, W, H, duration))
    if with_bar:
        print("已叠加章节进度条（%s）：%s" % (a.style_pack, "｜".join(
            "%s %s" % (fmt_ts(st), nm) for nm, st in chapters)))
    print("%-13s %-14s %-8s %-12s %-7s %-8s %-14s %s" % (
        "时间", "样式", "字体", "字幕动效", "位置", "字色", "音效", "文案"))
    for it in items:
        kind = it.get("kind", "caption")
        cs = caption_style(plan) if kind == "caption" else None
        sfx = it.get("sfx") or "无"
        if sfx != "无" and not resolve_sfx(sfx):
            sfx += "(不合成)"
        label = it["text"].replace("\n", " / ").replace("|", "")
        if kind == "image" and it.get("image"):
            label += " [图片:%s]" % os.path.basename(it["image"])
        if kind == "mddoc" and it.get("md"):
            label += " [md:%s]" % os.path.basename(it["md"])
        if kind == "videodoc" and it.get("clip"):
            label += " [视频:%s · 标题:%s]" % (os.path.basename(it["clip"]), it.get("title", ""))
        if kind == "hook":
            label += " [开头钩子 %.1fs]" % (float(it["end"]) - float(it["start"]))
        print("%-13s %-14s %-8s %-12s %-7s %-8s %-14s %s" % (
            "%.1f-%.1fs" % (it["start"], it["end"]), it.get("_style") or kind,
            cs["font"] if cs else (it.get("font") or DEFAULT_FONT.get(kind, "heavy")),
            "none" if cs else it.get("anim", "none"),
            it.get("pos") or ("bottom" if kind == "caption" else DEFAULT_POS.get(kind, "center")),
            TORN_INK_HEX if (torn and it.get("_style") in ("结尾", "金句")) else
            (cs["text_color"] if cs else (it.get("text_color") or DEFAULT_COLOR.get(kind, "#FFFFFF"))),
            sfx, label))


if __name__ == "__main__":
    main()
