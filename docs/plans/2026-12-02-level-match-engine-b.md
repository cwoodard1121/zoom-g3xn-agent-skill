# Track B checklist: level match screen (#9)

Plan: docs/plans/2026-12-02-level-match-engine.md
Spec: docs/specs/2026-12-02-level-match-engine-design.md
Worktree: `C:\Users\camer\Desktop\aiprojects\zoom-levelmatch-b`, branch `feat/level-match-engine-b`.
Gate: `cd app && npm run build`.

## Tasks

- [x] B1. The contract in api.ts, the state, the rail link
- [x] B2. Waveform and spectrum canvases
- [x] B3. The rig bar
- [x] B4. One patch: plan, actions, metrics, versions, notes, decisions
- [x] B5. The page: guards, start panel, queue
- [x] B6. Styles and the Claude strip

## Interface checklist (Track B side)

A block is ticked here when its Track B caller is wired, not only typed in `api.ts`.

- [x] GET /api/levelmatch
- [x] GET /api/levelmatch/devices
- [x] PUT /api/levelmatch/rig
- [x] POST /api/levelmatch/queue
- [x] GET /api/levelmatch/decisions?since=&patch=
- [x] GET /api/levelmatch/patches/{id}
- [x] PUT /api/levelmatch/patches/{id}
- [x] POST /api/levelmatch/probe
- [x] POST /api/levelmatch/hiz
- [x] POST /api/levelmatch/calibrate
- [x] POST /api/levelmatch/record
- [x] POST /api/levelmatch/patches/{id}/measure
- [x] POST /api/levelmatch/patches/{id}/listen
- [x] POST /api/levelmatch/patches/{id}/notes
- [x] POST /api/levelmatch/patches/{id}/decision
- [x] POST /api/levelmatch/patches/{id}/save
- [x] GET /api/levelmatch/job
- [x] POST /api/levelmatch/job/stop
- [x] GET /api/levelmatch/patches/{id}/wave?version=&listen=&columns=
- [x] GET /api/levelmatch/patches/{id}/spectrum?versions=1,3
- [x] POST /api/mode (changed)
- [x] The pedal routes in spec Threads rule 9 (changed)
- [x] event {"type": "levelmatch", "kind": "job" | "level" | "changed" | "done", ...}
- [x] MCP level_match_status
- [x] MCP level_match_setup
- [x] MCP level_match_patch
- [x] MCP level_match_check
- [x] MCP level_match_hiz
- [x] MCP level_match_record
- [x] MCP level_match_listen
- [x] MCP level_match_measure
- [x] MCP level_match_note
- [x] MCP level_match_decisions
- [x] MCP level_match_decide
- [x] MCP level_match_save
- [x] MCP level_match_job

## Deviations

