#!/usr/bin/env python3
"""Find candidate slow patterns that spread through a repository, and keep the books on each one until the report.

Needs: python 3.9+, git, ast-grep (https://ast-grep.github.io). The db command needs psql and DATABASE_URL.
Reads the repository; writes only to --out.

  scan.py status               stack, size and the last report; changes nothing
  scan.py inventory            start a run: stack, references to read, rules, lints, baselines and CI already in the repo
  scan.py code [--two-ways]    structural candidates, one line per signal, details in --out
  scan.py db                   Postgres catalog candidates crossed with the code
  scan.py live < LOG           statements in an auto_explain JSON log: runs, identical repeats, plans
  scan.py spread               each code signal now against --since: what arrived and what left
  scan.py batch [--size 30] [--agents 4] [--only SIGNAL or CLASS,...] [--path REGEX] [--one-off]
                               one file per judge, hottest causes first
  scan.py judge < VERDICTS     record `id | finding, recheck, exception or wrong | reason`, one per line
  scan.py close ID,... STATE NOTE
                               settle findings: proved, owner, dropped, unproven or fixed, with the number that shows it
  scan.py report [--exceptions] [--save < TEXT]
                               the table of every settled candidate; fails while one is open. --exceptions
                               also lists what the judges excused, with the reason. --save keeps the
                               written report beside the ledger

Common: --root DIR (default .), --since 90.days, --out DIR (default: a folder in the system cache),
--exclude REGEX (repeatable).
"""
import argparse, collections, datetime, hashlib, json, os, re, shutil, subprocess, sys, tempfile, urllib.parse

EXT = {".ts": "ts", ".mts": "ts", ".cts": "ts", ".tsx": "tsx", ".js": "js", ".mjs": "js", ".cjs": "js",
       ".jsx": "js", ".py": "py", ".rs": "rs"}
JS = {"ts", "tsx", "js"}
MARKUP = (".tsx", ".jsx", ".html", ".astro", ".vue", ".svelte")
SKIP = re.compile(r"(^|/)(node_modules|vendor|dist|build|target|\.next|\.agents|\.claude|migrations?|migracoes|__snapshots__"
                  r"|generated|third_party)/|\.(d|gen|generated|min)\.\w+$|(^|/)[^/]*\.config\.\w+$")
TEST = re.compile(r"(^|/)(tests?|testes|__tests__|e2e|evals|fixtures?|examples?|benches)/|\.(test|spec|stories)\.\w+$|(^|/)(test_|conftest)[^/]*\.py$")
ONE_OFF = re.compile(r"(^|/)(scripts?|tools?|seeds?|bin)/|(^|/)(seed|carga|import|backfill)[-_.]")

QUERY = {
    "js": re.compile(r"(?<!Array)(?<!Buffer)(?<!Object)\.from\(\s*[A-Za-z_$][\w$.]*\s*\)|\.(execute|findMany|findFirst|findUnique"
                     r"|findOne|aggregate|\$count|\$queryRaw|\$executeRaw|queryRaw)\s*[(`<]|\.insert\([^()]*\)\s*\.values\(|\.update\([^()]*\)\s*\.set\("
                     r"|\.delete\([^()]*\)\s*\.where\(|\b(pool|client|db|conn|connection|knex|tx|sql)\.(query|raw|unsafe|all|get|run)\(|\bfetch\("),
    "py": re.compile(r"\.objects\.|\bsession\.(?:commit|flush)\(|\.save\(|\.(execute|executemany|scalars?|fetch_all|fetch_one|fetchrow|fetchval)\(|\b(?:session|db)\.(query|get|refresh)\("
                     r"|\b(requests|httpx|client)\.(get|post|put|patch|delete|request)\("),
    "rs": re.compile(r"\.(fetch_one|fetch_all|fetch_optional|execute|query_row|query_map)(::<[^(]*>)?\(|\.(load|get_result|get_results|first)::<|\breqwest::|\.send\(\)\s*\.await"),
}
WRITE = re.compile(r"\.insert\(|\.update\(|\.delete\([^()]*\)\s*\.where|\binsert into\b|\bupdate \w+ set\b|\.(save|bulk_create|create|commit|flush)\(", re.I)
CALL = re.compile(r"(?<![\w$])([A-Za-z_$][\w$]{2,})\s*(?:<[^<>()]*>|::<[^()]*>)?\(")
COMMON = set("if for while switch catch return function async await typeof super constructor require import get set map filter reduce "
             "forEach push join slice find some every then test describe expect main new default from select where values update "
             "insert delete execute query run init setup handler render parse format load save open close create build print len "
             "str int list dict range sorted enumerate isinstance drop fmt from into send recv next finish close clone serialize deserialize GET POST PUT PATCH DELETE generateMetadata generateStaticParams".split())
WRAP = (r"(?:lower|upper|unaccent|translate|regexp_replace|replace|normalize|date|date_trunc|to_char|extract|coalesce|cast|substr|substring|trim|concat)")
OPS = r"(?:>=|<=|<>|!=|=|<|>|\bbetween\b|\bin\b|\bi?like\b)"
CMP = r"(?:gte|lte|gt|lt|eq|ne|between|inArray|like|ilike)"
OVERLAP = {
    "dates": "date-fns dayjs moment luxon @js-joda/core chrono time arrow pendulum",
    "http client": "axios got ky node-fetch superagent requests httpx aiohttp reqwest ureq",
    "validation": "zod yup joi valibot ajv superstruct pydantic marshmallow cerberus",
    "client state": "zustand redux @reduxjs/toolkit jotai recoil mobx valtio",
    "server state": "@tanstack/react-query swr @apollo/client urql",
    "class names": "clsx classnames classcat",
    "orm": "drizzle-orm @prisma/client typeorm sequelize knex mikro-orm sqlalchemy peewee tortoise-orm sqlx diesel sea-orm",
    "icons": "lucide-react react-icons @heroicons/react @tabler/icons-react @phosphor-icons/react",
    "utilities": "lodash lodash-es underscore ramda remeda es-toolkit",
    "forms": "react-hook-form formik @tanstack/react-form final-form",
    "test runner": "jest vitest mocha ava jasmine",
    "motion": "framer-motion motion gsap @react-spring/web",
    "errors": "anyhow eyre color-eyre failure",
}
IRREVERSIBLE = re.compile(r"send|pay|charge|refund|delet|destroy|remove|publish|submit|approve|sign|envi|pag|exclu|apag|remov|public|aprov|assin|cancel", re.I)
CHUNKED = re.compile(r"\.chunks(_exact)?\(|\brange\(.*,.*,|\+=\s*[A-Z_\d]|\b(chunk|chunked|batched|sliding_window)\(")


def die(msg):
    sys.exit(f"scan.py: {msg}")


def run(args, cwd=None, check=True, env=None):
    p = subprocess.run(args, cwd=cwd, capture_output=True, env=env)
    if check and p.returncode != 0:
        die(f"{args[0]} failed ({p.returncode}): {p.stderr.decode(errors='replace')[:600]}")
    return p.stdout.decode("utf-8", "replace")


def lang(path):
    return EXT.get(os.path.splitext(path)[1])


def fam(path):
    l = lang(path)
    return "js" if l in JS else l


def balanced(s, i, open_="(", close=")"):
    """Index after the bracket that closes the one at s[i]."""
    depth = 0
    for j in range(i, min(len(s), i + 20000)):
        if s[j] == open_:
            depth += 1
        elif s[j] == close:
            depth -= 1
            if depth == 0:
                return j + 1
    return len(s)


# ---------------------------------------------------------------- source model

def rules_yaml():
    docs = []

    def add(rid, language, rule):
        docs.append(json.dumps({"id": rid, "language": language, "severity": "info", "message": rid, "rule": rule}))
    for language in ("TypeScript", "Tsx", "JavaScript"):
        arrow = {"any": [{"kind": "arrow_function"}, {"kind": "function_expression"}]}
        add("fn", language, {"any": [{"kind": "function_declaration"}, {"kind": "method_definition"},
                                     {"kind": "variable_declarator", "has": {**arrow, "stopBy": "end"}},
                                     {"kind": "pair", "has": {**arrow, "field": "value"}}]})
        add("loop", language, {"any": [{"kind": k} for k in ("for_statement", "for_in_statement", "while_statement", "do_statement")]})
        add("iter", language, {"kind": "call_expression", "has": {"field": "function", "kind": "member_expression",
            "has": {"field": "property", "regex": "^(map|forEach|flatMap|reduce)$"}}})
        add("iter", language, {"kind": "call_expression", "has": {"field": "function", "regex": "^(pMap|pEach|pMapSeries|mapLimit|eachLimit)$"}})
        add("comment", language, {"kind": "comment"})
    add("fn", "Python", {"kind": "function_definition"})
    add("loop", "Python", {"any": [{"kind": k} for k in ("for_statement", "while_statement", "list_comprehension",
                                                          "generator_expression", "dictionary_comprehension")]})
    add("body", "Python", {"kind": "block", "inside": {"any": [{"kind": "for_statement"}, {"kind": "while_statement"}], "field": "body"}})
    add("comment", "Python", {"kind": "comment"})
    add("fn", "Rust", {"kind": "function_item"})
    add("loop", "Rust", {"any": [{"kind": k} for k in ("for_expression", "while_expression", "loop_expression")]})
    add("iter", "Rust", {"kind": "call_expression", "regex": "(?s)\\.(map|then|for_each)\\("})
    add("comment", "Rust", {"any": [{"kind": "line_comment"}, {"kind": "block_comment"}]})
    return "\n---\n".join(docs)


FN_NAME = re.compile(r"(?:pub(?:\([^)]*\))?\s+)?(?:export\s+)?(?:default\s+)?(?:const\s+|unsafe\s+)?(?:static\s+)?(?:async\s+)?"
                     r"(?:function\s*\*?\s*|def\s+|fn\s+|get\s+|set\s+)?([A-Za-z_$][\w$]*)")


class Fn:
    __slots__ = ("name", "file", "a", "b", "direct")

    def __init__(self, name, file, a, b, direct):
        self.name, self.file, self.a, self.b, self.direct = name, file, a, b, direct


