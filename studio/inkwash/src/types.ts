import type {PaintingSpec} from './sanitizeStrokes';

export type Subtitle = {text: string; from: number; to: number};

export type Beat = {
  id: string;
  motif: string;
  mood: string;
  narration: string;
  /** first frame of the beat (audio of the beat begins at start + audioDelay) */
  start: number;
  duration: number;
  audio?: string;
  audioDelay?: number;
  painting?: PaintingSpec | null;
};

export type ClipProps = {
  title: string;
  seed: string;
  durationInFrames: number;
  beats: Beat[];
  subtitles: Subtitle[];
  /** show a vermilion AION seal on beats that ask for it */
  sealText: string;
};

export type MotifProps = {
  progress: number;
  mood: string;
  seed: string | number;
};
