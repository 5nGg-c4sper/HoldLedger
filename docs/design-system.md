# HoldLedger Admin Design System

## Visual direction

The admin console is an editorial operations ledger rather than a generic analytics
dashboard. A deep forest navigation rail frames a bright working surface, while serif
display type gives transaction concepts a documentary quality. The UI uses a restrained
orange accent for attention and a lime signal for healthy system states.

No raster concept image was available in this execution environment: the built-in image
generation tool was not exposed, and its CLI fallback was not selected. The admin shell uses
this explicit code-native design system; stage-specific browser verification limitations are
recorded in the corresponding verification document.

## Tokens

| Token | Value | Role |
|---|---|---|
| Ink | `#17201a` | Primary text |
| Paper | `#ffffff` | Main surfaces |
| Wash | `#f5f6f2` | Application background |
| Forest | `#14231c` | Navigation and transaction panels |
| Forest soft | `#20342a` | Selected navigation row |
| Lime | `#c7f36b` | Healthy and foundation signals |
| Orange | `#d8663d` | Section indices and warnings |
| Line | `#dfe3dc` | Structure and separators |
| Radius | `18px` | Main operational panels |

## Typography

- Display headings use `Iowan Old Style`, `Songti SC`, Palatino or Georgia.
- Interface text uses `Avenir Next`, Segoe UI, PingFang SC or system sans-serif.
- Runtime IDs, timestamps and stage identifiers use a monospace system stack.
- Display headlines use tight line heights; controls never rely on browser-default sizing.

## Components

- A fixed navigation rail with an explicit stage marker for every unavailable module.
- A real readiness strip backed by `/health/ready`.
- Flat foundation rows instead of decorative metric cards.
- A dark transaction-path diagram that explains architecture rather than inventing traffic.
- Planned-module states that name the future delivery stage and never render fake records.

## Responsive and accessibility rules

- At widths below 840px the rail becomes a horizontal, scrollable navigation strip.
- Card-based layouts collapse to a single column without horizontal page overflow.
- Visible controls have keyboard focus rings.
- Health status is represented by text as well as color.
- Motion is disabled when `prefers-reduced-motion` is set.
- The nav, headings and status regions use semantic elements and accessible labels.

