# optimistic-ui

Show the result before the server answers, only when undoing it is cheap and correct.

## Signals

- `optimistic-without-rollback`: an optimistic update with no error branch near it.
- `optimistic-on-irreversible`: the action sends, pays, deletes, publishes or signs.
- `waits-on-reversible-action`: a toggle that waits for the server.

## Proof

- Force the server action to fail and look at the screen. State that stays wrong, or no message, is the proof. React's `useOptimistic` returns to the real value by itself when the transition ends, so there the question is whether the person is told.
- For a missing one, measure from click to visible change with a realistic network delay. Below 100 ms there is nothing to fix.

## Fix

- Update at once, keep the previous value, restore it on error and say what happened.
- Two quick clicks: the last intent wins, and a late answer never overwrites it.
- On an irreversible action, take the optimism out: show progress and confirm.
- The test that ships with it makes the action fail and asserts the old value is back.

## Leave alone

- Sending, paying, deleting for good, approving, signing, and anything whose result the server computes (a price, a number, a conflict).
- Pending text on a form that navigates away.
- `useOptimistic` used for a loading flag, where there is no value to roll back.

## Lock

One hook or helper that requires the error handler in its type, and a lint rule against the raw API elsewhere.
