// The g3xn app in its own window. It finds the g3xn daemon that's already running, or starts one
// with the phone remote on (pair a phone from the app's Phone sheet), and stops the daemon again on
// quit if it started it.
//
//     npm start            the real pedal
//     npm run sim          a virtual pedal, nothing plugged in (its own ports, nothing saved)
//     npm run build        g3xn.exe in out/g3xn-win32-x64/, on this repo's daemon
//     npm run release      a zip that runs anywhere: the daemon is frozen into the app
//
//     g3xn.exe --bass      start on the B1X FOUR bass pedal (--guitar: the G3Xn). Without one the
//                          app starts on the pedal it was on last; the switch is in its status bar.
//
// The daemon is the one packed into the app (resources/g3xn-daemon), else the repo's own
// (.venv/Scripts/g3xn-daemon.exe): the repo is G3XN_REPO, else the one this was built from
// (build-config.json), else the folder above this one.
const { app, BrowserWindow, Notification, session, shell } = require("electron");
const { spawn, execFile } = require("node:child_process");
const fs = require("node:fs");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");

const SIM = process.argv.includes("--sim");
const PEDAL = process.argv.includes("--bass") ? "b1xfour" : process.argv.includes("--guitar") ? "g3xn" : null;
const EXE = process.platform === "win32" ? "g3xn-daemon.exe" : "g3xn-daemon";
const HOME = path.join(os.homedir(), ".g3xn");
const LOG = path.join(HOME, SIM ? "desktop-sim.log" : "desktop.log");
const NIGHT = "#050403";

function repo() {
  if (process.env.G3XN_REPO) return process.env.G3XN_REPO;
  try {
    return JSON.parse(fs.readFileSync(path.join(__dirname, "build-config.json"), "utf8")).repo;
  } catch {
    return path.resolve(__dirname, "..");
  }
}

async function answers(url) {
  try {
    const r = await fetch(url + "/api/status", { signal: AbortSignal.timeout(1500) });
    return r.ok;
  } catch {
    return false;
  }
}

/** The daemon already running (it says where in ~/.g3xn/daemon.json), if it really answers. */
async function runningDaemon() {
  try {
    const { url } = JSON.parse(fs.readFileSync(path.join(HOME, "daemon.json"), "utf8"));
    return (await answers(url)) ? url : null;
  } catch {
    return null;
  }
}

const freePort = () =>
  new Promise((resolve, reject) => {
    const s = net.createServer();
    s.unref();
    s.on("error", reject);
    s.listen(0, "127.0.0.1", () => {
      const { port } = s.address();
      s.close(() => resolve(port));
    });
  });

let daemon = null; // the daemon this window started, if it did

/** The daemon to start, and the folder to start it in. */
function daemonProgram() {
  const packed = path.join(process.resourcesPath || "", "g3xn-daemon", EXE);
  if (!process.env.G3XN_REPO && fs.existsSync(packed)) return { exe: packed, cwd: path.dirname(packed) };
  const exe = path.join(repo(), ".venv", process.platform === "win32" ? "Scripts" : "bin", EXE);
  if (!fs.existsSync(exe)) throw new Error(`No g3xn daemon at ${exe}. Set G3XN_REPO to the g3xn folder.`);
  return { exe, cwd: repo() };
}

async function startDaemon() {
  const { exe, cwd } = daemonProgram();
  let port = 8370;
  const args = ["--remote"];
  if (PEDAL) args.push("--pedal", PEDAL);
  if (SIM) {
    port = await freePort();
    args.push("--sim", "--port", String(port), "--remote-port", String(await freePort()));
  }
  fs.mkdirSync(HOME, { recursive: true });
  const log = fs.openSync(LOG, "a");
  fs.writeSync(log, `\n--- ${new Date().toISOString()} g3xn-daemon ${args.join(" ")}\n`);
  daemon = spawn(exe, args, { cwd, windowsHide: true, stdio: ["ignore", log, log] });
  daemon.on("exit", () => (daemon = null));
  const url = `http://127.0.0.1:${port}`;
  for (let waited = 0; waited < 30000; waited += 250) {
    if (await answers(url)) return url;
    if (!daemon) break;
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`The g3xn daemon didn't start. What it said is in ${LOG}`);
}

/** Stop the daemon this window started, and what it started (tailscale serve) with it. */
function stopDaemon() {
  if (!daemon) return;
  const pid = daemon.pid;
  daemon = null;
  if (process.platform === "win32") execFile("taskkill", ["/PID", String(pid), "/T", "/F"], () => {});
  else process.kill(pid);
}

// --- level match notices ---
//
// When a level match job ends, the daemon's events say so: {type: "levelmatch", kind: "done", notice}.
// The window shows that line as a Windows toast. G3XN_NOTIFY=off (or "phone") turns it off, and so
// does "desktop": false in ~/.g3xn/notify.json. The daemon sends the same line to the phone itself.

function desktopNotices() {
  const say = (process.env.G3XN_NOTIFY || "").trim().toLowerCase();
  if (["off", "0", "false", "no", "none", "phone"].includes(say)) return false;
  try {
    return JSON.parse(fs.readFileSync(path.join(HOME, "notify.json"), "utf8").replace(/^\uFEFF/, "")).desktop !== false;
  } catch {
    return true;
  }
}

/** Listen to the daemon at url for level match jobs that end, and show each one's notice. It
 *  connects again 3 s after the daemon goes away (a pedal switch restarts it), while the app runs. */
