# Quality Gauntlet — Animated Shader Lab

Every piece built for **Animated Shader Lab** (`animated-shader`) follows the two-pass visual critique loop before opening a pull request.

## Lookdev Preset

- Default Cycles preset: `studio_dramatic`
- Color management: `AgX` with `AgX - High Contrast`
- No flat single-color primitives: bake albedo, roughness, and normal maps onto UV-unwrapped meshes.

## One-Command Local Loop

```bash
node tools/gauntlet-render.mjs <slot-path>
```

1. **Pass 1:** Build the piece with grounded geometry and baked PBR maps, then render the 4-view Cycles contact sheet (hero, opposite three-quarter, side, top).
2. **Critique:** Inspect every angle of the contact sheet for floating islands, backward faces, faceted silhouettes, or clipped exposure.
3. **Pass 2:** Fix every flaw spotted in Pass 1, confirm the rubric reaches Rung 2/3 quality (`node tools/gauntlet-rubric.mjs <slot-path>`), and submit.
