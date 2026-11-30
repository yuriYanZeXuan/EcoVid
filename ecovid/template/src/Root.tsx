import React from 'react';
import {Composition, type CalculateMetadataFunction} from 'remotion';
import * as DirectModule from './Direct';
import {ProbeCollector} from './runtime/DirectProbe';
import {loadNarration, type Narration} from './runtime/narration';
import {NarrationContext} from './runtime/timeline';

export const WIDTH = 1280;
export const HEIGHT = 720;
export const FPS = 30;

type DirectProps = {
  narration: Narration | null;
  // Set by the harness when Direct.tsx is scheduled with runtime/timeline anchors.
  useNarrationDuration?: boolean;
};

type DirectExports = {
  Direct?: React.FC;
  default?: React.FC;
  directDurationSeconds?: number;
};

const mod = DirectModule as unknown as DirectExports;
const Direct: React.FC = mod.Direct ?? mod.default ?? (() => null);

// Narration-bound videos last narration.duration + 1 s; Direct.tsx files that
// export directDurationSeconds (manual timing) keep their authored length.
export const directMetadata: CalculateMetadataFunction<DirectProps> = async ({props}) => {
  const narration = props.narration ?? (await loadNarration());
  const narrated = narration ? narration.duration + 1 : 10;
  const authored = mod.directDurationSeconds;
  const seconds = props.useNarrationDuration || typeof authored !== 'number' ? narrated : Math.max(1, authored);
  return {
    durationInFrames: Math.max(1, Math.ceil(seconds * FPS)),
    props: {...props, narration},
  };
};

const DirectComposition: React.FC<DirectProps> = ({narration}) => (
  <NarrationContext.Provider value={narration}>
    <Direct />
  </NarrationContext.Provider>
);

const DirectProbeComposition: React.FC<DirectProps> = ({narration}) => (
  <ProbeCollector narration={narration}>
    <Direct />
  </ProbeCollector>
);

export const RemotionRoot: React.FC = () => (
  <>
    <Composition
      id="Direct"
      component={DirectComposition}
      width={WIDTH}
      height={HEIGHT}
      fps={FPS}
      durationInFrames={FPS * 10}
      defaultProps={{narration: null, useNarrationDuration: false}}
      calculateMetadata={directMetadata}
    />
    <Composition
      id="DirectProbe"
      component={DirectProbeComposition}
      width={WIDTH}
      height={HEIGHT}
      fps={FPS}
      durationInFrames={FPS * 10}
      defaultProps={{narration: null, useNarrationDuration: false}}
      calculateMetadata={directMetadata}
    />
  </>
);
