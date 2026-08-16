# Topology Statistics

- validation status: **passed**
- topology count: `5/5`

| topology | status | nodes | links | host count | host degree | switches | host-leaf | leaf-spine | leaves | spines | routers | groups | hosts/router | host-router | local | global | global degree | group pairs | duplicate endpoint | canonical |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `fullmesh256` | `pass` | 256 | 32640 | 256 | 255..255 | 0 | - | - | - | - | - | - | - | - | - | - | -..- | - | False | None |
| `ring256` | `pass` | 256 | 256 | 256 | 2..2 | 0 | - | - | - | - | - | - | - | - | - | - | -..- | - | False | None |
| `ndfm16x16` | `pass` | 256 | 3840 | 256 | 30..30 | 0 | - | - | - | - | - | - | - | - | - | - | -..- | - | False | None |
| `clos32l8s` | `pass` | 296 | 512 | 256 | 1..1 | 40 | 256 | 256 | 32 | 8 | - | - | - | - | - | - | -..- | - | False | None |
| `dragonfly256-custom` | `pass` | 320 | 480 | 256 | 1..1 | 64 | - | - | - | - | 64 | 16 | 4 | 256 | 96 | 128 | 4..4 | 120 | False | False |

The edge-set check compares each final `topology.csv` against the deterministic expected edge set.
Physical link IDs are the zero-based final `topology.csv` row indices and are used by route tie-break validation.
