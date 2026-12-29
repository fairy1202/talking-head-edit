# 章节进度条（质感 / 撕纸感 / 高级感三套风格包）参考

触发词：用户说「加章节进度」「加章节进度条」「加进度条」「按章节划分进度条」。

三套风格包在进度条上同样**三选一、不混搭**；游标统一使用原始圆形卡通头像 `assets/cartoon-avatar.png`（高级感也不改方形）：
- **质感**：本文件下半部分的 72px 白色磨砂条（`--style-pack 质感`，默认），实现脚本 `scripts/add_progress_bar.py`。
- **撕纸感**：116px 上齐平/下缘毛边撕纸带＋黑线圆点＋当前章胶囊＋56px 头像游标，规格见 `references/style_packs.md` §1，实现脚本 `scripts/add_torn_progress_bar.py`（经统一入口 `scripts/add_progress_bar.py --style-pack 撕纸感` 调用）。
- **高级感**：132px 顶部极简海盐章节带（浅海盐白圆角底＋雾蓝未播轨＋深海墨已播轨＋节点）、海盐白细描边当前章胶囊、64px 原始卡通圆形头像游标、右上角总时长；规格见 [`premium_style_pack.md`](premium_style_pack.md) §1，实现脚本 `scripts/add_premium_progress_bar.py`（经 `scripts/add_progress_bar.py --style-pack 高级感` 调用；静帧见 `scripts/premium_progress.py`）。

生成前先确认用户选哪套；默认头像：`assets/cartoon-avatar.png`。

章节进度条是**后期叠加层**，不属于 16 个命名样式、不改样式白名单；**方案 JSON 顶层写 `chapters`（章节划分）即可**：

```json
"chapters": [
  {"name": "背景", "start": 0},
  {"name": "大语言模型", "start": 30.79},
  {"name": "结尾", "start": 309.95}
]
```

也支持字符串 `"背景:0,大语言模型:30.79,结尾:309.95"`。首章不是 0 时自动补「开头:0」；起始时间必须严格递增、不超过视频时长。
- `--text-plan` 导出的文案方案在开头摘要与「七、章节划分」按**分:秒（`mm:ss`）**列出，可直接改章节名与开始时间，`--apply-text` 写回方案；
- `--stills` 的每张关键画面截图与 `contact.jpg` 按该帧时间点叠加章节进度条（当前章高亮、已播线长、头像游标位置都按该时间点渲染，`scripts/chapter_overlay.py`）；
- 确认后渲染成片自动连同章节进度条一起生成（`render_preview.py` 内部调用本脚本，自动编号规则一致）；`--no-progress` 可临时关闭。
- 本文件下面的命令仍可用于给**没有 `chapters` 的外部视频/旧成片**单独补加进度条。

## 命令

```bash
python3 <skill-dir>/scripts/add_progress_bar.py \
  --input "/path/to/video.mp4" \
  --chapters "背景:0,大语言模型:30.79,AI工作流:82.90,AI智能体:122.69,如何选择:257.81,结尾:309.95"
```

- `--chapters`：逗号分隔的 `名称:起始秒`，或 `@/path/to/chapters.json`（JSON 数组 `[{"name": "...", "start": 0}, ...]`）；首章起点自动对齐到 0。
- `--output`：输出路径，默认在输入同目录生成 `<原名>_章节进度条.mp4`；**始终保留原视频不覆盖**。
- `--avatar`：圆形头像 PNG，默认 `assets/cartoon-avatar.png`。
- `--font`：中文字体路径，默认自动探测（macOS 优先 Hiragino Sans GB）。
- `--played-color`：已播区间叠加色，默认 `black@0.48`。
- `--position`：`top`（默认，画面顶部）或 `bottom`。
- `--no-numbering`：关闭自动编号。
- `--style-pack`：`质感`（默认）、`撕纸感` 或 `高级感`。选 `撕纸感` 时转发到 `scripts/add_torn_progress_bar.py`；选 `高级感` 时转发到 `scripts/add_premium_progress_bar.py`。两者都沿用 `--input / --chapters / --output / --avatar / --font / --no-numbering`；**样式锁定，不支持 `--position bottom` 与 `--played-color`**；撕纸感默认输出 `<原名>_撕纸感章节进度条.mp4`，高级感默认输出 `<原名>_章节进度条.mp4`，均仅支持顶部。

