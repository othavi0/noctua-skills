// dev-up.cjs: the mechanical half of the browse-up skill. One dev server per port, one log, one
// state file. Node 20 or later, no packages, on Linux and Windows. It reads which skill it serves
// from the folder above scripts/ (symlinks resolved), and keeps its files in ~/.cache/<skill>.
//
// Usage: node dev-up.cjs <command> [PORT] [args]
//   owner PORT            FREE | BUSY pid=N cwd=DIR mine=yes|worktree|orphan|no|? via=dev-up|other
//                         state=mine|other|none. orphan: the listener's cwd was deleted. Exits 0 on
//                         FREE and on mine=yes, 1 otherwise. On Windows cwd=? for a server that
//                         serve did not start
//   preflight [DIR]       what this checkout needs before launch: run/todo/warn lines. warn served:
//                         a listener already runs from DIR. --dir DIR works too. A listener that
//                         is an ancestor of this script is the agent harness: owner says mine=no
//                         for it and preflight skips it
//   serve PORT [--dir DIR] [--mem SIZE] [--swap SIZE] -- CMD
//                         start CMD (one shell string) as the background service dev-up-PORT,
//                         logging to PORT.log, and return: STARTED unit=dev-up-PORT log=FILE. With
//                         systemd the service is a user unit with MemoryMax (default 8G, or
//                         DEV_UP_MEM) and MemorySwapMax (default 1G, or DEV_UP_SWAP); --mem none
//                         lifts both. Without a systemd user manager (Windows, or
//                         DEV_UP_SERVICE=supervisor) a
//                         supervisor process runs it, and --mem and --swap do nothing. A server that
//                         exits with a failure (an error exit, oom-kill) starts again after 1 s, at
//                         most 5 starts in 10 minutes; each fall logs "dev-up: server exited
//                         result=R code=C status=S". A stop logs nothing. CMD runs in bash, Git Bash
//                         on Windows; with none there, leading NAME=value words go to the
//                         environment and the rest runs in cmd.exe
//   wait PORT             READY http=N | HTTP_5XX http=N | DIED | BUSY_OTHER pid=N | BOUND_NO_HTTP | TIMEOUT
//   logs PORT [N]         the last N lines of PORT.log (default 40)
//   watch PORT            the Monitor command: new error lines from the log, minus noise and excludes,
//                         and every "dev-up: server exited" line
//   stop PORT [--force]   stop the service serve started (SIGINT, then SIGKILL after 10 s; Windows
//                         ends the process tree at once), or an orphan listener: STOPPED |
//                         STILL_BOUND. --force: any listener
//   state PORT init | show | get KEY | set KEY=VALUE... | pause | resume | exclude 'TEXT' | rm
//   port [START]          the port this checkout used last, which state init records: PORT n.
//                         With none: NO_PORT next=N (exit 1), the first port nothing listens on,
//                         counting up from START, else from the profile's "port:" line; plain
//                         NO_PORT when neither names one. Each worktree keeps its own port, and
//                         so its own login
//   plan [PORT]           steps 0 and 1 in one call, read only, exit 0: the port line (PORT n, or
//                         NO_PORT next=N, or NO_PORT; PORT is the argument when given), GROUP
//                         label=L, OWNER and the owner line for that port or for next= (left out
//                         after a plain NO_PORT), then PROFILE file=F and the file, or NO_PROFILE
//                         file=F, always last
//   up [PORT] [--no-login]
//                         a whole start from the profile: the lines of plan without the profile, then
//                         preflight, state init, serve, wait and login, and last UP tab=dev-PORT
//                         url=URL (exit 0). It stops at the first step that needs a decision, with
//                         that step's line last (exit 1): NO_PORT, NO_PROFILE file=F, OWNER, the run,
//                         todo and warn served lines of preflight (then PREPARE CMD when the profile
//                         has one; up does not run it), a verdict of wait or login, or LOGIN_SKIPPED.
//                         A server this checkout already runs is kept, with no new login
//   profile               what a run needs to know about this repo, written once and shared by
//                         every worktree and clone: PROFILE file=F and the file | NO_PROFILE file=F
//                         (exit 1). The agent writes F itself. It holds no password
//   group                 the tab group label of this checkout: GROUP label=L. L is the repo name
//                         (the origin URL's last part, else the main checkout's folder), plus
//                         " · WORKTREE" in a linked worktree, so each checkout gets its own group
//   login PORT PATH [--type T] -- CMD
//                         log the browser in as a seeded test user with no secret in an argument
//                         or in the output. CMD (one shell string, run here) prints the request
//                         body; login POSTs it to http://PORT.localhost:PORT + PATH with
//                         content-type T (default application/json) and the app URL as Origin.
//                         A 2xx with Set-Cookie: LOGIN http=N cookies=N open=URL. Open URL in the
//                         tab within 60 s: a one-shot responder on PORT.localhost sets the
//                         cookies and redirects to the app root. Else LOGIN_FAILED http=N
//                         [code=C, the app's JSON error code] |
//                         NO_COOKIE http=N | CMD_FAILED exit=N | FREE (nothing listens), exit 1
//   gc                    delete the files of ports that are down and untouched for 7 days
//                         (DEV_UP_GC_DAYS): REMOVED port=N lines, then GC removed=N kept=N days=N
//   reclaim               when less than 4 GiB of memory is available (DEV_UP_ROOM_GB), stop the
//                         servers serve started that nobody used for 2 h (DEV_UP_IDLE_MIN, 0 never
//                         stops one), the longest idle first, until there is room: RECLAIMED port=P
//                         idle=Nmin dir=D lines, then ROOM available=N.NGiB. In use means a line in
//                         PORT.log, a prompt in the session that owns it, or a live watcher. A
//                         server whose log has no request line stays up: its silence says nothing.
//                         serve does the same before it starts a server
//   unwatched             for the UserPromptSubmit hook: this session's dead servers, and the errors
//                         logged since the last prompt when the watcher is gone
//
// Files in ~/.cache/browse-up (DEV_UP_CACHE overrides): PORT.log, PORT.cmd (the command serve
// started), PORT.svc (the supervisor's pids and dir), PORT.state (session dir watcher_task),
// PORT.watch (watch), PORT.paused, PORT.exclude (fixed strings, one per line), PORT.hookoff (log
// offset at the last prompt), ports (one "PORT<tab>checkout" line per checkout), profiles/ (one
// file per repo), and the stub the prompt hook requires, which every other call rewrites.
// Exit codes: 0 ok, 1 negative verdict, 2 usage, 3 refused.
'use strict';
const fs = require('fs');
const path = require('path');
const os = require('os');
const cp = require('child_process');
const http = require('http');
const tty = require('tty');

