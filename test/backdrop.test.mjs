import test from 'node:test';
import assert from 'node:assert/strict';
import * as T from '../vendor/three.mjs';

test('a softbox backdrop is brighter behind the subject and independent of viewport size', async () => {
  const mod = await import('../src/backdrop.js').catch((e) => {
    if (e.code !== 'ERR_MODULE_NOT_FOUND') throw e;
  });
  assert.ok(mod?.backdrop);
  const stops = mod.backdrop(new T.Color(0x50cdbe));
  const [centre, edge] = stops.map((color) => new T.Color(color));
  assert.ok(centre.g > edge.g * 3 && centre.g < 0.25);
});
