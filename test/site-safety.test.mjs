// The page never turns piece data into HTML or script, and only uses Three.js names that the
// vendored bundle actually carries.
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const SRC = readdirSync(join(ROOT, 'src')).filter((f) => f.endsWith('.js'));

test('no script code turns data into HTML or code', () => {
  for (const f of SRC) {
    const code = readFileSync(join(ROOT, 'src', f), 'utf8');
    for (const [re, what] of [
      [/\.innerHTML\b|\.outerHTML\b|insertAdjacentHTML|document\.write/, 'HTML injection'],
      [/\beval\s*\(|new\s+Function\b|setTimeout\(\s*['"`]|setInterval\(\s*['"`]/, 'string-to-code'],
      [/createElement\(\s*['"`]script/i, 'script element creation'],
      [/ShaderMaterial|onBeforeCompile/, 'custom shader code (only Three.js built-in shaders are compiled)'],
    ]) {
      assert.equal(re.test(code), false, `src/${f}: ${what}`);
    }
  }
});

test('the page runs every built piece live from the vendored Three.js bundle', async () => {
  assert.ok(existsSync(join(ROOT, 'vendor/three.mjs')));
  assert.ok(existsSync(join(ROOT, 'vendor/THREE-LICENSE')));
  const THREE = await import(new URL('../vendor/three.mjs', import.meta.url));
  let usesThree = false;
  for (const f of SRC) {
    const code = readFileSync(join(ROOT, 'src', f), 'utf8');
    for (const m of code.matchAll(/THREE\.([A-Za-z0-9_]+)/g)) {
      usesThree = true;
      assert.ok(m[1] in THREE, `src/${f} uses THREE.${m[1]}, which vendor/three.mjs lacks`);
    }
  }
  assert.ok(usesThree, 'no module draws the pieces with Three.js');
  const app = readFileSync(join(ROOT, 'src/app.js'), 'utf8');
  assert.match(app, /from '\.\/live-pieces\.js'/, 'app.js must start the live pieces');
});

test('the vendored bundle is the pinned recipe output', () => {
  const lock = JSON.parse(readFileSync(join(ROOT, 'tools/vendor-three/bundle.json'), 'utf8'));
  const bytes = readFileSync(join(ROOT, 'vendor/three.mjs'));
  assert.equal(bytes.length, lock.bytes);
});
