# Checking a layout

Read this from [`SKILL.md`](../SKILL.md) before you judge a screen at a width. Measure it, in one
`execute` on `tab: "dev-PORT"`:

```js
await browse.emulate({ viewport: { width: 390, height: 844 } });
await page.goto("http://PORT.localhost:PORT/<route>", { timeout: 60000 });
const overflow = await page.evaluate(() => {
  const w = document.documentElement.clientWidth;
  const out = (r) => r.right > w + 1 || r.left < -1;
  return [...document.querySelectorAll("body *")]
    .filter((e) => out(e.getBoundingClientRect()))
    .slice(0, 10)
    .map((e) => e.tagName + "." + e.className);
});
const shot = overflow.length ? await page.screenshot({ fullPage: true }) : null;
await browse.emulate({ viewport: "reset" });
await page.reload();
return { overflow, shot };
```

Take the screenshot without overflow too when the user asked to see the page. The reset takes
effect on the reload. A full-page capture draws `position: fixed` bars in the middle of the image and
leaves content that fades in on scroll faint: judge the layout by the measurement. A child of a
container that scrolls sideways on purpose is not overflow. One viewport screenshot has passed a
broken layout before.