function watchNotices(url, win) {
  if (typeof WebSocket !== "function" || !Notification.isSupported()) return;
  let retry = null;
  const connect = () => {
    retry = null;
    if (win.isDestroyed()) return;
    let ws;
    try {
      ws = new WebSocket(url.replace(/^http/, "ws") + "/api/events");
    } catch {
      retry = setTimeout(connect, 3000);
      return;
    }
    ws.addEventListener("message", (e) => {
      let event;
      try {
        event = JSON.parse(e.data);
      } catch {
        return;
      }
      if (event.type !== "levelmatch" || event.kind !== "done" || !event.notice || !desktopNotices()) return;
      const toast = new Notification({ title: "g3xn", body: event.notice });
      toast.on("click", () => {
        if (win.isDestroyed()) return;
        if (win.isMinimized()) win.restore();
        win.focus();
      });
      toast.show();
    });
    ws.addEventListener("close", () => {
      if (!retry && !win.isDestroyed()) retry = setTimeout(connect, 3000);
    });
    ws.addEventListener("error", () => ws.close());
  };
  win.on("closed", () => retry && clearTimeout(retry));
  connect();
}

// --- the window ---

const boundsFile = () => path.join(app.getPath("userData"), "window.json");
function savedBounds() {
  try {
    return JSON.parse(fs.readFileSync(boundsFile(), "utf8"));
  } catch {
    return { width: 1440, height: 960 };
  }
}

const page = (title, body) =>
  "data:text/html;charset=utf-8," +
  encodeURIComponent(`<!doctype html><title>g3xn</title><style>
    html,body{margin:0;height:100%;background:${NIGHT};color:#ffb000;font:15px/1.5 system-ui,sans-serif}
    body{display:grid;place-items:center;text-align:center}
    h1{font:400 13px/1 sans-serif;letter-spacing:.4em;text-transform:uppercase;color:#b07a00;margin:0 0 18px}
    p{margin:0;font-size:22px;text-shadow:0 0 12px rgba(255,176,0,.55)}
    small{display:block;margin-top:14px;color:#b07a00;font-size:13px;max-width:60ch}
    i{display:inline-block;width:9px;height:9px;border-radius:50%;background:#ffb000;box-shadow:0 0 10px #ffb000;margin-right:10px;animation:b 1s steps(2) infinite}
    @keyframes b{50%{opacity:.25}}</style>
    <div><h1>G3XN</h1><p>${title}</p>${body ? `<small>${body}</small>` : ""}</div>`);

async function open() {
  const win = new BrowserWindow({
    ...savedBounds(),
    minWidth: 380,
    minHeight: 560,
    title: "g3xn",
    backgroundColor: NIGHT,
    autoHideMenuBar: true,
    show: false,
    webPreferences: { autoplayPolicy: "no-user-gesture-required", spellcheck: false },
  });
  win.once("ready-to-show", () => win.show());
  const keep = () => {
    if (!win.isMaximized() && !win.isMinimized()) fs.writeFileSync(boundsFile(), JSON.stringify(win.getBounds()));
  };
  win.on("resized", keep);
  win.on("moved", keep);
  // YouTube, Spotify and other links open in the browser, not in another app window.
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });

  win.loadURL(page(`<i></i>${SIM ? "Starting a virtual pedal…" : "Finding the pedal…"}`));
  let url;
  try {
    url = (!SIM && (await runningDaemon())) || (await startDaemon());
    if (!daemon) {
      // Someone else's daemon (g3xn-daemon in a terminal): turn its phone remote on too,
      // and put it on the pedal this window was asked for.
      const post = (path, body) =>
        fetch(url + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).catch(() => {});
      await post("/api/remote", { on: true });
      if (PEDAL) {
        await post("/api/mode", { pedal: PEDAL });
        for (let waited = 0; waited < 15000; waited += 250) {
          await new Promise((r) => setTimeout(r, 250));
          const now = await fetch(url + "/api/mode", { signal: AbortSignal.timeout(1500) }).then((r) => r.json(), () => null);
          if (now && now.mode === PEDAL) break;
        }
      }
    }
  } catch (err) {
    win.loadURL(page("g3xn couldn't start", String(err.message || err)));
    return;
  }

  // The microphone (talking, the scope) and full screen, for the app's own pages only.
  const ours = (u) => typeof u === "string" && u.startsWith(url);
  session.defaultSession.setPermissionRequestHandler((wc, permission, done) =>
    done(["media", "fullscreen", "clipboard-sanitized-write"].includes(permission) && ours(wc.getURL())));
  session.defaultSession.setPermissionCheckHandler((wc, permission, origin) => ["media", "fullscreen"].includes(permission) && ours(origin + "/"));
  win.webContents.on("will-navigate", (e, to) => {
    if (!ours(to)) {
      e.preventDefault();
      if (/^https?:/.test(to)) shell.openExternal(to);
    }
  });
  win.loadURL(url + "/#stage");
  watchNotices(url, win);
}

// The sim keeps its own window size and runs beside the real one.
if (SIM) app.setPath("userData", path.join(app.getPath("userData"), "sim"));
// Windows shows a toast only for a known app id. The zip has no Start Menu shortcut, so the app's own
// exe path is the id, as Electron's notification guide says for that case.
if (process.platform === "win32") app.setAppUserModelId(process.execPath);
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    const [win] = BrowserWindow.getAllWindows();
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });
  app.whenReady().then(open);
  app.on("window-all-closed", () => app.quit());
  app.on("will-quit", stopDaemon);
}
