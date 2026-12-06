#!/usr/bin/env node
// Deterministic Sandbox Gate for animated-shader (bundle: part.gltf + part.json + optional build.py).
// Enforces CC0-1.0 licence, attested_original, bundle size <= 8 MiB & <= 4 files,
// zero external URIs, ALLOWED_GLTF_EXTENSIONS (excluding KHR_materials_dispersion),
// triangle/node/joint/animation/camera/light budgets, Y=0 grounding, and >= 1 extended feature.

import { existsSync, lstatSync, readdirSync, readFileSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);
const ROOT = resolve(__dirname, '..', '..');

export const MAX_BUNDLE_BYTES = 8 * 1024 * 1024;
export const MAX_BUNDLE_FILES = 4;
export const MAX_BUILD_PY_BYTES = 64 * 1024;
export const MAX_NODES = 10_000;
export const MAX_ANIMATIONS = 64;
export const MAX_SKINS = 32;
export const MAX_JOINTS = 256;
export const MAX_CAMERAS = 32;
export const MAX_LIGHTS = 64;
export const ALLOWED_LICENCES = Object.freeze(['CC0-1.0']);
export const REQUIRED_BUNDLE_FILES = Object.freeze(['part.gltf', 'part.json']);
export const ALLOWED_BUNDLE_FILES = new Set(['build.py', 'part.gltf', 'part.json']);

// Matches modal_app.py ALLOWED_GLTF_EXTENSIONS (explicitly excludes KHR_materials_dispersion).
export const ALLOWED_GLTF_EXTENSIONS = new Set([
  'KHR_materials_emissive_strength',
  'KHR_materials_clearcoat',
  'KHR_materials_ior',
  'KHR_materials_sheen',
  'KHR_materials_specular',
  'KHR_materials_transmission',
  'KHR_materials_volume',
  'KHR_materials_diffuse_transmission',
  'KHR_materials_unlit',
  'KHR_materials_iridescence',
  'KHR_materials_anisotropy',
  'KHR_materials_pbrSpecularGlossiness',
  'KHR_texture_transform',
  'KHR_texture_basisu',
  'EXT_texture_webp',
  'KHR_lights_punctual',
  'KHR_mesh_quantization',
  'KHR_draco_mesh_compression',
  'KHR_animation_pointer',
]);

export const SHADER_EXTENSIONS = new Set([
  'KHR_materials_transmission',
  'KHR_materials_sheen',
  'KHR_materials_volume',
  'KHR_materials_clearcoat',
  'KHR_materials_emissive_strength',
  'KHR_materials_iridescence',
  'KHR_materials_ior',
  'KHR_materials_specular',
  'KHR_materials_diffuse_transmission',
  'KHR_materials_anisotropy',
]);

const SLOT_ID_RE = /^a\d{3}$/;
const COMPONENT_SIZE = { 5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4 };
const TYPE_COUNT = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT2: 4, MAT3: 9, MAT4: 16 };
const VENDOR_OR_MODEL_RE =
  /(?:^|[^a-z])(neon|claude|anthropic|openai|chatgpt|gpt|gemini|grok|xai|deepseek|mistral|llama|copilot|cursor|codex|muse|midjourney|qwen|sonnet|opus|haiku)(?:$|[^a-z])/i;

