# talking-head-edit

> 口播视频剪辑技能包（Agent Skill）：把口播 / 知识分享 / 个人观点类视频做成有章节进度条、固定口播条、联动花字和音效的成片。技能有 **海盐蓝、雾玫粉、杏桃香槟、薰衣月砂、森雾亚麻、晴空柔黄、竹月茶金** 七套配色包，共用 **12 个命名样式**（第 12 个是整屏收束页 **`结尾卡片`**）。

## 核心约定

- **七套配色包**：`海盐蓝`、`雾玫粉`、`杏桃香槟`、`薰衣月砂`、`森雾亚麻`、`晴空柔黄`、`竹月茶金`。七套只差颜色与同色系罗盘游标，样式、版式、字体、章节条几何、动画完全一致。
- **先出剪辑方案，再选配色**：文案方案阶段不选配色；用户确认剪辑方案后，根据画面、穿衣颜色与视频内容从七套中推荐一套，**等用户确认后**才带 `--style-pack` 出关键画面与成片。没有默认配色，未确认时相关命令会报错。
- **12 个命名样式**：固定口播条、编号说明卡、说明文字、上下分行标题、大字强调、结尾、居中图片、显示md文档、视频讲解、钩子、金句、结尾卡片。
- **样式锁定**：文字样式与画面处理一一绑定；外观字段（字体、颜色、字号、动画等）一律报错，配色也不写入方案 JSON。
- **硬性流程**：探片 → 转写 → 写方案 JSON → 同时生成配套 `动效方案.md`（video-shotcraft） → 出 `.md` 文案稿等用户改字 → `--apply-text` 回写 → 等用户确认剪辑方案 → **推荐配色并等确认** → 出关键画面截图等确认 → 才渲染预览片。
- **章节进度条**：方案顶层写 `chapters`（数组或 `"名称:秒,..."`），截图与成片自动叠加 132px 章节带、胶囊高亮与同色系罗盘游标；`--no-progress` 可关闭。
- **素材层**：`居中图片`（`image`）、`显示md文档`（`md`）、`视频讲解`（`clip` + `title`）。
- **动效方案只是附加稿**：每次出剪辑方案时生成，不写入 `plan.json`，不自动进入截图或成片。

## 七套配色包

| 配色包 | 主要颜色 | 适合 |
|---|---|---|
| **海盐蓝** | 雾蓝 `#DBE9EA` → 海盐白 `#F8F9F4` → 奶白 `#F3E9DD`；海盐蓝 `#A8C3D6`；深海墨 `#273A46` | 工具、AI、效率、知识分析；冷白 / 蓝绿灰画面与穿搭 |
| **雾玫粉** | 雾玫粉 `#D8B4B6`、珍珠白 `#F7F2EE`、暮灰棕 `#A78F88`、可可深墨 `#4A3A35` | 美妆、穿搭、审美、情绪；豆沙粉 / 灰玫 / 珍珠白 / 暖棕画面与穿搭，气质精致微雾 |
| **杏桃香槟** | 杏桃橘 `#F0C4A8`、香槟米 `#EAD8C4`、晨雾粉 `#F6E2DB`、深可可 `#4B382D` | 日常、家居、手作、生活记录、轻治愈、春夏；杏色 / 奶油橘 / 香槟米暖亮画面与穿搭 |
| **薰衣月砂** | 薰衣紫 `#B9AFD8`、月砂灰 `#D7D1DC`、奶霜白 `#F2EEEA`、深灰紫 `#413A50` | 情绪、审美、读书、夜间氛围；薰衣紫 / 灰紫 / 奶霜白穿搭，雾感梦幻 |
| **森雾亚麻** | 森雾青 `#7FA69A`、亚麻米 `#E6DCC8`、苔灰绿 `#B5C1B0`、深林墨 `#30443A` | 植物、家居、手作、户外、棉麻慢生活；森雾青 / 苔灰绿 / 亚麻米画面与穿搭 |
| **晴空柔黄** | 晴空蓝 `#A8C7E8`、柔雏黄 `#F3E1A0`、云纱白 `#F8F7F1`、深蓝墨 `#2C3F58` | 学习、旅行、夏日、轻知识；晴空蓝 × 柔雏黄 × 云纱白，明亮轻快 |
| **竹月茶金** | 竹月青 `#89A8A0`、玉脂白 `#F1EFE7`、浅茶金 `#D7C5A1`、深松墨 `#31433B` | 茶文化、东方美学、手作、阅读、香道；竹青 / 玉白 / 浅茶金，清雅宁静 |

