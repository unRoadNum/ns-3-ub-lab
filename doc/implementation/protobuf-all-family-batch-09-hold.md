# Retain the experiment switch and defer default release

After reviewing the complete matched result, the user selected option2: retain the current
experimental switch and defer default release. No new CPU experiment or optimization batch
is authorized by this choice. Tickets01–08 are complete; ticket09 remains incomplete.

The [measurement record](../benchmarks/protobuf-all-family-batch/09/report.md) is committed
locally as a8a6d9b20. All12logical proofs passed, but allfive formal treatment CPUs were higher:
median264.88→318.39s (+20.20%), while aggregate raw storage fell about9.96%. Queue storage
itself rose17.21–17.22%. These observations do not identify a CPU cause.

CSV remains the project default, ordinary Protobuf remains1/1, and the3/3 experiment selection
stays available. No default-release ON/OFF integration, final schema freeze or ticket09
completion closeout was performed. The original joint CPU/space and losslessness requirements
remain unchanged for any future release work. All raw archives, full logical-proof metadata,
failed attempts and negative results remain at the locations in provenance.

Independent Standards and Spec reviews passed after resolving the delivered metadata auditor's
ignored-scratch dependency with a fresh-root red/green characterization. This decision note
records the user's disposition after measurement; it does not rewrite the frozen evidence.
No push or merge occurred.
