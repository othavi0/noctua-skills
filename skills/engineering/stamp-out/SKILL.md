---
name: stamp-out
description: Finds what makes a site, a screen or a database slow and has spread through the repository, proves each cause with a number, and fixes it for good when asked. Say what is slow in your own words.
disable-model-invocation: true
argument-hint: "[what is slow, or what to fix, in your own words]"
allowed-tools:
  - Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/scan.py *)
---

# stamp-out

Code gets copied, so one bad example becomes twenty. Find the **class** behind the copies, remove it whole, and leave a **lock**: a check that fails when it comes back.

A **candidate** is a place to look. A **finding** is a candidate with a number measured in this run. The **ledger** is the script's record of each candidate, its verdict and its proof.

`S="python3 ${CLAUDE_SKILL_DIR}/scripts/scan.py"`. Run it from the repo.

## 1. Pick the playbook

Run `$S status`: it prints the stack and the last report, and changes nothing. Match what the user wrote to a playbook, say in one line which one you picked and what it covers, and read it.

| Playbook | The user says |
|---|---|
| `playbooks/slow-site.md` | Pages take long to open, images are heavy, a spinner stays, the page jumps |
| `playbooks/slow-screen.md` | A screen, list, search, report or job is slow, or the database is |
| `playbooks/full-sweep.md` | Review everything, the whole site or the whole system |
| `playbooks/fix.md` | Fix something, or `--fix` |

A question that names what to look at is a request: "how do I review the whole site?" goes straight to `full-sweep`. Ask only when the text is empty, asks how this works in general, or does not say which of these it means. Ask one question, with these playbooks as the options, in the user's language. Describe each by what the person sees and what it needs (a browser, a local database), with no file, class or command name. `fix` is an option only when `status` shows a report. Put the recommended one first:

- `fix`, when the last report has findings nobody fixed.
- `slow-site`, when the repo has more pages than places that query.
- `full-sweep` otherwise.

With nobody there to answer, take the first of these that changes no code, and say so.

Only `fix` edits the repo. The others go through steps 2 to 6 and stop. Duplicate helpers and libraries enter a run only when the user asks for them: pass `--two-ways` to `$S code` and read `references/two-ways.md`. Dead code belongs to `/prune-dead` and slowness that has not spread to `/go-faster`: the user starts those, so name them in the report when what you saw belongs there.

## 2. Rules

Run `$S inventory`: it opens a new ledger and names the references for this stack. Read the ones the playbook needs, in full. Then read the agent rules, the lint config, the ratchets and the decisions it lists, and write down what the repo already locks and every exception it decided.

An exception with a technical reason a command can test ("the composite index serves it", "the table is small") is a `recheck`. Any other decided exception stands.

## 3. Collect

Follow the playbook. What you find by hand gets an id of its own, `x1`, `x2`, recorded with `$S judge` as `x1 | finding | file:line, what is wrong`. Reading production needs the user's request in this session.

## 4. Judge

Run `$S batch`, narrowed as the playbook says. It leaves the catalog facts out, since those need a measurement and no opinion. Up to 40 causes, judge them yourself. Above that, give each file to one agent that does not edit code, Sonnet at low effort, in parallel, at most 4. Each gets the batch path, the repo path, the paths of the references, the exceptions from step 2, and this brief, with the command written out in full:

> Judge every id in the batch. Open the code, including every read and write the evidence lists. Send the verdicts with `$S judge --batch N <<'EOF'`, one per line: `id | finding, recheck, exception or wrong | reason, in 15 words`. `exception`: the pattern is there and is right here, by the reference or a repo rule. `recheck`: an exception whose technical reason a measurement can test. `wrong`: the script misread the code. One verdict covers the places listed under the same cause; only a place where the fix would be wrong gets its own line. Done when the command reports nothing missing. Answer with the count only.

## 5. Prove

Run `$S report --exceptions`. It lists what the judges excused and what is still open. Reopen, with `judge`, any excuse that names no reference entry, repo rule or fact you can see in the code. Then open the code of each open one, measure it by the "Proof" section of its reference, and settle it with `$S close ID,ID STATE "note"`:

- `proved`: the cost, as a number. For a rewritten query, before -> after and `keys N/M`: out of all the real keys, on how many both versions returned the same rows. N has to equal M. For a surplus index, its size and how many plans use it.
- `owner`: a real cost against a real benefit, both measured. The user decides.
- `dropped`: the measurement that refutes it.
- `unproven`: what is missing to measure it.

Places under one cause are fixed together, so measure each, pass all their ids, and name in the note any place that gets worse. Three rules keep the number honest:

- Measure the whole statement as a screen or a job sends it, permission filter included, at a size seen in the data, and name that screen or job. One predicate measured alone proves nothing, and neither does a helper only a test tool calls.
- The fix is the exact query you compared. A condition it carries goes into the note and the report word for word: "filter by the clients of every version" and "filter by client" return different rows.
- A difference inside the noise is not a cost, and an argument settles nothing.

## 6. Report

Done when `$S report` prints the table instead of open ids. In the user's language: the findings by cost, grouped by class, each with places, number, the fix in one line and the lock; what the user has to decide; the rechecked exceptions, with the size at which each stops holding; then the unproven, what was not judged and what was not exercised. Every row of the table appears. Name each class by what the person sees first ("the page jumps on the phone"), then by its technical name.

Save the same text with `$S report --save <<'EOF'`, so that `fix` can start from it in another session. End by asking which findings to fix. When the answer comes, follow `playbooks/fix.md`.
