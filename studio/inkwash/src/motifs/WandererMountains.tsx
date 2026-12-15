import React from 'react';
import {InkScene, Birds, Mist, MoonRing, Mountain, Stroke, makeRng, ridgeLine, seg, uidOf, yAtX, easeInOut, lerp, useInk} from '../ink';
import type {MotifProps} from '../types';
import {Wanderer} from './Wanderer';
import {Pine} from '../ink';

const Inner: React.FC<{p: number; seed: string | number}> = ({p, seed}) => {
  const {seed: s} = useInk();
  const r = makeRng(`wm-${seed}`);
  const far = ridgeLine(r, {base: 880, peaks: [{x: 230, h: 380, w: 150}, {x: 800, h: 250, w: 120}], rough: 26});
  const mid = ridgeLine(r, {base: 1090, peaks: [{x: 640, h: 590, w: 170}, {x: 110, h: 220, w: 110}], rough: 34});
  const near = ridgeLine(r, {base: 1380, peaks: [{x: 300, h: 150, w: 250}, {x: 980, h: 120, w: 160}], rough: 22, step: 10});
  const walk = easeInOut(seg(p, 0.38, 1));
  const wx = lerp(170, 840, walk);
  const wy = yAtX(near, wx) + 6;
  const step = walk * 14;
  return (
    <g>
      <MoonRing cx={800} cy={420} r={92} p={seg(p, 0, 0.3)} />
      <Mountain id="far" pts={far} alpha={0.2} reveal={seg(p, 0, 0.3)} fadeTo={1130} seed={s} soft />
      <Mist y={900} count={3} seed="a" alpha={0.5} />
      <Mountain id="mid" pts={mid} alpha={0.62} reveal={seg(p, 0.08, 0.5)} fadeTo={1400} seed={s + 1} texture={16} edge={[0.42, 0.78]} edgeW={4} />
      <Mist y={1210} count={3} seed="b" alpha={0.38} speed={1.4} scale={0.8} />
      <Mountain id="near" pts={near} alpha={0.9} reveal={seg(p, 0.2, 0.6)} fadeTo={1650} seed={s + 2} texture={10} edge={[0.05, 0.9]} edgeW={5} />
      <Pine x={930} y={yAtX(near, 930)} h={150} p={seg(p, 0.5, 0.8)} seed={2} lean={-8} />
      <Pine x={968} y={yAtX(near, 968) + 4} h={105} p={seg(p, 0.56, 0.86)} seed={4} lean={5} />
      <Birds seed="wm" n={3} x={640} y={300} spread={220} p={seg(p, 0.45, 1)} />
      <Wanderer x={wx} y={wy} scale={1.25} p={seg(p, 0.36, 0.5)} step={step} glow={1 + 0.4 * seg(p, 0.6, 1)} />
    </g>
  );
};

export const WandererMountains: React.FC<MotifProps> = ({progress, mood, seed}) => (
  <InkScene uid={uidOf(seed)} mood={mood} seed={seed}>
    <Inner p={progress} seed={seed} />
  </InkScene>
);
