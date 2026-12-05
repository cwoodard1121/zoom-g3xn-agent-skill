# Rig page: run the Linux rig-engine from the app (#13)

## Goal

Cameron's guitar rig is moving to the C++ `rig-engine` on the MSI laptop under Ubuntu (repo
`cwoodard1121/jam-rig`, `engine/`). The engine already makes the sound, levels it, and takes the Zoom's
stomps and patch changes by itself. This adds a **Rig** page to the g3xn app so the rig can be run from the
main PC's browser and from the phone. The page covers:
- picking a preset
- flipping stomps
- turning knobs
- watching the levels
- checking the round trip
- level matching

## Facts

1. **The engine's control socket:**
   - JSON lines on `/run/rig-engine/engine.sock` (group `audio`). Optionally also TCP, `127.0.0.1:7878` in `linux/rig.json`.
   - The protocol is in `jam-rig/engine/PROTOCOL.md`. Commands: `status list get load stomp set master save revert subscribe measure level zoom`.
   - Events: `meters` (30 Hz), and `state` after every change.
2. **The Zoom hookup lives in the engine, not g3xn.**
   - Through the ALSA sequencer, the engine puts the Zoom in editor mode.
   - A patch change on the pedal loads the preset with that `zoom.slot`. A stomp flips the block mapped in `zoom.fx`.
   - A stomp from a client is mirrored to the Zoom.
   - This works with the daemon down.
3. **Presets:** 24 of them in `jam-rig/presets`: the HALOWEEN gig (`new-gig-c9d401`), plus Snow, Under the Bridge and the funk jam.
   - Each has `song`, `zoom` {slot, patch, fx} and `trim_stomps`.
   - They're all leveled to -15.5 LUFS on the reference DI.
   - Their slots come from the 2026-10-25 backup. `tools/zoom_twins.py --resync <backup>` moves them to the pedal's current layout by patch name.
4. **The g3xn daemon:**
   - FastAPI, serving the app, with live events on the WebSocket `/api/events`.
   - Paired phones reach every `/api` route except `/api/remote*` and `/api/github*` (level-match spec, fact 12).
5. **On the rig box,** the daemon and the engine run on the same machine. Cameron reaches the page from the main PC through Tailscale or `rig.local`, and from the phone through pairing.
6. **The app:**
   - Pages are entries in `VIEWS` in `app/src/App.tsx`, switched by the URL hash.
   - API helpers live in `app/src/api.ts`. The look is the rack-unit style in `DESIGN.md`.
7. **Pedal access:** while the engine has the Zoom in editor mode, g3xn's own pedal worker can still open the Zoom's port. Both send editor-on. Nobody has checked yet on Linux that two clients on the Zoom's port get along.
8. **The engine has never run on real hardware.** WSL has no sound card and no MIDI sequencer.

## Decisions

These are proposals. Cameron was away when this was written ("ok autonomously", 2026-12-04), so the Step 1
questions were not asked. **Each one needs his OK.** The recommended option is the one in the Choice column.

| Question | Options | Choice (proposed) |
|---|---|---|
| Where does the page talk to the engine? | the daemon proxies the socket / the browser talks to the engine directly | The daemon proxies it. One origin, phone pairing and Tailscale already work, and the engine stays local-only |
| How do live meters reach the page? | over the existing `/api/events` WebSocket / a second WebSocket / polling | `/api/events`, as new event types `rig.meters` (throttled to 15 Hz for phones) and `rig.state` |
| What can a paired phone do? | everything / everything but save and level / read-only | Everything but save, level and master. Those change files or the whole board's volume |
| Who owns the Zoom when the engine runs? | the engine / g3xn / both | The engine. On the rig box the daemon starts with its pedal worker off (`--no-pedal`). The pedal pages show "the rig owns the Zoom" |
| Which page first? | one Rig page / Rig + a separate Levels-for-rig page | One Rig page. Level match is a button on it |
| What if the engine isn't running? | hide the page / show it with "engine not running" | Show it, with the socket path and `systemctl status rig-engine` as the fix |

## Design choices made here

| Question | Choice | Why |
|---|---|---|
| Socket client | `g3xn/rig.py`: one connection, a reader thread, requests matched by `id`, events forwarded to the daemon's broadcast, reconnect every 2 s | Facts 1 and 4 |
| Address | `G3XN_RIG` env or `~/.g3xn/rig.json`: `unix:/run/rig-engine/engine.sock` (default) or `tcp:host:port` | The main PC can test against an engine reached by TCP |
| Routes | `GET /api/rig` (status) · `GET /api/rig/presets` · `GET /api/rig/preset` · `POST /api/rig/load` · `POST /api/rig/stomp` · `POST /api/rig/set` · `POST /api/rig/save` · `POST /api/rig/revert` · `POST /api/rig/master` · `POST /api/rig/measure` · `POST /api/rig/level` | Each one maps to a single engine command (fact 1) |
| Refusals | 503 when the engine is unreachable. The engine's `error` comes back as 400. Phones get 403 on save, level and master | Decisions table |
| Page layout | The top bar shows the preset picker (grouped by gig, with song, artist and Zoom slot), the dirty mark, and save/revert. Below it, rack units in signal order (gate, comp, octave, drive, ds2, boost, amp, cab, chorus, echo, reverb), each with an on/off and its knobs. Meters sit at the side: in, out, gate, comp, limiter, dropouts. At the bottom: master, round trip, level match | Fact 6. Same order as the engine's chain |
| Knob edits | Sent at most 20 times a second while dragging, and once more on release | Keeps the socket quiet. The engine applies every edit at once |
| Tests | `tests/test_rig.py` runs a fake engine (a Python socket server that speaks PROTOCOL.md) for the client and routes. The page gets a typecheck and a build | Fact 8: no real engine in CI |

## Scope

- `g3xn/rig.py` (the client)
- the daemon routes and event forwarding
- the phone permissions
- `app/src/views/Rig.tsx` and its API helpers
- `--no-pedal` for the daemon
- tests with a fake engine

## Out of scope

- Editing the Zoom map (`zoom.fx`) from the page.
- A tuner. The Zoom has one.
- A per-stomp lift (`lift_db`) editor.
- NAM capture or IR file pickers. The paths are edited in the preset JSON for now.
- Anything that needs the engine on real hardware first: latency targets, the expression pedal.

## Success check

On the rig box, with the engine running:
1. Open the app from the main PC and pick **Snow**. The engine plays Snow.
2. Stomp the Zoom's DIST 1 (position 0). The page's ds2 unit lights within a second.
3. Turn `amp.drive` on the page. The sound changes with no clicks.
4. Press round trip. A number comes back.
5. On the phone, flip ds2. The Zoom's LED follows.
