import React from 'react';
import {Composition} from 'remotion';
import {DataClip, DataClipProps} from './DataClip';
import {GameClip, GameClipProps} from './GameClip';
import {InkClip} from './InkClip';
import type {ClipProps} from './types';
import {FPS, H, W} from './theme';

const defaultProps: ClipProps = {
  title: 'AION ink clip',
  seed: 'demo',
  durationInFrames: 300,
  sealText: 'AION',
  subtitles: [{text: 'ตัวอย่างคำบรรยาย', from: 20, to: 140}],
  beats: [
    {id: 'b0', motif: 'wanderer-mountains', mood: 'calm', narration: '', start: 0, duration: 150},
    {id: 'b1', motif: 'many-roads', mood: 'tense', narration: '', start: 150, duration: 150},
  ],
};

const dataDefaults: DataClipProps = {
  durationInFrames: 300,
  brand: 'NIMIT · AI',
  chart: {title: 'ตัวอย่าง', unit: '%', source: 'demo', xLabels: ['2020', '2025'], series: [{name: 'โลก', values: [1, 2]}]},
  beats: [{start: 0, duration: 300, big: {value: '2', label: 'demo'}}],
  subtitles: [],
};

const gameDefaults: GameClipProps = {
  durationInFrames: 300, brand: 'NIMIT · AI', name: 'demo', board: {w: 5, h: 5, blocked: []}, shape: [], goal: 'line', k: 3,
  replay: {moves: [{cell: [0, 0], side: 0, flipped: [], board: [[0, 0, 0]]}], winner: 0, line: []},
  beats: [{start: 0, duration: 300, scene: 'hook', heading: 'demo'}], subtitles: [],
};

export const RemotionRoot: React.FC = () => (
  <>
  <Composition
    id="InkClip"
    component={InkClip}
    width={W}
    height={H}
    fps={FPS}
    durationInFrames={defaultProps.durationInFrames}
    defaultProps={defaultProps}
    calculateMetadata={({props}) => ({durationInFrames: Math.max(30, Math.round(props.durationInFrames))})}
  />
  <Composition
    id="GameClip"
    component={GameClip}
    width={W}
    height={H}
    fps={FPS}
    durationInFrames={gameDefaults.durationInFrames}
    defaultProps={gameDefaults}
    calculateMetadata={({props}) => ({durationInFrames: Math.max(30, Math.round(props.durationInFrames))})}
  />
  <Composition
    id="DataClip"
    component={DataClip}
    width={W}
    height={H}
    fps={FPS}
    durationInFrames={dataDefaults.durationInFrames}
    defaultProps={dataDefaults}
    calculateMetadata={({props}) => ({durationInFrames: Math.max(30, Math.round(props.durationInFrames))})}
  />
  </>
);
