#!/usr/bin/env python3
"""Find candidate bad patterns that spread through a repository. Read-only: prints and writes to --out.

Needs: python 3.9+, git, ast-grep (https://ast-grep.github.io). The db command needs psql and DATABASE_URL.

  scan.py inventory              rules, lints, baselines, CI and stack already in the repo
  scan.py hotspots [--top 25]    files ranked by commits x fix commits
  scan.py code                   structural candidates, one line per signal, details in --out
  scan.py db                     Postgres catalog candidates crossed with the code
  scan.py spread                 count of each code signal now and at --since
  scan.py batch --by class|folder [--size 30] [--agents 4] [--only SIGNAL,...] [--one-off]
                                 share the cap among the signals, hottest first, and write one file per judge

Common: --root DIR (default .), --since 90.days, --out DIR (default: a folder in the system cache),
--exclude REGEX (repeatable).
"""
import argparse, collections, hashlib, json, os, re, shutil, subprocess, sys, tempfile

EXT = {".ts": "ts", ".mts": "ts", ".cts": "ts", ".tsx": "tsx", ".js": "js", ".mjs": "js", ".cjs": "js",
       ".jsx": "js", ".py": "py", ".rs": "rs"}
JS = {"ts", "tsx", "js"}
MARKUP = (".tsx", ".jsx", ".html", ".astro", ".vue", ".svelte")
SKIP = re.compile(r"(^|/)(node_modules|vendor|dist|build|target|\.next|\.agents|\.claude|migrations?|migracoes|__snapshots__"
                  r"|generated|third_party)/|\.(d|gen|generated|min)\.\w+$|(^|/)[^/]*\.config\.\w+$")
TEST = re.compile(r"(^|/)(tests?|testes|__tests__|e2e|evals|fixtures?|examples?|benches)/|\.(test|spec|stories)\.\w+$|(^|/)(test_|conftest)[^/]*\.py$")
ONE_OFF = re.compile(r"(^|/)(scripts?|tools?|seeds?|bin)/|(^|/)(seed|carga|import|backfill)[-_.]")
ENTRY = re.compile(r"(^|/)(page|layout|route|template|loader|index)\.\w+$|(^|/)(pages|routes|views|api|controllers|handlers)/")

