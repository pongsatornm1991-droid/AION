/**
 * Sanitiser for "free painting" stroke data.
 *
 * The strokes are written by an AI model, so they are treated as hostile input:
 * nothing from the brief is ever injected as raw markup.  A path is accepted only
 * if it tokenises completely into the absolute commands M L C Q Z plus finite
 * numbers inside the canvas margin, and it is REBUILT from the parsed numbers
 * (the original string is discarded).  Invalid strokes are dropped, never fatal.
 *
 * Pure TypeScript with no imports, so it can be tested with plain node.
 */

export type StrokeSpec = {
  /** canonical path data (rebuilt from parsed numbers) in the 1000x1800 canvas */
  d: string;
  w: number;
  tone: number;
  wash: boolean;
  red: boolean;
  t: number;
  dur: number;
};
export type PaintingSpec = {strokes: StrokeSpec[]; seal: boolean};

export type Cmd = {c: 'M' | 'L' | 'C' | 'Q' | 'Z'; v: number[]};

export const CANVAS_W = 1000;
export const CANVAS_H = 1800;
export const LIMITS = {
  xMin: -60,
  xMax: 1060,
  yMin: -60,
  yMax: 1860,
  wMin: 2,
  wMax: 48,
  maxStrokes: 40,
  maxPathChars: 6000,
  durMin: 0.05,
  durMax: 1,
} as const;

const ARGS: Record<string, number> = {M: 2, L: 2, C: 6, Q: 4, Z: 0};

/** Parse absolute M/L/C/Q/Z path data. Returns null on anything else. */
export function parseAbsPath(d: unknown): Cmd[] | null {
  if (typeof d !== 'string' || d.length === 0 || d.length > LIMITS.maxPathChars) return null;
  const tokens = d.match(/[A-Za-z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/g);
  if (!tokens) return null;
  // every character must belong to a token, a separator, or be whitespace/comma
  const rest = d.replace(/[A-Za-z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|[\s,]+/g, '');
  if (rest.length > 0) return null;
  const cmds: Cmd[] = [];
  let i = 0;
  let cur: string | null = null;
  while (i < tokens.length) {
    const tk = tokens[i];
    if (/^[A-Za-z]$/.test(tk)) {
      if (!(tk in ARGS)) return null; // lowercase, A, H, V, S, T ... all refused
      cur = tk;
      i++;
      if (cur === 'Z') {
        cmds.push({c: 'Z', v: []});
        cur = null;
        continue;
      }
    } else if (cur === null) {
      return null; // number with no command
    }
    if (cur === null) return null;
    const n = ARGS[cur];
    const v: number[] = [];
    for (let k = 0; k < n; k++) {
      const t = tokens[i + k];
      if (t === undefined || /^[A-Za-z]$/.test(t)) return null;
      const num = Number(t);
      if (!Number.isFinite(num)) return null;
      v.push(num);
    }
    i += n;
    // implicit repeats: extra pairs after M are lineto
    const c = (cmds.length === 0 || cmds[cmds.length - 1].c === 'Z' || /^[A-Za-z]$/.test(tokens[i - n - 1] ?? '') ? cur : cur === 'M' ? 'L' : cur) as Cmd['c'];
    cmds.push({c, v});
    if (c === 'L' && cur === 'M') cur = 'L';
  }
  if (cmds.length < 2 || cmds[0].c !== 'M') return null;
  for (const cmd of cmds) {
    for (let k = 0; k < cmd.v.length; k++) {
      const val = cmd.v[k];
      const isX = k % 2 === 0;
      if (isX ? val < LIMITS.xMin || val > LIMITS.xMax : val < LIMITS.yMin || val > LIMITS.yMax) return null;
    }
  }
  return cmds;
}

const num = (v: number) => String(Math.round(v * 10) / 10);

export function buildPath(cmds: Cmd[]): string {
  return cmds.map((c) => (c.c === 'Z' ? 'Z' : `${c.c}${c.v.map(num).join(' ')}`)).join(' ');
}

const clamp = (x: number, a: number, b: number) => Math.min(b, Math.max(a, x));
const isNum = (x: unknown): x is number => typeof x === 'number' && Number.isFinite(x);

/** Returns a safe PaintingSpec, or null when nothing usable remains. */
export function sanitizePainting(input: unknown): PaintingSpec | null {
  if (!input || typeof input !== 'object') return null;
  const raw = (input as {strokes?: unknown}).strokes;
  if (!Array.isArray(raw)) return null;
  const strokes: StrokeSpec[] = [];
  let chars = 0;
  let redUsed = false;
  for (const item of raw) {
    if (strokes.length >= LIMITS.maxStrokes) break;
    if (!item || typeof item !== 'object') continue;
    const s = item as Record<string, unknown>;
    const cmds = parseAbsPath(s.d);
    if (!cmds) continue;
    const d = buildPath(cmds);
    if (chars + d.length > LIMITS.maxPathChars) continue;
    if (s.w !== undefined && !isNum(s.w)) continue;
    if (s.tone !== undefined && !isNum(s.tone)) continue;
    if (s.t !== undefined && !isNum(s.t)) continue;
    if (s.dur !== undefined && !isNum(s.dur)) continue;
    const w = clamp(isNum(s.w) ? s.w : 8, LIMITS.wMin, LIMITS.wMax);
    const tone = clamp(isNum(s.tone) ? s.tone : 0.3, 0, 1);
    const t = clamp(isNum(s.t) ? s.t : 0, 0, 1);
    const dur = clamp(isNum(s.dur) ? s.dur : 0.15, LIMITS.durMin, LIMITS.durMax);
    let red = s.red === true;
    if (red && redUsed) red = false;
    if (red) redUsed = true;
    chars += d.length;
    strokes.push({d, w, tone, wash: s.wash === true, red, t, dur: Math.max(0.02, Math.min(dur, 1 - t))});
  }
  if (strokes.length === 0) return null;
  return {strokes, seal: (input as {seal?: unknown}).seal === true};
}

/** Flatten parsed commands to polylines (one per subpath start). */
export function flatten(cmds: Cmd[], perCurve = 28): {pts: [number, number][]; closed: boolean} {
  const pts: [number, number][] = [];
  let cx = 0;
  let cy = 0;
  let sx = 0;
  let sy = 0;
  let closed = false;
  for (const c of cmds) {
    if (c.c === 'M') {
      cx = sx = c.v[0];
      cy = sy = c.v[1];
      pts.push([cx, cy]);
    } else if (c.c === 'L') {
      cx = c.v[0];
      cy = c.v[1];
      pts.push([cx, cy]);
    } else if (c.c === 'C') {
      const [x1, y1, x2, y2, x3, y3] = c.v;
      for (let i = 1; i <= perCurve; i++) {
        const t = i / perCurve;
        const u = 1 - t;
        pts.push([
          u * u * u * cx + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x3,
          u * u * u * cy + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * y3,
        ]);
      }
      cx = x3;
      cy = y3;
    } else if (c.c === 'Q') {
      const [x1, y1, x2, y2] = c.v;
      for (let i = 1; i <= perCurve; i++) {
        const t = i / perCurve;
        const u = 1 - t;
        pts.push([u * u * cx + 2 * u * t * x1 + t * t * x2, u * u * cy + 2 * u * t * y1 + t * t * y2]);
      }
      cx = x2;
      cy = y2;
    } else {
      closed = true;
      pts.push([sx, sy]);
      cx = sx;
      cy = sy;
    }
  }
  return {pts, closed};
}
