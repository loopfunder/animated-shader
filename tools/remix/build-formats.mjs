// Build the binary formats of every built piece into a site-shaped folder.
//
//   node tools/remix/build-formats.mjs --out _site                 GLB only (pure Node, used in CI)
//   node tools/remix/build-formats.mjs --out dist/formats --usdz   GLB and USDZ (needs Blender 4.2+)
//   ... --verify                                                    re-import every output in Blender
//
// Writes <out>/<catalog>/<id>/part.glb (and part.usdz). Never writes into the repository's own catalogue
// folder (the catalog value in tools/remix/project.json, parts/ for most projects).
import { spawnSync } from 'node:child_process';
import { existsSync, lstatSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { CATALOG_DIR, GLTF_FILE, GLTF_STEM, gltfToGlb, isMainModule, parseGlb, PIECE_ID, PROJECT } from './lib.mjs';

const ROOT = fileURLToPath(new URL('../../', import.meta.url));
const HERE = fileURLToPath(new URL('./', import.meta.url));

// Every piece folder that holds the piece glTF file. The registry already refuses any other entry.
export function pieceIds(root) {
  if (!existsSync(join(root, CATALOG_DIR))) return [];
  return readdirSync(join(root, CATALOG_DIR))
    .filter((name) => PIECE_ID.test(name) && existsSync(join(root, CATALOG_DIR, name, GLTF_FILE)))
    .sort();
}

function blenderRun(blender, script, args) {
  const run = spawnSync(blender, ['-b', '--factory-startup', '-noaudio', '--python', join(HERE, script), '--', ...args], {
    encoding: 'utf8', maxBuffer: 64 << 20, timeout: 10 * 60_000,
  });
  if (run.error) throw new Error(`could not run Blender (${blender}): ${run.error.message}`);
  const out = `${run.stdout}\n${run.stderr}`;
  if (run.status !== 0 || /Traceback|^Error:/m.test(out)) throw new Error(`Blender failed on ${args.join(' ')}:\n${out.slice(-2000)}`);
  return out;
}

export function buildFormats({ root = ROOT, outDir, ids = pieceIds(root), usdz = false, blender = 'blender', log = () => {} }) {
  if (!outDir) throw new Error('outDir is required');
  const repoParts = resolve(root, CATALOG_DIR);
  const results = [];
  for (const id of ids) {
    const dir = join(outDir, CATALOG_DIR, id);
    if (resolve(dir).startsWith(`${repoParts}/`) || resolve(dir) === repoParts) {
      throw new Error(`refusing to write generated files into the repository ${CATALOG_DIR}/ folder`);
    }
    mkdirSync(dir, { recursive: true });
    const src = join(root, CATALOG_DIR, id, GLTF_FILE);
    const glb = gltfToGlb(readFileSync(src, 'utf8'));
    parseGlb(glb);
    const glbPath = join(dir, `${GLTF_STEM}.glb`);
    writeFileSync(glbPath, glb);
    const entry = { id, glb: glbPath };
    if (usdz) {
      entry.usdz = join(dir, `${GLTF_STEM}.usdz`);
      blenderRun(blender, 'export_usdz.py', [src, resolve(entry.usdz)]);
      if (!lstatSync(entry.usdz).isFile()) throw new Error(`${id}: Blender wrote no USDZ`);
    }
    log(`${id}: ${relative(process.cwd(), entry.glb)}${entry.usdz ? `, ${relative(process.cwd(), entry.usdz)}` : ''}`);
    results.push(entry);
  }
  return results;
}

// Re-import the source and each output in Blender and check nothing was lost.
export function verifyFormats({ root = ROOT, results, blender = 'blender' }) {
  const problems = [];
  const reports = [];
  for (const r of results) {
    const files = [join(root, CATALOG_DIR, r.id, GLTF_FILE), r.glb, ...(r.usdz ? [r.usdz] : [])].map((f) => resolve(f));
    const out = blenderRun(blender, 'verify_formats.py', files);
    const rows = [...out.matchAll(/^VERIFY (.*)$/gm)].map((m) => JSON.parse(m[1]));
    if (rows.length !== files.length) { problems.push(`${r.id}: Blender reported ${rows.length} of ${files.length} files`); continue; }
    const [source, ...outputs] = rows;
    for (const row of outputs) {
      for (const key of ['meshes', 'triangles', 'materials', 'images', 'images_with_pixels']) {
        if (row[key] !== source[key]) problems.push(`${r.id} ${row.file}: ${key} ${row[key]} != ${source[key]}`);
      }
      row.size_m.forEach((v, k) => {
        if (Math.abs(v - source.size_m[k]) > 0.001) problems.push(`${r.id} ${row.file}: size ${row.size_m} != ${source.size_m}`);
      });
      if (PROJECT.grounded === true && Math.abs(row.min_z) > 0.001) problems.push(`${r.id} ${row.file}: base not at 0 (${row.min_z})`);
      if (row.images_with_pixels !== row.images) problems.push(`${r.id} ${row.file}: ${row.images - row.images_with_pixels} textures lost`);
    }
    reports.push(...rows);
  }
  return { problems, reports };
}

if (isMainModule(import.meta.url)) {
  const argv = process.argv.slice(2);
  const opt = (name, fallback) => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : fallback; };
  try {
    const outDir = resolve(opt('--out', join(ROOT, 'dist/formats')));
    const blender = opt('--blender', process.env.BLENDER ?? 'blender');
    const results = buildFormats({ outDir, usdz: argv.includes('--usdz'), blender, log: (line) => console.log(line) });
    if (argv.includes('--verify')) {
      const { problems, reports } = verifyFormats({ results, blender });
      for (const row of reports) console.log(`  ${JSON.stringify(row)}`);
      if (problems.length) throw new Error(`verification failed:\n${problems.join('\n')}`);
      console.log(`VERIFIED: ${results.length} pieces re-imported in Blender with matching meshes, triangles, materials, textures and size`);
    }
    console.log(`FORMATS OK: ${results.length} pieces into ${outDir}`);
  } catch (error) {
    console.error(`FORMATS FAILED: ${error.message}`);
    process.exitCode = 1;
  }
}
