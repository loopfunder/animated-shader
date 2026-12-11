// Runs each built piece live in its gallery card.
//
// - One shared WebGL renderer (off the page) draws each piece in view and copies the frame into
//   that card's own 2D canvas, so twenty cards never need twenty WebGL contexts.
// - Only cards in view are drawn; drawing stops off-screen and while the tab is hidden.
// - Pixel ratio is capped at 2 (live-core.js).
// - Visitors who ask for reduced motion see the still picture with a Play button.
// - Without WebGL, or when a piece fails to load or a shader fails to compile, the card keeps
//   showing its still picture.
// - A piece's file is parsed by Three.js's glTF loader as data. Only Three.js's own built-in
//   material shaders are compiled; nothing from a piece is put into the page as HTML or run as
//   script, and the loader may not fetch anything outside the piece's own file.
import { lightStage, softbox } from './backdrop.js';
import * as THREE from '../vendor/three.mjs';
import {
  LiveSet,
  MAX_PIECE_BYTES,
  allowedResourceUri,
  drawingSize,
  initialMode,
  piecePath,
  stepSeconds,
} from './live-core.js';

const GLB_MAGIC = 0x46546c67;
const FETCH_TIMEOUT_MS = 20_000;
const LAMP_SCALE = 0.01;

function webglAvailable() {
  try {
    const c = document.createElement('canvas');
    return Boolean(c.getContext('webgl2'));
  } catch {
    return false;
  }
}

function gltfJsonOf(buffer) {
  const view = new DataView(buffer);
  if (buffer.byteLength >= 20 && view.getUint32(0, true) === GLB_MAGIC) {
    const jsonLength = view.getUint32(12, true);
    if (20 + jsonLength > buffer.byteLength) throw new Error('bad GLB');
    return JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 20, jsonLength)));
  }
  return JSON.parse(new TextDecoder().decode(buffer));
}

// Every image and buffer must live inside the file itself (see allowedResourceUri).
function checkSelfContained(json) {
  for (const list of [json.buffers, json.images]) {
    for (const entry of Array.isArray(list) ? list : []) {
      if (entry && entry.uri !== undefined && !allowedResourceUri(entry.uri)) {
        throw new Error('piece refers to a resource outside its file');
      }
    }
  }
}

async function fetchPiece(path) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), FETCH_TIMEOUT_MS);
  try {
    const res = await fetch(path, { signal: ctrl.signal, credentials: 'same-origin' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const declared = Number(res.headers.get('content-length'));
    if (Number.isFinite(declared) && declared > MAX_PIECE_BYTES) throw new Error('piece too large');
    const buffer = await res.arrayBuffer();
    if (buffer.byteLength > MAX_PIECE_BYTES) throw new Error('piece too large');
    return buffer;
  } finally {
    clearTimeout(timer);
  }
}

// A neutral studio light the PBR materials can reflect, built from plain shapes.
function studioEnvironment(renderer) {
  const env = new THREE.Scene();
  const room = new THREE.Mesh(
    new THREE.BoxGeometry(10, 10, 10),
    new THREE.MeshStandardMaterial({ color: 0x3a3f4a, side: THREE.BackSide }),
  );
  env.add(room);
  const glow = (w, h, d, x, y, z, color) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), new THREE.MeshBasicMaterial({ color }));
    m.position.set(x, y, z);
    env.add(m);
  };
  glow(4, 0.2, 4, 0, 4.8, 0, 0xffffff);
  glow(0.2, 3, 3, -4.8, 1, 0, 0xffe2c0);
  glow(0.2, 2, 3, 4.8, 0.5, 1, 0xc0d8ff);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const texture = pmrem.fromScene(env, 0.04).texture;
  pmrem.dispose();
  return texture;
}

function frameCamera(root, aspect) {
  const box = new THREE.Box3().setFromObject(root);
  const camera = new THREE.PerspectiveCamera(35, aspect, 0.01, 1000);
  if (box.isEmpty()) {
    camera.position.set(0, 1, 4);
    camera.lookAt(0, 0, 0);
    return camera;
  }
  const center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const radius = Math.max(size.length() / 2, 0.01);
  const fov = THREE.MathUtils.degToRad(camera.fov);
  const fit = Math.max(1, 1 / Math.max(aspect, 0.01));
  const dist = (radius / Math.sin(fov / 2)) * 1.05 * fit;
  const dir = new THREE.Vector3(0.53, 0.27, 1).normalize();
  camera.position.copy(center).addScaledVector(dir, dist);
  camera.near = Math.max(dist / 200, 0.001);
  camera.far = dist * 20;
  camera.updateProjectionMatrix();
  camera.lookAt(center);
  return camera;
}

