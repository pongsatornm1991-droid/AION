import React from 'react';
import {InkScene, Mist, Stroke, circlePts, seg, uidOf, easeOut, useInk} from '../ink';
import type {MotifProps} from '../types';
import {Seal} from './Seal';

const Inner: React.FC<{p: number; seed: string | number}> = ({p}) => {
  const {uid, mood, seed: s} = useInk();
  return (
    <g>
      <g filter={`url(#${uid}-bleed)`}>
        <Stroke raw pts={circlePts(540, 820, 250, 0.02, 0.94, 1, s)} w={38} p={easeOut(seg(p, 0.05, 0.6))} a={0.85 * mood.density} dry={0.85} seed={s} taper={[0.1, 0.5]} press={0.6} />
      </g>
      <Mist y={1000} count={2} seed="so" alpha={0.4} />
      <Seal x={540} y={880} size={150} p={seg(p, 0.55, 0.75)} />
    </g>
  );
};

export const SealOnly: React.FC<MotifProps> = ({progress, mood, seed}) => (
  <InkScene uid={uidOf(seed)} mood={mood} seed={seed}>
    <Inner p={progress} seed={seed} />
  </InkScene>
);