QUERY = {
    "js": re.compile(r"(?<!Array)(?<!Buffer)(?<!Object)\.from\(\s*[A-Za-z_$][\w$.]*\s*\)|\.(execute|findMany|findFirst|findUnique"
                     r"|findOne|aggregate|\$count|\$queryRaw|\$executeRaw|queryRaw)\s*[(`<]|\.insert\([^()]*\)\s*\.values\(|\.update\([^()]*\)\s*\.set\("
                     r"|\.delete\([^()]*\)\s*\.where\(|\b(pool|client|db|conn|connection|knex|tx|sql)\.(query|raw|unsafe|all|get|run)\(|\bfetch\("),
    "py": re.compile(r"\.objects\.|\.(execute|executemany|scalars?|fetch_all|fetch_one|fetchrow|fetchval)\(|\bsession\.(query|get)\("
                     r"|\b(requests|httpx|client)\.(get|post|put|patch|delete|request)\("),
    "rs": re.compile(r"\.(fetch_one|fetch_all|fetch_optional|execute|query_row|query_map)(::<[^(]*>)?\(|\.(load|get_result|get_results|first)::<|\breqwest::|\.send\(\)\s*\.await"),
}
WRITE = re.compile(r"\.insert\(|\.update\(|\.delete\([^()]*\)\s*\.where|\binsert into\b|\bupdate \w+ set\b|\.(save|bulk_create|create)\(", re.I)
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
REVERSIBLE = re.compile(r"(toggle|favou?rit|like|pin|star|archive|markas?read|mute|follow|hide|reorder|altern|fix[ae]r|arquiv|marcar|ocult|silenci|segu[ie]r|reorden)", re.I)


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
                                     {"kind": "variable_declarator", "has": {**arrow, "stopBy": "end"}}]})
        add("loop", language, {"any": [{"kind": k} for k in ("for_statement", "for_in_statement", "while_statement", "do_statement")]})
        add("iter", language, {"kind": "call_expression", "has": {"field": "function", "kind": "member_expression",
            "has": {"field": "property", "regex": "^(map|forEach|flatMap|reduce)$"}}})
        add("comment", language, {"kind": "comment"})
    add("fn", "Python", {"kind": "function_definition"})
    add("loop", "Python", {"any": [{"kind": k} for k in ("for_statement", "while_statement", "list_comprehension",
                                                          "generator_expression", "dictionary_comprehension")]})
    add("comment", "Python", {"kind": "comment"})
    add("fn", "Rust", {"kind": "function_item"})
    add("loop", "Rust", {"any": [{"kind": k} for k in ("for_expression", "while_expression", "loop_expression")]})
    add("iter", "Rust", {"kind": "call_expression", "regex": "(?s)\\.(map|for_each)\\(.*async"})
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
        listed = files if files is not None else run(["git", "ls-files"], cwd=root).splitlines()
        self.all = [f for f in listed if os.path.isfile(os.path.join(root, f))]
        keep = [f for f in self.all if not SKIP.search(f) and not TEST.search(f) and not any(e.search(f) for e in extra)]
        self.files = [f for f in keep if lang(f)]
        self.markup = [f for f in keep if f.endswith(MARKUP)]
        self.sql = [f for f in keep if f.endswith(".sql")]
        self.src, self.fns, self.loops, self.iters = {}, collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list)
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
    def __init__(self, repo):
        self.repo = repo
        self.defs = collections.defaultdict(list)
        for f in repo.files:
            for fn in repo.fns[f]:
                self.defs[(fam(f), fn.name)].append(fn)
        self.imported = {f: repo.imports(f) for f in repo.files}
        self.seen = {f: set(self.imported[f]) | {fn.name for fn in repo.fns[f]} for f in repo.files}
        self.why = {}
        callers = collections.defaultdict(list)
        queue = collections.deque()
        for f in repo.files:
            s, q = repo.src[f], QUERY[fam(f)]
            hits = [m.start() for m in q.finditer(s)]
            calls = [(m.start(), m.group(1)) for m in CALL.finditer(s) if self.known(f, m.group(1))]
            for fn in repo.fns[f]:
                hit = next((h for h in hits if fn.a <= h < fn.b), None)
                if hit is not None:
                    self.why[id(fn)] = [f"{f}:{repo.line(f, hit)}"]
                    queue.append(fn)
                for i, name in calls:
                    if fn.a < i < fn.b and name != fn.name:
                        for target in self.resolve(f, name):
                            callers[id(target)].append((fn, target))
        while queue:
            fn = queue.popleft()
            for caller, target in callers[id(fn)]:
                if id(caller) not in self.why and len(self.why[id(target)]) < 6:
                    self.why[id(caller)] = [target.name] + self.why[id(target)]
                    queue.append(caller)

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

    def path(self, f, name):
        for d in self.resolve(f, name):
            if id(d) in self.why:
                return [name] + self.why[id(d)]
        return None


# ---------------------------------------------------------------- code signals

class Found:
    def __init__(self, repo, heat):
        self.repo, self.heat, self.items, self.dup = repo, heat, [], set()

    def add(self, cls, signal, f, line, evidence, count=1):
        if (signal, f, line) in self.dup:
            return
        self.dup.add((signal, f, line))
        commits, fixes = self.heat.get(f, (0, 0))
        self.items.append({"class": cls, "signal": signal, "file": f, "line": line, "evidence": evidence, "count": count,
                           "commits": commits, "fixes": fixes, "one_off": cls != "two-ways" and bool(ONE_OFF.search(f)),
                           "snippet": self.repo.snippet(f, line) if f in self.repo.src else ""})


