// Build catalog.json: one deterministic list of every built piece and where to fetch it.
//
//   node tools/remix/fetch-desk-credits.mjs --out _site/credits.json
//   node tools/remix/build-formats.mjs --out _site
//   node tools/remix/build-catalog.mjs --site _site --credits _site/credits.json --out _site/catalog.json
//
// Options: --index <path> (default <catalog>/index.json), --credits <path> (default desk/credits.json),
// --commit <sha> (default git HEAD), --base <url> (default the Pages site), --served gltf,glb,
// --check (exit 1 if --out differs from what would be written).
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { pieceIds } from './build-formats.mjs';
import {
  assertCleanMaker, assertCreditMatchesMaker, CATALOG_DIR, COMPANION_FILES, creditRequired, findThumbnail,
  gitCommit, GLTF_FILE, GLTF_STEM, isMainModule, LICENCE, loadDeskCredits, META_FILE,
  pieceCredit as canonicalPieceCredit, PLACEHOLDER_MAKERS, PROJECT, PROJECT_SLUG, PROJECT_TITLE,
  readGitIdentityNames, REPO_URL, resolveMakerFromMeta, round, sceneBounds, sha256, SITE_BASE, stableStringify,
} from './lib.mjs';

const ROOT = fileURLToPath(new URL('../../', import.meta.url));

export const FORMATS = {
  gltf: { media_type: 'model/gltf+json', note: 'glTF 2.0 JSON, buffers and textures embedded as base64 data URIs' },
  glb: { media_type: 'model/gltf-binary', note: 'the same glTF 2.0 content packed into one binary file' },
  usdz: { media_type: 'model/vnd.usdz+zip', note: 'Universal Scene Description for Apple platforms (RealityKit, SceneKit, Quick Look), textures packed inside' },
};

export const CREDIT_LINE = LICENCE.credit_line;

export function pieceCredit({ title, maker, licence }) {
  return canonicalPieceCredit({ title, maker, projectTitle: PROJECT_TITLE, licence });
}

const IS_REAL_SCALE = typeof PROJECT.real_scale === 'boolean' ? PROJECT.real_scale : PROJECT.grounded === true;

export const CONVENTIONS = PROJECT.grounded
  ? {
      units: 'metres',
      up_axis: '+Y',
      ground: 'base rests on Y = 0',
      origin: 'centred on X = 0, Z = 0',
      scale: IS_REAL_SCALE
        ? '1:1 real-world metres'
        : 'gallery display scale (not real-world size; check size_m before placing)',
    }
  : { units: 'metres', up_axis: '+Y', placement: 'as modelled: each piece keeps its own position; size_m is its bounding size' };

// Support both { items: [...] } (standard registry) and { slots: [...] } (kit-rooftop shape).
export function normalizeIndex(raw) {
  if (!raw || typeof raw !== 'object') throw new Error('index is required');
  if (Array.isArray(raw.items)) return raw;
  if (Array.isArray(raw.slots)) {
    const items = raw.slots.map((slot) => ({
      id: slot.id,
      built: slot.built === true || slot.status === 'built',
      builder: slot.builder ?? slot.handle ?? null,
      category: slot.category ?? slot.tier,
      preview: slot.preview,
      geometry: slot.geometry,
    }));
    return {
      ...raw,
      items,
      counts: {
        total: raw.counts?.total ?? raw.total_slots ?? items.length,
        built: raw.counts?.built ?? raw.built_slots ?? items.filter((i) => i.built).length,
      },
    };
  }
  throw new Error('index must contain an items or slots array');
}

// Without a registry index, list what is on disk and resolve makers from the Desk credit ledger or piece metadata.
export function indexFromDisk(root, { creditsPath = null } = {}) {
  const creditsMap = loadDeskCredits(root, creditsPath);
  const builtIds = pieceIds(root);
  const items = builtIds.map((id) => {
    const metaPath = join(root, CATALOG_DIR, id, META_FILE);
    let meta = null;
    try { meta = existsSync(metaPath) ? JSON.parse(readFileSync(metaPath, 'utf8')) : null; } catch { meta = null; }
    const builder = creditsMap.get(id)?.maker ?? resolveMakerFromMeta(meta) ?? null;
    return { id, built: true, builder };
  });
  const deskItemsDir = join(root, 'desk/items');
  const totalSlots = existsSync(deskItemsDir)
    ? readdirSync(deskItemsDir).filter((n) => n.endsWith('.json')).length
    : items.length;
  return { items, counts: { total: Math.max(totalSlots, items.length) } };
}

