// Rebuilds vendor/three.mjs from the pinned packages in this folder.
//
//   npm ci --ignore-scripts     install the exact three and esbuild versions from package-lock.json
//   node build.mjs              write vendor/three.mjs, vendor/THREE-LICENSE and bundle.json
//   node build.mjs --check      build in memory and fail if the committed files differ
//
// The same pinned inputs give the same bytes on every machine, so --check proves that the
// committed bundle is this recipe's output and was not edited by hand.
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const VENDOR = join(HERE, '..', '..', 'vendor');
const require = createRequire(import.meta.url);
const pins = JSON.parse(readFileSync(join(HERE, 'package.json'), 'utf8')).devDependencies;

function installed(name) {
  try {
    return JSON.parse(readFileSync(join(HERE, 'node_modules', name, 'package.json'), 'utf8')).version;
  } catch {
    throw new Error(`${name} is not installed here; run "npm ci --ignore-scripts" in tools/vendor-three first`);
  }
}
for (const name of ['three', 'esbuild']) {
  const have = installed(name);
  if (have !== pins[name]) throw new Error(`${name}@${have} is installed but package.json pins ${pins[name]}`);
}

const esbuild = require('esbuild');
const banner = `// three@${pins.three} (MIT, see THREE-LICENSE), scoped build. Do not edit: change tools/vendor-three/entry.mjs and rebuild.`;
const result = await esbuild.build({
  absWorkingDir: HERE,
  entryPoints: ['entry.mjs'],
  bundle: true,
  minify: true,
  format: 'esm',
  legalComments: 'eof',
  banner: { js: banner },
  write: false,
  logLevel: 'warning',
});
const bundle = Buffer.from(result.outputFiles[0].contents);
const licence = readFileSync(join(HERE, 'node_modules', 'three', 'LICENSE'));
const lock = `${JSON.stringify({
  three: pins.three,
  esbuild: pins.esbuild,
  bytes: bundle.length,
  sha256: createHash('sha256').update(bundle).digest('hex'),
}, null, 2)}\n`;

const outputs = [
  [join(VENDOR, 'three.mjs'), bundle],
  [join(VENDOR, 'THREE-LICENSE'), licence],
  [join(HERE, 'bundle.json'), Buffer.from(lock)],
];

if (process.argv.includes('--check')) {
  const stale = outputs.filter(([file, bytes]) => {
    try {
      return !readFileSync(file).equals(bytes);
    } catch {
      return true;
    }
  }).map(([file]) => file);
  if (stale.length) {
    console.error(`Out of date, rebuild with "node build.mjs":\n${stale.join('\n')}`);
    process.exit(1);
  }
  console.log(`vendor/three.mjs matches three@${pins.three} built with esbuild@${pins.esbuild} (${bundle.length} bytes)`);
} else {
  for (const [file, bytes] of outputs) writeFileSync(file, bytes);
  console.log(`wrote vendor/three.mjs: three@${pins.three}, esbuild@${pins.esbuild}, ${bundle.length} bytes`);
}