def n_plus_one(repo, reach, out):
    for f in repo.files:
        s, q = repo.src[f], QUERY[fam(f)]
        spans = [(a, b, "loop") for a, b in repo.loops[f]] + [(a, b, "iter") for a, b in repo.iters[f]]
        for a, b, kind in spans:
            text = s[a:b]
            if kind == "iter":
                stmt = s[max(0, a - 160):a]
                stmt = stmt[max(stmt.rfind(";"), stmt.rfind("{"), 0):]
                if "async" not in text and "await" not in stmt and "Promise.all" not in stmt:
                    continue
                cb = re.search(r"\.(map|forEach|flatMap|reduce|for_each)\(", text)
                body = a + (cb.end() if cb else 0)
            else:
                head = s.find(")", a) if fam(f) == "js" else s.find(":" if fam(f) == "py" else "{", a)
                body = balanced(s, s.find("(", a)) if fam(f) == "js" and s.find("(", a) >= 0 else head + 1
                if fam(f) == "py" and text[:1] in "[({":
                    body = a
                if fam(f) in ("js", "rs") and "await" not in s[body:b] and not re.search(r"\b(query|execute)", s[body:b]):
                    continue
            inner = s[body:b]
            hit = q.search(inner)
            via, at = None, None
            if hit:
                via, at = ["query in the loop"], body + hit.start()
            else:
                for m in CALL.finditer(inner):
                    if not reach.known(f, m.group(1)):
                        continue
                    p = reach.path(f, m.group(1))
                    if fam(f) == "rs":
                        waits = inner[balanced(inner, m.end() - 1):].lstrip().startswith(".await")
                    else:
                        waits = fam(f) == "py" or bool(re.search(r"await[^;]{0,80}$", inner[max(0, m.start() - 90):m.start()]))
                    if p and (kind == "iter" or waits):
                        via, at = p, body + m.start()
                        break
            if via:
                parallel = "Promise.all" in s[max(0, a - 200):a] or "join_all" in s[max(0, a - 200):b]
                signal = "query-per-item-parallel" if parallel else "query-per-item"
                if WRITE.search(inner):
                    signal += "-write"
                out.add("n-plus-one", signal, f, repo.line(f, a), f"{' > '.join(via)} (called at line {repo.line(f, at)})")
        for m in re.finditer(r"\.offset\(|\boffset\s+(\$|%s|:\w|\?)", s, re.I):
            start = max(s.rfind(".select(", 0, m.start()), s.rfind("select ", 0, m.start()), 0)
            if m.start() - start > 6000:
                continue
            chain = s[start:m.start()]
            columns = chain[:balanced(chain, chain.find("("))] if chain.startswith(".select(") else chain.split(" from ")[0]
            if re.search(r"\w\(|sql`|\(select", columns[8:]) or re.match(r"\.select\(\s*\w+\s*\)", columns):
                out.add("n-plus-one", "offset-over-computed-columns", f, repo.line(f, m.start()), "columns computed per row, also on the rows OFFSET skips")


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
    raw = re.compile(rf"\b(?:where|and|or|on|when)\s+\(*{WRAP}\s*\([^)]*[\w}}][^)]*\)+(?:::\w+)?\s*{OPS}|[\w}}\"]\)*\s*at time zone [^)\n]{{1,60}}\)?::date\s*{OPS}|[\w}}\")]::(?:date|text)\s*{OPS}", re.I)
    exists = kinds["exists"] | {"exists"}
    for f in repo.files + repo.sql:
        s = repo.src[f]
        for m in direct.finditer(s):
            out.add("indexes", "column-wrapped-in-filter", f, repo.line(f, m.start()), "helper wraps the column: " + m.group(0)[:80])
        for m in assigned.finditer(s):
            use = re.search(rf"\b{CMP}\(\s*{m.group(1)}\b|\$\{{\s*{m.group(1)}\s*\}}\s*{OPS}", s[m.end():m.end() + 6000])
            if use:
                out.add("indexes", "column-wrapped-in-filter", f, repo.line(f, m.end() + use.start()), f"{m.group(1)} is a wrapped column (line {repo.line(f, m.start())})")
        for m in raw.finditer(s):
            if fam(f) == "rs" and re.match(r"\w::", m.group(0)):
                continue
            out.add("indexes", "column-wrapped-in-filter", f, repo.line(f, m.start()), m.group(0)[:100])
        for m in re.finditer(r"\bi?like\s*\(?\s*'%|\bi?like\([^,()]+,\s*[\"'`]%|\b\w+__i?contains=", s, re.I):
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


