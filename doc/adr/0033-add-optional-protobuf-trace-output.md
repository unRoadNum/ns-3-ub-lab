# Add optional Protobuf trace output

Status: Accepted. On 2026-11-01 the user confirmed the consolidated architecture, script
locations, code structure, and acceptance direction, and authorized the formal specification
and repository-local tickets. Routine interface and implementation details are delegated to
engineering judgment. Implementation and performance validation have not started.
References below to remaining design work identify engineering follow-through, not additional
user approval gates; they do not imply that compatibility or performance has already been proven.

OpenUSim needs lower host execution time and smaller trace files while retaining the
information available to existing analysis. Add explicitly selectable Protobuf trace output
alongside the current writer, preserving the recorded events and their meanings. Development
and performance comparisons use the current `codex/trace-optimization` baseline; other
experimental formats are outside this design.

The first version covers all existing structured raw trace families, including task, packet,
path, port, queue, flow-control, congestion-control, TP debug, lifecycle, and reliable-rerouting
event records. Scope follows the role of an output, not whether it is under `runlog/` or
`output/`. Existing collection controls, plain-text logs, canonical results, and statistical
report formats remain unchanged.

Concentrate Protobuf raw traces in the case's `runlog/protobuf/` directory, using `.pbtrace`
extensions and existing basenames and trace-family/node/port divisions. Keep the shared
descriptor snapshot there as `schema.pb`. Move the Protobuf representation of the two raw
reliable-rerouting event files into this same directory, including
`reliable_rerouting.pbtrace` and `reliable_rerouting_occupancy_events.pbtrace`. CSV mode retains
its existing paths, as do ordinary logs, canonical outputs, and statistical reports. Keeping
raw traces and their required snapshot together supports archiving; statistics may still need
external inputs such as `traffic.csv`. Export layout is defined below;
MPI directory coordination remains under design.

After configuration and requested-format capability checks pass, prepare a new run by retaining
the existing removal/recreation of `runlog/`, including its Protobuf subdirectory, and additionally
removing only the two known raw outputs `output/reliable_rerouting.csv` and
`output/reliable_rerouting_occupancy_events.csv`. Apply this to either selected format so a run
with no corresponding new events does not retain earlier raw records as current evidence.
Do not clear all of `output/`: keep statistical reports, occupancy summaries, canonical outputs,
and other files. This policy belongs to starting a new run, not to offline analysis. MPI
coordination, cleanup failure propagation, and precise integration remain under design; it is
not an atomic transaction over the entire preparation process.

Require a shared result directory across MPI ranks for Protobuf trace in the first version.
Rank 0 prepares directories, performs the agreed cleanup, and writes the one shared schema
snapshot. Ranks start recording only after preparation is confirmed successful; preparation
failure stops the participating ranks. Each process still encodes and writes the trace files
it owns, without forwarding all events to rank 0. Do not add machine-local output directories
and post-run collection/snapshot consolidation in the first version. Shared-directory detection,
cross-rank configuration/schema consistency, and failure propagation mechanisms remain to be
specified.

For MPI Protobuf output, partition raw files into `runlog/protobuf/rank_0/`, `rank_1/`, and so on.
Each rank writes only its own directory, retaining the existing basenames and family/node/port
divisions within it. Keep the single shared `schema.pb` in the parent Protobuf directory, and
have readers discover the rank shards and use that snapshot. Local single-process output keeps
the previously agreed flat layout; this choice does not change legacy CSV paths. It does not
add event fields or promise cross-rank global ordering or deduplication. Header ownership,
existing lifecycle suffix treatment, export path collisions, and aggregation order remain open.

Retain the existing automatic-analysis switch for MPI Protobuf runs. When enabled, start one
case-level analysis on rank 0 only after every rank has successfully finalized its traces;
read all rank shards and produce one set of the existing statistical reports. Other ranks do
not launch duplicate analysis. If any rank fails finalization, do not start ordinary complete
analysis or automatically publish partial reports. With automatic analysis disabled, collect
only and allow later manual analysis through the same offline interface. Recovery remains
explicit. Confirm all-rank finalization while the simulation communicator is still available;
precise synchronization, analysis placement relative to runtime shutdown, and failure exit
propagation remain to be specified.