class Repo:
    """Sources are read as latin-1, so a character index is a byte offset, the unit ast-grep reports."""

    def __init__(self, root, exclude=(), files=None):
        self.root = root
        extra = [re.compile(e) for e in exclude]
        listed = files if files is not None else run(["git", "ls-files", "-z"], cwd=root).split("\0")
        self.all = [f for f in listed if os.path.isfile(os.path.join(root, f))]
        keep = [f for f in self.all if not SKIP.search(f) and not TEST.search(f) and not any(e.search(f) for e in extra)]
        self.files = [f for f in keep if lang(f)]
        self.markup = [f for f in keep if f.endswith(MARKUP)]
        self.sql = [f for f in keep if f.endswith(".sql")]
        self.src, self.fns, self.loops, self.iters, self.bodies = {}, *(collections.defaultdict(list) for _ in range(4))
        for f in set(self.files) | set(self.markup) | set(self.sql):
            with open(os.path.join(root, f), encoding="latin-1", newline="") as fh:
                self.src[f] = fh.read()
        self._parse()

    def _parse(self):
        if not self.files:
            return
        exe = shutil.which("ast-grep") or die("ast-grep not found; install it with npm i -g @ast-grep/cli, cargo install ast-grep or pipx install ast-grep-cli")
        rules, comments = rules_yaml(), collections.defaultdict(list)
        for i in range(0, len(self.files), 800):
            out = subprocess.run([exe, "scan", "--inline-rules", rules, "--json=stream", "--no-ignore", "hidden", *self.files[i:i + 800]],
                                 cwd=self.root, capture_output=True)
            if out.returncode not in (0, 1):
                die("ast-grep failed: " + out.stderr.decode(errors="replace")[:600])
            for line in out.stdout.splitlines():
                m = json.loads(line)
                f, r = m["file"], m["range"]["byteOffset"]
                a, b, rid = r["start"], r["end"], m["ruleId"]
                if rid == "comment":
                    comments[f].append((a, b))
                elif rid == "fn":
                    text = self.src[f][a:a + 400]
                    name = FN_NAME.match(text)
                    if name:
                        head = text[name.end():].lstrip()
                        direct = not head.startswith("=") and not head.startswith(":") or bool(
                            re.match(r"(?::[^=]*(?:=>[^=]*)?)?=\s*(async\s*)?(\([^)]*\)|\w+|function|<)[^;]{0,200}?(=>|\{)", head))
                        self.fns[f].append(Fn(name.group(1), f, a, b, direct))
                elif rid == "loop":
                    self.loops[f].append((a, b))
                elif rid == "body":
                    self.bodies[f].append((a, b))
                else:
                    self.iters[f].append((a, b))
        self.raw = dict(self.src)
        for f, spans in comments.items():
            s = self.src[f]
            parts, last = [], 0
            for a, b in sorted(spans):
                if a < last:
                    continue
                parts += [s[last:a], re.sub(r"[^\n]", " ", s[a:b])]
                last = b
            self.src[f] = "".join(parts) + s[last:]
        for f in self.files:
            if fam(f) == "rs":
                for m in reversed(list(re.finditer(r"#\[cfg\(test\)\]\s*(?:pub\s+)?mod\s+\w+\s*\{", self.src[f]))):
                    a, b = m.start(), self.end_of_block(f, m.end() - 1)
                    self.src[f] = self.src[f][:a] + re.sub(r"[^\n]", " ", self.src[f][a:b]) + self.src[f][b:]
                    for spans in (self.loops, self.iters):
                        spans[f] = [(x, y) for x, y in spans[f] if not a <= x < b]
                    self.fns[f] = [fn for fn in self.fns[f] if not a <= fn.a < b]

    def end_of_block(self, f, i):
        """The end of the braces opened at i; a closing brace at column 0 ends a top-level block in formatted code."""
        end = self.src[f].find("\n}", i)
        return end + 2 if end >= 0 else len(self.src[f])

    def line(self, f, i):
        return self.src[f].count("\n", 0, i) + 1

    def snippet(self, f, line, before=3, after=12):
        lines = self.src[f].split("\n")
        a = max(0, line - 1 - before)
        text = "\n".join(f"{a + n + 1}: {l[:200]}" for n, l in enumerate(lines[a:line + after]))
        return text.encode("latin-1", "replace").decode("utf-8", "replace")

    def imports(self, f):
        """Imported name -> last segment of the module it comes from."""
        s, names = self.src[f], {}
        if fam(f) == "js":
            for m in re.finditer(r"import\s+(?:type\s+)?([^;]*?)\s+from\s+['\"]([^'\"]+)", s):
                names.update({w.split(" as ")[-1].strip(): m.group(2).split("/")[-1] for w in re.split(r"[{},]", m.group(1)) if w.strip()})
        elif fam(f) == "py":
            for m in re.finditer(r"^\s*from\s+(\S+)\s+import\s+(\([^)]*\)|[^\n]*)", s, re.M):
                names.update({w: m.group(1).split(".")[-1] for w in re.split(r"[(),\s]\s*", m.group(2)) if w.strip()})
        else:
            for m in re.finditer(r"\buse\s+([^;]+);", s):
                names.update(dict.fromkeys(re.findall(r"\w+", m.group(1)), ""))
        return names


# ---------------------------------------------------------------- call graph: which functions reach a query

class Reach:
    """Which functions reach a query, kept apart for reads and writes, so a write in a loop does not hide the read beside it."""

    def __init__(self, repo):
        self.repo = repo
        self.defs = collections.defaultdict(list)
        for f in repo.files:
            for fn in repo.fns[f]:
                self.defs[(fam(f), fn.name)].append(fn)
        self.imported = {f: repo.imports(f) for f in repo.files}
        self.seen = {f: set(self.imported[f]) | {fn.name for fn in repo.fns[f]} for f in repo.files}
        self.ways = {"read": {}, "write": {}}
        callers, first = collections.defaultdict(list), []
        for f in repo.files:
            s, q = repo.src[f], QUERY[fam(f)]
            hits = [(m.start(), "write" if is_write(s, m.start()) else "read") for m in q.finditer(s)]
            calls = [(m.start(), m.group(1)) for m in CALL.finditer(s) if self.known(f, m.group(1))]
            for fn in repo.fns[f]:
                for how in ("read", "write"):
                    hit = next((h for h, k in hits if k == how and fn.a <= h < fn.b), None)
                    if hit is not None:
                        self.ways[how][id(fn)] = [f"{f}:{repo.line(f, hit)}"]
                        first.append((fn, how))
                for i, name in calls:
                    if fn.a < i < fn.b and name != fn.name:
                        for target in self.resolve(f, name):
                            callers[id(target)].append((fn, target))
        queue = collections.deque(first)
        while queue:
            fn, how = queue.popleft()
            why = self.ways[how]
            for caller, target in callers[id(fn)]:
                if id(caller) not in why and len(why[id(target)]) < 6:
                    why[id(caller)] = [target.name] + why[id(target)]
                    queue.append((caller, how))
        self.why = {**self.ways["write"], **self.ways["read"]}

    def known(self, f, name):
        return name not in COMMON or name in self.seen[f]

    def resolve(self, f, name):
        found = self.defs.get((fam(f), name), [])
        local = [d for d in found if d.file == f]
        if local:
            return local
        if len(found) > 1 and self.imported[f].get(name):
            tail = self.imported[f][name]
            found = [d for d in found if re.search(rf"(^|/){re.escape(tail)}(\.\w+|/index\.\w+|/__init__\.py)$", d.file)] or found
        if name in self.seen[f] or len(found) == 1:
            return found
        return []

    def path(self, f, name, how="read"):
        for d in self.resolve(f, name):
            if id(d) in self.ways[how]:
                return [name] + self.ways[how][id(d)]
        return None


# ---------------------------------------------------------------- code signals

class Found:
    def __init__(self, repo, heat):
        self.repo, self.heat, self.items, self.dup = repo, heat, [], set()

    def add(self, cls, signal, f, line, evidence, count=1, cause=None):
        if (signal, f, line) in self.dup:
            return
        self.dup.add((signal, f, line))
        commits, fixes = self.heat.get(f, (0, 0))
        self.items.append({"class": cls, "signal": signal, "file": f, "line": line, "evidence": evidence, "count": count, "cause": cause,
                           "commits": commits, "fixes": fixes, "one_off": cls != "two-ways" and bool(ONE_OFF.search(f)),
                           "snippet": self.repo.snippet(f, line) if f in self.repo.src else ""})


def is_write(s, i):
    return bool(WRITE.search(s[i:i + 160].split(";")[0]))


FIXED = re.compile(r"\[(?:\s*(?:\d+|['\"][^'\"]*['\"])\s*,?)*\]\s*(?:as const\s*)?\.\w+\($")


def n_plus_one(repo, reach, out):
    for f in repo.files:
        s, q, family = repo.src[f], QUERY[fam(f)], fam(f)
        spans = [(a, b, "iter") for a, b in repo.iters[f]] + [(a, b, "loop") for a, b in repo.loops[f]]
        for a, b, kind in spans:
            if kind == "loop" and CHUNKED.search(re.split(r"\{|:\s*\n", s[a:b])[0]) and s[a:a + 1] not in "[({":
                continue
            text, before = s[a:b], s[max(0, a - 160):a]
            stmt = before[max(before.rfind(";"), before.rfind("{"), 0):]
            parallel = bool(re.search(r"Promise\.all|\$transaction\(|join_all|gather\(|TaskGroup", stmt) or re.match(r"[^;]{0,80}buffer(?:ed|_unordered)", s[b:b + 100]))
            component = None
            if kind == "iter":
                cb = re.search(r"\.(map|forEach|flatMap|reduce|for_each|then)\(|^\w+\(", text)
                body = a + (cb.end() if cb else 0)
                if cb and FIXED.search(text[:cb.end()]):
                    continue
                component = next((m for m in re.finditer(r"<([A-Z]\w+)", text) if any(
                    id(d) in reach.why and re.search(r"\basync\b", repo.src[d.file][d.a:d.a + 120]) for d in reach.resolve(f, m.group(1)))), None)
                kept = re.search(r"\b(\w+)\s*=\s*$", stmt)
                if kept and re.search(rf"Promise\.\w+\(\s*{kept.group(1)}\b", s[b:b + 1500]):
                    parallel = True
                if not component and not parallel and "async" not in text and "await" not in stmt and not re.match(r"p[A-Z]|\w+Limit", text):
                    continue
            elif family == "py":
                body, end = next(((x, y) for x, y in repo.bodies[f] if a < x and y <= b), (a, b))
                if text[:1] in "[({":
                    end = a + min((m.start() for m in re.finditer(r"\s(?:async\s+)?for\s", text)), default=b - a)
                b = end
            else:
                body = balanced(s, s.find("(", a)) if family == "js" else s.find("{", a) + 1
                later = re.search(r"\.(?:push|spawn)\(", s[body:b]) and re.search(r"Promise\.all|join_all|FuturesUnordered|JoinSet", s[max(0, a - 300):a] + s[b:b + 400])
                parallel = parallel or bool(later)
                if not later and "await" not in s[body:b] and not re.search(r"\b(query|execute)", s[body:b]):
                    continue
            inner, via = s[body:b], {}
            if component:
                via["read"] = (reach.path(f, component.group(1)), a + component.start())
            for hit in q.finditer(inner):
                via.setdefault("write" if is_write(inner, hit.start()) else "read", (["query in the loop"], body + hit.start()))
            for m in CALL.finditer(inner):
                if not reach.known(f, m.group(1)):
                    continue
                if family == "rs":
                    waits = parallel or inner[balanced(inner, m.end() - 1):].lstrip().startswith(".await")
                else:
                    waits = family == "py" or parallel or bool(re.search(r"await[^;]{0,80}$", inner[max(0, m.start() - 90):m.start()]))
                if kind == "iter" or waits:
                    for how in ("read", "write"):
                        p = reach.path(f, m.group(1), how)
                        if p:
                            via.setdefault(how, (p, body + m.start()))
            if via:
                signal = "query-per-item" + ("-parallel" if parallel else "") + ("" if "read" in via else "-write")
                out.add("n-plus-one", signal, f, repo.line(f, a), "; ".join(f"{how}: {' > '.join(p)} (called at line {repo.line(f, at)})" for how, (p, at) in sorted(via.items()))
                        + ("; a savepoint, a lock order or a result per item excuses only the write: judge the read alone" if len(via) == 2 else ""))
        for m in re.finditer(r"\.offset\(|\boffset\s+(\$|%s|:\w|\?)|\bskip\s*:", s, re.I):
            if m.group(0).lower().startswith("skip"):
                call = s.rfind("findMany(", 0, m.start())
                if call >= 0 and re.search(r"_count\s*:", s[call:balanced(s, call + 8)]):
                    out.add("n-plus-one", "offset-over-computed-columns", f, repo.line(f, m.start()), "_count per row, also on the rows skip passes over")
                continue
            start = max(s.rfind(".select(", 0, m.start()), s.rfind("select ", 0, m.start()), 0)
            if m.start() - start > 6000:
                continue
            chain = s[start:m.start()]
            columns = chain[:balanced(chain, chain.find("("))] if chain.startswith(".select(") else chain.split(" from ")[0]
            if re.search(r"\w\(|sql`|\(select", columns[8:]) or re.match(r"\.select\(\s*\w+\s*\)", columns):
                out.add("n-plus-one", "offset-over-computed-columns", f, repo.line(f, m.start()), "columns computed per row, also on the rows OFFSET skips")
        for m in re.finditer(r"\(await [^;]{0,300}?(?:findMany\(|\.from\()[^;]{0,300}?\)\)\.length|\blen\([^\n]*\.all\(\)\s*\)", s):
            out.add("n-plus-one", "count-in-memory", f, repo.line(f, m.start()), "loads the rows to count them")