自动编号规则：除首章名为「开头」、末章名为「结尾／收束／总结」外，其余依次加 `1. `、`2. `… 前缀；若任一章节名已自带数字编号，则整体不再自动编号。

撕纸感命令示例：

```bash
python3 <skill-dir>/scripts/add_progress_bar.py --style-pack 撕纸感 \
  --input "/path/to/video.mp4" \
  --chapters "背景:0,大语言模型:30.79,AI工作流:82.90,AI智能体:122.69,如何选择:257.81,结尾:309.95"
```

高级感命令示例（极简海盐章节带＋原始卡通头像游标，仅顶部）：
```bash
python3 <skill-dir>/scripts/add_progress_bar.py --style-pack 高级感 \
  --input "/path/to/video.mp4" \
  --chapters "背景:0,大语言模型:30.79,AI工作流:82.90,AI智能体:122.69,如何选择:257.81,结尾:309.95"
```

## 固定样式规格（1920×1080 基准，其余分辨率按宽度等比缩放；2026-12-27 定稿，迭代时同步更新脚本默认值）

| 元素 | 参数 |
|---|---|
| 底条 | 全宽贴画面顶部（`--position top`，默认），高 72px，白色半透明 `0.22` |
| 已播区间 | 宽度随 `t/总时长`，叠加黑色 `0.48`（在白色磨砂底条上呈偏黑深色带，明显区别于未播浅白条）；可用 `--played-color` 调整 |
| 章节分段 | 按各章起始时间占比划分宽度，段首 2px 竖线（高 44px，白 `0.45`） |
| 章节文字 | 26px 中文，白色，当前章 alpha `1.0`、其余 `0.85`，极轻黑阴影 `0.15`，段首右移 40px；当前章高亮在章节起点/终点各 `0.20s` 缓入缓出，避免亮度硬跳 |
| 卡通游标 | 56px 圆形 PNG（白描边），中心对齐真实进度，浮于条下缘（顶部版，顶边与文字底边相切）或条上缘（底部版），不遮挡章节名与字幕 |
| 视频编码 | libx264 `-crf 18 -preset fast -pix_fmt yuv420p`，音频 `-c:a copy`，`+faststart` |

默认游标形象已确认：黑长发、空气刘海、暖黄色针织毛衣、浅奶油圆底、扁平插画风。

## 顶部遮挡提示

进度条默认在画面顶部 0–72px（1080p 基准，随宽度缩放）：

- 「视频讲解」满屏段顶部标题栏（0–9%H，1080p 约 97px）会被压住；
- 「显示md文档」卡片右上角圆窗上缘（pip_top=0.05H，约 54px 起）会被盖一点；卡片纸面与标题栏从 108px 起不受影响；
- 与上述样式同片时先告知用户；需要时 `--position bottom`（但底部 72px 会压住「固定口播条」字幕条，必须让用户确认取舍），或用 `--no-numbering` 等参数时仍不改样式。

## 头像定制（仅当用户明确要求换成新视频博主形象时）

1. 从视频中抽取一张正面、无遮挡的清晰帧，裁出人脸区域作为参考图。
2. 用 `ImageGen` 以该帧为参考转换为同风格卡通头像：扁平矢量插画、柔和暖色调、浅奶油色纯色圆形背景、头部居中占画面约 70%、无文字与装饰、适合缩至 56px 仍清晰。
3. 先输出头像图片给用户确认风格，确认后再裁成 160×160 内切圆并加 5px 白色描边（透明底 PNG），通过 `--avatar` 传入脚本重渲染。

## 已有旧版进度条时

不要在旧条之外再叠一层；先看 `references/chapter_progress_migration.md`（原片能找到时始终优先从原片重渲染）。
