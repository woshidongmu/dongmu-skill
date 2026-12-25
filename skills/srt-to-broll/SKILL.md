---
name: srt-to-broll
description: Analyze an SRT subtitle file to identify B-roll insertion points, then produce Remotion-based animated B-roll videos (9:16 vertical by default) for each one. Trigger whenever the user provides an SRT (or other timed transcript) and asks for animated B-roll/cutaways/插画动画/补充画面/动画素材/可视化动画/口播配图 to be inserted into a voiceover or talking-head video. Also trigger for phrases like "帮我做穿插的动画", "给这个口播配点 B-roll", "找出适合做动画的段落", "用 Remotion 做配图", or "把这段文案变成视频素材". Skip when the user wants live-action footage rather than synthesized motion graphics, or when they want only static still images.
author: 东木 (woshidongmu)
homepage: https://github.com/woshidongmu/dongmu-skill
---

# SRT → Animated B-roll (Remotion)

End-to-end pipeline that turns a Chinese (or English) SRT into a directory of 9:16 vertical animated B-roll MP4s, each named with the suggested insertion timecode. Designed for talking-head / 口播 creators who want concept-illustrating cutaways without filming or licensing stock footage.

This skill captures a production-tested Remotion B-roll workflow and is reusable for any talking-head script.

## When to use

Trigger on any request that boils down to *"take this voiceover transcript and make me animation clips I can cut into the video"*. Examples:

- "我有一段 srt，帮我分析哪里适合做 B-roll，然后用 Remotion 做出来"
- "给我这段口播配点穿插的动画"
- "做几个解释性的小动画，每分钟两三个就行"
- "把这段文案的关键概念可视化"
- "用 Remotion 做竖屏视频素材"

If the user already has a Remotion project, work inside it. If not, scaffold one (see Step 0).

## High-level pipeline

```
SRT ──► (1) THEME + AUDIENCE
         (2) B-ROLL CANDIDATES (with timecode, motivation, animation concept)
         (3) STYLE CONFIRMATION (palette, density, ratio)
         (4) REMOTION PROJECT (scaffold or open)
         (5) BUILD 2-3 STYLE-DEFINING ANIMATIONS FIRST
         (6) USER REVIEWS → CONFIRM STYLE
         (7) BUILD REMAINING ANIMATIONS
         (8) RENDER ALL → out/B##_t<HH-MM-SS>_<slug>.mp4
```

Do NOT skip step 6. Building all animations before user confirms style wastes hours of work.

## Step 0 — Scaffold (only if no Remotion project exists)

```bash
# Interactive prompts: Blank template, pm=npm, Tailwind=Yes, agent-skills=No
expect <<'EOF'
set timeout 600
spawn npx create-video@latest remotion-app --blank --pm=npm
expect "TailwindCSS"
send "\r"
expect "agent skills"
send "\033\[D\r"
expect eof
EOF
cd remotion-app
npm install
npm install @remotion/google-fonts
```

Then drop in the **boilerplate files** listed in `boilerplate/` next to this SKILL.md (color palette, font loader, BgGrid, BrollFrame).

## Step 1 — Read SRT and propose theme + audience

```bash
# Read the SRT first (use Read tool, not bash cat)
```

Then in your response:

1. **Theme:** 1-2 sentences. What is this video about?
2. **Audience:** 1 sentence. Who is the target viewer? Adjust visual register accordingly (academic / mass / financial / hype).
3. **Duration:** end-of-SRT timestamp.
4. **Target B-roll count:** `floor(duration_minutes × 2.5)` unless user specified otherwise.

## Step 2 — Identify B-roll candidates

Scan the SRT for high-value cutaway moments. Prioritize these categories (in order):

| Category | Why it's good for B-roll |
|---|---|
| **Numbers / stats** | Concrete, visualizable, hard to follow as pure audio |
| **Process / step-by-step** | Sequencing is visual |
| **Comparison / vs.** | Split-screen reads instantly |
| **Concrete analogy** (水管/楼房/钥匙…) | Already a metaphor the speaker chose to *show* |
| **First mention of jargon** | Anchor the term visually |
| **Punchline / 金句** | A held title card sells the moment |
| **Time / date references** | Calendar pages, timelines |
| **Formula / equation** | Math notation is inherently visual; iconify each term |
| **Data split / breakdown** (4 layers, 70/15/10/5%) | Pyramid / bar chart / dot grid |
| **Structural insight** (ceiling, threshold, phase shift) | Diagram with axes, scale |

Produce a table:

| # | 时间码 (start–end) | 原文锚点 (10-30 chars) | 动画概念 (one line) | 优先级 |
|---|---|---|---|---|

