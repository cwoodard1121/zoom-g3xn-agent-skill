// Record all: a DI for every song, one after another, with the guitar in. Its own page inside Levels.
// Before a run it shows the songs and the two times, during a run the song in large text, and after a
// run the result, with Record again for each song.
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { api, ApiError, isRecordAll } from "../api";
import type { LevelMatch, LmDone, LmPatchSummary, LmRecordAll, LmRecordAllJob, LmRecordAllSong } from "../api";
import { cableWhy, LiveMeter } from "../components/LevelRig";
import { usePedal } from "../pedal";

const TAKE = { min: 1, max: 240, start: "30" }; // seconds of each take, from the first note
const LEAD = { min: 0, max: 60, start: "6" }; // seconds of the count-down before each song
const WAITING = "waiting for you to play"; // the job's `doing` while the take waits for the first note
const NO_DAEMON = "Can't reach the g3xn daemon. Is it running?";

/** The patch has a DI: the daemon's own "Record the DI" step is done. */
const hasDi = (p: LmPatchSummary) => p.steps.find((s) => s.key === "di")?.status === "done";
const dbfs = (db: number) => `${db.toFixed(1).replace("-", "−")} dBFS`;
const by = (song: string, artist: string) => (artist ? `${song} by ${artist}` : song);

/** The last run's result, when the last job was Record all and it ended without an error. */
function lastResult(last: LmDone | null): LmRecordAll | null {
  return last && last.job.kind === "record_all" && last.error === null && last.result ? (last.result as LmRecordAll) : null;
}

/** The list with a "Record again" run's songs put in place of the old rows. */
function merge(old: LmRecordAll, again: LmRecordAll): LmRecordAll {
  const songs = old.songs.map((s) => again.songs.find((n) => n.pid === s.pid) ?? s);
  const added = again.songs.filter((n) => !old.songs.some((s) => s.pid === n.pid));
  return { ...old, songs: [...songs, ...added] };
}

