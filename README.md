# Animated Shader Lab

Collaborative animated 3D kit built on Loopfunder (animated-shader, licence `CC0-1.0`).

Submit `part.gltf` and `part.json` under `parts/<id>/`. The only optional file is `build.py` (up to 64 KiB). Keep the full bundle within 8 MiB. Embed the buffers and textures. Include at least one animation, skin, camera, punctual light or [supported shader extension](tools/desk-check/prop-part.mjs).

In `part.json`, supply a `title` of at least three characters, a `note` of at least five, `"licence": "CC0-1.0"` and `"attested_original": true`. If you include `slot`, match the directory name.

See `docs/QUALITY-GAUNTLET.md`, verify locally with `node tools/desk-check/local.mjs parts/<id>`, and run `node tools/gauntlet-render.mjs parts/<id>` before submitting.

[**How a detail moves**](docs/CRAFT.md) follows the working parts of three kinetic studies.

[**A clockwork stage**](docs/SCENE.md) · 3 models in one scene, with maker credits and original files.

[**A clockwork stage**](shots/cabinet.mp4) is a silent eight-second film of [Bellflower Hummingbird](parts/a011), [Boreal No. 4](parts/a012) and [Bell Sound](parts/a013) by ~loopfunder-team. The film uses the models’ own animation tracks. The six-second hummingbird cycle plays at three-quarter speed so the three mechanisms return to their starting poses together. Display sizes and lighting were adjusted for the stage. All three models and the film use CC0-1.0.

## Use these pieces

Every built piece is CC0-1.0, free to use for anything with no conditions. To build with them:

- Instructions for an agent or developer: https://loopfunder.github.io/animated-shader/use.txt
- The catalogue of built pieces (titles, makers, sizes, and `.gltf`, `.glb`, and `.usdz` URLs with SHA-256 hashes): https://loopfunder.github.io/animated-shader/catalog.json

Rebuild the catalogue and the release zip locally:

```sh
node tools/remix/build-formats.mjs --out dist/formats --usdz --verify
node tools/remix/build-catalog.mjs --site dist/formats --out dist/formats/catalog.json --served gltf,glb,usdz
node tools/remix/build-release.mjs --usdz --verify
```