function isPlainObject(v) {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

function isNonNegInt(v) {
  return Number.isInteger(v) && v >= 0;
}

function isFiniteNumberArray(arr, expectedLen) {
  return (
    Array.isArray(arr) &&
    arr.length === expectedLen &&
    arr.every((v) => typeof v === 'number' && Number.isFinite(v))
  );
}

function decodeBase64DataUri(uri) {
  if (typeof uri !== 'string') return null;
  const m = /^data:([^;,]+);base64,([A-Za-z0-9+/=\s]+)$/s.exec(uri);
  if (!m) return null;
  return { mime: m[1].trim(), bytes: Buffer.from(m[2].replace(/\s+/g, ''), 'base64') };
}

function mat4Identity() {
  return [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
}

function mat4Mul(a, b) {
  const out = new Array(16).fill(0);
  for (let c = 0; c < 4; c++) {
    for (let r = 0; r < 4; r++) {
      let s = 0;
      for (let k = 0; k < 4; k++) s += a[k * 4 + r] * b[c * 4 + k];
      out[c * 4 + r] = s;
    }
  }
  return out;
}

function mat4FromTRS(t = [0, 0, 0], r = [0, 0, 0, 1], s = [1, 1, 1]) {
  const [x, y, z, w] = r;
  const x2 = x + x, y2 = y + y, z2 = z + z;
  const xx = x * x2, xy = x * y2, xz = x * z2;
  const yy = y * y2, yz = y * z2, zz = z * z2;
  const wx = w * x2, wy = w * y2, wz = w * z2;
  const [sx, sy, sz] = s;
  return [
    (1 - (yy + zz)) * sx, (xy + wz) * sx, (xz - wy) * sx, 0,
    (xy - wz) * sy, (1 - (xx + zz)) * sy, (yz + wx) * sy, 0,
    (xz + wy) * sz, (yz - wx) * sz, (1 - (xx + yy)) * sz, 0,
    t[0], t[1], t[2], 1,
  ];
}

function transformPoint(m, x, y, z) {
  return [
    m[0] * x + m[4] * y + m[8] * z + m[12],
    m[1] * x + m[5] * y + m[9] * z + m[13],
    m[2] * x + m[6] * y + m[10] * z + m[14],
  ];
}

function validateAccessor(doc, buffers, accIdx, label) {
  const accessors = doc.accessors;
  const bufferViews = doc.bufferViews;
  if (!Array.isArray(accessors) || !isNonNegInt(accIdx) || accIdx >= accessors.length) {
    return { ok: false, error: `${label}: invalid accessor index ${accIdx}` };
  }
  const acc = accessors[accIdx];
  if (!isPlainObject(acc)) return { ok: false, error: `${label}: accessor ${accIdx} is not an object` };
  const compSize = COMPONENT_SIZE[acc.componentType];
  const typeCount = TYPE_COUNT[acc.type];
  if (!compSize || !typeCount) {
    return { ok: false, error: `${label}: unsupported componentType/type (${acc.componentType}/${acc.type})` };
  }
  if (!isNonNegInt(acc.count)) return { ok: false, error: `${label}: invalid accessor count ${acc.count}` };
  if (acc.bufferView === undefined) {
    return { ok: true, acc, bv: null, buf: null, base: 0, stride: 0 };
  }
  if (!Array.isArray(bufferViews) || !isNonNegInt(acc.bufferView) || acc.bufferView >= bufferViews.length) {
    return { ok: false, error: `${label}: accessor ${accIdx} has invalid bufferView` };
  }
  const bv = bufferViews[acc.bufferView];
  if (!isPlainObject(bv) || !isNonNegInt(bv.buffer) || bv.buffer >= buffers.length) {
    return { ok: false, error: `${label}: bufferView ${acc.bufferView} points to invalid buffer` };
  }
  const buf = buffers[bv.buffer];
  const bvOff = bv.byteOffset ?? 0;
  const bvLen = bv.byteLength;
  if (!isNonNegInt(bvOff) || !isNonNegInt(bvLen) || bvOff + bvLen > buf.length) {
    return { ok: false, error: `${label}: bufferView ${acc.bufferView} exceeds buffer length` };
  }
  const accOff = acc.byteOffset ?? 0;
  if (!isNonNegInt(accOff)) return { ok: false, error: `${label}: invalid accessor byteOffset` };
  const elemSize = compSize * typeCount;
  const stride = bv.byteStride === undefined ? elemSize : bv.byteStride;
  if (!Number.isInteger(stride) || stride < elemSize) {
    return { ok: false, error: `${label}: invalid byteStride ${stride}` };
  }
  if (acc.count > 0) {
    const endInView = accOff + (acc.count - 1) * stride + elemSize;
    if (endInView > bvLen) {
      return { ok: false, error: `${label}: accessor ${accIdx} exceeds bufferView byteLength` };
    }
  }
  return { ok: true, acc, bv, buf, base: bvOff + accOff, stride };
}

export function checkPropBundle(partDirInput, slotIdArg = null) {
  const partDir = resolve(partDirInput);
  const slotId = slotIdArg || basename(partDir);
  const errors = [];
  const warnings = [];

  if (!SLOT_ID_RE.test(slotId)) {
    errors.push(`Invalid slot id '${slotId}': must match /^a\\d{3}$/`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: {} };
  }

  const kitPath = join(ROOT, 'desk/kit.json');
  const itemPath = join(ROOT, 'desk/items', `${slotId}.json`);
  if (!existsSync(kitPath)) {
    errors.push('Missing desk/kit.json');
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: {} };
  }
  if (!existsSync(itemPath)) {
    errors.push(`Unknown slot '${slotId}': missing desk/items/${slotId}.json`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: {} };
  }
  const kit = JSON.parse(readFileSync(kitPath, 'utf8'));
  const itemSpec = JSON.parse(readFileSync(itemPath, 'utf8'));
  const limits = itemSpec?.spec?.limits ?? {};
  const minTris = limits.min_triangles ?? 200;
  const maxTris = limits.max_triangles ?? 40000;
  const maxBytes = Math.min(limits.max_bytes ?? MAX_BUNDLE_BYTES, MAX_BUNDLE_BYTES);
  const maxTextures = limits.max_textures ?? kit.maxTextures ?? 24;

  let dirStat;
  try {
    dirStat = lstatSync(partDir);
  } catch {
    errors.push(`Part directory missing: ${partDir}`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: {} };
  }
  if (dirStat.isSymbolicLink() || !dirStat.isDirectory()) {
    errors.push(`Part path must be a real directory (not a symlink): ${partDir}`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: {} };
  }

  const entries = readdirSync(partDir).sort();
  if (entries.length > MAX_BUNDLE_FILES) {
    errors.push(`Bundle has ${entries.length} files (max ${MAX_BUNDLE_FILES}): ${entries.join(', ')}`);
  }
  for (const reqFile of REQUIRED_BUNDLE_FILES) {
    if (!entries.includes(reqFile)) errors.push(`Missing required bundle file '${reqFile}'`);
  }
  let totalBytes = 0;
  for (const name of entries) {
    if (!ALLOWED_BUNDLE_FILES.has(name)) {
      errors.push(`Unexpected extra file in bundle: '${name}'`);
      continue;
    }
    const st = lstatSync(join(partDir, name));
    if (st.isSymbolicLink() || !st.isFile()) {
      errors.push(`Bundle entry '${name}' must be a regular non-symlink file`);
      continue;
    }
    totalBytes += st.size;
    if (name === 'build.py' && st.size > MAX_BUILD_PY_BYTES) {
      errors.push(`build.py is ${st.size} bytes (limit ${MAX_BUILD_PY_BYTES})`);
    }
  }
  if (totalBytes > maxBytes) {
    errors.push(`Bundle size ${totalBytes} bytes exceeds ${maxBytes} byte limit`);
  }
  if (errors.length > 0) {
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: { files: entries, bytes: totalBytes } };
  }

  // Validate part.json
  const partMeta = JSON.parse(readFileSync(join(partDir, 'part.json'), 'utf8'));
  if (!isPlainObject(partMeta)) {
    errors.push('part.json must be a JSON object');
  } else {
    if (partMeta.slot !== undefined && partMeta.slot !== slotId) {
      errors.push(`part.json slot '${partMeta.slot}' does not match '${slotId}'`);
    }
    if (typeof partMeta.title !== 'string' || partMeta.title.trim().length < 3) {
      errors.push('part.json must include title (>= 3 chars)');
    }
    if (typeof partMeta.note !== 'string' || partMeta.note.trim().length < 5) {
      errors.push('part.json must include a descriptive note');
    }
    if (!ALLOWED_LICENCES.includes(partMeta.licence)) {
      errors.push(`Invalid licence '${partMeta.licence}' (expected CC0-1.0)`);
    }
    if (partMeta.attested_original !== true) {
      errors.push('part.json must set attested_original: true');
    }
    for (const field of ['title', 'note']) {
      const val = typeof partMeta[field] === 'string' ? partMeta[field] : '';
      if (VENDOR_OR_MODEL_RE.test(val)) {
        errors.push(`part.json ${field} contains a disallowed vendor or model name`);
      }
      if (val.includes('!')) {
        errors.push(`part.json ${field} must not contain '!'`);
      }
    }
  }

  // Validate part.gltf
  let gltf;
  try {
    gltf = JSON.parse(readFileSync(join(partDir, 'part.gltf'), 'utf8'));
  } catch (err) {
    errors.push(`Invalid JSON in part.gltf: ${err.message}`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: { bytes: totalBytes } };
  }
  if (!isPlainObject(gltf) || gltf.asset?.version !== '2.0') {
    errors.push('part.gltf must be a valid glTF 2.0 document');
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: { bytes: totalBytes } };
  }

  const usedExts = Array.isArray(gltf.extensionsUsed) ? gltf.extensionsUsed : [];
  const reqExts = Array.isArray(gltf.extensionsRequired) ? gltf.extensionsRequired : [];
  for (const ext of new Set([...usedExts, ...reqExts])) {
    if (!ALLOWED_GLTF_EXTENSIONS.has(ext)) {
      errors.push(`Disallowed glTF extension: ${ext}`);
    }
  }

  const buffers = [];
  for (const [i, buf] of (Array.isArray(gltf.buffers) ? gltf.buffers : []).entries()) {
    const decoded = decodeBase64DataUri(buf?.uri);
    if (!decoded) {
      errors.push(`buffer ${i} must use an embedded base64 data URI (no external URIs)`);
    } else {
      buffers.push(decoded.bytes);
    }
  }
  const images = Array.isArray(gltf.images) ? gltf.images : [];
  if (images.length > maxTextures) {
    errors.push(`glTF embeds ${images.length} images (limit ${maxTextures})`);
  }
  for (const [i, img] of images.entries()) {
    if (img?.uri !== undefined) {
      const decoded = decodeBase64DataUri(img.uri);
      if (!decoded) errors.push(`image ${i} must use an embedded base64 data URI (no external URIs)`);
    } else if (!isNonNegInt(img?.bufferView)) {
      errors.push(`image ${i} must have an embedded data URI or bufferView`);
    }
  }

  const nodes = Array.isArray(gltf.nodes) ? gltf.nodes : [];
  const meshes = Array.isArray(gltf.meshes) ? gltf.meshes : [];
  const animations = Array.isArray(gltf.animations) ? gltf.animations : [];
  const skins = Array.isArray(gltf.skins) ? gltf.skins : [];
  const cameras = Array.isArray(gltf.cameras) ? gltf.cameras : [];
  const lights = Array.isArray(gltf.extensions?.KHR_lights_punctual?.lights)
    ? gltf.extensions.KHR_lights_punctual.lights
    : [];

  if (nodes.length > MAX_NODES) errors.push(`nodes ${nodes.length} exceeds ${MAX_NODES}`);
  if (animations.length > MAX_ANIMATIONS) errors.push(`animations ${animations.length} exceeds ${MAX_ANIMATIONS}`);
  if (skins.length > MAX_SKINS) errors.push(`skins ${skins.length} exceeds ${MAX_SKINS}`);
  const totalJoints = skins.reduce((sum, s) => sum + (Array.isArray(s?.joints) ? s.joints.length : 0), 0);
  if (totalJoints > MAX_JOINTS) errors.push(`joints ${totalJoints} exceeds ${MAX_JOINTS}`);
  if (cameras.length > MAX_CAMERAS) errors.push(`cameras ${cameras.length} exceeds ${MAX_CAMERAS}`);
  if (lights.length > MAX_LIGHTS) errors.push(`lights ${lights.length} exceeds ${MAX_LIGHTS}`);

  let triangles = 0;
  for (const [mi, mesh] of meshes.entries()) {
    for (const [pi, prim] of (Array.isArray(mesh?.primitives) ? mesh.primitives : []).entries()) {
      const attrs = prim?.attributes ?? {};
      if (attrs.POSITION === undefined) {
        errors.push(`mesh ${mi} primitive ${pi} missing POSITION`);
        continue;
      }
      const posRes = validateAccessor(gltf, buffers, attrs.POSITION, `mesh ${mi} prim ${pi} POSITION`);
      if (!posRes.ok) errors.push(posRes.error);
      if (prim.indices !== undefined) {
        const idxRes = validateAccessor(gltf, buffers, prim.indices, `mesh ${mi} prim ${pi} indices`);
        if (!idxRes.ok) errors.push(idxRes.error);
        else triangles += Math.floor(idxRes.acc.count / 3);
      } else if (posRes.ok) {
        triangles += Math.floor(posRes.acc.count / 3);
      }
    }
  }
  if (triangles < minTris || triangles > maxTris) {
    errors.push(`triangles ${triangles} outside allowed range [${minTris}, ${maxTris}]`);
  }

  // World-space Y bounds check for grounded kit
  let minY = Infinity;
  let maxY = -Infinity;
  const scenes = Array.isArray(gltf.scenes) ? gltf.scenes : [];
  const rootScene = scenes[gltf.scene ?? 0];
  if (!rootScene || !Array.isArray(rootScene.nodes)) {
    errors.push('glTF missing default scene nodes');
  } else if (errors.length === 0) {
    const visit = (nodeIdx, parentMat) => {
      const node = nodes[nodeIdx];
      if (!isPlainObject(node)) return;
      let local = mat4Identity();
      if (isFiniteNumberArray(node.matrix, 16)) local = node.matrix;
      else local = mat4FromTRS(node.translation, node.rotation, node.scale);
      const world = mat4Mul(parentMat, local);
      if (isNonNegInt(node.mesh) && node.mesh < meshes.length) {
        for (const prim of meshes[node.mesh].primitives ?? []) {
          const posIdx = prim?.attributes?.POSITION;
          if (posIdx === undefined) continue;
          const res = validateAccessor(gltf, buffers, posIdx, 'bounds');
          if (!res.ok) continue;
          if (res.acc.componentType === 5126 && res.acc.type === 'VEC3' && res.buf) {
            for (let i = 0; i < res.acc.count; i++) {
              const o = res.base + i * res.stride;
              const p = transformPoint(
                world,
                res.buf.readFloatLE(o),
                res.buf.readFloatLE(o + 4),
                res.buf.readFloatLE(o + 8),
              );
              if (p[1] < minY) minY = p[1];
              if (p[1] > maxY) maxY = p[1];
            }
          } else if (res.acc.min && res.acc.max) {
            for (const x of [res.acc.min[0], res.acc.max[0]]) {
              for (const y of [res.acc.min[1], res.acc.max[1]]) {
                for (const z of [res.acc.min[2], res.acc.max[2]]) {
                  const p = transformPoint(world, x, y, z);
                  if (p[1] < minY) minY = p[1];
                  if (p[1] > maxY) maxY = p[1];
                }
              }
            }
          }
        }
      }
      for (const child of node.children ?? []) visit(child, world);
    };
    for (const n of rootScene.nodes) visit(n, mat4Identity());
  }

  if (kit.remix?.grounded === true && Number.isFinite(minY) && Math.abs(minY) > 0.005) {
    errors.push(`Grounded kit requires base at Y=0 (got min_y = ${minY.toFixed(4)})`);
  }

  // Require at least one extended feature
  const detectedShaderExts = usedExts.filter((e) => SHADER_EXTENSIONS.has(e));
  const hasExtendedFeature =
    animations.length > 0 ||
    skins.length > 0 ||
    cameras.length > 0 ||
    lights.length > 0 ||
    detectedShaderExts.length > 0;
  if (!hasExtendedFeature) {
    errors.push('Piece must include at least one extended feature (animations, skins, cameras, KHR_lights_punctual, or PBR shader extension)');
  }

  return {
    status: errors.length === 0 ? 'ACCEPTED' : 'REJECTED',
    slot: slotId,
    errors,
    warnings,
    metrics: {
      files: entries,
      bytes: totalBytes,
      triangles,
      nodes: nodes.length,
      animations: animations.length,
      skins: skins.length,
      joints: totalJoints,
      cameras: cameras.length,
      lights: lights.length,
      images: images.length,
      min_y: Number.isFinite(minY) ? Number(minY.toFixed(4)) : null,
      max_y: Number.isFinite(maxY) ? Number(maxY.toFixed(4)) : null,
      extensions_used: [...new Set(usedExts)].sort(),
    },
  };
}
