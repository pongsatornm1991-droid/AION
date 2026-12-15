export type MoodSpec = {
  /** paper base colour for beats of this mood */
  paper: string;
  /** ink rgb (warm black) */
  ink: [number, number, number];
  /** overall ink strength multiplier */
  density: number;
  /** mist opacity multiplier */
  mist: number;
  /** line wobble multiplier */
  tremor: number;
  /** lantern glow multiplier */
  glow: number;
  /** camera drift speed multiplier */
  drift: number;
};

export const MOODS: Record<string, MoodSpec> = {
  calm: {paper: '#efe6d0', ink: [24, 22, 18], density: 1, mist: 0.85, tremor: 0.6, glow: 1, drift: 1},
  tense: {paper: '#e4d9c2', ink: [14, 13, 12], density: 1.3, mist: 0.55, tremor: 1.5, glow: 0.8, drift: 0.7},
  hopeful: {paper: '#f3e9cf', ink: [30, 25, 18], density: 0.95, mist: 0.8, tremor: 0.5, glow: 1.35, drift: 1.1},
  open: {paper: '#f1ead9', ink: [32, 30, 26], density: 0.75, mist: 1, tremor: 0.4, glow: 1.2, drift: 0.9},
};

export const moodSpec = (m?: string): MoodSpec => MOODS[m ?? 'calm'] ?? MOODS.calm;

export const inkRgba = (m: MoodSpec, a: number): string =>
  `rgba(${m.ink[0]},${m.ink[1]},${m.ink[2]},${Math.max(0, Math.min(1, a)).toFixed(3)})`;

export const VERMILION = '#c8321f';
export const AMBER = '#f0a04a';
export const MIST = '#f7f0e0';

export const W = 1080;
export const H = 1920;
export const FPS = 30;
