# two-ways

Two ways to do one thing means the next person, or agent, copies whichever they open first. Old code is the worst case: it is wrong and it is an example.

## Signals

- `overlapping-libraries`: two libraries with the same job, both imported.
- `same-name-helper`, `same-body`: near copies of a function in different files.
- `old-way-still-used`: a symbol marked deprecated, or old by its name, that still has callers.

Look also for what the script cannot see: the same screen part built from two components, two shapes of error, two ways to call the server. The hotspots are where to look.

## Proof

- Count the callers of each way now and at the start of the window. The one that grew is what people copy.
- Show that the copies already differ in behaviour, if they do: the same input, two outputs. That turns a tidy-up into a bug.
- Find the last commit that added a call to the old way after the new one existed. It proves the old way still teaches.

## Fix

- The winner is the way the repo's rules name; without a rule, the one that is growing and tested. When the choice changes what the user sees, show the options and let them pick.
- Move every caller in one PR, by codemod when they are many (`ast-grep run --pattern ... --rewrite ...`), and delete the loser with its tests, docs and dependency.
- When the callers are too many for one PR, move the hotspots, then freeze the rest with a ratchet.

## Leave alone

- Same name, different concept: two domains that each have a `total`.
- Two short copies that change for different reasons. The third copy, or a copy that diverged by mistake, is the finding.
- A boundary that forbids the import on purpose: client and server, two packages, a script that must run without the app.
- A migration under way with a date and an owner.

## Lock

Delete the old way, so there is nothing to import. If it must stay: restricted import, or a ratchet on its callers.