Add a run-level inventory at successful finalization, listing participating ranks and expected
trace files so offline analysis can detect entirely missing files or rank shards. Represent
ranks with no events explicitly. Derive the inventory from managed stream/file state rather
than updating it for every event; for MPI, rank 0 writes it after gathering rank information.
Ordinary complete-case Protobuf analysis checks the inventory and file set as well as each
required file's versions, structure, and end information. A missing inventory or listed file
cannot establish a complete case. Single-file validation remains possible without proving
whole-case completeness; explicit recovery does not require or fabricate a success inventory.
Do not require one for historical CSV/text inputs. This adds no payload checksum and does not
prove simulation-task completion or durable storage. Include its file-count-dependent costs
in performance evaluation. Exact fields, snapshot identity, and export interfaces remain under
design.

For ordinary complete-case Protobuf analysis, reject unlisted `.pbtrace` files in the input
trace directory scope and report their paths. Do not merge them or continue after merely
warning and ignoring them. Listed-but-missing files remain errors. Documentation, exported CSV,
and temporary inventory files do not trigger this rule simply because they are absent from
the raw-trace inventory. Do not delete or repair inputs automatically. The single-file API
continues to validate only its selected file. Precise enumeration scope remains to be specified;
explicit subset-export validation is defined below.

Do not add a per-execution `run_id` in the first version. Do not generate or distribute such
an identifier or store it in the inventory and file headers. Retain file-set, supported-version,
matching-schema, structural, and normal-end checks. Accept that these cannot reliably detect
replacement by a same-named, structurally valid file from another run using the same format.
The schema snapshot identity remains required to associate files with their field definitions;
it is not evidence that files came from the same execution.

Encode the inventory as JSON at `runlog/protobuf/manifest.json`, alongside the shared
`schema.pb`. This makes the rank/file list directly inspectable and readable with Python's
standard library; business records remain Protobuf. Generate the inventory once at normal
finalization, outside per-event encoding. The C++ writer must correctly escape JSON strings;
existing fixed-metadata JSON rendering is not a general escaping implementation. Exact inventory
fields remain under design.

Version the inventory's public structure and whole-set completeness rules as part of the existing
container contract, without a separate manifest version. Such contract changes advance the
container version even when individual `.pbtrace` byte layouts do not change. Per-run values such
as ranks, filenames, and file counts do not advance format versions. Keep the initial schema 1 /
container 1 pair and the explicitly validated pair-based reader support policy. This reduces
independent version dimensions at the cost of coupling inventory evolution to container versions.
Precise version fields and consistency checks between inventory and file headers remain open.

Publish the inventory by writing a temporary file in the same directory after all participating
processes have successfully finalized their traces and file information has been collected.
Check writing, flushing, and closing before renaming it to `manifest.json`. Only after successful
publication may the complete trace set be reported finalized and enabled ordinary automatic
analysis start. Report write, close, or rename failures; readers do not treat temporary files as
the official inventory. A published inventory still requires parsing, version, and file-set
checks. This is not an atomic transaction over all trace files and adds no fsync or power-loss
durability guarantee. Temporary naming, interfaces, failure cleanup, and MPI publication-status
propagation remain to be specified.

For case-level analysis, auto-select the input format only when one raw-trace source is
unambiguous. If both Protobuf and legacy raw traces are present, report ambiguity and require
an explicit format choice. Read only the selected representation for the whole analysis command;
do not merge representations or fill missing families/files from the other format. Statistical
CSV reports, traffic inputs, and ordinary logs are not competing raw-trace sources. The standard
runner may pass its already selected run format directly, without asking the user again.
Protobuf version, snapshot, and structural failures remain errors, not reasons to fall back to
legacy data. Preserve existing priority rules within historical CSV/text/gzip inputs. Exact
CLI/API parameters and discovery rules for empty or incomplete input sets remain under design.

