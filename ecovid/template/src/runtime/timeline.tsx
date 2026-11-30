import React, {createContext, useContext} from 'react';
import {Audio, Sequence, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {describeAnchors, type Narration} from './narration';

// Symbolic TTS timing binding: the agent schedules by anchor symbol
// ("s3", "hl:pivot"); the harness binds symbols to measured speech times.

export const NarrationContext = createContext<Narration | null>(null);

type BeatInfo = {at: string; from: number; durationInFrames: number};
const BeatContext = createContext<BeatInfo | null>(null);

export const useNarration = (): Narration => {
  const n = useContext(NarrationContext);
  if (!n) {
    throw new Error('Narration is missing: run c2v_check so the harness synthesizes public/narration.json.');
  }
  return n;
};

const sentenceIndex = (n: Narration, id: string): number => n.sentences.findIndex((s) => s.id === id);

// t(s_m, phi) = t_start + phi * (t_end - t_start); highlight anchors ignore phi.
export const anchorSeconds = (n: Narration, name: string, phi = 0): number => {
  if (name === 'end') {
    return n.duration;
  }
  const i = sentenceIndex(n, name);
  if (i >= 0) {
    const s = n.sentences[i];
    const p = Math.min(1, Math.max(0, phi));
    return s.start + p * (s.end - s.start);
  }
  if (name in n.anchors) {
    return n.anchors[name];
  }
  throw new Error(`Unknown anchor "${name}". Available anchors: ${describeAnchors(n)}.`);
};

// Absolute frame of an anchor (optionally at local progress phi within a sentence).
export const useAnchorFrame = (name: string, phi = 0): number => {
  const n = useNarration();
  const {fps} = useVideoConfig();
  return Math.round(anchorSeconds(n, name, phi) * fps);
};

// Frame offset of an anchor relative to the enclosing <Beat> (or the video start).
export const useAt = (name: string, phi = 0): number => {
  const abs = useAnchorFrame(name, phi);
  const beat = useContext(BeatContext);
  return abs - (beat ? beat.from : 0);
};

// Current beat window; progress runs 0 -> 1 across the beat.
export const useBeat = (): BeatInfo & {progress: number} => {
  const beat = useContext(BeatContext);
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const info = beat ?? {at: 'video', from: 0, durationInFrames};
  const progress = info.durationInFrames > 1 ? Math.min(1, Math.max(0, frame / (info.durationInFrames - 1))) : 1;
  return {...info, progress};
};

type BeatProps = {
  at: string;
  until?: string;
  children: React.ReactNode;
};

// Mounts children from sentence `at` until the next sentence anchor, or until
// the start of sentence `until` ("end" keeps them to the end of the video).
// Inside, useCurrentFrame() counts from the beat start.
export const Beat: React.FC<BeatProps> = ({at, until, children}) => {
  const n = useNarration();
  const {fps, durationInFrames} = useVideoConfig();
  const i = sentenceIndex(n, at);
  if (i < 0) {
    throw new Error(`<Beat at="${at}">: "${at}" is not a sentence anchor. Available anchors: ${describeAnchors(n)}.`);
  }
  const from = Math.round(n.sentences[i].start * fps);
  let stop: number;
  if (until === 'end') {
    stop = durationInFrames;
  } else if (until !== undefined) {
    const j = sentenceIndex(n, until);
    if (j < 0) {
      throw new Error(`<Beat until="${until}">: "${until}" is not a sentence anchor. Available anchors: ${describeAnchors(n)}.`);
    }
    if (j <= i) {
      throw new Error(`<Beat at="${at}" until="${until}">: until must name a later sentence.`);
    }
    stop = Math.round(n.sentences[j].start * fps);
  } else if (i + 1 < n.sentences.length) {
    stop = Math.round(n.sentences[i + 1].start * fps);
  } else {
    stop = durationInFrames;
  }
  const duration = Math.max(1, stop - from);
  return (
    <Sequence from={from} durationInFrames={duration} layout="none" name={`Beat ${at}`}>
      <BeatContext.Provider value={{at, from, durationInFrames: duration}}>{children}</BeatContext.Provider>
    </Sequence>
  );
};

// Plays the synthesized voiceover; the composition length follows its duration.
export const NarrationAudio: React.FC<{volume?: number}> = ({volume = 1}) => {
  const n = useNarration();
  return <Audio src={staticFile(n.audio)} volume={volume} />;
};
