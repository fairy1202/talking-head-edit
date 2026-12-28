# talking-head-edit

> 口播视频剪辑技能包（Agent Skill）：把口播 / 知识分享 / 个人观点类视频，按锁定的 **16 个命名样式** 输出剪辑方案、`.md` 文案稿、关键画面截图与预览样片；方案含章节划分，文案稿按 `分:秒` 列出，关键画面截图与成片都会自动叠加固定风格的章节进度条。提供两套用户锁定的风格包：**质感**（原 16 样式）与 **撕纸感**（撕纸进度条 + 十一类撕纸画面样式），出片前二选一。

这是一个可被 AI Agent（WorkBuddy 等支持 `SKILL.md` 技能约定的工具）直接调用的剪辑技能。它固化了以下约定：

- **样式白名单**：10 个文字样式 + 5 个联动画面效果 + 开头钩子「大头伸出」= 16 个命名样式。文字样式与画面处理一一绑定、不可拆分；方案里写任何外观字段都会直接报错。
- **风格包**：`--style-pack 质感|撕纸感`（默认质感）。两套包的样式名、文案内容与镜头节奏规则一致，只有视觉表面不同；选定后不混搭、不拆改、不另造样式。
- **开头钩子**：`大头伸出` 用在视频开头讲钩子、抢停留率（0 秒开始、至少 5 秒、只叠固定口播条）；质感和撕纸感分别是「圆窗整头＋粉边」与「纸片贴纸整头＋白边（不开洞口、纸底色填充）」，把整个头＋一点肩膀抠出来、描边/白边沿整块轮廓走，由 `bighead.py` 逐帧人像分割合成；整块画面落位缩小上移让开底部字幕，并带进入回弹、停留持续缩小上移、退出淡出动画。
- **金句**：`金句` 把口播里的一句话金句放在整个画面正中（水平、垂直都严格居中）以清晰大字展示，`text` 换行分 1–3 行、自动缩字号，段内只叠固定口播条；质感＝全屏压暗 42%＋居中白色特黑体大字＋柔和投影＋上方奶油短线，撕纸感＝压暗 55%＋逐行暖白撕纸便签条＋深藏青字。
- **硬性流程**：探片 → 转写 → 写方案 JSON（含顶层 `chapters` 章节划分）→ 先出 `.md` 文案稿（含分:秒章节划分）等用户改字 → 回写方案（文本＋章节）→ 出关键画面截图（每张都带章节进度条）等用户确认 → 确认后渲染视频（连同章节进度条一起生成）。
- **素材层**：`居中图片`（叠加一张图片）、`显示md文档`（文档窗口内匀速滚动）、`视频讲解`（满屏卡片内播放讲解视频）。
- **章节进度条**：方案顶层写 `chapters`（`[{"name": "章节名", "start": 起始秒}]` 或 `"名称:秒,..."`，起始时间严格递增、首章自动对齐 0）；截图与成片自动叠加顶部章节进度条 + 卡通头像游标（质感为 72px 半透明磨砂条，撕纸感为 116px 下缘毛边撕纸带），`--no-progress` 可临时关闭；外部成片仍可用 `add_progress_bar.py` 单独补加。

---

## 样式表（16 个命名样式）

### 11 个文字/画面样式

| 文字样式 | 适用句子 | 联动画面效果 |
|---|---|---|
| **固定口播条** | 每一句口播 | 无（卡片段自动避让） |
| **编号说明卡** | 一个主题 + 2–5 条并列解释 | 主体右置 + 切场左→右推进转场 |
| **说明文字** | 长句解释、分步骤、总结句 | 压暗衬字（多行自动分列人物两侧） |
| **上下分行标题** | 章节、分层、概念标题 | 压暗衬字 |
| **大字强调** | 左右各一组短字的概括 | 缩幅底色带（原画面压暗 45% + 中央叠一层当前画面） |
| **结尾** | 结尾大字（如「谢谢观看」） | 圆形居中像 |
| **居中图片** | 重点展示一张图片 | 压暗衬字 + 图片素材层 |
| **显示md文档** | 播放一段 `.md` 提示词 | 文档窗口（80% 宽圆角卡片 + 右上圆形人物小窗 + 正文匀速滚动） |
| **视频讲解** | 播放一段讲解视频 | 文档窗口（满屏白纸面 + 顶部标题栏 + 右上圆形人物小窗） |
| **大头伸出** | 视频开头讲钩子（0 秒起、至少 5 秒，段内只叠固定口播条） | 质感＝圆窗整头/肩膀 + 粉色手绘粉笔描边 + 底部柔化淡出；撕纸感＝米白撕纸底 + 整个头/肩膀纸片贴纸 + 撕纸白边（下缘撕纸毛边，不露洞口画面）；落位缩小上移让开底部字幕，进入回弹、停留缩小上移、退出淡出 |
| **金句** | 口播里的一句话金句、点题抓重点（整屏正中清晰大字，1–3 行，段内只叠固定口播条） | 质感＝全屏压暗 42%＋居中白色特黑体大字＋柔和投影＋上方奶油短线（淡入轻放大）；撕纸感＝压暗 55%＋逐行暖白撕纸便签条（左右撕边）＋深藏青大字（纸条与文字一起上滑淡入） |