Define a separate Protobuf record message for each existing trace family and identify the file's
record type in its header. Encode business records directly as that message rather than wrapping
every record in a common Event/oneof envelope. Retain the existing split by trace family, node,
and port; define the messages in the agreed authoritative `.proto`. Record type does not replace
event values: a port record still distinguishes Port Tx from Port Rx. Exact names, field numbers,
type identifiers, and framing encodings remain under design.

Use a file header followed by individually length-delimited Protobuf records and explicit end
information, without a further outer block containing batches of records in the first version.
Keep byte-budgeted in-memory buffering and batched file writes; on-disk record framing does not
require one I/O operation or flush per event. Recovery retains a continuous prefix of complete
records and stops at the first detectable structural error or truncation. Length encoding, record
size limits, end-information discrimination, and counts remain to be specified; end information
must not be confused with a valid empty Protobuf message.

Separate C++ trace responsibilities into dedicated files within the existing unified-bus
module. Existing collection callbacks supply field values; the encoding layer selects CSV
or Protobuf; both reuse buffering and file management extracted from the current writer.
Select the representation before constructing CSV strings so the Protobuf path avoids that
formatting work. Keep Protobuf dependencies inside its implementation, leaving collection
interfaces and the existing format buildable without Protobuf. This requires moving part of
the existing writer and validating that CSV behavior is preserved.

Place these C++ sources under `src/unified-bus/model/trace/`: `ub-trace-records.h` for
format-independent records, and `ub-trace-recorder`, `ub-trace-csv`, `ub-trace-protobuf`,
and `ub-trace-writer` header/source pairs for entry-point coordination, CSV encoding,
Protobuf encoding/container/snapshot handling, and shared buffered byte writing respectively.
Keep the schema at `src/unified-bus/proto/ub-trace.proto`, and integrate through the existing
module CMake file. Generate `.pb.h/.pb.cc` and the descriptor into the build directory;
do not commit generated bindings into the source tree. Reuse existing lifecycle record types
where suitable. Exact interface signatures remain under discussion.

Have `UbUtils` own an independent recorder instance for the current simulation in each process,
with thin forwarding from collection callbacks and the existing initialization/teardown entry
points. Move encoding, buffering, and file state into the agreed trace modules. Clear run state
at teardown rather than reusing it across simulations. Do not require passing recorder references
through every protocol object in the first version. The recorder itself must also be independently
constructible for tests. Precise initialization, producer shutdown, and stale-handle behavior remain
under design.

Have `UbUtils` resolve existing simulator configuration and explicitly supply the recorder's
configuration at initialization. Include the output root, selected representation, and writer
buffer/file-count limits in a configuration object, provisionally named `TraceConfig`. The
recorder and writer do not obtain these settings by reading `GlobalValue` themselves. An instance
uses its supplied run configuration, and tests can provide temporary paths and small limits
without mutating simulator globals. Existing collection gates retain their meanings. Supplying
configuration early does not require eagerly creating stream files or allocating their buffers.
Exact fields, declaration placement, and construction/initialization signatures remain open.

Use a two-step collection interface: obtain a stream handle from its trace family and existing
ownership fields, then submit named records through that handle. Let the recorder coordinate
file paths and format selection rather than having collection callbacks construct filenames.
Call sites may cache handles for reuse; a handle does not require keeping its file descriptor
open. Existing callbacks without a place to retain a handle may resolve a structured stream key
through the thin `UbUtils` adapter. This does not require passing the recorder through protocol
objects or establish that every call site's lookup has been eliminated. Concrete names,
stale-handle checks, and concurrency details remain under design.

Constrain stream handles by record family so submitting a task record to a port stream, for
example, fails at compile time. Express this in the Protobuf-independent collection interface
used by both CSV and Protobuf; the underlying writer continues to receive encoded bytes.
`TraceHandle<PortRecord>` is illustrative rather than a finalized signature. Record-family
type safety does not replace runtime checks for recorder ownership and stale handles, nor
does it establish that individual field values are correct.

