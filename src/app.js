// Gallery for Animated Shader Lab: each built piece runs live in its card (live-pieces.js), with
// its still picture as the fallback, plus the live desk activity strip.
import { watchActivity } from './activity.js';
import { startLivePieces } from './live-pieces.js';

const statusEl = document.getElementById('live-status');
const liveListEl = document.getElementById('live-constructions');
const summaryEl = document.getElementById('catalog-summary');
const galleryEl = document.getElementById('gallery');

const FEATURE_LABELS = [
  ['animations_count', 'animations'],
  ['skins_count', 'skins'],
  ['cameras_count', 'cameras'],
  ['lights_count', 'lights'],
];

const EXT_BADGE_MAP = {
  KHR_materials_transmission: 'transmission',
  KHR_materials_sheen: 'sheen',
  KHR_materials_volume: 'volume',
  KHR_materials_ior: 'ior',
  KHR_materials_clearcoat: 'clearcoat',
  KHR_materials_emissive_strength: 'emissive',
  KHR_materials_iridescence: 'iridescence',
  KHR_lights_punctual: 'punctual-lights',
};

function makeBadge(label) {
  const span = document.createElement('span');
  span.className = 'badge';
  span.textContent = label;
  return span;
}

function makeDownloadLink(label, href) {
  const a = document.createElement('a');
  a.href = href;
  a.textContent = label;
  return a;
}

// Move the actual card into a native dialog. Its mixer, yaw and paused frame
// survive inspection, and the gallery retains its layout and reading position.
function enableInspection(cards, live) {
  const dialog = document.createElement('dialog');
  dialog.className = 'inspection';
  dialog.id = 'inspection';
  const spacer = document.createElement('div');
  const byId = new Map(cards.map((row) => [row.piece.id, row]));
  let current = null;
  let previousHash = '';
  document.body.appendChild(dialog);

  function close(updateHash = true) {
    if (!current) return;
    const { card, inspect, piece } = current;
    current = null;
    dialog.close();
    spacer.replaceWith(card);
    inspect.textContent = 'Inspect';
    inspect.setAttribute('aria-label', 'Inspect ' + piece.title);
    live.inspect(null);
    inspect.focus({ preventScroll: true });
    if (updateHash && location.hash === '#' + piece.id) {
      history.replaceState(history.state, '', location.pathname + location.search + previousHash);
    }
  }

  function open(row, updateHash = true) {
    if (current === row) return;
    close(false);
    current = row;
    const { card, inspect, piece } = row;
    previousHash = byId.has(location.hash.slice(1)) ? '' : location.hash;
    spacer.style.height = card.getBoundingClientRect().height + 'px';
    card.replaceWith(spacer);
    dialog.appendChild(card);
    dialog.setAttribute('aria-labelledby', piece.id + '-title');
    inspect.textContent = 'Close';
    inspect.setAttribute('aria-label', 'Close inspection');
    dialog.showModal();
    dialog.scrollTop = 0;
    live.inspect(piece.id);
    if (updateHash) history.replaceState(history.state, '', '#' + piece.id);
  }

  for (const row of cards) {
    row.inspect.addEventListener('click', () => current === row ? close() : open(row));
  }
  dialog.addEventListener('cancel', (event) => { event.preventDefault(); close(); });
  dialog.addEventListener('click', (event) => { if (event.target === dialog) close(); });
  function fromHash() {
    const row = byId.get(location.hash.slice(1));
    if (row) open(row, false);
    else close(false);
  }
  window.addEventListener('hashchange', fromHash);
  fromHash();
}

