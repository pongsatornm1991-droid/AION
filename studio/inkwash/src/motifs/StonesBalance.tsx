import React from 'react';
import {InkScene, Mist, Stroke, WashShape, ellipsePts, seg, uidOf, easeInOut, easeOut, useInk} from '../ink';
import type {Pt} from '../ink';
import type {MotifProps} from '../types';
import {Seal} from './Seal';

const Inner: React.FC<{p: number; seed: string | number}> = ({p}) => {
  const {uid, mood, time} = useInk();
  const stones = [
    {cx: 540, cy: 1250, rx: 150, ry: 62, a: 0.88},
    {cx: 552, cy: 1160, rx: 112, ry: 48, a: 0.8},
    {cx: 530, cy: 1090, rx: 80, ry: 36, a: 0.72},
    {cx: 540, cy: 1038, rx: 52, ry: 26, a: 0.66},
    {cx: 538, cy: 996, rx: 30, ry: 17, a: 0.6},
  ];
  const water: Pt[] = [[-60, 1290], [400, 1275], [1140, 1285], [1140, 1520], [-60, 1520]];
  return (
    <g>
      <WashShape pts={water} a={0.16 * mood.density * easeInOut(seg(p, 0, 0.2))} filter="washSoft" />
      <g filter={`url(#${uid}-bleedS)`}>
        {[0, 1, 2].map((k) => {
          const u = ((time * 0.12 + k / 3) % 1);
          return <Stroke key={k} raw pts={ellipsePts(540, 1290, 190 + u * 280, (190 + u * 280) * 0.13)} w={3} a={0.35 * (1 - u) * seg(p, 0.1, 0.3)} dry={0} seed={k} press={0.1} taper={[0, 0]} />;
        })}
      </g>
      <g filter={`url(#${uid}-bleed)`}>
        {stones.map((st, i) => {
          const rv = easeOut(seg(p, 0.12 + i * 0.13, 0.26 + i * 0.13));
          const lift = (1 - rv) * 40;
          return (
            <g key={i} transform={`translate(0 ${-lift})`} opacity={rv}>
              <ellipse cx={st.cx} cy={st.cy} rx={st.rx} ry={st.ry} fill={`rgba(${mood.ink[0]},${mood.ink[1]},${mood.ink[2]},${(st.a * 0.55 * mood.density).toFixed(2)})`} />
              <Stroke raw pts={ellipsePts(st.cx, st.cy, st.rx, st.ry, 0.5, 1.1)} w={5} a={0.9 * mood.density} dry={0.5} seed={i} taper={[0.2, 0.4]} />
              <Stroke raw pts={ellipsePts(st.cx, st.cy + 4, st.rx * 0.8, st.ry * 0.6, 0.1, 0.4)} w={3} a={0.3} dry={0.8} seed={i + 4} taper={[0.2, 0.5]} />
            </g>
          );
        })}
      </g>
      <Mist y={1330} count={2} seed="sb" alpha={0.4} />
      <Seal x={850} y={980} size={100} p={seg(p, 0.82, 0.96)} />
    </g>
  );
};

export const StonesBalance: React.FC<MotifProps> = ({progress, mood, seed}) => (
  <InkScene uid={uidOf(seed)} mood={mood} seed={seed}>
    <Inner p={progress} seed={seed} />
  </InkScene>
);
