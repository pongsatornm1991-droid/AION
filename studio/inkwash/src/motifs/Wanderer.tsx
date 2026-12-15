import React from 'react';
import {Stroke, easeOut, seg, useInk} from '../ink';

/**
 * A tiny hooded traveller drawn with a few brush marks, holding a small lantern.
 * Local coordinates: feet at (0,0), ~100 units tall, facing right (flip mirrors).
 * The lantern is the clip's single warm accent.
 */
export const Wanderer: React.FC<{
  x: number;
  y: number;
  scale?: number;
  flip?: boolean;
  /** 0..1 appear / draw-on */
  p?: number;
  /** walk phase in steps (increase to animate) */
  step?: number;
  lantern?: boolean;
  glow?: number;
}> = ({x, y, scale = 1, flip = false, p = 1, step = 0, lantern = true, glow = 1}) => {
  const {uid, mood, time} = useInk();
  if (p <= 0.01) return null;
  const bob = -Math.abs(Math.sin(step * Math.PI)) * 1.6;
  const swing = Math.sin(step * Math.PI) * 4;
  const flicker = 0.85 + 0.15 * Math.sin(time * 7.3) * Math.sin(time * 3.1 + 1);
  const g = glow * mood.glow * flicker;
  const ink = `rgba(${mood.ink[0]},${mood.ink[1]},${mood.ink[2]},`;
  const a = easeOut(p);
  const sx = flip ? -scale : scale;
  return (
    <g transform={`translate(${x} ${y + bob * scale}) scale(${sx} ${scale})`} opacity={a}>
      {/* soft ground shadow */}
      <ellipse cx={0} cy={2} rx={30} ry={4} fill={`${ink}0.16)`} />
      <g filter={`url(#${uid}-bleedS)`}>
        {/* legs */}
        <Stroke raw pts={[[-4, -12], [-5 - swing * 0.5, 0]]} w={5} a={0.9} dry={0} seed={1} taper={[0, 0.3]} />
        <Stroke raw pts={[[5, -12], [6 + swing * 0.5, 0]]} w={5} a={0.9} dry={0} seed={2} taper={[0, 0.3]} />
        {/* cloak */}
        <path
          d="M-7 -74 C-22 -62 -27 -34 -29 -8 Q-1 -1 27 -8 C25 -34 20 -62 8 -74 Q0 -78 -7 -74Z"
          fill={`${ink}0.9)`}
        />
        <path d="M-2 -66 C-10 -48 -12 -28 -13 -10" stroke="rgba(247,240,224,0.22)" strokeWidth={2} fill="none" strokeLinecap="round" />
        {/* hood */}
        <path d="M-14 -72 Q-13 -100 2 -99 Q17 -96 13 -72 Q0 -66 -14 -72Z" fill={`${ink}1)`} />
        <path d="M4 -90 Q12 -88 11 -77 Q6 -80 3 -85Z" fill="rgba(247,240,224,0.14)" />
        {/* staff */}
        <Stroke raw pts={[[19, -88], [21, -40], [23, 0]]} w={3} a={0.85} dry={0} seed={4} taper={[0.1, 0.2]} />
        {lantern && <Stroke raw pts={[[15, -56], [29, -62], [40, -62]]} w={2.6} a={0.85} dry={0} seed={5} taper={[0.1, 0.1]} />}
      </g>
      {lantern && (
        <g transform={`translate(41 ${(-52 + Math.sin(time * 2.1) * 0.8).toFixed(2)})`}>
          <circle r={70 * g * seg(p, 0.3, 1)} fill={`url(#${uid}-glow)`} opacity={0.95} />
          <rect x={-4.5} y={-7} width={9} height={14} rx={2.5} fill="#e0461f" opacity={0.95} />
          <rect x={-2.2} y={-4} width={4.4} height={8} rx={2} fill="#ffe2a8" opacity={0.95} />
          <path d="M-5.5 -7 L0 -12 L5.5 -7Z" fill={`${ink}0.85)`} />
        </g>
      )}
    </g>
  );
};