CACHE = re.compile(r"['\"]use cache['\"]|\bunstable_cache\(|\bcacheLife\(|\brevalidate\s*[:=]|Cache-Control|@lru_cache|@cache\b|@cached|\bcache_page\("
                   r"|\bnew (?:LRUCache|Map)\([^)]*\)\s*;?\s*//\s*cache|\bmoka::|\bredis\.(?:get|set|setex)\(")
INVALIDATE = re.compile(r"revalidateTag|revalidatePath|updateTag|cacheTag|tags\s*:|cache_clear|invalidate|\.del\(|expire|ttl|maxAge|max-age|no-store|cacheLife|revalidate\s*[:=]\s*\d", re.I)


def cache(repo, reach, out):
    readers = collections.defaultdict(set)
    for f in repo.files:
        s = repo.src[f]
        for m in CACHE.finditer(s):
            if not INVALIDATE.search(s):
                out.add("cache", "cache-without-invalidation", f, repo.line(f, m.start()), m.group(0)[:60])
        for name in {m.group(1) for m in CALL.finditer(s)} - COMMON:
            for d in reach.resolve(f, name):
                if d.file != f and name in reach.imported[f] and id(d) in reach.why and ENTRY.search(f) and not d.file.endswith(("x", ".vue")):
                    readers[id(d)].add(f)
                    readers[("fn", id(d))] = d
    ranked = sorted(((len(v), k) for k, v in readers.items() if isinstance(k, int) and len(v) >= 4), reverse=True)[:15]
    for n, k in ranked:
        d = readers[("fn", k)]
        text = repo.src[d.file][d.a:d.b]
        if not WRITE.search(text) and not re.search(r"\bcache\(|unstable_cache|use cache", text):
            out.add("cache", "same-read-on-many-routes", d.file, repo.line(d.file, d.a), f"{d.name} is read by {n} entry files, e.g. {', '.join(sorted(readers[k])[:3])}", n)


def images(repo, out):
    for f in repo.markup:
        s, first = repo.src[f], True
        for m in re.finditer(r"<(img|Image)\b", s):
            end = s.find("/>", m.start())
            tag = s[m.start():end if 0 < end - m.start() < 1500 else m.start() + 400]
            if m.group(1) == "Image" and not re.search(r"next/image|astro:assets|expo-image", s):
                continue
            where, line = s[max(0, m.start() - 400):m.start()], repo.line(f, m.start())
            in_list = bool(re.search(r"\.map\(|\{#each|v-for", where))
            hero = bool(re.search(r"hero|banner|header|cover|capa|topo", f, re.I)) or bool(re.search(r"hero|banner", where, re.I))
            lazy = re.search(r"loading=[{\"']*lazy", tag) or (m.group(1) == "Image" and not re.search(r"\b(priority|preload|loading)\b", tag))
            if first and hero and lazy:
                out.add("images", "lazy-in-first-screen", f, line, "first image of a header or hero is lazy")
            if m.group(1) == "img" and not lazy and not re.search(r"loading=|fetchpriority|\{\.\.\.", tag, re.I) and (in_list or not (first and hero)):
                out.add("images", "eager-in-list" if in_list else "eager-image", f, line, "no loading attribute")
            if not re.search(r"\bwidth\b|\bfill\b|aspect-|size-|\bw-\d|\{\.\.\.|\bh-\d", tag):
                out.add("images", "image-without-size", f, line, "no width and height, so the page shifts when it loads")
            first = False


