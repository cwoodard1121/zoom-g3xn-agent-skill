# g3xn

**Build, edit and play Zoom G3n / G3Xn patches from code, the command line, or an AI agent.**

> *"Give me the Sultans of Swing tone."* … *"Less fizzy."* … *"Save it to 123."*
> With the Claude plugin you just say what you want and hear it on the pedal.

No ToneLib, no Guitar Lab. `g3xn` talks to the pedal over USB-MIDI, knows every one of its 162 effects by name, and lets you hear a change about a tenth of a second after you make it.

```text
$ g3xn audition examples/texas_blues.json
TEXAS BLUE  (volume 90, DSP 55.5%)
  1. TS Drive   on  Gain=35  Boost=0  Tone=60  VOL=85
  2. FD TWNR    on  Bass=40  MID=50  Treble=55  BRGHT=0  Gain=40  VOL=70  DEPTH=40  SPEED=40
  3. Spring     on  PreD=0  Decay=19  Mix=25  Tail=0

$ g3xn set "FD TWNR" Treble 40     # too ice-picky? hear the fix instantly
$ g3xn save 123                    # keep it
```

> Verified on a G3Xn running firmware 2.20. The G3n uses the same protocol and should work too. Not affiliated with Zoom.

---

## What it can do

| | |
|---|---|
| **Read & write patches** | All 150 slots, byte-exact (every factory and user patch round-trips unchanged) |
| **Build patches offline** | By effect and knob name, with the pedal's own defaults, range checks, chain-length and DSP limits |
| **Audition instantly** | Loads any patch onto a scratch slot (~0.1 s); knob, on/off, volume and name changes go live (<0.1 s) |
| **See what the pedal shows** | Reads the screen text, so you get the numbers and names the pedal displays (FD TWNR's knobs read 10 higher on screen than in the file; Rhythm shows pattern names like `GUIDE`) |
| **Tuner** | Turn it on and stream the note + meter |
| **Effect catalog** | 162 effects: name, group, description, DSP cost, chain positions, every knob's range/default/explanation |
| **Backups** | Dump every slot to `.zptc` files in one command |
| **Gigs** | A setlist file → consecutive slots, with a plan showing what gets replaced and an automatic backup first. Change every song at once ("every reverb down 10%"), lock a gig for the show, and put back anything a stray knob changed |
| **AI agent plugin** | Claude Code / Claude Desktop (or any MCP client): design tones by talking, research them on the web, audition and tweak live |
| **ToneLib import** | Reads `.zg3xn` exports directly |
| **Bass pedal** | The Zoom B1X FOUR too: its 50 slots, 5 effects, live edits and screen text. One switch in the app (or `g3xn mode b1xfour`) moves between guitar and bass |
| **Desktop app** (early) | Your effect chain as a row of stompboxes with knobs you turn, a patch library, gigs, and a big tuner; works in a window, a browser tab or on a phone. [Download it](https://github.com/cwoodard1121/zoom-g3xn-agent-skill/releases/latest) for Windows |

## Use it with Claude

You need [uv](https://docs.astral.sh/uv/) (it installs Python and the dependencies for you). Plug the pedal in and **close ToneLib / Guitar Lab** first.

**Claude Code**

```text
/plugin marketplace add cwoodard1121/zoom-g3xn-agent-skill
/plugin install g3xn@g3xn
```

Restart Claude Code, then try:

- *"What's on my pedal?"*
- *"Audition a Texas blues tone, I'm on the neck pickup of a Strat into headphones."*
- *"Too fizzy."* / *"More gain for the solo."* / *"Turn the reverb down."*
- *"Save it to slot 123."* (it asks before replacing anything that isn't Empty)
- *"Back up the pedal"*, *"tune"*, *"load my Friday setlist starting at slot 100"*
- *"Turn every reverb in the Friday set down 10%"*, *"did I change anything on the pedal during the show? put it back"*

Everything you hear while designing happens on **slot 150** (the scratch slot), so your patches stay untouched until you say save. Use Claude in Chrome or web search alongside and it researches rigs ("what did Knopfler use on Sultans?") before building.

**Claude Desktop / other MCP clients**

Clone the repo, then add the server to `claude_desktop_config.json` (Settings → Developer → Edit config):

```json
{
  "mcpServers": {
    "g3xn": {
      "command": "uv",
      "args": ["run", "--quiet", "--directory", "C:/path/to/zoom-g3xn-agent-skill", "--extra", "mcp", "g3xn-mcp"]
    }
  }
}
```

The agent's playbook (how to research, translate "too muddy" into knob moves, stay safe) is [`skills/zoom-g3xn/SKILL.md`](skills/zoom-g3xn/SKILL.md). Other agents can read it and drive the `g3xn --json` CLI instead of MCP.

## The app (early)

![The tone view: the effect chain as a row of stompboxes](docs/img/app-tone.png)

The app shows the tone playing now as a pedalboard: each effect is a stompbox coloured by its type, with the knobs the pedal has and the values its screen shows. Drag a knob up or down (or scroll on it, or use the arrow keys) and you hear it straight away; click a footswitch to turn an effect on or off. Your own patches are never edited in place: **Tweak a copy** puts one on the scratch slot, and **Keep it in a slot** saves it. **Save over** replaces the patch you started from in one click, and the old one is kept in a file. **Patches** lists every slot in the pedal's banks, and **Tuner** is the pedal's tuner, big. **Guitar** and **Bass** in the top bar switch between the G3Xn and the B1X FOUR.

Add, swap and reorder effects by dragging. **A** and **B** keep two versions to flip between. Every change is in the history, so undo goes back as far as you like. **Gigs** holds your setlists: pick a patch and notes for each song, and **Load to pedal** puts them on in order (the whole pedal is backed up first). **Send my gigs** and **Get gigs** move your gigs between computers through a private repo in your own GitHub. **Stage** then shows the song you're on in letters you can read standing up, and follows the pedal as you stomp through the set.

### Download

The [latest release](https://github.com/cwoodard1121/zoom-g3xn-agent-skill/releases/latest) is a zip for Windows. Unzip it anywhere and run `g3xn.exe`. It needs no Python and no copy of this repo. `g3xn.exe --bass` starts on the bass pedal, and `g3xn.exe --sim` tries it with no pedal plugged in. Push to talk is not in the zip: run the app from the repo with `pip install g3xn[voice]` for that.

### Gigs on GitHub

Sign in once in the Gigs view. **Sign in with GitHub** runs the [GitHub CLI](https://cli.github.com)'s own login: the app shows a code, your browser opens github.com/login/device, and you type the code there. If you already use `gh`, the app is signed in already. Without the CLI, paste a GitHub token with the `repo` scope (the app links to the page that makes one). The first **Send my gigs** makes a private repo, `<you>/g3xn-gigs`. On another computer, sign in and press **Get gigs**. Sending keeps this computer's version of each gig; getting keeps GitHub's, and the one it replaces goes to the gigs' `deleted` folder. Which slots a gig was loaded into stays on each computer.

```bash
pip install -e ".[app]"
cd app && npm install && npm run build && cd ..   # once, and after pulling UI changes
g3xn-app                                          # the app in its own window
g3xn-app --sim                                    # try it with no pedal plugged in
```

Or as a desktop app with Electron, which also puts the phone remote on:

```bash
cd desktop && npm install && npm run build        # desktop/out/g3xn-win32-x64/g3xn.exe
npm start                                         # or run it from here; npm run sim for no pedal
npm run release                                   # the release zip (needs PyInstaller in .venv)
```

`g3xn.exe` starts the daemon from this repo's `.venv` (or uses one that's already running) and stops it when you close the window. **Phone** in the top bar shows a QR code, the address and a six-digit code: open it on the phone (same Wi-Fi, the computer's hotspot, or anywhere with Tailscale), enter the code, and the phone has the whole app until you forget it there.

Behind the window is `g3xn-daemon`, one process that holds the pedal so the app, Claude and the command line can share it. While it runs, the Claude plugin's tool calls go through it, so you watch Claude's changes happen in the app. The bar at the top always says what the pedal is doing; **Let go of the pedal** frees it for ToneLib. The daemon's API is documented at `http://127.0.0.1:8370/docs`. What's next is in [`docs/APP_PLAN.md`](docs/APP_PLAN.md).

## Level match (optional)

The **Levels** screen makes each patch as loud as your reference patch, UTB. It also checks each patch's tone against your dry guitar. You record a DI (your dry playing) once per song. The app plays that DI through each version of the patch and records what comes back. It measures the loudness, peak, squash and EQ. Claude proposes one or two knob changes per version. You approve a version, and the app saves it to a slot. The walk-through takes UTB first, then your gig's songs in set order, then your other patches.

The setup switch on the screen picks the rig. **One cable** is the swap rig. The BenQ output plays through the aux cable into the pedal input. The pedal comes back in through the Rocksmith adapter. To record a DI, the guitar takes the aux's place in the pedal input. Press **Guitar in** or **Aux in** each time you move the cable. After the monitor dial moves, calibrate again with solve offset. **Two channels** is the split rig. The guitar sits in a Hi-Z mixer channel, and the aux goes into the pedal input. Both channels feed the monitor out, so nothing moves. The split rig sets its playback level one of two ways. Press **Hi-Z gain** once with the aux in the Hi-Z channel. Or record a take through the Hi-Z channel and calibrate with **Gain**: the app plays the take through the pedal and matches it to the take. **Test tone** checks the loop and says which half is broken. Guitar volume at 0 while the pedal plays. That covers Probe, Calibrate and Measure.

**Record all songs** records a DI for every song in one go, with the guitar in. It counts you in, records 30 s from your first note, and moves to the next song. Skip ends a song early and keeps nothing. Redo records the song again, or the one before during the count-in. Stop keeps the songs already done. Songs that have a DI are left out unless you untick that.

When a level match job ends, the app tells you in one line, such as "Record all done: 12 songs, 1 too hot". The phone gets it through ntfy, and the desktop app shows it as a Windows notification. The ntfy topic comes from `~/.g3xn/notify.json` (`{"ntfy": {"server": "https://ntfy.sh", "topic": "your-topic"}}`), else from the notifications project's `config.json`. With no topic, the phone gets nothing. Put `"phone": false` or `"desktop": false` in `~/.g3xn/notify.json` to turn one off, or set `G3XN_NOTIFY=off` to turn both off.

Record every DI with the guitar volume at 9. The session lives in `~/.g3xn/levelmatch`: the DIs, the takes, every version and the plots. The Windows release zip carries level match already. From source, install it with:

```bash
pip install "g3xn[levelmatch]"
```

## Install (library + CLI)

```bash
git clone https://github.com/cwoodard1121/zoom-g3xn-agent-skill
cd zoom-g3xn-agent-skill
pip install -e .
```

Plug the pedal in over USB and **close ToneLib / Guitar Lab**: Windows lets only one program use a MIDI port at a time.

## Command line

```text
g3xn info                          pedal, firmware, current patch
g3xn list                          every slot's name
g3xn show 121                      a slot's chain and knobs
g3xn effects drive                 search the catalog (--group AMP|DRIVE|DELAY|...)
g3xn effect "MS 1959"              one effect's knobs, ranges, defaults

g3xn audition tone.json            hear a patch now (also .zptc files or a slot number)
g3xn set "FD TWNR" Gain 45         change a knob live
g3xn on|off "TS Drive"             toggle an effect live
g3xn volume 95                     patch level live
g3xn save 123                      store what you're hearing into slot 123

g3xn write tone.json 123           write a file straight into a slot
g3xn export 121 free_bird.json     save a slot as JSON or .zptc
g3xn build tone.json tone.zptc     validate / convert offline
g3xn backup                        copy every slot into backups/<timestamp>/
g3xn tuner 30                      live tuner for 30 s
```

Add `--json` to any command for machine-readable output.

## Python

```python
from g3xn import Pedal, Patch, catalog

catalog().get("FD TWNR").params          # [<Param Bass 0..90 default 38>, ...]

tone = Patch.blank("CRUNCH")
tone.add("TS Drive", Gain=30, Tone=55)
tone.add("MS 1959", Treble=55, Input1=70)
tone.add("HD Hall", Mix=20)
tone.volume = 95

with Pedal() as pedal:
    pedal.audition(tone)                 # hear it
    tone.effect("MS 1959")["PRSNC"] = 30
    pedal.push(tone)                     # sends only what changed
    pedal.save_scratch(123)              # keep it
```

| `Patch` | |
|---|---|
| `Patch.blank(name)` / `Patch.load(path)` / `Patch.from_dict(spec)` | create |
| `.add(effect, at=None, enabled=True, **knobs)` | insert an effect (knob names ignore case and punctuation) |
| `.remove(key)` `.move(key, to)` `.replace(key, effect)` | edit the chain (`key` = name or 1-based number) |
| `.effect(key)["Gain"] = 45` / `.effect(key).enabled = False` | knobs and on/off |
| `.volume` `.name` `.chain` `.dsp_percent` `.problems()` | settings and checks |
| `.encode()` / `.save(path)` / `.to_dict()` | serialise |

| `Pedal` | |
|---|---|
| `current()` `select(n)` `identity()` | where the pedal is |
| `read(n)` `write(n, patch)` `backup(folder)` | stored slots |
| `audition(patch)` `push(patch)` `save_scratch(n)` | hear and keep |
| `set_knob` `set_enabled` `set_effect` `set_volume` `set_name` `set_tempo` | live edits (scratch only) |
| `edit_buffer()` `display()` `screen(pos)` | what's loaded, and what the screens show |
| `tuner(on)` `tuner_readings(seconds)` | tuner |
| `list_files()` `read_file(name)` | the pedal's effect files |

## Tone files

A patch is a short JSON file, which is easy for people and agents to write:

```json
{
 "name": "TEXAS BLUE",
 "volume": 90,
 "chain": [
  {"effect": "TS Drive", "on": true, "knobs": {"Gain": 35, "Tone": 60}},
  {"effect": "FD TWNR", "knobs": {"Treble": 55, "Gain": 40}},
  {"effect": "Spring", "knobs": {"Mix": 25}}
 ]
}
```

Effects run in signal order. Knobs you leave out get the pedal's defaults. `.zptc` (the pedal's raw 736-byte format) works anywhere a `.json` does.

## Safety

These pedals usually run with **autosave on**: any live edit is written into whichever slot is selected. So `g3xn`:

- does every live edit on a **scratch slot** (default **150**, change with `--scratch N` / `Pedal(scratch=N)`), and refuses live edits anywhere else;
- only claims a scratch slot that is **Empty**;
- refuses to write a slot the pedal is currently sitting on, because the pedal's edit buffer would overwrite it;
- reads every write back and checks it byte-for-byte.

Run `g3xn backup` before big changes anyway.

## How it works

The G3n/G3Xn speaks Zoom's SysEx dialect (`F0 52 00 6E ... F7`). [`g3xn/protocol.py`](g3xn/protocol.py) documents every message this project uses. All of them were verified on hardware, including tuner, live edits, screen text and the patch-select quirks.

The effect catalog ([`g3xn/data/effects.json`](g3xn/data/effects.json)) is extracted from the pedal itself:

1. [`tools/pull_from_pedal.py`](tools/pull_from_pedal.py) downloads every `.ZD2` effect file from the pedal's storage, backs up all slots, and loads each effect once on the scratch slot to record exactly what the pedal stores.
2. [`tools/build_catalog.py`](tools/build_catalog.py) pulls names and descriptions from each `.ZD2`, reads knob ranges and defaults out of the effect's embedded DSP binary (a TI C6x ELF), and cross-checks chain positions against real patches.

Patch format notes live at the top of [`g3xn/patch.py`](g3xn/patch.py).

## Roadmap

- ~~**Agent plugin**~~: done (see *Use it with Claude*)
- **Desktop app**: tone editor as a rack (A/B, history), patch library, guitar and bass, gigs and stage view, tuner, and Claude built in: type a change, hold a footswitch and say it, or go hands free with "Hey Claude, …" ("Hey Claude, we're at the chorus" puts the stage where you said it, allowing for the time it took to hear). The computer's mic and a phone's (over https) both listen; speech-to-text runs on your computer: `pip install g3xn[voice]`. Gig tools, the phone remote (local network or Tailscale, pair with a code) and MIDI footswitches are in the daemon, with screens to come. Next: lyrics on stage. Plan: [`docs/APP_PLAN.md`](docs/APP_PLAN.md)

## Credits

Built on reverse-engineering work by [mungewell/zoom-zt2](https://github.com/mungewell/zoom-zt2) (PTCF and ZD2 formats, file transfer protocol) and [shooking](https://github.com/shooking/ZoomPedalFun) (looper/rhythm IDs). MIT licensed.