def sql_helpers(repo):
    """Functions that return an sql fragment, by what they do to the column they receive."""
    kinds = {"wrap": set(), "exists": set(), "like": set()}
    small = [(f, fn, repo.src[f][fn.a:fn.b]) for f in repo.files if fam(f) == "js" for fn in repo.fns[f] if fn.direct and fn.b - fn.a < 1500]
    for _ in range(3):
        for f, fn, text in small:
            for t in re.findall(r"sql(?:<[^>]*>)?`([^`]*)`", text):
                hole = r"\$\{[^{}]*\}"
                if re.search(WRAP + r"\s*\([^()]*" + hole, t, re.I) or re.search(hole + r"\)*\s*(at time zone|::)", t, re.I):
                    if not re.search(hole + r"\s*" + OPS, t, re.I):
                        kinds["wrap"].add(fn.name)
                if re.search(r"exists\s*\(|\(\s*select\b", t, re.I):
                    kinds["exists"].add(fn.name)
                if re.search(r"\blike\b", t, re.I):
                    kinds["like"].add(fn.name)
            if re.search(r"\bexists\(", text):
                kinds["exists"].add(fn.name)
            called = {m.group(1) for m in CALL.finditer(text)} - {fn.name}
            for k in ("exists", "like"):
                if called & kinds[k] and fn.b - fn.a < 500:
                    kinds[k].add(fn.name)
    return kinds


def hidden_index(repo, out):
    kinds = sql_helpers(repo)
    names = "|".join(map(re.escape, sorted(kinds["wrap"]))) or r"(?!x)x"
    direct = re.compile(rf"\b{CMP}\(\s*(?:{names})\(|\$\{{\s*(?:{names})\([^{{}}]*\)\s*\}}\s*{OPS}", re.I)
    assigned = re.compile(rf"\b(?:const|let)\s+(\w+)\s*=\s*(?:{names})\(")
    raw = re.compile(rf"(?:\b(?:where|and|or|on)\s+|sql(?:<[^>]*>)?`\s*)\(*{WRAP}\s*\([^)]*[\w}}][^)]*\)+(?:::\w+)?\s*{OPS}|[\w}}\"]\)*\s*at time zone [^)\n]{{1,60}}\)?::date\s*{OPS}|[\w}}\")]::(?:date|text)\s*{OPS}", re.I)
    exists = kinds["exists"] | {"exists"}
    helper = lambda text: next((n for n in sorted(kinds["wrap"], key=len, reverse=True) if re.search(rf"\b{re.escape(n)}\(", text)), None)
    for f in repo.files + repo.sql:
        s = repo.src[f]
        for m in direct.finditer(s):
            out.add("indexes", "column-wrapped-in-filter", f, repo.line(f, m.start()), "helper wraps the column: " + m.group(0)[:80], cause=helper(m.group(0)))
        for m in assigned.finditer(s):
            use = re.search(rf"\b{CMP}\(\s*{m.group(1)}\b|\$\{{\s*{m.group(1)}\s*\}}\s*{OPS}", s[m.end():m.end() + 6000])
            if use:
                out.add("indexes", "column-wrapped-in-filter", f, repo.line(f, m.end() + use.start()), f"{m.group(1)} is a wrapped column (line {repo.line(f, m.start())})", cause=helper(m.group(0)))
        for m in raw.finditer(s):
            if fam(f) == "rs" and re.match(r"\w::", m.group(0)):
                continue
            out.add("indexes", "column-wrapped-in-filter", f, repo.line(f, m.start()), m.group(0)[:100])
        if fam(f) == "py":
            for m in re.finditer(rf"\bfunc\.{WRAP}\([^()]*\w\.\w+[^()]*\)\s*(?:[=!<>]=|<|>|\.(?:in_|like|between)\()|\b\w+__(?:date|month|day|week|week_day|hour|iexact)(?:__\w+)?=", s):
                out.add("indexes", "column-wrapped-in-filter", f, repo.line(f, m.start()), m.group(0)[:100])
            for m in re.finditer(r"\bor_\(", s):
                body = s[m.end():balanced(s, m.end() - 1)]
                if re.search(r"\bexists\(|\.(?:any|has)\(", body):
                    out.add("indexes", "or-with-subquery", f, repo.line(f, m.start()), "or_ joins a column filter with a subquery")
        for m in re.finditer(r"\bOR\s*:\s*\[", s):
            if re.search(r"\b(?:some|none|every)\s*:", s[m.end():balanced(s, m.end() - 1, "[", "]")]):
                out.add("indexes", "or-with-subquery", f, repo.line(f, m.start()), "OR joins a column filter with a relation filter")
        for m in re.finditer(r"\bi?like\s*\(?\s*f?[\"'`]?%|\bi?like\([^,()]+,\s*[\"'`]%|\b\w+__i?contains=|\bcontains\s*:\s*\w+[^{}]*\bmode\s*:", s, re.I):
            out.add("indexes", "leading-wildcard", f, repo.line(f, m.start()), m.group(0)[:80])
        if fam(f) == "js":
            for m in re.finditer(r"(?<![\w$.])or\(", s):
                body = s[m.end():balanced(s, m.end() - 1) - 1]
                called = set(re.findall(r"(?<![\w$.])([A-Za-z_$][\w$]*)\(", body))
                others = called - exists - {"and", "or", "sql"}
                many = sum(1 for c in re.findall(r"(?<![\w$.])([A-Za-z_$][\w$]*)\(", body) if c in exists) > 1
                if called & exists and (others or many or "sql`" in body):
                    out.add("indexes", "or-with-subquery", f, repo.line(f, m.start()), "OR joins a column filter with a subquery on another table: " + ", ".join(sorted(called & exists)))
        for m in re.finditer(r"\bor\s+exists\s*\(", s, re.I):
            out.add("indexes", "or-with-subquery", f, repo.line(f, m.start()), "or exists (...)")


CACHE = re.compile(r"['\"]use cache(?:: \w+)?['\"]|\bunstable_cache\(|@(?:functools\.)?(?:lru_cache|cache|cached)\b|\bcache_page\(|\bmoka::|\bredis\.(?:set|hset)\(")
BOUNDED = re.compile(r"cacheTag|cacheLife|tags\s*:|revalidate\s*:|cache_clear|time_to_live|time_to_idle|ttl|expire|maxAge|\b[EP]X\b|\bex=", re.I)
TAG = re.compile(r"(?:cacheTag\(|\btags\s*:\s*\[)\s*([^)\]]*)")
CLEAR = re.compile(r"(?:revalidateTag|updateTag)\(\s*([^)]*)")


def tag_keys(text):
    """Literal tags, up to the first ${...}, so `ficha-${id}` in one file matches `ficha-${cliente.id}` in another."""
    return {t[1:].split("${")[0] for t in re.findall(r"[\"'`][^\"'`]+", text)}


def cache(repo, reach, out):
    everything = "\n".join(repo.src[f] for f in repo.files if fam(f) == "js")
    cleared = set().union(*(tag_keys(m.group(1)) for m in CLEAR.finditer(everything)), set())
    by_variable = bool(re.search(r"(?:revalidateTag|updateTag)\(\s*[A-Za-z_$]", everything))
    for f in repo.files:
        s = repo.src[f]
        reaches = lambda a, b: QUERY[fam(f)].search(s, a, b) or any(
            reach.known(f, m.group(1)) and (reach.path(f, m.group(1)) or reach.path(f, m.group(1), "write")) for m in CALL.finditer(s, a, b))
        for m in CACHE.finditer(s):
            if m.group(0).endswith("("):
                end = balanced(s, m.end() - 1)
            else:
                end = next((fn.b for fn in sorted(repo.fns[f], key=lambda fn: fn.a) if fn.b > m.start()), len(s))
            text = s[m.start():end + (400 if "moka" in m.group(0) else 0)]
            if m.group(0)[0] == "@" and not reaches(m.end(), end):
                continue
            if not BOUNDED.search(text):
                out.add("cache", "cache-without-invalidation", f, repo.line(f, m.start()), m.group(0)[:60])
            if m.group(0).startswith("unstable_cache"):
                inner = re.match(r"unstable_cache\(\s*(?:async\s*)?\(\s*\)\s*=>(.*?),\s*\[([^\]]*)\]", text, re.S)
                outer = next((fn for fn in repo.fns[f] if fn.a < m.start() < fn.b), None)
                if inner and outer:
                    head = s[outer.a:m.start()]
                    names = re.findall(r"\b\w+\b", (re.search(r"\(([^)]*)\)", head) or [None, ""])[1])
                    lost = [n for n in names if re.search(rf"\b{n}\b", inner.group(1)) and not re.search(rf"\b{n}\b", inner.group(2))]
                    if lost:
                        out.add("cache", "cache-key-misses-input", f, repo.line(f, m.start()), f"{', '.join(lost)} is read inside and is not in the key")
        for m in TAG.finditer(s):
            orphan = tag_keys(m.group(1)) - cleared
            if orphan and not by_variable:
                out.add("cache", "tag-nobody-invalidates", f, repo.line(f, m.start()), ", ".join(sorted(orphan)))
        for m in re.finditer(r"^(?:export\s+)?const\s+(\w+)\s*=\s*new (?:Map|WeakMap)\b|^(?:pub\s+)?static\s+(\w+)\s*:[^=;]*(?:OnceCell|OnceLock|LazyLock|Lazy)<", s, re.M):
            name = m.group(1) or m.group(2)
            use = re.search(rf"\b{name}\s*\.\s*(?:set|get_or_init|get_or_try_init)\(", s)
            if use and reaches(use.start(), balanced(s, use.end() - 1)) and not re.search(rf"\b{name}\.(?:clear|delete)\(", s):
                out.add("cache", "cache-without-invalidation", f, repo.line(f, m.start()), f"{name} lives as long as the process and nothing clears it")
        if fam(f) == "js" and re.search(r"import\s*\{[^}]*\bcache\b[^}]*\}\s*from\s*['\"]react['\"]", s):
            for m in re.finditer(r"const\s+(\w+)\s*=\s*cache\(", s):
                call = re.search(rf"(?<![\w$.]){m.group(1)}\(\s*[{{\[]", everything)
                if call:
                    out.add("cache", "request-memo-never-hits", f, repo.line(f, m.start()), f"{m.group(1)} is called with a new object, and React cache compares arguments by identity")


EAGER = re.compile(r"select_related|prefetch_related|selectinload|joinedload|subqueryload|contains_eager|immediateload|lazy=[\"'](joined|selectin|subquery|raise)")
BLOCKING = {
    "py": re.compile(r"\btime\.sleep\(|\brequests\.(get|post|put|patch|delete|request)\(|\burllib\.request\.|\bsubprocess\.(run|call|check_output|check_call)\("),
    "rs": re.compile(r"\bstd::thread::sleep\(|\bstd::fs::|\breqwest::blocking|(?<![\w:])fs::(read|write|read_to_string|read_dir|File)\b|\.wait\(\)|Command::new\([^;]*\.(output|status)\(\)(?!\s*\.await)"),
}
AWAITED = {
    "js": re.compile(r"^[ \t]*(?:const|let|var)\s+(\w+|\{[^}=]*\}|\[[^\]=]*\])\s*(?::[^=\n]+)?=\s*await\s+([^\n]+?);?[ \t]*$", re.M),
    "py": re.compile(r"^[ \t]*(\w+(?:\s*,\s*\w+)*)\s*(?::[^=\n]+)?=\s*await\s+([^\n]+?)[ \t]*$", re.M),
    "rs": re.compile(r"^[ \t]*let\s+(?:mut\s+)?(\w+|\([^)=]*\))\s*(?::[^=\n]+)?=\s*([^\n;]+?)\.await(?:\?|\.unwrap\(\)|\.expect\([^)]*\))?;[ \t]*$", re.M),
}


