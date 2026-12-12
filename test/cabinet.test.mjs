import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { connectFilm } from '../src/film.js';

function fixture() {
  const page = new EventTarget();
  page.visibilityState = 'visible';
  const film = new EventTarget();
  film.paused = true;
  film.play = () => { film.paused = false; film.dispatchEvent(new Event('play')); };
  film.pause = () => { film.paused = true; film.dispatchEvent(new Event('pause')); };
  const events = [];
  return { page, film, events, start: () => connectFilm(page, film, suspend => events.push(suspend)) };
}

test('playing the film suspends the gallery until the visitor returns to a model', () => {
  const { film, events, start } = fixture();
  const inspect = start();
  assert.equal(events.at(-1), false);
  film.play();
  assert.equal(events.at(-1), true);
  inspect();
  assert.ok(film.paused);
  assert.equal(events.at(-1), false);
});

test('tab changes and a failed video cannot restart media in the background', () => {
  const { page, film, events, start } = fixture();
  film.play();
  start();
  assert.equal(events.at(-1), true);
  page.visibilityState = 'hidden';
  page.dispatchEvent(new Event('visibilitychange'));
  assert.ok(film.paused);
  assert.equal(events.at(-1), true);
  page.visibilityState = 'visible';
  page.dispatchEvent(new Event('visibilitychange'));
  assert.ok(film.paused);
  assert.equal(events.at(-1), false);
  film.play();
  film.dispatchEvent(new Event('error'));
  assert.equal(events.at(-1), false);
  assert.ok(film.paused);
});

test('the silent performance waits for a user action and has a description', () => {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  const tag = html.match(/<video\b[^>]+>/)?.[0];
  assert.ok(tag);
  for (const attribute of ['controls', 'playsinline', 'preload="none"', 'poster="./shots/world.jpg"', 'aria-describedby="film-note"']) {
    assert.ok(tag.includes(attribute));
  }
  assert.doesNotMatch(tag, /autoplay/);
  assert.match(html, /id="film-note"/);
});
