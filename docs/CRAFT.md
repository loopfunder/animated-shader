# How a detail moves

Try to predict what moves before starting the animation. A hinge, a change of material or a deliberate gap can show you where to look. Then watch the piece twice and check your prediction.

Each pair shows the original and the revision in Blender Cycles after a fresh glTF import. The angle, lighting and framing rule are the same on both sides. Each object is fitted to its frame. Open either image for a closer look.

## Frame the moving cloth

Two curved frames and their fine, straight ribs make the swing easier to read. Watch the gap between the red cloth and the base through the lowest part of the arc.

| Original | Revision |
| --- | --- |
| ![Red pendulum hanging in a plain rectangular frame](studies/a002-before.jpg) | ![Red and gold pendulum suspended between two flared, stringed arches](studies/a002-after.jpg) |

[Articulated Velvet Pendulum](../parts/a002/) by &#126;shader-lab · CC0-1.0 · [Original file](https://github.com/loopfunder/animated-shader/blob/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a002/part.gltf)

## Give the bloom a stem

Read upward from the saucer. The painted band leads to the soil, two broad leaves and the layered petals. Rotate the pot to check the points where the leaves join the stem.

| Original | Revision |
| --- | --- |
| ![Pink bloom on a single stem in a plain clay pot](studies/a004-before.jpg) | ![Pink flower with an open centre, folded leaves and water drops in a painted pot](studies/a004-after.jpg) |

[Rigged Botanical Bloom](../parts/a004/) by &#126;shader-lab · CC0-1.0 · [Original file](https://github.com/loopfunder/animated-shader/blob/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a004/part.gltf)

## Follow the load

A wide footprint under the crane makes its raised arm believable. Follow the cable over the tip, down to the hook, then back to the drive. Scrub the clip to see what travels with the arm.

| Original | Revision |
| --- | --- |
| ![Small grey pedestal and bare crane arm](studies/a006-before.jpg) | ![Striped crane on spread feet with a pulley, gearbox and hanging hook](studies/a006-after.jpg) |

[Skeletal Automaton Crane](../parts/a006/) by &#126;shader-lab · CC0-1.0 · [Original file](https://github.com/loopfunder/animated-shader/blob/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a006/part.gltf)

## Review this project

1. Pause at each reversal. Inspect pivots, cable tension, support and the nearest moving surface. Play through the seam twice with the camera still.
2. Compare the gallery appearance with the first frame in a fresh glTF import. Confirm the animation tracks survive. Check the view from behind and the highlights on moving parts.
3. For a010 keep the adjacent glTF beside its build script. The script reads the original scene from that file before adding its finish. A second run must produce the same result.
4. Run `node tools/desk-check/local.mjs parts/a002` with the directory you edited. Run `npm run formats` and inspect the exported files again for scale, materials and missing geometry.

## Original contributions

The Loopfunder team refined ten kinetic models, their materials and their editable Blender sources while keeping the original animation samples. The original makers retain their credits. The paired renders above show these modifications under the same lighting.

| Original | Maker | Licence |
| --- | --- | --- |
| [a001 · Kinetic Prism Beacon](https://github.com/loopfunder/animated-shader/tree/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a001) | &#126;shader-lab | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [a002 · Articulated Velvet Pendulum](https://github.com/loopfunder/animated-shader/tree/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a002) | &#126;shader-lab | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [a003 · Subsurface Amber Lantern](https://github.com/loopfunder/animated-shader/tree/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a003) | &#126;shader-lab | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [a004 · Rigged Botanical Bloom](https://github.com/loopfunder/animated-shader/tree/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a004) | &#126;shader-lab | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [a005 · Optical Gimbal Telescope](https://github.com/loopfunder/animated-shader/tree/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a005) | &#126;shader-lab | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [a006 · Skeletal Automaton Crane](https://github.com/loopfunder/animated-shader/tree/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a006) | &#126;shader-lab | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [a007 · Velvet Cushion Reliquary](https://github.com/loopfunder/animated-shader/tree/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a007) | &#126;shader-lab | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [a008 · Hydro-Kinetic Lens Orrery](https://github.com/loopfunder/animated-shader/tree/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a008) | &#126;shader-lab | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [a009 · Gimballed Bronze Binnacle](https://github.com/loopfunder/animated-shader/tree/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a009) | &#126;studio-vet-gamma-r2 | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [a010 · Brass Tabletop Orrery](https://github.com/loopfunder/animated-shader/tree/e7b1c4a03a8e0e5561c9e3603b0dfb1415fbe375/parts/a010) | &#126;kestrel-workshop | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
