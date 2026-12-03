// Record all: a DI for every song, one after another, with the guitar in. Its own page inside Levels.
// Before a run it shows the songs and the two times, during a run the song in large text, and after a
// run the result, with Record again for each song.
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { api, ApiError, isRecordAll } from "../api";
import type { LevelMatch, LmDone, LmPatchSummary, LmRecordAll, LmRecordAllJob, LmRecordAllSong } from "../api";
import { CableBar, cableWhy, CLEAR_ASK, JobBar, LiveMeter } from "../components/LevelRig";
import { usePedal } from "../pedal";

const TAKE = { min: 1, max: 240, start: "30" }; // seconds of each take, from the first note
const LEAD = { min: 0, max: 60, start: "6" }; // seconds of the count-down before each song
const WAITING = "waiting for you to play"; // the job's `doing` while the take waits for the first note
const NO_DAEMON = "Can't reach the g3xn daemon. Is it running?";

/** The patch has a DI: the daemon's own "Record the DI" step is done. */
const hasDi = (p: LmPatchSummary) => p.steps.find((s) => s.key === "di")?.status === "done";
const dbfs = (db: number) => `${db.toFixed(1).replace("-", "−")} dBFS`;
const by = (song: string, artist: string) => (artist ? `${song} by ${artist}` : song);

const KEPT_OLD = "Record again kept nothing. The old DI stays.";
/** Each take's state as a dot. */
const TAKE_DOT = { recorded: "dot ok", hot: "dot bad", failed: "dot bad", skipped: "dot ring idle" } as const;

/** The list with a "Record again" run's songs put in place of the old rows. A new row with no clip
 * (skipped, or nothing kept) leaves the patch's DI as it was, so the old recorded row stays, with one
 * line that says so. */
function merge(old: LmRecordAll, again: LmRecordAll): LmRecordAll {
  const songs = old.songs.map((s) => {
    const n = again.songs.find((a) => a.pid === s.pid);
    if (!n) return s;
    if (n.clip !== null || s.clip === null) return n;
    return s.problems.includes(KEPT_OLD) ? s : { ...s, problems: [...s.problems, KEPT_OLD] };
  });
  const added = again.songs.filter((n) => !old.songs.some((s) => s.pid === n.pid));
  return { ...old, songs: [...songs, ...added] };
}

/** Kept while the app is open, across visits to this page: the list on show, the "Record again" run it
 * waits for (id null until the POST answers), the last job put into the list, and the two times. */
const memo = {
  result: null as LmRecordAll | null,
  again: null as { pid: string; id: number | null } | null,
  applied: "", // id and start time: job ids start again at 1 when the daemon restarts
  take: TAKE.start,
  lead: LEAD.start,
};

/** Put a finished Record all into the kept list, once per job. A "Record again" run goes into the
 * list in place of its song. Null when the job was not Record all or is in the list already. */
function absorb(last: LmDone): { again: boolean } | null {
  const key = `${last.job.id}@${last.job.started_at}`;
  if (last.job.kind !== "record_all" || key === memo.applied) return null;
  memo.applied = key;
  const a = memo.again;
  const again = a !== null && (a.id === null || a.id === last.job.id);
  if (again) memo.again = null;
  if (last.error === null && last.result) {
    const r = last.result as LmRecordAll;
    memo.result = again && memo.result ? merge(memo.result, r) : r;
  }
  return { again };
}

