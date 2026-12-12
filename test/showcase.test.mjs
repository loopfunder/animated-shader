import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from '../vendor/three.mjs';
import { LiveSet } from '../src/live-core.js';

test('inspection pauses background cards and respects manual pauses', () => {
  const set = new LiveSet();
  for (const id of ['a001', 'a011']) {
    set.add(id, 'playing');
    set.setInView(id, true);
  }
  set.setSolo('a011');
  assert.deepEqual(set.drawList(), ['a011']);
  assert.equal(set.shouldLoad('a001'), false);
  set.toggle('a011');
  assert.equal(set.needsLoop(), false);
  set.setSolo(null);
  assert.deepEqual(set.drawList(), ['a001']);
  assert.equal(set.mode('a011'), 'paused');
});

test('the display follows the support and keeps a long moving arm in frame', async () => {
  const { measurePiece } = await import('../src/showcase.js');
  const group = new THREE.Group();
  const base = new THREE.Mesh(new THREE.CylinderGeometry(.25, .25, .1, 32));
  base.position.set(2, .15, -1);
  const arm = new THREE.Mesh(new THREE.BoxGeometry(.8, .1, .1));
  arm.position.set(2.35, .65, -1);
  group.add(base, arm);
  const profile = measurePiece(group, null, 0);
  assert.ok(profile.origin.distanceTo(new THREE.Vector3(2, .1, -1)) < .00001);
  assert.ok(profile.radius > .29 && profile.radius < .52);
  assert.ok(profile.triangles > 12);
});

test('portrait and landscape views contain the footprint and overhang at every angle', async () => {
  const { fitProfile } = await import('../src/showcase.js');
  const outline = [[-.11, .6], [0, .59], [.48, 1.21], [1.16, .34]];
  for (const aspect of [.56, 1, 4 / 3, 1.8]) {
    for (const angle of [.08, .35, .82, 1.1]) {
      const { height, distance } = fitProfile(outline, aspect, angle);
      const v = Math.tan(35 * Math.PI / 360);
      const [s, c] = [Math.sin(angle), Math.cos(angle)];
      for (const [y, r] of outline) {
        for (let i = 0; i < 360; i++) {
          const a = i * Math.PI / 180;
          const z = r * Math.cos(a);
          const depth = distance - (y - height) * s - z * c;
          assert.ok(Math.abs(((y - height) * c - z * s) / (depth * v)) <= .871);
          assert.ok(Math.abs(r * Math.sin(a) / (depth * v * aspect)) <= .871);
        }
      }
    }
  }
});
