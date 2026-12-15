import React from 'react';
import {easeOut, seg, useInk} from '../ink';
import {VERMILION} from '../theme';
import {THAI_FONT} from '../Subtitles';

/** Vermilion chop. Stamps in (small overshoot) at progress p. Text is knocked out of the red. */
export const Seal: React.FC<{x: number; y: number; size?: number; p: number; text?: string; rot?: number}> = ({
  x,
  y,
  size = 112,
  p,
  text = 'AION',
  rot = -4,
}) => {
  const {uid} = useInk();
  const t = seg(p, 0, 0.35);
  if (t <= 0) return null;
  const sc = 1 + (1 - easeOut(t)) * 0.28;
  const letters = text.length >= 4 ? [text.slice(0, 2), text.slice(2, 4)] : [text];
  const half = size / 2;
  return (
    <g transform={`translate(${x} ${y}) rotate(${rot}) scale(${sc})`} opacity={easeOut(t) * 0.94} style={{mixBlendMode: 'multiply'}}>
      <g filter={`url(#${uid}-seal)`}>
        <rect x={-half} y={-half} width={size} height={size} rx={5} fill={VERMILION} />
        <rect x={-half + 7} y={-half + 7} width={size - 14} height={size - 14} rx={2} fill="none" stroke="#f3e6c8" strokeWidth={3} />
        {letters.map((l, i) => (
          <text
            key={i}
            x={0}
            y={letters.length === 1 ? 14 : i === 0 ? -6 : 38}
            textAnchor="middle"
            fontFamily={THAI_FONT}
            fontWeight={600}
            fontSize={letters.length === 1 ? 44 : 40}
            letterSpacing={2}
            fill="#f3e6c8"
          >
            {l}
          </text>
        ))}
      </g>
    </g>
  );
};
