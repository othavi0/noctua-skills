---
name: stamp-out
description: Finds slow patterns that spread through a repository, proves each one, and with --fix removes a class per PR and locks it out.
disable-model-invocation: true
argument-hint: "[--fix] [two-ways] [class or path]"
allowed-tools:
  - Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/scan.py *)
---

# stamp-out

Code gets copied, so one bad example becomes twenty. Find the **class** behind the copies, remove it whole, and leave a **lock**: a check that fails when it comes back.

A **candidate** is a place to look. A **finding** is a candidate with a number measured in this run. The **ledger** is the script's record of each candidate, its verdict and its proof.

`S="python3 ${CLAUDE_SKILL_DIR}/scripts/scan.py"`. Run it from the repo.

Without `--fix`, stop after the report. A class or a path in the arguments narrows every step. Dead code belongs to `/prune-dead` and general slowness to `/go-faster`: the user starts those, so name them in the report when what you saw belongs there.

## 1. Rules

Run `$S inventory`: it opens a new ledger and names the references for this stack. Read those in full. Then read the agent rules, the lint config, the ratchets and the decisions it lists, and write down what the repo already locks and every exception it decided.

An exception with a technical reason a command can test ("the composite index serves it", "the table is small") is a `recheck`. Any other decided exception stands.

## 2. Collect

- `$S code`, and `$S spread` for what arrived and what left in the last 90 days.
- `$S db` with `DATABASE_URL` on a **local** database whose schema matches the checkout, passed the way the repo passes secrets. Reading production needs the user's request in this session.
- The linters the references name.
- By reading: the hottest routes, from the page down to the queries, with the reference open. This is where the same read twice in a request, front-end problems and idioms the script does not know turn up. When a local copy of the application runs, `$S live` counts them instead.

What you find by hand gets an id of its own, `x1`, `x2`, recorded with `judge` as `x1 | finding | file:line, what is wrong`. Done when every class has a count, zero included, and you noted what you did not exercise.

## 3. Judge

Run `$S batch`. It leaves the catalog facts out, since those need a measurement and no opinion. Up to 40 causes, judge them yourself. Above that, give each file to one agent that does not edit code, Sonnet at low effort, in parallel, at most 4. Each gets the batch path, the repo path, the paths of the references, the exceptions from step 1, and this brief, with the command written out in full:

> Judge every id in the batch. Open the code, including every read and write the evidence lists. Send the verdicts with `$S judge --batch N <<'EOF'`, one per line: `id | finding, recheck, exception or wrong | reason, in 15 words`. `exception`: the pattern is there and is right here, by the reference or a repo rule. `recheck`: an exception whose technical reason a measurement can test. `wrong`: the script misread the code. One verdict covers the places listed under the same cause; only a place where the fix would be wrong gets its own line. Done when the command reports nothing missing. Answer with the count only.

## 4. Prove

Run `$S report --exceptions`. It lists what the judges excused and what is still open. Reopen, with `judge`, any excuse that names no reference entry, repo rule or fact you can see in the code. Then open the code of each open one, measure it by the "Proof" section of its reference, and settle it with `$S close ID,ID STATE "note"`:

- `proved`: the cost, as a number. For a rewritten query, before -> after and `keys N/M`: out of all the real keys, on how many both versions returned the same rows. N has to equal M. For a surplus index, its size and how many plans use it.
- `owner`: a real cost against a real benefit, both measured. The user decides.
- `dropped`: the measurement that refutes it.
- `unproven`: what is missing to measure it.

Places under one cause are fixed together, so measure each, pass all their ids, and name in the note any place that gets worse. Three rules keep the number honest:

- Measure the whole statement as a screen or a job sends it, permission filter included, at a size seen in the data, and name that screen or job. One predicate measured alone proves nothing, and neither does a helper only a test tool calls.
- The fix is the exact query you compared. A condition it carries goes into the note and the report word for word: "filter by the clients of every version" and "filter by client" return different rows.
- A difference inside the noise is not a cost, and an argument settles nothing.

## 5. Report

Done when `$S report` prints the table instead of open ids. In the user's language: the findings by cost, grouped by class, each with places, number, the fix in one line and the lock; what the user has to decide; the rechecked exceptions, with the size at which each stops holding; then the unproven, what was not judged and what was not exercised. Every row of the table appears. Without `--fix`, end by asking which classes to fix.

## 6. Fix and lock, one class per PR

Fix every place and delete the old way, with the helper, docs and examples that taught it. Measure again with the same command; a place that did not improve goes back to how it was, and the PR says so. Tests near each place prove the behaviour is the same. Follow the repo's own branch, commit and PR rules.

Read `references/locks.md`. Done when the lock fails on a real past error of this repo, passes on the fixed tree, runs where the other checks run, and ships in the same PR.