SERIAL = re.compile(r"^[^(]*$|\b(tx|trx|transaction|conn|connection|lock|page|browser)\b|^\s*(cookies|headers|draftMode)\(|^\s*[\w.]*(exigir|require|auth|assert|ensure|guard|session|current_?user|permission|autoriz|login)", re.I)


def serial(rhs):
    return bool(SERIAL.search(rhs)) or rhs.count("(") != rhs.count(")") or rhs.count("{") != rhs.count("}")


def is_async(repo, fn):
    return bool(re.match(r"(?:pub(?:\([^)]*\))?\s+)?(?:export\s+)?(?:default\s+)?async\b|[^\n{]{0,200}=\s*async\b", repo.src[fn.file][fn.a:fn.a + 260]))


def lazy_loads(repo, out):
    """Python ORMs load a relation on first access: one query per item when it happens in a loop."""
    rels = set()
    for f in repo.files:
        if fam(f) == "py":
            rels |= set(re.findall(r"^\s*(\w+)\s*(?::[^=\n]*)?=\s*(?:models\.)?(?:ForeignKey|OneToOneField|ManyToManyField|relationship)\(", repo.src[f], re.M))
    names = "|".join(map(re.escape, sorted(rels))) or r"(?!x)x"
    for f in repo.files:
        if fam(f) != "py":
            continue
        s = repo.src[f]
        for a, b in repo.loops[f]:
            var = re.search(r"\bfor\s+(\w+)\s+in\b", s[a:b])
            if not var:
                continue
            m = re.search(rf"\b{var.group(1)}\.(?:({names})\b(?!\s*=)(?!_id)|\w+_set\b)", s[a:b])
            fn = next((x for x in sorted(repo.fns[f], key=lambda x: x.a - x.b) if x.a <= a < x.b), None)
            scope = s[fn.a:fn.b] if fn else s[a:b]
            if m and not EAGER.search(scope):
                out.add("n-plus-one", "lazy-load-in-loop", f, repo.line(f, a), f"{m.group(0)} loads on access, and nothing in this function loads it ahead")


def async_misuse(repo, out):
    for f in repo.files:
        s, k = repo.src[f], fam(f)
        inner = sorted(repo.fns[f], key=lambda x: x.b - x.a)
        for fn in repo.fns[f]:
            if not is_async(repo, fn):
                continue
            text = s[fn.a:fn.b]
            if k in BLOCKING:
                for m in BLOCKING[k].finditer(text):
                    owner = next(x for x in inner if x.a <= fn.a + m.start() < x.b)
                    if owner is fn and not re.search(r"spawn_blocking|block_in_place|to_thread|run_in_executor|run_in_threadpool", text[max(0, m.start() - 200):m.start()]):
                        out.add("async", "blocking-call-in-async", f, repo.line(f, fn.a + m.start()), m.group(0)[:50] + " holds the executor thread, so every other task waits")
            run, bound = [], set()
            for m in list(AWAITED[k].finditer(text)) + [None]:
                gap = text[run[-1].end():m.start()] if run and m else ""
                if m and (not run or not gap.strip()) and not serial(m.group(2)) \
                        and not set(re.findall(r"\w+", m.group(2))) & bound:
                    run.append(m)
                    bound |= set(re.findall(r"\w+", m.group(1)))
                    continue
                if len(run) >= 2:
                    out.add("async", "awaits-in-series", f, repo.line(f, fn.a + run[0].start()), f"{len(run)} awaits in a row, and none uses the result of another", len(run))
                run, bound = ([m], set(re.findall(r"\w+", m.group(1)))) if m and not serial(m.group(2)) else ([], set())


def filtered_in_memory(repo, out):
    for f in repo.files:
        s = repo.src[f]
        for m in re.finditer(r"\blen\(\s*[\w.]+\.objects\.[^()]*\([^()]*\)\s*\)|\bfetch_all\([^;]*\.await[^;]*;\s*(?:let\s+\w+\s*=\s*)?(\w+)\.(?:into_iter|iter)\(\)\s*\.(?:filter|find|take)\(|\.fetch_all\([^;]*\.await\??\s*\.len\(\)|\bawait\s+[^;]{0,300}?\.(?:findMany\([^;]*\)|from\([^;]*\))\s*\)\s*\.(?:filter|find|length|slice)\b", s):
            out.add("n-plus-one", "rows-reduced-in-memory", f, repo.line(f, m.start()), "every row comes over the wire, then the code counts, filters or slices them")


def images(repo, out):
    for f in repo.markup:
        s, first = repo.src[f], True
        for m in re.finditer(r"<(img|Image)\b", s):
            end = s.find("/>", m.start())
            tag = s[m.start():end if 0 < end - m.start() < 1500 else m.start() + 400]
            if m.group(1) == "Image" and not re.search(r"next/image|astro:assets|expo-image", s):
                continue
            where, line = s[max(0, m.start() - 400):m.start()], repo.line(f, m.start())
            if re.search(r"\bwidth=[{\"']*1\b", tag):  # a tracking pixel
                continue
            in_list = bool(re.search(r"\.map\(|\{#each|v-for", where))
            imported = m.group(1) == "Image" and "next/image" in s and not re.search(r"\bwidth=", tag)
            hero = bool(re.search(r"hero|banner|header|cover|capa|topo", f, re.I)) or bool(re.search(r"hero|banner", where, re.I))
            lazy = re.search(r"loading=[{\"']*lazy", tag) or (m.group(1) == "Image" and not re.search(r"\b(priority|preload|loading)\b", tag))
            if first and hero and lazy:
                out.add("images", "lazy-in-first-screen", f, line, "first image of a header or hero is lazy")
            if m.group(1) == "img" and not lazy and not re.search(r"loading=(?![{\"']*eager)|fetchpriority|\{\.\.\.", tag, re.I) and (in_list or not (first and hero)):
                out.add("images", "eager-in-list" if in_list else "eager-image", f, line, "loads with the page")
            if not re.search(r"(?s)\bwidth\b.*\bheight\b|\bheight\b.*\bwidth\b|(?<!-)\bfill\b|aspect-|size-|\{\.\.\.|(?<![\w-])(?:w-\d|h-[\d\[(])", tag):
                out.add("images", "image-without-size", f, line, "the import gives the dimensions, and w-full or w-auto inside a parent that shrinks loses them: compare the box with the image held back" if imported else "no width and height, so the page shifts when it loads")
            if m.group(1) == "Image" and "next/image" in s and not re.search(r"\bsizes=|\{\.\.\.", tag):
                if re.search(r"(?<!-)\bfill\b", tag):
                    out.add("images", "fill-without-sizes", f, line, "the browser assumes 100vw and downloads a larger file")
                elif not re.search(r"\bwidth=", tag):
                    out.add("images", "import-without-sizes", f, line, "with no sizes and no width, the file served has the full width of the imported image: compare it with the width on screen")
            first = False


def optimistic(repo, reach, out):
    handled = r"onError|catch\s*[({]|\.catch\(|\.erro\b|\.error\b|rollback|falh|revert|desfaz|if\s*\(\s*!|\.ok\b|toast\."
    server = {f for f in repo.files if re.match(r"\s*['\"]use server['\"]", repo.src[f])}
    for f in repo.files:
        if fam(f) != "js":
            continue
        s = repo.src[f]
        for m in re.finditer(r"\buseOptimistic\(|\bonMutate\b", s):
            fn = max((x for x in repo.fns[f] if x.a <= m.start() < x.b), key=lambda x: x.b - x.a, default=None)
            around = s[fn.a:fn.b] if fn else s[max(0, m.start() - 200):m.start() + 5000]
            hook = m.group(0) == "useOptimistic("
            if not re.search(handled, around):
                out.add("optimistic-ui", "optimistic-without-rollback", f, repo.line(f, m.start()), "the value comes back by itself, and nothing tells the person" if hook else "no onError that restores the previous value")
            if hook and not re.search(r"startTransition|useTransition|useActionState|\baction=|formAction", s):
                out.add("optimistic-ui", "optimistic-outside-transition", f, repo.line(f, m.start()), "the setter runs outside a transition or action, so React drops the value at once")
            if not hook and "cancelQueries" not in around:
                out.add("optimistic-ui", "optimistic-race", f, repo.line(f, m.start()), "onMutate without cancelQueries: a refetch in flight overwrites the optimistic value")
            verb = re.search(r"await\s+(\w+)\(|mutationFn[^\n]{0,80}", around)
            if verb and IRREVERSIBLE.search(verb.group(0)):
                out.add("optimistic-ui", "optimistic-on-irreversible", f, repo.line(f, m.start()), verb.group(0)[:80])
        for m in re.finditer(r"rollbackOnError\s*:\s*false", s):
            out.add("optimistic-ui", "optimistic-without-rollback", f, repo.line(f, m.start()), m.group(0))
        if not re.search(r"^\s*['\"]use client['\"]", s):
            continue
        calls = {n for n in reach.imported[f] if any(d.file in server for d in reach.resolve(f, n))}
        remote = re.compile(r"(?<![\w$.])(?:" + "|".join(map(re.escape, sorted(calls) + ["fetch"])) + r")\(|\b(?:axios|api|client|trpc)\.[\w.]+\(")
        for fn in sorted(repo.fns[f], key=lambda x: x.b - x.a):
            text = s[fn.a:fn.b]
            setter = re.search(r"(?<![\w$.])set(?!Loading|Pending|Open|Error|Erro|Submitting|Saving|Salvando|Carregando|Is[A-Z]\w*ing|Timeout|Interval)[A-Z]\w*\(", text)
            call = remote.search(text, setter.end(), setter.end() + 400) if setter else None
            if call and re.search(r"\n\s*\n", text[setter.end():call.start()]):
                call = None
            if call and not re.search(handled, text) and "useOptimistic" not in s:
                out.add("optimistic-ui", "optimistic-without-rollback", f, repo.line(f, fn.a + setter.start()), f"{setter.group(0)}...) runs before {call.group(0)}...) answers, and no error branch puts the old value back")
                break


