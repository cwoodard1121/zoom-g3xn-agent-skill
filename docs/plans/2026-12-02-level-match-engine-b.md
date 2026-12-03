# Track B checklist: level match screen (#9)

Plan: docs/plans/2026-12-02-level-match-engine.md
Spec: docs/specs/2026-12-02-level-match-engine-design.md
Worktree: `C:\Users\camer\Desktop\aiprojects\zoom-levelmatch-b`, branch `feat/level-match-engine-b`.
Gate: `cd app && npm run build`.

## Tasks

- [x] B1. The contract in api.ts, the state, the rail link
- [x] B2. Waveform and spectrum canvases
- [ ] B3. The rig bar
- [ ] B4. One patch: plan, actions, metrics, versions, notes, decisions
- [ ] B5. The page: guards, start panel, queue
- [ ] B6. Styles and the Claude strip

## Interface checklist (Track B side)

A block is ticked here when its Track B caller is wired, not only typed in `api.ts`.

- [x] GET /api/levelmatch
- [ ] GET /api/levelmatch/devices
- [ ] PUT /api/levelmatch/rig
- [ ] POST /api/levelmatch/queue
- [x] GET /api/levelmatch/decisions?since=&patch=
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
- [x] GET /api/levelmatch/job
- [ ] POST /api/levelmatch/job/stop
- [ ] GET /api/levelmatch/patches/{id}/wave?version=&listen=&columns=
- [ ] GET /api/levelmatch/patches/{id}/spectrum?versions=1,3
- [x] POST /api/mode (changed)
- [x] The pedal routes in spec Threads rule 9 (changed)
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

None yet.

## Notes for the next agent

1. `WaveView.tsx` exports `useGlass`, `Paint`, `AXIS` and `tag`. `SpectrumView.tsx` uses them, so neither needs a new file.
2. B6: `.lm-glass` needs a CSS width and a CSS height. The canvas bitmap follows its CSS size times the pixel ratio. Without a CSS size the canvas grows on every resize.
3. B6: `SpectrumView` puts its legend in `ul.chips.lm-legend` with `li.chip` items. Each item sets its own text colour inline from the curve's CSS variable. The items have no `data-group`, so `.chip` gives them no plate. Give `.lm-legend .chip` a dark surface.
4. B4 renders `WaveView` and `SpectrumView` in `LevelPatch` and takes the temporary use out of `views/LevelMatch.tsx`.