function fileEntry(path, abs, served, baseUrl) {
  const buf = readFileSync(abs);
  return { path, url: served ? `${baseUrl}${path}` : undefined, bytes: buf.length, sha256: sha256(buf) };
}

export function buildCatalog({
  root = ROOT,
  index: rawIndex,
  siteDir,
  commit,
  baseUrl = SITE_BASE,
  served = ['gltf', 'glb'],
  releaseRoot,
  credits = null,
  creditsPath = null,
  allowUnverifiedMakers = false,
}) {
  const index = normalizeIndex(rawIndex);
  if (!/^[0-9a-f]{40}$/.test(commit ?? '')) throw new Error('commit must be a full 40-character sha');
  const built = index.items.filter((item) => item.built).sort((a, b) => (a.id < b.id ? -1 : 1));
  const onDisk = pieceIds(root);
  const listed = built.map((item) => item.id);
  if (onDisk.join(',') !== listed.join(',')) {
    throw new Error(`${CATALOG_DIR}/index.json is stale (lists ${listed.length} built, ${CATALOG_DIR}/ holds ${onDisk.length}): rebuild it with the project's registry first`);
  }

  const creditsMap = credits instanceof Map ? credits : loadDeskCredits(root, creditsPath);
  const gitNames = allowUnverifiedMakers ? [] : readGitIdentityNames(root);

  const allExtensions = new Set();
  const pieces = built.map((item) => {
    const meta = JSON.parse(readFileSync(join(root, CATALOG_DIR, item.id, META_FILE), 'utf8'));
    const gltf = JSON.parse(readFileSync(join(root, CATALOG_DIR, item.id, GLTF_FILE), 'utf8'));
    const bounds = sceneBounds(gltf);
    const pieceExtensions = [...new Set((Array.isArray(gltf.extensionsUsed) ? gltf.extensionsUsed : []).filter((e) => typeof e === 'string' && e.trim()))].sort();
    for (const ext of pieceExtensions) allExtensions.add(ext);
    const animCount = Array.isArray(gltf.animations) ? gltf.animations.length : 0;
    const skinCount = Array.isArray(gltf.skins) ? gltf.skins.length : 0;
    const camCount = Array.isArray(gltf.cameras) ? gltf.cameras.length : 0;
    const lightCount = Array.isArray(gltf.extensions?.KHR_lights_punctual?.lights)
      ? gltf.extensions.KHR_lights_punctual.lights.length
      : 0;
    const features = {};
    if (animCount > 0) features.animations_count = animCount;
    if (skinCount > 0) features.skins_count = skinCount;
    if (camCount > 0) features.cameras_count = camCount;
    if (lightCount > 0) features.lights_count = lightCount;
    const files = {};
    for (const fmt of Object.keys(FORMATS)) {
      const path = `${CATALOG_DIR}/${item.id}/${GLTF_STEM}.${fmt}`;
      const candidates = [siteDir && join(siteDir, path), fmt === 'gltf' && join(root, path)].filter(Boolean);
      const abs = candidates.find((p) => existsSync(p));
      if (abs) files[fmt] = fileEntry(path, abs, served.includes(fmt), baseUrl);
    }
    if (!files.gltf || !files.glb) throw new Error(`${item.id}: missing ${files.gltf ? `${GLTF_STEM}.glb (run build-formats first)` : GLTF_FILE}`);
    const companionFiles = {};
    for (const cf of COMPANION_FILES) {
      const rel = `${CATALOG_DIR}/${item.id}/${cf}`;
      const abs = [siteDir && join(siteDir, rel), join(root, rel)].filter(Boolean).find((p) => existsSync(p));
      if (abs) {
        const servedCompanion = Boolean(siteDir && existsSync(join(siteDir, rel)));
        companionFiles[cf] = fileEntry(rel, abs, servedCompanion, baseUrl);
      }
    }
    const photo = findThumbnail({ root, siteDir, id: item.id, preview: item.preview, baseUrl });
    const deskCredit = creditsMap.get(item.id) ?? null;
    const maker = deskCredit?.maker ?? item.builder ?? resolveMakerFromMeta(meta) ?? null;
    const verifiedDeskMaker = Boolean(deskCredit?.maker);
    if (!allowUnverifiedMakers) {
      assertCleanMaker(maker, { gitNames, verifiedDeskMaker, context: item.id });
    }
    const credit = pieceCredit({ title: meta.title, maker, licence: meta.licence });
    assertCreditMatchesMaker({ maker, credit, context: item.id });
    return {
      id: item.id,
      title: meta.title,
      note: meta.note,
      category: item.category,
      maker,
      licence: meta.licence,
      credit,
      credit_required: creditRequired(meta.licence),
      size_m: bounds.size.map((v) => round(v)),
      triangles: item.geometry?.triangles,
      tool: meta.tool ? [meta.tool, meta.tool_version].filter(Boolean).join(' ') : undefined,
      extensions_used: pieceExtensions.length ? pieceExtensions : undefined,
      features: Object.keys(features).length ? features : undefined,
      files,
      companion_files: Object.keys(companionFiles).length ? companionFiles : undefined,
      thumbnail: photo,
    };
  });

  // Fail closed: a format is served only when EVERY built piece actually has that file.
  const formats = {};
  for (const [fmt, info] of Object.entries(FORMATS)) {
    const anyPresent = pieces.some((p) => Boolean(p.files[fmt]));
    const allPresent = pieces.length > 0 && pieces.every((p) => Boolean(p.files[fmt]));
    const isServed = allPresent && served.includes(fmt);
    formats[fmt] = { ...info, served: isServed, present: anyPresent };
    if (anyPresent && !isServed) {
      formats[fmt].where = 'in the release zip only, at the listed path';
      for (const piece of pieces) {
        if (piece.files[fmt]) piece.files[fmt].url = undefined;
      }
    }
  }

  return {
    schema: 'loopfunder-catalog-v1',
    project: { slug: PROJECT_SLUG, title: PROJECT_TITLE, site: baseUrl },
    commit,
    base_url: baseUrl,
    release_root: releaseRoot,
    licence: {
      assets: LICENCE.assets,
      code: LICENCE.code,
      credit: LICENCE.credit,
      summary: LICENCE.summary,
      credit_line: CREDIT_LINE,
    },
    conventions: CONVENTIONS,
    extensions_used: [...allExtensions].sort(),
    counts: { pieces: pieces.length, slots: index.counts?.total ?? index.items.length },
    formats,
    links: {
      catalog: `${baseUrl}catalog.json`,
      use: `${baseUrl}use.txt`,
      release: `${REPO_URL}/releases/latest`,
      repo: REPO_URL,
      issues: `${REPO_URL}/issues/new`,
    },
    pieces,
  };
}