### Density target — **be selective, not formulaic**

A default of 2-3 B-rolls / minute is a *ceiling*, not a target. **Only pick segments where the talking-head image alone would feel flat or lose the listener.** Skip these even if they're inside the time-band:

- ❌ Opening narration ("今天聊一件事", "我看了一份报告")
- ❌ Section transitions ("第一点 / 第二点 / 接下来")
- ❌ Personal asides ("我自己观察下来", "我也想补一句")
- ❌ End CTAs ("评论区告诉我", "下期展开讲")
- ❌ Generic encouragement ("加油 / 别着急 / 兄弟姐妹们")

Keep these (they earn the cutaway):

- ✅ Numbers, percentages, costs, ratios
- ✅ Formulas, equations, breakdowns
- ✅ Concrete analogies the speaker uses (puzzle vs resonance, snowball, rope, ceiling)
- ✅ Historical cases / named people (Beatles, Pete, Berkeley)
- ✅ Structural insights with clear visual shape (4-tier pyramid, 3-step loop)
- ✅ Punchlines that work as title cards

When the user says **"只做适合的"** or **"精选"**, cut the candidate list **in half or more** — 6-8 strong picks for a 5-6 min video beats 14 mediocre ones. Strong picks > full coverage.

## Step 3 — Confirm style with the user

Use `AskUserQuestion` with 2-3 questions covering:

- **视觉风格** (科技深色 / 清新扁平 / 纪录片 / other)
- **节奏密度** (per minute count — confirm step 1 estimate)
- **推进方式** (recommend: 先做 3 个示范，再批量)

Default to **科技深色风 + 9:16 vertical + 2-3 per minute + 先示范** unless told otherwise.

## Step 4 — Project structure

```
remotion-app/
├── src/
│   ├── Root.tsx                     # registers all <Composition>s
│   ├── theme/
│   │   ├── colors.ts                # palette
│   │   └── fonts.ts                 # Noto Sans SC + JetBrains Mono
│   ├── components/
│   │   ├── BgGrid.tsx               # animated grid + dual-color glow
│   │   └── BrollFrame.tsx           # outer wrapper, bottom-center label
│   └── brolls/
│       ├── B01_<Slug>.tsx
│       ├── B02_<Slug>.tsx
│       └── ...
├── out/                             # final MP4s
├── preview/                         # PNG stills used during dev
└── render_all.sh
```

**Naming convention:** `B##_<PascalCaseSlug>.tsx` where `##` is the **chronological position in the SRT** (01 = earliest). This keeps file listing in cut order.

**Composition IDs** encode the timecode: `B05-t00-02-13-Transistor`. The render script reads these IDs and outputs `B05_t00-02-13_transistor.mp4`.

## Step 5 — Animation construction rules

Each B-roll is a single `.tsx` file. Wrap in `<BrollFrame label="english · slug">{children}</BrollFrame>`.

### Timing — **5-10s default** (★ critical)

- **30 fps**, vertical 1080×1920.
- **Default duration: 5-10s (150-300 frames).** Editor can cut anywhere in that window.
- Do NOT default to "spoken segment length" — that often produces 15-30s clips that overstay welcome. The B-roll is *punctuation*, not narration.
- Exceptions where >10s is justified:
  - **Hero / framework reveal** (e.g. 五角星 with 5 axes) — up to 12s
  - **Multi-stage process** (3+ sequential discoveries) — up to 14s
  - **Pure金句 hold** — up to 8s, no more

#### Short B-roll = restructure, NOT rescale

If you take a 20s design and just halve all frame numbers, you get stuttery garbage. A short B-roll has *different* structure:

| Aspect | Long (15-30s) | Short (5-10s) |
|---|---|---|
| Phases | 3-4 (title → main → labels → verdict) | **1-2** (entry + hold, or entry + climax) |
| Elements on screen | 5-8 enter sequentially | **2-3 core** elements |
| Inter-element stagger | 30-60 frames | **6-15 frames** or fan-in simultaneously |
| Top chip / context | slow fade-in | **visible by frame 0-12** |
| Count-up timing | 50-80 frames | **15-25 frames** |
| Bottom verdict line | fades in last | **cut entirely** (or move to top chip) |
| End handling | "outro" feel | **hold/pulse** subtly — editor cuts where they want |

#### 8-second template (240 frames)

```
0-12     ▸ top chip + framework grid/axis instantly present
12-60    ▸ main visual element(s) enter via spring, tight stagger
60-150   ▸ key motion / count-up / connection / climax
150-240  ▸ hold with subtle pulse, loop, or particle motion
```

