# Next and React on the server

The script sees part of this. Read the two or three hottest routes from the page down, with this file open.

## Cache

A cache needs two things written down: the delay somebody accepted and the event that clears it. Make the query fast first; a read of one row by primary key is not a finding.

- **Same read twice in one request**: React `cache()`. It lives for one request, so nothing goes stale. Only in Server Components, and only when every caller imports the same memoized function. It compares each argument with `Object.is`: pass primitives, since a new object never hits. `$S live` shows these as identical runs.
- **`unstable_cache`** with no `revalidate` keeps the value until a tag or path clears it. A variable read from outside and missing from `keyParts` serves one person's data to another.
- **`use cache`** with no `cacheLife` is not forever: it revalidates after 15 minutes.
- **After a write** (Next 16): `updateTag` in the Server Action when the person rereads what they wrote. `revalidateTag(tag, "max")` serves the old value until a later visit finishes the refresh, which suits content that tolerates delay.
- **A tag nobody clears** is a cache with no invalidation.

Leave out of any shared cache: permissions, sessions, prices, stock, balances, and data that depends on who asks, unless the key carries the person and the permission.

Proof: write, read again as the same person and as another, and show the old or foreign value. Time saved is frequency times duration. Without an agreed delay, the finding is `unproven`.

## Waiting and weight

- **A page or layout that awaits slow data before returning anything**: move the await into its own component under `Suspense`. Access checks stay before the first byte.
- **`loading.tsx` on a static route**: there is nothing to wait for, and the HTML still opens on the spinner, with the finished content hidden until a script swaps it in. Load the built page with JavaScript off. Delete the file, and check the LCP image in the same change.
- **A parent that fetches in `useEffect` and then mounts a child that fetches too**: the second request waits for the first. Start both in the route, on the server.
- **`"use client"` high in the tree**: push it down to the part that reacts, and pass server content as `children`.
- **A heavy import used only after a click**: `dynamic` or `import()`. Prove both sides, the bytes saved at load and the delay added to the click. Its `loading` placeholder takes the final height, or the page jumps when the part arrives.
- **A whole catalogue or table sent to a client component** that shows a few of its fields: pick them on the server.

Proof: a production build. Transferred JS per route, time to first useful content, and the request chain, before and after.

## Lock

One module owns keys and tags, and a restricted import bans the raw cache API elsewhere. One test per cached read: write, then read the new value. A size budget per route in CI when the repo has a bundle report.
