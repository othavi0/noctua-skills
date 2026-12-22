---
name: stamp-out
description: Finds bad patterns that spread through a repository, proves each one, and with --fix removes a class per PR and locks it out.
disable-model-invocation: true
argument-hint: "[--fix] [class or path]"
# argument-hint and allowed-tools are Claude Code fields, not part of the Agent Skills spec.
allowed-tools:
  - Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/scan.py *)
---

# stamp-out

Code gets copied, so one bad example becomes twenty. This skill finds the **class** behind the copies, removes it whole, and leaves a **lock**: a check that fails when the class comes back.

A **candidate** is a place the script points at. A **finding** is a candidate that survived the four proofs in step 4. Only findings reach the user.

`S="python3 ${CLAUDE_SKILL_DIR}/scripts/scan.py"`; `$S --help` lists the commands. It reads the repo and writes only to its own cache folder. Run it from the repo, or pass `--root`.

Without `--fix`, stop after the report (step 5) and fix the classes the user approves. With `--fix`, go on to step 6 for every class that has a finding. A class name or a path in the arguments narrows every step to it.

| Class | Read when it has candidates |
|---|---|
| `n-plus-one`: a query per item, also inside `Promise.all`; columns computed on rows OFFSET skips | `references/n-plus-one.md` |
| `indexes`: missing, surplus, or hidden by the way the query is written | `references/indexes.md` |
| `cache`: same read repeated, or cached with no invalidation | `references/cache.md` |
| `images`: eager below the first screen, lazy on the LCP image, no size | `references/images.md` |
| `optimistic-ui`: no rollback, on an irreversible action, or missing where it is safe | `references/optimistic-ui.md` |
| `two-ways`: two ways to do one thing, and old code that still serves as the example | `references/two-ways.md` |

Dead code belongs to `/prune-dead` and general slowness to `/go-faster`. The user starts those; name them in the report when what you saw belongs there.

## 1. Rules first

Run `$S inventory`. Read the agent rules, the lint config, the ratchets and the decision that covers each class. Done when you can list, per class, what the repo already forbids or checks, and every exception it already decided. A class that is already locked is out of the scan; a decided exception is never a finding.

## 2. Scan

Run `$S hotspots`, `$S code` and `$S spread`. With Postgres, run `$S db` against a **local** database whose schema matches the checkout (`DATABASE_URL`, passed the way the repo passes secrets). Reading production needs the user's request in this session. For SQLite or MySQL, answer the same questions by hand from its own catalog.

`spread` tells a pattern that is growing from an old one that stopped; growth ranks first. When the repo has a language the script does not parse, or an idiom it cannot know (a home-made query helper, a wrapper for images), write one ast-grep or ripgrep search per class and add its hits by hand. Done when every class has a candidate count, zero included.

## 3. Judge the candidates

Up to about 40 candidates, judge them yourself. Above that, run `$S batch` and give each file it prints to one read-only agent, all in parallel. The cap is 4 agents; raise it only when the user asks. Use Sonnet at low effort, in a read-only agent type when there is one: it found what Opus found on the index and query classes at a third of the cost, and what it misses is short duplicates. Keep `batch` split by class, its default.

Each agent gets the batch path, the repo path, the path of the reference file for each class in its batch, the exceptions from step 1, and this brief:

> Judge each candidate in the batch. Open the code only where the snippet does not settle it. Return one line per candidate, every id present: `id | finding, exception or wrong | reason, in 15 words | what to measure`. `exception`: the pattern is there and is right here, by the "Leave alone" list or a rule of the repo. `wrong`: the script misread the code. Stay inside the batch.

Done when every id in the batches has a verdict. Keep the `NOT JUDGED` line for the report.

## 4. Prove

Group what is left by class and cause: ten files calling one bad helper are one finding with ten places. Open the code of every finding yourself; the agent's verdict is a lead. A finding needs all four:

1. **Place**: file and line of each occurrence.
2. **Count**: how many, and how it moved in `spread`.
3. **Measured cost**: a number you produced in this run, by the "Proof" section of the class, for each place you name. A before and after counts only when both return the same rows, checked over every value in the data and not a sample; a fix that loses rows is not a fix. For surplus or duplicate code the count is the cost.
4. **Not an exception**: the "Leave alone" entry or repo rule you checked, and why it does not apply.

A candidate that misses one is listed as unproven, with what is missing. A measured difference inside the noise is not a cost.

## 5. Report

In the user's language, findings first, ordered by cost times spread. For each: the four proofs, the fix in one line, the lock you would add. Then the exceptions worth knowing, the unproven, the `NOT JUDGED` line, and the classes with zero. Without `--fix`, end by asking which classes to fix.

## 6. Fix, one class per PR

For each class: record the "before" number, fix every place, delete the old way together with the helper, the docs and the examples that taught it, then record "after" with the same command. Behaviour stays the same, and the tests near each place prove it. Follow the repo's own branch, commit and PR rules. A place that got no better in the measurement goes back to how it was, and the PR says so.

## 7. Lock

Read `references/locks.md`. Done when the lock fails on a real past error of this repo, taken from git history, passes on the fixed tree, and runs where the repo's other checks run. The lock ships in the same PR as the fix.