def optimistic(repo, reach, out):
    for f in repo.files:
        if fam(f) != "js":
            continue
        s = repo.src[f]
        for m in re.finditer(r"\buseOptimistic\(|\bonMutate\b", s):
            around = s[max(0, m.start() - 200):m.start() + 5000]
            if not re.search(r"onError|catch\s*[({]|\.erro|\.error|rollback|falh|revert|desfaz|if\s*\(!", around):
                out.add("optimistic-ui", "optimistic-without-rollback", f, repo.line(f, m.start()), "no error branch near it")
            verb = re.search(r"await\s+(\w+)\(|mutationFn[^\n]{0,80}", around)
            if verb and IRREVERSIBLE.search(verb.group(0)):
                out.add("optimistic-ui", "optimistic-on-irreversible", f, repo.line(f, m.start()), verb.group(0)[:80])
        if re.search(r"^\s*['\"]use client['\"]", s) and "useOptimistic" not in s and "onMutate" not in s:
            for m in re.finditer(r"await\s+(\w+)\(", s):
                if REVERSIBLE.search(m.group(1)) and re.search(r"router\.refresh\(|useTransition|isPending|setLoading|invalidateQueries", s):
                    out.add("optimistic-ui", "waits-on-reversible-action", f, repo.line(f, m.start()), m.group(1))
                    break


def duplicates(repo, reach, out):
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


def scan_code(repo, heat):
    out, reach = Found(repo, heat), Reach(repo)
    n_plus_one(repo, reach, out)
    hidden_index(repo, out)
    cache(repo, reach, out)
    images(repo, out)
    optimistic(repo, reach, out)
    duplicates(repo, reach, out)
    return out.items


# ---------------------------------------------------------------- database signals

DB_SQL = """
with ix as (
  select i.indexrelid, i.indrelid, c.relname as index, t.relname as tbl, i.indisunique as uniq, i.indisprimary as pk,
         i.indpred is not null as partial, pg_get_expr(i.indpred, i.indrelid) as pred, i.indexprs is not null as expr, am.amname as am,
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
       and b.am = 'btree' and not b.partial and not b.expr and b.cols[1:cardinality(a.cols)] = a.cols
       and (cardinality(b.cols) > cardinality(a.cols) or b.uniq or a.index > b.index) order by cardinality(b.cols) limit 1) b
     where a.am = 'btree' and not a.uniq and not a.partial and not a.expr and not a.backs_constraint),
  'fk', (select coalesce(json_agg(json_build_object('fk', conname, 'table', tbl, 'ref', ref, 'cols', cols, 'on_delete', del, 'rows', rows)), '[]') from fk
     where not exists (select 1 from ix where ix.indrelid = fk.conrelid and ix.cols[1] = any(fk.cols)
       and (not ix.partial or ix.pred ~* '^\\(?"?\\w+"? IS NOT NULL\\)?$'))),
  'plain', (select coalesce(json_agg(json_build_object('index', index, 'table', tbl, 'cols', cols, 'bytes', bytes, 'rows', rows, 'scans', scans,
      'distinct', (select n_distinct from pg_stats p where p.tablename = tbl and p.attname = cols[1] limit 1),
      'top', (select most_common_freqs[1] from pg_stats p where p.tablename = tbl and p.attname = cols[1] limit 1),
      'fk', exists(select 1 from fk where fk.conrelid = ix.indrelid and fk.cols[1] = ix.cols[1]))), '[]')
     from ix where not uniq and not partial and not expr and not backs_constraint and am = 'btree'),
  'expression', (select coalesce(json_agg(pg_get_indexdef(indexrelid)), '[]') from ix where expr),
  'leading', (select coalesce(json_agg(distinct jsonb_build_array(tbl, cols[1])), '[]') from ix where cols[1] is not null),
  'columns', (select coalesce(json_agg(json_build_object('table', t.relname, 'col', p.attname, 'rows', t.reltuples::bigint, 'distinct', p.n_distinct)), '[]')
     from pg_stats p join pg_class t on t.relname = p.tablename join pg_namespace n on n.oid = t.relnamespace and n.nspname = p.schemaname
     where t.relkind = 'r' and t.reltuples >= 1000 {schema}),
  'stats_since', (select stats_reset from pg_stat_database where datname = current_database()),
  'scans_total', (select coalesce(sum(scans), 0) from ix))
"""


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
                    if re.match(r"(eq|inArray)\(", m.group(0)) and site not in equals[key]:
                        equals[key].append(site)
        if not tables:
            for m in re.finditer(r"\b(?:where|and|or|on|order by|group by)\b[^;\"']{0,400}", s, re.I):
                plain.update(set(re.findall(r"\b[a-z]\w+\b", m.group(0))))
    return reads, plain, sites, equals, bool(tables)


