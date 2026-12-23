# 0005 — A picture's colour is baked into its pixels

**Date:** 2026-09-02. **Status:** in force.

**Context.** Measured against WeasyPrint 68.1, and again against 70.0 on
2026-12-22 with the same answer: `filter`, `backdrop-filter`,
`mix-blend-mode` and `background-blend-mode` are dropped at parse time without
a warning. `opacity`, `object-fit`, `object-position`, `transform` and
gradients survive.

**Decision.** Greyscale, black and white, sepia, blur, lighten, darken and tint
are applied with Pillow in `image_effects.apply_img_effects()`, which returns a `data:`
URI. The result is cached on the file's path, mtime and size *and* the
treatment, because the live render lays out the current slide on every pause
in typing.

**Consequences.** A theme cannot restyle a treated picture's colour. Everything
a theme could reasonably disagree with stays out of the pixels: fit and
alignment as `data-img-fit` / `data-img-focal`, opacity as `--p-img-opacity`.
No CSS `filter:` is ever emitted.
