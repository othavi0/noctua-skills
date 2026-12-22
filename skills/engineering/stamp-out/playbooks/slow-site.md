# Slow site

Covers what a visitor waits for: first content, images, jumps, JavaScript. References: `web-ui.md` and the framework's.

1. Build for production and serve it locally. A dev server measures something else. When it cannot be built, say why and leave the findings `unproven`.
2. List the routes and group them by template: a hundred product pages are one template. Take the page the user named, or the home and one page per template.
3. Open each at phone and desktop width and record what the "Proof" sections ask for, once more with JavaScript off. Stop the server at the end.
4. Run `$S code`, then `$S batch --only images,async,cache,optimistic-ui`. What the browser showed and the script did not is an `x` id.
5. When a page waits for a query, follow `slow-screen.md` for that page only.

Done when every template has its numbers at both widths, and each number outside the target of its reference has a cause or a line saying it was not found.
