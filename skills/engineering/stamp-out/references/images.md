# images

The browser should fetch first what the first screen shows. The LCP image is urgent; everything below the fold waits.

## Signals

- `eager-in-list`, `eager-image`: no `loading` attribute, inside a list or elsewhere.
- `lazy-in-first-screen`: the first image of a header or hero is lazy, which delays LCP.
- `image-without-size`: the page shifts when it loads.

## Proof

- Open the page in a headless browser at phone and desktop width. Record the LCP element (`PerformanceObserver`, type `largest-contentful-paint`), the CLS, and the bytes of images outside the first screen.
- The finding is the bytes fetched for images nobody scrolled to, or the LCP time with and without the change, median of 5 loads.

## Fix

- Below the first screen: `loading="lazy"` and `decoding="async"`.
- LCP image: eager, `fetchpriority="high"`; in Next, `priority` or `preload`, by the installed version.
- Always width and height, or an aspect ratio. Serve the size the layout shows.
- When one component draws the images, set the default there and expose the first-screen case as a prop.

## Leave alone

- The LCP image stays eager, and so does anything visible at load at any common width.
- Data URLs, blobs, previews of a file the person just chose, icons of a few hundred bytes.
- Images in e-mail and PDF templates.

## Lock

One image component, a lint rule against a bare `<img>` outside it, and a required prop for size.
