import React from 'react';
import {InkScene, Mist, Mountain, Pine, Stroke, makeRng, ridgeLine, seg, uidOf, lerp, easeInOut, useInk} from '../ink';
import type {Pt} from '../ink';
import type {MotifProps} from '../types';
import {Wanderer} from './Wanderer';

const Inner: React.FC<{p: number; seed: string | number}> = ({p, seed}) => {
  const {uid, mood, seed: s} = useInk();
  const r = makeRng(`bg-${seed}`);
  const far = ridgeLine(r, {base: 800, peaks: [{x: 220, h: 300, w: 130}, {x: 840, h: 360, w: 140}], rough: 24});
  const left: Pt[] = [[-80, 985], [60, 1000], [200, 982], [300, 996], [360, 1012], [378, 1090], [356, 1180], [372, 1290], [348, 1420], [330, 1560], [336, 1700]];
  const right: Pt[] = [[1160, 960], [1020, 972], [880, 955], [790, 968], [742, 982], [728, 1070], [748, 1170], [730, 1290], [752, 1420], [744, 1560], [740, 1700]].reverse() as Pt[];
  const A: Pt = [372, 1004];
  const B: Pt = [736, 974];
  const deck = (t: number): Pt => [lerp(A[0], B[0], t), lerp(A[1], B[1], t) + Math.sin(t * Math.PI) * 26];
  const bp = easeInOut(seg(p, 0.28, 0.68));
  const deckPts: Pt[] = Array.from({length: 18}, (_, i) => deck(i / 17));
  const ropeHi: Pt[] = Array.from({length: 18}, (_, i) => {
    const q = deck(i / 17);
    return [q[0], q[1] - 78 + Math.sin((i / 17) * Math.PI) * 26] as Pt;
  });
  const planks: React.ReactNode[] = [];
  for (let i = 1; i < 17; i++) {
    const t = i / 17;
    const q = deck(t);
    planks.push(<Stroke key={i} raw pts={[[q[0], q[1] - 70 + Math.sin(t * Math.PI) * 26 + (i % 2) * 4], [q[0], q[1]]]} w={3} p={seg(bp, t - 0.05, t + 0.06)} a={0.55 * mood.density} dry={0} seed={i} taper={[0.0, 0.2]} />);
  }
  const walk = easeInOut(seg(p, 0.62, 1));
  const wt = lerp(-0.14, 0.92, walk);
  const wpos: Pt = wt < 0 ? [lerp(240, A[0], (wt + 0.14) / 0.14), 1000] : deck(wt);
  return (
    <g>
      <Mountain id="far" pts={far} alpha={0.2} reveal={seg(p, 0, 0.3)} fadeTo={1100} seed={s} soft />
      <Mist y={930} count={3} seed="bg" alpha={0.5} />
      <Mountain id="left" pts={left} alpha={0.88} reveal={seg(p, 0.05, 0.4)} fadeTo={1700} seed={s + 1} texture={14} edge={[0, 1]} edgeW={5} bottom={1990} />
      <Mountain id="right" pts={right} alpha={0.82} reveal={seg(p, 0.1, 0.45)} fadeTo={1700} seed={s + 2} texture={12} edge={[0, 1]} edgeW={5} bottom={1990} />
      <Pine x={930} y={958} h={170} p={seg(p, 0.3, 0.6)} seed={3} lean={-10} />
      <Pine x={985} y={966} h={110} p={seg(p, 0.36, 0.66)} seed={5} lean={6} />
      <Mist y={1250} count={3} seed="bg2" alpha={0.75} scale={0.9} speed={1.6} />
      <g filter={`url(#${uid}-bleed)`}>
        <Stroke pts={deckPts} w={8} p={bp} a={0.9 * mood.density} dry={0.3} seed={7} taper={[0.02, 0.05]} />
        <Stroke pts={ropeHi} w={4} p={seg(bp, 0, 1)} a={0.7 * mood.density} dry={0.2} seed={8} taper={[0.02, 0.05]} />
        {planks}
      </g>
      <Wanderer x={wpos[0]} y={wpos[1] + 4} scale={1.2} p={seg(p, 0.5, 0.64)} step={walk * 10} glow={1 + 0.3 * walk} />
    </g>
  );
};

export const BridgeGap: React.FC<MotifProps> = ({progress, mood, seed}) => (
  <InkScene uid={uidOf(seed)} mood={mood} seed={seed}>
    <Inner p={progress} seed={seed} />
  </InkScene>
);
