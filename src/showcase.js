// A low display base should follow the feet, even if the sculpture overhangs
// one side. Measure the transformed meshes, including rigged vertices.
import * as THREE from '../vendor/three.mjs';

export function measurePiece(root, mixer, duration) {
  const point = new THREE.Vector3();
  const bounds = new THREE.Box3();
  const meshes = [];
  let triangles = 0;
  root.traverseVisible((node) => {
    if (!node.isMesh || !node.geometry?.attributes.position) return;
    const count = node.geometry.attributes.position.count;
    triangles += Math.floor((node.geometry.index?.count ?? count) / 3);
    meshes.push({ node, count });
  });

  function vertices(visit) {
    root.updateMatrixWorld(true);
    for (const { node, count } of meshes) {
      for (let i = 0; i < count; i++) {
        node.getVertexPosition(i, point).applyMatrix4(node.matrixWorld);
        visit(point);
      }
    }
  }

  vertices((p) => bounds.expandByPoint(p));
  if (bounds.isEmpty()) throw new Error('empty view');
  const floor = bounds.min.y;
  const size = bounds.getSize(new THREE.Vector3());
  const base = new THREE.Box3();
  const threshold = floor + size.y * 0.018;
  vertices((p) => { if (p.y <= threshold) base.expandByPoint(p); });
  const origin = base.getCenter(new THREE.Vector3());
  origin.y = floor;

  // Store the widest point in each of 64 height slices instead of retaining
  // another complete mesh. A radial profile keeps framing stable during a turn.
  const profile = new Map();
  let foot = 0;
  let lowerCase = 0;
  let extent = 0;
  const samples = duration > 0 && mixer ? 8 : 1;
  const start = mixer?.time ?? 0;
  const step = Math.max(size.y, size.x, size.z, .001) / 64;
  for (let frame = 0; frame < samples; frame++) {
    if (samples > 1) mixer.setTime(duration * frame / samples);
    vertices((p) => {
      const r = Math.hypot(p.x - origin.x, p.z - origin.z);
      const i = Math.floor((p.y - floor) / step);
      profile.set(i, Math.max(profile.get(i) || 0, r));
      if (p.y <= threshold) foot = Math.max(foot, r);
      if (p.y <= floor + size.y * .075) lowerCase = Math.max(lowerCase, r);
      extent = Math.max(extent, r);
    });
  }
  if (samples > 1) {
    mixer.setTime(start);
    root.updateMatrixWorld(true);
  }
  // Leave a ring of bare slate around the support, inside the brass markers.
  const radius = Math.max(foot * 1.21, lowerCase * 1.09, extent * .66, size.y * .225, .001);
  const outline = [[-.19 * radius, 1.025 * radius], [0, radius]];
  for (const [i, r] of profile) {
    outline.push([i * step, r], [(i + 1) * step, r]);
  }
  return { origin, outline, radius, triangles };
}

// For a point at height y and radius r, both limiting vertical projections
// occur at the front or rear of its orbit. Fit both, then fit the widest
// possible horizontal projection at this elevation. No change of zoom on yaw.
export function fitProfile(outline, aspect, elevation, fov = 35) {
  const v = Math.tan(fov * Math.PI / 360) * .87;
  const h = v * Math.max(.1, aspect);
  const s = Math.sin(elevation);
  const c = Math.cos(elevation);
  let top = -Infinity;
  let bottom = -Infinity;
  let side = 0;
  for (const [y, r] of outline) {
    top = Math.max(top, (s + c / v) * y + Math.abs(c - s / v) * r);
    bottom = Math.max(bottom, (s - c / v) * y + Math.abs(c + s / v) * r);
    side = Math.max(side, s * y + Math.hypot(c, 1 / h) * r);
  }
  const height = (top - bottom) * v / (2 * c);
  return { height, distance: Math.max((top + bottom) / 2, side) - s * height };
}

export function positionCamera(camera, profile, aspect, yaw, elevation) {
  const { height, distance } = fitProfile(profile.outline, aspect, elevation, camera.fov);
  const { x, y, z } = profile.origin;
  const horizontal = distance * Math.cos(elevation);
  camera.position.set(x + horizontal * Math.sin(yaw), y + height + distance * Math.sin(elevation),
    z + horizontal * Math.cos(yaw));
  if (camera.aspect !== aspect || camera.far !== distance * 8) {
    camera.aspect = aspect;
    camera.near = Math.max(distance / 200, .00001);
    camera.far = distance * 8;
    camera.updateProjectionMatrix();
  }
  camera.lookAt(x, y + height, z);
}
