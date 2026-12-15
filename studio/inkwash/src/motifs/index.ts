import type React from 'react';
import type {MotifProps} from '../types';
import {WandererMountains} from './WandererMountains';
import {ManyRoads} from './ManyRoads';
import {InkDropCount} from './InkDropCount';
import {BridgeGap} from './BridgeGap';
import {TreePruning} from './TreePruning';
import {MistLantern} from './MistLantern';
import {River} from './River';
import {MoonBamboo} from './MoonBamboo';
import {StonesBalance} from './StonesBalance';
import {SealOnly} from './SealOnly';

export const MOTIFS: Record<string, React.FC<MotifProps>> = {
  'wanderer-mountains': WandererMountains,
  'many-roads': ManyRoads,
  'ink-drop-count': InkDropCount,
  'bridge-gap': BridgeGap,
  'tree-pruning': TreePruning,
  'mist-lantern': MistLantern,
  river: River,
  'moon-bamboo': MoonBamboo,
  'stones-balance': StonesBalance,
  'seal-only': SealOnly,
};

/** Unknown motif names fall back to wanderer-mountains. */
export const resolveMotif = (name: string): React.FC<MotifProps> => MOTIFS[name] ?? WandererMountains;
