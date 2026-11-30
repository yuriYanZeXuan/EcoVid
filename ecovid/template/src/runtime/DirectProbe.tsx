import React, {useLayoutEffect, useRef} from 'react';
import {continueRender, delayRender, useCurrentFrame, useVideoConfig} from 'remotion';
import type {Narration} from './narration';
import {collectLayout} from './collect';
import {NarrationContext} from './timeline';

// Geometry-aware feedback probe. Rendered with imageFormat "none": every sampled
// frame logs the structured scene layout (boxes, stacking, styling) of all
// visible elements as one console line; check_direct.mjs collects the lines.

export const PROBE_PREFIX = '__ECOVID_PROBE__';

type ProbeProps = {narration: Narration | null; children: React.ReactNode};

export const ProbeCollector: React.FC<ProbeProps> = ({narration, children}) => {
  const frame = useCurrentFrame();
  const {width, height, fps} = useVideoConfig();
  const ref = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const handle = delayRender(`ib-probe-${frame}`);
    let done = false;
    const finish = () => {
      if (!done) {
        done = true;
        continueRender(handle);
      }
    };
    const run = () => {
      try {
        if (ref.current) {
          const snap = collectLayout(ref.current, width, height);
          console.log(PROBE_PREFIX + JSON.stringify({f: frame, t: Math.round((frame / fps) * 1000) / 1000, W: width, H: height, ...snap}));
        }
      } catch (err) {
        console.log(PROBE_PREFIX + JSON.stringify({f: frame, t: frame / fps, error: String(err)}));
      } finally {
        finish();
      }
    };
    const fonts = (document as Document & {fonts?: FontFaceSet}).fonts;
    (fonts ? fonts.ready : Promise.resolve()).then(() => setTimeout(run, 0), () => setTimeout(run, 0));
    return finish;
  }, [frame, width, height, fps]);

  return (
    <div ref={ref} style={{position: 'absolute', inset: 0}}>
      <NarrationContext.Provider value={narration}>{children}</NarrationContext.Provider>
    </div>
  );
};