export function RecordAll({ lm, onState }: { lm: LevelMatch; onState: (s: LevelMatch) => void }) {
  const { act, levelmatch } = usePedal();
  const [take, setTake] = useState(TAKE.start);
  const [lead, setLead] = useState(LEAD.start);
  const [all, setAll] = useState(false); // also record the songs that have a DI
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<LmRecordAll | null>(() => lastResult(lm.last));
  const [showResult, setShowResult] = useState(true); // false: "Set up a new run" was pressed
  const again = useRef<string | null>(null); // the song a "Record again" run is for

  const job = levelmatch.job ?? lm.job;
  const run = isRecordAll(job) ? job : null;

  // A run that ends shows its result here. A "Record again" run puts its song back into the list.
  const seen = useRef(levelmatch.done?.n ?? 0);
  useEffect(() => {
    const done = levelmatch.done;
    if (!done || done.n <= seen.current) return;
    seen.current = done.n;
    if (done.job.kind !== "record_all") return;
    const pid = again.current;
    again.current = null;
    if (done.error !== null) {
      if (done.error !== "stopped") setError(done.error);
      setShowResult(false); // the songs list, with the error above it
      return;
    }
    const r = done.result as LmRecordAll;
    setResult((old) => (pid && old ? merge(old, r) : r));
    setShowResult(true);
  }, [levelmatch.done]);

  const takeN = Number(take);
  const leadN = Number(lead);
  const numbersWhy =
    take.trim() === "" || !(takeN >= TAKE.min && takeN <= TAKE.max) ? `The take length is ${TAKE.min} to ${TAKE.max} seconds.`
    : lead.trim() === "" || !(leadN >= LEAD.min && leadN <= LEAD.max) ? `The lead-in is ${LEAD.min} to ${LEAD.max} seconds.`
    : null;
  const busyWhy = job && !run ? `Another job is running: ${job.doing || job.kind}. Wait for it to end.` : null;
  const needGuitar = cableWhy(lm.cable, "guitar"); // null on the split rig, and when the guitar is in

  // patches null: every song in queue order. One pid: "Record again" for that song, DI or not.
  const start = async (patches: string[] | null) => {
    setError(null);
    again.current = patches ? patches[0] : null;
    try {
      await api.lmRecordAll({ seconds: takeN, lead_seconds: leadN, only_missing: patches ? false : !all, patches });
    } catch (e) {
      again.current = null;
      setError(e instanceof ApiError ? e.message : NO_DAEMON);
    }
  };
  const guitarIn = async () => {
    const s = await act(() => api.lmRig({ cable: "guitar" }), () => "Guitar in. Guitar volume at 9.");
    if (s) {
      onState(s);
      setError(null);
    }
  };

  const errorNote = error && <p className="detail-note error" role="alert">{error}</p>;
  const guitarRow = needGuitar && (
    <div className="lm-row">
      <p className="lm-hint">The guitar goes in the pedal for Record all. Plug it in, then press Guitar in.</p>
      <button className="button primary" disabled={job !== null} onClick={guitarIn}>Guitar in</button>
    </div>
  );

  if (run) return <Running run={run} />;

  if (result && showResult) {
    return (
      <Done
        result={result}
        againWhy={numbersWhy ?? busyWhy}
        onAgain={(pid) => start([pid])}
        onNew={() => {
          setShowResult(false);
          setError(null);
        }}
      >
        {errorNote}
        {guitarRow}
      </Done>
    );
  }

  const songs = lm.queue.filter((p) => p.id !== "ref" && p.status !== "removed");
  const withDi = songs.filter(hasDi);
  const picked = all ? songs : songs.filter((p) => !hasDi(p));

  if (songs.length === 0) {
    return <p className="empty">There are no songs yet. Build the queue on the Levels page first.</p>;
  }

  return (
    <div className="lm-actions lm-all-setup">
      <h2>Songs to record: {picked.length}</h2>
      {picked.length > 0 ? (
        <ol className="lm-takes" aria-label="Songs to record">
          {picked.map((p) => (
            <li key={p.id} data-state={hasDi(p) ? "recorded" : "todo"}>
              <span className="led" aria-hidden="true" />
              <span>
                <b>{p.song || p.name}</b>
                {p.artist && <small>{p.artist}</small>}
              </span>
              <span>{hasDi(p) ? "Has a DI: records it again" : "No DI yet"}</span>
            </li>
          ))}
        </ol>
      ) : (
        <p className="lm-hint">Every song has a DI. Tick the box below to record them again.</p>
      )}
      {withDi.length > 0 && (
        <label className="check">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
          Also record the {withDi.length} {withDi.length === 1 ? "song that has" : "songs that have"} a DI already
        </label>
      )}

      <div className="lm-row">
        <label className="field">
          <span>Take length (s)</span>
          <input type="number" min={TAKE.min} max={TAKE.max} step={1} value={take} onChange={(e) => setTake(e.target.value)} />
        </label>
        <label className="field">
          <span>Lead-in (s)</span>
          <input type="number" min={LEAD.min} max={LEAD.max} step={1} value={lead} onChange={(e) => setLead(e.target.value)} />
        </label>
      </div>
      <p className="lm-hint">
        For each song the lead-in counts down first. The take then starts at your first note and runs for the take length.
      </p>
      {numbersWhy && <p className="lm-hint">{numbersWhy}</p>}
      {busyWhy && <p className="lm-hint">{busyWhy}</p>}
      {errorNote}
      {guitarRow}
      <div className="lm-run-buttons">
        <button
          className="button primary"
          disabled={picked.length === 0 || numbersWhy !== null || busyWhy !== null}
          onClick={() => start(null)}
        >
          Start: record {picked.length} {picked.length === 1 ? "song" : "songs"}
        </button>
      </div>
    </div>
  );
}

