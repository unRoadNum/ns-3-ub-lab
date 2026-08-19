# Topology Statistics

These are observed from the generated CSV inputs and compared with the exact requested construction.

| topology | nodes | links | host degree | route rows | counts_match | canonical_dragonfly |
|---|---:|---:|---:|---:|:---:|:---:|
| `fullmesh32` | 32 | 496 | 31..31 | 992 | yes | n/a |
| `ring32` | 32 | 32 | 2..2 | 1024 | yes | n/a |
| `ndfm4x8` | 32 | 160 | 10..10 | 1664 | yes | n/a |
| `clos8l4s` | 44 | 64 | 1..1 | 1376 | yes | n/a |
| `dragonfly32` | 64 | 112 | 1..1 | 2016 | yes | false |

- `fullmesh32`: 496 links, degree 31, no switch forward delay.
- `ring32`: 32 links, degree 2, no switch forward delay.
- `ndfm4x8`: 112 row links + 48 column links = 160, degree 10.
- `clos8l4s`: 32 host-leaf + 32 leaf-spine = 64; leaves 32..39, spines 40..43, 200ns switch forward delay.
- `dragonfly32`: 32 host-router + 48 local + 32 global = 112; every router has 6 ports; custom Dragonfly-like, canonical_dragonfly=false.