Encode synchronously when a record is submitted, and buffer the resulting bytes in the shared
writer. Once submission returns, the caller may release or reuse the input record and its
referenced data. Do not retain a separate queue of raw records for later batch encoding in
the first version. Reuse byte-based buffering limits and batched file writes; immediate
encoding does not imply a file flush for every record. Concurrent encoder reuse and finalization
details remain to be specified.

Write Protobuf normal-end markers only through explicit finalization. The normal `UbUtils`
teardown path invokes the recorder's finalization after the last teardown records have been
produced, drains buffered bytes, writes end markers, and closes files. Ordinary flushes and
temporary closes for file-descriptor management do not end a logical trace. Object destruction
and exceptional cleanup release resources without implicitly finalizing or adding normal-end
markers to unfinished traces. Finalization does not establish completion of all simulated tasks;
the I/O error-reporting responsibility is defined below and concrete interfaces remain open.

Require the caller to quiesce trace producers before finalization. Normal operation continues
to support concurrent recording. Stop new event production, wait for all outstanding record
submissions to return, emit the existing final teardown records, and then call `Finalize()`
exclusively. Finalization must not race with record submission or acquisition of new streams;
no further records for that run are accepted once finalization begins. The first version does
not add recorder-managed concurrent shutdown and submitter draining. Violations of this
precondition are not promised full race recovery; precise state checks and lifecycle integration
remain to be specified. This restriction does not turn normal recording into a single-threaded API.

Make sequential finalization calls after successful completion harmless: return without
further file operations, duplicate end markers, reopened files, or repeated teardown records.
The first finalization is successful only after its required writes, flushes, and closes all
succeed. A failed attempt must not become successful through a repeated call or destruction;
do not automatically retry by appending normal-end information. This does not allow concurrent
finalization or restore record submission through old handles. The `UbUtils` cleanup integration
must also avoid re-emitting teardown records on repeated cleanup. Cleanup before initialization,
concrete error return types, and resource release after failure remain to be specified.

Have the new C++ recorder/writer return explicit errors and enter a failed state on trace I/O
failure. The `UbUtils`/runner integration reports the error and terminates the current run;
the low-level module does not itself decide process termination. Directory creation, opening,
writing, flushing, and closing failures must not be ignored, converted into success, or followed
by publishing a success inventory. The thin `UbUtils` adapter must check results rather than
requiring error plumbing through every protocol object. This permits direct failure-state tests
of the independent module and keeps single-process/MPI termination policy in the integration
layer that knows the runtime environment. Return types, concurrent failure handling, MTP/MPI
notification and termination, precise cleanup integration, and non-I/O error treatment remain
under design.

After a recorder fails due to I/O, do not actively drain its remaining application-managed byte
buffers, including buffers for other files. Once resource release is safe, discard unsubmitted
buffers and best-effort close files, without adding normal-end information or a success inventory.
Accept loss of unsubmitted records; already written structurally complete prefixes remain candidates
for explicit recovery. Closing a standard stream may itself flush its internal buffering, so this
does not promise zero cleanup I/O. Do not destroy state still referenced by in-flight submissions;
emergency termination does not guarantee completion of cleanup. The concrete termination path
remains to be designed.

Use upper-layer fail-fast termination for trace I/O errors during simulation in the first version.
Exit a local run as failed; for MPI, have the integration trigger failure termination of the
current simulation job rather than waiting for every rank to finish normal `Finalize()`.
Do not publish a success inventory or start ordinary automatic analysis. Do not promise complete
resource cleanup on this path or drain application-managed buffers. The recorder/writer still
only reports errors, and normal finalization/all-rank-success analysis remains unchanged.
Actual MPI termination calls must respect provided thread support; do not assume arbitrary
worker-thread calls are safe or raise MPI thread requirements solely because of this choice.
Concrete termination mechanisms and preparation/finalization-stage error paths remain to
be specified.

