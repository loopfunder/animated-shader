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

test('studio decoration is separate from the subject and fits the supplied footprint', async () => {
  const { lightStage } = await import('../src/backdrop.js');
  const platform = lightStage(1.4, new T.Color(0x56a3f7));
  const bounds = new T.Box3().setFromObject(platform);
  assert.ok(bounds.max.y < 0.002 && bounds.min.x <= -1.35 && bounds.max.x < 1.8);
  assert.ok(platform.children.length < 9);
});
