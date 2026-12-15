import React from 'react';
import {InkScene, Mist, MoonRing, Stroke, makeRng, seg, uidOf, between, easeOut, useInk} from '../ink';
import type {Pt} from '../ink';
import type {MotifProps} from '../types';
import {Seal} from './Seal';

const Inner: React.FC<{p: number; seed: string | number}> = ({p, seed}) => {
  const {uid, mood, seed: s, time} = useInk();
  const r = makeRng(`mb-${seed}`);
  const stalks = [
    {x0: 190, lean: 70, top: 380, w: 24, a: 0.05},
    {x0: 300, lean: -40, top: 560, w: 18, a: 0.14},
    {x0: 90, lean: 60, top: 760, w: 14, a: 0.24},
  ];
  const out: React.ReactNode[] = [];
  stalks.forEach((st, si) => {
    const segs = 7;
    const yBot = 1480;
    for (let k = 0; k < segs; k++) {
      const y0 = yBot - ((yBot - st.top) / segs) * k;
      const y1 = yBot - ((yBot - st.top) / segs) * (k + 1) + 12;
      const xa = st.x0 + st.lean * (k / segs) ** 1.5;
      const xb = st.x0 + st.lean * ((k + 1) / segs) ** 1.5;
      out.push(<Stroke key={`${si}-${k}`} raw pts={[[xa, y0], [(xa + xb) / 2 + 2, (y0 + y1) / 2], [xb, y1]]} w={st.w} p={easeOut(seg(p, st.a + k * 0.045, st.a + k * 0.045 + 0.1))} a={0.88 * mood.density} dry={0.4} seed={si * 9 + k} taper={[0.1, 0.12]} press={0.3} />);
      if (k >= 3) {
        const sway = Math.sin(time * 0.9 + si + k) * 4;
        for (let l = 0; l < 3; l++) {
          const dir = l % 2 ? 1 : -1;
          const len = between(r, 90, 170);
          const ang = dir * between(r, 0.5, 1.15);
          const lp: Pt[] = [[xb, y1], [xb + Math.sin(ang) * len * 0.5, y1 + len * 0.15 - 20 + sway], [xb + Math.sin(ang) * len, y1 + Math.cos(ang) * len * 0.55 + sway]];
          out.push(<Stroke key={`l${si}-${k}-${l}`} pts={lp} w={between(r, 10, 16)} p={easeOut(seg(p, 0.4 + k * 0.05 + l * 0.03, 0.6 + k * 0.05 + l * 0.03))} a={0.75 * mood.density} dry={0.3} seed={si + k + l} taper={[0.15, 0.8]} />);
        }
      }
    }
  });
  return (
    <g>
      <MoonRing cx={690} cy={560} r={210} p={seg(p, 0, 0.3)} />
      <Mist y={1100} count={3} seed="mb" alpha={0.5} />
      <g filter={`url(#${uid}-bleed)`}>{out}</g>
      <Seal x={860} y={1250} size={104} p={seg(p, 0.78, 0.92)} />
    </g>
  );
};

export const MoonBamboo: React.FC<MotifProps> = ({progress, mood, seed}) => (
  <InkScene uid={uidOf(seed)} mood={mood} seed={seed}>
    <Inner p={progress} seed={seed} />
  </InkScene>
);