### 5 个联动画面效果（不能单独调用）

`缩幅底色带`、`主体右置`、`压暗衬字`、`圆形居中像`、`文档窗口`、`金句底幕`

每个效果都由对应文字样式自动生成，`video_fx` 必须留空。完整参数、锁定预设与取样来源见 [`references/style_whitelist.md`](references/style_whitelist.md)。

---

## 两套风格包

同一套样式名与流程，两种视觉表面，出片前二选一（`--style-pack 质感|撕纸感`，默认质感）：

| 风格包 | 内容 |
|---|---|
| **质感** | 原有全部锁定预设：16 个命名样式（10 文字 + 5 联动效果 + 大头伸出粉边版 + 金句居中白字版）＋ 72px 磨砂章节进度条，不套任何撕纸元素 |
| **撕纸感** | 撕纸章节进度条（116px、上齐平仅下缘毛边）＋ 十一类撕纸画面样式：编号说明卡左齐平/右撕边米白纸片、说明文字暖白便签纸条（深藏青字）、上下分行标题撕纸横线、大字强调左右撕边亮画幅、结尾满屏米白纸底＋圆头像两侧深藏青大字（左「谢谢」、右「观看」）、居中图片拍立得纸衬、显示md文档/视频讲解满屏纸底＋撕边窗口（视频讲解无标题栏）、固定口播条白字＋下方暖白撕纸细线、大头伸出米白纸底整头纸片贴纸＋白边、金句逐行暖白撕纸便签条＋深藏青大字 |

两套包的文字内容、镜头节奏、圆形取景（脸居中、露肩膀背景）与素材层规则一致；每个样式的纸面几何、入场/出场动画节奏与「质感」的差异见 [`references/style_packs.md`](references/style_packs.md)。两套包默认输出文件名不同，同一目录分别渲染不会互相覆盖。

---

## 目录结构

```text
talking-head-edit/
├── SKILL.md                              # 技能说明：工作流程、风格包选择、16 个样式表、禁止事项
├── README.md
├── assets/
│   ├── caption_style_reference.png       # 「固定口播条」参考截图
│   ├── hook_bighead_quality.jpg          # 「大头伸出」质感·粉边版参考画面
│   ├── hook_bighead_torn.jpg             # 「大头伸出」撕纸感·白边版参考画面
│   ├── jinju_quality.jpg                 # 「金句」质感·居中白字版参考画面
│   ├── jinju_torn.jpg                    # 「金句」撕纸感·逐行便签条版参考画面
│   └── cartoon-avatar.png                # 章节进度条默认卡通游标
├── references/
│   ├── style_whitelist.md                # 16 个样式参数速查
│   ├── style_packs.md                    # 质感 / 撕纸感两套风格包规格、几何与动画规范
│   ├── chapter_progress.md               # 章节进度条固定样式与头像定制
│   └── chapter_progress_migration.md     # 已有旧进度条成片的迁移方法
└── scripts/
    ├── analyze_video.py                  # 探片：时长/画幅/亮度/主色/缩略图
    ├── render_preview.py                 # 方案校验、文案稿、截图与预览渲染（含 --style-pack）
    ├── bighead.py                        # 「大头伸出」开头钩子逐帧抠像合成
    ├── personmask_batch.swift            # macOS Vision 批量人像分割 + 人脸框（bighead.py 自动编译）
    ├── chapter_overlay.py                # 章节划分解析 + 截图按时间点叠加章节进度条
    ├── add_progress_bar.py               # 章节进度条叠加（统一入口，按 --style-pack 分流）
    └── add_torn_progress_bar.py          # 撕纸感章节进度条实现
```

---

## 安装

把本目录放到技能目录即可（个人级或项目级二选一）：

```bash
# 个人级（所有项目可用）
git clone https://github.com/fairy1202/talking-head-edit.git ~/.workbuddy/skills/talking-head-edit

# 或项目级
git clone https://github.com/fairy1202/talking-head-edit.git <你的项目>/.workbuddy/skills/talking-head-edit
```

