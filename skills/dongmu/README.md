# dongmu：短视频与内容研究工具箱总调度台

`dongmu-skill` 的统一入口技能。安装后在对话中输入 `/dongmu`，即可：

1. **自动路由与多技能串联**：不用记单个 Skill 英文名，直接发口播音视频、`.srt` 字幕或小红书/抖音对标链接，自动调度 `subtitle-srt` → `srt-to-broll` → `video-bgm` 或 `xhs-benchmark-transcribe` / `wechat-moments-archive`。
2. **运行视频三位编号同款工作流**：在「我是东木」视频中拿到三位编号（如 `001`）后，输入 `/dongmu 001` 直接复现同款流程；输入 `/dongmu 隐藏款` 可查看当前已发布的全部编号。
3. **24 小时静默更新提醒与一键同步**：有新开源剪辑/运营工具上线时自动在任务末尾轻量提醒，输入 `更新 dongmu-skill` 即可一键同步。

---

> **出处**：东木开源工具箱 [`woshidongmu/dongmu-skill`](https://github.com/woshidongmu/dongmu-skill)（全网同名「**我是东木**」）｜使用条款见仓库根目录 [LICENSE](../../LICENSE)。
