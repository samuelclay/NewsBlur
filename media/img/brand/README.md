# NewsBlur artwork

Window Light is the eight-ray sun. The wordmark uses Erbar LT Bold Condensed drawn as paths. N and B are scaled to 105% on the same baseline as the other capitals.

| Artwork | Use |
| --- | --- |
| [Horizontal on light](horizontal-light.svg) and [horizontal on dark](horizontal-dark.svg) | Primary logo with the name alongside. Both backgrounds are transparent. |
| [Badge with type](badge-with-type.svg) | NEWSBLUR inside the sun. The corners are transparent, including when exported to a square PNG. |
| [Mark](mark.svg) | Sun alone for favicons, small avatars and compact UI. |
| [Light square](square-light.svg) and [dark square](square-dark.svg) | Opaque, full-bleed launcher artwork. The dark version uses the Sunrise Gold dark palette. Let the operating system apply its corner mask. |
| [Monochrome](monochrome.svg) | Single-ink or template rendering. The gap around the center is transparent. |

Use the SVG at its native aspect ratio. The two PWA PNGs cover launchers that request a bitmap. The maskable icon has extra room around the rays for circular crops. Email and the dashboard keep their dedicated blurred-lettering exports.

Edit the sun and the outlined `wordmark` group in `horizontal-light.svg`, then run `python utils/export_brand_vectors.py` in the web container to rebuild the color SVGs and their web, blog and iOS copies. Launcher PNGs and the monochrome artwork are separate exports.
