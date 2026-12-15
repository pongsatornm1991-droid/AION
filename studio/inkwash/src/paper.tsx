import React, {useMemo} from 'react';
import {AbsoluteFill} from 'remotion';
import {makeRng} from './ink';
import {H, W} from './theme';

const PAD = 70;

/** warm rice paper: tonal base, soft mottling, grain and long pale fibres */
export const Paper: React.FC<{color: string; dx: number; dy: number}> = ({color, dx, dy}) => {
  const fibres = useMemo(() => {
    const r = makeRng('paper-fibres');
    const out: {d: string; o: number; w: number; c: string}[] = [];
    for (let i = 0; i < 520; i++) {
      const x = r() * (W + PAD * 2);
      const y = r() * (H + PAD * 2);
      const len = 14 + r() * (i % 9 === 0 ? 120 : 46);
      const ang = r() * Math.PI * 2;
      const bend = (r() - 0.5) * len * 0.7;
      const x2 = x + Math.cos(ang) * len;
      const y2 = y + Math.sin(ang) * len;
      const mx = (x + x2) / 2 + Math.cos(ang + 1.57) * bend;
      const my = (y + y2) / 2 + Math.sin(ang + 1.57) * bend;
      const light = r() < 0.42;
      out.push({
        d: `M${x.toFixed(0)} ${y.toFixed(0)}Q${mx.toFixed(0)} ${my.toFixed(0)} ${x2.toFixed(0)} ${y2.toFixed(0)}`,
        o: light ? 0.25 + r() * 0.35 : 0.07 + r() * 0.16,
        w: 0.5 + r() * 1.1,
        c: light ? '#fffaf0' : '#a8946e',
      });
    }
    return out;
  }, []);
  return (
    <AbsoluteFill style={{background: color, overflow: 'hidden'}}>
      <div style={{position: 'absolute', left: -PAD, top: -PAD, width: W + PAD * 2, height: H + PAD * 2, transform: `translate(${dx.toFixed(1)}px,${dy.toFixed(1)}px)`, willChange: 'transform'}}>
        <svg width={W + PAD * 2} height={H + PAD * 2}>
          <defs>
            <filter id="paper-mott" x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
              <feTurbulence type="fractalNoise" baseFrequency="0.0045 0.0035" numOctaves={4} seed={5} result="n" />
              <feColorMatrix in="n" type="matrix" values="0 0 0 0 0.55  0 0 0 0 0.43  0 0 0 0 0.26  1.1 0 0 0 -0.34" />
            </filter>
            <filter id="paper-grain" x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
              <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves={3} seed={9} result="n" />
              <feColorMatrix in="n" type="matrix" values="0 0 0 0 0.45  0 0 0 0 0.35  0 0 0 0 0.2  2.6 0 0 0 -1.12" />
            </filter>
            <filter id="paper-relief" x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
              <feTurbulence type="fractalNoise" baseFrequency="0.035 0.05" numOctaves={3} seed={21} result="n" />
              <feDiffuseLighting in="n" lightingColor="#fff6e2" surfaceScale="1.6" diffuseConstant="1.05" result="l">
                <feDistantLight azimuth="235" elevation="62" />
              </feDiffuseLighting>
              <feColorMatrix in="l" type="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 0 0.9" />
            </filter>
            <radialGradient id="paper-light" cx="0.5" cy="0.42" r="0.75">
              <stop offset="0" stopColor="#fff9ea" stopOpacity="0.5" />
              <stop offset="0.6" stopColor="#fff9ea" stopOpacity="0" />
              <stop offset="1" stopColor="#6b5733" stopOpacity="0.22" />
            </radialGradient>
          </defs>
          <rect width="100%" height="100%" filter="url(#paper-relief)" style={{mixBlendMode: 'multiply'}} opacity="0.55" />
          <rect width="100%" height="100%" filter="url(#paper-mott)" opacity="0.5" />
          <g fill="none" strokeLinecap="round">
            {fibres.map((f, i) => (
              <path key={i} d={f.d} stroke={f.c} strokeWidth={f.w} opacity={f.o} />
            ))}
          </g>
          <rect width="100%" height="100%" filter="url(#paper-grain)" opacity="0.55" />
          <rect width="100%" height="100%" fill="url(#paper-light)" />
        </svg>
      </div>
    </AbsoluteFill>
  );
};

/** grain that sits ON TOP of the ink, so paper fibres show through washes (dry-brush feel) */
export const PaperTooth: React.FC<{color: string}> = ({color}) => (
  <AbsoluteFill style={{pointerEvents: 'none'}}>
    <svg width={W} height={H}>
      <defs>
        <filter id="tooth" x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
          <feTurbulence type="fractalNoise" baseFrequency="0.62" numOctaves={2} seed={31} result="n" />
          <feColorMatrix in="n" type="matrix" values="0 0 0 0 1  0 0 0 0 0.97  0 0 0 0 0.9  0 7 0 0 -4.1" />
        </filter>
        <radialGradient id="vig" cx="0.5" cy="0.5" r="0.78">
          <stop offset="0.6" stopColor="#4d3b1c" stopOpacity="0" />
          <stop offset="1" stopColor="#4d3b1c" stopOpacity="0.2" />
        </radialGradient>
      </defs>
      <rect width={W} height={H} filter="url(#tooth)" opacity="0.2" />
      <rect width={W} height={H} fill="url(#vig)" />
    </svg>
  </AbsoluteFill>
);
