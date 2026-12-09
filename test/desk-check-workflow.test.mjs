import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));

test('desk-check.yml snapshot() accepts a brand-new slot directory and rejects symlinks/top-level edits', () => {
  const wf = readFileSync(join(ROOT, '.github/workflows/desk-check.yml'), 'utf8');
  const m = wf.match(/python3 - <<'PY'\n([\s\S]*?)\n\s+PY/);
  assert.ok(m, 'Could not find embedded Python slot derivation script in desk-check.yml');
  const rawLines = m[1].split('\n');
  const indent = rawLines.find((l) => l.trim()).match(/^ */)[0].length;
  const pyScript = rawLines.map((l) => l.slice(indent)).join('\n');

  const tmp = mkdtempSync(join(tmpdir(), 'animated-shader-wf-snap-'));
  try {
    mkdirSync(join(tmp, 'base/parts/a001'), { recursive: true });
    writeFileSync(join(tmp, 'base/parts/a001/part.json'), '{}');
    cpSync(join(tmp, 'base/parts'), join(tmp, 'pr/parts'), { recursive: true });

    mkdirSync(join(tmp, 'pr/parts/a009'), { recursive: true });
    writeFileSync(join(tmp, 'pr/parts/a009/build.py'), 'def build(): pass\n');
    writeFileSync(join(tmp, 'pr/parts/a009/part.gltf'), '{}');
    writeFileSync(join(tmp, 'pr/parts/a009/part.json'), '{}');
    const ok = spawnSync('python3', ['-c', pyScript], { cwd: tmp, encoding: 'utf8' });
    assert.equal(ok.status, 0, `Expected new slot a009 to pass, stderr=${ok.stderr}`);
    assert.equal(ok.stdout.trim(), 'a009');

    rmSync(join(tmp, 'pr/parts/a009'), { recursive: true, force: true });
    symlinkSync(join(tmp, 'base/parts/a001'), join(tmp, 'pr/parts/a009'));
    const badSym = spawnSync('python3', ['-c', pyScript], { cwd: tmp, encoding: 'utf8' });
    assert.notEqual(badSym.status, 0, 'Symlink slot directory must be rejected');

    rmSync(join(tmp, 'pr/parts/a009'), { force: true });
    writeFileSync(join(tmp, 'pr/parts/index.json'), '{}');
    const badTop = spawnSync('python3', ['-c', pyScript], { cwd: tmp, encoding: 'utf8' });
    assert.notEqual(badTop.status, 0, 'Top-level file under parts/ must be rejected');
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
});
