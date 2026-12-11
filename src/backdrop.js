import * as THREE from '../vendor/three.mjs';

export function backdrop(tint) {
  const centre = new THREE.Color(0x263c53).lerp(tint, 0.13);
  const edge = new THREE.Color(0x060e19).lerp(tint, 0.008);
  return [centre.getStyle(), edge.getStyle()];
}

// An unlit seamless sweep stays behind the subject through camera changes.
export function softbox(tint) {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext('2d');
  const wash = ctx.createRadialGradient(235, 218, 8, 256, 249, 325);
  const [centre, edge] = backdrop(tint);
  wash.addColorStop(0, centre);
  wash.addColorStop(1, edge);
  ctx.fillStyle = wash;
  ctx.fillRect(0, 0, 512, 512);
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  return map;
}
