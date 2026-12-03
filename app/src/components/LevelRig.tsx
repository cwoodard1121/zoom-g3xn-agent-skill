// The rig, in three parts. CableBar: which cable is in, with the one button the page needs. AuxRig,
// on the Aux in page only: how the rig is wired (one cable or two channels), the sound devices, the
// loop's numbers, Probe, Test tone, Hi-Z gain and Calibrate with their checks. JobBar, on every Levels page:
// the running job, the live input level while a recording or a listen runs, and Clear the scratch slot.
import { useEffect, useState } from "react";
import { api } from "../api";
import type { LevelMatch, LmCable, LmClip, LmDevices, LmJobKind, LmProbe, LmRigRequest, LmSetup, LmTone } from "../api";
import { usePedal } from "../pedal";

const SETUPS: { setup: LmSetup; label: string }[] = [
  { setup: "swap", label: "One cable" },
  { setup: "split", label: "Two channels" },
];
const CABLES = {
  guitar: {
    label: "Guitar in",
    toast: "Guitar in. Guitar volume at 9. Record a DI or listen.",
    is: "The guitar is in the pedal input.",
    plug: "Plug the guitar into the pedal input, then press Guitar in.",
  },
  aux: {
    label: "Aux in",
    toast: "Aux in. Probe, calibrate or play through.",
    is: "The aux cable is in the pedal input.",
    plug: "Put the aux cable in the pedal input, then press Aux in.",
  },
} as const;
const CHECKS = [
  { kind: "probe", label: "Probe" },
  { kind: "calibrate", label: "Calibrate" },
  { kind: "hiz", label: "Hi-Z gain" },
] as const;
const METER = Array.from({ length: 30 }, (_, i) => -60 + 2 * i); // each segment's floor, in dBFS
const NO_GAIN = "calibrate with solve gain first: the playback gain is not solved on this rig";
const NO_LEVEL = "set the playback level first: measure the Hi-Z gain, or calibrate with solve gain";
/** Jobs whose Stop keeps the work so far: a record keeps its take, Record all keeps the songs done. */
const KEEPS: LmJobKind[] = ["record", "record_all"];
/** In a job error that the Clear the scratch slot button answers. */
export const CLEAR_ASK = "press Clear the scratch slot";
/** The Record all page, inside Levels. */
export const RECORD_ALL_HREF = "#levels/record-all";

/** A dB number with its sign, and a true minus. */
export const signed = (x: number, digits = 1) => `${x < 0 ? "−" : "+"}${Math.abs(x).toFixed(digits)}`;
/** A time as hour and minute, with the day in front when it is not today. */
export const clock = (t: number) => {
  const at = new Date(t * 1000);
  const time = at.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  return at.toDateString() === new Date().toDateString() ? time : `${at.toLocaleDateString(undefined, { day: "numeric", month: "short" })} ${time}`;
};

/** Why the cable stops an action that needs `need` in the pedal input, in the daemon's words.
 * Null when that cable is in, and on the split rig, which has no cable to move. */
export function cableWhy(cable: LmCable | null, need: "guitar" | "aux"): string | null {
  if (cable === need || cable === "split") return null;
  if (cable === null) return "say which cable is in first: Guitar in or Aux in";
  return need === "aux"
    ? "the guitar is plugged in: put the aux cable in the pedal input, then press Aux in"
    : "the aux cable is plugged in: plug the guitar into the pedal, then press Guitar in";
}

/** A DI's name in a picker, with why it can't be played on this rig. */
export const clipLabel = (c: LmClip, setup: LmSetup) =>
  `${c.name}${c.setup !== setup ? ` (${c.setup} rig)` : c.clipped ? " (clipped)" : ""}`;

/** Which cable is in, for a page that needs `need` in the pedal input. On the one-cable rig: a lit line
 * when it is in, else what to plug in and the one button that says so. The split rig has no cable to move. */
