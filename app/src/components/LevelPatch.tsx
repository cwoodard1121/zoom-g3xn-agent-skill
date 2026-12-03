// One patch of the walk-through: where it comes from and where it goes, the plan's seven steps,
// its DI and the versions played through the pedal, players for the DI and every take, the waveform,
// Compare (the versions Cameron labelled, such as Softer and Bolder, and his pick), the spectra and the
// numbers, every version folded under All versions, the notes, and the decision bar that approves and saves.
import { useEffect, useState } from "react";
import { api } from "../api";
import type {
  LevelMatch, LmClip, LmDecisionKind, LmDelta, LmMetrics, LmPatch, LmPatchRequest, LmReference, LmSpectrum, LmWave,
} from "../api";
import { usePedal } from "../pedal";
import { cableWhy, clipLabel, clock, signed } from "./LevelRig";
import { SpectrumView } from "./SpectrumView";
import { WaveView } from "./WaveView";

const COLUMNS = 1200; // waveform columns
const CLIP_NAME = /^[a-z0-9][a-z0-9-]{0,59}$/;
export const STATUS = { todo: "To do", working: "Working", approved: "Approved", saved: "Saved", removed: "Removed" } as const;
const SAID = {
  proposal: "Proposal", finding: "Finding", question: "Question", note: "Note",
  approve: "Approved", deny: "Denied", remove: "Removed",
} as const;

/** A number with one decimal (or `digits`) and a true minus. */
const fixed = (x: number, digits = 1) => x.toFixed(digits).replace("-", "−");

/** One line of the numbers: a version's value, its change since the version before, and the reference's value. */
interface Line {
  label: string;
  unit: string;
  value: (m: LmMetrics) => string;
  change?: (d: LmDelta) => number | null;
  digits?: number; // of the change
  reference?: (r: LmReference) => string;
}
const LINES: Line[] = [
  { label: "Loudness", unit: "LUFS", value: (m) => fixed(m.loudness_lufs), change: (d) => d.loudness_lu, reference: (r) => fixed(r.loudness_lufs) },
  { label: "Against reference", unit: "LU", value: (m) => (m.vs_reference_lu === null ? "–" : signed(m.vs_reference_lu)) },
  { label: "VU", unit: "dB", value: (m) => fixed(m.vu_db), change: (d) => d.vu_db, reference: (r) => fixed(r.vu_db) },
  { label: "VU top", unit: "dB", value: (m) => fixed(m.vu_top_db) },
  { label: "Peak", unit: "dB", value: (m) => fixed(m.peak_db), change: (d) => d.peak_db },
  { label: "Recorder peak", unit: "dBFS", value: (m) => fixed(m.peak_raw_db) },
  { label: "Crest", unit: "dB", value: (m) => fixed(m.crest_db), change: (d) => d.crest_db },
  { label: "Clipped", unit: "samples", value: (m) => String(m.clipped) },
  { label: "Squash", unit: "", value: (m) => (m.squash ? `${m.squash.vs_empty.toFixed(1)} : 1` : "–"), change: (d) => d.squash_vs_empty, digits: 2 },
  { label: "Delay", unit: "ms", value: (m) => fixed(m.delay_ms) },
];

/** A DI name from the song: lowercase letters, digits and dashes, and not one already taken. */
function freshClip(song: string, clips: LmClip[]): string {
  const base = song.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+/, "").slice(0, 56).replace(/-+$/, "") || "di";
  let name = base;
  for (let n = 2; clips.some((c) => c.name === name); n++) name = `${base}-${n}`;
  return name;
}

/** One patch, as the page shows it. side "guitar": its DI (record, look at it) and Listen. side "aux": what
 * plays through, Play through and the numbers, the versions, the notes and the decision bar. */
