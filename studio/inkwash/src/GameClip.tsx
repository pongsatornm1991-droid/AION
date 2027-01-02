import React from 'react';
import {AbsoluteFill, Audio, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {Subtitles, THAI_FONT} from './Subtitles';
import type {Subtitle} from './types';

const SURFACE = '#0f1115';
const TEXT = '#efefef';
const MUTED = '#9c9c9c';
const CELL = '#2a2f3a';
const HOLE = '#050608';
const SIDES = ['#e76624', '#338ced'];

type Cell = number[];
type Move = {cell: Cell; side: number; flipped: Cell[]; board: number[][]};
const COLUMNS = 'ABCDEFGH';
export type GameBeat = {start: number; duration: number; audio?: string; audioDelay?: number; scene: string; heading: string; pieces: number[][]; move?: Move | null};
export type GameClipProps = {
  durationInFrames: number;
  brand: string;
  name: string;
  board: {w: number; h: number; blocked: Cell[]};
  shape: Cell[];
  goal: string;
  k: number;
  line: Cell[];
  beats: GameBeat[];
  subtitles: Subtitle[];
};

const SIZE = 860;
const TOP = 420;
type Piece = {x: number; y: number; side: number; grow?: number; dy?: number; glow?: boolean; faded?: boolean};

export const GameClip: React.FC<GameClipProps> = ({brand, name, board, shape, goal, k, line, beats, subtitles}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const beat = [...beats].reverse().find((b) => frame >= b.start) ?? beats[0];
  const local = frame - beat.start;
  const pop = spring({frame: local, fps, config: {damping: 200}});
  const cell = SIZE / Math.max(board.w, board.h);
  const left = (1080 - cell * board.w) / 2;
  const top = TOP + (SIZE - cell * board.h) / 2;
  const holes = new Set(board.blocked.map(([x, y]) => `${x},${y}`));
  const midY = [...Array(board.h).keys()].sort((a, b) => Math.abs(a - (board.h - 1) / 2) - Math.abs(b - (board.h - 1) / 2))
    .find((y) => ![...Array(board.w).keys()].some((x) => holes.has(`${x},${y}`))) ?? 0;
  const midX = Math.max(0, Math.floor(board.w / 2) - 1);

  let pieces: Piece[] = [];
  const marks: React.ReactNode[] = [];
  const at = (x: number, y: number) => ({cx: left + x * cell + cell / 2, cy: top + y * cell + cell / 2});
  const onBoard: Piece[] = (beat.pieces ?? []).map(([x, y, side]) => ({x, y, side}));

  if (beat.scene === 'goal') {
    let want: Cell[] = goal === 'shape' ? shape : goal === 'line' ? [...Array(k).keys()].map((i) => [i, 0]) : [];
    const wide = Math.max(0, ...want.map((c) => c[0])) + 1;
    const tall = Math.max(0, ...want.map((c) => c[1])) + 1;
    const ox = Math.floor((board.w - wide) / 2);
    const oy = goal === 'line' ? midY : Math.floor((board.h - tall) / 2);
    pieces = want.map(([x, y], i) => ({x: x + ox, y: y + oy, side: 0, glow: true,
      grow: spring({frame: local - 20 - i * 8, fps, config: {damping: 200}})}));
    if (!want.length) pieces = [[0, 0, 0], [1, 0, 0], [2, 0, 0], [0, 1, 1]].map(([x, y, side]) => ({x: x + midX - 1, y: y + midY, side}));
  } else if (beat.scene === 'flip' || beat.scene === 'remove') {
    const placed = local > beat.duration * 0.35;
    const turned = local > beat.duration * 0.6;
    pieces = [{x: midX - 1 < 0 ? 0 : midX - 1, y: midY, side: 0}];
    const base = pieces[0].x;
    if (!(turned && beat.scene === 'remove')) pieces.push({x: base + 1, y: midY, side: turned ? 0 : 1, glow: turned});
    if (placed) pieces.push({x: base + 2, y: midY, side: 0, grow: spring({frame: local - beat.duration * 0.35, fps, config: {damping: 200}})});
  } else if (beat.scene === 'gravity') {
    const t = interpolate(local, [10, beat.duration * 0.6], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
    let floor = board.h - 1;
    while (holes.has(`${midX},${floor}`)) floor -= 1;
    pieces = [{x: midX, y: floor, side: 0, dy: -(1 - t * t) * floor * cell}];
  } else if (beat.scene === 'wrap') {
    pieces = [{x: 0, y: midY, side: 0, glow: true}, {x: board.w - 1, y: midY, side: 0, glow: true}];
    const a = at(0, midY);
    const b = at(board.w - 1, midY);
    marks.push(<g key="wrap" stroke={SIDES[0]} strokeWidth={10} fill="none" strokeLinecap="round" opacity={pop}>
      <path d={`M${a.cx - cell * 0.5} ${a.cy} h-70 m22 -22 l-22 22 l22 22`} />
      <path d={`M${b.cx + cell * 0.5} ${b.cy} h70 m-22 -22 l22 22 l-22 22`} />
    </g>);
  } else if (beat.scene === 'adjacent') {
    const x = midX;
    pieces = [{x, y: midY, side: 0}];
    [[1, 0], [-1, 0], [0, 1], [0, -1]].forEach(([dx, dy]) => {
      const p = at(x + dx, midY + dy);
      marks.push(<path key={`${dx}${dy}`} d={`M${p.cx - 24} ${p.cy - 24} l48 48 m0 -48 l-48 48`} stroke="#eb6263" strokeWidth={10} strokeLinecap="round" opacity={pop} />);
    });
  } else if (beat.scene === 'move' && beat.move) {
    const move = beat.move;
    const placed = local > fps * 0.6;
    const turned = local > fps * 1.5;
    const before = beat.pieces;
    const shown = turned ? move.board : placed ? [...before, [move.cell[0], move.cell[1], move.side]] : before;
    pieces = shown.map(([x, y, side]) => {
      const fresh = placed && x === move.cell[0] && y === move.cell[1];
      const changed = turned && move.flipped.some((c) => c[0] === x && c[1] === y);
      return {x, y, side, glow: fresh || changed, grow: fresh ? spring({frame: local - fps * 0.6, fps, config: {damping: 14}, durationInFrames: 14}) : 1};
    });
    const target = at(move.cell[0], move.cell[1]);
    marks.push(<rect key="target" x={target.cx - cell / 2 + 5} y={target.cy - cell / 2 + 5} width={cell - 10} height={cell - 10} rx={18} fill="none"
      stroke={SIDES[move.side]} strokeWidth={8} opacity={0.5 + 0.5 * Math.sin(frame / 5)} />);
  } else if (beat.scene === 'win') {
    const wins = new Set(line.map(([x, y]) => `${x},${y}`));
    pieces = onBoard.map((p) => {
      const won = wins.has(`${p.x},${p.y}`);
      return {...p, glow: won, faded: wins.size > 0 && !won, grow: won ? 1 + 0.08 * Math.sin(frame / 4) : 1};
    });
  } else {
    pieces = onBoard;
  }

  return (
    <AbsoluteFill style={{background: SURFACE, fontFamily: THAI_FONT}}>
      <div style={{position: 'absolute', left: 70, right: 70, top: 110, color: MUTED, fontSize: 32, letterSpacing: 3}}>{brand} · {name}</div>
      <div style={{position: 'absolute', left: 60, right: 60, top: 190, color: TEXT, fontSize: 96, fontWeight: 600, textAlign: 'center',
        opacity: pop, transform: `translateY(${(1 - pop) * 24}px)`}}>{beat.heading}</div>
      <svg width={1080} height={1920} style={{position: 'absolute'}}>
        {[...Array(board.h).keys()].map((y) => [...Array(board.w).keys()].map((x) => (
          <rect key={`${x},${y}`} x={left + x * cell + 5} y={top + y * cell + 5} width={cell - 10} height={cell - 10} rx={18}
            fill={holes.has(`${x},${y}`) ? HOLE : CELL} />
        )))}
        {[...Array(board.w).keys()].map((x) => (
          <text key={`c${x}`} x={left + x * cell + cell / 2} y={top - 12} textAnchor="middle" fontSize={36} fontWeight={600} fill={MUTED}>{COLUMNS[x]}</text>
        ))}
        {beat.scene === 'wrap' ? null : [...Array(board.h).keys()].map((y) => (
          <text key={`r${y}`} x={left - 28} y={top + y * cell + cell / 2 + 13} textAnchor="middle" fontSize={36} fontWeight={600} fill={MUTED}>{y + 1}</text>
        ))}
        {pieces.map((p, i) => {
          const c = at(p.x, p.y);
          const r = cell * 0.36 * (p.grow ?? 1);
          return (
            <g key={`${p.x},${p.y},${i}`} opacity={p.faded ? 0.25 : 1} transform={`translate(0 ${p.dy ?? 0})`}>
              {p.glow ? <circle cx={c.cx} cy={c.cy} r={r * 1.22} fill="none" stroke={TEXT} strokeWidth={7} /> : null}
              <circle cx={c.cx} cy={c.cy} r={Math.max(0, r)} fill={SIDES[p.side]} />
            </g>
          );
        })}
        {marks}
      </svg>
      {beats.map((b, i) => (b.audio ? (
        <Sequence key={i} from={b.start + (b.audioDelay ?? 0)} durationInFrames={b.duration - (b.audioDelay ?? 0)}>
          <Audio src={staticFile(b.audio)} />
        </Sequence>
      ) : null))}
      <Subtitles subtitles={subtitles} />
    </AbsoluteFill>
  );
};
