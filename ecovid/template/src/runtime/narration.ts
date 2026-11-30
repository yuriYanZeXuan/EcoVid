import {staticFile} from 'remotion';

// Written by `python -m core.tts` into public/narration.json. Times are seconds.
export type NarrationSentence = {
  id: string;
  text: string;
  start: number;
  end: number;
};

export type NarrationWord = {
  text: string;
  start: number;
  end: number;
};

export type Narration = {
  version: number;
  audio: string;
  duration: number;
  lang: string;
  voice: string;
  anchors: Record<string, number>;
  sentences: NarrationSentence[];
  words?: NarrationWord[];
};

export const NARRATION_FILE = 'narration.json';

export const loadNarration = async (): Promise<Narration | null> => {
  try {
    const res = await fetch(staticFile(NARRATION_FILE));
    if (!res.ok) {
      return null;
    }
    return (await res.json()) as Narration;
  } catch {
    return null;
  }
};

export const sentenceIds = (n: Narration): string[] => n.sentences.map((s) => s.id);

export const anchorNames = (n: Narration): string[] => Object.keys(n.anchors);

export const describeAnchors = (n: Narration): string => {
  const ids = sentenceIds(n);
  const hl = anchorNames(n).filter((a) => a.startsWith('hl:'));
  const range = ids.length ? `${ids[0]}..${ids[ids.length - 1]}` : '(none)';
  return hl.length ? `${range}, ${hl.join(', ')}` : range;
};