def duplicates(repo, out):
    names = collections.Counter()
    for f in repo.all:
        base = os.path.basename(f)
        if SKIP.search(f) or base not in ("package.json", "Cargo.toml", "pyproject.toml", "requirements.txt"):
            continue
        text = open(os.path.join(repo.root, f), encoding="utf-8", errors="replace").read()
        for group, libs in OVERLAP.items():
            hit = [l for l in libs.split() if re.search(rf"(^|[\"'\s])({re.escape(l)})([\"'\s=<>~\[]|$)", text, re.M)]
            for l in hit:
                names[(group, l)] += 1
    for group in OVERLAP:
        libs = [l for (g, l) in names if g == group]
        if len(libs) > 1:
            uses = {l: sum(1 for f in repo.files if re.search(rf"(from\s+['\"]{re.escape(l)}|import\s+{re.escape(l)}|\b{re.escape(l.replace('-', '_'))}::)", repo.src[f])) for l in libs}
            if sum(1 for n in uses.values() if n) > 1:
                rare = min((l for l in uses if uses[l]), key=uses.get)
                f = next(f for f in repo.files if re.search(rf"(from\s+['\"]{re.escape(rare)}|import\s+{re.escape(rare)}|\b{re.escape(rare.replace('-', '_'))}::)", repo.src[f]))
                out.add("two-ways", "overlapping-libraries", f, 1, f"{group}: " + ", ".join(f"{l} in {n} files" for l, n in uses.items()), min(n for n in uses.values() if n))
    by_name, by_body = collections.defaultdict(list), collections.defaultdict(list)
    for f in repo.files:
        nested = sorted((fn.a, fn.b) for fn in repo.fns[f])
        for fn in repo.fns[f]:
            if not fn.direct or fn.name in COMMON or any(a < fn.a and fn.b <= b for a, b in nested):
                continue
            text = repo.src[f][fn.a:fn.b]
            body = re.sub(r"\s+", " ", text[text.find(fn.name) + len(fn.name):])
            if len(body) < 60:
                continue
            by_name[(fam(f), fn.name)].append(fn)
            if len(body) > 160:
                shape = re.sub(r"\b[a-z_$][\w$]*\b(?!\()", "v", body)
                by_body[hashlib.sha1(shape.encode()).hexdigest()].append(fn)
    def words(fn):
        return set(re.findall(r"\w+|[^\w\s]{1,3}", repo.src[fn.file][fn.a:fn.b]))
    shared = collections.defaultdict(list)
    for (_, name), group in by_name.items():
        if len({fn.file for fn in group}) < 2 or re.match(r"[A-Z][a-z]*$|(on|handle)[A-Z]|test_|__", name):
            continue
        bags = [(fn, words(fn)) for fn in group[:12]]
        alike = [fn for fn, w in bags if any(o is not fn and o.file != fn.file and len(w & v) >= 0.6 * len(w | v) for o, v in bags)]
        files = sorted({fn.file for fn in alike})
        if len(files) > 1:
            shared[tuple(files)].append(alike[-1])
    for files, fns in shared.items():
        names = [fn.name for fn in fns]
        out.add("two-ways", "same-name-helper", fns[0].file, repo.line(fns[0].file, fns[0].a),
                f"{', '.join(names[:6])}: near copies in {len(files)} files: " + ", ".join(files[:6]), len(files) * len(names))
    for group in by_body.values():
        files = sorted({fn.file for fn in group})
        if len(files) > 1 and len({fn.name for fn in group}) > 1:
            fn = group[-1]
            out.add("two-ways", "same-body", fn.file, repo.line(fn.file, fn.a), "same shape as " + ", ".join(f"{g.name} ({g.file}:{repo.line(g.file, g.a)})" for g in group[:4] if g is not fn), len(group))
    old = {}
    for f in repo.files:
        raw = repo.raw.get(f, "")
        for m in re.finditer(r"@deprecated\b|#\[deprecated|DeprecationWarning", raw):
            fn = next((d for d in sorted(repo.fns[f], key=lambda d: d.a) if d.a >= m.start()), None)
            if fn:
                old[fn.name] = (f, fn, "deprecated")
        for fn in repo.fns[f]:
            if fn.direct and re.search(r"(legacy|deprecated|(?<![a-z])old(?![a-z])|V1$|_v1$)", fn.name, re.I):
                old.setdefault(fn.name, (f, fn, "legacy by name"))
    for name, (f, fn, why) in old.items():
        users = sum(1 for g in repo.files if g != f and re.search(rf"\b{re.escape(name)}\(", repo.src[g]))
        if users:
            out.add("two-ways", "old-way-still-used", f, repo.line(f, fn.a), f"{name} ({why}) still called in {users} files", users)


def scan_code(repo, heat, two_ways=False):
    out, reach = Found(repo, heat), Reach(repo)
    n_plus_one(repo, reach, out)
    lazy_loads(repo, out)
    async_misuse(repo, out)
    filtered_in_memory(repo, out)
    hidden_index(repo, out)
    cache(repo, reach, out)
    images(repo, out)
    optimistic(repo, reach, out)
    if two_ways:
        duplicates(repo, out)
    return out.items


# ---------------------------------------------------------------- database signals

DB_SQL = """
with ix as (
  select i.indexrelid, i.indrelid, c.relname as index, t.relname as tbl, i.indisunique as uniq, i.indisprimary as pk,
         i.indpred is not null as partial, pg_get_expr(i.indpred, i.indrelid) as pred, i.indexprs is not null as expr, am.amname as am, i.indisvalid as valid, c.relkind = 'I' or c.relispartition as part,
         i.indnatts > i.indnkeyatts as includes, i.indclass::oid[] as ops, i.indcollation::oid[] as colls, i.indoption::int2[] as opts,
         regexp_replace(pg_get_indexdef(i.indexrelid), '^CREATE (UNIQUE )?INDEX .* ON ', '') as body,
         (select t2.typtype = 'e' or t2.typname = 'bool' from pg_attribute a2 join pg_type t2 on t2.oid = a2.atttypid where a2.attrelid = i.indrelid and a2.attnum = i.indkey[0]) as few_by_type,
         array(select a.attname from unnest(i.indkey::int2[]) with ordinality k(n, o) left join pg_attribute a
               on a.attrelid = i.indrelid and a.attnum = k.n where k.o <= i.indnkeyatts order by k.o)::text[] as cols,
         pg_relation_size(i.indexrelid) as bytes, coalesce(s.idx_scan, 0) as scans, t.reltuples::bigint as rows,
         exists(select 1 from pg_constraint k where k.conindid = i.indexrelid) as backs_constraint
  from pg_index i join pg_class c on c.oid = i.indexrelid join pg_class t on t.oid = i.indrelid
  join pg_namespace n on n.oid = t.relnamespace join pg_am am on am.oid = c.relam
  left join pg_stat_user_indexes s on s.indexrelid = i.indexrelid
  where n.nspname not in ('pg_catalog', 'information_schema') and n.nspname !~ '^pg_' {schema}),
fk as (
  select k.conname, t.relname as tbl, r.relname as ref, k.confdeltype as del, t.reltuples::bigint as rows, k.conrelid,
         array(select a.attname from unnest(k.conkey) with ordinality u(n, o) join pg_attribute a on a.attrelid = k.conrelid and a.attnum = u.n order by o)::text[] as cols
  from pg_constraint k join pg_class t on t.oid = k.conrelid join pg_class r on r.oid = k.confrelid
  join pg_namespace n on n.oid = t.relnamespace where k.contype = 'f' {schema})
select json_build_object(
  'covered', (select coalesce(json_agg(json_build_object('index', a.index, 'table', a.tbl, 'cols', a.cols, 'by', b.by, 'bytes', a.bytes, 'rows', a.rows)), '[]')
     from ix a cross join lateral (select b.index || ' (' || array_to_string(b.cols, ', ') || ')' as by from ix b where b.indrelid = a.indrelid and b.indexrelid <> a.indexrelid
       and b.valid and b.am = 'btree' and (a.body = b.body or (not a.partial and not a.expr and not a.includes and not b.partial and not b.expr and b.cols[1:cardinality(a.cols)] = a.cols
         and b.ops[0:cardinality(a.cols) - 1] = a.ops[0:cardinality(a.cols) - 1] and b.colls[0:cardinality(a.cols) - 1] = a.colls[0:cardinality(a.cols) - 1]
         and (cardinality(a.cols) = 1 or b.opts[0:cardinality(a.cols) - 1] = a.opts[0:cardinality(a.cols) - 1])))
       and (not a.uniq or (b.uniq and cardinality(b.cols) = cardinality(a.cols) and (a.body !~ 'NULLS NOT DISTINCT' or b.body ~ 'NULLS NOT DISTINCT')))
       and (cardinality(b.cols) > cardinality(a.cols) or (b.uniq and not a.uniq) or b.pk or b.backs_constraint or a.index > b.index) order by cardinality(b.cols) limit 1) b
     where a.valid and not a.part and a.am = 'btree' and not a.backs_constraint),
  'invalid', (select coalesce(json_agg(json_build_object('index', index, 'table', tbl, 'rows', rows)), '[]') from ix where not valid and not part),
  'fk', (select coalesce(json_agg(json_build_object('fk', conname, 'table', tbl, 'ref', ref, 'cols', cols, 'on_delete', del, 'rows', rows,
       'later', (select index || ' (' || array_to_string(ix.cols, ', ') || ')' from ix where ix.valid and ix.am = 'btree' and not ix.partial and ix.indrelid = fk.conrelid and fk.cols[1] = any(ix.cols) limit 1))), '[]') from fk
     where not exists (select 1 from ix where ix.valid and ix.indrelid = fk.conrelid and ix.cols[1] = any(fk.cols)
       and (not ix.partial or ix.pred ~* '^\\(?"?\\w+"? IS NOT NULL\\)?$'))),
  'plain', (select coalesce(json_agg(json_build_object('index', index, 'table', tbl, 'cols', cols, 'bytes', bytes, 'rows', rows, 'scans', scans, 'few', few_by_type,
      'distinct', (select n_distinct from pg_stats p where p.tablename = tbl and p.attname = cols[1] limit 1),
      'top', (select most_common_freqs[1] from pg_stats p where p.tablename = tbl and p.attname = cols[1] limit 1),
      'fk', exists(select 1 from fk where fk.conrelid = ix.indrelid and fk.cols[1] = ix.cols[1]))), '[]')
     from ix where valid and not part and not uniq and not partial and not expr and not backs_constraint and am = 'btree'),
  'expression', (select coalesce(json_agg(pg_get_indexdef(indexrelid)), '[]') from ix where expr),
  'leading', (select coalesce(json_agg(distinct jsonb_build_array(tbl, cols[1])), '[]') from ix where valid and cols[1] is not null),
  'size', pg_size_pretty(pg_database_size(current_database())),
  'version', current_setting('server_version_num')::int,
  'columns', (select coalesce(json_agg(json_build_object('table', t.relname, 'col', p.attname, 'rows', t.reltuples::bigint, 'distinct', p.n_distinct)), '[]')
     from pg_stats p join pg_class t on t.relname = p.tablename join pg_namespace n on n.oid = t.relnamespace and n.nspname = p.schemaname
     where t.relkind = 'r' and t.reltuples >= 1000 {schema}),
  'scans_total', (select coalesce(sum(scans), 0) from ix))
"""


def siblings(s, i):
    """The arguments of the call around s[i]: the filters that always come together with this one."""
    depth, j = 0, i - 1
    while j >= max(0, i - 3000):
        if s[j] == ")":
            depth += 1
        elif s[j] == "(":
            depth -= 1
            if depth < 0:
                return s[j:balanced(s, j)]
        elif s[j] == ";" and depth == 0:
            break
        j -= 1
    return ""


