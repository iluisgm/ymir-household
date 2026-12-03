# La Oficina — style bible

The office is where Ymir's agents work, drawn as a live illustration. Beto's
brief, in short: **cute in the details, never trapped**. A small glass office
high above a seaside town, full of plants and books, with a sky you want to
look at. Japanese anime / lofi illustration. No 3D models, no clip-art icons,
no emoji standing in for art.

Every builder reads this file before drawing anything, and the pictures in
`OFFICE/refs/` (local only, gitignored: other people's art, used as
reference, never copied, traced or served).

## What the references say

| Ref | What to take from it |
|---|---|
| 1, 2 | The pose: a girl at her desk seen **from behind**, monitor glowing, the city through a floor-to-ceiling window. Night palette: deep blue-violet outside, warm lamp light inside. |
| 3, 7, 9 | The sky: saturated blue, **huge cumulus** with lilac-grey shading and bright rims. Sea, a sailboat, birds. Light that comes *through* the window and lands on the floor. |
| 4 | A desk at a corner of glass, plants everywhere, warm honey wood floor in sunlight, the street far below. |
| 5 | Clean, airy, pale blues and whites, a train crossing outside by the sea, white flowers on the sill. |
| 6 | **The linework style that we can actually reach in code**: clean dark outlines, flat colour with one soft shade, herringbone floor, black mullions, a yellow sofa, colourful book spines. |
| 8 | Golden-hour interior: big windows, warm light pools, plants in pots, a reading person. |
| 10, 11 | Saturated, cheerful, ink-outlined. Awnings, trees, a cable car. Details everywhere. |
| 12 | The Pinterest board: the whole mood at once. |

## The look we commit to

**Flat anime illustration with clean linework** (ref 6, 11), lifted by
painterly light (ref 3, 7, 9): flat fills, one soft cel shade per surface, a
highlight where light hits, outlines in a dark warm ink, never pure black.
Soft gradients only for sky, sea, glass and light.

- **Line**: `#2b2522` (warm ink), 2–3 px at world scale for furniture, 1.5 px
  for small props, none on sky and clouds. Round joins and caps.
- **Shade**: one darker tone of the same hue, shifted toward blue-violet
  (shadows are cool, light is warm). Never darken with black or grey.
- **Detail density**: high. Books have different heights, colours and a
  leaning one. Plants have individual leaves. A mug has a little steam. A
  sticky note on a monitor. Cables. A calendar. Magnets on the fridge. This
  is what makes it cute.
- **Light** is the soul of it: sun shafts through the glass onto the floor
  (day), warm lamp pools and monitor glow on faces (night).

## Palette

Sampled from the references, then curated. Use these; add tones of them.

| Role | Day | Night |
|---|---|---|
| Sky top → horizon | `#0a74c4` → `#4fb0e6` → `#bfe0f5` | `#141a3a` → `#2a3566` → `#5a5f8e` |
| Golden hour sky | `#5aa7c9` → `#f3c98f` → `#f9e6b9` | — |
| Cloud light / shade / base | `#ffffff` / `#c9d6ea` / `#9fb2cf` | `#5b6390` / `#3a4170` |
| Sea | `#1fa3e6` → `#0f6fa8`, glints `#ffffff` | `#1a2550`, light reflections `#f6c768` |
| Foliage light / mid / shadow | `#9fd36b` / `#4f9a55` / `#2c5a3c` | `#2b4a45` / `#1b2e33` |
| Town walls / roofs | `#f4ede0`, `#e9d6b8` / `#c8553d`, `#3f6e8c` | lit windows `#ffcf6e` |
| Floor wood (herringbone) | `#dbb27a`, `#c99a5e`, gaps `#a87943` | `#7a5a48` |
| Interior walls / ceiling | `#f3efe6` / `#e6dfd2` | `#4b4a63` |
| Glass tint / glare | `rgba(190,225,245,.10)` / `rgba(255,255,255,.35)` | `rgba(60,80,140,.15)` |
| Mullions | `#2f3a36` (dark green-black) | same |
| Warm light | `#ffe7b0`, `#ffd27a` | lamp pool `rgba(255,190,110,.35)` |
| Accents | sofa `#f2b33d`, awning `#d9483b`, mint fridge `#9ed8c6`, coral `#f08a6c` | |

## Characters

Anime proportions, cute but not babyish: about **4 heads tall**, big
expressive eyes with a highlight, small mouth, blush. Each agent is
recognisable from **behind** (they spend most of their time at the desk,
back to us, like ref 1/2) — so hair shape and clothes carry identity.

| Agent | Who | Look | Accent |
|---|---|---|---|
| **Erwin** | the accountant (he) | neat dark-brown hair, round glasses, white shirt, forest-green sweater vest, sleeves rolled | `#3f7d5a` |
| **Joy** | the secretary (she) | chestnut bob with a yellow hair clip, coral cardigan over a cream blouse, a pencil behind her ear | `#f08a6c` |
| **Ymir** | the admin (she) | long silver-white hair, ice-blue jacket, a small headset, a snowflake pin (Ymir is a frost giant in Norse myth) | `#7fb8e0` |
| future agents | one empty desk each | a "Reservado" card, a small sprout in a pot, the chair pushed in | — |

## Composition

One-point perspective cut-away of a single room, camera a little above eye
level, like looking into a dollhouse. The back wall is **all glass**,
floor to ceiling, slim dark mullions; the view is the hero. Desks sit
against the glass so the agents work facing the view. A kitchenette at one
end (mint fridge, coffee machine, kettle, mugs on a shelf), a lounge at the
other (yellow sofa, rug, bookshelf wall, floor lamp). Plants everywhere.

Outside: big cumulus sky, the sea with a sailboat, a seaside town of
whitewashed walls and tiled roofs, green hills, an elevated train line that
a small train crosses now and then, birds. Day and night follow the clock in
Santo Domingo.

## Language

UI text is Spanish (es-DO): *Oficina*, *Trabajando*, *Disponible*,
*Descansando*, *Fuera*, *Reservado*. Code, identifiers and comments are
English (CLAUDE.md, *Language*).
