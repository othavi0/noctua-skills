// Runs scripts/dev-up.cjs as the browse-up skill against tiny node http servers in throwaway git
// repos, under a temp folder with a space in its name. Usage:
//   node evals/browse-up-script.test.cjs                              (Linux with systemd, or Windows)
//   DEV_UP_SERVICE=supervisor node evals/browse-up-script.test.cjs    (Linux, the Windows backend)
// Needs git and Node 20. Prints one ok or FAIL line per check and exits 1 on any FAIL.
'use strict';
const fs = require('fs');
const path = require('path');
const os = require('os');
const cp = require('child_process');
const http = require('http');
const net = require('net');

const WIN = process.platform === 'win32';
const HERE = path.resolve(__dirname, '..');
const DU = path.join(HERE, 'scripts', 'dev-up.cjs');
const has = (cmd) => cp.spawnSync(WIN ? 'where' : 'which', [cmd], { stdio: 'ignore' }).status === 0;
const SYSTEMD = !WIN && !process.env.DEV_UP_SERVICE && has('systemd-run')
  && cp.spawnSync('systemctl', ['--user', 'show-environment'], { stdio: 'ignore' }).status === 0;
const POSIX = !WIN;
const T = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'browse up ')));
const APP = path.join(T, 'app');
const fwd = (p) => p.replace(/\\/g, '/');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const read = (p) => { try { return fs.readFileSync(p, 'utf8'); } catch { return ''; } };
const alive = (pid) => { try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; } };
const GIT_ENV = { GIT_AUTHOR_NAME: 't', GIT_AUTHOR_EMAIL: 't@t', GIT_COMMITTER_NAME: 't', GIT_COMMITTER_EMAIL: 't@t' };
let ENV = { ...process.env, ...GIT_ENV, DEV_UP_CACHE: path.join(T, 'cache'), CLAUDE_CODE_SESSION_ID: 'session-a' };
const cache = () => ENV.DEV_UP_CACHE;
const pathKey = Object.keys(process.env).find((k) => k.toUpperCase() === 'PATH') || 'PATH';

let fails = 0, oks = 0;
function glob(p) {
  let r = '';
  for (let i = 0; i < p.length; i++) {
    const c = p[i];
    if (c === '*') r += '[\\s\\S]*';
    else if (c === '?') r += '[\\s\\S]';
    else if (c === '[' && p.indexOf(']', i + 2) > 0) { const j = p.indexOf(']', i + 2); r += `[${p.slice(i + 1, j)}]`; i = j; }
    else r += c.replace(/[.+^${}()|\\\/\]]/g, '\\$&');
  }
  return new RegExp(`^${r}$`);
}
function check(name, got, want) {
  if (glob(want).test(got)) { oks++; console.log(`ok   ${name}`); }
  else { fails++; console.log(`FAIL ${name}: got '${got}', want '${want}'`); }
}
function skip(name, why) { console.log(`skip ${name} (${why})`); }

function envOf(extra) {
  const env = { ...ENV, ...extra };
  for (const k of Object.keys(env)) if (env[k] === undefined) delete env[k];
  return env;
}
// One call of the script: stdout without its trailing newlines, stderr, exit code.
function du(args, { env, cwd = APP, input = '', timeout = 60000 } = {}) {
  const r = cp.spawnSync(process.execPath, [DU, ...args.map(String)], { cwd, env: envOf(env), input, encoding: 'utf8', timeout, windowsHide: true });
  const out = (r.stdout || '').replace(/\n+$/, ''), err = (r.stderr || '').replace(/\n+$/, '');
  return { out, err, code: r.status, both: [out, err].filter(Boolean).join('\n') };
}
const out = (...a) => du(...a).out;
const lines = (s) => s.split('\n');

function free(port) {
  return new Promise((r) => {
    const s = net.createServer();
    s.once('error', () => r(false));
    s.listen(port, () => s.close(() => r(true)));
  });
}
async function until(fn, ms) {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(250)) if (await fn()) return true;
  return false;
}
const bg = [];
function spawnBg(file, args, opts = {}) {
  const c = cp.spawn(file, args, { stdio: 'ignore', windowsHide: true, ...opts });
  bg.push(c);
  return c;
}

const SRV = path.join(T, 'srv.js'), FAKE = path.join(T, 'fake.js'), BODY = path.join(T, 'body.js'), ANC = path.join(T, 'anc.js');
const node = (file, ...args) => `node "${fwd(file)}" ${args.join(' ')}`.trim();
const srvPid = (port) => { const m = read(path.join(cache(), `${port}.log`)).match(/listening pid=(\d+)/g); return m ? +m.pop().split('=')[1] : 0; };
const exitedLines = (port) => lines(read(path.join(cache(), `${port}.log`))).filter((l) => l.startsWith('dev-up: server exited'));
const svc = (port) => { try { return JSON.parse(read(path.join(cache(), `${port}.svc`))); } catch { return null; } };
const unitShow = (port, ...props) => cp.spawnSync('systemctl', ['--user', 'show', ...props.flatMap((p) => ['-p', p]), '--value', `dev-up-${port}`], { encoding: 'utf8' }).stdout.trim().split('\n').join(' ');
const active = (port) => cp.spawnSync('systemctl', ['--user', 'is-active', `dev-up-${port}`], { encoding: 'utf8' }).stdout.trim();
const appendLog = (port, ...ls) => fs.appendFileSync(path.join(cache(), `${port}.log`), ls.map((l) => l + '\n').join(''));
const serve = (port, ...args) => du(['serve', String(port), ...args], { timeout: 30000 });
const wait = (port, o) => du(['wait', String(port)], { timeout: 300000, ...o });

// Git Bash, found the way the script finds it; on Linux plain bash.
function gitBash() {
  if (!WIN) return has('bash') ? 'bash' : null;
  const g = cp.spawnSync('where', ['git'], { encoding: 'utf8' }).stdout.split(/\r?\n/)[0];
  for (let d = g && path.dirname(g), i = 0; d && i < 3; i++, d = path.dirname(d)) {
    if (fs.existsSync(path.join(d, 'bin', 'bash.exe'))) return path.join(d, 'bin', 'bash.exe');
  }
  return null;
}

