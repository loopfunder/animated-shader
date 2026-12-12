// Pure rules for the live pieces on the Animated Shader Lab page (no DOM, no WebGL here, so the
// rules are tested in Node). live-pieces.js does the drawing and follows these rules.

export const MAX_PIXEL_RATIO = 2;
// Same cap as each desk item's spec.limits.max_bytes: a bigger file is not a valid piece.
export const MAX_PIECE_BYTES = 8 * 1024 * 1024;
export const MAX_STEP_SECONDS = 0.1;

export function cappedPixelRatio(dpr) {
  const n = Number(dpr);
  if (!Number.isFinite(n) || n <= 0) return 1;
  return Math.min(n, MAX_PIXEL_RATIO);
}

export function drawingSize(cssWidth, cssHeight, dpr) {
  const ratio = cappedPixelRatio(dpr);
  return {
    width: Math.max(1, Math.round(cssWidth * ratio)),
    height: Math.max(1, Math.round(cssHeight * ratio)),
    ratio,
  };
}

// 'playing': drawn live while in view. 'paused': frozen frame or the initial still picture.
// 'still': no WebGL, picture only. 'failed': could not run (shader or load error), picture only.
export function initialMode({ webgl, reducedMotion }) {
  if (!webgl) return 'still';
  return reducedMotion ? 'paused' : 'playing';
}

export function stepSeconds(lastMs, nowMs) {
  if (lastMs === null || lastMs === undefined) return 0;
  const dt = (nowMs - lastMs) / 1000;
  if (!(dt > 0)) return 0;
  return Math.min(dt, MAX_STEP_SECONDS);
}

// A built piece carries everything inside its own file. Images and buffers must be base64 data
// URIs of a raster image or binary buffer; anything else (a web address, a relative path, SVG,
// HTML, script) is refused before the loader can fetch or decode it.
const ALLOWED_DATA_URI_RE = /^data:(?:application\/octet-stream|application\/gltf-buffer|image\/png|image\/jpeg|image\/webp);base64,[A-Za-z0-9+/]*={0,2}$/;
export function allowedResourceUri(uri) {
  return typeof uri === 'string' && uri.length > 0 && ALLOWED_DATA_URI_RE.test(uri);
}

export class LiveSet {
  constructor() {
    this.pieces = new Map();
    this.hidden = false;
    this.soloId = null;
  }

  add(id, mode) {
    this.pieces.set(id, { mode, inView: false });
  }

  has(id) {
    return this.pieces.has(id);
  }

  mode(id) {
    return this.pieces.get(id)?.mode ?? null;
  }

  setInView(id, inView) {
    const p = this.pieces.get(id);
    if (p) p.inView = Boolean(inView);
  }

  setSolo(id) {
    this.soloId = this.has(id) ? id : null;
  }

  setHidden(hidden) {
    this.hidden = Boolean(hidden);
  }

  toggle(id) {
    const p = this.pieces.get(id);
    if (!p) return;
    if (p.mode === 'playing') p.mode = 'paused';
    else if (p.mode === 'paused') p.mode = 'playing';
  }

  fail(id) {
    const p = this.pieces.get(id);
    if (p) p.mode = 'failed';
  }

  failAll() {
    for (const p of this.pieces.values()) p.mode = 'failed';
  }

  shouldDraw(id) {
    return !this.hidden && this.shouldLoad(id);
  }

  shouldLoad(id) {
    const p = this.pieces.get(id);
    return Boolean(p && p.inView && p.mode === 'playing' && (!this.soloId || this.soloId === id));
  }

  drawList() {
    return [...this.pieces.keys()].filter((id) => this.shouldDraw(id));
  }

  needsLoop() {
    return this.drawList().length > 0;
  }

  buttonLabel(id) {
    const m = this.mode(id);
    if (m === 'playing') return 'Pause';
    if (m === 'paused') return 'Play';
    return null;
  }
}

// The file the live view fetches: the piece's .glb (smaller) or .gltf, only from its own slot
// folder on this site. Anything else in the catalogue is ignored.
const SLOT_ID_RE = /^a\d{3}$/;
export function piecePath(piece) {
  const id = piece?.id;
  if (typeof id !== 'string' || !SLOT_ID_RE.test(id)) return null;
  for (const fmt of ['glb', 'gltf']) {
    const p = piece.files?.[fmt]?.path;
    if (p === `parts/${id}/part.${fmt}`) return p;
  }
  return `parts/${id}/part.gltf`;
}
