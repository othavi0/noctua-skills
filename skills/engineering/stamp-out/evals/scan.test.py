#!/usr/bin/env python3
"""Tests scan.py on a throwaway repo with TypeScript, Python and Rust. Needs git and ast-grep.

  python3 skills/engineering/stamp-out/evals/scan.test.py
"""
import json, os, re, subprocess, sys, tempfile, unittest

SCAN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "scan.py")

FILES = {
    "src/db.ts": """
export const lerNome = async (db, id) => { const [r] = await db.select().from(people).where(eq(people.id, id)); return r; };
export const soMonta = (id) => ({ id, label: String(id) });
""",
    "src/loops.ts": """
import { lerNome, soMonta } from "./db";
export async function emSerie(db, ids) {
  for (const id of ids) {
    await lerNome(db, id);
  }
}
export async function emParalelo(db, ids) {
  return await Promise.all(ids.map((id) => lerNome(db, id)));
}
export function semConsulta(ids) {
  return ids.map((id) => soMonta(id));
}
export async function fixas(db) {
  return await Promise.all([lerNome(db, 1), lerNome(db, 2)]);
}
// for (const id of ids) { await lerNome(db, id) }
""",
    "src/filters.ts": """
export const diaSql = (col) => sql`(${col} at time zone 'UTC')::date`;
const temPedido = (c) => sql`exists (select 1 from orders where ${c})`;
export const porDia = (de) => { const dia = diaSql(people.criado); return and(gte(dia, de)); };
export const naTela = () => ({ dia: diaSql(people.criado) });
export const cru = (de) => gte(people.criado, de);
export const busca = (t) => or(eq(people.name, t), temPedido(t));
export const pagina = (db) => db.select({ id: people.id, n: sql`(select count(*) from orders)` }).from(people).limit(10).offset(20);
export const paginaCrua = (db) => db.select({ id: people.id }).from(people).limit(10).offset(20);
""",
    "src/ui/lista.tsx": """
export const Lista = ({ itens }) => itens.map((i) => <img key={i.id} src={i.url} width={10} height={10} />);
export const Boa = ({ itens }) => itens.map((i) => <img key={i.id} src={i.url} width={10} height={10} loading="lazy" />);
""",
    "src/a/fmt.ts": """
export const formatarPreco = (valor) => { const n = Number(valor) / 100; return n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" }); };
/** @deprecated use formatarPreco */
export const precoAntigo = (valor) => { return "R$ " + (Number(valor) / 100).toFixed(2).replace(".", ","); };
""",
    "src/b/fmt.ts": """
import { precoAntigo } from "../a/fmt";
export const formatarPreco = (valor) => { const n = Number(valor) / 100; return n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" }); };
export const rotulo = (v) => precoAntigo(v);
""",
    "app/jobs.py": """
def load(session, pk):
    return session.execute("select 1 where id = %s", pk)

def run_all(session, ids):
    for pk in ids:
        load(session, pk)

def pure(ids):
    for pk in ids:
        print(pk)
""",
    "src/main.rs": """
async fn load(pool: &Pool, id: i64) -> Row { sqlx::query("select 1").bind(id).fetch_one(pool).await.unwrap() }
async fn all(pool: &Pool, ids: Vec<i64>) {
    for id in ids {
        load(pool, id).await;
    }
}
""",
    "src/schema.ts": """
export const events = pgTable("events", { id: integer("id"), personId: integer("person_id"), kind: text("kind") });
""",
    "src/events.ts": """
import { events } from "./schema";
export const daPessoa = (db, id) => db.select().from(events).where(and(eq(events.personId, id), eq(events.kind, "k")));
""",
    "src/lançamento.ts": """
import { lerNome } from "./db";
const politica = { autorizar: async (tx, id) => { const [r] = await tx.select().from(people).where(eq(people.id, id)); return r; } };
const gravar = async (tx, id) => { await tx.insert(events).values({ id }); };
export async function lote(tx, ids) { for (const id of ids) { await politica.autorizar(tx, id); await gravar(tx, id); } }
""",
    "src/stored.ts": """
import { lerNome } from "./db";
export async function guardadas(db, ids) {
  const promessas = ids.map((id) => lerNome(db, id));
  return await Promise.all(promessas);
}
export async function emBlocos(db, ids) {
  for (let i = 0; i < ids.length; i += 500) {
    await db.select().from(people).where(inArray(people.id, ids.slice(i, i + 500)));
  }
}
""",
    "src/tags.ts": """
import { unstable_cache } from "next/cache";
export const comPrazo = unstable_cache(async () => 1, ["a"], { revalidate: 60 });
export const semPrazo = unstable_cache(async () => 1, ["b"]);
""",
    "src/ui/voto.tsx": """
"use client";
export function Cego({ votos, votar }) { const [v, setV] = useOptimistic(votos); return <button onClick={() => startTransition(async () => { setV(v + 1); await votar(); })} />; }
""",
    "src/ui/voto-com-aviso.tsx": """
"use client";
export function Avisa({ votos, votar }) { const [v, setV] = useOptimistic(votos); return <button onClick={() => startTransition(async () => { setV(v + 1); const r = await votar(); if (!r.ok) toast.error("x"); })} />; }
""",
    "src/ui/foto.tsx": """
import Image from "next/image";
export const Solta = () => <Image src="/a.png" fill alt="" />;
export const Medida = () => <Image src="/a.png" fill sizes="25vw" alt="" />;
export const Importada = () => <Image src={foto} alt="" className="h-[22px] object-fill" />;
export const Pixel = () => <img height="1" width="1" alt="" src="https://example.com/p.gif" />;
export const Forcada = ({ itens }) => itens.map((i) => <img key={i.id} src={i.url} width={9} height={9} loading="eager" />);
""",
    "app/models.py": """
class Book(models.Model):
    author = models.ForeignKey(Author, on_delete=models.CASCADE)
""",
    "app/shelf.py": """
def names(books):
    return [book.author.name for book in books]

def loaded():
    return [book.author.name for book in Book.objects.select_related("author")]

def keys(books):
    return [book.author_id for book in books]
""",
    "app/api.py": """
async def slow():
    time.sleep(1)

def fine():
    time.sleep(1)

async def series(client, a, b):
    x = await load_one(a)
    y = await load_two(b)
    return x, y

async def chained(a):
    x = await load_one(a)
    y = await load_two(x)
    return y
""",
    "src/loops.test.ts": "for (const id of ids) { await db.select().from(people); }\n",
    "scripts/seed-people.ts": "export async function seed(db, ids) { for (const id of ids) { await db.insert(people).values({ id }); } }\n",
    "package.json": '{"dependencies": {"zod": "4"}}',
    "CLAUDE.md": "# rules\n",
}


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t.test", "-c", "commit.gpgsign=false", *args], cwd=cwd, check=True, capture_output=True)


