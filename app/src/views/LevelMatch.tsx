// Level match: every song as loud as the UTB strum, one patch at a time.
import { useEffect, useState } from "react";
import { api } from "../api";
import type { LevelMatch as LmState } from "../api";
import { LevelRig } from "../components/LevelRig";
import { SpectrumView } from "../components/SpectrumView";
import { WaveView } from "../components/WaveView";
import { usePedal } from "../pedal";

export function LevelMatch() {
  const { linked, levelmatch } = usePedal();
  const [lm, setLm] = useState<LmState | null>(null);

  // Read again on every change. A reply that comes back after a newer read started is dropped:
  // `changed` and `done` arrive together, and an older reply still shows the finished job.
  useEffect(() => {
    if (!linked) return;
    let gone = false;
    api.levelMatch().then((s) => !gone && setLm(s), () => !gone && setLm(null));
    return () => {
      gone = true;
    };
  }, [linked, levelmatch.rev]);

  return (
    <section aria-labelledby="levels-title">
      <h1 id="levels-title" className="view-title">Level match</h1>
      {lm && !lm.available && <p className="empty vfd">{lm.problem}</p>}
      {lm?.available && <LevelRig lm={lm} onState={setLm} />}
      <WaveView wave={null} />
      <SpectrumView spectrum={null} highlight={null} />
    </section>
  );
}