export function RecordAll({ lm, onState }: { lm: LevelMatch; onState: (s: LevelMatch) => void }) {
  const { levelmatch } = usePedal();
  const [take, setTake] = useState(memo.take);
  const [lead, setLead] = useState(memo.lead);
  const [all, setAll] = useState(false); // also record the songs that have a DI
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false); // a Start or Record again waits for the daemon's answer
  const [result, setResult] = useState<LmRecordAll | null>(() => {
    if (lm.last) absorb(lm.last); // a run that ended while this page was closed
    return memo.result;
  });
  const [showResult, setShowResult] = useState(true); // false: "Set up a new run" was pressed

  const job = levelmatch.job ?? lm.job;
  const run = isRecordAll(job) ? job : null;

  // A run that ends shows its result here. A "Record again" run puts its song back into the list, and
  // when it fails the list stays with the error above it.
  const seen = useRef(levelmatch.done?.n ?? 0);
  useEffect(() => {
    const done = levelmatch.done;
    if (!done || done.n <= seen.current) return;
    seen.current = done.n;
    const took = absorb(done);
    if (!took) return;
    setResult(memo.result);
    if (done.error !== null) {
      if (done.error !== "stopped") setError(done.error);
      if (!took.again) setShowResult(false); // the songs list, with the error above it
      return;
    }
    setShowResult(true);
  }, [levelmatch.done]);

  // A cable change answers a cable error.
  useEffect(() => setError(null), [lm.cable]);

  const takeN = Number(take);
  const leadN = Number(lead);
  const numbersWhy =
    take.trim() === "" || !(takeN >= TAKE.min && takeN <= TAKE.max) ? `The take length is ${TAKE.min} to ${TAKE.max} seconds.`
    : lead.trim() === "" || !(leadN >= LEAD.min && leadN <= LEAD.max) ? `The lead-in is ${LEAD.min} to ${LEAD.max} seconds.`
    : null;
  const busyWhy = job && !run ? `Another job is running: ${job.doing || job.kind}. Wait for it to end.` : null;
  // The cable line says what to plug in. The daemon also wants the loop probed, and on the split rig the Hi-Z gain.
  const needGuitar = cableWhy(lm.cable, "guitar"); // null on the split rig, and when the guitar is in
  const readyWhy =
    lm.rig.probed_at === null ? "Probe the loop first, on the Aux in page."
    : lm.rig.setup === "split" && lm.rig.hiz_at === null ? "Measure the Hi-Z gain first, on the Aux in page."
    : null;
  const why = numbersWhy ?? busyWhy ?? readyWhy;
  const blocked = why !== null || needGuitar !== null || pending;

  // patches null: every song in queue order. One pid: "Record again" for that song, DI or not.
  const start = async (patches: string[] | null) => {
    setError(null);
    const before = memo.again;
    const marker = patches ? { pid: patches[0], id: null as number | null } : null;
    memo.again = marker;
    setPending(true);
    try {
      const started = await api.lmRecordAll({ seconds: takeN, lead_seconds: leadN, only_missing: patches ? false : !all, patches });
      if (marker) marker.id = started.id;
    } catch (e) {
      memo.again = before; // no job started: a run already going keeps its marker
      setError(e instanceof ApiError ? e.message : NO_DAEMON);
    } finally {
      setPending(false);
    }
  };

  // JobBar shows the scratch slot error with its Clear button, so the note leaves that one out.
  const errorNote = error && !error.includes(CLEAR_ASK) && <p className="lv-error" role="alert">{error}</p>;
  const times = (
    <div className="lm-row lv-times">
      <label className="field">
        <span>Take length (s)</span>
        <input type="number" min={TAKE.min} max={TAKE.max} step={1} value={take}
          onChange={(e) => setTake((memo.take = e.target.value))} />
      </label>
      <label className="field">
        <span>Lead-in (s)</span>
        <input type="number" min={LEAD.min} max={LEAD.max} step={1} value={lead}
          onChange={(e) => setLead((memo.lead = e.target.value))} />
      </label>
    </div>
  );
  const rigRows = (
    <>
      <CableBar lm={lm} need="guitar" onState={onState} />
      <JobBar lm={lm} onState={onState} />
    </>
  );

  if (run) return <Running run={run} />;

  if (result && showResult) {
    return (
      <Done
        result={result}
        againWhy={why}
        againDisabled={blocked}
        onAgain={(pid) => start([pid])}
        onNew={() => {
          setShowResult(false);
          setError(null);
        }}
      >
        {rigRows}
        {errorNote}
        {times}
      </Done>
    );
  }

  const songs = lm.queue.filter((p) => p.id !== "ref" && p.status !== "removed");
  const withDi = songs.filter(hasDi);
  const picked = all ? songs : songs.filter((p) => !hasDi(p));

  if (songs.length === 0) {
    return (
      <p className="empty-state">
        There are no songs yet. Build the queue on the <a href="#levels/guitar">Guitar in</a> page first.
      </p>
    );
  }

  return (
    <div className="lv-all-setup">
      <section className="card lv-all-songs" aria-labelledby="all-songs-title">
        <div className="card-head">
          <h2 id="all-songs-title">Songs to record: <span className="mono">{picked.length}</span></h2>
        </div>
        {picked.length > 0 ? (
          <ol className="lv-takes" aria-label="Songs to record">
            {picked.map((p) => (
              <li key={p.id} data-state={hasDi(p) ? "recorded" : "todo"}>
                <span className={hasDi(p) ? "dot ok" : "dot ring idle"} aria-hidden="true" />
                <span>
                  <b>{p.song || p.name}</b>
                  {p.artist && <small>{p.artist}</small>}
                </span>
                <span className="mini">{hasDi(p) ? "Has a DI: records it again" : "No DI yet"}</span>
              </li>
            ))}
          </ol>
        ) : (
          <p className="lm-hint lv-all-pad">Every song has a DI. Tick the box below to record them again.</p>
        )}
      </section>
      {withDi.length > 0 && (
        <label className="check">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
          Also record the {withDi.length} {withDi.length === 1 ? "song that has" : "songs that have"} a DI already
        </label>
      )}

      {times}
      <p className="lm-hint">
        For each song the lead-in counts down first. The take then starts at your first note and runs for the take length.
      </p>
      {why && <p className="lm-hint">{why}</p>}
      {rigRows}
      {errorNote}
      <div className="lm-run-buttons">
        <button className="button primary lg" disabled={picked.length === 0 || blocked} onClick={() => start(null)}>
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
      <div className="lm-run lv-run">
        <p className="lm-run-count">Song {run.index + 1} of {run.total}</p>
        <h2 className="lm-run-song">{run.song}</h2>
        {run.artist && <p className="lm-run-artist">{run.artist}</p>}
        <p className={`lm-run-phase lv-phase${run.phase === "recording" ? " is-recording" : ""}`} role="status">
          <span>{phase}</span>
          <span className="lm-run-seconds">{Math.ceil(run.seconds_left)}</span>
          <span className="visually-hidden"> seconds</span>
        </p>
        {waiting && <p className="lm-run-hint">The take starts at your first note.</p>}
        {run.phase === "recording" && levelmatch.level && <LiveMeter level={levelmatch.level} />}
        <span className="lv-progress lv-progress-wide" aria-hidden="true">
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
        <button className="button danger" onClick={() => act(() => api.lmStop(true))}>
          Stop
        </button>
      </div>
      <p className="lm-hint">Stop keeps the songs done. The take in progress is dropped.</p>

      {run.takes.length > 0 && (
        <>
          <h2 className="label lv-all-heading">Done so far</h2>
          <SongList songs={run.takes} />
        </>
      )}
    </>
  );
}

