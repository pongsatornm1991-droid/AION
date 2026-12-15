import React, {useMemo} from 'react';
import {Mist, InkScene, Stroke, clamp01, easeOut, lerp, smooth, uidOf, useInk, pointAt, resample, tangentAt} from './ink';
import type {Pt} from './ink';
import {Seal} from './motifs/Seal';
import {CANVAS_H, CANVAS_W, flatten, parseAbsPath, sanitizePainting} from './sanitizeStrokes';
import type {PaintingSpec, StrokeSpec} from './sanitizeStrokes';
import {VERMILION} from './theme';

/** the 1000x1800 stroke canvas is fitted into the 1080x1920 frame without distortion */
const FIT = 1920 / CANVAS_H;
const OFFX = (1080 - CANVAS_W * FIT) / 2;

type Prepared = {spec: StrokeSpec; pts: Pt[]; dense: Pt[]; closed: boolean; area: Pt};

const prepare = (spec: StrokeSpec): Prepared | null => {
  const cmds = parseAbsPath(spec.d);
  if (!cmds) return null;
  const {pts, closed} = flatten(cmds);
  if (pts.length < 2) return null;
  const dense = resample(pts, 4).pts;
  const cx = pts.reduce((a, q) => a + q[0], 0) / pts.length;
  const cy = pts.reduce((a, q) => a + q[1], 0) / pts.length;
  return {spec, pts, dense, closed, area: [cx, cy]};
};

const toneAlpha = (tone: number) => lerp(0.96, 0.07, Math.pow(clamp01(tone), 0.8));
const easeSine = (u: number) => 0.5 - 0.5 * Math.cos(Math.PI * clamp01(u));

/** A wash that blooms outward from its centre: heavy blur at the start, settling to a soft edge. */
const WashStroke: React.FC<{item: Prepared; i: number; p: number}> = ({item, i, p}) => {
  const {uid, mood, seed} = useInk();
  const {spec} = item;
  const u = clamp01((p - spec.t) / spec.dur);
  if (u <= 0) return null;
  const k = easeOut(u);
  const dry = smooth((p - spec.t - spec.dur) / 0.14);
  const alpha = toneAlpha(spec.tone) * mood.density * k * (0.85 + 0.15 * dry);
  const d = 'M' + item.pts.map((q) => `${q[0].toFixed(1)} ${q[1].toFixed(1)}`).join('L') + 'Z';
  const grow = 0.55 + 0.45 * k;
  const blur = lerp(16, 3.2, k);
  const fid = `${uid}-wf${i}`;
  const gid = `${uid}-wg${i}`;
  const ys = item.pts.map((q) => q[1]);
  const y0 = Math.min(...ys);
  const y1 = Math.max(...ys);
  const col = spec.red ? VERMILION : `rgb(${mood.ink[0]},${mood.ink[1]},${mood.ink[2]})`;
  return (
    <g>
      <filter id={fid} x="-20%" y="-20%" width="140%" height="140%" colorInterpolationFilters="sRGB">
        <feTurbulence type="fractalNoise" baseFrequency="0.012" numOctaves={3} seed={seed + i} result="warp" />
        <feDisplacementMap in="SourceGraphic" in2="warp" scale={24} xChannelSelector="R" yChannelSelector="G" result="shape" />
        <feGaussianBlur in="shape" stdDeviation={blur} result="soft" />
        <feTurbulence type="fractalNoise" baseFrequency="0.007 0.02" numOctaves={3} seed={seed + i * 3} result="mott" />
        <feColorMatrix in="mott" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0.9 0 0 0 0.5" result="mottA" />
        <feComposite in="soft" in2="mottA" operator="in" />
      </filter>
      <linearGradient id={gid} gradientUnits="userSpaceOnUse" x1="0" y1={y0} x2="0" y2={y1}>
        <stop offset="0" stopColor={col} stopOpacity="1" />
        <stop offset="0.55" stopColor={col} stopOpacity="0.8" />
        <stop offset="1" stopColor={col} stopOpacity="0.18" />
      </linearGradient>
      <g transform={`translate(${item.area[0]} ${item.area[1]}) scale(${grow.toFixed(3)}) translate(${-item.area[0]} ${-item.area[1]})`} style={{mixBlendMode: 'multiply'}}>
        <path d={d} fill={`url(#${gid})`} opacity={Math.min(1, alpha)} filter={`url(#${fid})`} />
      </g>
    </g>
  );
};

const TIP_INK = (m: number[], a: number) => `rgba(${m[0]},${m[1]},${m[2]},${a})`;

