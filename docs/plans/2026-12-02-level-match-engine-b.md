# Track B checklist: level match screen (#9)

Plan: docs/plans/2026-12-02-level-match-engine.md
Spec: docs/specs/2026-12-02-level-match-engine-design.md
Worktree: `C:\Users\camer\Desktop\aiprojects\zoom-levelmatch-b`, branch `feat/level-match-engine-b`.
Gate: `cd app && npm run build`.

## Tasks

- [x] B1. The contract in api.ts, the state, the rail link
- [ ] B2. Waveform and spectrum canvases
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

None yet.