Keep the runtime-aware trace failure handler in the existing
`src/unified-bus/examples/ub-case-runner.cc`, and register it with `UbUtils` before trace use.
Place registration and thin dispatch in the existing `ub-utils.h/.cc`: recorder/writer returns
an error, `UbUtils` checks it, and the runner-provided handler applies the selected fail-fast
policy. Do not pass this termination handler into the standalone recorder/writer or through
protocol objects, or add a source file just for this hook. Registration lifetime, nonstandard
entry points, and a returning-handler fallback are engineering details to resolve. Callback
injection alone does not establish MPI thread safety or successful whole-job termination;
the actual mechanism must be validated.

Protobuf is an optional build dependency. Environments without it must still build and run
the existing trace path. Requesting Protobuf output from a build without that capability fails
before simulation starts, with instructions to select the existing format or rebuild; it does
not silently or automatically fall back. This avoids an unexpected output format and misleading
performance comparisons. The first version does not promise that a Protobuf-enabled binary
can start on a different machine without its required runtime libraries.

Make Protobuf build support explicitly opt-in and disabled on initial configuration, rather
than automatically enabled when dependencies are discovered. With support disabled, this feature
does not discover or link Protobuf or run message/snapshot generation. With support explicitly
enabled, missing or mismatched required dependencies fail configuration. Building the capability
does not change the runtime default: runs still select the existing CSV representation unless
Protobuf output is explicitly requested. Exact option and parameter names remain under design.

Use an installed or explicitly located Protobuf toolchain and generate bindings during the
build, checking that the compiler and C++ library are compatible with the selected generator
requirements. Do not automatically download dependencies by default. Supported versions must
be documented and validated rather than accepting every discoverable installation.

Use the standard Protobuf lite C++ runtime (`libprotobuf-lite`) with the corresponding generated
message mode for the writer. The writer uses named field access and serialization, while the
schema snapshot is generated during the build and embedded as bytes; it does not require C++
runtime reflection. Python retains its protobuf runtime and archived-descriptor reading path.
This choice reduces the required C++ library footprint; it is not evidence of faster encoding or
smaller trace records. Supported paired toolchains, package availability, linkage choices, and
end-to-end validation still need to be established.

Keep the authoritative `.proto` definitions in the simulator's main repository under version
control. Review schema and producer changes together, and generate code and schema snapshots
from those same definitions. The first version does not introduce a separately published schema
package or a second manually maintained field definition in the analysis tools.

Generate the descriptor snapshot from the authoritative `.proto` during the build and embed
its bytes automatically in the Protobuf-enabled simulator binary/module library. A run using
Protobuf output writes one copy into its results, shared by the trace files as agreed. Deployment
does not require a separate descriptor file, and simulation does not locate source `.proto` files
or invoke `protoc`. Keep message generation and the embedded snapshot tied to the same build
inputs. Generated embedding artifacts stay in the build directory, and builds without Protobuf
do not depend on that generation step. This adds one snapshot to the binary and an embedding
step to the build. Place the embedding helper at
`src/unified-bus/cmake/embed-trace-schema.cmake`, called by the existing module CMake file when
Protobuf support is enabled. It converts the generated descriptor's raw bytes into a C++ byte
array resource in the build directory, without parsing or independently defining the schema.
It does not depend on the analysis tools submodule or the Python protobuf package. Precise
generation rules, output resource interfaces, snapshot identity, and MPI
publication coordination remain under design.

Keep new Python reading, CSV export, and recovery code in the existing tools submodule at
`scratch/ns-3-ub-tools/trace_analysis/`, exposed through the `ub_tools.py trace` command group.
Share the read layer with the existing statistical tools. Add `records.py` for Protobuf-independent
record views, stream metadata, and reading status; `reader.py` for discovery and format dispatch;
`legacy_reader.py` for current CSV/text/gzip reading; and `protobuf_reader.py` for version,
container, snapshot, decoding, and completion checks. Keep these three reader modules separate.
Add `export_trace.py` for filtered CSV rendering and explicit recovery export, using the same
reader rather than a separate permissive decoder. Keep `api.py` as the orchestration entry,
preserve metric/report logic in `task_statistics.py` and `cal_throughput.py`, and route the
legacy `parse_trace.py` entry through the shared analysis path used by the CLI. The common
record view must retain numeric values, missing values, and original time precision.