function renderCatalog(catalog) {
  if (!galleryEl) return;
  const pieces = Array.isArray(catalog?.pieces) ? catalog.pieces : [];
  if (summaryEl) {
    const total = catalog?.counts?.slots ?? pieces.length;
    const exts = Array.isArray(catalog?.extensions_used) ? catalog.extensions_used.length : 0;
    summaryEl.textContent = `${pieces.length} of ${total} slots built · ${exts} glTF extensions active`;
  }
  galleryEl.replaceChildren();
  const liveCards = [];
  for (const piece of pieces) {
    if (typeof piece?.id !== 'string' || !/^a\d{3}$/.test(piece.id)) continue;
    const card = document.createElement('article');
    card.className = 'card';

    const thumbPath = piece.thumbnail?.path || `./shots/parts/${piece.id}.jpg`;
    const usdzPath = piece.files?.usdz?.path || null;
    const thumbWrap = document.createElement('div');
    thumbWrap.className = 'thumb-wrap';

    const img = document.createElement('img');
    img.src = thumbPath;
    img.alt = `${piece.title} (${piece.id})`;
    img.loading = 'lazy';
    thumbWrap.appendChild(img);

    if (usdzPath) {
      const pill = document.createElement('a');
      pill.className = 'ar-pill';
      pill.setAttribute('rel', 'ar');
      pill.href = usdzPath;
      pill.textContent = 'AR USDZ';
      thumbWrap.appendChild(pill);
    }
    card.appendChild(thumbWrap);
    const inspect = document.createElement('button');
    inspect.className = 'inspect-toggle';
    inspect.type = 'button';
    inspect.textContent = 'Inspect';
    inspect.setAttribute('aria-label', 'Inspect ' + piece.title);
    inspect.setAttribute('aria-haspopup', 'dialog');
    inspect.setAttribute('aria-controls', 'inspection');
    thumbWrap.appendChild(inspect);

    const body = document.createElement('div');
    body.className = 'card-body';

    const title = document.createElement('h2');
    title.className = 'card-title';
    title.id = piece.id + '-title';
    title.textContent = `${piece.id.toUpperCase()} · ${piece.title}`;
    body.appendChild(title);

    const meta = document.createElement('div');
    meta.className = 'card-meta';
    const sizeText = Array.isArray(piece.size_m) ? `${piece.size_m.join(' × ')}\u00a0m` : '';
    if (piece.maker) {
      const maker = String(piece.maker);
      const by = maker.startsWith('@')
        ? 'https://github.com/' + encodeURIComponent(maker.slice(1))
        : 'https://loopfunder.com/help-build/animated-shader/by/' + encodeURIComponent(maker);
      meta.append(makeDownloadLink(maker, by));
    }
    const dimensions = document.createElement('span');
    const timing = makeBadge('');
    timing.hidden = true;
    function showTriangles(count, seconds) {
      if (seconds > 0) {
        timing.textContent = Number(seconds.toFixed(2)) + ' s loop';
        timing.hidden = false;
      }
      const tris = Number.isFinite(count) ? count.toLocaleString('en-US') + ' tris' : '';
      const detail = [tris, sizeText].filter(Boolean).join(' · ');
      dimensions.textContent = (piece.maker && detail ? ' · ' : '') + detail;
    }
    showTriangles(piece.triangles);
    meta.appendChild(dimensions);
    body.appendChild(meta);

    if (piece.note) {
      const note = document.createElement('p');
      note.className = 'card-note';
      note.textContent = piece.note;
      body.appendChild(note);
    }

    const badges = document.createElement('div');
    badges.className = 'badges';
    if (piece.features?.animations_count) badges.appendChild(timing);
    const feats = piece.features || {};
    for (const [key, label] of FEATURE_LABELS) {
      const count = Number(feats[key]);
      if (count > 0) badges.appendChild(makeBadge(count + ' ' + (count === 1 ? label.slice(0, -1) : label)));
    }
    for (const ext of Array.isArray(piece.extensions_used) ? piece.extensions_used : []) {
      const shortName = EXT_BADGE_MAP[ext];
      if (shortName && shortName !== 'punctual-lights') badges.appendChild(makeBadge(shortName));
    }
    if (badges.childElementCount > 0) body.appendChild(badges);

    const downloads = document.createElement('div');
    downloads.className = 'downloads';
    if (piece.files?.glb?.path) downloads.appendChild(makeDownloadLink('.glb', piece.files.glb.path));
    if (piece.files?.usdz?.path) {
      const arLink = makeDownloadLink('.usdz (AR)', piece.files.usdz.path);
      arLink.setAttribute('rel', 'ar');
      downloads.appendChild(arLink);
    }
    if (piece.files?.gltf?.path) downloads.appendChild(makeDownloadLink('.gltf', piece.files.gltf.path));
    if (piece.companion_files?.['build.py']?.path) {
      downloads.appendChild(makeDownloadLink('build.py', piece.companion_files['build.py'].path));
    }
    const hint = document.createElement('p');
    hint.className = 'controls-hint';
    hint.textContent = 'Drag to turn and tilt. Arrow keys rotate the view. Home resets the angle.';
    body.append(hint, downloads);
    liveCards.push({ piece, card, inspect, wrap: thumbWrap, title: title.textContent, showTriangles, hint });

    card.appendChild(body);
    galleryEl.appendChild(card);
  }
  const live = startLivePieces(liveCards);
  enableInspection(liveCards, live);
}

async function loadCatalog() {
  try {
    const res = await fetch('./catalog.json', { cache: 'no-store' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const catalog = await res.json();
    renderCatalog(catalog);
  } catch {
    if (summaryEl) summaryEl.textContent = 'Catalog preview unavailable locally';
  }
}

void loadCatalog();

const activity = watchActivity({
  onUpdate({ live }) {
    if (statusEl) {
      statusEl.textContent = live.size > 0
        ? `Live · ${live.size} active construction${live.size === 1 ? '' : 's'} now`
        : 'Live · connected to desk';
    }
    if (liveListEl) {
      liveListEl.replaceChildren();
      for (const [id, row] of live.entries()) {
        const li = document.createElement('li');
        li.textContent = `${id.toUpperCase()} — ${row.state}${row.handle ? ' by ' + row.handle : ''}`;
        liveListEl.appendChild(li);
      }
    }
  },
  onOffline() {
    if (statusEl) statusEl.textContent = 'Live feed unavailable offline';
  },
});
activity.setLive(true);
