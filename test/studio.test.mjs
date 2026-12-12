import { readFileSync } from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';

const html = readFileSync('index.html', 'utf8');
const assets = './src/studio/';

test('the project board, stylesheet, local type and licences ship together', () => {
  assert.ok(html.includes('href="https://loopfunder.com/help-build/animated-shader"'));
  assert.ok(html.includes('href="' + assets + 'theme.css"'));
  const css = readFileSync(assets + 'theme.css', 'utf8');
  assert.doesNotMatch(css, /@import|url\(\s*['"]?https?:/i);
  const notices = readFileSync(assets + 'FONTS.txt', 'utf8');
  for (const file of ['fraunces.woff2', 'outfit.woff2', 'plex-mono-500.woff2']) {
    assert.ok(css.includes('url(./' + file + ')'));
    assert.equal(readFileSync(assets + file).toString('ascii', 0, 4), 'wOF2');
    assert.ok(notices.includes(file));
  }
  for (const family of ['fraunces', 'outfit', 'ibmplexmono']) {
    assert.match(readFileSync(assets + family + '-OFL.txt', 'utf8'), /SIL OPEN FONT LICENSE/i);
  }
  if ((html + css).includes('cover.webp')) {
    assert.equal(readFileSync(assets + 'cover.webp').toString('ascii', 8, 12), 'WEBP');
  }
});

test('the scene retains its credits and a working path to the project', () => {
  assert.ok(html.includes('class="lf-credit"'));
  assert.ok(html.includes('/docs/SCENE.md'));
  assert.match(readFileSync('docs/SCENE.md', 'utf8'), /credit/i);
  for (const link of html.matchAll(/<a\s+[^>]*href="#([^"]+)"/g)) {
    assert.ok(html.includes('id="' + link[1] + '"'), link[1]);
  }
});
