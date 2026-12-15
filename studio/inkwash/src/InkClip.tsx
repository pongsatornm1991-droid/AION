import React, {useMemo} from 'react';
import {AbsoluteFill, Audio, Sequence, interpolate, interpolateColors, staticFile, useCurrentFrame} from 'remotion';
import {Paper, PaperTooth} from './paper';
import {Subtitles} from './Subtitles';
import {resolveMotif} from './motifs';
import {FreePainting} from './FreePainting';
import {sanitizePainting} from './sanitizeStrokes';
import {easeInOut, clamp01, makeRng} from './ink';
import {moodSpec} from './theme';
import type {Beat, ClipProps} from './types';

/** frames of overlap while one beat ink-dissolves into the next */
export const DISSOLVE = 26;

const Dissolve: React.FC<{id: string; t: number; mode: 'in' | 'out'; seed: number}> = ({id, t, mode, seed}) => {
  // threshold sweeps from "everything hidden" to "everything shown"
  const thr = 0.9 - 0.85 * easeInOut(t);
  const k = 9;
  const values = mode === 'in' ? `0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  ${k} 0 0 0 ${(-k * thr).toFixed(3)}` : `0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  ${-k} 0 0 0 ${(k * thr).toFixed(3)}`;
  return (
    <filter id={id} filterUnits="userSpaceOnUse" x="0" y="0" width="1080" height="1920" colorInterpolationFilters="sRGB">
      <feTurbulence type="fractalNoise" baseFrequency="0.0042 0.0030" numOctaves={4} seed={seed} result="n" />
      <feGaussianBlur in="n" stdDeviation="3" result="nb" />
      <feColorMatrix in="nb" type="matrix" values={values} result="m" />
      <feComposite in="SourceGraphic" in2="m" operator="in" />
    </filter>
  );
};

const BeatLayer: React.FC<{beat: Beat; index: number; seed: string; first: boolean; last: boolean}> = ({beat, index, seed, first, last}) => {
  const frame = useCurrentFrame();
  // AI-written stroke data is sanitised before use; an unusable painting falls back to the motif
  const safePainting = useMemo(() => sanitizePainting(beat.painting), [beat.painting]);
  const half = DISSOLVE / 2;
  const from = beat.start - (first ? 0 : half);
  const to = beat.start + beat.duration + (last ? 0 : half);
  if (frame < from || frame >= to) return null;
  const progress = clamp01((frame - from) / (to - from));
  const tIn = first ? 1 : clamp01((frame - from) / DISSOLVE);
  const tOut = last ? 0 : clamp01((frame - (to - DISSOLVE)) / DISSOLVE);
  const rr = makeRng(`${seed}-cam-${index}`);
  const spec = moodSpec(beat.mood);
  const dir = rr() < 0.5 ? -1 : 1;
  const sc = 1.02 + 0.045 * progress * spec.drift;
  const tx = dir * (progress - 0.5) * 46 * spec.drift;
  const ty = -(progress - 0.5) * 30 * spec.drift;
  const uid = `${seed}-${index}`;
  const Motif = resolveMotif(beat.motif);
  const useFree = !!safePainting;
  const idIn = `dis-in-${index}`;
  const idOut = `dis-out-${index}`;
  let filter: string | undefined;
  if (tIn < 1) filter = `url(#${idIn})`;
  else if (tOut > 0) filter = `url(#${idOut})`;
  return (
    <AbsoluteFill style={{filter}}>
      <svg width={0} height={0} style={{position: 'absolute'}}>
        <defs>
          {tIn < 1 && <Dissolve id={idIn} t={tIn} mode="in" seed={40 + index * 3} />}
          {tIn >= 1 && tOut > 0 && <Dissolve id={idOut} t={tOut} mode="out" seed={40 + (index + 1) * 3} />}
        </defs>
      </svg>
      <AbsoluteFill style={{transform: `translate(${tx.toFixed(2)}px,${ty.toFixed(2)}px) scale(${sc.toFixed(4)})`, transformOrigin: '50% 45%'}}>
        {useFree ? (
          <FreePainting painting={safePainting!} progress={(frame - beat.start) / Math.max(1, beat.duration - 18)} mood={beat.mood} seed={uid} />
        ) : (
          <Motif progress={progress} mood={beat.mood} seed={uid} />
        )}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const InkClip: React.FC<ClipProps> = ({beats, subtitles, seed, durationInFrames}) => {
  const frame = useCurrentFrame();
  // paper colour glides between the beats' moods
  const stops = beats.map((b) => b.start + b.duration / 2);
  const colors = beats.map((b) => moodSpec(b.mood).paper);
  const paper = beats.length > 1 ? interpolateColors(frame, stops, colors) : colors[0] ?? '#efe6d0';
  const dx = Math.sin(frame / 260) * 26;
  const dy = -frame * 0.012 + Math.cos(frame / 310) * 14;
  const endFade = interpolate(frame, [durationInFrames - 14, durationInFrames - 1], [0, 1], {extrapolateLeft: 'clamp'});
  return (
    <AbsoluteFill style={{background: paper}}>
      <Paper color={paper} dx={dx} dy={dy} />
      {beats.map((b, i) => (
        <BeatLayer key={b.id} beat={b} index={i} seed={seed} first={i === 0} last={i === beats.length - 1} />
      ))}
      <PaperTooth color={paper} />
      <AbsoluteFill style={{background: paper, opacity: endFade * 0.85}} />
      <Subtitles subtitles={subtitles} />
      {beats.map(
        (b) =>
          b.audio && (
            <Sequence key={`a-${b.id}`} from={b.start + (b.audioDelay ?? 0)} layout="none">
              <Audio src={staticFile(b.audio)} />
            </Sequence>
          ),
      )}
    </AbsoluteFill>
  );
};