def column_readers(repo):
    """How many times the code filters, joins or sorts by each (table, column). Drizzle names come from the schema files."""
    props, tables = {}, {}
    for f in repo.files:
        s = repo.src[f]
        for m in re.finditer(r"const\s+(\w+)\s*=\s*(?:\w+\.)?(?:pg|mysql|sqlite)?[tT]able\(\s*['\"](\w+)['\"]", s):
            tables[m.group(1)] = m.group(2)
            body = s[m.start():balanced(s, s.find("(", m.end(1)))]
            for c in re.finditer(r"(\w+)\s*:\s*\w+\(\s*(?:['\"]([\w ]+)['\"])?", body):
                props[(m.group(1), c.group(1))] = c.group(2) or re.sub(r"([A-Z])", r"_\1", c.group(1)).lower()
    reads, plain, sites, equals = collections.Counter(), collections.Counter(), collections.defaultdict(list), collections.defaultdict(list)
    beside, loose = collections.defaultdict(dict), collections.defaultdict(list)
    pred = re.compile(r"\b(?:eq|ne|gt|gte|lt|lte|inArray|notInArray|isNull|isNotNull|like|ilike|between|asc|desc|orderBy|groupBy|on|exists|\w*[cC]ontem\w*|\w*[sS]earch\w*)\(|sql(?:<[^>]*>)?`")
    for f in repo.files:
        s = repo.src[f]
        if re.search(r"\b(?:pg|mysql|sqlite)Table\(", s):
            continue
        alias = {m.group(1): m.group(2) for m in re.finditer(r"(\w+)\s*=\s*alias\(\s*(\w+)", s)}
        for m in pred.finditer(s):
            template = m.group(0).endswith("`")
            end = s.find("`", m.end()) if template else balanced(s, m.end() - 1)
            if template:
                for t, c in re.findall(r"\$\{(\w+)\.(\w+)\}\s*(?:=|in\b)", s[m.end():end]) + re.findall(r"=\s*\$\{(\w+)\.(\w+)\}", s[m.end():end]):
                    t = alias.get(t, t)
                    if (t, c) in props:
                        equals[(tables[t], props[(t, c)])].append(f"{f}:{repo.line(f, m.start())}")
            for t, c in re.findall(r"\b(\w+)\.(\w+)\b", s[m.end():end]):
                t = alias.get(t, t)
                if (t, c) in props:
                    key = (tables[t], props[(t, c)])
                    reads[key] += 1
                    site = f"{f}:{repo.line(f, m.start())}"
                    if site not in sites[key]:
                        sites[key].append(site)
                    if re.match(r"(eq|inArray)\(", m.group(0)):
                        if site not in equals[key]:
                            equals[key].append(site)
                        near = [(alias.get(a, a), b) for a, b in re.findall(r"\b(?:eq|inArray)\(\s*(\w+)\.(\w+)", siblings(s, m.start()))]
                        beside[key][site] = {props[(a, b)] for a, b in near if (a, b) in props and a == t} - {key[1]}
        if not tables:
            for m in re.finditer(r"\b(?:where|and|or|on|order by|group by)\b[^;\"']{0,400}", s, re.I):
                plain.update(set(re.findall(r"\b[a-z]\w+\b", m.group(0))))
    # the same name in raw SQL or in an ORM filter this function does not resolve: a reader it cannot rule out
    where = re.compile(r"\b(?:where|order by|group by|on)\b[^;`\"']{0,400}|\b(?:where|orderBy|filter|filter_by|exclude|order_by|get)\b\s*[:(][^;]{0,300}", re.I)
    for f in repo.files + repo.sql:
        if re.search(r"\b(?:pg|mysql|sqlite)Table\(", repo.src[f]):
            continue
        for m in where.finditer(repo.src[f]):
            for w in set(re.findall(r"\b[a-z]\w+\b", m.group(0))):
                loose[w].append(f"{f}:{repo.line(f, m.start())}")
    names = collections.defaultdict(set)
    for (t, c), col in props.items():
        names[(tables[t], col)].add(c)
    return reads, plain, sites, equals, bool(tables), beside, loose, names


def deletes(repo, tables):
    """Table -> places that delete its rows, in the ORMs and the SQL this script knows."""
    found = collections.defaultdict(list)
    for f in repo.files + repo.sql:
        s = repo.src[f]
        for m in re.finditer(r"\.delete\(\s*(\w+)|\bdelete\s+from\s+[\"']?(\w+)|\.(\w+)\.delete(?:Many)?\(", s, re.I):
            name = next(filter(None, m.groups()))
            for t in tables & {name, re.sub(r"([A-Z])", r"_\1", name).lower()}:
                found[t].append(f"{f}:{repo.line(f, m.start())}")
    return found


def connection():
    """Environment for psql, so the password never shows in the process list, and the place it leads to."""
    try:
        url = urllib.parse.urlsplit(os.environ.get("DATABASE_URL") or die("DATABASE_URL is not set; the db command needs a local database with the schema applied"))
        url.port
    except ValueError:
        die("DATABASE_URL is not a valid URL; percent-encode the password")
    given = {k: v[-1] for k, v in urllib.parse.parse_qs(url.query).items()}
    un = lambda v: urllib.parse.unquote(v or "")
    parts = {"PGHOST": given.get("host") or un(url.hostname), "PGHOSTADDR": given.get("hostaddr"), "PGSERVICE": given.get("service"),
             "PGPORT": given.get("port") or str(url.port or ""), "PGUSER": given.get("user") or un(url.username),
             "PGPASSWORD": given.get("password") or un(url.password), "PGDATABASE": given.get("dbname") or un(url.path[1:]), "PGSSLMODE": given.get("sslmode")}
    env = {**os.environ, **{k: v for k, v in parts.items() if v}, "PGOPTIONS": "-c default_transaction_read_only=on -c statement_timeout=30000"}
    away = [h for k in ("PGHOST", "PGHOSTADDR", "PGSERVICE") for h in env.get(k, "").split(",") if h not in ("localhost", "127.0.0.1", "::1", "") and not h.startswith("/")]
    if away and os.environ.get("STAMP_OUT_REMOTE_DB") != "1":
        die(f"the database host is {away[0]}, not this machine. Reading it needs the user's request; then set STAMP_OUT_REMOTE_DB=1")
    return env, f"database {env.get('PGDATABASE', '')} on {env.get('PGHOST') or 'the local socket'}"


def scan_db(repo, schema):
    env, where = connection()
    clause = f"and n.nspname = '{schema}'" if re.fullmatch(r"\w+", schema or "") else ""
    data = json.loads(run(["psql", "-XqAt", "-c", DB_SQL.format(schema=clause)], env=env))
    reads, plain, sites, equals, drizzle, beside, loose, names = column_readers(repo)
    items = []

    def add(signal, table, name, evidence, rows):
        items.append({"class": "indexes", "signal": signal, "file": f"db:{table}", "line": 0, "name": name, "evidence": evidence,
                      "count": 1, "rows": rows, "commits": 0, "fixes": 0, "one_off": False, "snippet": ""})
    leading = {tuple(x) for x in data["leading"]}
    leading_of = collections.defaultdict(set)
    for t, c in leading:
        leading_of[t].add(c)
    for x in data["columns"]:
        key = (x["table"], x["col"])
        share = 1 / x["distinct"] if x["distinct"] > 0 else -1 / (x["distinct"] * x["rows"]) if x["distinct"] else 1
        if equals[key] and key not in leading and share < 0.05:
            places = list(dict.fromkeys(equals[key]))
            add("filter-without-index", x["table"], x["col"], f"compared by equality in {len(places)} places, and no index starts with it; {x['rows']} rows, {100 * share:.2g}% per value; {', '.join(places[:5])}", x["rows"])
    covered = set()
    killed = deletes(repo, {x["ref"] for x in data["fk"]})
    for x in data["invalid"]:
        covered.add(x["index"])
        add("invalid-index", x["table"], x["index"], "left by a failed CREATE INDEX CONCURRENTLY: it is written and never read", x["rows"])
    for x in data["covered"]:
        covered.add(x["index"])
        add("index-covered-by-another", x["table"], x["index"], f"({', '.join(c or 'expression' for c in x['cols'])}) is served by {x['by']}; {x['bytes'] // 1024} kB", x["rows"])
    for x in data["fk"]:
        rule = {"a": "no action", "r": "restrict", "c": "cascade", "n": "set null", "d": "set default"}[x["on_delete"]]
        add("fk-without-index", x["table"], x["fk"], f"({', '.join(x['cols'])}) references {x['ref']}, on delete {rule}; {x['rows']} rows"
            + (f"; {x['later']} has it in a later column" + (", which 18+ can skip-scan when the first column has few values: measure it" if data["version"] >= 180000 else "") if x["later"] else "")
            + (f"; the parent is deleted at {', '.join(killed[x['ref']][:3])}" if killed[x["ref"]] else "; no delete of the parent found in the code"), x["rows"])
    for x in data["plain"]:
        if x["index"] in covered or x["fk"]:
            continue
        col = x["cols"][0]
        n = reads[(x["table"], col)] if drizzle else plain[col]
        used = f"; {x['scans']} scans" if data["scans_total"] > 10000 else ""
        spread = f"{x['distinct']:g} distinct, most common {100 * (x['top'] or 0):.0f}% of rows" if x["distinct"] is not None else "no statistics"
        key = (x["table"], col)
        few = x["few"] or x["distinct"] is not None and 0 < x["distinct"] <= 5 and (x["top"] or 0) > 0.5
        better = leading_of[x["table"]] - {col} - {p["cols"][0] for p in data["plain"] if p["table"] == x["table"] and p["few"]}
        guarded = beside[key] and len(beside[key]) == len(sites[key]) and all(cols & better for cols in beside[key].values())
        if n == 0:
            seen = list(dict.fromkeys(p for w in {col} | names[key] for p in loose[w]))
            add("index-no-query-reads", x["table"], x["index"], f"({', '.join(x['cols'])}): no filter, join or sort on {col} in the code; {spread}{used}"
                + (f"; the bare name appears in {len(seen)} filters, such as {', '.join(seen[:4])}: rule them out" if seen else ""), x["rows"])
        elif len(x["cols"]) == 1 and guarded:
            add("index-beside-a-better-one", x["table"], x["index"], f"({col}): every filter on it also compares a column that has its own index; {spread}{used}; {', '.join(sites[key][:4])}", x["rows"])
        elif len(x["cols"]) == 1 and few:
            add("index-low-selectivity", x["table"], x["index"], f"({col}): {n} uses in the code{', boolean or enum' if x['few'] else ''}; {spread}{used}; {', '.join(sites[key][:4])}", x["rows"])
        elif n <= 3:
            add("index-weakly-read", x["table"], x["index"], f"({', '.join(x['cols'])}): check that one of these can use it: {', '.join(sites[key][:4]) or str(n) + ' mentions in SQL'}; {spread}{used}", x["rows"])
    print(f"{where}, {data['size']}, Postgres {data['version'] // 10000}")
    return items, data


# ---------------------------------------------------------------- git and commands

def heat(root, since):
    text = run(["git", "log", f"--since={since}", "--no-merges", "--name-only", "--format=%x01%s"], cwd=root)
    commits, fixes = collections.Counter(), collections.Counter()
    for block in text.split("\x01")[1:]:
        subject, _, names = block.partition("\n")
        fix = bool(re.match(r"\s*(fix|hotfix|bugfix|revert|corrige)\b", subject, re.I)) or bool(re.search(r"\b(fix(es|ed)?|bug)\b", subject, re.I))
        for f in filter(None, names.split("\n")):
            commits[f] += 1
            fixes[f] += fix
    return {f: (n, fixes[f]) for f, n in commits.items()}


def order(items):
    # copies rank by how many there are; everything else by how often the file changes and breaks
    return sorted(items, key=lambda i: (i["one_off"], -i["count"] if i["class"] == "two-ways" else 0,
                                        -(i["commits"] * (1 + i["fixes"])), -i.get("rows", 0), i["file"], i["line"]))


def own_line(i):
    m = re.search(rf"(?m)^{i['line']}: (.*)$", i["snippet"])
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""


