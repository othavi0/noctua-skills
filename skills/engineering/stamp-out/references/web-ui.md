# Images and optimistic UI

The script only points at a few shapes here. The browser decides.

## Images

Proof: production build, phone and desktop width. Record the LCP element (`PerformanceObserver`, type `largest-contentful-paint`), CLS, and the bytes of images outside the first screen. Median of 5 loads.

- **LCP image**: eager, `fetchpriority="high"`, on one image, two at most. `loading="lazy"` on it is always a finding.
- **Below the first screen**: `loading="lazy"`. An explicit `eager` in a list is a finding like a missing attribute on `<img>`.
- **`next/image`** is lazy by default. In Next 16 `priority` is deprecated: use `loading="eager"` for what shows at load, or `preload` alone. With `fill`, an imported image or a fluid width, a missing `sizes` means 100vw and a larger file than the layout shows.
- **Size**: width and height, or an aspect ratio in the container. Dimensions alone do not hold the space when `w-full` or `w-auto` sits in a parent that shrinks to its content: hold the image back in the browser and look at the box.
- **A grid that grows as the person scrolls**: reserve the height of the next rows.

Leave alone: anything visible at load at a common width, data URLs and blobs, previews of a file just picked, small icons, e-mail and PDF templates.

Lock: one image component with a required size and a first-screen prop, and a lint rule against a bare `<img>` elsewhere.

## Optimistic UI

Only where undoing is cheap and correct: a toggle, a star, a reorder. Sending, paying, approving, signing, deleting for good, and any value the server computes wait for the answer.

Proof: force the action to fail, then click twice quickly with a slow network. A state that stays wrong, no message, or a late answer that wins over the last click is the finding. Under 100 ms from click to change there is nothing to add.

- **`useOptimistic`** goes back to the real value by itself when the transition ends, so what fails is not telling the person. The setter runs inside an Action or `startTransition`; outside, the value only flashes.
- **TanStack Query**: `onMutate` awaits `cancelQueries`, returns the previous value, `onError` restores it, `onSettled` invalidates. When one place shows the data, render `variables` and leave the cache alone.
- **SWR**: `rollbackOnError` is already true; an explicit `false` is the finding.
- **`useState` set before the request**: keep the previous value and put it back in the error branch.

Lock: a test that makes the action fail and expects the old value and the message.
