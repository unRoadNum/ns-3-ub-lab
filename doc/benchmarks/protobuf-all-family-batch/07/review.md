# Independent reviews

Standards and Spec reviewers independently inspected the uncommitted07 diff against
mainb2171f25f/tools54a23217, including the new buffered/reopen/rank Python fixture. Both were
read-only, ran no builds/tests and made no edits; both returned no actionable findings.
They explicitly treated the unresolved MTP order choice as pending, not a four-mode PASS.

The user then selected option1: retain v3 reception order, document the legacy cross-owner
physical-order exception, and compare formats using common immediate writer chunks. Reviewers
separately rechecked the resulting chunk1 fixture, documentation and runtime lower-bound alignment
(1024→1, default64KiB unchanged, zero still rejected). Final findings are recorded in validation.json.

Root reviewed old active AppendOwned/FlushAll and recorder owner transfer separately. All legacy
branches, headers, LRU/reopen, Release, failure latching and producer-stop requirements are retained.
There is no new packet/protocol oracle, no record sorting, no native offline implementation and
no additional worker MPI call. Every claimed fault passes only after requested operation/rank/thread
is observed. Normal128KiB pressure and small16KiB worker fault instrumentation are separate evidence.

Failed logs and skipped first invocations remain visible. Subsequent selected retries complete
the affected gates without altering failed ledger rows. The complete18-family proof from06 is
retained; four-mode correctness does not substitute for the original64-host08/09 processing and
performance requirements. Defaults remain unchanged until those later gates pass.