def store(out, kind, items, head):
    """A candidate that did not change keeps its id, so its verdict survives a new scan."""
    os.makedirs(out, exist_ok=True)
    old, times = {}, collections.Counter()

    def same(i, seen):
        # the line and what follows it: two loops with the same header are told apart by their bodies
        body = re.sub(r"(?m)^\d+: ", "", i["snippet"].partition(f"\n{i['line']}: ")[2])[:200]
        key = (i["signal"], i["file"], i.get("name"), own_line(i), body)
        seen[key] += 1
        return (*key, seen[key])
    for i in sorted(lines(out, kind), key=lambda i: i["line"]):
        old[same(i, times)] = i["id"]
    last = max((int(x[1:]) for x in old.values()), default=0)
    again, seen = {}, collections.Counter()
    for i in sorted(items, key=lambda i: i["line"]):
        again[id(i)] = old.get(same(i, seen))
    for i in order(items):
        i["id"], i["head"] = again[id(i)], head
        if not i["id"]:
            last += 1
            i["id"] = f"{kind[0]}{last}"
    path, live = os.path.join(out, f"{kind}.jsonl"), {i["id"] for i in items}
    kept = [r for r in lines(out, "ledger") if r["id"][0] != kind[0] or r["id"] in live]
    gone = {r["id"] for r in lines(out, "ledger")} - {r["id"] for r in kept}
    if gone:
        print(f"no longer in the code, verdicts dropped: {', '.join(sorted(gone))}")
    for target, rows in ((path, order(items)), (os.path.join(out, "ledger.jsonl"), kept)):
        with open(target, "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    return path


def lines(out, name):
    path = os.path.join(out, f"{name}.jsonl")
    return [json.loads(l) for l in open(path, encoding="utf-8")] if os.path.exists(path) else []


def place(i):
    return f"{i['file']}:{i['line']}" if i["line"] else f"{i['file']} {i.get('name', '')}"


def summary(items, path, per=3):
    groups = collections.defaultdict(list)
    for i in order(items):
        groups[(i["class"], i["signal"])].append(i)
    for (cls, signal), g in sorted(groups.items()):
        off = sum(i["one_off"] for i in g)
        print(f"{cls}/{signal}: {len(g)}" + (f" ({off} in one-off scripts)" if off else ""))
        for i in g[:per]:
            print(f"  {i['id']} {place(i)}  {i['evidence'][:150]}")
    print(f"\n{len(items)} candidates in {path}. A candidate is a place to look, not a finding.")


def stack_of(repo):
    deps = "\n".join(open(os.path.join(repo.root, f), encoding="utf-8", errors="replace").read() for f in repo.all
                     if re.search(r"(^|/)(package\.json|pyproject\.toml|requirements[\w-]*\.txt|Cargo\.toml)$", f) and not SKIP.search(f))
    kinds = {fam(f) for f in repo.files}
    stack = [("postgres", repo.sql or re.search(r"\b(drizzle-orm|prisma|postgres|pg|kysely|sqlx|diesel|psycopg\d?|asyncpg|sqlalchemy|django)\b", deps, re.I)),
             ("typescript", "js" in kinds), ("next", re.search(r'"next"\s*:', deps)), ("web-ui", repo.markup), ("python", "py" in kinds), ("rust", "rs" in kinds)]
    return [name for name, hit in stack if hit]


def status(repo, out):
    """What the choice of a playbook needs, without opening a new ledger."""
    print("stack: " + (", ".join(stack_of(repo)) or "none this script knows"))
    pages = sum(bool(re.search(r"(^|/)page\.[jt]sx?$|(^|/)pages/.*\.([jt]sx|astro|vue)$|(^|/)routes/.*\.(svelte|[jt]sx)$|\.html$", f)) for f in repo.markup)
    print(f"pages: {pages}, places that query: {sum(len(QUERY[fam(f)].findall(repo.src[f])) for f in repo.files if not ONE_OFF.search(f))}")
    path = os.path.join(out, "report.md")
    if not os.path.exists(path):
        return print("last report: none")
    head = next((i["head"] for i in lines(out, "code") + lines(out, "db")), "")
    since = run(["git", "rev-list", "--count", f"{head}..HEAD"], cwd=repo.root, check=False).strip() if head else ""
    count = collections.Counter(r[2] for r in ledger(out).values() if r[2])
    print(f"last report: {path}, {datetime.date.fromtimestamp(os.path.getmtime(path))}, {since or 'unknown'} commits ago; " + ", ".join(f"{count[s]} {s}" for s in STATES if count[s]))


def inventory(repo):
    print("read: " + (", ".join(f"references/{name}.md" for name in stack_of(repo)) or "no reference fits this stack"))
    quiet = collections.defaultdict(list)
    for f in repo.files:
        for m in re.finditer(r"(?:disable|ignore|allow|noqa)[^\n]*?\b(no-await-in-loop|no-img-element|exhaustive-deps|await_holding_lock|large_futures|ASYNC\d+)", repo.raw[f]):
            quiet[m.group(1)].append(f"{f}:{repo.line(f, m.start())}")
    for rule, at in quiet.items():
        print(f"suppressed {rule} ({len(at)}): " + ", ".join(at[:6]) + (" ..." if len(at) > 6 else ""))
    want = [("agent rules", r"(^|/)(CLAUDE|AGENTS|CONTRIBUTING)\.md$|\.cursor/rules/"),
            ("lint and types", r"(^|/)(\.?(oxlint|eslint|biome|ruff|clippy|golangci|semgrep|stylelint|sgconfig)[\w.-]*|tsconfig[\w.]*json|\.dependency-cruiser\.\w+|mypy\.ini)$"),
            ("custom rules", r"(^|/)(lint|eslint-rules|rules)/[^/]+\.(ts|js|mjs|cjs|ya?ml|py)$"),
            ("ratchets and baselines", r"(^|/)[^/]*(baseline|ratchet|catraca|[-_.]base|allowlist|suppressions|todo)[^/]*\.(json|ya?ml|toml|txt|ts|js|py)$"),
            ("checks", r"(^|/)(scripts|tools|ci)/([^/]+/)?(check|verify|guard|lint|checar|guardas|porteiro)[^/]*$"),
            ("ci and hooks", r"^\.github/workflows/|(^|/)(lefthook\.ya?ml|\.pre-commit-config\.yaml|\.husky/[^/]+|\.gitlab-ci\.yml)$"),
            ("decisions", r"(^|/)(adr|decisions)/[^/]+\.md$")]
    for title, pattern in want:
        hits = [f for f in repo.all if re.search(pattern, f) and not re.search(r"(^|/)(node_modules|vendor|\.agents|\.claude/skills)/", f)]
        if hits:
            print(f"{title} ({len(hits)}): " + ", ".join(hits[:14]) + (" ..." if len(hits) > 14 else ""))
    count = collections.Counter(os.path.splitext(f)[1] for f in repo.files + repo.sql)
    print("scanned files: " + (", ".join(f"{n} {e}" for e, n in count.most_common()) or "none in a language this script parses"))
    rest = collections.Counter(os.path.splitext(f)[1] for f in repo.all if os.path.splitext(f)[1] in (".go", ".java", ".kt", ".rb", ".php", ".cs", ".swift", ".ex", ".cpp", ".c", ".qml"))
    if rest:
        print("not parsed, search by hand: " + ", ".join(f"{n} {e}" for e, n in rest.most_common()))


def known(items):
    """Signal -> the lines that carry it, so ten removed and ten added do not read as nothing happened."""
    seen = collections.defaultdict(collections.Counter)
    for i in items:
        seen[i["signal"]][own_line(i) or i["evidence"]] += 1
    return seen


def spread(root, since, exclude, now):
    rev = run(["git", "rev-list", "-1", f"--before={since}", "HEAD"], cwd=root).strip()
    if not rev:
        rev = run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=root).split()[-1]
    with tempfile.TemporaryDirectory() as tmp:
        tar = subprocess.Popen(["git", "archive", rev], cwd=root, stdout=subprocess.PIPE)
        subprocess.run(["tar", "-x", "-C", tmp], stdin=tar.stdout, check=True)
        tar.wait()
        files = [os.path.relpath(os.path.join(d, f), tmp) for d, _, fs in os.walk(tmp) for f in fs]
        before = Repo(tmp, exclude, files)
        then, size = known(scan_code(before, {})), len(before.files)
    count = known(now)
    return rev[:9], size, {s: [sum(c.values()) for c in (then[s], count[s], count[s] - then[s], then[s] - count[s])] for s in sorted(set(then) | set(count))}


FACTS = {"index-covered-by-another", "invalid-index", "fk-without-index"}
STATES = ("proved", "owner", "dropped", "unproven", "fixed")


def candidates(out):
    """Id -> candidate, and id -> the ids that share its cause: one verdict covers them."""
    items = lines(out, "code") + lines(out, "db")
    if len({i["head"] for i in items}) > 1:
        die("code and db were scanned at different commits; run both again")
    causes = collections.defaultdict(list)
    for i in order(items):
        causes[(i["signal"], i.get("cause") or i["id"])].append(i["id"])
    return {i["id"]: i for i in items}, {x: group for group in causes.values() for x in group}


def batch(out, size, agents, only, path, one_off):
    by_id, together = candidates(out)
    if not by_id:
        die("no candidates yet; run code or db first, with the same --out")
    items = [i for i in order(by_id.values()) if (not only or i["signal"] in only or i["class"] in only) and re.search(path, i["file"])]
    if not items:
        die("no candidate fits --only and --path; what you found by hand goes straight to judge, as x1")
    facts = [i["id"] for i in items if i["signal"] in FACTS]
    skipped = [] if one_off else [i for i in items if i["one_off"]]
    queues, seen = collections.defaultdict(collections.deque), set()
    for i in items:
        if i["signal"] not in FACTS and (one_off or not i["one_off"]) and i["id"] not in seen:
            group = [x for x in together[i["id"]] if one_off or not by_id[x]["one_off"]]
            seen.update(group)
            queues[i["signal"]].append(group)
    # database candidates are one line each, so they all go, in place of one code batch
    packs = [["db", [g for s in list(queues) if by_id[queues[s][0][0]]["file"].startswith("db:") for g in queues.pop(s)]]]
    room, chosen = size * max(1, agents - bool(packs[0][1])), collections.defaultdict(list)
    while room > 0 and any(queues.values()):
        for q in queues.values():
            if q and room > 0:
                g = q.popleft()
                chosen[by_id[g[0]]["class"]].append(g)
                room -= 1
    for cls in chosen:
        g = sorted(chosen[cls], key=lambda g: by_id[g[0]]["signal"])
        packs += [[cls, g[n:n + size]] for n in range(0, len(g), size)]
    merged = []
    for cls, g in sorted((p for p in packs if p[1]), key=lambda p: -len(p[1])):
        fits = [m for m in merged if len(m) + len(g) <= size]
        if fits:
            fits[-1].extend(g)
        elif len(merged) < agents:
            merged.append(list(g))
        else:
            for one in g:
                min(merged, key=len).append(one)
    for old in os.listdir(out):
        if old.startswith("batch-"):
            os.remove(os.path.join(out, old))
    with open(os.path.join(out, "batches.json"), "w", encoding="utf-8") as fh:
        json.dump([{g[0]: g for g in groups} for groups in merged], fh)
    for n, groups in enumerate(merged, 1):
        path = os.path.join(out, f"batch-{n}.md")
        with open(path, "w", encoding="utf-8") as fh:
            for g in groups:
                i = by_id[g[0]]
                fh.write(f"## {i['id']} {i['class']}/{i['signal']}\n{place(i)} (commits {i['commits']}, fixes {i['fixes']}{', one-off script' if i['one_off'] else ''})\n{i['evidence']}\n")
                if len(g) > 1:
                    fh.write(f"same cause, {i['cause']}: " + ", ".join(f"{x} {place(by_id[x])}" for x in g[1:]) + "\n")
                if i["snippet"]:
                    fh.write(f"```\n{i['snippet']}\n```\n")
                fh.write("\n")
        print(f"{path}  {len(groups)} causes, {sum(map(len, groups))} places  {', '.join(sorted({by_id[g[0]]['class'] for g in groups}))}")
    if facts:
        print(f"catalog facts, no judge needed, close them in the proof step: {', '.join(facts)}")
    left = {s: sum(map(len, q)) for s, q in queues.items() if q}
    if left:
        print(f"not judged, over the cap of {agents} agents x {size}: " + ", ".join(f"{n} {s}" for s, n in sorted(left.items())))
    if skipped:
        print(f"not judged, one-off scripts: {len(skipped)}. Add --one-off to include them.")


