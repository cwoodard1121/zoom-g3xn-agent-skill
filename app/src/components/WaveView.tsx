// A DI and its take on a quiet inset, lined up: the DI in grey on top, the take in the accent below, with the
// DI's footswitch marks and the stomps a measure replayed. Each track is scaled to its own peak.
// It draws once per change and never animates.
import { useCallback, useEffect, useRef } from "react";
import type { LmEnvelope, LmWave } from "../api";

/** Draws on a glass canvas `w` by `h` CSS pixels. `ink` reads a CSS variable: "--vfd". */
export type Paint = (g: CanvasRenderingContext2D, w: number, h: number, ink: (name: string) => string) => void;

/** A canvas that paints again whenever its size or `paint` changes. The bitmap follows the
 * canvas's CSS size times the screen's pixel ratio, so its CSS must set a width and a height. */
export function useGlass(paint: Paint) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const draw = () => {
      const w = c.clientWidth, h = c.clientHeight;
      const g = c.getContext("2d");
      if (!w || !h || !g) return;
      const dpr = window.devicePixelRatio || 1;
      c.width = Math.round(w * dpr);              // also clears it
      c.height = Math.round(h * dpr);
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      const css = getComputedStyle(c);
      paint(g, w, h, (name) => css.getPropertyValue(name).trim());
    };
    const watch = new ResizeObserver(draw);     // it also calls draw once at the start
    watch.observe(c);
    return () => watch.disconnect();
  }, [paint]);
  return canvas;
}

/** The height of the seconds along the bottom, in CSS pixels. */
export const AXIS = 16;

export function WaveView({ wave, label }: { wave: LmWave | null; label?: string }) {
  const paint = useCallback<Paint>((g, w, h, ink) => {
    const half = (h - AXIS) / 2;
    g.fillStyle = ink("--vfd-ghost");
    g.fillRect(0, Math.round(half / 2), w, 1);
    g.fillRect(0, Math.round(half * 1.5), w, 1);
    if (!wave) return;
    band(g, wave.di, 0, half, w, ink("--c-idle"), 1, null);
    band(g, wave.take, half, half, w, ink("--c-accent"), 1, ink("--c-accent-hover"));
    if (!(wave.seconds > 0)) return; // no length: no times to place

    const x = (s: number) => (s / wave.seconds) * w;
    g.font = `11px ${ink("--readout")}`;

    // Seconds along the bottom, every 10 s of the clip.
    g.fillStyle = ink("--vfd-dim");
    g.textBaseline = "top";
    for (let t = Math.ceil(wave.start_s / 10) * 10; t <= wave.start_s + wave.seconds; t += 10) {
      const at = Math.round(x(t - wave.start_s));
      g.fillRect(at, h - AXIS, 1, 4);
      tag(g, `${t} s`, at, h - AXIS + 2, w);
    }

    // The DI's footswitch marks: green on, red off. A split clip's mark names its effect.
    for (const m of wave.marks) {
      if (m.at_s < 0 || m.at_s > wave.seconds) continue;
      const at = Math.round(x(m.at_s));
      g.fillStyle = ink(m.on ? "--go" : "--led");
      g.fillRect(at, 0, 1, h - AXIS);
      if (m.effect) tag(g, m.effect, at, 2, w);
    }

    // The stomps a measure replayed, where they landed (else where they were due), dashed.
    g.strokeStyle = g.fillStyle = ink("--vfd-bright");
    g.lineWidth = 1;
    g.setLineDash([4, 3]);
    g.textBaseline = "bottom";
    for (const s of wave.stomps) {
      const t = s.landed_s ?? s.at_s;
      if (t < 0 || t > wave.seconds) continue;
      const at = Math.round(x(t)) + 0.5;
      g.beginPath();
      g.moveTo(at, 0);
      g.lineTo(at, h - AXIS);
      g.stroke();
      tag(g, s.effect, at, h - AXIS - 2, w);
    }
    g.setLineDash([]);
  }, [wave]);
  const canvas = useGlass(paint);
  return <canvas ref={canvas} className="lm-glass lv-glass" role="img" aria-label={label ?? "The DI and the take"} />;
}

/** Text just right of a line at `at`, kept inside the glass. */
export function tag(g: CanvasRenderingContext2D, text: string, at: number, y: number, w: number) {
  g.fillText(text, Math.max(0, Math.min(at + 3, w - g.measureText(text).width - 2)), y);
}

/** One track's envelope in its half: the min-to-max band, and the RMS over it when `rms` is set. */
function band(
  g: CanvasRenderingContext2D, env: LmEnvelope | null, top: number, height: number, w: number,
  colour: string, alpha: number, rms: string | null,
) {
  const n = env?.min.length ?? 0;
  if (!env || !n) return;
  const peak = Math.max(...env.max.map(Math.abs), ...env.min.map(Math.abs)) || 1;
  const mid = top + height / 2;
  const reach = (height / 2 - 1) / peak;
  const col = w / n;
  g.globalAlpha = alpha;
  g.fillStyle = colour;
  for (let i = 0; i < n; i++) {
    const hi = mid - env.max[i] * reach;
    g.fillRect(i * col, hi, Math.max(col, 1), Math.max(mid - env.min[i] * reach - hi, 1));
  }
  if (rms) {
    g.fillStyle = rms;
    for (let i = 0; i < n; i++) g.fillRect(i * col, mid - env.rms[i] * reach, Math.max(col, 1), Math.max(2 * env.rms[i] * reach, 1));
  }
  g.globalAlpha = 1;
}
