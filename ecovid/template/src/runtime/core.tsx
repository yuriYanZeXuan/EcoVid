import React from 'react';
import katex from 'katex';
import 'katex/dist/katex.min.css';
import {AbsoluteFill, Easing, interpolate} from 'remotion';
import {theme} from '../theme';

export const WIDTH = 1280;
export const HEIGHT = 720;

export const FONT_STACK = theme.font;

export const clamp01 = (x: number): number => Math.min(1, Math.max(0, x));

const curve = (fn: (t: number) => number) => (t: number): number => fn(clamp01(t));
const outCubic = curve(Easing.bezier(0.33, 1, 0.68, 1));
const inCubic = curve(Easing.bezier(0.32, 0, 0.67, 0));
const inOutCubic = curve(Easing.bezier(0.65, 0, 0.35, 1));

// Smooth 0 -> 1 easing of a (possibly unclamped) progress value: ease(t) is ease.outCubic(t).
export const ease = Object.assign((t: number): number => outCubic(t), {outCubic, inCubic, inOutCubic});

// Eased 0 -> 1 ramp between two frames.
export const ramp = (frame: number, start: number, duration: number): number =>
  ease(interpolate(frame, [start, start + Math.max(1, duration)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  }));

type CanvasProps = {
  bg?: string;
  color?: string;
  fontFamily?: string;
  style?: React.CSSProperties;
  children?: React.ReactNode;
};

// Full-frame stage. The probe reads data-canvas to know the base background.
export const Canvas: React.FC<CanvasProps> = ({bg = theme.bg, color = theme.fg, fontFamily = theme.font, style, children}) => (
  <AbsoluteFill data-canvas="1" style={{background: bg, color, fontFamily, overflow: 'hidden', ...style}}>
    {children}
  </AbsoluteFill>
);

type ElProps = {
  id?: string;
  name?: string;
  x?: number;
  y?: number;
  w?: number;
  h?: number;
  opacity?: number;
  style?: React.CSSProperties;
  children?: React.ReactNode;
};

// Named div; the name (id or name) appears in check reports. x/y/w/h, when given, position it absolutely.
export const El: React.FC<ElProps> = ({id, name, x, y, w, h, opacity, style, children}) => {
  const placed = x !== undefined || y !== undefined;
  return (
    <div
      data-el={id ?? name}
      style={{
        ...(placed ? {position: 'absolute' as const, left: x, top: y, width: w, height: h, boxSizing: 'border-box' as const} : {}),
        opacity,
        ...style,
      }}
    >
      {children}
    </div>
  );
};

type TexProps = {
  tex?: string;
  children?: React.ReactNode;
  display?: boolean;
  size?: number;
  color?: string;
  name?: string;
  style?: React.CSSProperties;
};

// KaTeX formula (<Tex>{latex}</Tex> or <Tex tex={latex} />) rendered as HTML so the probe can measure it like text.
export const Tex: React.FC<TexProps> = ({tex, children, display = false, size, color, name, style}) => {
  const src = tex ?? React.Children.toArray(children).map((c) => (typeof c === 'string' || typeof c === 'number' ? String(c) : '')).join('');
  const html = katex.renderToString(src, {displayMode: display, throwOnError: false, output: 'html', strict: 'ignore'});
  return (
    <span
      data-tex="1"
      data-src={src}
      data-el={name}
      style={{display: display ? 'block' : 'inline-block', fontSize: size, color, lineHeight: 1.2, ...style}}
      dangerouslySetInnerHTML={{__html: html}}
    />
  );
};