#### 6-second template (180 frames)

```
0-8      ▸ context already on
8-40     ▸ hero element pops in
40-100   ▸ secondary elements + climax
100-180  ▸ hold
```

The first 1 second must read at a glance — viewer should already grasp "what is this about" before any animation completes. Treat anim as **emphasis**, not exposition.

### Motion primitives (use these, don't reinvent)

- `interpolate(frame, [a, b], [from, to], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })`
- `spring({ frame: frame - delay, fps, config: { damping: 14, stiffness: 120 } })`
- Continuous oscillation: `Math.sin(frame * 0.08) * amplitude`
- Particle on path: `(frame * speed + i * spacing) % path_length`

### Color usage

Cap to 1 primary + 1 secondary + (optional) 1 accent per scene. Default mapping:

- `cyan #22d3ee` — neutral / data / "信号"
- `purple #a855f7` — secondary / older state
- `amber #fbbf24` — payoff / 中国侧 / 胜利
- `rose #f43f5e` — danger / 制裁 / 旧路径

### Typography

- Chinese: `Noto Sans SC`, weights 700/900 for titles, 400/500 for body
- Mono / numbers / English labels: `JetBrains Mono`
- Letter-spacing 4-8px on titles, 2-4px on body
- Glow via `textShadow: '0 0 18px <color>aa'`

### 1 B-roll = 1 idea (★★ most important)

This is the deepest principle. Every other rule (visual-first, short duration, minimal text) flows from it.

**Each B-roll expresses exactly one idea / one sentence / one feeling.** If your口播 segment covers two things — say "微信 AI 有两个优势：①数据 ②生态" — that's *two* B-rolls, not one with two cards.

Why this matters:

- **No information gain = viewer drops off.** If a B-roll is on screen for 14s but the visual stops adding info after 5s, the viewer's eyes leave. Adding a second sub-idea doesn't fix this — it just makes the visual cluttered.
- **One idea fits a tight visual.** Two ideas fight for the frame's center; neither wins.
- **Cuts get easier for the editor.** Editor can move a single-idea B-roll anywhere a beat of audio matches it. A multi-idea B-roll is locked to a specific stretch.

**How to apply during candidate selection (Step 2):**

When you see a口播 segment that covers multiple things, count the ideas. If >1, split into multiple B-rolls. Each gets:

- Its own time range (carve up the spoken segment)
- Its own ONE visual concept
- Its own filename (B05a, B05b…)

**Anti-pattern examples (from real builds):**

| Bad — multi-idea | Fix — split |
|---|---|
| "两个天然优势：数据 + 生态" → card with both shown | W3a 数据懂你 (only DB icon) / W3b 小程序覆盖 (only grid) |
| "金句 + 头部聚集效应" → quote card + concentration diagram below | W6a quote alone / W6b concentration alone |
| "10亿用户 → AI → 大厂两难" → grid + chip + dilemma stack | Keep ONLY 大厂两难, drop scale and AI chip |
| "锤子-钉子 + 芒格引用 + 钉子全屏" → all visible | Keep锤子-钉子 visual + small Munger chip |

When in doubt: **"if I removed half of this, would the口播 still make sense?"** If yes — remove half.

### Text budget (★ critical)

**The talking-head video already has burned-in subtitles for the口播.** A B-roll is visual punctuation, not "video with text on top." Every text element competes with the subtitle for the viewer's eyes and feels heavy.

**Default budget per B-roll: visual ≥ 85% of the frame, text ≤ 15%.**

| Element | Default | When to keep |
|---|---|---|
| Top Chinese title | ❌ remove | Only if the segment has *no* visual anchor at all |
| Mono subtitle under title | ❌ remove | Never (subtitle already says this) |
| Body labels on every shape | ❌ remove | Replace with icons / symbols |
| Bottom verdict / 金句 line | ❌ remove | Only if this whole B-roll IS the金句 |
| Bottom-center frame label | ⚠️ very dim or remove | If kept, ≤ 0.4 opacity |

**Keep text only when text IS the content:**

- A **new term being named** ("Workload Creep", "飞轮效应", "First Principles") — the term itself is the payload
- A **金句 quote card** — the whole B-roll is the line
- A **number / statistic** — numbers are visual
- A **single anchor word** ≤ 4 chars that wouldn't be obvious from the visual alone (e.g. "OVERLOAD" on a radar)

**Push to visual:** scenes that explain a process, a comparison, a metaphor, a role expansion — let icons / shapes / motion carry it, no labels.

### Anti-patterns

