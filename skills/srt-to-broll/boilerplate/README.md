# Boilerplate

Ready-to-copy files for scaffolding a Remotion-based B-roll project. Copy into a fresh `remotion-app/` after `create-video`:

```
remotion-app/src/
  theme/colors.ts                 ← colors.ts
  theme/fonts.ts                  ← fonts.ts
  components/BgGrid.tsx           ← BgGrid.tsx
  components/BrollFrame.tsx       ← BrollFrame.tsx
  Root.tsx                        ← Root.tsx.template (rename, then register Compositions)
remotion-app/render_all.sh        ← render_all.sh.template (rename, then populate items array)
```

## Reference examples

Two complete B-roll components for pattern reference:

- **`example_card_grid.tsx`** — 4 stat cards animating in sequence with count-up numbers. Pattern for any "N key data points" B-roll.
- **`example_analogy.tsx`** — two-element analogy with particle flow (thick pipe vs thin pipe). Pattern for any "before vs after / 类比" B-roll.

Both follow the standard layout:

1. Title fades in at frame 0-18
2. Main visuals enter via `spring()` with staggered `appearAt`
3. Verdict line fades in near the end
4. Wrapped in `<BrollFrame label="english · slug">`

## Render script template

After populating `render_all.sh` with `id:filename` pairs, run:

```bash
chmod +x render_all.sh && ./render_all.sh
```

Outputs land in `out/B##_t<HH-MM-SS>_<slug>.mp4`.
