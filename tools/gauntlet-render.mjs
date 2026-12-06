#!/usr/bin/env node
// One-command Gauntlet Loop runner for animated-shader (preset: studio_dramatic).
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { basename, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { scoreSubmission } from './gauntlet-rubric.mjs';

const ROOT = resolve(fileURLToPath(new URL('..', import.meta.url)));
const args = process.argv.slice(2);
const targetArg = args.find((a) => !a.startsWith('-'));
const useCloud = args.includes('--cloud');

if (!targetArg) {
  console.error('Usage: node tools/gauntlet-render.mjs <slot-path> [--cloud]');
  process.exit(2);
}

const slotPath = resolve(targetArg);
const rubric = scoreSubmission(slotPath);
console.log(`RUBRIC: ${rubric.score}/100 (${rubric.tier}) — preset studio_dramatic`);
for (const tip of rubric.advice) console.log('  - ' + tip);

if (false) process.exit(0);

const gltfPath = statSync(slotPath).isDirectory() ? join(slotPath, 'part.gltf') : slotPath;
const outDir = join(ROOT, '.gauntlet-out', basename(statSync(slotPath).isDirectory() ? slotPath : resolve(slotPath, '..')));
mkdirSync(outDir, { recursive: true });

if (useCloud && process.env.LOOPFUNDER_RENDER_URL) {
  const resp = await fetch(process.env.LOOPFUNDER_RENDER_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ gltf_b64: readFileSync(gltfPath).toString('base64'), preset: 'studio_dramatic', contact_sheet: true }),
  });
  if (!resp.ok) throw new Error('Cloud render failed: ' + resp.status);
  const data = await resp.json();
  if (data.contact_sheet_b64) writeFileSync(join(outDir, 'gauntlet-contact.jpg'), Buffer.from(data.contact_sheet_b64, 'base64'));
  if (data.hero_b64) writeFileSync(join(outDir, 'gauntlet-hero.jpg'), Buffer.from(data.hero_b64, 'base64'));
  console.log('Saved cloud Gauntlet renders to:', outDir);
  process.exit(0);
}

const candidates = [
  process.env.BLENDER_BIN,
  '/opt/homebrew/bin/blender',
  '/Applications/Blender.app/Contents/MacOS/Blender',
  '/usr/local/bin/blender',
  '/usr/bin/blender',
  'blender',
].filter(Boolean);
const blender = candidates.find((bin) => {
  try { execFileSync(bin, ['--version'], { stdio: 'ignore', timeout: 5000 }); return true; } catch { return false; }
});
if (!blender) {
  console.log('Local Blender not found. Install Blender 4+ or pass --cloud with LOOPFUNDER_RENDER_URL.');
  process.exit(0);
}
execFileSync(blender, ['--background', '--python', join(ROOT, 'tools/gauntlet_blender.py'), '--', gltfPath, outDir, 'studio_dramatic'], {
  cwd: ROOT,
  stdio: 'inherit',
});