Provide a documented public Python reading API with examples in the first version, and maintain
its interface compatibility for user-written analysis scripts. The CLI, existing statistics,
and custom scripts share the reading layer, including version checks and decoding; callers do
not need to operate on Protobuf message types. Return a common record object with stream metadata
separate from a named-field dictionary, rather than a separate public Python class for every
trace family. CSV and Protobuf adapters expose the same record form using existing field names,
numeric values, labels, arrays, and `None` for missing values, retaining original time precision
and units. Keep file-owner metadata distinct from event source/destination fields. Field names
and value types remain defined contracts; a dictionary does not introduce a second independently
maintained wire schema. Concrete interfaces, status types, and new command syntax
remain to be agreed before the implementation specification is finalized.

Read incrementally and check as records are consumed, rather than requiring a full validation
pass before a second reading pass. Check version and schema support before delivering event
records. For Protobuf, confirm normal file closure only after reaching the end and passing
the structural and end-marker checks; publish formal statistics only after their input checks
succeed. Earlier records may support provisional computation. A caller stopping early leaves
the input not fully checked, which establishes neither completeness nor corruption. Closing
the reader releases resources without implicitly scanning the rest of a large file; further
checking must be explicit. Historical CSV/text files retain their existing reading behavior;
reaching EOF does not prove normal closure because those formats lack the new end marker.
Precise status types remain under design.

Provide an explicit `validate_remaining()` method on the reader. It continues checking from
the current position to the end and returns the final status, without delivering those remaining
records to the caller's analysis or rescanning the already checked prefix. In ordinary mode,
checking failures raise exceptions. Exhausting the normal iterator already performs the checks;
calling the method after successful exhaustion does not scan again. This validates the input,
not the coverage of the caller's analysis: it does not calculate results for records that the
caller chose not to process. Closing the reader does not implicitly invoke this method.

Report ordinary Python reading failures with explicit exceptions, rather than relying only on
a returned status that every caller must remember to inspect. Unsupported versions, mismatched
schemas, malformed Protobuf structure, and missing end markers must not look like normal iterator
exhaustion. Callers may catch and handle failures; CLI commands report the affected file and
reason and exit unsuccessfully. Do not swallow these failures in the statistical tools and then
publish results. A deliberate early stop remains not fully checked and is not itself a corruption
error. Explicit recovery retains its separately agreed behavior. Concrete exception classes and
available diagnostic location fields remain to be specified.

Expose recovery through a separate public Python entry point from ordinary reading, rather
than a recovery flag on that ordinary entry. The names `open_trace` and `open_recovery_trace`
illustrate the boundary; final signatures remain under design. Both use the same underlying
decoder and compatibility checks. Recovery delivers only the structurally complete prefix and
reports its incomplete status and stopping reason; it does not skip damaged regions. Unsupported
versions and missing or mismatched schema snapshots remain errors in recovery mode.

Use the whole statistics or ordinary export command as the result-publication boundary.
Prepare outputs in temporary locations and publish formal results only after all inputs needed
by that command pass their checks and result preparation succeeds. A reading or preparation
failure publishes none of that invocation's formal outputs and leaves previous formal reports
untouched, even when an individual report could already have been computed. Do not implicitly
switch a failed ordinary analysis into recovery mode. CSV export uses the directory publication
choice below; statistical-report publication and detailed I/O failure handling remain under design.
A sequence of file replacements is not a cross-file atomic transaction.
The reader cannot control output files written by custom scripts, so API examples must show
checking success before publishing results.

The Python Protobuf runtime is also optional. Reading existing CSV or text trace formats
must work without it. Reading Protobuf traces or exporting their CSV views requires the
Python package, with a clear diagnostic when it is missing; load Protobuf support only on
paths that need it. The Python reader loads field definitions from the schema snapshot
archived with the simulation output, using a descriptor set that includes required dependencies
and caching the resulting message types per schema. It does not require project-generated
Python bindings, `protoc`, or the matching simulator checkout in the analysis environment.
The tools still maintain compatibility checks, historical metric semantics, and the mapping
back to the existing CSV representation; structural decoding alone does not establish support
for an unknown future format.

