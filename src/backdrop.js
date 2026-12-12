import * as THREE from '../vendor/three.mjs';

export function backdrop(tint) {
  const centre = new THREE.Color(0x263c53).lerp(tint, 0.13);
  const edge = new THREE.Color(0x060e19).lerp(tint, 0.008);
  return [centre.getStyle(), edge.getStyle()];
}

// An unlit seamless sweep stays behind the subject through camera changes.
export function softbox(tint, plain = false) {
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
  if (!plain) {
    // Keep the centre clear for the silhouette and the moving fingers.
    const pigment = tint.clone().lerp(new THREE.Color(0xefffff), 0.35).getStyle();
    ctx.globalCompositeOperation = 'screen';
    for (const [x, y, c] of [
      [54, 120, pigment],
      [444, 367, '#e89850'],
    ]) {
      const light = ctx.createRadialGradient(x, y, 0, x, y, 240);
      light.addColorStop(0, c);
      light.addColorStop(1, 'transparent');
      ctx.globalAlpha = 0.29;
      ctx.fillStyle = light;
      ctx.fillRect(0, 0, 512, 512);
    }
    for (let i = 0; i < 24; i++) {
      const inset = 2.3 * i;
      ctx.globalAlpha = 0.04 + 0.08 * (1 - i / 24);
      ctx.beginPath();
      ctx.ellipse(256, 260, 255 - inset, 308 - inset, -0.29, 0, Math.PI * 2);
      ctx.lineWidth = i % 6 === 0 ? 1.35 : 0.55;
      ctx.strokeStyle = i % 6 === 0 ? '#fbd4a1' : pigment;
      ctx.stroke();
    }
    ctx.globalAlpha = 0.065;
    for (let i = 0; i < 85; i++) {
      const x = (i * 109) % 512,
        y = (i * i * 19) % 511;
      if (Math.abs(x - 256) < 134) continue;
      ctx.fillStyle = i % 4 ? pigment : '#ffc988';
      ctx.beginPath();
      ctx.arc(x, y, 0.4 + (i % 5) * 0.29, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  return map;
}

// A turned, chamfered display base. The anchor is its top surface.
export function lightStage(radius, tint) {
  const group = new THREE.Group();
  const slate = new THREE.MeshStandardMaterial({ color: 0x152632, metalness: 0.58, roughness: 0.33 });
  const metal = new THREE.MeshStandardMaterial({ color: 0xb79264, metalness: 0.77, roughness: 0.24 });
  const accent = new THREE.MeshBasicMaterial({ color: tint, toneMapped: false });
  for (const [rt, rb, y, h, mat] of [
    [0.935, 0.965, -0.0275, 0.055, slate],
    [0.965, 0.972, -0.06, 0.012, metal],
    [0.952, 0.95, -0.088, 0.045, accent],
    [1, 1.025, -0.144, 0.068, slate],
    [1.025, 1.025, -0.184, 0.012, metal],
  ]) {
    const drum = new THREE.Mesh(new THREE.CylinderGeometry(rt, rb, h, 64), mat);
    drum.position.y = y;
    drum.receiveShadow = true;
    group.add(drum);
  }
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.862, 0.874, 64), metal);
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = .0003;
  group.add(ring);
  const studs = new THREE.InstancedMesh(new THREE.BoxGeometry(), accent, 72);
  const marker = new THREE.Object3D();
  for (let i = 0; i < 72; i++) {
    const a = (i * Math.PI) / 36;
    marker.position.set(0.903 * Math.sin(a), 0, 0.903 * Math.cos(a));
    marker.scale.set(i % 6 === 0 ? 0.012 : 0.005, 0.002, i % 6 === 0 ? 0.047 : 0.018);
    marker.rotation.y = a;
    marker.updateMatrix();
    studs.setMatrixAt(i, marker.matrix);
  }
  group.add(studs);
  group.scale.setScalar(radius);
  return group;
}
