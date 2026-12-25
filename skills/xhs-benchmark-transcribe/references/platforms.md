# 平台抓取规则参考（小红书 / 抖音）

## 小红书（`xiaohongshu.com`）

### 列表页
- 主页作品网格里的作品卡片通常有 `a.cover[href*="/user/profile/<userId>/"]`。
- 视频卡片通常包含 `.play-icon`，或 SVG `use` 指向 `#play-s`。没有播放角标的卡片视为图文笔记。
- 卡片 footer 通常包含 `.title` 标题，以及列表层级的点赞数 `.count`。
- 慢速滚动主页，收集 href 中匹配 `/user/profile/<userId>/<24位hex笔记ID>` 的唯一 note ID，直到连续多次滚动没有新增卡片。保存完整链接（**务必保留 `xsec_token` 等参数**）。

### 详情页
打开卡片 URL 或带完整参数的 `/explore/<noteId>` URL。优先从页面嵌入状态 `window.__INITIAL_STATE__` 提取：
- `state.note.noteDetailMap[<noteId>].note.noteId` → `postId`
- `note.type` → `video` / `normal`
- `note.title` → `title`
- `note.desc` → `description`
- `note.time`（毫秒级时间戳）→ `new Date(note.time).toISOString().slice(0, 10)` 作为 `publishDate`
- `note.tagList[].name` → `tags`
- `note.interactInfo.likedCount` → `likeCount`
- `note.interactInfo.collectedCount` → `favoriteCount`
- `note.interactInfo.commentCount` → `commentCount`
- `note.interactInfo.shareCount` → `shareCount`
- `note.video.media.video.duration` → `durationSec`
- `note.video.media.stream` 或页面 `<meta property="og:video">` → `videoMediaUrl`（供本机脚本提取原声转文字）

备用 meta 标签：
- `og:type`、`og:title`、`og:url`
- `og:xhs:note_like`、`og:xhs:note_collect`、`og:xhs:note_comment`
- `og:videotime`、`og:video`、`description`

---

## 抖音（`douyin.com`）

### 列表页（优先捕获接口，一次拿全字段）
抖音主页采用虚拟列表并通过 XHR 翻页拉取 `/aweme/v1/web/aweme/post/`（每批约 18 条），响应里一次带齐全字段，不必逐条进详情页：
1. 在页面注入只读的 **fetch + XMLHttpRequest 双钩子**，捕获 `/aweme/v1/web/aweme/post/` 响应，把每批 `aweme_list` 累积到 `window.__cap`。
2. 慢速向下滚动主页触发逐批加载，直到连续多次无新增即到底。
3. 按 `aweme_id` 去重、`create_time` 倒序归一化。大批量数据直接用页面内 `Blob + a.download` 下载为 `rows.json` 落地，避免工具返回截断。

字段映射（`aweme_list[]` 每条）：
- `aweme_id` → `postId` 与 `videoUrl`（`https://www.douyin.com/video/<id>`）
- `desc` → `title` / `description`
- `create_time`（秒级时间戳，乘 1000 转日期）→ `publishDate`
- `statistics.{digg_count, collect_count, comment_count, share_count}` → `likeCount` / `favoriteCount` / `commentCount` / `shareCount`
- `video.duration`（毫秒 ÷ 1000）→ `durationSec`
- `text_extra[].hashtag_name` → `tags`
- `video.play_addr.url_list[0]` 或网页端 DASH 音频流 `media-audio-und-mp4a` → `audioMediaUrl` / `videoMediaUrl`（**注意**：抖音网页端播放器若使用 DASH 分离音视频流，`media-video-*` 仅含画面无声音，需优先保存 `media-audio-*` 到 `audioMediaUrl` 供本机脚本直接提取原声）

### 详情页（仅当列表接口拿不到时兜底）
逐条打开 `/video/<id>` 读取嵌入状态或页面可见指标，字段名同上。若页面只显示相对时间，记录可见原文并在结果中说明。

---

## 计数归一化
- `1,234` → `1234`
- `1.2万` → `12000`
- `3万+` → `30000`
- 无法解析的行不要丢弃，在 `error` 字段记明原因。