Record one selected representation of each trace, and provide on-demand conversion to the
existing CSV representation for inspection and external tools. Routine task and throughput
analysis reads Protobuf directly, preserving existing metric definitions and CSV reports.
CSV export supports selecting trace files, a time range, and a maximum record count, with
full export available when no filters are requested. These are offline view controls and do
not alter collection or existing statistical definitions. Precise CLI and filtering semantics
remain under design, and filtering does not imply indexed access or bypass completion checks.
Automatically materializing a complete raw CSV copy would reintroduce formatting and storage
costs. New analysis tools retain support for historical formats supported by the current
baseline; old tools may explicitly reject unsupported new formats.

For exports that explicitly select one or more trace files, validate only those files and their
matching schema snapshots. Do not require unselected files or a complete run inventory; selected
files and their snapshots may be transferred independently. Each selected file must still pass
supported-version, schema, structural, and normal-end checks. Time/count filters do not remove
the requirement to validate the remainder of each selected file. Describe the selected coverage
and validation scope without claiming whole-case completeness. Failure of any selected file
prevents publication of the ordinary export command's results; truncated inputs still require
explicit recovery. Whole-case analysis and whole-set export retain their inventory and whole-input
checks. Exact CLI parameters, snapshot location, and output-status fields remain open; the status
artifact is defined below.

Require an explicit `--output-dir` for CSV export, using an independent destination rather than
a default case-local export path. Apply the same destination-selection rule to whole-set and
explicit-file exports. Retain source basenames with `.csv` replacing `.pbtrace`; keep local
single-process output flat and retain MPI `rank_0/`, `rank_1/`, and other rank subdirectories.
Do not automatically merge rank shards. Keep exported views separate from original traces.
Collisions between input-to-output mappings and remaining CLI parameters are still under design;
recovery filenames are defined below.

Require a nonexistent or empty destination directory for the new CSV export in the first
version. Reject nonempty destinations before export and ask the caller to select another
directory. Do not append to existing exports, add an export `--overwrite` option, or automatically
clear a directory. Each destination represents one export command, avoiding leftover files when
selection or filters change. Repeated exports require a different directory or user-managed
handling of old results. This does not change existing statistics-command overwrite options.
Retain the agreed preparation/validation-before-publication boundary; directory publication is
defined below and concurrent destination conflict handling remains to be specified.

Publish ordinary and explicit-recovery CSV exports by renaming a whole prepared directory.
Create a temporary sibling directory on the destination filesystem, prepare all CSV files and
`export-info.json` there, finish the required input checks, and successfully write, flush, and
close outputs before renaming the directory to the destination. Do not publish files individually
into the final destination. Expected partial recovery outcomes may be published; undecodable
inputs or preparation failures prevent publication. Keep the nonexistent-or-empty destination
requirement. Existing-empty-directory handling, destination races, temporary cleanup, and exact
error paths remain to be specified and validated on supported filesystems. This adds no fsync,
power-loss durability guarantee, or cross-filesystem transaction.

Store export context in one `export-info.json` at the destination root, prepared and published
with the CSV files. Include sources, filters, exported record counts, validation scope, recovery
status, and stopping reasons for full, filtered, and recovery exports. Distinguish exported
coverage from input validation status. Retain the original CSV headers and data rows without
adding explanatory lines or business columns. Transfer the JSON with exported files to retain
that context. This artifact describes an offline export, does not replace the original run
inventory, and cannot establish unchecked whole-case completeness. Exact fields, status values,
and export-info format versioning remain under design.