配色推荐规则和确认话术见 [`references/palette_guide.md`](references/palette_guide.md)，七套完整色值与共用版式见 [`references/premium_style_pack.md`](references/premium_style_pack.md)。

## 样式表（七套配色共用）

| 样式 | 用途 | 锁定版式要点 |
|---|---|---|
| 固定口播条 | 逐句口播字幕 | 深色半透圆角框＋浅色细描边＋浅色 semibold 字，无前置标记；按版式自动落位 |
| 编号说明卡 | 主题＋2–5 条要点 | 左文右画幅；标题与圈号要点逐条落定 |
| 说明文字 | 解释、步骤、总结句 | 满幅视频压暗；多行分列人物左右；`\|` 前半细后半粗 |
| 上下分行标题 | 章节、分层、概念标题 | 左侧标题组＋右侧圆角视频；小引题 / 大标题 / 步骤提示 |
| 大字强调 | 左右两组短字/数字 | 中间正方形人像；左右大字与细线 |
| 结尾 | 片尾收束页（默认不显示大字） | 浅色渐变底，正方形肖像居中＋细线；`text` 留空只留肖像，填写后才在两侧显示文字 |
| 居中图片 | 展示一张图 | 浅色画册页，图片加白边居中，不压暗 |
| 显示md文档 | 播放 .md 提示词 | 浅色文档窗＋标题栏＋右上正方形真人小窗；正文匀速滚动 |
| 视频讲解 | 播放一段讲解视频 | 16:9 圆角画幅＋方形小窗；从 0 秒播放，超长截尾、过短停末帧、默认静音 |
| 钩子 | 开头钩住观众 | 0 秒起、≥5 秒、仅叠固定口播条；画面缩为居中 1280×720 白边圆角框，不做抠像 |
| 金句 | 口播金句点题 | 浅色渐变底，上方正方形小像＋居中深色大字（1–3 行） |
| **结尾卡片** | **整屏收束归纳（方案 A·一页总表）** | **标题＋副题＋右上总数；圆角浅色卡内 2–5 行四栏对照表；段内不叠口播条、不与其它样式重叠** |

结尾卡片细节见 [`references/ending_card.md`](references/ending_card.md)。

## 安装与依赖

```bash
python3 -m pip install numpy pillow imageio-ffmpeg
```

把本目录放到支持 `SKILL.md` 约定的技能位置即可：个人级 `~/.agents/skills/talking-head-edit/`、项目级 `.dsh/skills/talking-head-edit/`，或其它 Agent 工具对应的项目技能目录。

需要 FFmpeg 可执行文件（`imageio-ffmpeg` 自带一份）；中文字体使用系统苹方 / 冬青黑体（macOS），Windows / Linux 会自动回退到微软雅黑 / Noto Sans CJK。

## 快速开始

```bash
# 1. 先出文案稿（此时不选配色、不生成图片或视频）
python3 scripts/render_preview.py --plan plan.json --text-plan 文案方案.md
python3 scripts/render_preview.py --plan plan.json --apply-text 文案方案.md

# 2. 用户确认剪辑方案后，推荐配色并等用户确认；确认后才出关键画面
python3 scripts/render_stills_windowed.py --plan plan.json --style-pack 海盐蓝 --stills 关键画面

# 3. 用户确认截图后再出成片
python3 scripts/render_preview.py --plan plan.json --style-pack 海盐蓝
```

成片默认输出到当前工作目录的 `<原视频名>_<配色包>字幕预览.mp4`（如 `_海盐蓝`、`_雾玫粉`），原片不覆盖。给已有视频单独补章节条（同样先确认配色）：

```bash
python3 scripts/add_progress_bar.py --input 成片.mp4 \
  --chapters "开场:0,五种模式:30,总结:260" --style-pack 雾玫粉
```