export function CableBar({ lm, need, onState }: { lm: LevelMatch; need: "guitar" | "aux"; onState: (s: LevelMatch) => void }) {
  const { act, levelmatch } = usePedal();
  const busy = (levelmatch.job ?? lm.job) !== null;
  const cable = CABLES[need];
  if (lm.rig.setup === "split") {
    return (
      <p className="lm-cable" data-ready="true">
        <span className="led" aria-hidden="true" />
        Two channels: the guitar goes to the Hi-Z channel, the aux to the pedal. No cable to move.
      </p>
    );
  }
  if (lm.cable === need) {
    return (
      <p className="lm-cable" data-ready="true">
        <span className="led" aria-hidden="true" />
        {cable.is}
      </p>
    );
  }
  const press = async () => {
    const s = await act(() => api.lmRig({ cable: need }), () => cable.toast);
    if (s) onState(s);
  };
  return (
    <div className="lm-cable lm-row" data-ready="false">
      <p>
        <span className="led" aria-hidden="true" />
        {cable.plug}
      </p>
      <button className="button primary" disabled={busy} onClick={press}>{cable.label}</button>
    </div>
  );
}

/** The loop through the pedal, on the Aux in page: setup, devices, numbers, Probe, Test tone, Hi-Z
 * gain and Calibrate, with their checks. */