1. B3 item 6: the probe readout reads `lm.last` only, not the newest `done` event too. The `done` event stays in the app's state after a daemon restart, and the readout must be blank then. The view reads the session again on every `done` event (`levelmatch.rev`), so `lm.last` catches up in one request.
2. B3 item 7: the clip picker starts with the option "Newest DI". It sends no `clip`, so the daemon picks the newest clip of the rig's setup. A disabled clip names its reason: "(split rig)", "(swap rig)" or "(clipped)".
3. B3 item 7: when the cable blocks Probe or Calibrate, the button's title is the daemon's 409 text for that cable.
4. B3: the cable buttons and the device pickers are disabled while a job runs, like the setup switch. `PUT /rig` refuses them then anyway.
5. Contract gap, B2: the spec does not say if `LmWave.seconds` is the real excerpt length or the patch's 0 ("to the end of the clip"). `WaveView` draws both envelopes whatever `seconds` holds, because columns need no time. With `seconds` 0 it leaves out the marks, the stomps and the seconds along the bottom.
6. B4: the patch panel has a Target slot field. The interface block for `PUT /patches/{id}` names it, and B4's outline does not. The field shows the slot through `num()` and sends the raw slot. An empty field sends null.
7. B4: the notes feed shows Cameron's decisions next to Claude's notes, newest first. Send note posts a decision of kind `note`. Without the decisions in the feed, a sent note shows nowhere.
8. B4: Approve and Deny act on the picked version. The note box text goes with Approve, Deny and Remove as the decision's `text`.
9. B4: the default DI name is the song in the DI name alphabet. When that name is taken, it gets "-2", "-3" and so on. The trial's `under-the-bridge` exists, and the plan sends no `replace`.
10. B4: an earlier queue patch counts as saved when its `saved_slot` is set.
11. B4: once the approved version is the saved version, Save reads "Saved in slot N" and is disabled. Save is hidden while no slot is known (`next_slot` null), and the bar names the reason.
12. B4: the patch panel lists the stomps a measure replays, read only. Cameron then sees the logged split stomps before the first measure.
13. B4: on the split rig, Record DI checks the Hi-Z gain before the probe, because the Hi-Z gain comes first on that rig.
14. B4: `LevelRig.tsx` now exports `signed`, `clock`, `cableWhy` and `clipLabel`, and `LevelPatch` reuses them. So the B4 commit also stages `LevelRig.tsx`.
15. B4: the clip, start, length, stomp effects and target slot fields are disabled while a job runs on this patch. The daemon refuses `PUT /patches/{id}` then.
16. B5: once a queue exists, the start panel opens with "Build the queue again" and closes with "Keep this queue". The plan's Start again path needs the panel while a queue exists, because only then can the session hold work.
17. B5: a queue click opens the patch at once. It then sends `current: true` with no toast on failure. The daemon refuses that request while a job works on the patch, and the screen still opens the patch.
18. B5: a probe, Hi-Z gain or calibrate whose checks did not all pass gives an error toast with the first failed check's text. A listen with problems gives its first problem as an error toast. A measure toast signs its number ("+0.4 LU from the reference."), and with no reference it reads "v3 measured.".
19. B5: the guard for no connected pedal uses the Tone screen's words. `ToneView.tsx` is not Track B's file, so `NoTone` stays where it is. The guard reads "Plug the G3Xn in over USB. It connects by itself." with no semicolon.
20. B5: a built queue gives the toast "The queue holds N patches."
21. B5: the B5 commit also stages `LevelPatch.tsx`, because it now exports `STATUS`. The queue uses those status words.
22. B6: `level_match_measure` with no `version`, `from_version` or `tone` reads "Measure <patch>" in the Claude strip. The daemon then measures the newest version and makes no new one, so the strip does not say "Try a new version".
23. B6: the 760 px rules for the level match classes sit in their own block at the end of the level match section, as the stage side panel's rule does. There `.lm-decide` gets `bottom: 58px`, like `.tone-actions`, because the rail is sticky on a phone.
24. B6: the units in the metrics table ("dB", "LUFS") are in Archivo with no uppercase. The Michroma of `.plan-table th` sets every letter uppercase, and "dB" then reads "DB".

## Notes for the next agent

