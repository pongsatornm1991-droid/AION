import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import {loadFont} from '@remotion/google-fonts/Sarabun';
import type {Subtitle} from './types';

const {fontFamily} = loadFont('normal', {weights: ['500', '600'], subsets: ['thai', 'latin']});
export const THAI_FONT = `${fontFamily}, 'Leelawadee UI', Tahoma, sans-serif`;

/**
 * Burned-in Thai subtitles: cream text on a soft ink pill, lower third,
 * kept above the bottom 18% that platform UI covers.
 */
export const Subtitles: React.FC<{subtitles: Subtitle[]}> = ({subtitles}) => {
  const frame = useCurrentFrame();
  const cur = subtitles.find((s) => frame >= s.from && frame < s.to);
  if (!cur) return null;
  const fadeIn = interpolate(frame, [cur.from, cur.from + 6], [0, 1], {extrapolateRight: 'clamp'});
  const fadeOut = interpolate(frame, [cur.to - 5, cur.to], [1, 0], {extrapolateLeft: 'clamp'});
  const o = Math.min(fadeIn, fadeOut);
  const rise = (1 - fadeIn) * 10;
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <div
        style={{
          position: 'absolute',
          left: 70,
          right: 70,
          bottom: 1920 * 0.215,
          display: 'flex',
          justifyContent: 'center',
          opacity: o,
          transform: `translateY(${rise}px)`,
        }}
      >
        <div
          style={{
            maxWidth: 900,
            padding: '20px 40px 24px',
            borderRadius: 34,
            background: 'rgba(26,23,19,0.82)',
            boxShadow: '0 6px 30px rgba(30,20,8,0.28)',
            color: '#f8f1e1',
            fontFamily: THAI_FONT,
            fontWeight: 500,
            fontSize: 58,
            lineHeight: 1.38,
            textAlign: 'center',
            letterSpacing: 0.3,
            overflowWrap: 'break-word',
          }}
        >
          {cur.text}
        </div>
      </div>
    </AbsoluteFill>
  );
};