- ❌ Don't use the same composition for multiple B-rolls — each gets its own file
- ❌ Don't put English label at top-left (collides with Chinese title) — `BrollFrame` already places it bottom-center
- ❌ Don't omit `spring`-based entrances — static appears feel cheap
- ❌ Don't render any animation longer than user's spoken segment + 2s — wasted frames
- ❌ Don't put a large `textShadow` (≥16px blur) on large colored Chinese body/focus text — Chinese characters are stroke-dense, the halo bleeds into the strokes and the text looks **fogged / unreadable**. Use ≤8px blur for body text. Reserve heavy glow (24-40px) only for small mono labels, single-character symbols (τ, ×), or pure decorative numbers.
- ❌ Don't pile a Chinese title + mono subtitle + body labels + bottom verdict in the same B-roll — that's 4 text zones competing with the burned-in subtitle. Cut to one (or zero).
- ❌ Don't write a B-roll that becomes a "subtitle restated bigger." If the口播 says it, the burned-in subtitle already shows it. The B-roll's job is to *show what the subtitle can't*.
- ❌ Don't use emoji glyphs (🛒 🚕 🏨 etc.) — Remotion runs headless Chromium with **no system emoji font**, so emojis render as empty boxes. Use inline SVG icons or short Chinese labels (2 chars) instead.

## Step 6 — Render workflow

After each batch of new compositions:

```bash
npx tsc --noEmit                                          # typecheck
npx remotion still <ID> preview/<name>.png --frame=<n>    # quick visual check
```

Read the PNG to confirm layout, fonts, overflow. Iterate until clean.

For final delivery:

```bash
# render_all.sh contains an array of "id:filename" pairs.
# After all compositions exist, run sequentially:
./render_all.sh
```

A correctly-named output looks like:

```
out/B05_t00-02-13_transistor.mp4
```

## Step 7 — Hand-off summary

End the session with:

1. Path to `out/` directory
2. Markdown table of all files with timecode + 原文锚点
3. How to re-render single ones: `npx remotion render <composition-id> out/<file>.mp4`
4. How to open Studio for live editing: `npm run dev`

## Boilerplate files

See `boilerplate/` directory alongside this SKILL.md for ready-to-copy:

- `colors.ts` — full palette
- `fonts.ts` — Noto Sans SC + JetBrains Mono loader
- `BgGrid.tsx` — animated grid background
- `BrollFrame.tsx` — outer wrapper with bottom-center mono label
- `Root.tsx.template` — composition registration skeleton
- `render_all.sh` — batch render script
- `example_card.tsx` — a representative "stat card grid" B-roll for reference

## Variants

- **16:9 horizontal** — change `WIDTH=1920, HEIGHT=1080` in `Root.tsx`. Rework two-column layouts that were stacked.
- **Light theme** — swap `bgDeep/bgMid` for `#f5f5f0/#ffffff` and `textPrimary` to `#1a1a2e` in `colors.ts`.
- **Faster pacing (Douyin/抖音)** — halve all entrance delays and amplify glow.

## Common pitfalls

1. **Interactive `create-video` hangs in non-TTY shells** — use the `expect` snippet in Step 0.
2. **Fonts not loading on first render** — Remotion 4 may emit 404 warnings; usually self-resolves after one render. If text shows fallback, wait one cycle.
3. **Title overlapping with mono label** — `BrollFrame` puts label at bottom-center exactly to avoid this.
4. **Wide layouts not fitting in 1080w** — for vertical, max content width is ~960px (60px side padding). Stack horizontally-arranged elements vertically.
5. **`spring()` not visible at start** — the `frame - delay` argument can be negative; guard with `if (local < -10) return null;` to skip render entirely.

## Session checklist

When restarting from this skill, work through:

- [ ] SRT file path obtained (or transcribe first via `subtitle-srt` skill)
- [ ] Theme + audience + duration + count stated to user
- [ ] B-roll candidates table presented
- [ ] Style confirmed via `AskUserQuestion`
- [ ] Project scaffolded (or existing one opened)
- [ ] Boilerplate (colors/fonts/BgGrid/BrollFrame) in place
- [ ] 3 demo animations built + stills shown to user
- [ ] User confirmed style
- [ ] Remaining animations built, each verified via still
- [ ] `render_all.sh` produced all MP4s in `out/`
- [ ] Hand-off table delivered

---

## 下一步与工具箱导航

本技能来自 **东木（woshidongmu）** 的短视频与内容研究工具箱 [`dongmu-skill`](https://github.com/woshidongmu/dongmu-skill)。
如需串联上下游环节（例如：口播转字幕 → 加竖屏动态 B-roll → 定制专属配乐混音）或检查工具箱更新，可在对话中输入 `/dongmu`。
