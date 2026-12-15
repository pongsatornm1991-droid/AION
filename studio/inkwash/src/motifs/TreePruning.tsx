import React from 'react';
import {InkScene, Mist, Mountain, Stroke, WashShape, makeRng, ridgeLine, seg, uidOf, between, easeInOut, easeOut, useInk} from '../ink';
import type {Pt} from '../ink';
import type {MotifProps} from '../types';
import {Seal} from './Seal';

const Needles: React.FC<{x: number; y: number; r: number; p: number; seed: number}> = ({x, y, r, p, seed}) => {
  const {mood} = useInk();
  const rg = makeRng(`nd-${seed}`);
  const out: React.ReactNode[] = [];
  for (let i = 0; i < 22; i++) {
    const ang = rg() * Math.PI * 2;
    const d = Math.sqrt(rg()) * r;
    const cx = x + Math.cos(ang) * d * 1.3;
    const cy = y + Math.sin(ang) * d * 0.55;
    const a2 = -Math.PI * (0.1 + rg() * 0.8);
    const len = between(rg, 22, 46);
    out.push(<Stroke key={i} raw pts={[[cx, cy], [cx + Math.cos(a2) * len, cy + Math.sin(a2) * len * 0.5]]} w={3.4} p={seg(p, i / 40, 0.5 + i / 44)} a={0.78 * mood.density} dry={0} seed={i} taper={[0.05, 0.7]} />);
  }
  return <>{out}</>;
};

const Inner: React.FC<{p: number; seed: string | number}> = ({p, seed}) => {
  const {uid, mood, seed: s} = useInk();
  const r = makeRng(`tp-${seed}`);
  const far = ridgeLine(r, {base: 800, peaks: [{x: 820, h: 330, w: 150}, {x: 120, h: 180, w: 100}], rough: 22});
  const trunk: Pt[] = [[330, 1430], [352, 1290], [326, 1180], [392, 1050], [362, 930], [424, 810]];
  const branches: {pts: Pt[]; w: number; a: number; b: number}[] = [
    {pts: [[345, 1230], [250, 1150], [150, 1118]], w: 14, a: 0.1, b: 0.26},
    {pts: [[388, 1062], [560, 998], [690, 1018], [810, 962]], w: 19, a: 0.14, b: 0.34},
    {pts: [[372, 950], [268, 868], [206, 770]], w: 12, a: 0.2, b: 0.36},
    {pts: [[424, 820], [520, 712], [646, 668]], w: 14, a: 0.24, b: 0.4},
    {pts: [[600, 1000], [630, 890], [716, 838]], w: 8, a: 0.3, b: 0.42},
  ];
  const tips: Pt[] = [[150, 1118], [810, 962], [206, 770], [646, 668], [716, 838], [424, 805]];
  const wild: {pts: Pt[]; from: number}[] = [
    {pts: [[352, 1290], [470, 1250], [560, 1150], [640, 1170], [700, 1100]], from: 0},
    {pts: [[560, 998], [540, 880], [470, 800], [500, 700], [440, 640]], from: 1},
    {pts: [[268, 868], [150, 880], [90, 810], [70, 730]], from: 2},
    {pts: [[690, 1018], [740, 1110], [820, 1150], [880, 1220]], from: 3},
    {pts: [[520, 712], [560, 610], [650, 560], [720, 580]], from: 4},
  ];
  const grow = seg(p, 0.36, 0.56);
  const prune = easeInOut(seg(p, 0.6, 0.76));
  const posts = [520, 610, 700, 790];
  return (
    <g>
      <Mountain id="far" pts={far} alpha={0.2} reveal={seg(p, 0, 0.3)} fadeTo={1050} seed={s} soft />
      <Mist y={900} count={2} seed="tp" alpha={0.5} />
      <g transform="translate(0 6)">
        <WashShape pts={[[120, 1450], [420, 1425], [860, 1440], [980, 1470], [700, 1500], [260, 1490]]} a={0.3 * mood.density * easeInOut(seg(p, 0, 0.2))} filter="washSoft" />
      </g>
      <g filter={`url(#${uid}-bleed)`}>
        <Stroke pts={trunk} w={44} p={easeOut(seg(p, 0.04, 0.3))} a={0.92 * mood.density} dry={0.7} seed={s} taper={[0.02, 0.8]} press={0.6} />
        {branches.map((b, i) => (
          <Stroke key={i} pts={b.pts} w={b.w} p={easeOut(seg(p, b.a, b.b))} a={0.9 * mood.density} dry={0.55} seed={s + i * 5} taper={[0.03, 0.7]} />
        ))}
        {tips.map((t, i) => (
          <Needles key={i} x={t[0]} y={t[1]} r={52} p={seg(p, 0.3 + i * 0.03, 0.58 + i * 0.03)} seed={i} />
        ))}
        {wild.map((w, i) => (
          <g key={`w${i}`} opacity={1 - prune}>
            <Stroke pts={w.pts} w={7} p={easeOut(seg(grow, i * 0.1, 0.55 + i * 0.1))} a={(0.5 - 0.25 * prune) * mood.density} dry={0.5} seed={i + 40} taper={[0.05, 0.6]} />
          </g>
        ))}
        {/* cut scars where the wild shoots were removed */}
        {wild.map((w, i) => (
          <Stroke key={`c${i}`} raw pts={[[w.pts[0][0] - 9, w.pts[0][1] + 5], [w.pts[0][0] + 9, w.pts[0][1] - 5]]} w={4} p={seg(p, 0.68 + i * 0.02, 0.76 + i * 0.02)} a={0.85} dry={0} seed={i} taper={[0.1, 0.3]} />
        ))}
        {/* the fence */}
        {posts.map((x, i) => (
          <Stroke key={`p${i}`} raw pts={[[x, 1440], [x + 2, 1380], [x - 1, 1340]]} w={10} p={easeOut(seg(p, 0.76 + i * 0.04, 0.84 + i * 0.04))} a={0.85 * mood.density} dry={0.3} seed={i + 3} taper={[0.05, 0.3]} />
        ))}
        <Stroke raw pts={[[505, 1372], [650, 1366], [805, 1372]]} w={7} p={easeOut(seg(p, 0.88, 0.97))} a={0.8 * mood.density} dry={0.4} seed={9} taper={[0.05, 0.1]} />
      </g>
      <Mist y={1300} count={2} seed="tp2" alpha={0.35} />
      <Seal x={870} y={560} size={100} p={seg(p, 0.9, 1)} />
    </g>
  );
};

export const TreePruning: React.FC<MotifProps> = ({progress, mood, seed}) => (
  <InkScene uid={uidOf(seed)} mood={mood} seed={seed}>
    <Inner p={progress} seed={seed} />
  </InkScene>
);