依赖：

```bash
python3 -m pip install numpy pillow imageio-ffmpeg
```

- 需要 Python 3.9+；`ffmpeg` 优先使用 `imageio-ffmpeg` 自带的版本。
- 字体与字号按 **macOS**（苹方、冬青黑体、宋体、楷体等）校准，Windows / Linux 已配字体回退，但字形与排版效果可能略有差异。
- 「大头伸出」的逐帧人像分割依赖 **macOS Vision**：首次使用会自动用 `swiftc`（Xcode Command Line Tools）编译 `scripts/personmask_batch.swift` 并缓存在 `~/Library/Caches/talking-head-edit`。5 秒钩子（150 帧）约需 1.5–2.5 分钟；其他样式不受影响，非 macOS 只在使用「大头伸出」时报错。

---

## 快速开始

以下命令中的 `<skill-dir>` 指本仓库所在目录。`--style-pack 质感|撕纸感` 可加在文案稿、截图与渲染命令上（默认 `质感`），先定风格包再出片。

### 1. 探片

```bash
python3 <skill-dir>/scripts/analyze_video.py --input "/绝对路径/视频.mp4"
```

输出 `<视频名>_探片/analysis.json`、`contact.jpg` 与分段亮度信息，用来确认时长、画幅、人物位置和背景明暗。

### 2. 转写

用你常用的转写工具拿到逐句文稿与时间点（例如 WorkBuddy 的 `AudioTranscribe`，或剪映 / SRT）。

### 3. 写方案 JSON

只写内容字段，不写任何外观参数：

```json
{
  "video": "/绝对路径/视频.mp4",
  "chapters": [
    {"name": "开头", "start": 0},
    {"name": "第一章", "start": 30},
    {"name": "结尾", "start": 300}
  ],
  "items": [
    {"start": 0.0, "end": 5.2, "style": "大头伸出", "text": "开头钩子：大模型其实是金鱼脑"},
    {"start": 0.2, "end": 2.0, "style": "固定口播条", "text": "你现在用的大模型 其实是个金鱼脑"},
    {"start": 5.2, "end": 8.8, "style": "编号说明卡",
     "text": "记忆层做了什么\n规矩、偏好、背景写成文件\n每次对话启动时自动加载",
     "item_starts": [5.7, 7.1], "sfx": "鼠标单击"},
    {"start": 26.8, "end": 29.6, "style": "大字强调", "text": "记 做\n连 造", "sfx": "叮"},
    {"start": 40.0, "end": 43.5, "style": "居中图片", "text": "看这张架构图",
     "image": "/绝对路径/架构图.png"},
    {"start": 44.0, "end": 52.0, "style": "显示md文档", "text": "播放这份提示词",
     "md": "/绝对路径/prompt.md"},
    {"start": 52.0, "end": 60.0, "style": "视频讲解", "text": "看这段讲解",
     "title": "顶部标题文案", "clip": "/绝对路径/讲解视频.mp4"}
  ]
}
```

### 4. 先出 `.md` 文案稿（给用户改字）

```bash
python3 <skill-dir>/scripts/render_preview.py --plan plan.json --text-plan "文案方案.md"
```

导出样式表 + 每段文本 + 口播文稿 + 素材小节 + `分:秒` 章节划分。此步骤不生成图片也不生成视频；`--apply-text` 会把文字与章节修改一起写回 JSON。

### 5. 用户改完文字稿后回写

```bash
python3 <skill-dir>/scripts/render_preview.py --plan plan.json --apply-text "文案方案.md"
```

`说明文字` 里细体 / 粗体用 `|` 分隔，换行写 `<br>`。

### 6. 出关键画面截图（等用户确认）

```bash
python3 <skill-dir>/scripts/render_preview.py --plan plan.json --stills "关键画面"
# 指定时间点
python3 <skill-dir>/scripts/render_preview.py --plan plan.json --stills "关键画面" --stills-times "3.0,27.8,67.8"
```

输出每个样式段「文字已全部出现」的代表帧与拼图 `contact.jpg`；每张截图都按该帧时间点叠加所选风格包的章节进度条（当前章高亮、已播区间、头像游标位置与成片一致）。此步骤只出图，不修改视频。

### 7. 用户确认后只渲染一个合并视频

```bash
python3 <skill-dir>/scripts/render_preview.py --plan plan.json --style-pack 撕纸感
```

默认在当前目录只生成一个合并视频：质感为 `<视频名>_字幕预览.mp4`，撕纸感为 `<视频名>_撕纸感字幕预览.mp4`，字幕、花字、音效与章节进度条合在同一视频中。中间字幕版自动清理，原片不改动，同时打印执行表（样式名 / 时间 / 文案 / 音效）。