Use the `.partial.csv` suffix for a recovered structurally complete prefix from a trace that
did not end normally, retaining the source basename and MPI rank subdirectory. Keep actual
input status and stopping reasons in `export-info.json`; the filename is an additional visible
cue, not a substitute for metadata or input checks. Exports from normally ended files retain
`.csv` when filtered by time, count, or file selection. A file verified as normally ended through
the explicit recovery entry also retains `.csv`, with its actual status recorded. This naming
does not establish that legacy analysis scripts automatically recognize or reject partial views.

Apply a command-wide failure boundary to explicit multi-file recovery when any selected input
cannot meet decoding prerequisites, such as an unsupported version, missing/mismatched schema,
or unrecognizable header. Report the error and publish none of that invocation's outputs; do not
skip the file while publishing the others. The caller may explicitly select a smaller input set
and retry. Detectable record truncation or structural failure within a supported format remains
an expected recovery stop that can produce a structurally complete prefix and `.partial.csv`;
that expected partial outcome alone does not fail the recovery command. Do not bypass version
or schema checks or guess fields. Exact error classes, exit codes, and output I/O failure
handling remain under design.

The first version adds no compression layer beyond Protobuf encoding and introduces no
compression-library dependency. Measure the runtime and disk effects of the encoding and
writer changes against the current CSV baseline before considering additional compression.
Existing reader support for compressed historical CSV or text traces remains available.

Include an explicit recovery mode in the first version. Ordinary analysis reports an
incompletely written trace instead of presenting it as a complete statistical result. Recovery
may export the structurally complete prefix for diagnosis, clearly identifying the output as
incomplete. It still requires supported versions and the matching schema, stops at the first
detectable structural error or truncation, and does not splice records across a gap or promise recovery of
unwritten buffers. Normal completion of trace writing is distinct from completion of all
simulated tasks. The first version checks lengths, structure, and normal-close markers, without
computing content checksums for trace payloads. This reduces computation and storage work but
does not detect all content corruption that remains structurally valid. Recovery must not claim
content integrity beyond those checks. Snapshot identity still associates files with their
matching schema. The concrete layout and delivery of partial-output status remain under design.

The first version accepts only schema/container version combinations explicitly validated
and supported by the analysis tools. Reject unsupported versions with an upgrade diagnostic
before reading event records or producing analysis results, even if the accompanying snapshot
could decode them structurally. Publishing a new schema requires coordinated validation and
an update to the tools' supported versions, while retaining support for official historical
formats. Do not automatically accept unvalidated future extensions based on compatibility claims.

Keep frozen historical compatibility fixtures with the reader in the tools submodule at
`scratch/ns-3-ub-tools/trace_analysis/testdata/protobuf/`, grouped by schema/container version
combination. Retain small representative traces, matching descriptor snapshots, expected CSV
and relevant statistical results, and provenance. Do not regenerate historical inputs with the
current writer on each test run: reader regression checks must not depend on building historical
simulators. Archived descriptors are test inputs, not a second editable schema definition; the
authoritative `.proto` remains in the main repository. Exact fixture coverage and generation
procedures remain to be designed once interfaces and format details are settled.

Version the event schema and file container independently. The schema version describes
fields and their interpretation, while the container version describes file organization,
inventory structure, and whole-set completeness rules. A schema-only addition does not require a version change to an unchanged
container. Keep both separate from the exact snapshot identity and the Protobuf toolchain
version. Use independently increasing integer versions, starting with schema 1 and container 1.
Public changes to field definitions or their interpretation advance the schema version;
changes to file organization, record framing, end semantics, or the inventory contract advance
the container version.
Advance both when both contracts change. Comments, rebuilds under the same contract, and
toolchain-version changes alone do not advance format versions. The concrete supported-version
list and container layout remain under design. Matching a file to its archived snapshot is a separate check from
version support; historical snapshots need not have the same identity as the current source schema.

Archive the actual schema snapshot and version information with Protobuf trace output so
historical field names, types, and enum labels remain available without the matching source
checkout. This does not remove the need to preserve historical analysis semantics. Share one
schema snapshot per simulation run and record its identity in each Protobuf trace file,
avoiding duplicate snapshots across node and port files. Archive or transfer the matching
snapshot with the trace files; individual files do not each embed a complete snapshot.
