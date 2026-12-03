# Track A checklist: level match engine (#9)

Plan: `docs/plans/2026-12-02-level-match-engine.md`. Spec: `docs/specs/2026-12-02-level-match-engine-design.md`.

Track A ticks its tasks and its side of the interface checklist here. A task is ticked once its tests are green, the whole suite passes and the commit is pushed.

## Tasks

- [x] A1. Analysis on synthetic signals (`g3xn/sound.py`, `tests/test_sound.py`, 17 tests)
- [x] A2. Audio: WAV files, devices, the gate and the fake loop (`g3xn/audio.py`, `tests/test_audio.py`, 22 tests)
- [x] A3. Pedal-side hooks (`g3xn/daemon.py` worker, `g3xn/sim.py`, `g3xn/service.py`, `tests/test_levelmatch_hooks.py`, `tests/lm_fixtures.py`, 9 tests)
- [ ] A4. The session: queue, plan, notes and decisions (`g3xn/levelmatch.py`, `tests/test_levelmatch.py` StoreTest, 24 tests)
- [ ] A5. The jobs: record, probe, Hi-Z gain, calibrate, measure, listen, save (`tests/test_levelmatch.py` EngineTest, 33 tests)
- [ ] A6. Daemon routes and the event (`tests/test_levelmatch_daemon.py`, 21 tests)
- [ ] A7. MCP tools and the chat (`tests/test_levelmatch_mcp.py`, 9 tests)
- [ ] A8. Docs, the extra, the release and the whole suite

## Interface checklist (Track A's side)

A block is ticked here when its Track A route or tool and its named tests are in and green.

- [ ] GET /api/levelmatch
- [ ] GET /api/levelmatch/devices
- [ ] PUT /api/levelmatch/rig
- [ ] POST /api/levelmatch/queue
- [ ] GET /api/levelmatch/decisions?since=&patch=
- [ ] GET /api/levelmatch/patches/{id}
- [ ] PUT /api/levelmatch/patches/{id}
- [ ] POST /api/levelmatch/probe
- [ ] POST /api/levelmatch/hiz
- [ ] POST /api/levelmatch/calibrate
- [ ] POST /api/levelmatch/record
- [ ] POST /api/levelmatch/patches/{id}/measure
- [ ] POST /api/levelmatch/patches/{id}/listen
- [ ] POST /api/levelmatch/patches/{id}/notes
- [ ] POST /api/levelmatch/patches/{id}/decision
- [ ] POST /api/levelmatch/patches/{id}/save
- [ ] GET /api/levelmatch/job
- [ ] POST /api/levelmatch/job/stop
- [ ] GET /api/levelmatch/patches/{id}/wave?version=&listen=&columns=
- [ ] GET /api/levelmatch/patches/{id}/spectrum?versions=1,3
- [ ] POST /api/mode (changed)
- [ ] The pedal routes in spec Threads rule 9 (changed)
- [ ] event {"type": "levelmatch", "kind": "job" | "level" | "changed" | "done", ...}
- [ ] MCP level_match_status
- [ ] MCP level_match_setup
- [ ] MCP level_match_patch
- [ ] MCP level_match_check
- [ ] MCP level_match_hiz
- [ ] MCP level_match_record
- [ ] MCP level_match_listen
- [ ] MCP level_match_measure
- [ ] MCP level_match_note
- [ ] MCP level_match_decisions
- [ ] MCP level_match_decide
- [ ] MCP level_match_save
- [ ] MCP level_match_job

## Deviations

1. A1, `sound.drift`. The plan's outline says drift "returns end lag minus start lag". Test 9 wants 480 ± 2 for a 480-sample stretch over 60 s. The plain difference reads 456, because the two 3 s window centres sit 57 s apart, not 60 s. So `drift` scales the difference by `len / (len - window)` and returns the drift over the whole excerpt. That is also the number `stretch(take, -drift)` needs.
2. A1, `sound.align`. A plain argmax of the cross-correlation read 472.6 on test 9. A clock drift smears the peak into a plateau as wide as the drift across one window, and the argmax lands anywhere on it. `align` now returns the centre of the strongest peak: the correlation-weighted mean lag over the run above half its height. A clean delay still reads as its exact sample (test 8).
3. A1, extra names in `g3xn/sound.py`: `clipped(x)` (samples at or over 0.999, used by `levels`), and `k_weight(x, rate=RATE)` takes the rate that the plan says it refuses. These are Track A internals, not part of the contract.
4. A2, `audio._sd()`. The plan says `_sd()` catches `(ImportError, OSError)`. Tests 20 and 22 replace `_sd` with a function that raises, so the callers catch instead: `devices()` and `installed()` catch both errors, and every other caller turns them into the spec's 400 text "level match has no sound here: it needs numpy and sounddevice: pip install g3xn[levelmatch]".
5. A2, test 16 also checks `SoundCard.record`. Its `position()` reads 0.05 s per block read, and None after. No other test covers `record` on the fake module, and the test count stays 22.
6. A2, extra names in `g3xn/audio.py`: `patch_sound(block, patch)` (SimLoop's default process), `strum()` (SimLoop's default guitar), `TakeGate.seconds` (kept so far, for the `level` event), `TakeGate.fed`, and `SoundCard.names` and `SoundCard.channels`. `SoundCard.close()` and `SimLoop.close()` stop the loop for good, so the engine makes one loop per job.
7. A2, device names match in any case: "benq" finds "BenQ GW2475H (Intel(R) Display Audio)".
8. A2, `SoundCard` finds its output and its input on one device list. A PortAudio reload numbers every device again. So when the input needs a reload, the output's number from before it is stale. Test 19 also checks this case: the Rocksmith replugged, and the stream opens on the BenQ's new number.
9. A1, `sound.levels`. The plan says `offset_db` is added to loudness and VU. A -99 reading means nothing played, so it stays -99 and gets no offset. Peak always gets the offset.
10. A3, `daemon._effect_in`. The plan keeps it as an alias of `service.effect_in` for old callers. The stomp route was its only caller, so that route now calls `service.effect_in`, and the alias is gone.
11. A3, the watcher stamp. The plan says the worker stamps `time.perf_counter()` and passes the events. The spec's contract is `fn(pedal, events)`, so the worker passes no stamp. It calls the watchers first, right after `pedal.events()` returns, so a watcher that stamps its own time on entry gets the same moment.
12. A3, `service.write_patch` checks `problems()` before it keeps the old patch, so a refused write leaves no file in `replaced/`. Its text is `pedal.write`'s: "refusing to write: ...". `write_tone` now goes through it, so a bad tone over a full slot names the bad tone first.
13. A3, `tests/test_levelmatch_hooks.py` has two classes. `HooksTest` (5 tests) needs no worker. `WatchTest` (4 tests) runs a `PedalWorker` and skips without the app extra, as `test_daemon.py` does.
14. A3, `VirtualPedal.press` takes the raw chain position, as `turn_knob` and `set_enabled` do. MS 1959 takes two positions. So in the A4 fixture's p107 chain (Comp, MS 1959, AnalogCho), AnalogCho sits at raw position 3, not 2. A5 tests 23 and 29 press position 3 for AnalogCho.
