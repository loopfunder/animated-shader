// The rules that decide which pieces run live on the page, and at what size.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MAX_PIXEL_RATIO,
  cappedPixelRatio,
  drawingSize,
  initialMode,
  stepSeconds,
  LiveSet,
} from '../src/live-core.js';

test('pixel ratio is capped at 2 and falls back to 1 for nonsense', () => {
  assert.equal(MAX_PIXEL_RATIO, 2);
  assert.equal(cappedPixelRatio(1), 1);
  assert.equal(cappedPixelRatio(1.5), 1.5);
  assert.equal(cappedPixelRatio(2), 2);
  assert.equal(cappedPixelRatio(3), 2);
  assert.equal(cappedPixelRatio(4.5), 2);
  assert.equal(cappedPixelRatio(0), 1);
  assert.equal(cappedPixelRatio(undefined), 1);
  assert.equal(cappedPixelRatio(NaN), 1);
});

test('drawing size follows the box size times the capped ratio', () => {
  assert.deepEqual(drawingSize(320, 240, 3), { width: 640, height: 480, ratio: 2 });
  assert.deepEqual(drawingSize(335.5, 251.6, 1), { width: 336, height: 252, ratio: 1 });
  assert.deepEqual(drawingSize(0, 0, 2), { width: 1, height: 1, ratio: 2 });
});

test('first mode: still without WebGL, paused with a Play button for reduced motion, playing otherwise', () => {
  assert.equal(initialMode({ webgl: false, reducedMotion: false }), 'still');
  assert.equal(initialMode({ webgl: false, reducedMotion: true }), 'still');
  assert.equal(initialMode({ webgl: true, reducedMotion: true }), 'paused');
  assert.equal(initialMode({ webgl: true, reducedMotion: false }), 'playing');
});

test('animation steps are capped so a piece does not jump after a pause', () => {
  assert.equal(stepSeconds(null, 1000), 0);
  assert.equal(stepSeconds(1000, 1016), 0.016);
  assert.equal(stepSeconds(1000, 9000), 0.1);
  assert.equal(stepSeconds(1000, 900), 0);
});

test('only pieces in view, playing, on a visible tab are drawn', () => {
  const set = new LiveSet();
  set.add('a001', 'playing');
  set.add('a002', 'playing');
  set.add('a003', 'paused');
  assert.deepEqual(set.drawList(), [], 'nothing is in view yet');
  assert.equal(set.needsLoop(), false);

  set.setInView('a001', true);
  set.setInView('a003', true);
  assert.deepEqual(set.drawList(), ['a001']);
  assert.equal(set.needsLoop(), true);

  set.setInView('a001', false);
  assert.deepEqual(set.drawList(), [], 'off-screen pieces pause');

  set.setInView('a001', true);
  set.setHidden(true);
  assert.deepEqual(set.drawList(), [], 'hidden tab pauses everything');
  assert.equal(set.needsLoop(), false);
  set.setHidden(false);
  assert.deepEqual(set.drawList(), ['a001']);
});

test('a piece is fetched only once it is in view and asked to play', () => {
  const set = new LiveSet();
  set.add('a001', 'playing');
  set.add('a002', 'paused');
  set.add('a003', 'still');
  assert.equal(set.shouldLoad('a001'), false);
  for (const id of ['a001', 'a002', 'a003']) set.setInView(id, true);
  assert.equal(set.shouldLoad('a001'), true);
  assert.equal(set.shouldLoad('a002'), false, 'reduced motion: no download until Play');
  assert.equal(set.shouldLoad('a003'), false, 'no WebGL: never download');
});

test('Play and Pause toggle; still and failed pieces have no button and never draw', () => {
  const set = new LiveSet();
  set.add('a001', 'paused');
  set.add('a002', 'still');
  set.setInView('a001', true);
  set.setInView('a002', true);
  assert.equal(set.buttonLabel('a001'), 'Play');
  assert.equal(set.buttonLabel('a002'), null);
  set.toggle('a001');
  assert.equal(set.mode('a001'), 'playing');
  assert.equal(set.buttonLabel('a001'), 'Pause');
  assert.deepEqual(set.drawList(), ['a001']);
  set.toggle('a002');
  assert.equal(set.mode('a002'), 'still');

  set.fail('a001');
  assert.equal(set.mode('a001'), 'failed');
  assert.equal(set.buttonLabel('a001'), null);
  assert.deepEqual(set.drawList(), []);
  set.toggle('a001');
  assert.equal(set.mode('a001'), 'failed', 'a failed piece cannot be restarted');
  assert.equal(set.shouldLoad('a001'), false);
});

test('losing WebGL turns every piece into a still', () => {
  const set = new LiveSet();
  set.add('a001', 'playing');
  set.add('a002', 'paused');
  set.failAll();
  assert.equal(set.mode('a001'), 'failed');
  assert.equal(set.mode('a002'), 'failed');
});

test('a piece may only use data inside its own file: any other URI is refused', async () => {
  const { allowedResourceUri, MAX_PIECE_BYTES } = await import('../src/live-core.js');
  assert.equal(MAX_PIECE_BYTES, 8 * 1024 * 1024, 'same cap as the desk item spec (max_bytes)');
  assert.equal(allowedResourceUri('data:application/octet-stream;base64,AAAA'), true);
  assert.equal(allowedResourceUri('data:image/png;base64,iVBORw0KGgo='), true);
  assert.equal(allowedResourceUri('data:image/jpeg;base64,/9j/'), true);
  assert.equal(allowedResourceUri('data:image/svg+xml;base64,PHN2Zz4='), false, 'no SVG');
  assert.equal(allowedResourceUri('data:text/html;base64,PGI+'), false);
  assert.equal(allowedResourceUri('https://example.com/x.bin'), false);
  assert.equal(allowedResourceUri('javascript:alert(1)'), false);
  assert.equal(allowedResourceUri('blob:https://loopfunder.github.io/x'), false);
  assert.equal(allowedResourceUri('textures/a.png'), false);
  assert.equal(allowedResourceUri(''), false);
  assert.equal(allowedResourceUri(42), false);
});

test('the live view loads only the piece file the catalogue names inside this site', async () => {
  const { piecePath } = await import('../src/live-core.js');
  assert.equal(piecePath({ id: 'a001', files: { glb: { path: 'parts/a001/part.glb' }, gltf: { path: 'parts/a001/part.gltf' } } }), 'parts/a001/part.glb');
  assert.equal(piecePath({ id: 'a002', files: { gltf: { path: 'parts/a002/part.gltf' } } }), 'parts/a002/part.gltf');
  assert.equal(piecePath({ id: 'a003', files: {} }), 'parts/a003/part.gltf', 'falls back to the published bundle path');
  assert.equal(piecePath({ id: 'a004', files: { glb: { path: 'https://evil.example/x.glb' } } }), 'parts/a004/part.gltf');
  assert.equal(piecePath({ id: 'a005', files: { glb: { path: 'parts/a006/part.glb' } } }), 'parts/a005/part.gltf', 'must be its own slot');
  assert.equal(piecePath({ id: '../x', files: {} }), null);
  assert.equal(piecePath(null), null);
});