async function main() {
  let P;
  for (;;) {
    P = 20000 + Math.floor(Math.random() * 12000);
    let ok = true;
    for (let i = 0; i < 8 && ok; i++) ok = await free(P + i);
    if (ok) break;
  }
  const P2 = P + 1, P3 = P + 2, PA = P + 3, PF = P + 4, P5 = P + 5, P6 = P + 6, PH = P + 7;
  console.log(`# backend ${SYSTEMD ? 'systemd' : 'supervisor'}, ${process.platform}, temp ${T}`);

  fs.writeFileSync(SRV, `const http = require('http');
const [port, mode, marker] = process.argv.slice(2);
if (process.env.DEV_UP_PROBE) console.log('env DEV_UP_PROBE=' + process.env.DEV_UP_PROBE);
if (mode === 'ignore-term' || mode === 'ignore-both') process.on('SIGTERM', () => {});
if (mode === 'ignore-both') process.on('SIGINT', () => {});
if (mode === 'fail') { console.log('starting'); setTimeout(() => process.exit(1), 1000); }
else {
  if (mode === 'flaky' && !require('fs').existsSync(marker)) {
    require('fs').writeFileSync(marker, ''); console.log('flaky: the first start exits 1'); process.exit(1);
  }
  http.createServer((q, r) => { r.writeHead(200); r.end('ok'); }).listen(+port, () => console.log('listening pid=' + process.pid));
}
`);
  fs.writeFileSync(FAKE, `const http = require('http');
const port = +process.argv[2];
http.createServer((q, r) => {
  let body = '';
  q.on('data', (c) => (body += c));
  q.on('end', () => {
    let ok;
    if (q.url === '/form') ok = q.headers['content-type'] === 'application/x-www-form-urlencoded' && body === 'user=u&pass=hunter2';
    else { let j = {}; try { j = JSON.parse(body || '{}'); } catch {} ok = q.headers['content-type'] === 'application/json' && j.password === 'hunter2'; }
    ok = ok && q.headers.origin === 'http://' + port + '.localhost:' + port && q.headers.host === port + '.localhost:' + port;
    const h = { 'Content-Type': 'application/json' };
    if (q.url === '/banned') { r.writeHead(403, h); return r.end('{"code":"BANNED_USER","message":"tok-s3cr3t"}'); }
    if (ok && q.url !== '/nocookie') h['Set-Cookie'] = ['session_token=tok-s3cr3t; Path=/; HttpOnly; SameSite=Lax', 'session_data=dat-s3cr3t; Path=/; SameSite=Lax'];
    r.writeHead(ok ? 200 : 401, h);
    r.end('{"token":"tok-s3cr3t"}');
  });
}).listen(port, '127.0.0.1');
`);
  fs.writeFileSync(BODY, `const s = require('fs').readFileSync('.secret', 'utf8');
const k = process.argv[2];
process.stdout.write(k === 'form' ? 'user=u&pass=' + s : k === 'wrong' ? '{"password":"wrong"}' : JSON.stringify({ username: 'u', password: s }));
`);
  // A listener that is an ancestor of the script: the agent harness.
  fs.writeFileSync(ANC, `const cp = require('child_process'), net = require('net');
const [du, port] = process.argv.slice(2);
const s = net.createServer().listen(+port, '127.0.0.1', () => {
  for (const args of [['owner', port], ['preflight'], ['preflight', '--dir', '.']]) {
    const r = cp.spawnSync(process.execPath, [du, ...args], { encoding: 'utf8' });
    console.log(args[0] + ' | ' + r.stdout.split('\\n').filter((l) => /^(BUSY|warn served|ok checkout)/.test(l)).join(' '));
  }
  s.close();
});
`);

  const git = (cwd, ...a) => cp.spawnSync('git', a, { cwd, env: envOf(), stdio: 'ignore' });
  fs.mkdirSync(APP);
  git(APP, 'init', '-q');
  git(APP, 'commit', '-q', '--allow-empty', '-m', 'init');
  fs.mkdirSync(path.join(T, 'bin'));
  fs.mkdirSync(path.join(APP, 'node_modules', '.bin'), { recursive: true });
  fs.writeFileSync(path.join(T, 'bin', 'only-on-caller-path'), '#!/bin/sh\necho caller-path-ok\n', { mode: 0o755 });
  fs.writeFileSync(path.join(APP, 'node_modules', '.bin', 'only-in-node-modules'), '#!/bin/sh\necho local-bin-ok\n', { mode: 0o755 });
  fs.writeFileSync(path.join(APP, '.gitignore'), 'node_modules\n.secret\n.env\n');

  check('owner on a free port', out(['owner', P]), 'FREE');
  du(['state', P, 'init']);
  let r = du(['serve', P, '--', `only-on-caller-path; only-in-node-modules; echo "probe=$DEV_UP_PROBE"; exec ${node(SRV, P)}`],
    { env: { [pathKey]: path.join(T, 'bin') + path.delimiter + process.env[pathKey], DEV_UP_PROBE: 'probe-xyz' }, timeout: 30000 });
  check('serve returns once the service runs', lines(r.both)[0], `STARTED unit=dev-up-${P} *`);
  if (SYSTEMD) {
    check('the server runs as a systemd user unit', active(P), 'active');
    check('serve without --mem caps RAM at 8G and swap at 1G', unitShow(P, 'MemoryMax', 'MemorySwapMax'), '8589934592 1073741824');
  }
  check('wait on a healthy server', lines(wait(P).out)[0], 'READY http=200');
  if (!SYSTEMD) {
    const s = svc(P);
    check('the server runs under a live supervisor', `${!!s && alive(s.supervisor)} ${!!s && alive(s.child)}`, 'true true');
  }
  check("the server gets the caller's PATH, env and node_modules/.bin",
    lines(read(path.join(cache(), `${P}.log`))).filter((l) => /ok$|^probe=/.test(l.trimEnd())).map((l) => l.trimEnd()).join(' '),
    'caller-path-ok local-bin-ok probe=probe-xyz');
  check('owner names the listener pid and who started it', out(['owner', P]), `BUSY pid=${srvPid(P)} cwd=${APP} mine=yes via=dev-up state=mine`);
  check('owner exits 0 when this checkout serves the port', `exit=${du(['owner', P]).code}`, 'exit=0');
  check('preflight names the port this directory already serves', out(['preflight', APP]), `*warn served: this directory already serves port ${P} (pid *)*`);
  check('state show sees the server', (out(['state', P, 'show']).match(/server_alive=[a-z]*/) || [''])[0], 'server_alive=yes');
  du(['state', P, 'set', 'watcher_task=b123']);
  check("init keeps this session's state", lines(out(['state', P, 'init']))[0], 'kept:*');
  check('init kept the fields', out(['state', P, 'get', 'watcher_task']), 'b123');
  r = du(['state', P, 'set', 'tab_id=77']);
  check('state refuses the dev-up tab key: the tab id is always dev-PORT', `${r.both} exit=${r.code}`, "*unknown key 'tab_id'*exit=2");
  check('owner from another session says state=other', out(['owner', P], { env: { CLAUDE_CODE_SESSION_ID: 'session-b' } }), '*state=other');
  r = serve(P, '--', 'true');
  check('serve refuses a bound port and points at owner', `${r.err} exit=${r.code}`, `*already bound, so nothing started: run owner ${P} exit=3`);
  check('state refuses a placeholder task id', `exit=${du(['state', P, 'set', 'watcher_task=PENDING']).code}`, 'exit=3');

  du(['state', P, 'exclude', 'type is invalid (expected']);
  const events = path.join(T, 'events');
  const startWatch = async () => {
    fs.writeFileSync(events, '');
    const fd = fs.openSync(events, 'a');
    const w = spawnBg(process.execPath, [DU, 'watch', String(P)], { env: envOf(), cwd: APP, stdio: ['ignore', fd, 'ignore'], detached: POSIX });
    fs.closeSync(fd);
    await until(() => read(path.join(cache(), `${P}.watch`)).trim() === String(w.pid), 15000);
    await sleep(1500);
    return w;
  };
  let watcher = await startWatch();
  check('unwatched is silent while the watcher lives', out(['unwatched']), '');
  appendLog(P, ' GET /login?error=access_denied 200 in 12ms', '127.0.0.1 - - "GET /favicon.ico HTTP/1.1" 404 -',
    'Error: NEXT_REDIRECT', 'npm error signal SIGTERM', 'Error: type is invalid (expected a string)', 'TypeError: boom');
  await until(() => read(events).trim(), 5000);
  await sleep(700);
  check('watch passes only the real error, excludes are literal', read(events).trim(), 'TypeError: boom');
  watcher.kill('SIGTERM');
  await sleep(500);
  appendLog(P, 'Error: type is invalid (expected a number)', 'ReferenceError: late is not defined');
  let o = out(['unwatched']);
  check('unwatched prints the errors logged since the last prompt', o, `dev-up: port ${P} logged errors since the last prompt:*TypeError: boom*ReferenceError: late is not defined`);
  check('unwatched never asks for a re-arm', String((o.match(/re-arm|no live watcher/gi) || []).length), '0');
  check('unwatched applies the excludes', String((o.match(/type is invalid/g) || []).length), '0');
  check('unwatched prints each error once', out(['unwatched']), '');
  check('unwatched ignores another session', out(['unwatched'], { env: { CLAUDE_CODE_SESSION_ID: 'session-b' } }), '');
  du(['state', P, 'pause']);
  appendLog(P, 'TypeError: during an edit round');
  check('unwatched stays quiet while paused', out(['unwatched']), '');

  if (POSIX) {
    const gone = path.join(T, 'gone');
    fs.mkdirSync(gone);
    const orphanSrv = spawnBg(process.execPath, [SRV, String(P2)], { cwd: gone });
    await until(async () => !(await free(P2)), 10000);
    fs.rmSync(gone, { recursive: true, force: true });
    check('owner flags a server whose worktree was deleted', out(['owner', P2]), `BUSY pid=${orphanSrv.pid} cwd=${gone} (deleted) mine=orphan *`);
    check('stop takes an orphan down without --force', out(['stop', P2]), `STOPPED orphan pid=${orphanSrv.pid} cwd=${gone} (deleted)`);
    check('and frees its port', out(['owner', P2]), 'FREE');
  } else skip('orphan checks', 'Windows cannot delete the cwd of a live process');

  spawnBg(process.execPath, [SRV, String(P2)], { cwd: T });
  await until(async () => !(await free(P2)), 10000);
  check('stop refuses a listener serve did not start', `exit=${du(['stop', P2]).code}`, 'exit=3');
  serve(P2, '--', 'true');
  check('serve refuses and wait reports it', wait(P2).out.split('\n').join(' '), `DIED*port ${P2} is already bound*`);
  check('stop --force frees a foreign listener', out(['stop', P2, '--force']), 'STOPPED');
  if (POSIX) {
    const stubborn = spawnBg(process.execPath, [SRV, String(P2), 'ignore-term'], { cwd: T });
    await until(async () => !(await free(P2)), 10000);
    check('STILL_BOUND after --force says no SIGKILL went out', out(['stop', P2, '--force']), `STILL_BOUND (pid ${stubborn.pid} got SIGTERM only, no SIGKILL;*`);
    stubborn.kill('SIGKILL');
    await until(() => free(P2), 5000);
  } else skip('STILL_BOUND after SIGTERM', 'Windows --force ends the tree at once');

  const liveDeleted = path.join(T, 'live (deleted)');
  fs.mkdirSync(liveDeleted);
  spawnBg(process.execPath, [SRV, String(P2)], { cwd: liveDeleted });
  await until(async () => !(await free(P2)), 10000);
  check("a live dir named '* (deleted)' is not an orphan", out(['owner', P2]), '*mine=no*');
  check('owner exits 1 for a foreign listener', `exit=${du(['owner', P2]).code}`, 'exit=1');
  check('and stop still asks before killing it', `exit=${du(['stop', P2]).code}`, 'exit=3');
  du(['stop', P2, '--force']);

  watcher = await startWatch();
  du(['stop', P]);
  await until(() => read(events).includes('SERVER DOWN'), 15000);
  check('watch reports SERVER DOWN when the server stops', read(events), `*dev-up: SERVER DOWN on port ${P}*`);
  serve(P, '--', node(SRV, P));
  wait(P);
  await sleep(2000); // the probe polls each second for the server coming back; a real server stays up longer
  du(['stop', P]);
  await until(() => (read(events).match(/SERVER DOWN/g) || []).length >= 2, 15000);
  check('the same watcher reports a second fall after a restart', String((read(events).match(/SERVER DOWN/g) || []).length), '2');
  watcher.kill('SIGTERM');
  serve(P, '--', node(SRV, P));
  wait(P);
  const tree = [srvPid(P), ...(svc(P) ? [svc(P).child, svc(P).supervisor] : [])];
  check('stop frees the server serve started', out(['stop', P]), 'STOPPED');
  await sleep(300);
  check('stop leaves no process of the tree alive', tree.filter(alive).join(' '), '');
  if (SYSTEMD) check('stop removes the unit', active(P), 'inactive');
  else check('stop removes the supervisor file', String(fs.existsSync(path.join(cache(), `${P}.svc`))), 'false');
  fs.writeFileSync(path.join(cache(), `${P}.pid`), '');
  check('unwatched reports a dead server once, naming this skill', out(['unwatched']), `*server on port ${P} is down*run /browse-up ${P} to bring it back*`);
  check('and then clears its state', out(['unwatched']), '');
  check('the server-down branch removes the hook offset and the legacy pid file',
    ['hookoff', 'state', 'pid'].filter((e) => fs.existsSync(path.join(cache(), `${P}.${e}`))).join(' '), '');

  if (SYSTEMD) {
    cp.spawnSync('systemd-run', ['--user', '--quiet', `--unit=dev-up-${P}`, 'false']);
    await until(() => active(P) === 'failed', 5000);
    check('serve replaces a failed leftover unit', lines(serve(P, '--', `exec ${node(SRV, P)}`).both)[0], `STARTED unit=dev-up-${P} *`);
    wait(P);
    du(['stop', P]);
    cp.spawnSync('systemctl', ['--user', 'reset-failed', `dev-up-${P}`]);
  }

  du(['state', P, 'init']);
  fs.writeFileSync(path.join(APP, '.env'), `DEV_UP_ENVPORT=${P}\n`);
  serve(P, '--', `X=v; echo "x=\${X} pid=$$"; set -a; . ./.env; set +a; exec ${node(SRV, '${DEV_UP_ENVPORT}')}`);
  check('the port read from .env reaches the server', lines(wait(P).out)[0], 'READY http=200');
  const xLines = () => lines(read(path.join(cache(), `${P}.log`))).filter((l) => /^x=v pid=[0-9]/.test(l));
  check('bash, not the service manager, expands ${VAR} and $$', (xLines()[0] || '').trimEnd(), 'x=v pid=[0-9]*');
  // A daemon-reload rewrites the transient unit. systemd 262 doubled every $$ in it, so the unit's
  // bash read $$DEV_UP_LOG as its pid plus a name and wrote a stray file in the app's directory.
  if (SYSTEMD) cp.spawnSync('systemctl', ['--user', 'daemon-reload']);
  process.kill(srvPid(P), 'SIGKILL');
  await until(() => xLines().length >= 2, 15000);
  check(`${SYSTEMD ? 'after a daemon-reload, ' : ''}a killed server logs its real result`, exitedLines(P).join('|'),
    WIN ? 'dev-up: server exited result=exit-code code=exited status=1' : 'dev-up: server exited result=signal code=killed status=KILL');
  check('and bash still expands the command on the restart', String(xLines().length), '2');
  wait(P);
  du(['stop', P]);
  check('a stop logs nothing and leaves no file in the app',
    `${exitedLines(P).length} ${fs.readdirSync(APP).filter((n) => /DEV_UP|SERVICE_RESULT/.test(n)).length}`, '1 0');
  check('stop removes the command file', String(fs.existsSync(path.join(cache(), `${P}.cmd`))), 'false');

  fs.writeFileSync(path.join(cache(), `${P}.hookoff`), '30\n');
  serve(P, '--', `echo 'ReferenceError: x is not defined at boot'; exec ${node(SRV, P)}`);
  wait(P);
  check('after a restart the hook reads the new log from its start', out(['unwatched']), '*ReferenceError: x is not defined at boot*');
  fs.renameSync(path.join(cache(), `${P}.log`), path.join(T, 'log.bak'));
  check('the hook writes nothing to stderr when the log is gone', du(['unwatched']).err, '');
  fs.renameSync(path.join(T, 'log.bak'), path.join(cache(), `${P}.log`));
  du(['stop', P]);

  serve(P, '--', `exec ${node(SRV, P, 'ignore-term')}`);
  wait(P);
  let t0 = Date.now();
  o = out(['stop', P]);
  check('stop sends SIGINT: a server that ignores SIGTERM is gone in under 3 s', `${o} ${Date.now() - t0 < 3000}`, 'STOPPED true');
  if (POSIX) {
    serve(P, '--', `exec ${node(SRV, P, 'ignore-both')}`);
    wait(P);
    t0 = Date.now();
    o = out(['stop', P]);
    const s = (Date.now() - t0) / 1000;
    check('a server that ignores SIGINT and SIGTERM still dies by SIGKILL after the 10 s timeout', `${o} ${s >= 9 && s <= 15}`, 'STOPPED true');
  } else skip('SIGKILL after 10 s', 'Windows ends the tree at once');
  du(['state', P, 'rm']);

  serve(P, '--', node(SRV, P, 'fail'));
  check('wait reports a death the log never names', lines(wait(P).out)[0], 'DIED');
  serve(P, '--', `echo '[0] tailwind exited with code 1'; sleep 1; exec ${node(SRV, P)}`);
  check('wait ignores scary text from a live server', lines(wait(P).out)[0], 'READY http=200');
  du(['stop', P]);

  serve(P, '--', `sleep 2; exec ${node(SRV, P)}`);
  await sleep(500);
  check('stop catches a server that has not bound yet', out(['stop', P]), 'STOPPED');
  await sleep(2500);
  check('and it never binds later', out(['owner', P]), 'FREE');

  const marker = path.join(T, 'flaky marker');
  serve(P, '--', node(SRV, P, 'flaky', `"${fwd(marker)}"`));
  check('a server that exits 1 starts again', lines(wait(P).out)[0], 'READY http=200');
  check('and its fall is logged', exitedLines(P).join('|'), 'dev-up: server exited result=exit-code code=exited status=1');
  du(['stop', P]);

  const w2 = spawnBg(process.execPath, [DU, 'watch', String(P)], { env: envOf(), cwd: APP, detached: POSIX });
  await sleep(1500);
  w2.kill('SIGTERM');
  await sleep(500);
  check('a stopped watcher is gone', String(alive(w2.pid)), 'false');

  const wt = path.join(APP, '.claude', 'worktrees', 'wt');
  git(APP, 'worktree', 'add', '-q', '.claude/worktrees/wt');
  serve(P3, '--dir', wt, '--mem', '64M', '--swap', '32M', '--', node(SRV, P3));
  wait(P3);
  check('a nested worktree is not this checkout', out(['owner', P3]), '*mine=worktree*');
  if (SYSTEMD) {
    check("--mem becomes the unit's MemoryMax", unitShow(P3, 'MemoryMax'), '67108864');
    check("--swap becomes the unit's MemorySwapMax", unitShow(P3, 'MemorySwapMax'), '33554432');
  }
  du(['state', P3, 'init']);
  fs.writeFileSync(path.join(cache(), `${P3}.hookoff`), '');
  fs.writeFileSync(path.join(cache(), `${P3}.pid`), '');
  du(['stop', P3]);
  r = serve(P3, '--mem', 'none', '--', node(SRV, P3));
  wait(P3);
  if (SYSTEMD) check('--mem none lifts both ceilings', unitShow(P3, 'MemoryMax', 'MemorySwapMax'), 'infinity infinity');
  else check('the supervisor takes --mem and ignores it', lines(r.both)[0], `STARTED unit=dev-up-${P3} *`);
  du(['stop', P3]);
  du(['state', P3, 'rm']);
  check('state rm removes the hook offset and the legacy pid file',
    ['hookoff', 'pid'].filter((e) => fs.existsSync(path.join(cache(), `${P3}.${e}`))).join(' '), '');

  // The cmd.exe path, as on a Windows without Git Bash: NAME=value words become the environment.
  r = du(['serve', String(P5), '--', `DEV_UP_PROBE=no-bash ${node(SRV, P5)}`], { env: { DEV_UP_BASH: 'none', DEV_UP_SERVICE: 'supervisor' }, timeout: 30000 });
  check('without bash, serve still starts the command', lines(wait(P5, { env: { DEV_UP_SERVICE: 'supervisor' } }).out)[0], 'READY http=200');
  check('and a leading NAME=value reaches its environment', lines(read(path.join(cache(), `${P5}.log`))).filter((l) => l.startsWith('env ')).map((l) => l.trimEnd()).join('|'), 'env DEV_UP_PROBE=no-bash');
  du(['stop', P5], { env: { DEV_UP_SERVICE: 'supervisor' } });

  fs.writeFileSync(path.join(APP, '.env'), ['DATABASE_URL=postgresql://u:hunter2@localhost:54322/db', 'export NEXTAUTH_URL=http://localhost:3001', 'NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321', ''].join('\n'));
  o = out(['preflight', APP]);
  check('preflight warns about the app origin', o, '*NEXTAUTH_URL expects port 3001*');
  check('preflight leaves local services alone', String((o.match(/SUPABASE/g) || []).length), '0');
  check('preflight never prints a secret or a database url', String((o.match(/hunter2|DATABASE_URL/g) || []).length), '0');

  // The prompt hook, from SKILL.md, in every shell Claude Code runs hooks in. No session id in the
  // environment: the hook reads it from the JSON on stdin.
  const home = path.join(T, 'home');
  fs.mkdirSync(home);
  const skill = read(path.join(HERE, 'SKILL.md'));
  let hook = (skill.match(/^ *command: (.*)$/m) || ['', ''])[1];
  if (hook.startsWith("'")) hook = hook.slice(1, -1).replace(/''/g, "'");
  const hookEnv = envOf({ HOME: home, USERPROFILE: home, DEV_UP_CACHE: undefined, CLAUDE_CODE_SESSION_ID: undefined });
  const bash = gitBash();
  const shells = [];
  if (bash) shells.push(['bash -c', bash, ['-c', hook], {}]);
  if (WIN) {
    shells.push(['powershell -Command', 'powershell', ['-NoProfile', '-NonInteractive', '-Command', hook], {}]);
    shells.push(['cmd /c', process.env.ComSpec || 'cmd.exe', ['/d', '/s', '/c', `"${hook}"`], { windowsVerbatimArguments: true }]);
  }
  for (const [name, file, args, opts] of shells) {
    du(['state', P, 'init'], { env: { HOME: home, USERPROFILE: home, DEV_UP_CACHE: undefined, CLAUDE_CODE_SESSION_ID: 'session-h' } });
    const h = (sid) => cp.spawnSync(file, args, { env: hookEnv, input: `{"session_id":"${sid}"}`, encoding: 'utf8', cwd: APP, windowsHide: true, ...opts });
    const other = h('session-x');
    check(`the hook is silent for other sessions (${name})`, `${other.stdout}${other.stderr}exit=${other.status}`, 'exit=0');
    const mine = h('session-h');
    check(`the hook reaches the script through the cache stub (${name})`, `${mine.stdout} exit=${mine.status}`, `*server on port ${P} is down*exit=0`);
  }
  const noStub = cp.spawnSync(bash || process.execPath, bash ? ['-c', hook] : ['-e', '0'],
    { env: envOf({ HOME: path.join(T, 'nohome'), USERPROFILE: path.join(T, 'nohome') }), input: '{}', encoding: 'utf8' });
  check('the hook never fails the prompt when nothing is installed', `${noStub.stdout}${noStub.stderr}exit=${noStub.status}`, 'exit=0');

  const anc = cp.spawnSync(process.execPath, [ANC, DU, String(PH)], { cwd: APP, env: envOf(), encoding: 'utf8', timeout: 60000 }).stdout.trim().split('\n');
  check('owner calls a harness listener foreign', anc[0] || '', 'owner | BUSY pid=* mine=no via=other *');
  check('preflight skips a harness listener', anc[1] || '', `preflight | ok checkout ${APP} worktree=no`);
  check('preflight takes --dir', anc[2] || '', `preflight | ok checkout ${APP} worktree=no`);

  ENV = { ...ENV, DEV_UP_CACHE: path.join(T, 'cache2'), CLAUDE_CODE_SESSION_ID: 'session-a' };
  du(['state', P3, 'init']);
  const fresh = path.join(T, 'fresh');
  fs.mkdirSync(fresh);
  check('port names the port this checkout used last', out(['port']), `PORT ${P3}`);
  r = du(['port'], { cwd: fresh });
  check('port has none for another checkout', `${r.out} exit=${r.code}`, 'NO_PORT*exit=1');
  r = du(['profile']);
  check('profile has none at first and names the file', `${r.out} exit=${r.code}`, `NO_PROFILE file=${path.join(cache(), 'profiles')}${path.sep}*.md*exit=1`);
  fs.writeFileSync(r.out.replace(/^NO_PROFILE file=/, ''), 'app_dir: .\n');
  check('profile prints the file once written', out(['profile']).split('\n').join(' '), 'PROFILE file=*.md app_dir: .');
  check('group names the repo in its main checkout', out(['group']), 'GROUP label=app');
  git(APP, 'worktree', 'add', '-q', path.join(T, 'wt-b'));
  check("group adds the worktree's folder in a linked worktree", out(['group'], { cwd: path.join(T, 'wt-b') }), 'GROUP label=app · wt-b');
  git(APP, 'worktree', 'remove', '--force', path.join(T, 'wt-b'));
  git(APP, 'remote', 'add', 'origin', 'git@github.com:acme/loja.git');
  check('group takes the repo name from the origin URL', out(['group']), 'GROUP label=loja');
  git(APP, 'remote', 'remove', 'origin');
  fs.writeFileSync(path.join(cache(), '1.log'), 'old\n');
  const nineDays = (Date.now() - 9 * 86400000) / 1000;
  fs.utimesSync(path.join(cache(), '1.log'), nineDays, nineDays);
  fs.writeFileSync(path.join(cache(), '2.log'), 'new\n');
  check('gc removes a port that is down and old', out(['gc']), '*REMOVED port=1*');
  check('gc keeps a recent port', String(['1.log', '2.log'].filter((n) => fs.existsSync(path.join(cache(), n))).length), '1');
  check('gc keeps the profile and the ports file', `${lines(out(['profile']))[0]} ${out(['port'])}`, `PROFILE * PORT ${P3}`);
  r = du(['port', String(P3)], { cwd: fresh });
  check('port START names the first free port for a new checkout', `${r.out} exit=${r.code}`, `NO_PORT next=${P3}*exit=1`);
  du(['state', P3, 'rm']);

  // reclaim: a server nobody used for 2 h stops when memory is short, and only then.
  const hoursAgo = (port, h) => {
    const t = Date.now() / 1000 - h * 3600;
    for (const x of ['log', 'cmd', 'state', 'hookoff']) try { fs.utimesSync(path.join(cache(), `${port}.${x}`), t, t); } catch {}
  };
  const SHORT = { DEV_UP_ROOM_GB: '99999' };
  serve(P3, '--', node(SRV, P3));
  du(['wait', P3]);
  check('reclaim keeps a server in use', out(['reclaim'], { env: SHORT }), 'ROOM available=*GiB');
  hoursAgo(P3, 3);
  check('reclaim keeps a server that logs no requests', out(['reclaim'], { env: SHORT }), 'ROOM available=*GiB');
  appendLog(P3, ' GET / 200 in 5ms');
  hoursAgo(P3, 3);
  check('reclaim keeps an idle server while there is room', out(['reclaim'], { env: { DEV_UP_ROOM_GB: '0' } }), 'ROOM available=*GiB');
  check('DEV_UP_IDLE_MIN=0 never stops a server', out(['reclaim'], { env: { ...SHORT, DEV_UP_IDLE_MIN: '0' } }), 'ROOM available=*GiB');
  fs.writeFileSync(path.join(cache(), `${P3}.watch`), `${process.pid}\n`);
  check('reclaim keeps a server with a live watcher', out(['reclaim'], { env: SHORT }), 'ROOM available=*GiB');
  fs.rmSync(path.join(cache(), `${P3}.watch`));
  check('reclaim stops an idle server when memory is short', out(['reclaim'], { env: SHORT }).split('\n').join(' '), `RECLAIMED port=${P3} idle=180min dir=* ROOM available=*GiB`);
  check('the port of a reclaimed server is free', String(await until(() => free(P3), 10000)), 'true');
  check('reclaim refuses a limit that is no number', `exit=${du(['reclaim'], { env: { DEV_UP_ROOM_GB: 'x' } }).code}`, 'exit=2');
  du(['state', P3, 'rm']);

  // login: a fake app answers a sign-in POST with two cookies, one HttpOnly, when the password,
  // the content type, the Host and the Origin are right, and 401 otherwise.
  fs.writeFileSync(path.join(APP, '.secret'), 'hunter2');
  spawnBg(process.execPath, [FAKE, String(PA)]);
  await until(async () => !(await free(PA)), 10000);

  r = du(['plan']);
  check('plan names the port, the group, the owner and the profile, in that order',
    `${r.out.split('\n').join('|')} exit=${r.code}`, `PORT ${P3}|GROUP label=app|OWNER FREE|PROFILE file=*.md|app_dir: . exit=0`);
  r = du(['plan'], { cwd: fresh });
  check('plan on a checkout with no port and no profile still exits 0 and leaves out OWNER',
    `${r.out.split('\n').join('|')} exit=${r.code}`, 'NO_PORT|GROUP label=fresh|NO_PROFILE file=*.md exit=0');
  r = du(['plan', String(PA)]);
  check('plan PORT takes the argument and prints its owner line',
    `${r.out.split('\n').slice(0, 3).join('|')} exit=${r.code}`, `PORT ${PA}|GROUP label=app|OWNER BUSY pid=* mine=* via=other state=* exit=0`);
  fs.appendFileSync(lines(out(['profile']))[0].replace(/^PROFILE file=/, ''), `port: ${PA}\n`);
  git(APP, 'worktree', 'add', '-q', path.join(T, 'wt-c'));
  r = du(['plan'], { cwd: path.join(T, 'wt-c') });
  check('plan in a new worktree counts up from the profile port and owns next=',
    `${r.out.split('\n').join('|')} exit=${r.code}`, `NO_PORT next=${PA + 1}|GROUP label=app · wt-c|OWNER FREE|PROFILE file=*.md|app_dir: .|port: ${PA} exit=0`);
  git(APP, 'worktree', 'remove', '--force', path.join(T, 'wt-c'));
  check('plan refuses a port that is no number', `exit=${du(['plan', 'x']).code}`, 'exit=2');

  const drop = spawnBg(process.execPath, ['-e', `require('net').createServer((s) => s.destroy()).listen(${P6}, '127.0.0.1')`]);
  await until(async () => !(await free(P6)), 5000);
  r = du(['login', String(P6), '/api/sign-in', '--', 'echo {}']);
  check('LOGIN_FAILED http=000 says to read the log before a retry', `${r.out} exit=${r.code}`, `LOGIN_FAILED http=000 (no response*read logs ${P6} before you retry) exit=1`);
  drop.kill('SIGKILL');
  const loginOut = [];
  const login = (args, env) => { const x = du(['login', String(PA), ...args], { env }); loginOut.push(x.both); return x; };
  const relayGet = (url) => new Promise((resolve) => {
    const port = +url.match(/:(\d+)\/$/)[1];
    const req = http.get({ host: '127.0.0.1', port, path: '/', headers: { Host: `${PA}.localhost:${port}` }, timeout: 5000 }, (res) => {
      res.resume();
      const h = [];
      for (let i = 0; i < res.rawHeaders.length; i += 2) h.push(`${res.rawHeaders[i]}: ${res.rawHeaders[i + 1]}`);
      resolve({ status: res.statusCode, h });
    });
    req.on('timeout', () => req.destroy());
    req.on('error', () => resolve({ status: '000', h: [] }));
  });
  const loginFiles = () => String(fs.readdirSync(cache()).filter((n) => n.includes('login')).length);
  const json = node(BODY, 'json');
  r = login(['/api/sign-in', '--', json]);
  check('login posts the body and prints the responder URL', `${r.both} exit=${r.code}`, `LOGIN http=200 cookies=2 open=http://${PA}.localhost:*/ exit=0`);
  check('login leaves no file with the headers', loginFiles(), '0');
  const url = r.out.split('open=')[1] || 'http://x:1/';
  const relay = await relayGet(url);
  check('the responder answers 302', String(relay.status), '302');
  check('with both cookies verbatim', relay.h.filter((l) => /^set-cookie:/i.test(l)).map((l) => l.replace(/^set-cookie: /i, '')).join('|'),
    'session_token=tok-s3cr3t; Path=/; HttpOnly; SameSite=Lax|session_data=dat-s3cr3t; Path=/; SameSite=Lax');
  check('and the app root as Location, never cached', relay.h.filter((l) => /^(location|cache-control):/i.test(l)).sort().join('|'),
    `Cache-Control: no-store|Location: http://${PA}.localhost:${PA}/`);
  await sleep(300);
  check('a second GET finds nothing listening', String((await relayGet(url)).status), '000');
  r = login(['/api/sign-in', '--', node(BODY, 'wrong')]);
  check('a 401 gives LOGIN_FAILED and exit 1', `${r.both} exit=${r.code}`, 'LOGIN_FAILED http=401 exit=1');
  check('a failed login leaves no file with the headers', loginFiles(), '0');
  r = login(['/banned', '--', json]);
  check('a 403 with a JSON code prints the code and nothing else of the body', `${r.both} exit=${r.code}`, 'LOGIN_FAILED http=403 code=BANNED_USER exit=1');
  r = login(['/nocookie', '--', json]);
  check('a 2xx without a cookie gives NO_COOKIE and exit 1', `${r.both} exit=${r.code}`, 'NO_COOKIE http=200 exit=1');
  r = login(['/form', '--type', 'application/x-www-form-urlencoded', '--', node(BODY, 'form')]);
  check('--type sets the content type of the post', `${r.both} exit=${r.code}`, 'LOGIN http=200 cookies=2 open=* exit=0');
  await relayGet(r.out.split('open=')[1] || 'http://x:1/');
  r = du(['login', String(PA), '/api/sign-in', '--', 'exit 4']);
  check('a failing command posts nothing: CMD_FAILED', `${r.both} exit=${r.code}`, 'CMD_FAILED exit=4*exit=1');
  r = du(['login', String(PF), '/api/sign-in', '--', json]);
  check('login on a port nothing listens on is a negative verdict', `${r.both} exit=${r.code}`, 'FREE*exit=1');
  if (bash) {
    r = login(['/api/sign-in', '--', 'printf "{\\"username\\":\\"u\\",\\"password\\":\\"%s\\"}" "$(cat .secret)"']);
    check('the login command runs in bash', `${r.both} exit=${r.code}`, 'LOGIN http=200 cookies=2 open=* exit=0');
    await relayGet(r.out.split('open=')[1] || 'http://x:1/');
  }
  r = login(['/api/sign-in', '--', json], { DEV_UP_BASH: 'none' });
  check('without bash the login command runs in the system shell', `${r.both} exit=${r.code}`, 'LOGIN http=200 cookies=2 open=* exit=0');
  await relayGet(r.out.split('open=')[1] || 'http://x:1/');
  check('no login output holds the password, the response body or a cookie value', String(loginOut.filter((l) => /hunter2|s3cr3t|token/.test(l)).length), '0');

  // up: the same fake app, started from a profile.
  r = du(['up', String(PF)], { cwd: fresh });
  check('up without a profile stops and names the file', `${r.out.split('\n').join('|')} exit=${r.code}`, `PORT ${PF}|GROUP label=fresh|NO_PROFILE file=*.md exit=1`);
  const profile = lines(out(['profile']))[0].replace(/^PROFILE file=/, '');
  const setProfile = (...ls) => fs.writeFileSync(profile, ['app_dir: .', ...ls, ''].join('\n'));
  const dev = `dev: DEV_UP_PROBE=http://PORT.localhost:PORT ${node(FAKE, 'PORT')}`;
  setProfile(dev, 'prepare: make ready', `login: /api/sign-in -- ${json}`);
  r = du(['up', String(PA)]);
  check('up leaves a port that another process holds', `${lines(r.out).pop()} exit=${r.code}`, 'OWNER BUSY * mine=no * exit=1');
  fs.writeFileSync(path.join(APP, 'package.json'), '{}');
  fs.writeFileSync(path.join(APP, 'package-lock.json'), '{}');
  fs.renameSync(path.join(APP, 'node_modules'), path.join(APP, 'nm-away'));
  r = du(['up', String(PF)]);
  check('up stops at a missing install and names the prepare command', `${r.out.split('\n').slice(3).join('|')} exit=${r.code}`, 'run cd * && npm ci|PREPARE make ready exit=1');
  check('and starts nothing', out(['owner', PF]), 'FREE');
  fs.renameSync(path.join(APP, 'nm-away'), path.join(APP, 'node_modules'));
  const upLogin = du(['up', String(PF)], { timeout: 300000 });
  check('up serves, waits, logs in and ends with UP', `${upLogin.out.split('\n').slice(2).join('|')} exit=${upLogin.code}`,
    `OWNER FREE|STARTED unit=dev-up-${PF} *|READY http=401|LOGIN http=200 cookies=2 open=http://${PF}.localhost:*/|UP tab=dev-${PF} url=http://${PF}.localhost:${PF} exit=0`);
  check('up prints no password and no cookie value', String(/hunter2|s3cr3t/.test(upLogin.both)), 'false');
  await relayGet((upLogin.out.match(/open=(\S+)/) || [, 'http://x:1/'])[1]);
  check('up takes the port for this session', out(['state', PF, 'get', 'session']), 'session-a');
  r = du(['up', String(PF)]);
  check('a second up keeps the server and does not log in again', `${r.out.split('\n').slice(2).join('|')} exit=${r.code}`,
    `OWNER BUSY * mine=yes via=dev-up state=mine|UP tab=dev-${PF} url=* exit=0`);
  du(['stop', PF]);
  r = du(['up', String(PF), '--no-login'], { timeout: 300000 });
  check('up --no-login leaves the login out', `${r.out.split('\n').slice(4).join('|')} exit=${r.code}`, `READY http=401|UP tab=dev-${PF} * exit=0`);
  du(['stop', PF]);
  setProfile(`dev: ${node(SRV, 'PORT', 'fail')}`);
  r = du(['up', String(PF)], { timeout: 300000 });
  check('up ends with the verdict of a server that dies', `${r.out.split('\n').slice(4)[0]} ${/^UP /m.test(r.out)} exit=${r.code}`, 'DIED false exit=1');
  du(['stop', PF]);
  if (bash) {
    setProfile(`dev: PORT=PORT; export PORT; exec ${node(SRV, '$PORT')}`);
    r = du(['up', String(PF)], { timeout: 300000 });
    check('PORT as a variable name in the dev line stays', `${lines(r.out).pop()} exit=${r.code}`, `UP tab=dev-${PF} * exit=0`);
    du(['stop', PF]);
  }
  du(['state', PF, 'rm']);
  check('up refuses a port that is no number', `exit=${du(['up', 'x']).code}`, 'exit=2');

  check('help prints the whole header', lines(out(['help'])).pop(), '# Exit codes: *');
  const usage = du(['bogus']);
  const commands = ['owner', 'preflight', 'serve', 'wait', 'logs', 'watch', 'stop', 'state', 'plan', 'up', 'port', 'profile', 'group', 'login', 'gc', 'reclaim', 'unwatched'];
  check('an unknown command exits 2 and lists every command',
    `${commands.filter((c) => !new RegExp(`^#   ${c}\\b`, 'm').test(usage.out)).join(' ')} exit=${usage.code}`, ' exit=2');
  fs.writeFileSync(path.join(cache(), `${P}.log`), 'one\ntwo\nthree\n');
  check('logs prints the last N lines of the log', out(['logs', P, '2']).split('\n').join(' '), 'two three');
  r = du(['logs', '9']);
  check('logs without a log is a negative verdict that points at serve', `${r.err} exit=${r.code}`, '*start it with serve 9 exit=1');
}

function cleanup() {
  for (const c of bg) try { c.kill('SIGKILL'); } catch {}
  for (const c of ENV.DEV_UP_CACHE ? [path.join(T, 'cache'), path.join(T, 'cache2')] : []) {
    for (const n of fs.existsSync(c) ? fs.readdirSync(c) : []) {
      const m = /^(\d+)\.svc$/.exec(n);
      if (m) du(['stop', m[1]], { env: { DEV_UP_CACHE: c } });
    }
  }
  if (SYSTEMD) {
    const units = cp.spawnSync('systemctl', ['--user', 'list-units', '--all', '--plain', '--no-legend', 'dev-up-*'], { encoding: 'utf8' }).stdout;
    for (const l of units.split('\n')) {
      const u = l.trim().split(/\s+/)[0];
      const port = u && +u.replace(/^dev-up-|\.service$/g, '');
      if (port && read(path.join(T, 'cache', `${port}.log`))) {
        cp.spawnSync('systemctl', ['--user', 'stop', u]);
        cp.spawnSync('systemctl', ['--user', 'reset-failed', u]);
      }
    }
  }
  try { fs.rmSync(T, { recursive: true, force: true, maxRetries: 5 }); } catch {}
}

main().then(() => {
  cleanup();
  console.log(`${oks} ok, ${fails} failure(s)`);
  process.exit(fails > 0 ? 1 : 0);
}, (e) => {
  console.log(`FAIL the suite crashed: ${e && e.stack}`);
  cleanup();
  process.exit(1);
});