def scan_db(repo, schema):
    url = os.environ.get("DATABASE_URL") or die("DATABASE_URL is not set; the db command needs a local database with the schema applied")
    host = re.sub(r"^\w+://(?:[^@/]*@)?([^:/?]*).*", r"\1", url)
    if host not in ("localhost", "127.0.0.1", "[", "::1", "") and not os.environ.get("STAMP_OUT_REMOTE_DB"):
        die(f"the database host is {host}, not this machine. Reading it needs the user's request; then set STAMP_OUT_REMOTE_DB=1")
    env = {**os.environ, "PGOPTIONS": "-c default_transaction_read_only=on -c statement_timeout=30000"}
    clause = f"and n.nspname = '{schema}'" if re.fullmatch(r"\w+", schema or "") else ""
    data = json.loads(run(["psql", url, "-XqAt", "-c", DB_SQL.format(schema=clause)], env=env))
    reads, plain, sites, equals, drizzle = column_readers(repo)
    items = []

    def add(signal, table, name, evidence, rows):
        items.append({"class": "indexes", "signal": signal, "file": f"db:{table}", "line": 0, "name": name, "evidence": evidence,
                      "count": 1, "rows": rows, "commits": 0, "fixes": 0, "one_off": False, "snippet": ""})
    leading = {tuple(x) for x in data["leading"]}
    for x in data["columns"]:
        key = (x["table"], x["col"])
        share = 1 / x["distinct"] if x["distinct"] > 0 else -1 / (x["distinct"] * x["rows"]) if x["distinct"] else 1
        if equals[key] and key not in leading and share < 0.05:
            places = list(dict.fromkeys(equals[key]))
            add("filter-without-index", x["table"], x["col"], f"compared by equality in {len(places)} places, and no index starts with it; {x['rows']} rows, {100 * share:.2g}% per value; {', '.join(places[:5])}", x["rows"])
    covered = set()
    for x in data["covered"]:
        covered.add(x["index"])
        add("index-covered-by-another", x["table"], x["index"], f"({', '.join(x['cols'])}) is a prefix of {x['by']}; {x['bytes'] // 1024} kB", x["rows"])
    for x in data["fk"]:
        rule = {"a": "no action", "r": "restrict", "c": "cascade", "n": "set null", "d": "set default"}[x["on_delete"]]
        add("fk-without-index", x["table"], x["fk"], f"({', '.join(x['cols'])}) references {x['ref']}, on delete {rule}; {x['rows']} rows", x["rows"])
    for x in data["plain"]:
        if x["index"] in covered or x["fk"]:
            continue
        col = x["cols"][0]
        n = reads[(x["table"], col)] if drizzle else plain[col]
        used = f"; {x['scans']} scans" if data["scans_total"] > 10000 else ""
        spread = f"{x['distinct']:g} distinct, most common {100 * (x['top'] or 0):.0f}% of rows" if x["distinct"] is not None else "no statistics"
        if n == 0:
            add("index-no-query-reads", x["table"], x["index"], f"({', '.join(x['cols'])}): no filter, join or sort on {col} in the code; {spread}{used}", x["rows"])
        elif x["distinct"] is not None and 0 < x["distinct"] <= 5 and (x["top"] or 0) > 0.5 and len(x["cols"]) == 1:
            add("index-low-selectivity", x["table"], x["index"], f"({col}): {n} uses in the code; {spread}{used}; {', '.join(sites[(x['table'], col)][:4])}", x["rows"])
        elif n <= 3:
            add("index-weakly-read", x["table"], x["index"], f"({', '.join(x['cols'])}): check that one of these can use it: {', '.join(sites[(x['table'], col)][:4]) or str(n) + ' mentions in SQL'}; {spread}{used}", x["rows"])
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


