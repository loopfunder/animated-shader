# Animated Shader Lab

Collaborative animated 3D kit built on Loopfunder (animated-shader, licence `CC0-1.0`).

See `docs/QUALITY-GAUNTLET.md`, verify locally with `node tools/desk-check/local.mjs parts/<id>`, and run `node tools/gauntlet-render.mjs parts/<id>` before submitting.

[**How a detail moves**](docs/CRAFT.md) follows the working parts of three kinetic studies.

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
