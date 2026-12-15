import React from 'react';
import {InkScene, Mist, Stroke, WashShape, makeRng, seg, uidOf, between, easeOut, easeInOut, ellipsePts, useInk} from '../ink';
import type {MotifProps} from '../types';
import {Seal} from './Seal';
import type {Pt} from '../ink';

const Inner: React.FC<{p: number; seed: string | number}> = ({p, seed}) => {
  const {uid, mood} = useInk();
  const r = makeRng(`id-${seed}`);
  const cols = 12;
  const rows = 4;
  const total = cols * rows;
  const shown = Math.round(total * easeInOut(seg(p, 0.1, 0.9)));
  const dots = Array.from({length: total}, (_, i) => {
    const c = i % cols;
    const row = Math.floor(i / cols);
    return {x: 168 + c * 68 + (r() - 0.5) * 14, y: 330 + row * 82 + (r() - 0.5) * 14, r: between(r, 8, 17), a: between(r, 0.55, 0.95)};
  });
  const pond: Pt[] = [[-60, 1010], [260, 990], [620, 1000], [1140, 985], [1140, 1500], [-60, 1500]];
  const dropTimes = Array.from({length: 9}, (_, j) => 0.1 + 0.8 * Math.pow(j / 9, 0.85));
  const drops = dropTimes.map((t0, j) => ({t0, x: 260 + ((j * 211) % 560) + (r() - 0.5) * 40}));
  return (
    <g>
      <defs>
        <linearGradient id={`${uid}-pond`} gradientUnits="userSpaceOnUse" x1="0" y1="990" x2="0" y2="1500">
          <stop offset="0" stopColor={`rgb(${mood.ink[0]},${mood.ink[1]},${mood.ink[2]})`} stopOpacity="0.1" />
          <stop offset="0.25" stopColor={`rgb(${mood.ink[0]},${mood.ink[1]},${mood.ink[2]})`} stopOpacity="0.3" />
          <stop offset="1" stopColor={`rgb(${mood.ink[0]},${mood.ink[1]},${mood.ink[2]})`} stopOpacity="0" />
        </linearGradient>
      </defs>
      <WashShape pts={pond} a={easeInOut(seg(p, 0, 0.25))} fill={`url(#${uid}-pond)`} filter="washSoft" />
      <g filter={`url(#${uid}-bleedS)`}>
        {Array.from({length: 7}, (_, i) => (
          <Stroke key={i} raw pts={[[120 + ((i * 97) % 400), 1060 + i * 46], [300 + ((i * 97) % 400) + i * 30, 1062 + i * 46 + (i % 2 ? 3 : -3)], [520 + ((i * 97) % 380), 1060 + i * 46]]} w={3.2} p={seg(p, 0.05 + i * 0.03, 0.3 + i * 0.03)} a={0.22} dry={0.6} seed={i} taper={[0.3, 0.5]} />
        ))}
      </g>
      <g filter={`url(#${uid}-bleedS)`}>
        {dots.slice(0, shown).map((d, i) => {
          const born = (i + 1) / total;
          const k = easeOut(seg(shown / total, born - 0.02, born + 0.03));
          return <circle key={i} cx={d.x} cy={d.y} r={d.r * (0.4 + 0.6 * k)} fill={`rgba(${mood.ink[0]},${mood.ink[1]},${mood.ink[2]},${d.a * k * mood.density})`} />;
        })}
      </g>
      <g filter={`url(#${uid}-bleed)`}>
        {drops.map((d, j) => {
          const u = (p - d.t0) / 0.11;
          const fall = u >= 0 && u < 1;
          const out: React.ReactNode[] = [];
          if (fall) {
            const y = 190 + (1000 - 190) * u * u;
            out.push(<ellipse key={`d${j}`} cx={d.x} cy={y} rx={9} ry={15 + u * 8} fill={`rgba(${mood.ink[0]},${mood.ink[1]},${mood.ink[2]},0.85)`} />);
          }
          const ru = (p - d.t0 - 0.11) / 0.2;
          if (ru > 0 && ru < 1) {
            for (let k = 0; k < 3; k++) {
              const kk = Math.max(0, ru - k * 0.14);
              if (kk <= 0) continue;
              const rx = 16 + easeOut(kk) * 190;
              out.push(<Stroke key={`r${j}-${k}`} raw pts={ellipsePts(d.x, 1010 + k * 3, rx, rx * 0.2, 0, 1)} w={4 - k} p={1} a={0.55 * (1 - ru) * (1 - k * 0.25) * mood.density} dry={0} seed={j + k} press={0.2} taper={[0.0, 0.0]} />);
            }
          }
          return <g key={j}>{out}</g>;
        })}
      </g>
      <Mist y={1000} count={2} seed="id" alpha={0.5} />
      <Seal x={880} y={1190} size={104} p={seg(p, 0.78, 0.92)} />
    </g>
  );
};

export const InkDropCount: React.FC<MotifProps> = ({progress, mood, seed}) => (
  <InkScene uid={uidOf(seed)} mood={mood} seed={seed}>
    <Inner p={progress} seed={seed} />
  </InkScene>
);