## 结尾卡片

```json
{
  "start": 300.0,
  "end": 306.0,
  "style": "结尾卡片",
  "title": "五种模式，各就各位",
  "subtitle": "从默认主力到实验基线，按任务选",
  "rows": [
    {
      "name": "标准模式",
      "tag": "standard",
      "what": "全功能主力：模型直接调用原生工具，文件、\n终端、联网、Skills、计划、子 Agent 都在",
      "fit": "日常编程、文件处理、\n资料整理",
      "boundary": "默认首选，\n不是“最强”排名"
    },
    {
      "name": "聊天模式",
      "tag": "chat",
      "what": "轻量对话：只保留联网搜索 / 抓取",
      "fit": "纯聊天、脑暴、查最新信息",
      "boundary": "不读写文件，不运行命令"
    }
  ]
}
```

- `rows` 为 2–5 行，每行 `name / tag / what / fit / boundary` 五个字段；字段内可用 `\n` 手动断行。
- 整屏卡片段内不再叠固定口播条或任何其他样式；全片只能有一张。
- 文案稿第八节改标题/副题/眉题/徽标，第九节改每一行；`--apply-text` 会写回 JSON。
- 完整说明见 [`references/ending_card.md`](references/ending_card.md)。

## 目录结构

```text
talking-head-edit/
├── SKILL.md                         # 技能主说明：工作流程、配色推荐与确认、12 样式
├── README.md
├── assets/
│   ├── chapter-cursor-compass.png       # 海盐蓝罗盘游标
│   ├── chapter-cursor-compass-rose.png  # 雾玫粉罗盘游标
│   ├── chapter-cursor-compass-apricot.png # 杏桃香槟罗盘游标
│   ├── chapter-cursor-compass-lilac.png # 薰衣月砂罗盘游标
│   ├── chapter-cursor-compass-sage.png  # 森雾亚麻罗盘游标
│   ├── chapter-cursor-compass-sky.png   # 晴空柔黄罗盘游标
│   ├── chapter-cursor-compass-tea.png   # 竹月茶金罗盘游标
│   ├── premium_samples/                 # 海盐蓝 12 样式参考图
│   ├── rose_samples/                    # 雾玫粉示例截图
│   ├── apricot_samples/                 # 杏桃香槟示例截图
│   ├── lilac_samples/                   # 薰衣月砂示例截图
│   ├── sage_samples/                    # 森雾亚麻示例截图
│   ├── sky_samples/                     # 晴空柔黄示例截图
│   └── tea_samples/                     # 竹月茶金示例截图
├── references/
│   ├── premium_style_pack.md        # 七套配色与共用版式规格
│   ├── palette_guide.md             # 配色推荐规则与确认话术
│   ├── ending_card.md               # 结尾卡片（方案 A）规格与字段
│   └── shotcraft_motion_plan.md     # 每次出方案的配套动效规则
└── scripts/
    ├── analyze_video.py             # 探片
    ├── render_preview.py            # 入口：校验 / 文案稿 / 成片
    ├── render_stills_windowed.py    # 窗口化关键画面截图
    ├── style_palettes.py            # 七套配色包色值与游标映射
    ├── premium_pack.py              # 七套共用渲染器（含结尾卡片）
    ├── premium_progress.py          # 章节条静帧几何
    ├── add_progress_bar.py          # 章节进度条入口与共用工具
    ├── chapter_overlay.py           # 章节解析、截图叠条
    └── add_premium_progress_bar.py  # 章节带成片叠加
```

## 关键边界

- 只使用 `STYLE_NAMES` 中的 12 个样式；不要自己写 `video_fx`、颜色、字体、动画等外观字段。
- 配色包不在 `plan.json` 里，也不由程序自行默认；**必须在剪辑方案确认后推荐并等用户确认**。
- 结尾卡片只支持 16:9，并且卡片段内不得与任何其他条目时间重叠。
- 用户未确认文字稿前不出图；未确认剪辑方案前不推荐配色；未确认配色前不出图；未确认截图前不渲染视频。
- 交付成片时一并给出执行表（样式 / 时间 / 文案 / 音效）、章节划分和所选配色包。
