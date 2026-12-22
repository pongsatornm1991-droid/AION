import React from 'react';
import {AbsoluteFill, Audio, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {Subtitles, THAI_FONT} from './Subtitles';
import type {Subtitle} from './types';

// Palette: the data-viz reference, dark surface; series blue then orange.
const SURFACE = '#0f1115';
const TEXT = '#efefef';
const MUTED = '#9c9c9c';
const GRID = 'rgba(255,255,255,0.09)';
const SERIES = ['#338ced', '#e76624'];

export type DataBeat = {start: number; duration: number; audio?: string; audioDelay?: number; big: {value: string; label: string}};
export type DataClipProps = {
  durationInFrames: number;
  brand: string;
  chart: {title: string; unit: string; source: string; xLabels: string[]; series: {name: string; values: number[]}[]};
  beats: DataBeat[];
  subtitles: Subtitle[];
};

const W = 1080;
const PLOT = {left: 120, right: 110, top: 760, height: 520};

const niceTicks = (lo: number, hi: number): number[] => {
  const span = hi - lo || 1;
  const raw = span / 4;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const out = [Math.floor(lo / step) * step];
  while (out[out.length - 1] < hi) out.push(out[out.length - 1] + step);
  return out;
};
const label = (v: number) => (Math.abs(v) >= 100 ? v.toFixed(0) : Number.isInteger(v) ? String(v) : v.toFixed(1));

export const DataClip: React.FC<DataClipProps> = ({durationInFrames, brand, chart, beats, subtitles}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const n = chart.xLabels.length;
  const all = chart.series.flatMap((s) => s.values);
  const zero = chart.unit !== 'ppm';
  const ticks = niceTicks(zero ? 0 : Math.min(...all), Math.max(...all));
  const lo = ticks[0];
  const hi = ticks[ticks.length - 1];
  const x = (i: number) => PLOT.left + ((W - PLOT.left - PLOT.right) * i) / (n - 1);
  const y = (v: number) => PLOT.top + PLOT.height * (1 - (v - lo) / (hi - lo));
  const draw = interpolate(frame, [20, durationInFrames * 0.72], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const beat = [...beats].reverse().find((b) => frame >= b.start) ?? beats[0];
  const pop = spring({frame: frame - beat.start, fps, config: {damping: 200}});
  const scan = (frame * 6) % 2200;

  return (
    <AbsoluteFill style={{background: SURFACE, fontFamily: THAI_FONT}}>
      <AbsoluteFill
        style={{
          backgroundImage: `linear-gradient(${GRID} 1px, transparent 1px), linear-gradient(90deg, ${GRID} 1px, transparent 1px)`,
          backgroundSize: '90px 90px',
          backgroundPosition: `0px ${-(frame * 0.6) % 90}px`,
          opacity: 0.55,
        }}
      />
      <div style={{position: 'absolute', left: 0, right: 0, top: scan - 260, height: 260, background: 'linear-gradient(transparent, rgba(51,140,237,0.10), transparent)'}} />
      <div style={{position: 'absolute', left: 70, right: 70, top: 130, color: MUTED, fontSize: 34, letterSpacing: 3}}>{brand}</div>
      <div style={{position: 'absolute', left: 70, right: 70, top: 184, color: TEXT, fontSize: 62, fontWeight: 600, lineHeight: 1.3}}>{chart.title}</div>

      <div style={{position: 'absolute', left: 70, right: 70, top: 390, opacity: pop, transform: `translateY(${(1 - pop) * 26}px)`}}>
        <div style={{color: TEXT, fontSize: 176, fontWeight: 600, lineHeight: 1.05, textShadow: '0 0 40px rgba(51,140,237,0.45)'}}>{beat.big.value}</div>
        <div style={{color: MUTED, fontSize: 38}}>{beat.big.label}</div>
      </div>

      <svg width={W} height={1920} style={{position: 'absolute'}}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PLOT.left} x2={W - PLOT.right} y1={y(t)} y2={y(t)} stroke="rgba(255,255,255,0.14)" strokeWidth={1} />
            <text x={PLOT.left - 14} y={y(t) + 9} fill={MUTED} fontSize={28} textAnchor="end">{label(t)}</text>
          </g>
        ))}
        {[0, n - 1].map((i) => (
          <text key={i} x={x(i)} y={PLOT.top + PLOT.height + 46} fill={MUTED} fontSize={28} textAnchor="middle">{chart.xLabels[i]}</text>
        ))}
        <clipPath id="reveal">
          <rect x={0} y={0} width={PLOT.left + (W - PLOT.left - PLOT.right) * draw + 2} height={1920} />
        </clipPath>
        {chart.series.map((s, si) => (
          <g key={s.name}>
            <polyline clipPath="url(#reveal)" fill="none" stroke={SERIES[si]} strokeWidth={7} strokeLinejoin="round" strokeLinecap="round"
              points={s.values.map((v, i) => `${x(i)},${y(v)}`).join(' ')} style={{filter: `drop-shadow(0 0 12px ${SERIES[si]})`}} />
            {(() => {
              const pos = draw * (n - 1);
              const i = Math.min(n - 2, Math.floor(pos));
              const v = s.values[i] + (s.values[i + 1] - s.values[i]) * (pos - i);
              return <circle cx={x(pos)} cy={y(v)} r={12} fill={SERIES[si]} stroke={SURFACE} strokeWidth={4} />;
            })()}
          </g>
        ))}
        {chart.series.length > 1 &&
          chart.series.map((s, si) => (
            <g key={`legend-${s.name}`}>
              <rect x={PLOT.left + si * 190} y={PLOT.top - 62} width={34} height={8} rx={4} fill={SERIES[si]} />
              <text x={PLOT.left + si * 190 + 48} y={PLOT.top - 50} fill={TEXT} fontSize={32}>{s.name}</text>
            </g>
          ))}
        <text x={W - PLOT.right} y={PLOT.top - 50} fill={MUTED} fontSize={28} textAnchor="end">{chart.unit}</text>
        <text x={PLOT.left - 40} y={PLOT.top + PLOT.height + 98} fill={MUTED} fontSize={26}>{`ข้อมูล: ${chart.source}`}</text>
      </svg>

      <Subtitles subtitles={subtitles} />
      {beats.map(
        (b, i) =>
          b.audio && (
            <Sequence key={i} from={b.start + (b.audioDelay ?? 0)} layout="none">
              <Audio src={staticFile(b.audio)} />
            </Sequence>
          ),
      )}
    </AbsoluteFill>
  );
};