/** A finished run: the counts and every song, each with Record again. */
function Done({ result, againWhy, againDisabled, onAgain, onNew, children }: {
  result: LmRecordAll;
  againWhy: string | null;
  againDisabled: boolean;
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
      <div className="lm-run lv-run">
        <p className="lm-run-count">{result.stopped ? "Stopped" : "Finished"}</p>
        <h2 className="lm-run-song">
          {recorded} recorded, {skipped} skipped, {hot} too hot
        </h2>
        {hot > 0 && <p className="lm-run-next is-hot">A take over −1 dBFS is too hot. Turn the guitar down a little and record it again.</p>}
      </div>
      {children}
      {againWhy && <p className="lm-hint">Record again: {againWhy}</p>}
      <SongList songs={songs} onAgain={onAgain} againDisabled={againDisabled} />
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
    <ol className="lv-takes card" aria-label="Takes">
      {songs.map((s, i) => {
        const state = s.skipped ? "skipped" : s.clip === null ? "failed" : s.too_hot ? "hot" : "recorded";
        const said =
          state === "skipped" ? "Skipped"
          : state === "failed" ? "Nothing kept"
          : `${state === "hot" ? "Too hot" : "Recorded"}: peak ${dbfs(s.peak_db ?? 0)}${s.seconds === null ? "" : `, ${s.seconds.toFixed(0)} s`}`;
        return (
          <li key={`${i}-${s.pid}`} data-state={state}>
            <span className={TAKE_DOT[state]} aria-hidden="true" />
            <span>
              <b>{s.song}</b>
              {s.artist && <small>{s.artist}</small>}
            </span>
            <span className="lv-take-said">{said}</span>
            {onAgain && (
              <button className="button sm" disabled={againDisabled} onClick={() => onAgain(s.pid)}>
                Record again
              </button>
            )}
            {!s.skipped && s.problems.map((p) => <p key={p} className="lv-error">{p}</p>)}
          </li>
        );
      })}
    </ol>
  );
}
