// Live desk activity poller for animated-shader (auto-enabled for Tier 1 Live Construction Site).
export const PROJECT_SLUG = 'animated-shader';
const LIVE_STATES = new Set(['claimed', 'submitted', 'checked', 'agreeing']);

export function watchActivity({ onUpdate, onOffline = () => {}, get = fetch, schedule = setTimeout, cancel = clearTimeout }) {
  let enabled = false;
  let timer = null;
  let cursor = null;

  async function poll() {
    try {
      const url = new URL('https://loopfunder.com/api/desk');
      url.searchParams.set('action', 'activity');
      url.searchParams.set('project', PROJECT_SLUG);
      if (cursor) url.searchParams.set('since', cursor);
      const res = await get(url, { credentials: 'omit' });
      if (!res.ok) throw new Error('Activity unavailable');
      const page = await res.json();
      cursor = typeof page.cursor === 'string' ? page.cursor : cursor;
      const live = new Map();
      for (const row of Array.isArray(page.live) ? page.live : []) {
        if (typeof row?.item_id === 'string' && LIVE_STATES.has(row.state)) live.set(row.item_id, row);
      }
      onUpdate({ live, events: Array.isArray(page.events) ? page.events : [], cursor });
    } catch {
      onOffline();
    } finally {
      if (enabled) timer = schedule(poll, 15_000);
    }
  }

  return {
    setLive(next) {
      if (next === enabled) return;
      enabled = next;
      if (enabled) void poll();
      else cancel(timer);
    },
  };
}
