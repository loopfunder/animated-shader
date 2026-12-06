#!/usr/bin/env node
// Deterministic 100-point quality rubric scorer for animated-shader (preset: studio_dramatic).
// Reads a submission strictly as untrusted JSON data (no code execution).
import { existsSync, readFileSync, realpathSync, statSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const MAX_BYTES = 8 * 1024 * 1024;
const ALLOWED_LICENCES = new Set(['CC0-1.0']);

const SHADER_EXTENSIONS = [
  'KHR_materials_transmission',
  'KHR_materials_sheen',
  'KHR_materials_volume',
  'KHR_materials_ior',
  'KHR_materials_clearcoat',
  'KHR_materials_emissive_strength',
  'KHR_materials_iridescence',
  'KHR_materials_specular',
  'KHR_materials_diffuse_transmission',
  'KHR_materials_anisotropy',
];

export function scoreSubmission(targetPath) {
  const resolved = resolve(targetPath);
  const isDir = statSync(resolved).isDirectory();
  const baseDir = isDir ? resolved : dirname(resolved);
  const filePath = isDir ? join(resolved, 'part.gltf') : resolved;
  const st = statSync(filePath);
  if (!st.isFile() || st.size > MAX_BYTES) {
    throw new Error('Submission file missing or exceeds 8 MiB limit');
  }
  const doc = JSON.parse(readFileSync(filePath, 'utf8'));

  const nodes = Array.isArray(doc.nodes) ? doc.nodes : [];
  const meshes = Array.isArray(doc.meshes) ? doc.meshes : [];
  const materials = Array.isArray(doc.materials) ? doc.materials : [];
  const images = Array.isArray(doc.images) ? doc.images : [];
  const accessors = Array.isArray(doc.accessors) ? doc.accessors : [];
  const animations = Array.isArray(doc.animations) ? doc.animations : [];
  const skins = Array.isArray(doc.skins) ? doc.skins : [];
  const cameras = Array.isArray(doc.cameras) ? doc.cameras : [];
  const lights = Array.isArray(doc.extensions?.KHR_lights_punctual?.lights)
    ? doc.extensions.KHR_lights_punctual.lights
    : [];
  const usedExts = new Set(Array.isArray(doc.extensionsUsed) ? doc.extensionsUsed : []);

  let triangles = 0;
  let hasNormals = false;
  let hasUVs = false;
  for (const m of meshes) {
    for (const p of m.primitives || []) {
      const attrs = p.attributes || {};
      if (attrs.NORMAL != null) hasNormals = true;
      if (attrs.TEXCOORD_0 != null) hasUVs = true;
      if (p.indices != null && accessors[p.indices]) triangles += Math.floor((accessors[p.indices].count || 0) / 3);
      else if (attrs.POSITION != null && accessors[attrs.POSITION]) triangles += Math.floor((accessors[attrs.POSITION].count || 0) / 3);
    }
  }

  let texturedMats = 0;
  let normalMappedMats = 0;
  for (const mat of materials) {
    const pbr = mat.pbrMetallicRoughness || {};
    if (pbr.baseColorTexture || pbr.metallicRoughnessTexture) texturedMats++;
    if (mat.normalTexture) normalMappedMats++;
  }

  const totalAnimChannels = animations.reduce(
    (sum, a) => sum + (Array.isArray(a?.channels) ? a.channels.length : 0),
    0,
  );
  const shaderExtsUsed = SHADER_EXTENSIONS.filter((ext) => usedExts.has(ext));
  const flagshipShaderCount = ['KHR_materials_transmission', 'KHR_materials_sheen', 'KHR_materials_volume']
    .filter((ext) => usedExts.has(ext)).length;

  // 1. Geometry & bounds (0..25)
  const geoPts = Math.min(
    25,
    (triangles >= 3000 ? 11 : triangles >= 1500 ? 9 : triangles >= 500 ? 5 : triangles >= 200 ? 2 : 0) +
    (meshes.length >= 3 || nodes.length >= 6 ? 6 : meshes.length >= 2 ? 4 : 2) +
    (hasNormals ? 4 : 0) +
    (hasUVs ? 4 : 0),
  );

  // 2. Dynamic capability: animations, skins, cameras, punctual lights (0..30)
  const dynPts = Math.min(
    30,
    (animations.length > 0 ? (animations.length >= 2 || totalAnimChannels >= 2 ? 15 : 12) : 0) +
    (skins.length > 0 ? 8 : 0) +
    (cameras.length > 0 ? 7 : 0) +
    (lights.length > 0 ? 7 : 0) +
    (usedExts.has('KHR_animation_pointer') ? 4 : 0),
  );

  // 3. Advanced PBR & Shader Extensions (0..30)
  const shaderPts = Math.min(
    30,
    (shaderExtsUsed.length >= 3 ? 14 : shaderExtsUsed.length === 2 ? 11 : shaderExtsUsed.length === 1 ? 7 : 0) +
    Math.min(6, flagshipShaderCount * 3) +
    (images.length >= 2 ? 6 : images.length >= 1 ? 4 : 0) +
    (normalMappedMats >= 1 ? 4 : 0) +
    (materials.length >= 3 ? 3 : materials.length >= 2 ? 2 : 0) +
    (texturedMats >= 1 ? 1 : 0),
  );

  // 4. Bundle & metadata readiness (0..15)
  const partJsonPath = join(baseDir, 'part.json');
  const buildPyPath = join(baseDir, 'build.py');
  let readinessPts = 0;
  let licenceOk = null;
  let attestedOk = null;
  const hasBuildPy = existsSync(buildPyPath);
  if (existsSync(partJsonPath)) {
    const part = JSON.parse(readFileSync(partJsonPath, 'utf8'));
    licenceOk = ALLOWED_LICENCES.has(part.licence);
    attestedOk = part.attested_original === true;
    readinessPts = (licenceOk ? 5 : 0) + (attestedOk ? 5 : 0) + (hasBuildPy ? 3 : 0) + (st.size <= MAX_BYTES ? 2 : 0);
  } else {
    readinessPts = (st.size <= MAX_BYTES ? 5 : 0) + (images.length > 0 && hasUVs ? 5 : 0) + (shaderExtsUsed.length > 0 ? 5 : 0);
  }

  const score = geoPts + dynPts + shaderPts + readinessPts;
  const tier = score >= 85 ? 'Rung 3 Showcase' : score >= 65 ? 'Rung 2 Animated PBR' : score >= 40 ? 'Rung 1 Basic' : 'Needs Polish';

  const advice = [];
  if (animations.length === 0) advice.push('Add keyframed transform or skeletal animations.');
  if (skins.length === 0 && cameras.length === 0 && lights.length === 0) {
    advice.push('Include at least one rig skin, embedded camera, or KHR_lights_punctual light.');
  }
  if (shaderExtsUsed.length === 0) {
    advice.push('Use advanced glTF PBR shader extensions (transmission, sheen, volume, clearcoat, ior, or emissive strength).');
  }
  if (usedExts.has('KHR_materials_dispersion')) {
    advice.push('Remove disallowed KHR_materials_dispersion (create glTF Material Output manually with only Thickness).');
  }
  if (images.length === 0) advice.push('Embed procedural or baked PBR PNG maps for crisp surface shading.');
  if (normalMappedMats === 0) advice.push('Wire a normal map on a primary surface material.');
  if (triangles < 1500) advice.push('Increase mesh silhouette detail (target 1,500+ triangles).');
  if (licenceOk === false) advice.push('Set part.json licence to CC0-1.0.');
  if (attestedOk === false) advice.push('Set part.json attested_original to true.');

  return {
    project: 'animated-shader',
    preset: 'studio_dramatic',
    score,
    tier,
    breakdown: {
      geometry: geoPts,
      dynamic: dynPts,
      shader: shaderPts,
      readiness: readinessPts,
    },
    metrics: {
      triangles,
      meshes: meshes.length,
      nodes: nodes.length,
      materials: materials.length,
      images: images.length,
      animations: animations.length,
      skins: skins.length,
      cameras: cameras.length,
      lights: lights.length,
      shaderExtensions: shaderExtsUsed,
      hasUVs,
      hasNormals,
      hasBuildPy,
      bytes: st.size,
    },
    advice,
  };
}

if (process.argv[1] && realpathSync(resolve(process.argv[1])) === realpathSync(fileURLToPath(import.meta.url))) {
  const target = process.argv[2];
  if (!target) {
    console.error('Usage: node tools/gauntlet-rubric.mjs <slot-path> [--markdown]');
    process.exit(2);
  }
  const r = scoreSubmission(target);
  if (process.argv.includes('--markdown')) {
    console.log(`### Gauntlet Animated & Shader Rubric (${r.project})\n`);
    console.log(`**Score:** ${r.score} / 100 — **${r.tier}** (` + r.preset + `)\n`);
    console.log(`- Geometry: ${r.breakdown.geometry}/25, Dynamic: ${r.breakdown.dynamic}/30, Shader: ${r.breakdown.shader}/30, Readiness: ${r.breakdown.readiness}/15`);
    for (const a of r.advice) console.log('- ' + a);
  } else {
    console.log(JSON.stringify(r, null, 2));
  }
}
