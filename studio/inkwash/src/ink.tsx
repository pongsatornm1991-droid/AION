import React, {createContext, useContext} from 'react';
import {random, useCurrentFrame} from 'remotion';
import {AMBER, FPS, MIST, MoodSpec, VERMILION, inkRgba, moodSpec} from './theme';

export type Pt = [number, number];

/* ------------------------------------------------------------------ math */

export const makeRng = (seed: string | number) => {
  let i = 0;
  return () => random(`${seed}:${i++}`);
};
export type Rng = () => number;

export const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
export const smooth = (x: number) => {
  const t = clamp01(x);
  return t * t * (3 - 2 * t);
};
/** sub-progress: where p sits between a and b, 0..1 */
export const seg = (p: number, a: number, b: number) => clamp01((p - a) / (b - a));
export const easeInOut = (x: number) => {
  const t = clamp01(x);
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
};
export const easeOut = (x: number) => 1 - Math.pow(1 - clamp01(x), 3);
export const pick = <T,>(r: Rng, a: T[]): T => a[Math.floor(r() * a.length) % a.length];
export const between = (r: Rng, a: number, b: number) => a + (b - a) * r();

/** catmull-rom through the given points */
export function spline(pts: Pt[], steps = 10): Pt[] {
  if (pts.length < 3) return pts.slice();
  const out: Pt[] = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[Math.max(0, i - 1)];
    const p1 = pts[i];
    const p2 = pts[i + 1];
    const p3 = pts[Math.min(pts.length - 1, i + 2)];
    for (let s = 0; s < steps; s++) {
      const t = s / steps;
      const t2 = t * t;
      const t3 = t2 * t;
      const f = (k: 0 | 1) =>
        0.5 *
        (2 * p1[k] +
          (-p0[k] + p2[k]) * t +
          (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2 +
          (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3);
      out.push([f(0), f(1)]);
    }
  }
  out.push(pts[pts.length - 1]);
  return out;
}

export function resample(pts: Pt[], spacing = 5): {pts: Pt[]; length: number} {
  if (pts.length < 2) return {pts: pts.slice(), length: 0};
  const cum = [0];
  for (let i = 1; i < pts.length; i++) {
    cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  }
  const length = cum[cum.length - 1];
  if (length < 0.001) return {pts: [pts[0], pts[0]], length: 0};
  const n = Math.max(2, Math.ceil(length / spacing));
  const out: Pt[] = [];
  let j = 0;
  for (let k = 0; k <= n; k++) {
    const d = (length * k) / n;
    while (j < pts.length - 2 && cum[j + 1] < d) j++;
    const sl = cum[j + 1] - cum[j] || 1;
    const u = clamp01((d - cum[j]) / sl);
    out.push([lerp(pts[j][0], pts[j + 1][0], u), lerp(pts[j][1], pts[j + 1][1], u)]);
  }
  return {pts: out, length};
}

/** point at fraction t along a (resampled or raw) polyline */
export function pointAt(pts: Pt[], t: number): Pt {
  if (pts.length === 0) return [0, 0];
  const f = clamp01(t) * (pts.length - 1);
  const i = Math.min(pts.length - 2, Math.floor(f));
  if (i < 0) return pts[0];
  const u = f - i;
  return [lerp(pts[i][0], pts[i + 1][0], u), lerp(pts[i][1], pts[i + 1][1], u)];
}

export function tangentAt(pts: Pt[], t: number): Pt {
  const a = pointAt(pts, clamp01(t - 0.01));
  const b = pointAt(pts, clamp01(t + 0.01));
  const l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  return [(b[0] - a[0]) / l, (b[1] - a[1]) / l];
}

function offsetLine(center: Pt[], off: (t: number) => number): Pt[] {
  const {pts} = resample(center, 6);
  const n = pts.length;
  return pts.map((p, i) => {
    const a = pts[Math.max(0, i - 1)];
    const b = pts[Math.min(n - 1, i + 1)];
    const l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    const nx = -(b[1] - a[1]) / l;
    const ny = (b[0] - a[0]) / l;
    const o = off(i / (n - 1));
    return [p[0] + nx * o, p[1] + ny * o] as Pt;
  });
}

/* ------------------------------------------------------- brush geometry */

export type BrushOpts = {
  taper?: [number, number];
  press?: number;
  seed?: number;
  spacing?: number;
  /** extra tip thinning while the stroke is still being drawn */
  headTaper?: boolean;
};

/**
 * Variable-width brush polygon along a centre line, revealed up to `upTo` (0..1).
 * Width follows an entry press, a pressure wobble and an exit lift; the leading
 * end tapers to a point while the stroke is still being painted.
 */
export function brushOutline(center: Pt[], width: number, upTo: number, o: BrushOpts = {}): string {
  const {pts, length} = resample(center, o.spacing ?? 4);
  const n = pts.length;
  if (n < 2 || length < 0.5) return '';
  const last = clamp01(upTo) * (n - 1);
  if (last < 0.6) return '';
  const [ta, tb] = o.taper ?? [0.08, 0.3];
  const seed = o.seed ?? 1;
  const ph1 = (seed * 12.9898) % 6.28;
  const ph2 = (seed * 78.233) % 6.28;
  const press = o.press ?? 0.35;
  const idxs: number[] = [];
  for (let i = 0; i <= Math.floor(last); i++) idxs.push(i);
  if (last - Math.floor(last) > 0.01) idxs.push(last);
  const step = length / (n - 1);
  const L: Pt[] = [];
  const R: Pt[] = [];
  for (const idx of idxs) {
    const i0 = Math.min(n - 1, Math.floor(idx));
    const i1 = Math.min(n - 1, i0 + 1);
    const f = idx - i0;
    const px = lerp(pts[i0][0], pts[i1][0], f);
    const py = lerp(pts[i0][1], pts[i1][1], f);
    const a = pts[Math.max(0, i0 - 1)];
    const b = pts[Math.min(n - 1, i1 + 1)];
    const tl = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    const nx = -(b[1] - a[1]) / tl;
    const ny = (b[0] - a[0]) / tl;
    const t = idx / (n - 1);
    const entry = ta > 0 ? 0.3 + 0.7 * smooth(t / ta) : 1;
    const exit = tb > 0 ? Math.max(0.05, Math.pow(smooth((1 - t) / tb), 0.8)) : 1;
    const wob = 1 + press * (0.35 * Math.sin(t * 7 + ph1) + 0.22 * Math.sin(t * 19 + ph2));
    const head =
      o.headTaper === false ? 1 : 0.06 + 0.94 * smooth(((last - idx) * step) / (width * 1.6 + 8));
    const w = Math.max(0.25, width * entry * exit * Math.max(0.35, wob) * head) / 2;
    L.push([px + nx * w, py + ny * w]);
    R.push([px - nx * w, py - ny * w]);
  }
  const f1 = (v: number) => v.toFixed(1);
  let d = `M${f1(L[0][0])} ${f1(L[0][1])}`;
  for (let i = 1; i < L.length; i++) d += `L${f1(L[i][0])} ${f1(L[i][1])}`;
  for (let i = R.length - 1; i >= 0; i--) d += `L${f1(R[i][0])} ${f1(R[i][1])}`;
  return d + 'Z';
}

/* -------------------------------------------------------------- context */

type InkCtx = {uid: string; mood: MoodSpec; moodName: string; seed: number; time: number};
const Ctx = createContext<InkCtx>({uid: 'x', mood: moodSpec('calm'), moodName: 'calm', seed: 1, time: 0});
export const useInk = () => useContext(Ctx);

export const InkScene: React.FC<{
  uid: string;
  mood: string;
  seed: string | number;
  children: React.ReactNode;
  /** viewBox width/height; default full canvas */
  width?: number;
  height?: number;
}> = ({uid, mood, seed, children, width = 1080, height = 1920}) => {
  const frame = useCurrentFrame();
  const spec = moodSpec(mood);
  const seedNum = Math.floor(random(`seed-${seed}`) * 900) + 1;
  return (
    <Ctx.Provider value={{uid, mood: spec, moodName: mood, seed: seedNum, time: frame / FPS}}>
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        style={{position: 'absolute', left: 0, top: 0, overflow: 'visible'}}
      >
        <InkDefs />
        {children}
      </svg>
    </Ctx.Provider>
  );
};

/* -------------------------------------------------------------- filters */

export const InkDefs: React.FC = () => {
  const {uid, seed, mood} = useInk();
  const colRaw = 'sRGB' as const;
  return (
    <defs>
      {/* bleeding ink edge: wandering displacement + fibre fuzz + wet halo */}
      <filter id={`${uid}-bleed`} colorInterpolationFilters={colRaw} x="-8%" y="-8%" width="116%" height="116%">
        <feTurbulence type="fractalNoise" baseFrequency="0.018" numOctaves={2} seed={seed} result="warp" />
        <feDisplacementMap in="SourceGraphic" in2="warp" scale={7 * mood.tremor + 3} xChannelSelector="R" yChannelSelector="G" result="rough" />
        <feTurbulence type="fractalNoise" baseFrequency="0.55" numOctaves={2} seed={seed + 3} result="fine" />
        <feDisplacementMap in="rough" in2="fine" scale={3.2} xChannelSelector="G" yChannelSelector="B" result="fuzzy" />
        <feGaussianBlur in="fuzzy" stdDeviation="0.8" result="soft" />
        <feGaussianBlur in="rough" stdDeviation="5" result="halo" />
        <feComponentTransfer in="halo" result="halo2">
          <feFuncA type="linear" slope="0.3" />
        </feComponentTransfer>
        <feMerge>
          <feMergeNode in="halo2" />
          <feMergeNode in="soft" />
        </feMerge>
      </filter>
      {/* lighter version for small figures */}
      <filter id={`${uid}-bleedS`} colorInterpolationFilters={colRaw} x="-20%" y="-20%" width="140%" height="140%">
        <feTurbulence type="fractalNoise" baseFrequency="0.05" numOctaves={2} seed={seed + 7} result="warp" />
        <feDisplacementMap in="SourceGraphic" in2="warp" scale={3} xChannelSelector="R" yChannelSelector="G" result="rough" />
        <feGaussianBlur in="rough" stdDeviation="0.6" result="soft" />
        <feGaussianBlur in="rough" stdDeviation="2.5" result="halo" />
        <feComponentTransfer in="halo" result="halo2">
          <feFuncA type="linear" slope="0.3" />
        </feComponentTransfer>
        <feMerge>
          <feMergeNode in="halo2" />
          <feMergeNode in="soft" />
        </feMerge>
      </filter>
      {/* wash: meandering edge, soft, mottled tone */}
      <filter id={`${uid}-wash`} colorInterpolationFilters={colRaw} x="-5%" y="-5%" width="110%" height="110%">
        <feTurbulence type="fractalNoise" baseFrequency="0.011" numOctaves={3} seed={seed + 11} result="warp" />
        <feDisplacementMap in="SourceGraphic" in2="warp" scale={30} xChannelSelector="R" yChannelSelector="G" result="shape" />
        <feGaussianBlur in="shape" stdDeviation="3.5" result="soft" />
        <feTurbulence type="fractalNoise" baseFrequency="0.006 0.02" numOctaves={3} seed={seed + 13} result="mott" />
        <feColorMatrix in="mott" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  1.9 0 0 0 -0.15" result="mottA" />
        <feComposite in="soft" in2="mottA" operator="in" />
      </filter>
      {/* the same wash, but with a much heavier blur (distant, wet) */}
      <filter id={`${uid}-washSoft`} colorInterpolationFilters={colRaw} x="-10%" y="-10%" width="120%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.008" numOctaves={2} seed={seed + 17} result="warp" />
        <feDisplacementMap in="SourceGraphic" in2="warp" scale={40} xChannelSelector="R" yChannelSelector="G" result="shape" />
        <feGaussianBlur in="shape" stdDeviation="9" />
      </filter>
      {/* seal: rough stamped edge with worn ink */}
      <filter id={`${uid}-seal`} colorInterpolationFilters={colRaw} x="-10%" y="-10%" width="120%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.07" numOctaves={2} seed={seed + 19} result="warp" />
        <feDisplacementMap in="SourceGraphic" in2="warp" scale={4.5} xChannelSelector="R" yChannelSelector="G" result="rough" />
        <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves={2} seed={seed + 23} result="worn" />
        <feColorMatrix in="worn" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 -4.2 0 0 3.35" result="wornA" />
        <feComposite in="rough" in2="wornA" operator="in" />
      </filter>
      <radialGradient id={`${uid}-mist`}>
        <stop offset="0" stopColor={MIST} stopOpacity="0.92" />
        <stop offset="0.55" stopColor={MIST} stopOpacity="0.45" />
        <stop offset="1" stopColor={MIST} stopOpacity="0" />
      </radialGradient>
      <radialGradient id={`${uid}-glow`}>
        <stop offset="0" stopColor="#ffd9a0" stopOpacity="0.95" />
        <stop offset="0.18" stopColor={AMBER} stopOpacity="0.7" />
        <stop offset="0.5" stopColor={VERMILION} stopOpacity="0.22" />
        <stop offset="1" stopColor={VERMILION} stopOpacity="0" />
      </radialGradient>
      <radialGradient id={`${uid}-moon`}>
        <stop offset="0" stopColor={inkRgba(mood, 0.0)} />
        <stop offset="0.82" stopColor={inkRgba(mood, 0.0)} />
        <stop offset="0.93" stopColor={inkRgba(mood, 0.09)} />
        <stop offset="1" stopColor={inkRgba(mood, 0)} />
      </radialGradient>
    </defs>
  );
};

/* ------------------------------------------------------------- brushwork */

export const Stroke: React.FC<{
  pts: Pt[];
  w: number;
  /** draw-on progress 0..1 */
  p?: number;
  /** ink opacity 0..1 */
  a?: number;
  /** 0..1 amount of dry-brush hair strands */
  dry?: number;
  taper?: [number, number];
  seed?: number;
  press?: number;
  color?: string;
  raw?: boolean;
}> = ({pts, w, p = 1, a = 1, dry = 0.3, taper, seed = 1, press, color, raw}) => {
  const {mood} = useInk();
  if (p <= 0.001 || pts.length < 2) return null;
  const center = raw ? pts : spline(pts, 8);
  const col = color ?? inkRgba(mood, 1);
  const bodyW = w * (1 - dry * 0.35);
  const body = brushOutline(center, bodyW, p, {taper, seed, press});
  const hairCount = Math.round(dry * 6);
  const hairs: React.ReactNode[] = [];
  if (hairCount > 0 && w > 3) {
    const r = makeRng(`hair-${seed}-${Math.round(center[0][0])}`);
    for (let k = 0; k < hairCount; k++) {
      const u = (k / Math.max(1, hairCount - 1) - 0.5) * 0.85 * w + (r() - 0.5) * w * 0.12;
      const line = offsetLine(center, () => u);
      const endFrac = 0.8 + r() * 0.24;
      const d = brushOutline(line, Math.max(0.9, w * (0.06 + r() * 0.1)), Math.min(1, p * endFrac), {
        taper: [0.03, 0.45],
        seed: seed + k,
        press: 0.5,
      });
      if (d) hairs.push(<path key={k} d={d} fill={col} opacity={0.3 + r() * 0.45} />);
    }
  }
  return (
    <g opacity={a}>
      {body && <path d={body} fill={col} opacity={0.82 + 0.18 * (1 - dry)} />}
      {hairs}
    </g>
  );
};

/** a filled wash shape (closed polyline), soft edged */
export const WashShape: React.FC<{
  pts: Pt[];
  a: number;
  filter?: 'wash' | 'washSoft' | 'bleed' | 'none';
  fill?: string;
}> = ({pts, a, filter = 'wash', fill}) => {
  const {mood, uid} = useInk();
  if (a <= 0.002) return null;
  const d = 'M' + pts.map((q) => `${q[0].toFixed(1)} ${q[1].toFixed(1)}`).join('L') + 'Z';
  return (
    <path
      d={d}
      fill={fill ?? inkRgba(mood, 1)}
      opacity={a}
      filter={filter === 'none' ? undefined : `url(#${uid}-${filter})`}
    />
  );
};

/* ------------------------------------------------------------ landscape */

const lattice = (r: Rng, n = 256) => Array.from({length: n}, () => r() * 2 - 1);
const vnoise = (lat: number[], x: number) => {
  const i = Math.floor(x);
  const f = x - i;
  const a = lat[((i % lat.length) + lat.length) % lat.length];
  const b = lat[(((i + 1) % lat.length) + lat.length) % lat.length];
  const s = f * f * (3 - 2 * f);
  return a + (b - a) * s;
};

export function ridgeLine(
  r: Rng,
  o: {base: number; peaks: {x: number; h: number; w: number}[]; rough: number; x0?: number; x1?: number; step?: number},
): Pt[] {
  const lat = lattice(r);
  const x0 = o.x0 ?? -80;
  const x1 = o.x1 ?? 1160;
  const step = o.step ?? 14;
  const out: Pt[] = [];
  for (let x = x0; x <= x1; x += step) {
    let y = o.base;
    for (const pk of o.peaks) y -= pk.h * Math.exp(-Math.abs(x - pk.x) / pk.w);
    y += o.rough * (vnoise(lat, x / 95) + 0.5 * vnoise(lat, x / 38 + 40) + 0.22 * vnoise(lat, x / 15 + 90));
    out.push([x, y]);
  }
  return out;
}

export const Mountain: React.FC<{
  id: string;
  pts: Pt[];
  alpha: number;
  reveal: number;
  fadeTo: number;
  seed: number;
  texture?: number;
  edge?: [number, number];
  edgeW?: number;
  soft?: boolean;
  bottom?: number;
}> = ({id, pts, alpha, reveal, fadeTo, seed, texture = 0, edge, edgeW = 3, soft, bottom = 1990}) => {
  const {mood, uid} = useInk();
  const top = Math.min(...pts.map((q) => q[1]));
  const rv = easeInOut(reveal);
  if (rv <= 0.002) return null;
  const poly: Pt[] = [...pts, [pts[pts.length - 1][0], bottom], [pts[0][0], bottom]];
  const r = makeRng(`mtn-${id}-${seed}`);
  const tex: React.ReactNode[] = [];
  for (let i = 0; i < texture; i++) {
    const idx = 3 + Math.floor(r() * (pts.length - 6));
    const q = pts[idx];
    const dir = r() < 0.65 ? 1 : -1;
    const len = between(r, 60, 190);
    const slant = dir * between(r, 10, 42);
    const sp: Pt[] = [
      [q[0] + dir * 2, q[1] + 8],
      [q[0] + slant * 0.55, q[1] + len * 0.5],
      [q[0] + slant, q[1] + len],
    ];
    tex.push(
      <Stroke key={i} pts={sp} w={between(r, 4, 9)} p={seg(rv, 0.4 + r() * 0.3, 1)} a={between(r, 0.14, 0.34) * alpha * 3.2 * mood.density} dry={0.9} seed={i + seed} taper={[0.05, 0.7]} />,
    );
  }
  return (
    <g>
      <defs>
        <linearGradient id={`${uid}-mg-${id}`} gradientUnits="userSpaceOnUse" x1="0" y1={top} x2="0" y2={fadeTo}>
          <stop offset="0" stopColor={inkRgba(mood, 1)} stopOpacity={Math.min(1, alpha * mood.density)} />
          <stop offset="0.45" stopColor={inkRgba(mood, 1)} stopOpacity={Math.min(1, alpha * 0.55 * mood.density)} />
          <stop offset="1" stopColor={inkRgba(mood, 1)} stopOpacity="0" />
        </linearGradient>
      </defs>
      <g transform={`translate(0 ${((1 - rv) * 30).toFixed(1)})`} opacity={rv}>
        <WashShape pts={poly} a={1} fill={`url(#${uid}-mg-${id})`} filter={soft ? 'washSoft' : 'wash'} />
      </g>
      <g filter={`url(#${uid}-bleed)`} opacity={rv}>
        {tex}
        {edge && (
          <Stroke
            pts={pts.slice(Math.floor(edge[0] * (pts.length - 1)), Math.ceil(edge[1] * (pts.length - 1)) + 1)}
            w={edgeW}
            p={seg(rv, 0.1, 1)}
            a={Math.min(1, alpha * 2.2 * mood.density)}
            dry={0.6}
            seed={seed + 5}
            taper={[0.15, 0.35]}
            raw
          />
        )}
      </g>
    </g>
  );
};

export const Mist: React.FC<{
  y: number;
  count?: number;
  seed: number | string;
  alpha?: number;
  spread?: number;
  scale?: number;
  speed?: number;
  /** extra vertical extent multiplier */
  tall?: number;
}> = ({y, count = 3, seed, alpha = 1, spread = 1100, scale = 1, speed = 1, tall = 1}) => {
  const {uid, mood, time} = useInk();
  const r = makeRng(`mist-${seed}`);
  const out: React.ReactNode[] = [];
  for (let i = 0; i < count; i++) {
    const bx = r() * spread - 60;
    const rx = between(r, 380, 700) * scale;
    const ry = between(r, 70, 130) * scale * tall;
    const ph = r() * 6.28;
    const sp = between(r, 0.12, 0.3) * speed;
    const cx = bx + Math.sin(time * sp + ph) * 90;
    const cy = y + (r() - 0.5) * 120 + Math.sin(time * 0.4 + ph) * 10;
    const breathe = 0.78 + 0.22 * Math.sin(time * 0.5 + ph * 1.7);
    out.push(
      <ellipse key={i} cx={cx} cy={cy} rx={rx} ry={ry} fill={`url(#${uid}-mist)`} opacity={Math.min(1, alpha * mood.mist * breathe)} />,
    );
  }
  return <g>{out}</g>;
};

/** soft pale disc / ring – the moon or low sun, left mostly as blank paper */
export const MoonRing: React.FC<{cx: number; cy: number; r: number; p: number}> = ({cx, cy, r, p}) => {
  const {uid, mood} = useInk();
  const rv = easeInOut(p);
  return (
    <g opacity={rv}>
      <circle cx={cx} cy={cy} r={r * 1.18} fill={`url(#${uid}-moon)`} />
      <g filter={`url(#${uid}-bleed)`}>
        <Stroke pts={circlePts(cx, cy, r, 0.06, 0.86 * 1, 1)} w={3.2} p={rv} a={0.42 * mood.density} dry={0.7} seed={3} taper={[0.2, 0.4]} raw />
      </g>
    </g>
  );
};

export function circlePts(cx: number, cy: number, r: number, a0 = 0, a1 = 1, wobble = 0, seed = 1): Pt[] {
  const n = 64;
  const out: Pt[] = [];
  for (let i = 0; i <= n; i++) {
    const a = (a0 + (a1 - a0) * (i / n)) * Math.PI * 2 - Math.PI / 2;
    const rr = r * (1 + wobble * 0.02 * Math.sin(a * 3 + seed) + wobble * 0.012 * Math.sin(a * 7 + seed * 2));
    out.push([cx + Math.cos(a) * rr, cy + Math.sin(a) * rr]);
  }
  return out;
}

export const birds = (r: Rng, n: number, x: number, y: number, spread: number) =>
  Array.from({length: n}, () => ({x: x + (r() - 0.5) * spread, y: y + (r() - 0.5) * spread * 0.4, s: between(r, 0.6, 1.2)}));

export const Birds: React.FC<{seed: string; n?: number; x: number; y: number; spread?: number; p: number}> = ({seed, n = 3, x, y, spread = 200, p}) => {
  const {uid, time} = useInk();
  const r = makeRng(`birds-${seed}`);
  const list = birds(r, n, x, y, spread);
  return (
    <g filter={`url(#${uid}-bleedS)`}>
      {list.map((b, i) => {
        const dx = time * (6 + i * 2);
        const flap = Math.sin(time * 2.2 + i) * 3;
        const cx = b.x + dx;
        return (
          <Stroke
            key={i}
            pts={[[cx - 16 * b.s, b.y - 4 * b.s + flap], [cx, b.y + 3 * b.s], [cx + 17 * b.s, b.y - 6 * b.s - flap]]}
            w={2.6 * b.s}
            p={seg(p, 0.1 + i * 0.07, 0.3 + i * 0.07)}
            a={0.7}
            dry={0.1}
            seed={i}
          />
        );
      })}
    </g>
  );
};

export const uidOf = (seed: string | number) => 'u' + String(seed).replace(/[^a-zA-Z0-9]/g, '');

export function yAtX(pts: Pt[], x: number): number {
  for (let i = 0; i < pts.length - 1; i++) {
    if (x >= pts[i][0] && x <= pts[i + 1][0]) {
      const u = (x - pts[i][0]) / (pts[i + 1][0] - pts[i][0] || 1);
      return lerp(pts[i][1], pts[i + 1][1], u);
    }
  }
  return pts[pts.length - 1][1];
}

/** a small pine: trunk plus needle fans */
export const Pine: React.FC<{x: number; y: number; h: number; p: number; seed: number; lean?: number}> = ({x, y, h, p, seed, lean = 0}) => {
  const {uid, mood} = useInk();
  const r = makeRng(`pine-${seed}`);
  const top: Pt = [x + lean, y - h];
  const fans: React.ReactNode[] = [];
  for (let k = 0; k < 4; k++) {
    const t = 0.45 + k * 0.17;
    const cx = lerp(x, top[0], t) + (r() - 0.5) * h * 0.2;
    const cy = lerp(y, top[1], t);
    for (let n = 0; n < 7; n++) {
      const ang = -Math.PI * (0.05 + 0.9 * (n / 6)) + (r() - 0.5) * 0.2;
      const len = h * (0.16 - k * 0.018) * (0.7 + r() * 0.5);
      fans.push(
        <Stroke key={`${k}-${n}`} raw pts={[[cx, cy], [cx + Math.cos(ang) * len, cy + Math.sin(ang) * len * 0.5 + len * 0.15]]} w={2.6} p={seg(p, 0.3 + k * 0.1, 0.55 + k * 0.1)} a={0.75 * mood.density} dry={0} seed={n + k} taper={[0.05, 0.7]} />,
      );
    }
  }
  return (
    <g filter={`url(#${uid}-bleedS)`}>
      <Stroke pts={[[x, y], [x + lean * 0.3, y - h * 0.5], top]} w={Math.max(4, h * 0.05)} p={seg(p, 0, 0.5)} a={0.9} dry={0.2} seed={seed} taper={[0.05, 0.5]} />
      {fans}
    </g>
  );
};

export const ellipsePts = (cx: number, cy: number, rx: number, ry: number, a0 = 0, a1 = 1): Pt[] => {
  const out: Pt[] = [];
  const n = 48;
  for (let i = 0; i <= n; i++) {
    const a = (a0 + (a1 - a0) * (i / n)) * Math.PI * 2;
    out.push([cx + Math.cos(a) * rx, cy + Math.sin(a) * ry]);
  }
  return out;
};