def ledger(out):
    """Id -> [verdict, reason, state, note]. The last line about an id wins."""
    book = {}
    for r in lines(out, "ledger"):
        row = book.setdefault(r["id"], ["", "", "", ""])
        row[2 * ("state" in r):] = [r["state"], r["note"]] if "state" in r else [r["verdict"], r["note"], "", ""]
    return book


def record(out, rows):
    # one write call, because the judges run at the same time
    with open(os.path.join(out, "ledger.jsonl"), "a", encoding="utf-8") as fh:
        fh.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def batches(out):
    """One dict per batch: the id in the heading -> the ids that heading speaks for."""
    path = os.path.join(out, "batches.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def judge(out, text, number):
    by_id, together = candidates(out)
    said = {m.group(1): (m.group(2), m.group(3).strip()) for m in re.finditer(r"^\W*([cdx]\d+)\W*\|\W*(finding|recheck|exception|wrong)\b\W*\|([^\n]*)", text, re.M)}
    unread = [l for l in text.splitlines() if re.match(r"\W*[cdx]\d+\b", l) and re.search(r"[cdx]\d+", l)[0] not in said]
    if unread:
        die("nothing recorded, write one id per line as id | verdict | reason: " + "; ".join(l[:60] for l in unread))
    unknown = [x for x in said if x[0] != "x" and x not in by_id]
    if unknown or not said:
        die(f"no such candidate: {', '.join(unknown)}" if unknown else "no verdict read; write one per line: id | verdict | reason")
    packs, book = batches(out), ledger(out)
    if number is not None and not 0 < number <= len(packs):
        die(f"there is no batch {number}")
    mine = {x for g in packs[number - 1].values() for x in g} if number else set(by_id)
    other = [x for x in said if x[0] != "x" and x not in mine]
    if other:
        die(f"nothing recorded, not in batch {number}: {', '.join(other)}")
    settled = {x for x, r in book.items() if r[2]}
    late = [x for x, (v, _) in said.items() if x in settled and v in ("exception", "wrong")]
    if late:
        die(f"nothing recorded, already settled with a measurement: {', '.join(late)}; change it with close")
    heads = {h: g for p in packs for h, g in p.items()} or {g[0]: g for g in together.values()}
    # a place with a verdict of its own, or a measurement, keeps it when the heading speaks
    own = set(said) | settled | {r["id"] for r in lines(out, "ledger") if r.get("own")}
    record(out, [{"id": x, "verdict": v, "note": why, "own": x == lead} for lead, (v, why) in said.items() for x in heads.get(lead, [lead]) if x == lead or x not in own])
    print(f"{len(said)} verdicts recorded")
    missing = mine - set(ledger(out)) if number else ()
    if missing:
        die("still without a verdict: " + ", ".join(sorted(missing)))


def close(out, ids, state, note):
    by_id, _ = candidates(out)
    book, rows = ledger(out), []
    if state not in STATES:
        die(f"{state} is not one of {', '.join(STATES)}")
    if len(note) < 8 or state != "unproven" and not re.search(r"\d", note):
        die("the note needs the number measured or counted in this run" if state != "unproven" else "the note says what is missing")
    for lead in filter(None, ids.split(",")):
        if lead not in book and lead not in by_id:
            die(f"no such candidate: {lead}")
        i = by_id.get(lead, {})
        query = i.get("class") in ("n-plus-one", "indexes") and not re.match(r"index-|invalid-|fk-", i["signal"])
        if state in ("proved", "fixed") and query and "new index" not in note and not re.search(r"\bkeys ([1-9]\d*)/\1\b", note):
            die(f"{lead}: say on how many of all the real keys the old and the new query returned the same rows, as in `keys 5120/5120`, since a sample hides the key that breaks; or `new index` when the query stays as it is")
        rows.append({"id": lead, "state": state, "note": note})
    record(out, rows)
    print(f"{len(rows)} settled as {state}")


def report(out, excused):
    by_id, _ = candidates(out)
    book = ledger(out)
    if excused:
        for x, (verdict, reason, state, _) in sorted(book.items(), key=lambda r: r[1][0]):
            if verdict in ("exception", "wrong") and not state:
                print(f"{x} {verdict} {by_id[x]['signal'] if x in by_id else ''} {place(by_id[x]) if x in by_id else ''} | {reason}")
    for x, i in by_id.items():
        if i["signal"] in FACTS and not book.get(x, [""])[0]:
            book[x] = ["finding", i["evidence"], *book.get(x, ["", "", "", ""])[2:]]
    due = {x: r for x, r in book.items() if r[0] in ("finding", "recheck") or r[2]}
    waiting = [x for x, r in due.items() if not r[2]]
    sent = {x for p in batches(out) for g in p.values() for x in g}
    if sent & set(by_id) - set(book):
        die("in a batch and never judged: " + ", ".join(sorted(sent & set(by_id) - set(book))))
    if waiting:
        die(f"{len(waiting)} of {len(due)} still open, settle them with close: " + ", ".join(waiting))
    rows = collections.defaultdict(list)
    for x, (verdict, reason, state, note) in due.items():
        i = by_id.get(x)
        rows[(STATES.index(state), i["class"] + "/" + i["signal"] if i else "by hand", "recheck" if verdict == "recheck" else "", note)].append(f"{x} {place(i) if i else reason}")
    print("| State | Signal | Places | Evidence |\n|---|---|---|---|")
    for (state, signal, again, note), at in sorted(rows.items()):
        print(f"| {STATES[state]}{' (' + again + ')' if again else ''} | {signal} | {'<br>'.join(at)} | {note} |")
    count = collections.Counter(r[2] or r[0] for r in book.values())
    count["not judged"] = len(set(by_id) - set(book))
    print(f"\n{len(by_id)} candidates from the script, {sum(x not in by_id for x in book)} by hand: " + ", ".join(f"{n} {s}" for s, n in count.most_common() if n))


LITERAL = re.compile(r"/\*.*?\*/|--[^\n]*|\"[^\"]*\"|\$([A-Za-z_]\w*|)\$.*?\$\1\$|\b[eE]'(?:[^'\\]|\\.|'')*'|'(?:[^']|'')*'|\b(?<!\$)\d+(?:\.\d+)?\b", re.S)


def masked(sql):
    """The statement without its values, which are real data. What cannot be read for sure is cut."""
    if re.search(r"/\*(?:(?!\*/).)*/\*", sql, re.S):  # a comment inside a comment
        sql = sql.partition("/*")[0]
    sql = LITERAL.sub(lambda m: m[0] if m[0][0] == '"' else "?", sql)
    return re.sub(r"\s+", " ", re.split(r"'|\$\$", sql)[0])


def live(text, top):
    """auto_explain writes one JSON plan per statement; how often each ran shows N+1 and repeats in any language."""
    runs = collections.defaultdict(list)
    for m in re.finditer(r"duration: ([\d.]+) ms  plan:\s*", text):
        try:
            plan = json.JSONDecoder().raw_decode(re.sub(r"\n\t", "\n", text[m.end():m.end() + 400000]))[0]
        except ValueError:
            continue
        # masked also because an inlined id would make each run look like another statement
        runs[masked(plan["Query Text"])].append((float(m.group(1)), plan))
    if not runs:
        die("no JSON plan in the log; set auto_explain.log_format = json and auto_explain.log_min_duration = 0")

    def nodes(n):
        yield n
        for c in n.get("Plans", []):
            yield from nodes(c)
    for sql, seen in sorted(runs.items(), key=lambda kv: -len(kv[1]) * (1 + sum(t for t, _ in kv[1])))[:top]:
        hidden = any("$1" in p["Query Text"] and "Query Parameters" not in p for _, p in seen)
        same = "?" if hidden else len(seen) - len({(p["Query Text"], p.get("Query Parameters")) for _, p in seen})
        used = {n.get("Index Name") or f"SEQ {n['Relation Name']} drops {n.get('Rows Removed by Filter', '?')}" for n in nodes(seen[-1][1]["Plan"]) if "Index Name" in n or n["Node Type"] == "Seq Scan"}
        print(f"{len(seen):4}x, {same} identical, {sum(t for t, _ in seen):.1f} ms  {sql[:160]}  [{', '.join(sorted(used))}]")
    print(f"{len(runs)} distinct statements. A count that follows the size of the list is N+1; identical runs in one request are a repeated read.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices="status inventory code db live spread batch judge close report".split())
    p.add_argument("args", nargs="*")
    p.add_argument("--root", default=".")
    p.add_argument("--since", default="90.days")
    p.add_argument("--out")
    p.add_argument("--exclude", action="append", default=[])
    p.add_argument("--schema", default="public")
    p.add_argument("--two-ways", action="store_true")
    p.add_argument("--top", type=int, default=25)
    p.add_argument("--size", type=int, default=30)
    p.add_argument("--agents", type=int, default=4)
    p.add_argument("--batch", type=int)
    p.add_argument("--one-off", action="store_true")
    p.add_argument("--exceptions", action="store_true")
    p.add_argument("--only", default="")
    p.add_argument("--path", default="")
    p.add_argument("--save", action="store_true")
    a = p.parse_args()
    if a.command == "live":
        return live(sys.stdin.read(), a.top)
    root = run(["git", "rev-parse", "--show-toplevel"], cwd=a.root).strip()
    cache_home = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    out = a.out or os.path.join(cache_home, "stamp-out", os.path.basename(root) + "-" + hashlib.sha1(root.encode()).hexdigest()[:6])
    if a.command == "batch":
        return batch(out, a.size, a.agents, set(filter(None, a.only.split(","))), a.path, a.one_off)
    if a.command == "judge":
        return judge(out, sys.stdin.read(), a.batch)
    if a.command == "close":
        return close(out, *a.args[:2], " ".join(a.args[2:])) if len(a.args) > 2 else die("close needs the ids, the state and a note")
    if a.command == "report":
        report(out, a.exceptions)
        if a.save:
            text = sys.stdin.read()
            if len(text) < 200:
                die("--save reads the whole written report from stdin")
            with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as fh:
                fh.write(text)
            print(f"saved: {os.path.join(out, 'report.md')}")
        return
    repo, head = Repo(root, a.exclude), run(["git", "rev-parse", "--short", "HEAD"], cwd=root).strip()
    if a.command == "status":
        status(repo, out)
    elif a.command == "inventory":
        for name in os.listdir(out) if os.path.isdir(out) else ():
            if re.match(r"(ledger|code|db)\.jsonl$|report\.md$|batches\.json$|batch-\d+\.md$", name):
                os.replace(os.path.join(out, name), os.path.join(out, "last-" + name))
                print(f"new run: {name} is now last-{name}")
        inventory(repo)
    elif a.command == "code":
        items = scan_code(repo, heat(root, a.since), a.two_ways)
        summary(items, store(out, "code", items, head))
    elif a.command == "db":
        items, data = scan_db(repo, a.schema)
        summary(items, store(out, "db", items, head))
        if data["expression"]:
            print("expression indexes that already serve a wrapped column:\n  " + "\n  ".join(data["expression"]))
        if data["scans_total"] <= 10000:
            print("scan counters are too low to mean anything here: this is a local database, so use the code column, not the counters")
    else:
        rev, size, rows = spread(root, a.since, a.exclude, scan_code(repo, {}))
        print(f"signal counts at {rev} ({size} files) and now ({len(repo.files)} files)")
        for s, (then, now, new, gone) in rows.items():
            print(f"  {s}: {then} -> {now} (+{new} -{gone})")


if __name__ == "__main__":
    main()