### 8. 给已有视频单独补加章节进度条（可选）

```bash
# 质感（默认）：顶部 72px 白色半透明磨砂条
python3 <skill-dir>/scripts/add_progress_bar.py \
  --input "/绝对路径/成片或视频.mp4" \
  --chapters "背景:0,大语言模型:30.79,AI工作流:82.90,结尾:309.95"

# 撕纸感：116px 撕纸带（上齐平、下缘毛边）＋圆点黑线进度＋头像游标
python3 <skill-dir>/scripts/add_progress_bar.py --style-pack 撕纸感 \
  --input "/绝对路径/成片或视频.mp4" \
  --chapters "背景:0,大语言模型:30.79,AI工作流:82.90,结尾:309.95"
```

质感为顶部 72px 白色半透明条、已播区间压暗、分段竖线、当前章高亮、卡通头像游标、自动编号；撕纸感为 116px 暖白撕纸带、圆点黑线进度轨、当前章白胶囊、头像游标。参数与头像定制见 [`references/chapter_progress.md`](references/chapter_progress.md)，撕纸规格见 [`references/style_packs.md`](references/style_packs.md)。

---

## 命令行速查

`render_preview.py`

| 参数 | 作用 |
|---|---|
| `--plan <json>` | 方案文件（必填） |
| `--style-pack 质感\|撕纸感` | 风格包（默认 `质感`）；撕纸感输出 `<原名>_撕纸感字幕预览.mp4` |
| `--text-plan <md>` | 导出 `.md` 文案方案 |
| `--apply-text <md>` | 把改好的文案方案（文本、素材路径、章节划分）写回 JSON |
| `--out-plan <json>` | `--apply-text` 的输出方案路径 |
| `--stills <dir>` | 只出关键画面截图 |
| `--stills-times "1.0,2.5"` | 指定截图时间点 |
| `--no-progress` | 不叠加章节进度条（默认截图与成片都自动叠加） |
| `--output <mp4>` | 指定成片输出路径 |
| `--no-sfx` / `--sfx-volume <x>` | 关闭音效 / 调整音效音量（默认 0.6） |
| `--allow-legacy` | 仅用于重渲染旧方案，新方案不要用 |

`analyze_video.py`：`--input <mp4>`（必填）、`--every <秒>`（抽帧间隔，默认 2）、`--out <dir>`

`add_progress_bar.py`：`--input <mp4>`、`--chapters "名称:秒,..."` 或 `@chapters.json`（必填）、`--style-pack 质感|撕纸感`、`--output <mp4>`、`--avatar <png>`、`--font <ttf>`、`--played-color <color@alpha>`（仅质感）、`--position top|bottom`（仅质感）、`--no-numbering`

---

## 规则要点

- **风格包走命令行**：`--style-pack 质感|撕纸感` 是命令行选项，不写进方案 JSON；方案里仍只写内容字段，两套包共用同一份方案。
- **禁止字段**：`kind`、`font`、`anim`、`text_color`、`box_color`、`box_alpha`、`size`、`letter_spacing`、`panel_style`、`image_scale`、`doc`、`doc_h`、`pip` 等任何外观参数；`video_fx` 必须为空。
- **允许字段**：`style`、`start`、`end`、`text`、`sfx`、`item_starts`，以及 `pos`、`x`、`y`、`circle_x`、`circle_y`；素材字段 `image`（居中图片）、`md`（显示md文档）、`title` / `clip`（视频讲解）；顶层必须有 `chapters`（仅 `name` / `start`），例外 `"caption_style": {"box_alpha": 0.3}`。
- **素材段不与其他花字重叠**：`居中图片`、`显示md文档`、`视频讲解` 段内不要叠加其它文字样式。
- **音效**：只配在花字出现的那一下，可用剪映音效名或 `pop`、`ding`、`click`、`shutter`、`whoosh`、`page`、`bubble`、`hit`、`spring`、`type`。
- **预览 ≠ 成片**：预览用系统字体与合成占位音效，联动画面效果由脚本裁切 / 合成；正式成片按脚本打印的执行表在剪映里完成（详见 `SKILL.md` 第 9 节）。

---

## 说明

- 仓库不包含任何示例视频、人物截图或成片素材，仅包含技能定义、脚本文档与两张小尺寸参考素材。
- 当前未附带开源许可协议，默认保留所有权利；如需指定许可，请在 GitHub 仓库中添加 `LICENSE` 文件。

---

更多细节与完整工作流请直接阅读 [`SKILL.md`](SKILL.md)。
