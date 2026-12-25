# Boilerplate（竖屏动态 B-roll 脚手架模板）

在新建好的 `remotion-app/` 目录中，按下方映射拷入这些开箱即用的基础组件：

```
remotion-app/src/
  theme/colors.ts                 ← colors.ts（内置 warm 人文深暖乌木金 + tech 科技深色双主题）
  theme/fonts.ts                  ← fonts.ts（人文宋体 + Noto Sans SC + JetBrains Mono）
  theme/motion.ts                 ← motion.ts（1.3~2.4s 慢呼吸缓动 + cueProgress 逐句吐字锁拍）
  components/BgGrid.tsx           ← BgGrid.tsx（深暖同心星轨暗幕 / 科技慢漂移网格）
  components/BrollFrame.tsx       ← BrollFrame.tsx（9:16 竖屏安全区外框，预留底部 y>=1380 字幕净空）
  Root.tsx                        ← Root.tsx.template（重命名为 Root.tsx 并注册 Composition）
remotion-app/render_all.sh        ← render_all.sh.template（重命名为 render_all.sh 并填入渲染列表）
```

## 参考示范组件

提供两个不同创作范式的完整组件供参考（严禁把所有内容机械硬套同一种卡片）：

- **`example_bespoke_metaphor.tsx`（优先范式：原生语义隐喻）** — 提炼台词背后的物理/空间关系（光学狭缝过滤海量噪点穿透出「真问题」），单屏仅 9 字，用 `cueProgress` 将三拍变化严格锁在对应台词开口秒数。
- **`example_weight_balance.tsx`（基础几何骨架：动态权重天平）** — 适用于明确的二选一权重取舍或条件反转，示范如何顺应口播真实语序（先亮右盘、再亮左盘、最后压下横梁亮出 `＞`），绝不抢跑剧透。

## 批量渲染

在 `render_all.sh` 中填好 `"CompositionID:输出文件名.mp4"` 数组后运行：

```bash
chmod +x render_all.sh && ./render_all.sh
```

渲染成品将自动输出至 `out/B##_t<HH-MM-SS>_<slug>.mp4`。