1. `WaveView.tsx` exports `useGlass`, `Paint`, `AXIS` and `tag`. `SpectrumView.tsx` uses them, so neither needs a new file.
2. B6: `.lm-glass` needs a CSS width and a CSS height. The canvas bitmap follows its CSS size times the pixel ratio. Without a CSS size the canvas grows on every resize.
3. B6: `SpectrumView` puts its legend in `ul.chips.lm-legend` with `li.chip` items. Each item sets its own text colour inline from the curve's CSS variable. The items have no `data-group`, so `.chip` gives them no plate. Give `.lm-legend .chip` a dark surface.
4. B4 renders `WaveView` and `SpectrumView` in `LevelPatch` and takes the temporary use out of `views/LevelMatch.tsx`.
5. The `lm-` classes after B3: `lm-checks`, `lm-fail`, `lm-glass` (and `lm-glass tall`), `lm-hint`, `lm-job`, `lm-legend`, `lm-meter`, `lm-pass`, `lm-peak`, `lm-readouts`, `lm-rig`, `lm-row`. No id or aria attribute holds `lm-`.
6. B6 in `LevelRig`: `.lm-rig h2` is the Michroma label. Its text is "Rig", so the CSS sets it uppercase. `.lm-rig .field` holds the selects and the number fields on the black panel. `.lm-checks` holds one `div` per kind with an `h3` and a `ul`. Each check's LED is `span.led.lm-pass` (lit green) or `span.led.lm-fail` (lit red). `.lm-job .meter-bar` is a `span` and needs a block size. `.lm-peak` is the peak segment in `.tuner-meter.compact`. `.lm-readouts` is a `ul` of `li.vfd` readouts.
7. Interface blocks still open after B3: queue (B5), patches GET and PUT (B4, B5), record, measure, listen, notes, decision, save (B4), wave and spectrum (B4), the event block (B4 lists the marks), and every MCP block (B6 ClaudeStrip).
8. B6: the class check counts a class in `styles.css` only at a line start or after a space or a comma. So `.led.lm-pass` and `.seg.lm-peak` do not count. Write a selector that puts the `lm-` class after a space, for example `.lm-checks .lm-pass`, or at a line start.
9. B5: the load effect in `views/LevelMatch.tsx` drops a reply that comes back after a newer read started. `changed` and `done` arrive together, and an older reply still shows the finished job in `lm.job`. Keep that guard when the stub's body is replaced.
10. The merged sim run: check that the rig bar leaves its busy state after each job. The rig bar reads `levelmatch.job ?? lm.job`, so a session read that still holds the job after `done` keeps it busy.
11. The `lm-` classes `LevelPatch` adds in B4: `lm-patch`, `lm-head`, `lm-name`, `lm-steps`, `lm-actions`, `lm-marks`, `lm-metrics` (on the table inside `.plan`), `lm-other-rig` (on `th` and `td`), `lm-versions`, `lm-listens`, `lm-notes`, `lm-decide`. It also reuses `lm-row` and `lm-hint`. A step's state is in `data-status` on its `li` (todo, doing, done or skipped), not in a class.
12. B6: `.lm-patch` sits on the aluminium. `.detail-note.error` there needs a dark red. The light red of `.detail-note.error` is for dark panels. Numbers on the aluminium sit in `span.vfd` or `li.vfd`, so they are on glass.
13. The `lm-` classes the view adds in B5: `lm-queue` (the `ol`), `lm-item` (each button, with `.is-open`, `.is-removed` and `data-status`), `lm-start` (the start panel). `.lm-item` holds `span.led`, a `span` with `b` (the song) and `small` (the patch name), and `span.vfd` (the slot). The view's two `.link-button`s sit on the aluminium.
14. After B6 the class check prints nothing. Every Track B task and interface block is ticked. Nothing on this screen has run in a browser yet. Only `npm run build` and the class check ran. The merged sim run (plan Verification 4 and 5) is the first real check.
15. B6 adds `.lm-rig` and `.lm-decide` to the dark-surface lists for `.button`, `.button.primary` and glass fields. `.lm-actions` and `.lm-start` fields join the light field list. `.lm-decide .button.danger` joins the stage's light-red danger rule. `.levels .link-button` joins the GitHub panel's link rule for the aluminium. `.lm-rig` and `.lm-patch` have one `minmax(0, 1fr)` column, so a canvas or a wide select cannot widen the page.
16. The merged sim run: watch the browser console on the first `done` of each job kind. `doneToast` and `LevelPatch` read the result and patch shapes as the spec gives them. A missing field throws inside an effect, and the screen goes blank.
17. The merged sim run: at 760 px, check the rig bar for sideways scroll. Long device names in the selects are the likely cause. The live meter is 7 px segments there.
18. A queue click that the daemon refuses (a job on that patch) leaves `lm.current` on the old patch. A later `show` from Claude for that old patch then changes nothing on the screen, because `lm.current` did not change.
