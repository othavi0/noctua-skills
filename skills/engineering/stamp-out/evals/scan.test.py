#!/usr/bin/env python3
"""Tests scan.py on a throwaway repo with TypeScript, Python and Rust. Needs git and ast-grep.

  python3 skills/engineering/stamp-out/evals/scan.test.py
"""
import json, os, subprocess, sys, tempfile, unittest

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
    def run_scan(cls, *args, ok=True, env=None):
        p = subprocess.run([sys.executable, SCAN, *args, "--root", cls.root, "--out", cls.out], capture_output=True, text=True, env=env)
        if ok and p.returncode:
            raise AssertionError(p.stderr)
        return p

    def at(self, signal):
        return sorted((i["file"], i["line"]) for i in self.items if i["signal"].startswith(signal))

    def test_query_per_item_in_three_languages(self):
        self.assertEqual(self.at("query-per-item"), [
            ("app/jobs.py", 6), ("scripts/seed-people.ts", 1), ("src/loops.ts", 4), ("src/loops.ts", 9), ("src/main.rs", 4)])

    def test_parallel_and_write_have_their_own_signal(self):
        self.assertEqual(self.at("query-per-item-parallel"), [("src/loops.ts", 9)])
        self.assertEqual(self.at("query-per-item-write"), [("scripts/seed-people.ts", 1)])

    def test_evidence_shows_the_chain(self):
        item = next(i for i in self.items if i["file"] == "src/loops.ts" and i["line"] == 4)
        self.assertIn("lerNome > src/db.ts:2", item["evidence"])

    def test_wrapped_column_only_in_a_filter(self):
        self.assertEqual(self.at("column-wrapped-in-filter"), [("src/filters.ts", 4)])

    def test_or_with_subquery(self):
        self.assertEqual(self.at("or-with-subquery"), [("src/filters.ts", 7)])

    def test_offset_only_with_computed_columns(self):
        self.assertEqual(self.at("offset-over"), [("src/filters.ts", 8)])

    def test_images(self):
        self.assertEqual(self.at("eager-in-list"), [("src/ui/lista.tsx", 2)])

    def test_two_ways(self):
        self.assertEqual(len(self.at("same-name-helper")), 1)
        self.assertEqual(self.at("old-way-still-used"), [("src/a/fmt.ts", 4)])

    def test_batch_reports_what_it_left_out(self):
        out = self.run_scan("batch", "--by", "class", "--size", "2", "--agents", "1").stdout
        self.assertIn("NOT JUDGED, over the cap", out)
        self.assertIn("one-off scripts: 1", out)

    def test_every_candidate_lands_in_one_batch(self):
        for by in ("class", "folder"):
            self.run_scan("batch", "--by", by, "--one-off")
            text = ""
            for f in sorted(os.listdir(self.out)):
                if f.startswith("batch-"):
                    with open(os.path.join(self.out, f), encoding="utf-8") as fh:
                        text += fh.read()
            for i in self.items:
                self.assertEqual(text.count(f"## {i['id']} "), 1, i["id"])

    def test_inventory_hotspots_and_spread(self):
        self.assertIn("CLAUDE.md", self.run_scan("inventory").stdout)
        self.assertIn("1 commits   1 fixes", self.run_scan("hotspots").stdout)
        self.assertIn("query-per-item: 3 -> 3", self.run_scan("spread", "--since", "1.day").stdout)

    def test_db_refuses_a_remote_host_and_never_prints_the_url(self):
        env = {**os.environ, "DATABASE_URL": "postgresql://u:hunter2@db.example.com:5432/x"}
        env.pop("STAMP_OUT_REMOTE_DB", None)
        p = self.run_scan("db", ok=False, env=env)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("db.example.com", p.stderr)
        self.assertNotIn("hunter2", p.stderr + p.stdout)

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
            create table events (id int primary key, person_id int, kind text);
            insert into events select n, n % 500, 'k' from generate_series(1, 2000) n; analyze events;
            """], check=True, capture_output=True)
        try:
            self.run_scan("db", "--schema", "stamp_out_test", env={**os.environ, "DATABASE_URL": url})
            with open(os.path.join(self.out, "db.jsonl"), encoding="utf-8") as fh:
                got = {(i["signal"], i["name"]) for i in map(json.loads, fh)}
            self.assertEqual(got, {("index-covered-by-another", "people_team"), ("index-no-query-reads", "people_kind"),
                                   ("index-no-query-reads", "people_team_name"),
                                   ("filter-without-index", "person_id"), ("fk-without-index", "orders_buyer_fkey"), ("fk-without-index", "orders_payer_fkey")})
        finally:
            os.remove(os.path.join(self.out, "db.jsonl"))
            subprocess.run(["psql", url, "-qX", "-c", "drop schema stamp_out_test cascade"], check=True, capture_output=True)


if __name__ == "__main__":
    unittest.main()
