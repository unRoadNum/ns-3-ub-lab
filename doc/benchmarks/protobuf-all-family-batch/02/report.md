# Port/Queue development evidence

All ticket02 functional gates pass. This is the Port/Queue intermediate implementation; ordinary
Protobuf remains 1/1 and CSV stays default. Other development families explicitly fail. Full
simulation CPU/space acceptance, four-mode validation and all-family coverage remain later work.

Main base: `11431c03fac6a84cd2fcd9882d4fe857acf89a85`; tools base:
`2e107ba4910c3ad3689ff87797982306f1c67e0a`; paired tools:
`400de0048c2d0ce5ca94bc1a8082568246ccda43`. The development descriptor SHA256 is
`01521904f9fb56d3f0e6d71d443bd798b2f23793a8060de879eb70abbb1cddec`.
The [contract](../../../protobuf-batch-development.md) fixes framing/accounting/recovery.

Each real prefix has 65536 original ordered records and five repetitions per format. Every typed
value and actual full exported CSV byte matches the production view. Archive bytes include schema,
manifest, framing and footer. CPU includes Initialize/Record/Finalize/publication/Release, excluding
private typed input loading. Process RSS includes that input and is reported separately.

| Family | Format | Archive B | Median replay CPU s | Peak process RSS KiB |
| --- | --- | ---: | ---: | ---: |
| Port | CSV | 1590205 | 0.006676 | 22988 |
| Port | v1 | 746936 | 0.004343 | 23348 |
| Port | v3 | 333243 | 0.003954 | 23448 |
| Queue | CSV | 3362176 | 0.010935 | 31936 |
| Queue | v1 | 2844682 | 0.008656 | 32152 |
| Queue | v3 | 584585 | 0.006890 | 32088 |

These bounded descriptive CPU results compare with v1, not the formal QueueBatch control. They do
not replace the planned repeated whole-simulation test. Initial pre-review results remain separately
named; the table uses only the final implementation.

Five repetitions of each single-row and257-row high-entropy case explicitly selected raw singleton
frames. Time extremes force legal delta/constant boundaries, preserving the original values.

| Case | v1 B | v3 B | v1 median CPU s | v3 median CPU s |
| --- | ---: | ---: | ---: | ---: |
| Port single | 8608 | 9729 | 0.000086 | 0.000076 |
| Port entropy | 15116 | 16749 | 0.000096 | 0.000160 |
| Queue single | 8736 | 9857 | 0.000063 | 0.000079 |
| Queue entropy | 47251 | 48884 | 0.000130 | 0.000234 |

Space grows because even raw frames pay the explicit envelope and larger descriptor. High-entropy
CPU also grows; these negative results are part of the record. All five output directories and
timing IDs are required before acceptance.

Validation: 49 old tests characterized the field-adapter extraction before new callers; final56
Python tests,20 reference-doc tests, runner checks, writer/recorder/four batch tests, full ON build,
isolated OFF build/link, CSV smoke and explicit unsupported-PB failure pass. The old reader rejects
3/3. Tests cover whole-block bad-tail rejection, raw/columns, presence/zero, Unicode, extremes,
oversized singleton, multi-stream owner/FD pressure, filters/quota suffix validation, early close,
recovery/staging and write/flush/close/manifest failure latching. Pressure peak process RSS39356KiB
is distinct from buffer accounting. All heavy command trees held the shared resource lock.

Independent [reviews](review.md) identified and verified fixes for replay completeness and temporary
allocation admission. The repeated-label regression failed at143438B under a65536B budget before
the fix, then passed. Other retained failed attempts include a test-fixture duplicate directory,
missing test macro, expected pinned-FD exhaustion and an initially incorrect input-capacity estimate.
No historical input or threshold was changed to pass.

[Provenance](provenance.json) and [inventory](inventory.json) hash the source patches, code,
library, descriptor and compact evidence. `source-snapshot.tar.gz` reconstructs main/tools changes
from the stated bases. `evidence.tar.gz` contains exact command logs/ledger and final first-run
Port/Queue raw archives, real CSVs, typed inputs and expected views. Development3/3 is not yet a
frozen historical contract. Large repeated outputs remain new-only under
`.scratch/protobuf-all-family-batch/`; the control checkout and old evidence stay read-only.