const WIN = process.platform === 'win32';
const SELF = fs.realpathSync(__filename);
const SKILL = path.basename(path.dirname(path.dirname(SELF)));
const CACHE = process.env.DEV_UP_CACHE || path.join(os.homedir(), '.cache', SKILL);
const KEYS = ['session', 'dir', 'watcher_task'];
const ERRORS = /[Ee]rror|Exception|Traceback|Failed to compile|unhandled|ECONNREFUSED|EADDRINUSE|panic|FATAL|^dev-up: server exited/;
const NOISE = /NEXT_REDIRECT|PoolError|QueuePool limit|Too many connections|favicon\.ico|SIGTERM|terminated by signal|exit code 143|(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS) [^ ]+( HTTP\/[0-9.]+"?)? [23][0-9][0-9]([^0-9]|$)/;

// ---------------------------------------------------------------- output and small helpers

const sleep = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
const pause = (ms) => new Promise((r) => setTimeout(r, ms));

// Every line goes out with writeSync, so a process.exit right after it loses nothing.
function write(fd, text) {
  const b = Buffer.from(text);
  for (let o = 0; o < b.length;) {
    try { o += fs.writeSync(fd, b, o); } catch (e) {
      if (e.code === 'EPIPE') return;
      if (e.code !== 'EAGAIN') throw e;
      sleep(10);
    }
  }
}
const say = (...a) => write(1, a.join(' ') + '\n');
function die(code, msg) { write(2, `ERROR: ${msg}\n`); process.exit(code); }
function usage() {
  const lines = fs.readFileSync(SELF, 'utf8').split('\n');
  const head = [];
  for (const l of lines) { if (!l.startsWith('//')) break; head.push(l.replace(/^\/\/ ?/, '# ').trimEnd()); }
  say(head.join('\n'));
}
const f = (port, ext) => path.join(CACHE, `${port}.${ext}`);
const exists = (p) => { try { fs.statSync(p); return true; } catch { return false; } };
const isDir = (p) => { try { return fs.statSync(p).isDirectory(); } catch { return false; } };
const read = (p) => { try { return fs.readFileSync(p, 'utf8'); } catch { return null; } };
const rm = (...ps) => { for (const p of ps) try { fs.unlinkSync(p); } catch {} };
const mkcache = () => fs.mkdirSync(CACHE, { recursive: true });
const sessionId = () => process.env.CLAUDE_CODE_SESSION_ID || '';

function alive(pid) {
  if (!pid || pid < 1) return false;
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

// Renames over the old file, so a reader never sees half of it. Windows refuses a rename for a
// moment while another process has the file open.
function writeAtomic(file, text, mode) {
  const tmp = `${file}.${process.pid}.tmp`;
  fs.writeFileSync(tmp, text, mode ? { mode } : undefined);
  for (let i = 0; ; i++) {
    try { fs.renameSync(tmp, file); return; } catch (e) {
      if (i >= 40 || !['EPERM', 'EBUSY', 'EACCES'].includes(e.code)) { rm(tmp); throw e; }
      sleep(25);
    }
  }
}

function run(file, args, opts = {}) {
  const r = cp.spawnSync(file, args, { encoding: 'utf8', windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'], ...opts });
  return { code: r.error ? -1 : r.status, out: r.stdout || '' };
}

function which(name) {
  const exts = WIN ? (process.env.PATHEXT || '.EXE;.CMD;.BAT').split(';') : [''];
  for (const d of (process.env.PATH || '').split(path.delimiter)) {
    if (!d) continue;
    for (const e of exts) {
      const p = path.join(d, name + e);
      try { if (fs.statSync(p).isFile()) return p; } catch {}
    }
  }
  return null;
}

function tailLines(file, n) {
  let fd;
  try { fd = fs.openSync(file, 'r'); } catch { return null; }
  try {
    const size = fs.fstatSync(fd).size, len = Math.min(size, 4 << 20), b = Buffer.alloc(len);
    fs.readSync(fd, b, 0, len, size - len);
    const lines = b.toString('utf8').split('\n');
    if (lines[lines.length - 1] === '') lines.pop();
    return n > 0 ? lines.slice(-n) : [];
  } finally { fs.closeSync(fd); }
}
const printTail = (file, n) => { for (const l of tailLines(file, n) || []) say(l); };

function readStdin() {
  const chunks = [], b = Buffer.alloc(65536), end = Date.now() + 2000;
  for (;;) {
    let n;
    try { n = fs.readSync(0, b, 0, b.length, null); } catch (e) {
      if (e.code === 'EAGAIN' && Date.now() < end) { sleep(20); continue; }
      break;
    }
    if (!n) break;
    chunks.push(Buffer.from(b.subarray(0, n)));
  }
  return Buffer.concat(chunks).toString('utf8');
}

// ---------------------------------------------------------------- paths and git

function real(p) { try { return fs.realpathSync.native(p); } catch { return path.resolve(p); } }
function samePath(a, b) {
  if (!a || !b) return false;
  const n = (p) => (WIN ? real(p).toLowerCase() : real(p));
  return n(a) === n(b);
}
const git = (dir, ...args) => { const r = run('git', ['-C', dir, ...args]); return r.code === 0 ? r.out.trim() : ''; };
function toplevel(dir) { const t = git(dir, 'rev-parse', '--show-toplevel'); return t ? path.resolve(t) : real(dir); }
function commonDir(dir) { const c = git(dir, 'rev-parse', '--path-format=absolute', '--git-common-dir'); return c ? path.resolve(c) : ''; }
function orphan(cwd) { return !!cwd && cwd.endsWith(' (deleted)') && !isDir(cwd); }
// A path for a line the agent runs: as it is when nothing in it needs quoting.
function q(p) {
  if (/^[A-Za-z0-9_\/.:@%+,=\\-]+$/.test(p)) return p;
  return WIN ? `"${p}"` : `'${p.replace(/'/g, `'\\''`)}'`;
}

// ---------------------------------------------------------------- ports: who listens where

function listeners() {
  const out = [];
  if (WIN) {
    // A listening row is a TCP row whose foreign address ends in :0. The state word is localized.
    for (const proto of ['TCP', 'TCPv6']) {
      for (const l of run('netstat', ['-ano', '-p', proto]).out.split(/\r?\n/)) {
        const c = l.trim().split(/\s+/);
        if (c[0] !== 'TCP' || c.length < 5 || !/:0$/.test(c[2])) continue;
        out.push({ port: +c[1].slice(c[1].lastIndexOf(':') + 1), pid: +c[c.length - 1] || null });
      }
    }
  } else {
    const r = run('ss', ['-ltnpH']);
    if (r.code !== 0) die(3, 'ss does not run; cannot see who holds a port');
    for (const l of r.out.split('\n')) {
      const c = l.trim().split(/\s+/);
      if (c.length < 4) continue;
      const m = /pid=(\d+)/.exec(l);
      out.push({ port: +c[3].slice(c[3].lastIndexOf(':') + 1), pid: m ? +m[1] : null });
    }
  }
  return out;
}
const bound = (port) => listeners().some((l) => l.port === +port);
const listenerPid = (port) => (listeners().find((l) => l.port === +port && l.pid) || {}).pid || null;

// ---------------------------------------------------------------- procs: parents, cwd, kill

const procs = WIN ? winProcs() : linuxProcs();

function linuxProcs() {
  const stat = (pid) => {
    const s = read(`/proc/${pid}/stat`);
    return s ? s.slice(s.lastIndexOf(')') + 2).split(' ') : null;
  };
  const tree = (root) => {
    const kids = new Map();
    for (const d of fs.readdirSync('/proc')) {
      if (!/^\d+$/.test(d)) continue;
      const s = stat(d);
      if (s) kids.set(+s[1], [...(kids.get(+s[1]) || []), +d]);
    }
    const out = [root];
    for (let i = 0; i < out.length; i++) out.push(...(kids.get(out[i]) || []));
    return out;
  };
  return {
    parent: (pid) => { const s = stat(pid); return s ? +s[1] : 0; },
    cwd: (pid) => { try { return fs.readlinkSync(`/proc/${pid}/cwd`); } catch { return null; } },
    kill: (pid) => { for (const p of tree(pid)) try { process.kill(p, 'SIGTERM'); } catch {} return 'SIGTERM'; },
  };
}

function winProcs() {
  // One process table per run, read again when a pid is missing from it.
  let table = null, at = 0;
  const load = () => {
    const r = run('powershell', ['-NoProfile', '-NonInteractive', '-Command',
      "Get-CimInstance Win32_Process | ForEach-Object { '{0} {1}' -f $_.ProcessId, $_.ParentProcessId }"]);
    table = new Map();
    for (const l of r.out.split(/\r?\n/)) {
      const m = /^(\d+) (\d+)$/.exec(l.trim());
      if (m) table.set(+m[1], +m[2]);
    }
    at = Date.now();
  };
  return {
    parent: (pid) => {
      if (!table || (!table.has(pid) && Date.now() - at > 300)) load();
      return table.get(pid) || 0;
    },
    // Windows gives no other process's cwd: a server that serve started has the dir it got.
    cwd: (pid) => {
      for (const name of readdir(CACHE)) {
        const m = /^(\d+)\.svc$/.exec(name);
        const svc = m && readSvc(m[1]);
        if (svc && svc.child && under(pid, svc.child)) return svc.dir;
      }
      return null;
    },
    kill: (pid) => { run('taskkill', ['/T', '/F', '/PID', String(pid)]); return 'SIGKILL'; },
  };
}

function readdir(dir) { try { return fs.readdirSync(dir); } catch { return []; } }

// Is root the process itself or one of its ancestors?
function under(pid, root) {
  for (let p = pid, n = 0; p > 0 && n < 64; n++) {
    if (p === root) return true;
    const up = procs.parent(p);
    if (up === p) return false;
    p = up;
  }
  return false;
}
// The agent harness that runs this script can listen on a port of its own from the same directory
// (Claude Code does). It is no dev server: owner calls it foreign and preflight skips it.
const ancestor = (pid) => under(process.pid, pid);

// ---------------------------------------------------------------- the service behind serve

const unit = (port) => `dev-up-${port}`;
function readSvc(port) { try { return JSON.parse(fs.readFileSync(f(port, 'svc'), 'utf8')); } catch { return null; } }

const systemd = {
  status(port) {
    const p = {};
    for (const l of run('systemctl', ['--user', 'show', '-p', 'ActiveState', '-p', 'SubState', unit(port)]).out.split('\n')) {
      const i = l.indexOf('=');
      if (i > 0) p[l.slice(0, i)] = l.slice(i + 1);
    }
    // Alive includes the second between a fall and its restart (activating/auto-restart).
    if (p.SubState === 'auto-restart' || p.ActiveState === 'deactivating') return 'restarting';
    return ['active', 'activating', 'reloading', 'refreshing'].includes(p.ActiveState) ? 'running' : 'down';
  },
  owns: (port, pid) => (read(`/proc/${pid}/cgroup`) || '').split('\n').some((l) => l.endsWith(`/${unit(port)}.service`)),
  start(port, { dir, mem, swap, env }) {
    // A service unit starts from the user manager's environment, not this one: copy every
    // variable by name. Values stay off the command line; systemd keeps them in the unit's
    // transient file under /run/user, readable only by this user.
    // next dev exits 1 to show an upgrade notice when it sees an agent in the environment (CLAUDECODE,
    // AI_AGENT, which this unit inherits) and starts on the retry; an oom-kill used to leave the
    // port dead. Both come back; a server that falls 5 times in 10 minutes, fast or slow, stays
    // down. ExecStopPost logs why each run ended, except a clean exit and a stop (stop leaves
    // PORT.stopping while it runs).
    // No Exec line carries a $: a daemon-reload rewrites the transient unit with every $$ doubled
    // (systemd 262), and bash then read $$NAME as its pid followed by NAME. The command waits in
    // PORT.cmd, which bash runs as a script.
    for (const p of [SELF, CACHE, process.execPath]) {
      if (/[$"\\%]/.test(p)) die(3, `serve: this path has a character systemd would expand: ${p}`);
    }
    const bash = which('bash') || die(3, 'serve needs bash');
    // A stop sends SIGINT, the Ctrl-C a dev server is written for. next dev let SIGTERM run out the
    // 10 s and died by SIGKILL (2 of 2 stops; 96 of 172 unit ends in the journal); SIGINT freed the
    // port in 0.24 to 0.29 s (3 of 3). A server that ignores both still gets SIGKILL after 10 s.
    const props = ['KillSignal=SIGINT', 'TimeoutStopSec=10', 'Restart=on-failure', 'RestartSec=1',
      'StartLimitIntervalSec=600', 'StartLimitBurst=5', `StandardOutput=append:${f(port, 'log')}`,
      'StandardError=inherit', `ExecStopPost="${process.execPath}" "${SELF}" _exited ${port}`];
    // Capped by default: an uncapped dev server grew past 5 GiB of RAM and kept 2 to 3 GiB in swap
    // (measured on two servers, 11 Nov 2026), and four of them left the machine without memory. With
    // MemoryMax alone the server spills into swap without limit, so the swap gets its own ceiling.
    // 8G, not 4G: crm-next's next dev sat at a 4G cap from boot and peaked at 5.7G under 8G, and the
    // journal holds 18 oom-kills of real ports.
    if (mem && mem !== 'none') props.push(`MemoryMax=${mem}`, `MemorySwapMax=${swap}`);
    run('systemctl', ['--user', 'reset-failed', unit(port)]);
    const args = ['--user', '--quiet', '--collect', `--unit=${unit(port)}`, `--working-directory=${dir}`,
      ...Object.keys(env).filter((k) => /^[A-Za-z_][A-Za-z0-9_]*$/.test(k)).map((k) => `--setenv=${k}`),
      ...props.flatMap((p) => ['-p', p]), '--', bash, f(port, 'cmd')];
    const r = cp.spawnSync('systemd-run', args, { env, stdio: ['ignore', 'ignore', 'inherit'] });
    if (r.status !== 0) die(3, `systemd-run could not start ${unit(port)}, and the unit may be half loaded: read logs ${port}, then stop ${port} before you serve again`);
  },
  stop(port) {
    fs.writeFileSync(f(port, 'stopping'), '');
    run('systemctl', ['--user', 'stop', unit(port)]);
    rm(f(port, 'stopping'));
  },
};

// Ends the command's processes: SIGINT to its process group, SIGKILL after 10 s. Windows has no
// Ctrl-C to send a process without a console, so taskkill ends the tree at once.
function endTree(pid) {
  if (WIN) { procs.kill(pid); return; }
  const group = (sig) => { try { process.kill(-pid, sig); return true; } catch (e) { return e.code === 'EPERM'; } };
  group('SIGINT');
  for (const end = Date.now() + 10000; group(0) && Date.now() < end;) sleep(100);
  group('SIGKILL');
}

// Without systemd, `_supervise PORT` runs the command and starts it again after a failure. It
// alone writes PORT.svc, and removes it when it ends.
const supervisor = {
  status(port) {
    const svc = readSvc(port);
    if (!svc) return 'down';
    if (alive(svc.child)) return 'running';
    return alive(svc.supervisor) ? 'restarting' : 'down';
  },
  owns: (port, pid) => { const svc = readSvc(port); return !!(svc && svc.child && under(pid, svc.child)); },
  start(port, { dir, env }) {
    rm(f(port, 'svc'));
    const c = cp.spawn(process.execPath, [SELF, '_supervise', String(port)],
      { cwd: dir, env, detached: true, stdio: 'ignore', windowsHide: true });
    c.unref();
    for (const end = Date.now() + 15000; Date.now() < end; sleep(50)) {
      const svc = readSvc(port);
      if (svc && svc.supervisor === c.pid) return;
    }
    die(3, `the supervisor of ${unit(port)} did not start within 15 s and may still come up: read logs ${port}, then stop ${port} before you serve again`);
  },
  stop(port) {
    fs.writeFileSync(f(port, 'stopping'), '');
    const svc = readSvc(port);
    if (svc && svc.child) endTree(svc.child);
    // The supervisor sees PORT.stopping and ends. A dead one leaves its file behind.
    for (const end = Date.now() + 3000; svc && alive(svc.supervisor) && exists(f(port, 'svc')) && Date.now() < end;) sleep(50);
    if (svc && alive(svc.supervisor) && exists(f(port, 'svc'))) try { process.kill(svc.supervisor); } catch {}
    rm(f(port, 'svc'), f(port, 'stopping'));
  },
};

// systemd when a user manager answers (a CI runner or a container has systemd-run without one),
// unless DEV_UP_SERVICE asks for the supervisor. Chosen on first use: most commands never ask.
let chosen = null;
function backend() {
  if (!chosen) {
    const up = !WIN && !process.env.DEV_UP_SERVICE && which('systemd-run') && run('systemctl', ['--user', 'show-environment']).code === 0;
    chosen = up ? systemd : supervisor;
  }
  return chosen;
}
const service = {
  status: (port) => backend().status(port),
  start: (port, o) => backend().start(port, o),
  stop: (port) => backend().stop(port),
};
const owns = (port, pid) => !!pid && backend().owns(port, pid);

// CMD's shell: bash on Linux, Git Bash on Windows (never System32\bash.exe, which is WSL).
// DEV_UP_BASH=none takes the other path, as on a Windows without Git.
function findBash() {
  if (process.env.DEV_UP_BASH === 'none') return null;
  if (!WIN) return which('bash');
  const env = process.env.CLAUDE_CODE_GIT_BASH_PATH;
  if (env && exists(env)) return env;
  const g = which('git');
  for (let d = g && path.dirname(g), i = 0; d && i < 3; i++, d = path.dirname(d)) {
    const b = path.join(d, 'bin', 'bash.exe');
    if (exists(b)) return b;
  }
  return null;
}
// How to run the command in FILE (its text is CMD). Without bash, leading NAME=value words go to
// the environment, and the rest runs in the system shell (cmd.exe; /bin/sh off Windows).
function shellSpec(file, cmd, env) {
  const bash = findBash();
  if (bash) return { file: bash, args: [WIN ? file.replace(/\\/g, '/') : file], opts: { env } };
  const vars = {};
  let rest = cmd.trim(), m;
  while ((m = /^([A-Za-z_][A-Za-z0-9_]*)=("[^"]*"|'[^']*'|[^\s"']*)\s+/.exec(rest))) {
    vars[m[1]] = m[2].replace(/^(["'])([\s\S]*)\1$/, '$2');
    rest = rest.slice(m[0].length);
  }
  return { file: rest, args: [], opts: { env: { ...env, ...vars }, shell: true } };
}

function exitedLine(code, sig) {
  return sig
    ? `dev-up: server exited result=signal code=killed status=${sig.replace(/^SIG/, '')}`
    : `dev-up: server exited result=exit-code code=exited status=${code}`;
}

async function cmdSupervise(port) {
  const svc = { supervisor: process.pid, child: null, dir: process.cwd(), starts: [] };
  const save = () => writeAtomic(f(port, 'svc'), JSON.stringify(svc));
  const stopping = () => exists(f(port, 'stopping'));
  const end = () => { rm(f(port, 'svc')); process.exit(0); };
  save();
  for (;;) {
    if (stopping()) end();
    const now = Date.now();
    svc.starts = svc.starts.filter((t) => now - t < 600000);
    if (svc.starts.length >= 5) end();
    svc.starts.push(now);
    const cmd = read(f(port, 'cmd'));
    if (cmd === null) end();
    const spec = shellSpec(f(port, 'cmd'), cmd, process.env);
    // Git Bash does not write to a handle opened for appending only, so on Windows the output
    // comes through a pipe and this process appends it to the log.
    const log = WIN ? 'pipe' : fs.openSync(f(port, 'log'), 'a');
    let child;
    try {
      child = cp.spawn(spec.file, spec.args, { ...spec.opts, stdio: ['ignore', log, log], detached: !WIN, windowsHide: true });
    } finally { if (!WIN) fs.closeSync(log); }
    if (WIN) for (const s of [child.stdout, child.stderr]) s && s.on('data', (d) => fs.appendFileSync(f(port, 'log'), d));
    const done = new Promise((r) => { child.on('exit', (code, sig) => r({ code, sig })); child.on('error', () => r({ code: 127, sig: null })); });
    svc.child = child.pid || null;
    save();
    if (stopping() && child.pid) endTree(child.pid);
    const { code, sig } = await done;
    svc.child = null;
    save();
    // Like Restart=on-failure: a clean exit, or the end a stop asks for, stays down.
    if (stopping() || code === 0 || ['SIGINT', 'SIGTERM', 'SIGHUP', 'SIGPIPE'].includes(sig)) end();
    fs.appendFileSync(f(port, 'log'), exitedLine(code, sig) + '\n');
    await pause(1000);
  }
}

// systemd's ExecStopPost, where it sets SERVICE_RESULT, EXIT_CODE and EXIT_STATUS.
function cmdExited(port) {
  if (process.env.SERVICE_RESULT === 'success' || exists(f(port, 'stopping'))) return 0;
  const e = process.env;
  fs.appendFileSync(f(port, 'log'), `dev-up: server exited result=${e.SERVICE_RESULT || ''} code=${e.EXIT_CODE || ''} status=${e.EXIT_STATUS || ''}\n`);
  return 0;
}

// ---------------------------------------------------------------- state

function stateGet(port, key) {
  const lines = (read(f(port, 'state')) || '').split('\n').filter((l) => l.startsWith(`${key}=`));
  return lines.length ? lines[lines.length - 1].slice(key.length + 1) : '';
}
function stateOwner(port) {
  if (!exists(f(port, 'state'))) return 'none';
  const s = stateGet(port, 'session');
  return s && s === sessionId() ? 'mine' : 'other';
}
function stateWrite(port, kvs) {
  const drop = new Set(kvs.map((kv) => kv.split('=')[0]));
  const keep = (read(f(port, 'state')) || '').split('\n').filter((l) => l && !drop.has(l.split('=')[0]));
  writeAtomic(f(port, 'state'), [...keep, ...kvs].join('\n') + '\n');
}
function checkKv(kv) {
  const i = kv.indexOf('=');
  if (i < 0) die(2, `expected KEY=VALUE, got '${kv}'`);
  const k = kv.slice(0, i), v = kv.slice(i + 1);
  if (!KEYS.includes(k)) die(2, `unknown key '${k}' (known: ${KEYS.join(' ')})`);
  if (k.endsWith('_task') && (/[^A-Za-z0-9_-]/.test(v) || ['PENDING', 'pending', 'pendente'].includes(v))) {
    die(3, `${k} takes the real task id from the tool's return, got '${v}'`);
  }
}

// Takes the port's state for this session and says whether the session already had it.
function stateInit(port) {
  mkcache();
  const dir = toplevel(process.cwd());
  if (stateOwner(port) === 'mine') { stateWrite(port, [`dir=${dir}`]); return true; }
  if (stateGet(port, 'dir') !== dir) rm(f(port, 'exclude'));
  rm(f(port, 'state'), f(port, 'paused'));
  stateWrite(port, [`session=${sessionId()}`, `dir=${dir}`]);
  portRecord(port);
  return false;
}

function cmdState(port, op = 'show', args) {
  mkcache();
  const sf = f(port, 'state');
  switch (op) {
    case 'init':
      if (stateInit(port)) say(`kept: this session already owns ${sf}`);
      write(1, read(sf));
      return 0;
    case 'get':
      if (!args[0]) die(2, 'state PORT get KEY');
      say(stateGet(port, args[0]));
      return 0;
    case 'set':
      if (!args.length) die(2, 'state PORT set KEY=VALUE...');
      if (!exists(sf)) die(3, `no state for ${port}; run 'state ${port} init' first`);
      args.forEach(checkKv);
      stateWrite(port, args);
      return 0;
    case 'pause':
      fs.writeFileSync(f(port, 'paused'), '');
      say('paused: the hook stays quiet until watch runs again');
      return 0;
    case 'resume':
      rm(f(port, 'paused'));
      say('resumed: the hook reports new errors again');
      return 0;
    case 'exclude': {
      const text = args[0] || die(2, "state PORT exclude 'TEXT'");
      if (text.length < 4) die(2, 'exclude takes a literal piece of the log line, at least 4 characters');
      const exc = f(port, 'exclude');
      if (!(read(exc) || '').split('\n').includes(text)) fs.appendFileSync(exc, text + '\n');
      say(`excluded (fixed string): ${text}`);
      return 0;
    }
    case 'show': {
      if (!exists(sf)) { say(`no state for ${port}`); return 1; }
      write(1, read(sf));
      const wp = +(read(f(port, 'watch')) || 0);
      const yn = (b) => (b ? 'yes' : 'no');
      say(`server_alive=${yn(service.status(port) !== 'down')} watcher_alive=${yn(alive(wp))} paused=${yn(exists(f(port, 'paused')))}`);
      for (const l of (read(f(port, 'exclude')) || '').split('\n')) if (l) say(`excluded: ${l}`);
      return 0;
    }
    case 'rm':
      rm(sf, f(port, 'watch'), f(port, 'paused'), f(port, 'exclude'), f(port, 'hookoff'), f(port, 'pid'));
      return 0;
    default:
      die(2, `state: unknown op '${op}'`);
  }
}

// The ports file maps each checkout to the port it used last, one "PORT<tab>DIR" line each.
function portLines() {
  return (read(path.join(CACHE, 'ports')) || '').split('\n').filter(Boolean).map((l) => l.split('\t'));
}
function portRecord(port) {
  const top = toplevel(process.cwd());
  const keep = portLines().filter(([, d]) => d !== top);
  writeAtomic(path.join(CACHE, 'ports'), [...keep, [port, top]].map((r) => r.join('\t')).join('\n') + '\n');
}

function pickPort(start) {
  const top = toplevel(process.cwd());
  const mine = portLines().filter(([, d]) => samePath(d, top)).pop();
  if (mine) return { port: mine[0], line: `PORT ${mine[0]}` };
  let port = start;
  if (!port) {
    const m = /^port:[ \t]*(.*)$/m.exec(read(profileFile()) || '');
    port = m ? m[1].trim() : '';
  }
  if (!/^\d+$/.test(port)) return { port: '', line: 'NO_PORT' };
  const taken = new Set(listeners().map((l) => l.port));
  let p = +port;
  for (let tries = 0; taken.has(p) && tries < 100; tries++) p++;
  return { port: String(p), line: `NO_PORT next=${p}` };
}
function cmdPort(start) {
  const { line } = pickPort(start);
  say(line);
  return line.startsWith('PORT ') ? 0 : 1;
}

// The repo this checkout belongs to, the same in every worktree and clone: the origin URL as
// host/owner/repo, else the git common dir.
function repoKey() {
  const top = toplevel(process.cwd());
  let url = git(top, 'config', '--get', 'remote.origin.url');
  if (!url) return `local${commonDir(top) || top}`;
  url = url.replace(/\/$/, '').replace(/\.git$/, '').replace(/^.*?:\/\//, '').replace(/^[^@]*@/, '');
  const i = url.indexOf(':');
  if (i >= 0 && !url.slice(0, i).includes('/')) url = `${url.slice(0, i)}/${url.slice(i + 1)}`;
  return url.toLowerCase();
}
const profileFile = () => path.join(CACHE, 'profiles', `${repoKey().replace(/[^A-Za-z0-9._-]/g, '_')}.md`);
function cmdProfile() {
  const pf = profileFile();
  fs.mkdirSync(path.dirname(pf), { recursive: true });
  const text = read(pf);
  if (!text) { say(`NO_PROFILE file=${pf}`); return 1; }
  say(`PROFILE file=${pf}`);
  write(1, text.endsWith('\n') ? text : text + '\n');
  return 0;
}
function groupLine() {
  const top = toplevel(process.cwd());
  const gd = git(top, 'rev-parse', '--path-format=absolute', '--git-dir');
  const cd = commonDir(top);
  let repo;
  if (git(top, 'config', '--get', 'remote.origin.url')) repo = repoKey().split('/').pop();
  else if (cd) repo = path.basename(path.dirname(cd));
  else repo = path.basename(top);
  return gd && !samePath(gd, cd) ? `GROUP label=${repo} · ${path.basename(top)}` : `GROUP label=${repo}`;
}
function cmdGroup() { say(groupLine()); return 0; }

// ---------------------------------------------------------------- commands

function ownerLine(port) {
  if (!bound(port)) return { line: 'FREE', ok: true };
  const pid = listenerPid(port);
  if (!pid) return { line: `BUSY pid=? cwd=? mine=? via=other state=${stateOwner(port)}`, ok: false };
  const cwd = procs.cwd(pid);
  const here = toplevel(process.cwd());
  let mine = 'no';
  if (ancestor(pid)) mine = 'no';
  else if (orphan(cwd)) mine = 'orphan';
  else if (cwd && samePath(toplevel(cwd), here)) mine = 'yes';
  else if (cwd && commonDir(process.cwd()) && samePath(commonDir(cwd), commonDir(process.cwd()))) mine = 'worktree';
  return { line: `BUSY pid=${pid} cwd=${cwd || '?'} mine=${mine} via=${owns(port, pid) ? 'dev-up' : 'other'} state=${stateOwner(port)}`, ok: mine === 'yes' };
}
function cmdOwner(port) {
  const { line, ok } = ownerLine(port);
  say(line);
  return ok ? 0 : 1;
}

function cmdPlan(arg) {
  const { port, line } = arg ? { port: arg, line: `PORT ${arg}` } : pickPort('');
  say(line);
  say(groupLine());
  if (port) say(`OWNER ${ownerLine(port).line}`);
  cmdProfile();
  return 0;
}

function preflightLines(arg) {
  const out = [];
  const dir0 = arg || process.cwd();
  if (!isDir(dir0)) die(2, `no such dir ${arg || ''}`);
  const dir = real(dir0), top = toplevel(dir);
  const m = /^worktree (.*)$/m.exec(git(dir, 'worktree', 'list', '--porcelain'));
  const main = m ? path.resolve(m[1]) : '';
  const wt = main && !samePath(main, top) ? 'yes' : 'no';
  out.push(`ok checkout ${top} worktree=${wt}`);
  for (const { port, pid } of listeners()) {
    if (!pid || ancestor(pid)) continue;
    if (samePath(procs.cwd(pid), dir)) out.push(`warn served: this directory already serves port ${port} (pid ${pid})`);
  }

  let lock = '';
  for (const d of [dir, top]) {
    for (const l of ['bun.lock', 'bun.lockb', 'pnpm-lock.yaml', 'yarn.lock', 'package-lock.json']) {
      if (!lock && exists(path.join(d, l))) lock = path.join(d, l);
    }
  }
  const MGR = { 'bun.lock': ['bun', 'bun install --frozen-lockfile'], 'bun.lockb': ['bun', 'bun install --frozen-lockfile'],
    'pnpm-lock.yaml': ['pnpm', 'pnpm install --frozen-lockfile'], 'yarn.lock': ['yarn', 'yarn install --frozen-lockfile'],
    'package-lock.json': ['npm', 'npm ci'] };
  const [mgr, install] = MGR[path.basename(lock)] || [];
  const pkg = read(path.join(dir, 'package.json'));
  if (pkg !== null) {
    for (const l of pkg.split('\n')) if (/"dev"[ \t]*:/.test(l)) out.push(`ok dev script: ${l.replace(/^\s*/, '').replace(/\r$/, '')}`);
    if (isDir(path.join(dir, 'node_modules'))) out.push(`ok node_modules present, ${mgr ? `manager ${mgr}` : 'no lockfile'}`);
    else if (!mgr) out.push('todo no lockfile found; install the dependencies the way the README says');
    else out.push(`run cd ${q(path.dirname(lock))} && ${install}`);
  }

  if (exists(path.join(dir, 'pyproject.toml')) || exists(path.join(dir, 'requirements.txt'))) {
    const bin = WIN ? '.venv/Scripts' : '.venv/bin';
    if (isDir(path.join(dir, '.venv'))) out.push(`ok .venv present; serve puts ${bin} first on PATH`);
    else if (exists(path.join(dir, 'uv.lock'))) out.push(`run cd ${q(dir)} && uv sync`);
    else if (exists(path.join(dir, 'requirements.txt'))) out.push(`run cd ${q(dir)} && ${WIN ? 'python' : 'python3'} -m venv .venv && ${bin}/pip install -r requirements.txt`);
    else out.push(`todo create ${path.join(dir, '.venv')} the way the README says`);
  }

  if (wt === 'yes') {
    const rel = path.relative(top, dir);
    for (const e of ['.env', '.env.local', '.env.development', '.env.development.local']) {
      const src = path.join(main, rel, e), dst = path.join(dir, e);
      if (exists(dst) || !exists(src)) continue;
      if (run('git', ['-C', dir, 'check-ignore', '-q', e]).code === 0) {
        out.push(WIN ? `run copy ${q(src)} ${q(dst)}` : `run ln -s ${q(src)} ${q(dst)}`);
      } else out.push(`todo ${e} exists in the main checkout but is not gitignored here; ask before copying it`);
    }
  }

  for (const name of ['.env', '.env.local', '.env.development', '.env.development.local']) {
    for (const l of (read(path.join(dir, name)) || '').split(/\r?\n/)) {
      const mm = /^(export[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)=["']?https?:\/\/(localhost|127\.0\.0\.1):([0-9]+)/.exec(l);
      if (!mm) continue;
      const key = mm[2];
      if (/SUPABASE|API|DATABASE|DB_|REDIS|POSTGRES|MONGO/.test(key)) continue;
      if (!/AUTH|SITE|APP_URL|BASE_URL|PUBLIC_URL|FRONTEND|WEB_URL|ORIGIN|CALLBACK|REDIRECT/.test(key)) continue;
      out.push(`warn pinned port: ${name} ${key} expects port ${mm[4]}`);
    }
  }
  return out;
}
function cmdPreflight(arg) { for (const l of preflightLines(arg)) say(l); return 0; }

function cmdServe(port, args) {
  let dir = process.cwd(), mem = process.env.DEV_UP_MEM || '8G', swap = process.env.DEV_UP_SWAP || '1G';
  let i = 0;
  for (; i < args.length; i += 2) {
    if (args[i] === '--') { i++; break; }
    if (args[i] === '--dir') dir = args[i + 1] || '';
    else if (args[i] === '--mem') mem = args[i + 1] || '';
    else if (args[i] === '--swap') swap = args[i + 1] || '';
    else die(2, `serve: unknown argument '${args[i]}' (the command goes after --)`);
  }
  const cmd = args.slice(i).join(' ');
  if (!cmd) die(2, 'serve: missing the command after --');
  mkcache();
  const log = f(port, 'log');
  if (bound(port)) { fs.appendFileSync(log, `dev-up serve: port ${port} is already bound; nothing started\n`); die(3, `port ${port} is already bound, so nothing started: run owner ${port}`); }
  if (service.status(port) !== 'down') die(3, `unit ${unit(port)} is already running; stop ${port} first`);
  if (!isDir(dir)) { fs.appendFileSync(log, `dev-up serve: no such dir ${dir}\n`); die(2, `serve: no such dir ${dir}`); }
  dir = path.resolve(dir);
  if (exists(log)) fs.renameSync(log, `${log}.1`);
  rm(f(port, 'hookoff'));
  const env = { ...process.env };
  const pathKey = Object.keys(env).find((k) => k.toUpperCase() === 'PATH') || 'PATH';
  const bins = [path.join(dir, 'node_modules', '.bin'), path.join(toplevel(dir), 'node_modules', '.bin')];
  const venv = path.join(dir, '.venv', WIN ? 'Scripts' : 'bin');
  if (isDir(venv)) bins.unshift(venv);
  env[pathKey] = [...bins, env[pathKey] || ''].join(path.delimiter);
  writeAtomic(f(port, 'cmd'), cmd + '\n', 0o600);
  rm(f(port, 'stopping'));
  reclaim(port);
  service.start(port, { dir, mem, swap, env });
  say(`STARTED unit=${unit(port)} log=${log}`);
  return 0;
}

// GET / with curl's old retry rule: a refused connection, a timeout, or a 408, 429, 500, 502,
// 503 or 504 tries again each second, 30 times at most, within 240 s.
function get(host, port, timeout) {
  return new Promise((resolve) => {
    const req = http.request({ host, port, path: '/', method: 'GET', headers: { Host: `localhost:${port}` }, timeout }, (res) => {
      res.resume();
      resolve(res.statusCode);
    });
    req.on('timeout', () => req.destroy());
    req.on('error', () => resolve(0));
    req.end();
  });
}
async function probe(port) {
  const end = Date.now() + 240000;
  let code = 0;
  for (let n = 0; n <= 30; n++) {
    code = await get('127.0.0.1', port, 60000);
    if (!code) code = await get('::1', port, 60000);
    if (code && ![408, 429, 500, 502, 503, 504].includes(code)) return code;
    if (Date.now() + 1000 > end) break;
    await pause(1000);
  }
  return code;
}

async function cmdWait(port) {
  const log = f(port, 'log'), end = Date.now() + 240000;
  for (let i = 0; ;) {
    if (service.status(port) === 'down') {
      if (++i >= 10) { say('DIED'); printTail(log, 20); return 1; }
    } else if (bound(port)) {
      const lp = listenerPid(port);
      if (lp && !owns(port, lp)) { say(`BUSY_OTHER pid=${lp}`); return 1; }
      break;
    }
    if (Date.now() >= end) { say('TIMEOUT'); printTail(log, 20); return 1; }
    await pause(500);
  }
  const code = await probe(port);
  if (!code) { say('BOUND_NO_HTTP'); printTail(log, 20); return 1; }
  if (code >= 500) { say(`HTTP_5XX http=${code}`); printTail(log, 20); return 1; }
  say(`READY http=${code}`);
  return 0;
}

const errorLines = (lines, excludes) =>
  lines.filter((l) => ERRORS.test(l) && !NOISE.test(l) && !excludes.some((e) => e && l.includes(e)));

async function cmdWatch(port) {
  mkcache();
  fs.writeFileSync(f(port, 'watch'), `${process.pid}\n`);
  rm(f(port, 'paused'));
  const exc = f(port, 'exclude'), logf = f(port, 'log');
  if (!exists(exc)) fs.writeFileSync(exc, '');
  fs.appendFileSync(logf, '');
  let st = fs.statSync(logf), pos = st.size, ino = st.ino, rest = '';
  const excludes = read(exc).split('\n');
  for (const s of ['SIGTERM', 'SIGINT', 'SIGHUP']) process.on(s, () => process.exit(0));
  if (!owns(port, listenerPid(port))) {
    say(`dev-up: port ${port} was not started by serve; this watcher reports only the server going down`);
  }
  // One report per fall: after a restart binds the port again, the probe watches for the next one.
  // It polls, so a fall within about 1 s of the restart reads as the same fall.
  (async () => {
    for (;;) {
      while (bound(port)) await pause(5000);
      say(`dev-up: SERVER DOWN on port ${port}`);
      while (!bound(port)) await pause(1000);
    }
  })();
  // Follows the log by name, as tail -F does: serve moves the old log away and starts a new one.
  for (;;) {
    try { st = fs.statSync(logf); } catch { st = null; }
    if (st) {
      if (st.ino !== ino || st.size < pos) { pos = 0; ino = st.ino; rest = ''; }
      if (st.size > pos) {
        const fd = fs.openSync(logf, 'r'), b = Buffer.alloc(st.size - pos);
        try { fs.readSync(fd, b, 0, b.length, pos); } finally { fs.closeSync(fd); }
        pos = st.size;
        const lines = (rest + b.toString('utf8')).split('\n');
        rest = lines.pop();
        for (const l of errorLines(lines.map((x) => x.replace(/\r$/, '')), excludes)) say(l);
      }
    }
    await pause(300);
  }
}

function cmdStop(port, force) {
  if (!bound(port) && service.status(port) === 'down') { say('STOPPED'); return 0; }
  const lp = listenerPid(port);
  const cwd = (lp && procs.cwd(lp)) || '';
  let sent = 'SIGKILL';
  if (service.status(port) !== 'down' && (!lp || owns(port, lp))) service.stop(port);
  else if (orphan(cwd) || force === '--force') {
    if (!lp) die(3, "cannot see the listener's pid (another user's process?)");
    sent = procs.kill(lp);
  } else die(3, `port ${port} is held by pid ${lp || '?'}, which serve did not start; ask the user, then use --force`);
  for (let i = 0; i < 20; i++) {
    if (!bound(port) && service.status(port) === 'down') {
      rm(f(port, 'cmd'));
      say(orphan(cwd) ? `STOPPED orphan pid=${lp} cwd=${cwd}` : 'STOPPED');
      return 0;
    }
    sleep(500);
  }
  say(sent === 'SIGKILL'
    ? 'STILL_BOUND (SIGKILL was already sent, so something respawns it; tell the user and leave it)'
    : `STILL_BOUND (pid ${lp} got SIGTERM only, no SIGKILL; it ignores SIGTERM or something respawns it; tell the user)`);
  return 1;
}

// MemAvailable counts the page cache Linux can drop, which os.freemem() leaves out.
function availableGb() {
  const m = /^MemAvailable:\s+(\d+)/m.exec(read('/proc/meminfo') || '');
  return m ? +m[1] / 1048576 : os.freemem() / 1073741824;
}
// next dev keeps 2 to 6 GiB with nobody on it, and logs every request, so a silent log means idle.
// Vite logs none, so its silence proves nothing. PORT.hookoff changes on each prompt of the session
// that owns the server.
const REQUEST = /\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS) \//;
function reclaim(except) {
  const num = (name, fallback) => {
    const v = process.env[name] || fallback;
    if (!/^\d+(\.\d+)?$/.test(v)) die(2, `${name} must be a number, got '${v}'`);
    return +v;
  };
  const room = num('DEV_UP_ROOM_GB', '4'), idleMin = num('DEV_UP_IDLE_MIN', '120');
  if (!idleMin || availableGb() >= room) return;
  const mtime = (p) => { try { return fs.statSync(p).mtimeMs; } catch { return 0; } };
  const idle = readdir(CACHE).map((n) => /^(\d+)\.log$/.exec(n)).filter(Boolean).map((m) => m[1])
    .filter((port) => port !== String(except) && service.status(port) === 'running' && !alive(+(read(f(port, 'watch')) || 0))
      && REQUEST.test(read(f(port, 'log')) || ''))
    .map((port) => ({ port, min: Math.floor((Date.now() - Math.max(...['log', 'cmd', 'state', 'hookoff'].map((x) => mtime(f(port, x))))) / 60000) }))
    .filter(({ min }) => min >= idleMin)
    .sort((a, b) => b.min - a.min);
  for (const { port, min } of idle) {
    if (availableGb() >= room) return;
    service.stop(port);
    say(`RECLAIMED port=${port} idle=${min}min dir=${stateGet(port, 'dir') || '?'}`);
  }
}
function cmdReclaim() {
  mkcache();
  reclaim('');
  say(`ROOM available=${availableGb().toFixed(1)}GiB`);
  return 0;
}

function cmdGc() {
  const daysS = process.env.DEV_UP_GC_DAYS || '7';
  if (!/^\d+$/.test(daysS)) die(2, `DEV_UP_GC_DAYS must be a number, got '${daysS}'`);
  const days = +daysS, cutoff = Date.now() - days * 86400000, names = readdir(CACHE);
  const ports = [...new Set(names.map((n) => /^(\d+)\./.exec(n)).filter(Boolean).map((m) => m[1]))];
  let removed = 0, kept = 0;
  for (const port of ports) {
    const mine = names.filter((n) => n.startsWith(`${port}.`)).map((n) => path.join(CACHE, n));
    const recent = mine.some((p) => { try { return fs.statSync(p).mtimeMs > cutoff; } catch { return false; } });
    if (bound(port) || service.status(port) !== 'down' || recent) { kept++; continue; }
    rm(...mine);
    say(`REMOVED port=${port}`);
    removed++;
  }
  const pf = path.join(CACHE, 'ports');
  if (exists(pf)) writeAtomic(pf, portLines().filter(([, d]) => isDir(d)).map((r) => r.join('\t') + '\n').join(''));
  say(`GC removed=${removed} kept=${kept} days=${days}`);
  return 0;
}

function cmdUnwatched() {
  let sid = sessionId();
  if (!sid && !tty.isatty(0)) {
    const m = /"session_id"\s*:\s*"([^"]+)"/.exec(readStdin());
    sid = m ? m[1] : '';
  }
  if (!sid) return 0;
  for (const name of readdir(CACHE)) {
    const m = /^(\d+)\.state$/.exec(name);
    if (!m) continue;
    const port = m[1];
    if (stateGet(port, 'session') !== sid) continue;
    const st = service.status(port), log = f(port, 'log');
    if (bound(port) || st === 'restarting') {
      // up, or coming back
    } else if (st === 'running') {
      say(`dev-up: the unit on port ${port} runs but nothing listens on the port (log: ${log}).`);
    } else {
      say(`dev-up: the server on port ${port} is down (log: ${log}). Its state is cleared; run /${SKILL} ${port} to bring it back.`);
      const fall = (tailLines(log, 100000) || []).filter((l) => l.startsWith('dev-up: server exited')).pop();
      if (fall) say(fall);
      rm(f(port, 'state'), f(port, 'watch'), f(port, 'paused'), f(port, 'hookoff'), f(port, 'pid'));
      continue;
    }
    let size = 0;
    try { size = fs.statSync(log).size; } catch {}
    if (!alive(+(read(f(port, 'watch')) || 0)) && !exists(f(port, 'paused'))) {
      let off = +(read(f(port, 'hookoff')) || 0) || 0;
      if (size < off) off = 0;
      const exc = f(port, 'exclude');
      if (!exists(exc)) fs.writeFileSync(exc, '');
      let text = '';
      if (size > off) {
        const fd = fs.openSync(log, 'r'), b = Buffer.alloc(size - off);
        try { fs.readSync(fd, b, 0, b.length, off); } finally { fs.closeSync(fd); }
        text = b.toString('utf8');
      }
      const lines = text.split('\n').map((l) => l.replace(/\r$/, ''));
      const found = errorLines(lines, read(exc).split('\n')).slice(-5);
      if (found.length) { say(`dev-up: port ${port} logged errors since the last prompt:`); say(found.join('\n')); }
    }
    fs.writeFileSync(f(port, 'hookoff'), `${size}\n`);
  }
  return 0;
}

// POST with the body on stdin of nothing: the body sits in this process only.
function post(host, port, p, headers, body) {
  return new Promise((resolve) => {
    const req = http.request({ host, port, path: p, method: 'POST', timeout: 60000,
      headers: { ...headers, 'Content-Length': body.length } }, (res) => {
      let text = '';
      res.on('data', (c) => { if (text.length < 65536) text += c; });
      res.on('end', () => resolve({ code: res.statusCode, cookies: res.headers['set-cookie'] || [], body: text }));
    });
    req.on('timeout', () => req.destroy());
    req.on('error', (e) => resolve({ code: 0, refused: e.code === 'ECONNREFUSED', cookies: [] }));
    req.end(body);
  });
}

// Logs the tab in with no secret in an argument or in the output. CMD prints the sign-in body, this
// process posts it and writes the Set-Cookie values to a 0600 file, and a one-shot responder reads
// the file, deletes it and hands the cookies to the browser. Cookies ignore the port, so a
// responder on PORT.localhost sets them for the app on PORT.localhost:PORT.
async function cmdLogin(port, args) {
  const p = args[0] || '';
  if (!p.startsWith('/')) die(2, `login PORT PATH [--type T] -- CMD: PATH starts with /, got '${p}'`);
  let type = 'application/json', i = 1;
  for (; i < args.length; i += 2) {
    if (args[i] === '--') { i++; break; }
    if (args[i] === '--type') type = args[i + 1] || '';
    else die(2, `login: unknown argument '${args[i]}' (the command goes after --)`);
  }
  if (!args.slice(i).length) die(2, 'login: missing the command after --');
  if (!bound(port)) { say(`FREE: nothing listens on port ${port}`); return 1; }
  const app = `http://${port}.localhost:${port}`;
  mkcache();
  const base = path.join(CACHE, `${port}.login.${process.pid}${Math.random().toString(36).slice(2, 8)}`);
  try {
    const cmd = args.slice(i).join(' ');
    fs.writeFileSync(`${base}.cmd`, cmd + '\n', { mode: 0o600 });
    const spec = shellSpec(`${base}.cmd`, cmd, process.env);
    const r = cp.spawnSync(spec.file, spec.args, { ...spec.opts, stdio: ['ignore', 'pipe', 'inherit'], windowsHide: true, maxBuffer: 1 << 24 });
    rm(`${base}.cmd`);
    if (r.error || r.status !== 0) { say(`CMD_FAILED exit=${r.error ? 127 : r.status === null ? 1 : r.status}`); return 1; }
    const headers = { 'content-type': type, Origin: app, Host: `${port}.localhost:${port}` };
    let res = await post('127.0.0.1', port, p, headers, r.stdout);
    if (res.refused) res = await post('::1', port, p, headers, r.stdout);
    const code = res.code ? String(res.code) : '000';
    if (code === '000') { say(`LOGIN_FAILED http=000 (no response, so the sign-in may or may not have run; read logs ${port} before you retry)`); return 1; }
    if (!/^2\d\d$/.test(code)) {
      let reason = '';
      try { const j = JSON.parse(res.body); if (typeof j.code === 'string') reason = j.code.replace(/[^A-Za-z0-9_-]/g, '').slice(0, 40); } catch {}
      say(`LOGIN_FAILED http=${code}${reason ? ` code=${reason}` : ''}`);
      return 1;
    }
    if (!res.cookies.length) { say(`NO_COOKIE http=${code}`); return 1; }
    fs.writeFileSync(base, JSON.stringify(res.cookies), { mode: 0o600 });
    // Its own session, so the harness's cleanup of this call does not take it down.
    const relay = cp.spawn(process.execPath, [SELF, '_relay', base, `${app}/`], { detached: true, stdio: 'ignore', windowsHide: true });
    relay.unref();
    for (let n = 0; n < 50; n++) {
      const rp = (read(`${base}.port`) || '').trim();
      if (/^\d+$/.test(rp)) { say(`LOGIN http=${code} cookies=${res.cookies.length} open=http://${port}.localhost:${rp}/`); return 0; }
      await pause(100);
    }
    try { relay.kill(); } catch {}
    rm(base, `${base}.port`);
    die(3, 'the cookie responder did not start, but the POST already created a session on the server: running login again is safe (it creates another session)');
  } finally {
    rm(`${base}.cmd`, `${base}.port`);
  }
}

// The profile as a map, with PORT replaced by the port, except as a variable's name (PORT=3000, $PORT).
function profileFor(port) {
  const out = {};
  for (const l of (read(profileFile()) || '').split(/\r?\n/)) {
    const m = /^([a-z_]+):[ \t]*(.*)$/.exec(l);
    if (m) out[m[1]] = m[2].trim().replace(/(?<![\w${])PORT\b(?!=)/g, port);
  }
  return out;
}

async function cmdUp(args) {
  const rest = args.filter((a) => a !== '--no-login');
  if (rest.length > 1 || (rest[0] && !/^\d+$/.test(rest[0]))) die(2, `up [PORT] [--no-login], got '${args.join(' ')}'`);
  const { port, line } = rest[0] ? { port: rest[0], line: `PORT ${rest[0]}` } : pickPort('');
  say(line);
  say(groupLine());
  const p = profileFor(port);
  if (!p.app_dir || !p.dev) { say(`NO_PROFILE file=${profileFile()}`); return 1; }
  if (!port) return 1;
  const owner = ownerLine(port);
  say(`OWNER ${owner.line}`);
  if (!owner.ok) return 1;
  // The profile's paths and commands are relative to the checkout root.
  process.chdir(toplevel(process.cwd()));
  if (owner.line === 'FREE') {
    const needs = preflightLines(p.app_dir).filter((l) => /^(run|todo|warn served)/.test(l));
    if (needs.length) {
      needs.forEach((l) => say(l));
      if (p.prepare && needs.some((l) => !l.startsWith('warn'))) say(`PREPARE ${p.prepare}`);
      return 1;
    }
  }
  stateInit(port);
  if (owner.line === 'FREE') {
    cmdServe(port, ['--dir', p.app_dir, '--', p.dev]);
    if (await cmdWait(port)) return 1;
    if (p.login && !args.includes('--no-login')) {
      const m = /^(\/\S*)(?:\s+--type\s+(\S+))?\s+--\s+(.+)$/.exec(p.login);
      if (!m) { say('LOGIN_SKIPPED: the profile login line is not PATH [--type T] -- CMD'); return 1; }
      if (await cmdLogin(port, [m[1], ...(m[2] ? ['--type', m[2]] : []), '--', m[3]])) return 1;
    }
  }
  say(`UP tab=dev-${port} url=http://${port}.localhost:${port}`);
  return 0;
}

// The one-shot responder of login. It reads the cookies from the file, deletes it, listens on a
// free port of 127.0.0.1 and writes that port to FILE.port, then answers the first GET with the
// cookies and a 302 to the app. It exits after that GET, or after 60 s without one.
function cmdRelay(file, target) {
  const cookies = JSON.parse(fs.readFileSync(file, 'utf8'));
  rm(file);
  const s = http.createServer((req, res) => {
    if (req.method !== 'GET') { res.writeHead(405); res.end(); return; }
    res.writeHead(302, { 'Set-Cookie': cookies, Location: target, 'Cache-Control': 'no-store', 'Content-Length': '0' });
    res.end(() => process.exit(0));
  });
  s.listen(0, '127.0.0.1', () => fs.writeFileSync(`${file}.port`, String(s.address().port)));
  setTimeout(() => process.exit(0), 60000);
  return new Promise(() => {});
}

// The prompt hook requires this stub from the cache, so it needs no path to the skill.
function writeHookStub() {
  const stub = path.join(CACHE, 'unwatched-hook.cjs');
  const text = `process.argv = [process.argv[0], ${JSON.stringify(SELF)}, 'unwatched'];\nrequire(${JSON.stringify(SELF)});\n`;
  if (read(stub) === text) return;
  try { mkcache(); writeAtomic(stub, text); } catch {}
}

async function main([cmd = '', ...a]) {
  if (cmd === 'unwatched') {
    try { if (WIN || process.platform === 'linux') cmdUnwatched(); } catch {}
    return 0;
  }
  if (!WIN && process.platform !== 'linux') die(3, `dev-up.cjs runs on Linux and Windows, not ${process.platform}`);
  if (!['_exited', '_supervise', '_relay'].includes(cmd)) writeHookStub();
  if (['owner', 'serve', 'wait', 'logs', 'watch', 'stop', 'state', 'login', '_exited', '_supervise'].includes(cmd)) {
    if (!/^\d+$/.test(a[0] || '')) die(2, `PORT must be a number, got '${a[0] || ''}'`);
  }
  switch (cmd) {
    case 'owner': return cmdOwner(a[0]);
    case 'preflight': return cmdPreflight(a[0] === '--dir' ? a[1] : a[0]);
    case 'serve': return cmdServe(a[0], a.slice(1));
    case '_supervise': return cmdSupervise(a[0]);
    case '_exited': return cmdExited(a[0]);
    case '_relay': return cmdRelay(a[0], a[1]);
    case 'wait': return cmdWait(a[0]);
    case 'logs': {
      const n = a[1] || '40';
      if (!/^\d+$/.test(n)) die(2, 'logs PORT [N]: N must be a number');
      const lines = tailLines(f(a[0], 'log'), +n);
      if (!lines) die(1, `no log for port ${a[0]}: nothing was served there yet; start it with serve ${a[0]}`);
      for (const l of lines) say(l);
      return 0;
    }
    case 'watch': return cmdWatch(a[0]);
    case 'stop': return cmdStop(a[0], a[1]);
    case 'state': return cmdState(a[0], a[1], a.slice(2));
    case 'port': return cmdPort(a[0] || '');
    case 'plan':
      if (a[0] && !/^\d+$/.test(a[0])) die(2, `plan [PORT]: PORT must be a number, got '${a[0]}'`);
      return cmdPlan(a[0] || '');
    case 'up': return cmdUp(a);
    case 'profile': return cmdProfile();
    case 'group': return cmdGroup();
    case 'login': return cmdLogin(a[0], a.slice(1));
    case 'gc': return cmdGc();
    case 'reclaim': return cmdReclaim();
    case '': case 'help': case '-h': case '--help': usage(); return 0;
    default: say(`dev-up: unknown command '${cmd}'`); usage(); return 2;
  }
}

main(process.argv.slice(2)).then((code) => process.exit(code || 0), (e) => die(3, e && e.stack ? e.stack : String(e)));
