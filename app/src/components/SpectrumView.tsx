// Spectra on a quiet inset: the DI, the versions and the reference, overlaid. Shape only: the daemon
// shifts every curve to the DI's total power. It draws once per change and never animates.
import { useCallback } from "react";
import type { LmSpectrum } from "../api";
import { AXIS, tag, useGlass } from "./WaveView";
import type { Paint } from "./WaveView";

const LOW = 20; // Hz, the left edge
const HIGH = 20000;
const GRID_HZ = [50, 100, 200, 500, 1000, 2000, 5000, 10000];
const ABOVE = 10; // dB above the DI's top at the top edge
const SPAN = 60; // dB from the top edge to the bottom edge

// In drawing order: the DI under the versions, the reference over them, the picked version on top.
const KINDS = ["di", "version", "reference", "picked"] as const;
type Kind = (typeof KINDS)[number];
// The mockup colours: the DI in idle grey, other versions in a darker grey, the picked one in the accent.
const INK: Record<Kind, string> = { di: "--c-idle", version: "--c-trace-old", reference: "--c-ok", picked: "--c-accent" };

function kindOf(c: LmSpectrum["curves"][number], highlight: number | null): Kind {
  if (c.label === "DI") return "di";
  if (c.label === "Reference") return "reference";
  return c.version === highlight ? "picked" : "version";
}

export function SpectrumView({ spectrum, highlight }: { spectrum: LmSpectrum | null; highlight: number | null }) {
  const paint = useCallback<Paint>((g, w, h, ink) => {
    const tall = h - AXIS;
    const x = (hz: number) => (Math.log(hz / LOW) / Math.log(HIGH / LOW)) * w;
    g.fillStyle = ink("--vfd-ghost");
    for (const hz of GRID_HZ) g.fillRect(Math.round(x(hz)), 0, 1, tall);
    for (let db = 0; db <= SPAN; db += 10) g.fillRect(0, Math.round((db / SPAN) * (tall - 1)), w, 1);
    g.font = `11px ${ink("--readout")}`;
    g.textBaseline = "top";
    g.fillStyle = ink("--vfd-dim");
    for (const hz of GRID_HZ) tag(g, hz >= 1000 ? `${hz / 1000}k` : String(hz), Math.round(x(hz)), tall + 2, w);
    if (!spectrum) return;

    const di = spectrum.curves.find((c) => c.label === "DI");
    const tops = (di ? [di] : spectrum.curves).flatMap((c) => c.db.filter(Number.isFinite));
    if (!tops.length) return;
    const top = Math.max(...tops) + ABOVE;
    const y = (db: number) => ((top - db) / SPAN) * tall;
    const curves = spectrum.curves.map((c) => ({ ...c, kind: kindOf(c, highlight) }));
    curves.sort((a, b) => KINDS.indexOf(a.kind) - KINDS.indexOf(b.kind));
    g.beginPath();
    g.rect(0, 0, w, tall); // a curve that runs off the scale stays off the Hz labels
    g.clip();
    for (const c of curves) {
      g.beginPath();
      let pen = false; // a missing value lifts the pen
      for (let i = 0; i < c.db.length; i++) {
        const hz = spectrum.hz[i], db = c.db[i];
        if (!Number.isFinite(db) || !(hz > 0)) {
          pen = false;
          continue;
        }
        if (pen) g.lineTo(x(hz), y(db));
        else g.moveTo(x(hz), y(db));
        pen = true;
      }
      g.strokeStyle = ink(INK[c.kind]);
      g.globalAlpha = 1;
      g.lineWidth = c.kind === "picked" ? 2 : 1.5;
      g.stroke();
    }
    g.globalAlpha = 1;
  }, [spectrum, highlight]);
  const canvas = useGlass(paint);
  return (
    <>
      {spectrum && (
        <ul className="lv-legend" aria-label="Curves">
          {spectrum.curves.map((c) => (
            <li key={c.label}>
              <span className="lv-swatch" style={{ background: `var(${INK[kindOf(c, highlight)]})` }} aria-hidden="true" />
              {c.label}
            </li>
          ))}
        </ul>
      )}
      <canvas ref={canvas} className="lm-glass lv-glass tall" role="img" aria-label="Spectra of the DI, the versions and the reference, shape only" />
    </>
  );
}