export function startLivePieces(cards, { onStatus } = {}) {
  const reducedQuery = window.matchMedia?.('(prefers-reduced-motion: reduce)');
  const set = new LiveSet();
  const views = new Map();
  let renderer = null;
  let environment = null;
  let currentId = null;
  let rafId = 0;

  const hasWebgl = webglAvailable();
  if (hasWebgl) {
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true, powerPreference: 'low-power' });
      renderer.setPixelRatio(1); // drawingSize() already applies the capped ratio
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 0.9;
      renderer.debug.checkShaderErrors = true;
      renderer.debug.onShaderError = () => {
        if (currentId) failPiece(currentId, 'shader');
      };
      renderer.domElement.addEventListener('webglcontextlost', (e) => {
        e.preventDefault();
        for (const id of views.keys()) failPiece(id, 'context');
      });
      environment = studioEnvironment(renderer);
    } catch {
      renderer = null;
    }
  }
  const webgl = Boolean(renderer);
  const reduced = Boolean(reducedQuery?.matches);

  function syncButton(id) {
    const view = views.get(id);
    if (!view) return;
    const label = set.buttonLabel(id);
    if (!label) {
      view.button.hidden = true;
      return;
    }
    view.button.hidden = false;
    view.button.textContent = label;
    view.button.setAttribute('aria-pressed', label === 'Pause' ? 'true' : 'false');
    view.button.setAttribute('aria-label', `${label} ${view.title}`);
  }

  function showStill(id) {
    const view = views.get(id);
    if (!view) return;
    view.canvas.hidden = true;
  }

  function failPiece(id, why) {
    if (set.mode(id) === 'failed') return;
    set.fail(id);
    const view = views.get(id);
    if (view) {
      showStill(id);
      view.note.hidden = false;
      view.note.textContent = why === 'context'
        ? 'Showing a still picture: live drawing stopped in this browser.'
        : 'Showing a still picture: this piece could not run live in this browser.';
      if (view.scene) {
        view.scene.traverse((o) => {
          o.geometry?.dispose?.();
          for (const m of [].concat(o.material || [])) m.dispose?.();
        });
        view.scene.background?.dispose?.();
        view.scene = null;
      }
    }
    syncButton(id);
    schedule();
  }

  async function load(id) {
    const view = views.get(id);
    if (!view || view.loading || view.scene) return;
    view.loading = true;
    try {
      const path = piecePath(view.piece);
      if (!path) throw new Error('no piece file');
      const buffer = await fetchPiece(path);
      checkSelfContained(gltfJsonOf(buffer));
      const loader = new THREE.GLTFLoader();
      const gltf = await loader.parseAsync(buffer, '');
      if (set.mode(id) === 'failed') return;
      // Blender writes lamp power as very large glTF intensities; at these small sizes they wash
      // the piece out, so lamps are scaled down to read like the piece's rendered still.
      gltf.scene.traverse((o) => {
        if (o.isLight) o.intensity *= LAMP_SCALE;
      });
      const scene = new THREE.Scene();
      scene.environment = environment;
      const hue = (Number(id.slice(1)) * .618) % 1;
      const tint=new THREE.Color().setHSL(hue,.72,.59);
      scene.background = softbox(tint);
      const bounds=new THREE.Box3().setFromObject(gltf.scene);
      if (bounds.isEmpty()) throw new Error('empty view');
      const size=bounds.getSize(new THREE.Vector3());
      const pivot=bounds.getCenter(new THREE.Vector3());
      view.pivot=pivot;
      const radius=Math.max(size.x*.68,size.y*.39,size.z*.68,.001);
      const stage=lightStage(radius,tint);
      stage.position.set(pivot.x,bounds.min.y-.001*radius,pivot.z);
      const bounce=new THREE.DirectionalLight(tint,2.6);
      bounce.position.set(2,1,-1);
      const key=new THREE.DirectionalLight(0xfff2d6,1.46);
      key.position.set(-3,4,2);
      const rim = new THREE.DirectionalLight(0xffe4c5, 1.5);
      rim.position.set(-1, 2, -2);
      scene.add(gltf.scene, rim,stage,bounce,key);
      scene.add(new THREE.HemisphereLight(0xffffff, 0x30343c, 0.6));
      const mixer = new THREE.AnimationMixer(gltf.scene);
      for (const clip of gltf.animations || []) mixer.clipAction(clip).play();
      view.scene = scene;
      view.mixer = mixer;
      view.camera = frameCamera(gltf.scene, view.aspect || 4 / 3);
      view.home=view.camera.position.clone();
      currentId = id;
      renderer.compile(scene, view.camera);
      currentId = null;
    } catch {
      currentId = null;
      failPiece(id, 'load');
    } finally {
      view.loading = false;
      schedule();
    }
  }

  function drawOne(id, now) {
    const view = views.get(id);
    if (!view.scene) {
      if (set.shouldLoad(id)) load(id);
      return;
    }
    const rect = view.canvas.parentElement.getBoundingClientRect();
    const size = drawingSize(rect.width, rect.height, window.devicePixelRatio);
    if (view.canvas.width !== size.width || view.canvas.height !== size.height) {
      view.canvas.width = size.width;
      view.canvas.height = size.height;
    }
    const aspect = size.width / size.height;
    if (Math.abs(aspect - (view.aspect || 0)) > 1e-3) {
      view.aspect = aspect;
      view.camera = frameCamera(view.scene.children[0], aspect);
      view.home=view.camera.position.clone();
    }
    const dt=stepSeconds(view.lastMs, now);
    view.mixer.update(dt);
    view.orbit+=(view.yaw-view.orbit)*(1-Math.exp(-dt*12));
    view.camera.position.copy(view.home).sub(view.pivot)
      .applyAxisAngle(view.up,view.orbit).add(view.pivot);
    view.camera.lookAt(view.pivot);
    view.lastMs = now;
    const canvas = renderer.domElement;
    if (canvas.width !== size.width || canvas.height !== size.height) renderer.setSize(size.width, size.height, false);
    currentId = id;
    try {
      renderer.render(view.scene, view.camera);
    } catch {
      currentId = null;
      failPiece(id, 'shader');
      return;
    }
    currentId = null;
    if (set.mode(id) !== 'playing') return; // a shader error during this frame
    const ctx = view.ctx;
    ctx.clearRect(0, 0, size.width, size.height);
    ctx.drawImage(canvas, 0, 0, size.width, size.height, 0, 0, size.width, size.height);
    view.canvas.hidden = false;
  }

  function frame(now) {
    rafId = 0;
    for (const id of set.drawList()) drawOne(id, now);
    schedule();
  }

  function schedule() {
    if (!webgl) return;
    // Pieces that stopped drawing forget their last time, so they resume without a jump.
    for (const [id, view] of views) if (!set.shouldDraw(id)) view.lastMs = null;
    if (set.needsLoop() && !rafId) rafId = requestAnimationFrame(frame);
    else if (!set.needsLoop() && rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
  }

  const observer = webgl && 'IntersectionObserver' in window
    ? new IntersectionObserver((entries) => {
      for (const entry of entries) set.setInView(entry.target.dataset.pieceId, entry.isIntersecting);
      schedule();
    }, { rootMargin: '80px 0px' })
    : null;

  for (const { piece, wrap, title } of cards) {
    const id = piece.id;
    const canvas = document.createElement('canvas');
    canvas.className = 'live-canvas';
    canvas.hidden = true;
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', `${title}, running live`);
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'live-toggle';
    button.hidden = true;
    const note = document.createElement('p');
    note.className = 'live-note';
    note.hidden = true;
    wrap.append(canvas, button, note);
    wrap.dataset.pieceId = id;

    const view = { piece, title, canvas, button, note, ctx: canvas.getContext('2d'), scene: null, mixer: null, camera: null, aspect: 0, lastMs: null, loading: false };
    Object.assign(view,{yaw:0,orbit:0,up:new THREE.Vector3(0,1,0)});
    let start=null;
    canvas.tabIndex=0;
    canvas.style.touchAction='pan-y';
    canvas.style.cursor='grab';
    canvas.title='Drag to rotate · Arrow keys to turn · Home to reset';
    canvas.setAttribute('aria-label', title+', drag or use Left and Right to rotate while playing');
    canvas.addEventListener('pointerdown',event=>{
      if(!event.isPrimary || event.button!==0) return;
      start={x:event.clientX,yaw:view.yaw};
      canvas.setPointerCapture(event.pointerId);
      canvas.style.cursor='grabbing';
    });
    canvas.addEventListener('pointermove',event=>{
      if(start && event.isPrimary) view.yaw=start.yaw+(event.clientX-start.x)*.012;
    });
    canvas.addEventListener('lostpointercapture',()=>{start=null; canvas.style.cursor='grab';});
    canvas.addEventListener('keydown',event=>{
      if(event.key==='Home') view.yaw=0;
      else if(event.key==='ArrowLeft'||event.key==='ArrowRight') view.yaw+=event.key==='ArrowLeft'?-.26:.26;
      else return;
      event.preventDefault();
    });
    views.set(id, view);
    set.add(id, initialMode({ webgl: webgl && Boolean(observer) && Boolean(view.ctx), reducedMotion: reduced }));
    button.addEventListener('click', () => {
      set.toggle(id);
      if (set.mode(id) === 'paused') showStill(id);
      syncButton(id);
      schedule();
    });
    syncButton(id);
    if (observer) observer.observe(wrap);
  }

  document.addEventListener('visibilitychange', () => {
    set.setHidden(document.visibilityState === 'hidden');
    schedule();
  });
  set.setHidden(document.visibilityState === 'hidden');

  reducedQuery?.addEventListener?.('change', (e) => {
    if (!e.matches) return;
    // The visitor now asks for reduced motion: stop everything that is playing.
    for (const id of views.keys()) {
      if (set.mode(id) === 'playing') {
        set.toggle(id);
        showStill(id);
        syncButton(id);
      }
    }
    schedule();
  });

  onStatus?.(webgl ? (reduced ? 'reduced' : 'live') : 'still');
  return { set };
}