class Scan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root, cls.out = os.path.join(cls.tmp.name, "repo"), os.path.join(cls.tmp.name, "out")
        os.makedirs(cls.root)
        git(cls.root, "init", "-q")
        for path, text in FILES.items():
            full = os.path.join(cls.root, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as fh:
                fh.write(text)
        git(cls.root, "add", "-A")
        git(cls.root, "commit", "-qm", "fix: start")
        cls.run_scan("code")
        with open(os.path.join(cls.out, "code.jsonl"), encoding="utf-8") as fh:
            cls.items = [json.loads(l) for l in fh]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @classmethod
    def run_scan(cls, *args, ok=True, env=None, text=None):
        p = subprocess.run([sys.executable, SCAN, *args, "--root", cls.root, "--out", cls.out], capture_output=True, text=True, env=env, input=text)
        if ok and p.returncode:
            raise AssertionError(p.stderr)
        return p

    def at(self, signal):
        return sorted((i["file"], i["line"]) for i in self.items if i["signal"].startswith(signal))

    def test_query_per_item_in_three_languages(self):
        self.assertEqual(self.at("query-per-item"), [
            ("app/jobs.py", 6), ("scripts/seed-people.ts", 1), ("src/lançamento.ts", 5), ("src/loops.ts", 4), ("src/loops.ts", 9), ("src/main.rs", 4), ("src/stored.ts", 4)])

    def test_parallel_and_write_have_their_own_signal(self):
        self.assertEqual(self.at("query-per-item-parallel"), [("src/loops.ts", 9), ("src/stored.ts", 4)])
        self.assertEqual(self.at("query-per-item-write"), [("scripts/seed-people.ts", 1)])

    def test_evidence_shows_the_chain(self):
        item = next(i for i in self.items if i["file"] == "src/loops.ts" and i["line"] == 4)
        self.assertIn("lerNome > src/db.ts:2", item["evidence"])

    def test_a_write_does_not_hide_the_read_beside_it(self):
        item = next(i for i in self.items if i["file"] == "src/lançamento.ts" and i["class"] == "n-plus-one")
        self.assertEqual(item["signal"], "query-per-item")
        self.assertIn("read: autorizar", item["evidence"])
        self.assertIn("write: gravar", item["evidence"])

    def test_db_refuses_a_host_outside_the_authority(self):
        for url, more in (("postgresql:///x?host=db.example.invalid", {}), ("postgresql:///x", {"PGHOST": "db.example.invalid"})):
            env = {**os.environ, "DATABASE_URL": url, **more}
            env.pop("STAMP_OUT_REMOTE_DB", None)
            self.assertIn("not this machine", self.run_scan("db", ok=False, env=env).stderr)

    def test_wrapped_column_only_in_a_filter(self):
        self.assertEqual(self.at("column-wrapped-in-filter"), [("src/filters.ts", 4)])

    def test_or_with_subquery(self):
        self.assertEqual(self.at("or-with-subquery"), [("src/filters.ts", 7)])

    def test_offset_only_with_computed_columns(self):
        self.assertEqual(self.at("offset-over"), [("src/filters.ts", 8)])

    def test_images(self):
        self.assertEqual(self.at("eager-in-list"), [("src/ui/foto.tsx", 7), ("src/ui/lista.tsx", 2)])
        self.assertEqual(self.at("fill-without-sizes"), [("src/ui/foto.tsx", 3)])
        self.assertEqual(self.at("import-without-sizes"), [("src/ui/foto.tsx", 5)])
        self.assertNotIn(("src/ui/foto.tsx", 6), self.at("eager-image"))

    def test_cache_is_read_call_by_call(self):
        self.assertEqual(self.at("cache-without-invalidation"), [("src/tags.ts", 4)])

    def test_optimistic_without_telling_the_person(self):
        self.assertEqual(self.at("optimistic-without-rollback"), [("src/ui/voto.tsx", 3)])

    def test_python_lazy_relation_blocking_call_and_series(self):
        self.assertEqual(self.at("lazy-load-in-loop"), [("app/shelf.py", 3)])
        self.assertEqual(self.at("blocking-call-in-async"), [("app/api.py", 3)])
        self.assertEqual(self.at("awaits-in-series"), [("app/api.py", 9)])

    def test_two_ways_only_when_asked(self):
        self.assertEqual([i for i in self.items if i["class"] == "two-ways"], [])
        with tempfile.TemporaryDirectory() as out:
            subprocess.run([sys.executable, SCAN, "code", "--two-ways", "--root", self.root, "--out", out], check=True, capture_output=True)
            with open(os.path.join(out, "code.jsonl"), encoding="utf-8") as fh:
                found = [(i["signal"], i["file"]) for i in map(json.loads, fh) if i["class"] == "two-ways"]
        self.assertEqual(sorted(s for s, _ in found), ["old-way-still-used", "same-name-helper"])
        self.assertIn(("old-way-still-used", "src/a/fmt.ts"), found)

    def test_batch_reports_what_it_left_out(self):
        out = self.run_scan("batch", "--size", "2", "--agents", "1").stdout
        self.assertIn("not judged, over the cap", out)
        self.assertIn("one-off scripts: 1", out)

    def test_every_candidate_lands_in_one_batch(self):
        self.run_scan("batch", "--one-off")
        text = ""
        for f in sorted(os.listdir(self.out)):
            if f.startswith("batch-"):
                with open(os.path.join(self.out, f), encoding="utf-8") as fh:
                    text += fh.read()
        for i in self.items:
            self.assertEqual(text.count(f"## {i['id']} "), 1, i["id"])

    def test_ledger_closes_only_when_every_finding_is_settled(self):
        self.run_scan("batch", "--one-off", "--agents", "1", "--size", "99")
        first, second, *rest = [i["id"] for i in self.items]
        verdicts = f"{first} | finding | a\n{second} | recheck | b\n"
        self.assertIn(rest[0], self.run_scan("judge", "--batch", "1", ok=False, text=verdicts).stderr)
        self.run_scan("judge", "--batch", "1", text="\n".join(f"{x} | exception | c" for x in rest) + "\nx1 | finding | src/db.ts:2, by hand")
        self.assertIn("3 of 3 still open", self.run_scan("report", ok=False).stderr)
        self.assertIn("needs the number", self.run_scan("close", first, "dropped", "it is fast enough", ok=False).stderr)
        self.run_scan("close", f"{first},x1", "proved", "50 queries for 50 items, keys 50/50")
        self.assertIn(second, self.run_scan("report", ok=False).stderr)
        self.run_scan("close", second, "unproven", "no local data for this table")
        table = self.run_scan("report").stdout
        for x in (first, second, "x1"):
            self.assertIn(x + " ", table)
        self.assertIn("unproven (recheck)", table)
        self.assertIn("exception", self.run_scan("report", "--exceptions").stdout)
        path = os.path.join(self.root, "src/loops.ts")
        with open(path, encoding="utf-8") as fh:
            before = fh.read()
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("// one more line\n" + before)
            self.run_scan("code")
            self.assertEqual(self.run_scan("report").stdout.count(" unproven"), table.count(" unproven"), "a line above does not lose a verdict")
        finally:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(before)
            self.run_scan("code")
        self.assertEqual(self.run_scan("report").stdout, table)

    def test_a_verdict_is_never_lost_in_silence(self):
        with tempfile.TemporaryDirectory() as out:
            def scan(*args, text=None):
                p = subprocess.run([sys.executable, SCAN, *args, "--root", self.root, "--out", out], capture_output=True, text=True, input=text)
                return p.stdout + p.stderr
            row = {"class": "indexes", "signal": "column-wrapped-in-filter", "line": 1, "evidence": "", "snippet": "", "head": "h", "cause": "day",
                   "commits": 0, "fixes": 0, "one_off": False}
            with open(os.path.join(out, "code.jsonl"), "w", encoding="utf-8") as fh:
                fh.writelines(json.dumps({**row, "id": f"c{n}", "file": f"{n}.ts"}) + "\n" for n in (1, 2, 3))
            scan("batch")
            self.assertIn("never judged: c1", scan("report"))
            self.assertIn("nothing recorded", scan("judge", text="c1 | finding | a\nx1 | finding\n"))
            scan("judge", text="c1 | finding | a\nc3 | exception | wrong here\n")
            self.assertIn("2 of 2 still open", scan("report"), "a place with its own verdict does not speak for the cause")
            scan("close", "c2", "dropped", "0.05 ms in this place")
            self.assertIn("still open, settle them with close: c1", scan("report"))
            self.assertIn("a sample hides", scan("close", "c1", "proved", "9 -> 1 pages, keys 5/5120"))
            scan("close", "c1", "proved", "9 -> 1 pages, keys 5120/5120")
            self.assertIn("already settled", scan("judge", text="c1 | wrong | a late judge\n"))
            self.assertIn("| proved |", scan("report"))
            scan("judge", text="c3 | finding | on its own\n")
            scan("judge", text="c1 | finding | again\n")
            self.assertIn("2 of 3 still open, settle them with close: c1, c3", scan("report"), "a new verdict asks for a new proof and leaves c2 and c3 as they were")

    def test_a_rewritten_query_says_how_many_keys_it_compared(self):
        wrapped = next(i["id"] for i in self.items if i["signal"] == "column-wrapped-in-filter")
        self.assertIn("keys 5120/5120", self.run_scan("close", wrapped, "proved", "621 -> 15 pages", ok=False).stderr)

    def test_a_savepoint_does_not_excuse_the_read(self):
        item = next(i for i in self.items if i["file"] == "src/lançamento.ts" and i["class"] == "n-plus-one")
        self.assertIn("judge the read alone", item["evidence"])

    def test_live_counts_runs_and_identical_repeats(self):
        def entry(value):
            plan = {"Query Text": "select * from t where id = $1", "Query Parameters": f"$1 = '{value}'",
                    "Plan": {"Node Type": "Seq Scan", "Relation Name": "t", "Rows Removed by Filter": 9}}
            return "2026 LOG:  duration: 1.5 ms  plan:\n\t" + json.dumps(plan, indent=1).replace("\n", "\n\t") + "\n"
        out = self.run_scan("live", text=entry(1) + entry(1) + entry(2)).stdout
        self.assertIn("3x, 1 identical, 4.5 ms", out)
        self.assertIn("SEQ t drops 9", out)
        inlined = entry(1).replace("id = $1", "id = 'secret'").replace("Query Parameters", "Other")
        self.assertNotIn("secret", self.run_scan("live", text=inlined).stdout)
        for literal in ("$$secret$$", "$tag$secret$tag$", "e'it\\\\'s secret'", "/* customer's */ 'secret'", "/* a /* b */ c's */ 'secret'"):
            self.assertNotIn("secret", self.run_scan("live", text=inlined.replace("'secret'", literal)).stdout, literal)

    def test_status_finds_the_last_report_and_what_was_not_fixed(self):
        with tempfile.TemporaryDirectory() as out:
            def scan(*args, text=None):
                p = subprocess.run([sys.executable, SCAN, *args, "--root", self.root, "--out", out], capture_output=True, text=True, input=text)
                return p.stdout + p.stderr
            self.assertIn("last report: none", scan("status"))
            self.assertRegex(scan("status"), r"stack: .*typescript")
            scan("code")
            self.assertIn("no candidate fits", scan("batch", "--path", "nowhere/"))
            scan("batch", "--path", r"src/loops\.ts", "--only", "n-plus-one")
            with open(os.path.join(out, "batch-1.md"), encoding="utf-8") as fh:
                text = fh.read()
            places = [l for l in text.splitlines() if "(commits " in l]
            self.assertTrue(places and all(l.startswith("src/loops.ts") for l in places), places)
            ids = [l.split()[1] for l in text.splitlines() if l.startswith("## ")]
            scan("judge", text="".join(f"{i} | finding | a query per item\n" for i in ids))
            self.assertIn("still open", scan("report", "--save", text="r" * 300))
            self.assertIn("last report: none", scan("status"), "a report with open findings is not saved")
            scan("close", ",".join(ids), "proved", "50 queries for 50 items, keys 50/50")
            self.assertIn("saved:", scan("report", "--save", text="r" * 300))
            self.assertRegex(scan("status"), rf"report\.md, \S+, 0 commits ago; {len(ids)} proved")
            self.assertIn("a sample hides", scan("close", ids[0], "fixed", "50 -> 1 queries"))
            scan("close", ids[0], "fixed", "50 -> 1 queries, keys 50/50")
            self.assertIn("1 fixed", scan("status"))
            self.assertIn("last report: none", scan("inventory") and scan("status"), "a new run puts the old report away")

    def test_every_playbook_and_reference_named_exists(self):
        skill = os.path.dirname(os.path.dirname(os.path.abspath(SCAN)))
        with open(os.path.join(skill, "SKILL.md"), encoding="utf-8") as fh:
            named = set(re.findall(r"(?:playbooks|references)/[\w-]+\.md", fh.read()))
        self.assertEqual({n for n in named if n.startswith("playbooks/")}, {f"playbooks/{f}" for f in os.listdir(os.path.join(skill, "playbooks"))})
        self.assertEqual([n for n in named if not os.path.exists(os.path.join(skill, n))], [])

    def test_a_judge_writes_only_in_its_own_batch(self):
        with tempfile.TemporaryDirectory() as out:
            def scan(*args, text=None):
                p = subprocess.run([sys.executable, SCAN, *args, "--root", self.root, "--out", out], capture_output=True, text=True, input=text)
                return p.stdout + p.stderr
            scan("code")
            scan("batch", "--size", "3", "--agents", "9")
            with open(os.path.join(out, "batch-2.md"), encoding="utf-8") as fh:
                other = fh.read().split()[1]
            with open(os.path.join(out, "batch-1.md"), "a", encoding="utf-8") as fh:
                fh.write(f"const {other} = 1\n")  # an id that shows up inside the code is still not in the batch
            self.assertIn("nothing recorded, not in batch 1", scan("judge", "--batch", "1", text=f"{other} | wrong | not mine"))
            for number in ("0", "99"):
                self.assertIn(f"there is no batch {number}", scan("judge", "--batch", number, text=f"{other} | wrong | not mine"))
            self.assertIn("never judged", scan("report"))
            scan("inventory")
            self.assertIn("no candidates", scan("batch"))

    def test_inventory_and_spread(self):
        with tempfile.TemporaryDirectory() as out:  # inventory opens a new ledger, so it gets its own folder
            text = subprocess.run([sys.executable, SCAN, "inventory", "--root", self.root, "--out", out], capture_output=True, text=True).stdout
        self.assertIn("CLAUDE.md", text)
        self.assertIn("references/python.md, references/rust.md", text)
        self.assertRegex(self.run_scan("spread", "--since", "1.day").stdout, r"query-per-item: (\d+) -> \1 \(\+0 -0\)")

    def test_db_refuses_a_remote_host_and_never_prints_the_url(self):
        env = {**os.environ, "DATABASE_URL": "postgresql://u:hunter2@db.example.com:5432/x"}
        env.pop("STAMP_OUT_REMOTE_DB", None)
        p = self.run_scan("db", ok=False, env=env)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("db.example.com", p.stderr)
        self.assertNotIn("hunter2", p.stderr + p.stdout)
        broken = self.run_scan("db", ok=False, env={**env, "DATABASE_URL": "postgresql://u:hunter2/x@localhost:5432/x"})
        self.assertNotIn("hunter2", broken.stderr + broken.stdout)

    @unittest.skipUnless(os.environ.get("STAMP_OUT_TEST_DATABASE_URL"), "set STAMP_OUT_TEST_DATABASE_URL to a disposable local database")
    def test_db_signals(self):
        url = os.environ["STAMP_OUT_TEST_DATABASE_URL"]
        subprocess.run(["psql", url, "-qX", "-v", "ON_ERROR_STOP=1", "-c", """
            drop schema if exists stamp_out_test cascade; create schema stamp_out_test; set search_path = stamp_out_test;
            create table people (id int primary key, team int, name text, kind text);
            create index people_team on people (team); create index people_team_name on people (team, name);
            create index people_kind on people (kind);
            create table orders (id int primary key, person int references people (id), seller int references people (id),
                                 buyer int references people (id), payer int references people (id));
            create index orders_person on orders (person);
            create unique index orders_seller on orders (seller) where seller is not null;
            create index orders_payer on orders (payer) where payer > 10;
            create table texts (id int primary key, a text, b int);
            create index texts_a on texts (a text_pattern_ops); create index texts_a_b on texts (a, b);
            create index texts_ba on texts (b, a); create index texts_ba_desc on texts (b, a desc, id);
            create type mood as enum ('up', 'down'); create table notes (id int primary key, mood mood);
            create index notes_mood on notes (mood);
            create table events (id int primary key, person_id int, kind text);
            insert into events select n, n % 500, 'k' from generate_series(1, 2000) n; analyze events;
            """], check=True, capture_output=True)
        try:
            self.run_scan("db", "--schema", "stamp_out_test", env={**os.environ, "DATABASE_URL": url})
            with open(os.path.join(self.out, "db.jsonl"), encoding="utf-8") as fh:
                got = {(i["signal"], i["name"]) for i in map(json.loads, fh)}
            self.assertEqual(got, {("index-covered-by-another", "people_team"), ("index-no-query-reads", "people_kind"),
                                   ("index-no-query-reads", "people_team_name"),
                                   *(("index-no-query-reads", x) for x in ("texts_a", "texts_a_b", "texts_ba", "texts_ba_desc", "notes_mood")),
                                   ("filter-without-index", "person_id"), ("fk-without-index", "orders_buyer_fkey"), ("fk-without-index", "orders_payer_fkey")})
        finally:
            os.remove(os.path.join(self.out, "db.jsonl"))
            subprocess.run(["psql", url, "-qX", "-c", "drop schema stamp_out_test cascade"], check=True, capture_output=True)


if __name__ == "__main__":
    unittest.main()
