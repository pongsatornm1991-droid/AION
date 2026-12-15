// Run with:  node test/sanitizeStrokes.test.mjs   (node >= 22.18 strips TypeScript types natively)
import assert from 'node:assert/strict';
import {sanitizePainting, parseAbsPath, buildPath, LIMITS} from '../src/sanitizeStrokes.ts';

let n = 0;
const t = (name, fn) => {
  fn();
  n++;
  console.log('ok -', name);
};
const S = (over = {}) => ({d: 'M 10 10 L 200 300', w: 10, tone: 0.2, wash: false, red: false, t: 0, dur: 0.2, ...over});

t('accepts M L C Q Z and rebuilds the path', () => {
  const r = sanitizePainting({strokes: [S({d: 'M0,0 C 10 20 30 40 50 60 Q 70 80 90 100 L 5 5 Z'})], seal: true});
  assert.equal(r.strokes.length, 1);
  assert.equal(r.strokes[0].d, 'M0 0 C10 20 30 40 50 60 Q70 80 90 100 L5 5 Z');
  assert.equal(r.seal, true);
});
t('rejects relative / other commands and markup', () => {
  for (const d of ['m 0 0 l 10 10', 'M 0 0 A 5 5 0 0 1 10 10', 'M 0 0 H 50', 'M 0 0 L 5 5 S 1 1 2 2', 'M 0 0 L 5 5"/><script>alert(1)</script>', 'M 0 0 L 5 5 <b>', 'javascript:alert(1)', 'L 5 5 M 0 0', '', 'M 1', 'M 1 2 3']) {
    assert.equal(sanitizePainting({strokes: [S({d})]}), null, d);
  }
});
t('rejects non-finite or out-of-range coordinates', () => {
  for (const d of ['M 0 0 L 1e999 5', 'M 0 0 L NaN 5', 'M -61 0 L 5 5', 'M 0 0 L 1061 5', 'M 0 -61 L 5 5', 'M 0 0 L 5 1861', 'M 0 0 C 0 0 0 0 0 99999']) {
    assert.equal(sanitizePainting({strokes: [S({d})]}), null, d);
  }
  assert.ok(sanitizePainting({strokes: [S({d: 'M -60 -60 L 1060 1860'})]}));
});
t('clamps w, tone, t and dur', () => {
  const r = sanitizePainting({strokes: [S({w: 500, tone: 5, t: 0.95, dur: 3}), S({w: -3, tone: -1, t: -2, dur: 0.001})]});
  assert.equal(r.strokes[0].w, LIMITS.wMax);
  assert.equal(r.strokes[0].tone, 1);
  assert.ok(r.strokes[0].t + r.strokes[0].dur <= 1.0001);
  assert.equal(r.strokes[1].w, LIMITS.wMin);
  assert.equal(r.strokes[1].tone, 0);
  assert.equal(r.strokes[1].t, 0);
  assert.ok(r.strokes[1].dur >= 0.02);
});
t('drops invalid strokes instead of failing', () => {
  const r = sanitizePainting({strokes: [null, 5, 'x', S({w: 'wide'}), S({d: 'bad'}), S()]});
  assert.equal(r.strokes.length, 1);
});
t('at most 40 strokes', () => {
  const r = sanitizePainting({strokes: Array.from({length: 90}, () => S())});
  assert.equal(r.strokes.length, 40);
});
t('at most 6000 characters of path data per beat', () => {
  const long = 'M 0 0 ' + 'L 100.5 200.5 '.repeat(120); // ~1700 chars each
  const r = sanitizePainting({strokes: Array.from({length: 10}, () => S({d: long}))});
  const total = r.strokes.reduce((a, s) => a + s.d.length, 0);
  assert.ok(total <= LIMITS.maxPathChars, `total ${total}`);
  assert.ok(r.strokes.length >= 1 && r.strokes.length < 10);
  assert.equal(parseAbsPath('M 0 0 ' + 'L 1 1 '.repeat(2000)), null);
});
t('only one red stroke per beat (extra ones are kept, de-reddened)', () => {
  const r = sanitizePainting({strokes: [S({red: true}), S({red: true}), S({red: true})]});
  assert.deepEqual(r.strokes.map((s) => s.red), [true, false, false]);
});
t('non-object / missing strokes -> null', () => {
  for (const x of [null, undefined, 3, 'a', {}, {strokes: 'no'}, {strokes: []}]) assert.equal(sanitizePainting(x), null);
});
t('output path is rebuilt only from numbers (no injected text survives)', () => {
  const r = sanitizePainting({strokes: [S({d: 'M 1 2 L 3 4', onload: 'x', extra: '<script>'})]});
  assert.match(r.strokes[0].d, /^[MLCQZ0-9. \-]+$/);
  assert.deepEqual(Object.keys(r.strokes[0]).sort(), ['d', 'dur', 'red', 't', 'tone', 'w', 'wash']);
});
t('implicit lineto after M and repeated commands', () => {
  assert.equal(buildPath(parseAbsPath('M 0 0 10 10 20 20')), 'M0 0 L10 10 L20 20');
  assert.equal(buildPath(parseAbsPath('M 0 0 L 1 1 2 2 3 3')), 'M0 0 L1 1 L2 2 L3 3');
});
console.log(`${n} tests passed`);