export function LevelPatch({ id, lm, side }: { id: string; lm: LevelMatch; side: "guitar" | "aux" }) {
  const { act, levelmatch, names, num, model } = usePedal();
  const [patch, setPatch] = useState<LmPatch | null>(null);
  const [chosen, setChosen] = useState<number | null>(null); // the version open on the page, null: the newest
  const [ticked, setTicked] = useState<number[] | null>(null); // null: the newest two measured versions
  const [typed, setTyped] = useState<string | null>(null); // the DI name, null: from the song
  const [note, setNote] = useState("");
  const [wave, setWave] = useState<LmWave | null>(null);
  const [spectrum, setSpectrum] = useState<LmSpectrum | null>(null);

  // Read again on every change, and drop a reply that a newer read overtook.
  useEffect(() => {
    let gone = false;
    api.lmPatch(id).then((p) => !gone && setPatch(p), () => !gone && setPatch(null));
    return () => {
      gone = true;
    };
  }, [id, levelmatch.rev]);

  const versions = patch?.versions ?? [];
  const measured = versions.filter((v) => v.measure);
  // A new version from Claude comes onto the screen by itself.
  useEffect(() => setChosen(null), [versions.length]);
  const version = versions.find((v) => v.n === chosen) ?? versions[versions.length - 1] ?? null;
  const shown = (ticked ?? measured.slice(-2).map((v) => v.n)).filter((n) => measured.some((v) => v.n === n));

  // The waveform: on the Aux in page the chosen version's take against its DI excerpt, else (and on the
  // Guitar in page) the patch's DI alone.
  const waveVersion = side === "aux" && version?.measure ? version.n : null;
  const waveAt = version?.measure?.measured_at ?? null;
  const diKey = patch?.clip ? `${patch.clip} ${patch.start_s} ${patch.seconds}` : null;
  useEffect(() => {
    if (waveVersion === null && diKey === null) {
      setWave(null);
      return;
    }
    let gone = false;
    api.lmWave(id, { version: waveVersion ?? undefined, columns: COLUMNS }).then((w) => !gone && setWave(w), () => !gone && setWave(null));
    return () => {
      gone = true;
    };
  }, [id, waveVersion, waveAt, diKey]);

  // The spectra of the ticked versions. With none ticked the daemon sends every version, so the
  // curves are picked here too.
  const shownKey = shown.join(",");
  const measuredKey = measured.map((v) => v.measure!.measured_at).join(",");
  const referenceAt = lm.reference?.measured_at ?? null;
  useEffect(() => {
    if (!measuredKey || side !== "aux") {
      setSpectrum(null);
      return;
    }
    let gone = false;
    const want = shownKey ? shownKey.split(",").map(Number) : [];
    api.lmSpectrum(id, want).then(
      (s) => !gone && setSpectrum({ ...s, curves: s.curves.filter((c) => c.label === "DI" || c.label === "Reference" || want.includes(c.version ?? -1)) }),
      () => !gone && setSpectrum(null),
    );
    return () => {
      gone = true;
    };
  }, [id, shownKey, measuredKey, referenceAt, side]);

  if (!patch) return <p className="empty">Reading the patch…</p>;

  const { rig } = lm;
  const split = rig.setup === "split";
  const job = levelmatch.job ?? lm.job;
  const busy = job !== null;
  const locked = busy && job.patch === id; // the daemon refuses patch settings while a job works on it
  const recording = job?.kind === "record" && job.patch === id;
  const clip = lm.clips.find((c) => c.name === patch.clip) ?? null;
  // A measure that played a DI of the other rig reads on another scale: its column is dimmed.
  const otherRig = (clipName: string) => {
    const setup = lm.clips.find((c) => c.name === clipName)?.setup;
    return setup !== undefined && setup !== rig.setup ? "lm-other-rig" : undefined;
  };
  const v1Chain = versions[0]?.tone.chain.map((f) => f.effect).join(", ") ?? "";

  const change = async (req: LmPatchRequest) => {
    const p = await act(() => api.lmSetPatch(id, req));
    if (p) setPatch(p);
    return p;
  };

  // Record DI, Play through and Listen: why each can't run yet, in the daemon's own words.
  const name = typed ?? freshClip(patch.song || patch.name, lm.clips);
  const nameWhy =
    !CLIP_NAME.test(name) ? "a DI name is lowercase letters, digits and dashes, up to 60"
    : lm.clips.some((c) => c.name === name) ? `there's already a DI called ${name}: pick another name`
    : null;
  const recordWhy = split
    ? rig.probed_at === null ? "Probe the loop first, on the Aux in page." : null
    : rig.probed_at === null ? "Probe the loop first, on the Aux in page: Aux in, then Probe." : cableWhy(lm.cable, "guitar");
  const measureWhy =
    cableWhy(lm.cable, "aux") ??
    (patch.steps.find((s) => s.key === "calibrate")?.status !== "done" ? "calibrate the loop first (aux in, the DI patch)"
      : !clip ? `${patch.name} has no DI yet: record one with the guitar in`
      : clip.setup !== rig.setup ? `${clip.name} was recorded on the ${clip.setup} rig: record it again, or switch the rig back`
      : clip.clipped > 0 ? `${clip.name} clipped while it was recorded: record it again`
      : null);
  // The cable line on top of the page already says what to plug in: the hints under the buttons leave it out.
  const guitarCable = cableWhy(lm.cable, "guitar");
  const auxCable = cableWhy(lm.cable, "aux");
  const listenWhy = split ? "Listen needs the guitar in the pedal: switch the rig to one cable" : cableWhy(lm.cable, "guitar");
  // The newest measure played another DI than the patch has now: its numbers and pictures are of that take.
  const newest = measured[measured.length - 1];
  const stale = patch.clip && newest && newest.measure!.clip !== patch.clip ? newest : null;

  // Where Save puts it. The screen always sends this slot, so it keeps the set order itself.
  const slot = patch.target_slot ?? patch.saved_slot ?? (id === "ref" ? 1 : lm.next_slot);
  const over = slot !== null && names[slot] !== "Empty";
  const saved = patch.saved_version !== null && patch.saved_version === patch.approved;
  const at = lm.queue.findIndex((q) => q.id === id);
  const waiting =
    patch.target_slot === null && patch.saved_slot === null && at > 0
      ? lm.queue.slice(0, at).find((q) => q.saved_slot === null && q.status !== "removed")
      : undefined;
  const saveWhy =
    waiting ? `Save or remove ${waiting.song || waiting.name} first: slots follow the set order.`
    : slot === null ? "There's no Empty slot left: give this patch a target slot."
    : null;

  const decide = async (decision: LmDecisionKind) => {
    const n = version?.n ?? null;
    const p = await act(
      () => api.lmDecide(id, { decision, version: decision === "remove" ? null : n, text: note.trim() }),
      () =>
        decision === "approve" ? `Approved v${n} of ${patch.name}.`
        : decision === "deny" ? `Denied v${n} of ${patch.name}.`
        : decision === "remove" ? `Removed ${patch.name} from the set.`
        : undefined,
    );
    if (p) {
      setPatch(p);
      setNote("");
    }
  };
  const save = async () => {
    if (slot === null) return;
    const r = await act(
      () => api.lmSave(id, over ? { slot, replace: true } : { slot }),
      (r) => `Saved ${patch.name} to slot ${num(r.slot)}. The pedal now plays it.${r.kept ? " The old patch was kept." : ""}`,
    );
    if (r) setPatch(r.patch);
  };

  // Cameron's labels ("Softer", "Bolder") and his pick. Compare lists the labelled versions only.
  const label = async (n: number, text: string) => {
    const p = await act(() => api.lmLabelVersion(id, n, { label: text.trim() || null }));
    if (p) setPatch(p);
    return p;
  };
  const pick = async (n: number, on: boolean, tag: string) => {
    const p = await act(
      () => api.lmLabelVersion(id, n, { picked: on }),
      () => (on ? `Picked ${tag} (v${n}) for ${patch.song || patch.name}.` : `Cleared the pick for ${patch.song || patch.name}.`),
    );
    if (p) setPatch(p);
  };
  const yours = (tag: string) => tag.trim().toLowerCase() === "your patch";
  const labelled = versions
    .filter((v) => v.tag)
    .sort((a, b) => Number(yours(b.tag!)) - Number(yours(a.tag!)) || a.n - b.n);

  const feed = [
    ...patch.notes.map((n) => ({ ...n, said: SAID[n.kind] })),
    ...patch.decisions.map((d) => ({ ...d, said: SAID[d.decision] })),
  ].sort((a, b) => b.at - a.at);

  return (
    <section className="lm-patch" aria-label={patch.song || patch.name}>
      <header className="lm-head">
        <h2>{patch.song || patch.name}</h2>
        <p>
          {patch.song && <span className="lm-name">{patch.name}</span>}
          <span className="badge">{STATUS[patch.status]}</span>
          <span>{patch.origin === "pedal" ? "From pedal slot" : "From backup slot"} {num(patch.from_slot)}</span>
          {slot !== null && <span>{saved ? "Saved in slot" : "Saves to slot"} {num(slot)}</span>}
        </p>
      </header>

      <ol className="lm-steps" aria-label="The plan">
        {patch.steps.map((s) => (
          <li key={s.key} data-status={s.status}>
            <span className="led" aria-hidden="true" />
            {s.label}
            <span className="visually-hidden"> ({s.status})</span>
          </li>
        ))}
      </ol>

      {side === "guitar" ? (
        <div className="lm-actions">
          <div className="lm-row">
            <label className="field">
              <span>New DI</span>
              <input value={name} disabled={busy} onChange={(e) => setTyped(e.target.value)} />
            </label>
            <button
              className="button primary"
              disabled={busy || recordWhy !== null || nameWhy !== null}
              title={recordWhy ?? nameWhy ?? undefined}
              onClick={() => act(() => api.lmRecord({ clip: name, song: patch.song, patch: id })).then((j) => j && setTyped(null))}
            >
              Record DI
            </button>
            <p className="lm-hint">{split ? "Guitar volume at 9. Stomp the song's switches on the pedal as at a gig." : "Guitar volume at 9."}</p>
          </div>
          {recordWhy && recordWhy !== guitarCable && <p className="lm-hint">{recordWhy}</p>}
          {recording && levelmatch.level && (
            <ol className="lm-marks" aria-label="Stomps as they land">
              {levelmatch.level.marks.length === 0 && <li>No stomps yet.</li>}
              {levelmatch.level.marks.map((m, i) => (
                <li key={i}>
                  {m.effect ?? "marker"} {m.on ? "on" : "off"} <span className="vfd">{m.at_s.toFixed(1)} s</span>
                </li>
              ))}
            </ol>
          )}
          <p className="lm-hint">
            {clip
              ? `This song plays the DI ${clip.name}: ${clip.seconds.toFixed(1)} s, peak ${signed(clip.peak_db)} dBFS.`
              : patch.clip ? `The DI ${patch.clip} is missing. Record it again.` : "No DI yet for this song."}
          </p>
          {clip?.problems.map((p) => <p key={p} className="detail-note error">{p}</p>)}

          {version && split && <p className="lm-hint">Listen works on the one-cable rig only.</p>}
          {version && !split && (
            <div className="lm-row">
              <label className="field">
                <span>Version</span>
                <select value={version.n} onChange={(e) => setChosen(Number(e.target.value))}>
                  {[...versions].reverse().map((v) => <option key={v.n} value={v.n}>{v.label}</option>)}
                </select>
              </label>
              <button
                className="button"
                disabled={busy || listenWhy !== null}
                title={listenWhy ?? "Play the guitar through this version. The app records the level."}
                onClick={() => act(() => api.lmListen(id, { version: version.n }))}
              >
                Listen to v{version.n}
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className="lm-actions">
          <div className="lm-row">
            <label className="field">
              <span>DI it plays</span>
              <select value={patch.clip ?? ""} disabled={locked} onChange={(e) => change({ clip: e.target.value || null })}>
                <option value="">No DI</option>
                {lm.clips.map((c) => <option key={c.name} value={c.name}>{clipLabel(c, rig.setup)}</option>)}
              </select>
            </label>
            <SendField label="Start (s)" type="number" value={String(patch.start_s)} disabled={locked} onSend={(t) => change({ start_s: Number(t) })} />
            <SendField
              label="Length (s)"
              type="number"
              value={String(patch.seconds)}
              title="0 plays to the end of the DI"
              disabled={locked}
              onSend={(t) => change({ seconds: Number(t) })}
            />
            {clip?.setup === "swap" && (
              <SendField
                label="Stomp effects"
                value={patch.stomp_effects.join(", ")}
                placeholder={v1Chain}
                title={`The effects the marker stands for, from v1: ${v1Chain}`}
                disabled={locked}
                onSend={(t) => change({ stomp_effects: t.split(",").map((s) => s.trim()).filter(Boolean) })}
              />
            )}
            <SendField
              label="Target slot"
              type="number"
              value={patch.target_slot === null ? "" : String(num(patch.target_slot))}
              title="Empty: the slot it was saved to before, else the next Empty slot"
              disabled={locked}
              onSend={(t) => change({ target_slot: t === "" ? null : Number(t) - model.screen_offset })}
            />
          </div>
          {clip?.problems.map((p) => <p key={p} className="detail-note error">{p}</p>)}
          {patch.stomps.length > 0 && (
            <ol className="lm-marks" aria-label="The stomps a measure replays">
              {patch.stomps.map((s, i) => (
                <li key={i}>
                  {s.effect} {s.on ? "on" : "off"} <span className="vfd">{s.at_s.toFixed(1)} s</span>
                </li>
              ))}
            </ol>
          )}

          {version && (
            <div className="lm-row">
              <label className="field">
                <span>Version</span>
                <select value={version.n} onChange={(e) => setChosen(Number(e.target.value))}>
                  {[...versions].reverse().map((v) => (
                    <option key={v.n} value={v.n}>{v.label}{v.measure ? "" : " (not played yet)"}</option>
                  ))}
                </select>
              </label>
              <button
                className="button primary"
                disabled={busy || measureWhy !== null}
                title={measureWhy ?? undefined}
                onClick={() => act(() => api.lmMeasure(id, { version: version.n }))}
              >
                Play through v{version.n}
              </button>
            </div>
          )}
          {version && measureWhy && measureWhy !== auxCable && <p className="lm-hint">Play through: {measureWhy}.</p>}
        </div>
      )}

      {side === "aux" && stale && (
        <p className="lm-hint">
          New DI {patch.clip}: v{stale.n} played {stale.measure!.clip}. Play v{stale.n} through again to update the numbers.
        </p>
      )}
      {(clip || version?.measure) && (
        <div className="lm-players" role="group" aria-label="Play back">
          {clip && <Player label={`DI ${clip.name}`} src={api.lmDiUrl(id, clip)} />}
          {version?.measure && (
            <Player label={`v${version.n} through the pedal`} src={api.lmTakeUrl(id, version.n, version.measure.measured_at)} />
          )}
        </div>
      )}
      <WaveView
        wave={wave}
        label={waveVersion === null || !version?.measure ? `The DI ${patch.clip ?? ""}`.trim() : `DI ${version.measure.clip} and v${waveVersion}`}
      />
      {side === "aux" && (
        <>
          {(versions.length > 1 || labelled.length > 0) && (
            <section className="lm-compare" aria-label="Compare">
              <h3>Compare</h3>
              {labelled.length === 0 ? (
                <p className="lm-hint">Label versions under All versions, for example Softer and Bolder. They show here to compare.</p>
              ) : (
                <ol className="lm-compare-list">
                  {labelled.map((v) => {
                    const on = patch.picked === v.n;
                    const off = v.measure?.metrics.vs_reference_lu ?? null;
                    return (
                      <li key={v.n} className={on ? "is-picked" : undefined}>
                        <p className="lm-compare-name">
                          <b>{v.tag}</b> <small>v{v.n}</small>
                          {on && <span className="badge lm-picked">Picked</span>}
                        </p>
                        {v.measure ? (
                          <Player label={`${v.tag}, v${v.n} through the pedal`} src={api.lmTakeUrl(id, v.n, v.measure.measured_at)} />
                        ) : (
                          <p className="lm-hint">Not played through yet.</p>
                        )}
                        <p className="lm-compare-lu">
                          {v.measure ? (off === null ? "No reference yet" : `${signed(off)} LU against the reference`) : ""}
                        </p>
                        <button
                          className="button lm-pick"
                          aria-pressed={on}
                          title={on ? "Press again to clear your pick" : undefined}
                          onClick={() => pick(v.n, !on, v.tag!)}
                        >
                          {on ? "Picked" : "Pick this"}
                        </button>
                      </li>
                    );
                  })}
                </ol>
              )}
            </section>
          )}

          <SpectrumView spectrum={spectrum} highlight={version?.n ?? null} />

          {measured.length > 0 && (
            <div className="plan">
              <h3 className="plan-title">The numbers</h3>
              <table className="plan-table lm-metrics">
                <thead>
                  <tr>
                    <th scope="col"><span className="visually-hidden">Reading</span></th>
                    {lm.reference && <th scope="col">Reference <small>{lm.reference.clip}</small></th>}
                    {measured.map((v) => {
                      const off = v.measure!.metrics.vs_reference_lu;
                      return (
                        <th key={v.n} scope="col" className={otherRig(v.measure!.clip)}>
                          v{v.n} <small>{v.measure!.clip}</small> {off !== null && Math.abs(off) <= 1 && <span className="badge">matched</span>}
                        </th>
                      );
                    })}
                  </tr>
                </thead>
                <tbody>
                  {LINES.map((line) => (
                    <tr key={line.label}>
                      <th scope="row">{line.label} {line.unit && <small>{line.unit}</small>}</th>
                      {lm.reference && <td>{line.reference?.(lm.reference) ?? "–"}</td>}
                      {measured.map((v) => {
                        const m = v.measure!;
                        const d = m.deltas.vs_previous;
                        const moved = d && line.change ? line.change(d) : null;
                        return (
                          <td key={v.n} className={otherRig(m.clip)}>
                            {line.value(m.metrics)}
                            {moved !== null && <small>{signed(moved, line.digits)}</small>}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <details className="lm-all-versions">
            <summary>All versions ({versions.length})</summary>
            <ol className="lm-versions">
              {[...versions].reverse().map((v) => (
                <li key={v.n} className={v.n === version?.n ? "is-open" : undefined}>
                  <p>
                    <b>{v.label}</b>
                    {v.tag && <span className="badge lm-tag">{v.tag}</span>}
                    {patch.picked === v.n && <span className="badge lm-picked">Picked</span>}
                    {" "}· {v.source === "claude" ? "Claude" : "You"} · {clock(v.made_at)}
                  </p>
                  {v.changed.length > 0 && (
                    <ul>
                      {v.changed.map((c, i) => <li key={i} className="vfd">{c}</li>)}
                    </ul>
                  )}
                  {v.why && <p>{v.why}</p>}
                  {v.measure?.problems.map((p) => <p key={p} className="detail-note error">{p}</p>)}
                  {v.measure && <Player label={`v${v.n} through the pedal`} src={api.lmTakeUrl(id, v.n, v.measure.measured_at)} />}
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={shown.includes(v.n)}
                      disabled={!v.measure}
                      onChange={(e) => setTicked([...shown.filter((n) => n !== v.n), ...(e.target.checked ? [v.n] : [])])}
                    />
                    In the spectrum
                  </label>
                  <LabelField n={v.n} tag={v.tag} onSave={(text) => label(v.n, text)} />
                </li>
              ))}
            </ol>
          </details>
        </>
      )}

      {side === "guitar" && patch.listens.length > 0 && (
        <>
          <h3>Listens</h3>
          <ul className="lm-listens">
            {[...patch.listens].reverse().map((l) => (
              <li key={l.n}>
                <p>Listen {l.n} · v{l.version} · {l.seconds.toFixed(0)} s · {clock(l.measured_at)}</p>
                <p className="vfd">
                  {fixed(l.levels.loudness_lufs)} LUFS
                  {l.vs_reference_lu !== null && ` · ${signed(l.vs_reference_lu)} LU from the reference`}
                  {` · VU ${fixed(l.levels.vu_db)} dB · peak ${fixed(l.levels.peak_db)} dB`}
                </p>
                {l.problems.map((p) => <p key={p} className="detail-note error">{p}</p>)}
                <Player label={`Listen ${l.n}, you through v${l.version}`} src={api.lmListenUrl(id, l.n, l.measured_at)} />
              </li>
            ))}
          </ul>
        </>
      )}

      {side === "aux" && (
        <>
          <h3>Notes</h3>
          {feed.length === 0 ? (
            <p className="lm-hint">Claude's proposals and your decisions show here.</p>
          ) : (
            <ol className="lm-notes">
              {feed.map((f, i) => (
                <li key={i}>
                  <p>
                    <b>{f.said}</b>{f.version !== null && ` · v${f.version}`} · {f.source === "claude" ? "Claude" : "You"} · {clock(f.at)}
                  </p>
                  {f.text && <p>{f.text}</p>}
                </li>
              ))}
            </ol>
          )}

          <div className="lm-decide" role="group" aria-label="Your decision">
            {version && (
              <>
                <button className="button primary" disabled={patch.approved === version.n} onClick={() => decide("approve")}>
                  Approve v{version.n}
                </button>
                <button className="button" onClick={() => decide("deny")}>Deny v{version.n}</button>
              </>
            )}
            <button
              className="button danger"
              disabled={patch.saved_slot !== null}
              title={patch.saved_slot !== null ? `${patch.name} is saved in slot ${num(patch.saved_slot)}` : undefined}
              onClick={() => decide("remove")}
            >
              Remove
            </button>
            <form
              className="lm-row"
              onSubmit={(e) => {
                e.preventDefault();
                if (note.trim()) decide("note");
              }}
            >
              <input aria-label="Note" placeholder="Why, or a note for Claude" value={note} onChange={(e) => setNote(e.target.value)} />
              <button className="button" type="submit" disabled={!note.trim()}>Send note</button>
            </form>
            {patch.approved !== null && slot !== null && (
              <button className="button primary" disabled={busy || saved || saveWhy !== null} title={saveWhy ?? undefined} onClick={save}>
                {saved ? `Saved in slot ${num(slot)}` : over ? `Save over slot ${num(slot)}` : `Save to slot ${num(slot)}`}
              </button>
            )}
            {patch.approved !== null && saveWhy && <p className="lm-hint">{saveWhy}</p>}
          </div>
        </>
      )}
    </section>
  );
}

/** A native player for one take or DI. It loads nothing until you press play, so a long list stays
 * light on a phone. Pressing play pauses every other player here, so two never sound at once. */
function Player({ label, src }: { label: string; src: string }) {
  return (
    <figure className="lm-player">
      <figcaption>{label}</figcaption>
      <audio
        key={src}
        controls
        preload="none"
        src={src}
        aria-label={label}
        onPlay={(e) => {
          for (const other of document.querySelectorAll<HTMLAudioElement>(".lm-player audio")) {
            if (other !== e.currentTarget) other.pause();
          }
        }}
      />
    </figure>
  );
}

/** Cameron's own label for one version: type it and press Save. An empty label clears it. */
function LabelField({ n, tag, onSave }: { n: number; tag: string | null; onSave: (text: string) => Promise<unknown> }) {
  const [text, setText] = useState(tag ?? "");
  useEffect(() => setText(tag ?? ""), [tag]);
  const same = text.trim() === (tag ?? "");
  return (
    <form
      className="lm-label"
      onSubmit={(e) => {
        e.preventDefault();
        if (!same) onSave(text);
      }}
    >
      <input
        aria-label={`Label for v${n}`}
        placeholder="Label, for example Softer"
        maxLength={24}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <button className="button" type="submit" disabled={same}>
        {text.trim() === "" && tag ? "Clear label" : "Save"}
      </button>
    </form>
  );
}

/** A field that is sent when you leave it or press Enter, not on every key. A refused change goes
 * back to what the daemon holds. */
function SendField({ label, value, type = "text", title, placeholder, disabled, onSend }: {
  label: string;
  value: string;
  type?: "text" | "number";
  title?: string;
  placeholder?: string;
  disabled: boolean;
  onSend: (text: string) => Promise<unknown>;
}) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  const send = async () => {
    if (text.trim() === value) return;
    if ((await onSend(text.trim())) === undefined) setText(value);
  };
  return (
    <label className="field" title={title}>
      <span>{label}</span>
      <input
        type={type}
        value={text}
        placeholder={placeholder}
        disabled={disabled}
        onChange={(e) => setText(e.target.value)}
        onBlur={send}
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
      />
    </label>
  );
}
