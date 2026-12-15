import React from 'react';
import {InkScene, Mist, Mountain, Stroke, WashShape, makeRng, ridgeLine, seg, uidOf, spline, resample, pointAt, easeInOut, lerp, useInk} from '../ink';
import type {Pt} from '../ink';
import type {MotifProps} from '../types';
import {Wanderer} from './Wanderer';

const Inner: React.FC<{p: number; seed: string | number}> = ({p, seed}) => {
  const {uid, mood, seed: s, time} = useInk();
  const r = makeRng(`rv-${seed}`);
  const far = ridgeLine(r, {base: 760, peaks: [{x: 700, h: 340, w: 150}, {x: 150, h: 200, w: 110}], rough: 24});
  const c = resample(spline([[700, 800], [560, 940], [430, 1060], [520, 1190], [640, 1290], [540, 1420], [470, 1560]], 12), 12).pts;
  const left: Pt[] = [];
  const right: Pt[] = [];
  c.forEach((q, i) => {
    const t = i / (c.length - 1);
    const w = lerp(18, 190, t * t);
    left.push([q[0] - w, q[1]]);
    right.push([q[0] + w, q[1]]);
  });
  const poly: Pt[] = [...left, ...right.reverse()];
  const reveal = easeInOut(seg(p, 0.08, 0.5));
  const flow: React.ReactNode[] = [];
  for (let i = 0; i < 14; i++) {
    const t0 = ((i * 0.137 + time * 0.03) % 1);
    const q = pointAt(c, 0.1 + t0 * 0.85);
    const w = lerp(18, 190, Math.pow(0.1 + t0 * 0.85, 2)) * 0.6;
    const off = ((i * 53) % 100) / 100 - 0.5;
    flow.push(<Stroke key={i} raw pts={[[q[0] + off * w * 1.4 - 22, q[1]], [q[0] + off * w * 1.4 + 22, q[1] + 2]]} w={2.6} p={seg(p, 0.3, 0.6)} a={0.35 * Math.sin(Math.PI * t0)} dry={0} seed={i} taper={[0.4, 0.4]} />);
  }
  return (
    <g>
      <Mountain id="far" pts={far} alpha={0.22} reveal={seg(p, 0, 0.3)} fadeTo={1050} seed={s} soft />
      <Mist y={850} count={3} seed="rv" alpha={0.55} />
      <WashShape pts={poly} a={0.2 * mood.density * reveal} filter="washSoft" />
      <g filter={`url(#${uid}-bleed)`}>
        <Stroke pts={left} w={7} p={seg(p, 0.1, 0.6)} a={0.75 * mood.density} dry={0.7} seed={s} taper={[0.05, 0.6]} raw />
        <Stroke pts={right} w={7} p={seg(p, 0.14, 0.64)} a={0.7 * mood.density} dry={0.7} seed={s + 2} taper={[0.05, 0.6]} raw />
        {flow}
        {[0, 1, 2, 3, 4].map((i) => (
          <Stroke key={`rd${i}`} raw pts={[[left[left.length - 1][0] + 20 - i * 14, 1560], [left[left.length - 1][0] + 30 - i * 14 - (i % 2) * 10, 1480 - i * 8], [left[left.length - 1][0] + 20 - i * 14 + 6, 1400 - i * 14]]} w={5} p={seg(p, 0.5 + i * 0.05, 0.8)} a={0.7} dry={0.2} seed={i} taper={[0.05, 0.8]} />
        ))}
      </g>
      <Mist y={1230} count={2} seed="rv2" alpha={0.4} />
      <Wanderer x={Math.max(60, left[left.length - 3][0] - 60)} y={1500} scale={1.2} p={seg(p, 0.5, 0.7)} step={0} />
    </g>
  );
};

export const River: React.FC<MotifProps> = ({progress, mood, seed}) => (
  <InkScene uid={uidOf(seed)} mood={mood} seed={seed}>
    <Inner p={progress} seed={seed} />
  </InkScene>
);