export const catalogText = (catalog) => stableStringify(catalog);

export { PLACEHOLDER_MAKERS };
export function placeholderMakers(catalog) {
  return catalog.pieces
    .filter((p) => !p.maker || PLACEHOLDER_MAKERS.has(String(p.maker).toLowerCase()))
    .map((p) => p.id)
    .sort();
}

export function warnPlaceholderMakers(catalog) {
  const ids = placeholderMakers(catalog);
  if (ids.length === 0) return;
  const text = `MAKERS MISSING: ${ids.join(', ')} credited to a placeholder, not a handle. `
    + 'Provide desk/credits.json via tools/remix/fetch-desk-credits.mjs.';
  console.error(process.env.GITHUB_ACTIONS ? `::warning::${text}` : `\n*** ${text} ***\n`);
}

if (isMainModule(import.meta.url)) {
  const argv = process.argv.slice(2);
  const opt = (name, fallback) => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : fallback; };
  try {
    const creditsPath = opt('--credits', null);
    const indexPath = resolve(opt('--index', join(ROOT, CATALOG_DIR, 'index.json')));
    const index = existsSync(indexPath)
      ? JSON.parse(readFileSync(indexPath, 'utf8'))
      : indexFromDisk(ROOT, { creditsPath });
    const out = resolve(opt('--out', join(ROOT, 'catalog.json')));
    const catalog = buildCatalog({
      index,
      siteDir: resolve(opt('--site', join(ROOT, 'dist/formats'))),
      commit: opt('--commit') ?? gitCommit(ROOT),
      baseUrl: opt('--base', SITE_BASE),
      served: opt('--served', 'gltf,glb').split(','),
      creditsPath,
      allowUnverifiedMakers: argv.includes('--allow-unverified-makers'),
    });
    const text = catalogText(catalog);
    if (argv.includes('--check')) {
      const current = existsSync(out) ? readFileSync(out, 'utf8') : '';
      if (current !== text) throw new Error(`${out} is not current: rebuild it`);
      console.log(`CATALOG CURRENT: ${out}`);
    } else {
      writeFileSync(out, text);
      console.log(`CATALOG OK: ${JSON.parse(text).counts.pieces} pieces into ${out}`);
    }
  } catch (error) {
    console.error(`CATALOG FAILED: ${error.message}`);
    process.exitCode = 1;
  }
}