export function AuxRig({ lm, onState }: { lm: LevelMatch; onState: (s: LevelMatch) => void }) {
  const { act, levelmatch } = usePedal();
  const [devices, setDevices] = useState<LmDevices | null>(null);
  const [solvePick, setSolvePick] = useState<"gain" | "offset">("offset");
  const [clip, setClip] = useState(""); // "": the newest DI of the rig's setup
  const [start, setStart] = useState("5");
  const [length, setLength] = useState("15");

  useEffect(() => {
    api.lmDevices().then(setDevices, () => {});
  }, []);

  const { rig } = lm;
  const split = rig.setup === "split";
  const busy = (levelmatch.job ?? lm.job) !== null;
  const setRig = async (req: LmRigRequest, toast?: (s: LevelMatch) => string) => {
    const s = await act(() => api.lmRig(req), toast);
    if (s) onState(s);
  };

  // Why Probe and Calibrate can't run yet, in the daemon's own words.
  const auxWhy = cableWhy(lm.cable, "aux");
  const calibrateWhy =
    auxWhy ??
    (!lm.clips.some((c) => c.setup === rig.setup) ? `record a DI on the ${rig.setup} rig first: calibrate plays one` : null);
  const usable = (c: LmClip) => c.clipped === 0 && c.setup === rig.setup;
  const clipName = lm.clips.some((c) => c.name === clip && usable(c)) ? clip : "";
  // The playback gain is solved on this rig. Split: a Hi-Z gain or a calibrate with Gain set it. Until then
  // Calibrate solves the gain.
  const hasLevel = split ? rig.hiz_at !== null || rig.gain_at !== null : rig.calibrated_at !== null;
  const solve = hasLevel ? solvePick : "gain";
  const calibrate = () =>
    act(() => api.lmCalibrate({ clip: clipName || undefined, start_s: Number(start), seconds: Number(length), solve }));

  // The last probe's marker or mute reading, until another job runs. LmRig keeps neither.
  const probe = lm.last?.job.kind === "probe" && lm.last.error === null && lm.last.result ? (lm.last.result as LmProbe) : null;
  const probeDb = probe && (split ? probe.mute_db : probe.marker_db);
  // The last test tone's verdict, until another job runs.
  const tone = lm.last?.job.kind === "tone" && lm.last.error === null && lm.last.result ? (lm.last.result as LmTone) : null;
  // The last calibrate failed: Play through waits for one that passes, whatever calibrated_at says.
  const calibrateFailed = rig.checks.some((c) => c.kind === "calibrate" && !c.passed);

  return (
    <section className="lm-rig" aria-labelledby="rig-title">
      <h2 id="rig-title">The loop: pedal out, back in through the aux</h2>
      <div className="lm-row">
        <span className="segmented" role="group" aria-label="Rig setup">
          {SETUPS.map(({ setup, label }) => (
            <button
              key={setup}
              aria-pressed={rig.setup === setup}
              disabled={busy}
              onClick={() =>
                setup !== rig.setup &&
                setRig({ setup }, (s) =>
                  setup === "swap" ? "One cable. The Guitar in and Aux in pages each say which cable goes in."
                  : s.rig.hiz_at === null ? "Two channels. Probe, record a take, then calibrate with Gain (or measure the Hi-Z gain)."
                  : "Two channels. Probe, then record.")
              }
            >
              {label}
            </button>
          ))}
        </span>
        {split && (
          <>
            <button className="button" disabled={busy} onClick={() => act(() => api.lmHiz())}>Hi-Z gain</button>
            <span className="vfd">{rig.hiz_gain_db === null ? "not measured" : `${signed(rig.hiz_gain_db)} dB`}</span>
          </>
        )}
      </div>
      {split && (
        <p className="lm-hint">One time: plug the aux into the Hi-Z channel, press Hi-Z gain, then put the aux back in the pedal and press Probe</p>
      )}
      <div className="lm-hint">
        <p>Do Not Disturb on, BenQ volume 100 %, monitor dial untouched.</p>
        {split && (
          <>
            <p>Leave both channels' gain, fader and monitor send where they are. Nothing can see the Hi-Z channel's own gain knob.</p>
            <p>Guitar volume at 0 while the pedal plays.</p>
          </>
        )}
      </div>

      <div className="lm-row">
        <label className="field">
          <span>Output</span>
          <select value={rig.output} disabled={busy} onChange={(e) => setRig({ output: e.target.value })}>
            {withCurrent(devices?.outputs, rig.output).map((name) => <option key={name}>{name}</option>)}
          </select>
        </label>
        <label className="field">
          <span>Input</span>
          <select value={rig.input} disabled={busy} onChange={(e) => setRig({ input: e.target.value })}>
            {withCurrent(devices?.inputs, rig.input).map((name) => <option key={name}>{name}</option>)}
          </select>
        </label>
      </div>
      {devices?.problem && <p className="detail-note error">{devices.problem}</p>}

      <ul className="lm-readouts" aria-label="The loop">
        <li className="vfd">playback gain {signed(rig.playback_gain_db)} dB</li>
        <li className="vfd">recorder offset {signed(rig.offset_db)} dB</li>
        <li className="vfd">delay {rig.delay_ms === null ? "–" : `${rig.delay_ms.toFixed(1)} ms`}</li>
        <li className="vfd">Empty baseline {rig.baseline_slope === null ? "–" : rig.baseline_slope.toFixed(2)}</li>
        <li className="vfd">{rig.probed_at === null ? "not probed" : `probed ${clock(rig.probed_at)}`}</li>
        <li className="vfd">
          {calibrateFailed ? "calibrate failed" : rig.calibrated_at === null ? "not calibrated" : `calibrated ${clock(rig.calibrated_at)}`}
        </li>
        {probe && (
          <li className="vfd">
            {split ? "mute" : "marker"} {probeDb === null ? "–" : `${signed(probeDb, split ? 1 : 2)} dB`}
          </li>
        )}
      </ul>

      <div className="lm-row">
        <button className="button primary" disabled={busy || auxWhy !== null} title={auxWhy ?? undefined} onClick={() => act(() => api.lmProbe())}>
          Probe
        </button>
        <button className="button" disabled={busy} title="A 440 Hz tone through the pedal. It says which half of the loop is broken." onClick={() => act(() => api.lmTone())}>
          Test tone
        </button>
        <span className="segmented" role="group" aria-label="Solve">
          <button aria-pressed={solve === "gain"} onClick={() => setSolvePick("gain")}>Gain</button>
          <button
            aria-pressed={solve === "offset"}
            disabled={!hasLevel}
            title={hasLevel ? undefined : split ? NO_LEVEL : NO_GAIN}
            onClick={() => setSolvePick("offset")}
          >
            Offset
          </button>
        </span>
        <label className="field">
          <span>DI</span>
          <select value={clipName} onChange={(e) => setClip(e.target.value)}>
            <option value="">Newest DI</option>
            {lm.clips.map((c) => (
              <option key={c.name} value={c.name} disabled={!usable(c)}>{clipLabel(c, rig.setup)}</option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Start (s)</span>
          <input type="number" min={0} step={1} value={start} onChange={(e) => setStart(e.target.value)} />
        </label>
        <label className="field">
          <span>Length (s)</span>
          <input type="number" min={1} step={1} value={length} onChange={(e) => setLength(e.target.value)} />
        </label>
        <button className="button primary" disabled={busy || calibrateWhy !== null} title={calibrateWhy ?? undefined} onClick={calibrate}>
          Calibrate
        </button>
      </div>
      {tone && <p className={`detail-note${tone.passed ? "" : " error"}`} role="status">Test tone: {tone.verdict}.</p>}
      {/* The cable line above the loop already says when the aux cable is not in. */}
      {!auxWhy && calibrateWhy && <p className="lm-hint">Calibrate: {calibrateWhy}.</p>}
      {split ? (
        <p className="lm-hint">Hi-Z gain, or record a take and calibrate with Gain: both set the playback level</p>
      ) : (
        <p className="lm-hint">After the monitor dial moves, calibrate with Offset before you record another DI.</p>
      )}

      <div className="lm-checks">
        {CHECKS.map(({ kind, label }) => {
          const checks = rig.checks.filter((c) => c.kind === kind);
          if (!checks.length) return null;
          return (
            <div key={kind}>
              <h3>{label}</h3>
              <ul>
                {checks.map((c) => (
                  <li key={c.name}>
                    <span className={`led ${c.passed ? "lm-pass" : "lm-fail"}`} aria-label={c.passed ? "passed" : "failed"} />
                    {c.text}
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </div>
    </section>
  );
}

/** The running job with its Stop, the live input level, and Clear the scratch slot after the error that
 * asks for it. On both pages; nothing shows while there is nothing to say. */
export function JobBar({ lm, onState }: { lm: LevelMatch; onState: (s: LevelMatch) => void }) {
  const { act, levelmatch } = usePedal();
  const job = levelmatch.job ?? lm.job;
  const busy = job !== null;
  const level = levelmatch.level;
  // The last job found a patch g3xn did not put on the scratch slot. Clear shows only next to that error.
  const scratchTaken = lm.last?.error?.includes(CLEAR_ASK) ? lm.last.error : null;
  const clearScratch = async () => {
    const done = await act(() => api.lmClearScratch(), (r) =>
      r.kept ? `Scratch slot ${r.cleared} cleared. The old patch is kept in ${r.kept}.` : `Scratch slot ${r.cleared} cleared.`);
    if (done) api.levelMatch().then(onState, () => {});
  };
  if (!job && !level && !scratchTaken) return null;

  return (
    <section className="lm-rig lm-jobbar" aria-label="The running job">
      {job && (
        <div className="lm-job" role="status">
          <span className="vfd">{job.doing || job.kind}</span>
          <span className="meter-bar" aria-hidden="true">
            {job.progress !== null && <span style={{ width: `${Math.min(job.progress, 1) * 100}%` }} />}
          </span>
          {job.kind === "record_all" && <a className="button primary" href={RECORD_ALL_HREF}>Open Record all</a>}
          <button className="button" onClick={() => act(() => api.lmStop(KEEPS.includes(job.kind)))}>
            {KEEPS.includes(job.kind) ? "Stop and keep" : "Cancel"}
          </button>
        </div>
      )}
      {level && <LiveMeter level={level} />}
      {scratchTaken && (
        <div className="lm-row">
          <p className="detail-note error" role="alert">{scratchTaken}.</p>
          <button className="button" disabled={busy} title="Write an Empty patch over the scratch slot. The old patch is kept in a file." onClick={clearScratch}>
            Clear the scratch slot
          </button>
        </div>
      )}
    </section>
  );
}

/** The live input level while a take or a listen runs: 30 segments, the dBFS number and the state. */
export function LiveMeter({ level }: { level: NonNullable<ReturnType<typeof usePedal>["levelmatch"]["level"]> }) {
  return (
    <div className="lm-meter">
      <span className="tuner-meter compact" aria-hidden="true">
        {METER.map((floor) => {
          const peak = level.peak_db > floor && level.peak_db <= floor + 2;
          return <span key={floor} className={`seg${level.db > floor ? " lit" : ""}${peak ? " lm-peak" : ""}`} />;
        })}
      </span>
      <span className="vfd">{level.db.toFixed(0)} dBFS</span>
      <span>{level.recording ? `recording ${level.seconds.toFixed(1)} s` : "waiting for you to play"}</span>
    </div>
  );
}

/** A device list with the rig's own name in it, even when that device isn't listed. */
function withCurrent(names: string[] | undefined, current: string): string[] {
  const list = names ?? [];
  return list.includes(current) ? list : [current, ...list];
}