/** the brush tip: a dark ellipse with a faint wet halo, riding the leading end of a stroke */
const BrushTip: React.FC<{item: Prepared; u: number}> = ({item, u}) => {
  const {mood, uid} = useInk();
  if (u <= 0.005 || u >= 0.995) return null;
  const head = easeSine(u);
  const q = pointAt(item.dense, head);
  const tg = tangentAt(item.dense, head);
  const ang = (Math.atan2(tg[1], tg[0]) * 180) / Math.PI;
  const w = Math.max(6, item.spec.w * 1.0);
  const vis = Math.min(smooth(u / 0.08), smooth((1 - u) / 0.08));
  const col = item.spec.red ? '#a3220f' : TIP_INK(mood.ink, 0.95);
  const halo = item.spec.red ? 'rgba(200,50,31,0.22)' : TIP_INK(mood.ink, 0.16);
  return (
    <g transform={`translate(${q[0].toFixed(1)} ${q[1].toFixed(1)}) rotate(${ang.toFixed(1)})`} opacity={vis}>
      <ellipse cx={0} cy={0} rx={w * 1.3} ry={w * 0.95} fill={halo} />
      <ellipse cx={0} cy={0} rx={w * 0.62} ry={w * 0.4} fill={col} />
      <ellipse cx={-w * 0.12} cy={-w * 0.08} rx={w * 0.22} ry={w * 0.12} fill="rgba(255,255,255,0.18)" />
      <g />
    </g>
  );
};

const LineStroke: React.FC<{item: Prepared; i: number; p: number}> = ({item, i, p}) => {
  const {mood, seed} = useInk();
  const {spec} = item;
  const u = clamp01((p - spec.t) / spec.dur);
  if (u <= 0) return null;
  const head = easeSine(u);
  // wet at first, darkening as the ink dries
  const dry = smooth((p - spec.t - spec.dur) / 0.12);
  const wet = 0.85 + 0.15 * dry;
  const a = toneAlpha(spec.tone) * mood.density * wet;
  const col = spec.red ? VERMILION : `rgb(${mood.ink[0]},${mood.ink[1]},${mood.ink[2]})`;
  const dryness = spec.w > 7 ? 0.45 : 0.2;
  return (
    <g style={{mixBlendMode: 'multiply'}}>
      <Stroke raw pts={item.dense} w={spec.w} p={head} a={Math.min(1, a)} dry={dryness} seed={seed + i * 7} taper={[0.06, 0.32]} press={0.55} color={col} />
    </g>
  );
};

const Inner: React.FC<{painting: PaintingSpec; p: number}> = ({painting, p}) => {
  const {uid} = useInk();
  const items = useMemo(() => painting.strokes.map(prepare), [painting]);
  // group consecutive line strokes so the bleed filter runs once per run
  const out: React.ReactNode[] = [];
  let run: React.ReactNode[] = [];
  let runKey = 0;
  const flush = () => {
    if (run.length) {
      out.push(
        <g key={`run${runKey++}`} filter={`url(#${uid}-bleed)`}>
          {run}
        </g>,
      );
      run = [];
    }
  };
  items.forEach((it, i) => {
    if (!it) return;
    if (it.spec.wash) {
      flush();
      out.push(<WashStroke key={`w${i}`} item={it} i={i} p={p} />);
    } else {
      run.push(<LineStroke key={`l${i}`} item={it} i={i} p={p} />);
    }
  });
  flush();
  const tips = items.map((it, i) => {
    if (!it || it.spec.wash) return null;
    const u = clamp01((p - it.spec.t) / it.spec.dur);
    return <BrushTip key={`t${i}`} item={it} u={u} />;
  });
  return (
    <g transform={`translate(${OFFX.toFixed(2)} 0) scale(${FIT.toFixed(5)})`}>
      {out}
      {tips}
      {painting.seal && <Seal x={850} y={1130} size={92} p={clamp01((p - 0.88) / 0.1)} />}
    </g>
  );
};

/**
 * AION painting freely: strokes arrive from the brief (sanitised) and are drawn live,
 * with a visible brush tip. `progress` is the painting clock, 0..1 over the narration.
 */
export const FreePainting: React.FC<{painting: PaintingSpec; progress: number; mood: string; seed: string | number}> = ({
  painting,
  progress,
  mood,
  seed,
}) => {
  // defence in depth: sanitise again even though the Python side already did
  const safe = useMemo(() => sanitizePainting(painting), [painting]);
  if (!safe) return null;
  return (
    <InkScene uid={uidOf(seed)} mood={mood} seed={seed}>
      <Inner painting={safe} p={progress} />
    </InkScene>
  );
};

export {Mist};