def store(out, kind, items):
    os.makedirs(out, exist_ok=True)
    for n, i in enumerate(order(items), 1):
        i["id"] = f"{kind[0]}{n}"
    path = os.path.join(out, f"{kind}.jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        for i in order(items):
            fh.write(json.dumps(i, ensure_ascii=False) + "\n")
    return path


def summary(items, path, per=3):
    groups = collections.defaultdict(list)
    for i in order(items):
        groups[(i["class"], i["signal"])].append(i)
    for (cls, signal), g in sorted(groups.items()):
        off = sum(i["one_off"] for i in g)
        print(f"{cls}/{signal}: {len(g)}" + (f" ({off} in one-off scripts)" if off else ""))
        for i in g[:per]:
            where = f"{i['file']}:{i['line']}" if i["line"] else f"{i['file']} {i.get('name', '')}"
            print(f"  {i['id']} {where}  {i['evidence'][:150]}")
    print(f"\n{len(items)} candidates in {path}. A candidate is a place to look, not a finding.")


def inventory(repo):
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
        then, size = collections.Counter(i["signal"] for i in scan_code(before, {})), len(before.files)
    count = collections.Counter(i["signal"] for i in now)
    return rev[:9], size, {s: (then[s], count[s]) for s in sorted(set(then) | set(count))}


def batch(out, by, size, agents, only, one_off):
    items = []
    for kind in ("code", "db"):
        p = os.path.join(out, f"{kind}.jsonl")
        if os.path.exists(p):
            items += [json.loads(l) for l in open(p, encoding="utf-8")]
    if not items:
        die("no candidates yet; run code or db first, with the same --out")
    items = [i for i in items if not only or i["signal"] in only or i["class"] in only]
    skipped = [] if one_off else [i for i in items if i["one_off"]]
    queues = collections.defaultdict(collections.deque)
    for i in order([i for i in items if one_off or not i["one_off"]]):
        queues[i["signal"]].append(i)
    # database candidates are one line each, so they all go, in place of one code batch
    items = [i for i in items if i["file"].startswith("db:")]
    room = size * max(1, agents - bool(items)) + len(items)
    queues = {s: q for s, q in queues.items() if not q[0]["file"].startswith("db:")}
    while len(items) < room and any(queues.values()):
        for q in list(queues.values()):
            if q and len(items) < room:
                items.append(q.popleft())
    left = {s: len(q) for s, q in queues.items() if q}
    key = (lambda i: "db" if i["file"].startswith("db:") else i["class"]) if by == "class" else (lambda i: "/".join(i["file"].split("/")[:3]))
    groups = collections.defaultdict(list)
    for i in items:
        groups[key(i)].append(i)
    packs = []
    for k in sorted(groups, key=lambda k: -len(groups[k])):
        g = sorted(groups[k], key=lambda i: i["signal"]) if by == "class" else groups[k]
        step = len(g) if k == "db" else size
        packs += [[k, g[n:n + step]] for n in range(0, len(g), step)]
    merged = []
    for k, g in sorted(packs, key=lambda p: -len(p[1])):
        fits = [m for m in merged if len(m[1]) + len(g) <= size]
        if fits:
            fits[-1][1].extend(g)
        elif len(merged) < agents:
            merged.append([k, list(g)])
        else:
            for i in g:
                min(merged, key=lambda m: len(m[1]))[1].append(i)
    for old in os.listdir(out):
        if old.startswith("batch-"):
            os.remove(os.path.join(out, old))
    for n, (k, g) in enumerate(merged, 1):
        path = os.path.join(out, f"batch-{n}.md")
        with open(path, "w", encoding="utf-8") as fh:
            for i in g:
                where = f"{i['file']}:{i['line']}" if i["line"] else f"{i['file']} {i.get('name', '')}"
                fh.write(f"## {i['id']} {i['class']}/{i['signal']}\n{where} (commits {i['commits']}, fixes {i['fixes']}{', one-off script' if i['one_off'] else ''})\n{i['evidence']}\n")
                if i["snippet"]:
                    fh.write(f"```\n{i['snippet']}\n```\n")
                fh.write("\n")
        print(f"{path}  {len(g)} candidates  {', '.join(sorted({i['class'] for i in g}))}")
    if left:
        print(f"NOT JUDGED, over the cap of {agents} agents x {size}: " + ", ".join(f"{n} {s}" for s, n in sorted(left.items())) + ". Put this line in the report.")
    if skipped:
        print(f"NOT JUDGED, one-off scripts: {len(skipped)}. Add --one-off to include them.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices="inventory hotspots code db spread batch".split())
    p.add_argument("--root", default=".")
    p.add_argument("--since", default="90.days")
    p.add_argument("--out")
    p.add_argument("--exclude", action="append", default=[])
    p.add_argument("--schema", default="public")
    p.add_argument("--top", type=int, default=25)
    p.add_argument("--by", choices=("class", "folder"), default="class")
    p.add_argument("--size", type=int, default=30)
    p.add_argument("--agents", type=int, default=4)
    p.add_argument("--one-off", action="store_true")
    p.add_argument("--only", default="")
    a = p.parse_args()
    root = run(["git", "rev-parse", "--show-toplevel"], cwd=a.root).strip()
    cache_home = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    out = a.out or os.path.join(cache_home, "stamp-out", os.path.basename(root) + "-" + hashlib.sha1(root.encode()).hexdigest()[:6])
    if a.command == "hotspots":
        ranked = sorted(heat(root, a.since).items(), key=lambda kv: -(kv[1][0] * (1 + kv[1][1])))
        ranked = [(f, h) for f, h in ranked if lang(f) and not SKIP.search(f) and not TEST.search(f) and os.path.exists(os.path.join(root, f))]
        for f, (n, fixes) in ranked[:a.top]:
            print(f"{n:4} commits {fixes:3} fixes  {f}")
        return
    if a.command == "batch":
        batch(out, a.by, a.size, a.agents, set(filter(None, a.only.split(","))), a.one_off)
        return
    repo = Repo(root, a.exclude)
    if a.command == "inventory":
        inventory(repo)
    elif a.command == "code":
        items = scan_code(repo, heat(root, a.since))
        summary(items, store(out, "code", items))
    elif a.command == "db":
        items, data = scan_db(repo, a.schema)
        summary(items, store(out, "db", items))
        if data["expression"]:
            print("expression indexes that already serve a wrapped column:\n  " + "\n  ".join(data["expression"]))
        if data["scans_total"] <= 10000:
            print("scan counters are too low to mean anything here: this is a local database, so use the code column, not the counters")
    else:
        rev, size, rows = spread(root, a.since, a.exclude, scan_code(repo, {}))
        print(f"signal counts at {rev} ({size} files) and now ({len(repo.files)} files)")
        for s, (then, now) in rows.items():
            print(f"  {s}: {then} -> {now}")


if __name__ == "__main__":
    main()
