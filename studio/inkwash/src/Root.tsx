import React from 'react';
import {Composition} from 'remotion';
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

export const RemotionRoot: React.FC = () => (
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
);
