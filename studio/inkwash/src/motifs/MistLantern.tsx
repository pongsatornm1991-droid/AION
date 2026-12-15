import React from 'react';
import {InkScene, Mist, MoonRing, Mountain, Stroke, makeRng, ridgeLine, seg, uidOf, pointAt, resample, spline, easeInOut, lerp, useInk} from '../ink';
import type {Pt} from '../ink';
import type {MotifProps} from '../types';
import {Wanderer} from './Wanderer';

const Inner: React.FC<{p: number; seed: string | number}> = ({p, seed}) => {
  const {uid, mood, seed: s} = useInk();
  const r = makeRng(`ml-${seed}`);
  const f1 = ridgeLine(r, {base: 700, peaks: [{x: 760, h: 330, w: 150}, {x: 160, h: 200, w: 110}], rough: 24});
  const f2 = ridgeLine(r, {base: 900, peaks: [{x: 330, h: 380, w: 170}, {x: 930, h: 190, w: 120}], rough: 28});
  const path: Pt[] = spline([[250, 1450], [470, 1380], [380, 1260], [600, 1170], [520, 1060], [650, 960], [600, 860]], 14);
  const pr = resample(path, 4).pts;
  const walk = easeInOut(seg(p, 0.1, 0.95));
  const wp = pointAt(pr, walk * 0.82);
  const scale = lerp(1.15, 0.7, walk);
  const glow = 1 + 0.8 * seg(p, 0.5, 1);
  return (
    <g>
      <MoonRing cx={620} cy={360} r={150} p={seg(p, 0, 0.35)} />
      <Mountain id="f1" pts={f1} alpha={0.12} reveal={seg(p, 0, 0.3)} fadeTo={950} seed={s} soft />
      <Mist y={820} count={3} seed="ml1" alpha={0.55} tall={1.3} />
      <Mountain id="f2" pts={f2} alpha={0.2} reveal={seg(p, 0.05, 0.4)} fadeTo={1150} seed={s + 1} soft texture={6} />
      <Mist y={1020} count={3} seed="ml2" alpha={0.6} tall={1.3} speed={1.4} />
      <g filter={`url(#${uid}-bleed)`}>
        <Stroke pts={path} w={11} p={Math.min(1, easeInOut(seg(p, 0.05, 0.7)) + 0.1)} a={0.4 * mood.density} dry={0.8} seed={s} taper={[0.02, 0.8]} press={0.5} raw />
      </g>
      <Mist y={1300} count={2} seed="ml3" alpha={0.35} />
      <Wanderer x={wp[0]} y={wp[1]} scale={scale} p={seg(p, 0.02, 0.14)} step={walk * 12} glow={glow} />
    </g>
  );
};

export const MistLantern: React.FC<MotifProps> = ({progress, mood, seed}) => (
  <InkScene uid={uidOf(seed)} mood={mood} seed={seed}>
    <Inner p={progress} seed={seed} />
  </InkScene>
);
