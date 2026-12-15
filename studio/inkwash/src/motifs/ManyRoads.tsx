import React from 'react';
import {InkScene, Mist, Mountain, Stroke, WashShape, makeRng, ridgeLine, seg, uidOf, between, easeOut, useInk, easeInOut} from '../ink';
import type {MotifProps} from '../types';
import {Wanderer} from './Wanderer';
import type {Pt} from '../ink';

const Inner: React.FC<{p: number; seed: string | number}> = ({p, seed}) => {
  const {uid, mood, seed: s} = useInk();
  const r = makeRng(`mr-${seed}`);
  const far = ridgeLine(r, {base: 720, peaks: [{x: 780, h: 260, w: 130}, {x: 190, h: 170, w: 110}], rough: 24});
  const F: Pt = [540, 1260];
  const N = 11;
  const roads = Array.from({length: N}, (_, i) => {
    const t = i / (N - 1);
    const ang = (t - 0.5) * 1.7 + (r() - 0.5) * 0.14; // radians from vertical
    const dist = between(r, 520, 760);
    const end: Pt = [F[0] + Math.sin(ang) * dist * 0.95, F[1] - Math.cos(ang) * dist * 0.98];
    const bend = (r() - 0.5) * 150;
    const m1: Pt = [F[0] + (end[0] - F[0]) * 0.35 + bend * 0.6, F[1] + (end[1] - F[1]) * 0.3];
    const m2: Pt = [F[0] + (end[0] - F[0]) * 0.72 - bend * 0.5, F[1] + (end[1] - F[1]) * 0.68];
    const reach = between(r, 0.32, 0.98);
    return {pts: [F, m1, m2, end] as Pt[], reach, delay: 0.1 + r() * 0.5, dur: between(r, 0.18, 0.3), w: between(r, 6, 11)};
  });
  const ground: Pt[] = [[-60, 960], [300, 930], [700, 945], [1140, 925], [1140, 1700], [-60, 1700]];
  return (
    <g>
      <Mountain id="far" pts={far} alpha={0.2} reveal={seg(p, 0, 0.25)} fadeTo={960} seed={s} soft />
      <g transform="translate(0 10)">
        <WashShape pts={ground} a={0.09 * mood.density * easeInOut(seg(p, 0, 0.3))} filter="washSoft" />
      </g>
      <Mist y={880} count={3} seed="mr" alpha={0.6} />
      <g filter={`url(#${uid}-bleed)`}>
        {roads.map((rd, i) => {
          const pr = easeOut(seg(p, rd.delay, rd.delay + rd.dur)) * rd.reach;
          return <Stroke key={i} pts={rd.pts} w={rd.w} p={pr} a={(0.45 + 0.5 * (1 - rd.reach * 0.5)) * mood.density} dry={0.55 + (1 - rd.reach) * 0.4} seed={i * 3 + s} taper={[0.03, 0.55]} press={0.5} />;
        })}
      </g>
      <Mist y={1080} count={2} seed="mr2" alpha={0.35} speed={1.3} />
      <Wanderer x={F[0]} y={F[1] + 28} scale={1.15} p={seg(p, 0.02, 0.2)} step={0} glow={1} />
    </g>
  );
};

export const ManyRoads: React.FC<MotifProps> = ({progress, mood, seed}) => (
  <InkScene uid={uidOf(seed)} mood={mood} seed={seed}>
    <Inner p={progress} seed={seed} />
  </InkScene>
);