/** A run in progress: the song in large text, the count-down, what comes next and the last take. */
function Running({ run }: { run: LmRecordAllJob }) {
  const { act, levelmatch } = usePedal();
  const waiting = run.phase === "recording" && run.doing === WAITING;
  const before = run.takes[run.takes.length - 1] ?? null; // the song just finished
  // Redo during a lead-in records the song before. During a take it starts this song again.
  const redo = run.phase === "lead" ? (before ? `Record ${before.song} again` : null) : "Start this song again";
  const phase = run.phase === "lead" ? "Get ready" : waiting ? "Play now" : "Recording";

  return (
    <>
      <div className="lm-run">
        <p className="lm-run-count">Song {run.index + 1} of {run.total}</p>
        <h2 className="lm-run-song">{run.song}</h2>
        {run.artist && <p className="lm-run-artist">{run.artist}</p>}
        <p className={`lm-run-phase vfd${run.phase === "recording" ? " is-recording" : ""}`} role="status">
          <span>{phase}</span>
          <span className="lm-run-seconds">{Math.ceil(run.seconds_left)}</span>
          <span className="visually-hidden"> seconds</span>
        </p>
        {waiting && <p className="lm-run-next">The take starts at your first note.</p>}
        {run.phase === "recording" && levelmatch.level && <LiveMeter level={levelmatch.level} />}
        <span className="meter-bar" aria-hidden="true">
          {run.progress !== null && <span style={{ width: `${Math.min(run.progress, 1) * 100}%` }} />}
        </span>
        <p className="lm-run-next">{run.next ? `Next: ${by(run.next.song, run.next.artist)}` : "This is the last song."}</p>
        {before && run.peak_db !== null && (
          <p className={`lm-run-next${run.too_hot ? " is-hot" : ""}`}>
            Last take, {before.song}: peak {dbfs(run.peak_db)}.
            {run.too_hot &&
              (run.phase === "lead"
                ? ` Too hot. Turn the guitar down a little, then press Record ${before.song} again.`
                : " Too hot. Record it again when the run ends.")}
          </p>
        )}
      </div>

      <div className="lm-run-buttons">
        <button className="button" onClick={() => act(() => api.lmRecordAllSkip(), () => `Skipped ${run.song}.`)}>
          Skip this song
        </button>
        <button
          className="button"
          disabled={redo === null}
          title={redo === null ? "There is no take to record again yet." : undefined}
          onClick={() => act(() => api.lmRecordAllRedo())}
        >
          {redo ?? "Record again"}
        </button>
        <button className="button danger" onClick={() => act(() => api.lmStop(true), () => "Stopped. The songs done keep their DI.")}>
          Stop
        </button>
      </div>
      <p className="lm-hint">Stop keeps the songs done. The take in progress is dropped.</p>

      {run.takes.length > 0 && (
        <>
          <h2 className="lm-all-heading">Done so far</h2>
          <SongList songs={run.takes} />
        </>
      )}
    </>
  );
}

/** A finished run: the counts and every song, each with Record again. */
function Done({ result, againWhy, onAgain, onNew, children }: {
  result: LmRecordAll;
  againWhy: string | null;
  onAgain: (pid: string) => void;
  onNew: () => void;
  children: ReactNode;
}) {
  const { songs } = result;
  const recorded = songs.filter((s) => s.clip !== null).length;
  const skipped = songs.filter((s) => s.skipped).length;
  const hot = songs.filter((s) => s.too_hot).length;
  return (
    <>
      <div className="lm-run">
        <p className="lm-run-count">{result.stopped ? "Stopped" : "Finished"}</p>
        <h2 className="lm-run-song">
          {recorded} recorded, {skipped} skipped, {hot} too hot
        </h2>
        {hot > 0 && <p className="lm-run-next is-hot">A take over −1 dBFS is too hot. Turn the guitar down a little and record it again.</p>}
      </div>
      {children}
      {againWhy && <p className="lm-hint">Record again: {againWhy}</p>}
      <SongList songs={songs} onAgain={onAgain} againDisabled={againWhy !== null} />
      <div className="lm-run-buttons">
        <button className="button primary" onClick={onNew}>Set up a new run</button>
      </div>
    </>
  );
}

/** Songs of a run, each with what happened to it. */
function SongList({ songs, onAgain, againDisabled = false }: {
  songs: LmRecordAllSong[];
  onAgain?: (pid: string) => void;
  againDisabled?: boolean;
}) {
  return (
    <ol className="lm-takes" aria-label="Takes">
      {songs.map((s, i) => {
        const state = s.skipped ? "skipped" : s.clip === null ? "failed" : s.too_hot ? "hot" : "recorded";
        const said =
          state === "skipped" ? "Skipped"
          : state === "failed" ? "Nothing kept"
          : `${state === "hot" ? "Too hot" : "Recorded"}: peak ${dbfs(s.peak_db ?? 0)}${s.seconds === null ? "" : `, ${s.seconds.toFixed(0)} s`}`;
        return (
          <li key={`${i}-${s.pid}`} data-state={state}>
            <span className="led" aria-hidden="true" />
            <span>
              <b>{s.song}</b>
              {s.artist && <small>{s.artist}</small>}
            </span>
            <span>{said}</span>
            {onAgain && (
              <button className="button" disabled={againDisabled} onClick={() => onAgain(s.pid)}>
                Record again
              </button>
            )}
            {!s.skipped && s.problems.map((p) => <p key={p} className="detail-note error">{p}</p>)}
          </li>
        );
      })}
    </ol>
  );
}
