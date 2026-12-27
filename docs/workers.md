# Isolated codec workers

The optional `workers/` Cargo workspace links genuine codecs behind the same
request/response contract as any third-party worker. The root measurement library
has no codec dependency. Native workers require Rust compatible with the pinned
Emuella revision, a C compiler, `pkg-config`, and installed OpenJPEG development
headers/library version 2.5 or newer. The supplied build helper targets Linux
(the dependency inventory uses `ldd`). OpenJPH's installed `ojph_compress` and
`ojph_expand` applications must also be discoverable on `PATH`.

```sh
python3 scripts/build-workers.py --output /approved/scratch/build-baseline
```

Choose a new absolute output directory outside the checkout for each build. The
helper snapshots project-owned adapter/core source and the root Rust 1.99.0
toolchain pin, builds release executables by default,
and writes `emuella-worker.json`, `openjpeg-worker.json`, `openjph-worker.json`
and `build-provenance.json`. Pass a worker JSON directly to the harness. Native
OpenJPEG binaries receive an RPATH from the installed pkg-config library path;
unresolved dynamic dependencies fail the build inventory. OpenJPH executable
paths are resolved and bound into the binary at build time; runtime PATH changes
cannot substitute those programs in a helper-built worker.

A different clean Emuella checkout can provide a baseline or candidate:

```sh
python3 scripts/build-workers.py --output /approved/scratch/build-candidate \
  --emuella-source /checkout/emuella-j2k \
  --emuella-revision FULL_COMMIT_SHA \
  --target-dir /approved/scratch/candidate-target
```

The checkout must match the exact requested revision and be clean before and
after building. Cargo overrides and dependency resolution occur in the build
snapshot, leaving the benchmark checkout's lockfile unchanged. The provenance
sidecar records compiler identities, requested profile, observed features,
performance-relevant build flags, every adapter/core source digest and the exact
resolved worker dependency lock. The snapshotted toolchain pin is a source-hash
input; Rust and Cargo identity queries run from that snapshot. Explicit compiler
overrides still take precedence and their actual identities remain attributable.
Definitions bind this sidecar and the actual
runtime shared libraries; OpenJPH also binds both installed CLI executables and
their shared dependencies. Local source paths and executable paths exist only in
runtime manifests, binaries and provenance. Do not commit build snapshots or
runtime result inputs. Use separate target directories for concurrent builds.

Select the worker-owned tuned profile with `--profile perf`, and optionally add
`--simd` to either profile. The four build variants are `--profile release`,
`--profile release --simd`, `--profile perf`, and `--profile perf --simd`.
Omitting both options preserves release compilation without optional SIMD.
The `perf` profile inherits release and requests optimisation level 3, ThinLTO,
one codegen unit and line-table debug information. SIMD forwards to both the
public codec facade and the diagnostic codestream dependency; the core crate,
at the same revision, supplies only the route diagnostics. Parallel support
remains enabled in all four variants; runtime thread budgets remain independent.
Neither option changes codec source or coding settings.

`requested_build` records the selected profile, SIMD switch and use of default
features. The legacy `profile` field is also the requested profile name;
`features` now lists observed Cargo artefact features. `build_observations`
retains the exact Cargo command, configuration-file identities and compiler
artefacts, including each package's resolved features, Cargo-reported profile,
executable path and cache freshness. The helper copies these reported executable
paths, including target-specific paths selected by Cargo configuration.
`build_environment` records relevant compiler, profile, target and native build
overrides. The source snapshot and resolved lock remain part of provenance.

Cargo's JSON artefact profiles do not describe every effective compiler option:
rustflags can override profile values. The bound `cargo-build.jsonl` and verbose
`cargo-build.stderr` retain the observations and ordered commands dispatched by
Cargo, including LTO and codegen arguments when a crate is compiled. Despite its
`.jsonl` suffix, the raw stdout log also retains prefixed build-script output
interleaved by Cargo's verbose mode; only structured Cargo events feed provenance.
Use fresh
target directories for build qualification. Cached (`fresh: true`) artefacts
have no new compiler command, and compiler wrappers can transform dispatched
arguments internally; those internals are not observed. Do not infer a fully
verified effective profile from the requested name or Cargo profile fields
alone. Configuration files are identified by path and digest without copying
potential credentials. These logs and environment values are local build
evidence and may contain machine paths; do not publish them verbatim.

The default Emuella source is revision
`fcc254a54b9f1ca580c66c44a7a076cd952b7205`. Every operation, diagnostic
included, uses the explicit public `emuella_j2k` facade and its option builders.
The codestream crate stays pinned to the same revision for the eight-band
profile and the classic comparison worker.
`parallel` is enabled. Each batch process sizes the process-global Rayon pool
to the requested thread budget and issues every codec call from its ordinary
main thread, never from inside a pool. A call made inside `ThreadPool::install`
meets the codec's nested-call guard, so in an earlier worker, which called the
codec inside a local pool, the guarded parallel paths ran serially at every
budget. Every response records this context in
`diagnostics.execution_context`: `kind`
(`direct_global`), `global_threads` and `caller_in_rayon_pool`. This bounds
available workers, without claiming that every codec route can use all of them. OpenJPEG receives its public thread-budget setting.

## Workloads and capability boundaries

All workers admit unsigned 8-bit or little-endian 16-bit interleaved raw input,
one or three uniformly sampled components, `colour: "native"`, and
`container: "j2k"`. The container declares raw codestreams; decoded output is
always packed interleaved native samples. Decode references must already have the
requested ROI/reduced geometry and semantics. Neither metrics nor workers invent
reduced-resolution reference samples by resizing full output.

The two native workers additionally admit exactly eight unsigned U16_LE bands
for classic lossless D2 full-image operations. Bands are positional native
components: Emuella uses `ColorModel::Unknown`, OpenJPEG uses
`OPJ_CLRSPC_UNSPECIFIED`, and neither applies MCT or infers colour/spectral meaning.
Axes are 4 through 32768 with at most 32 Mi spatial pixels (256 Mi component
samples). The profile is raw Part 1, one full-image tile/tile-part, LRCP, one layer,
unit sampling and reversible 5/3. MSI U8, lossy, HT, ROI/reduction, other component
counts and coding overrides are explicit unsupported workloads. This additive
worker profile does not redefine the codec's broader existing decode admission.
OpenJPH remains limited to the original grey/RGB contract.

| Worker | Boundary | Encode settings | Partial decode |
|---|---|---|---|
| Emuella | `codec_operation` | `coding: classic` or `ht`; lossless `decomposition_levels`; lossy `target_bpp` with exactly two decompositions | Actual public `decode_partial`; the codec's bounded supported profiles apply |
| OpenJPEG | `codec_operation` | `coding: classic`; `decomposition_levels`; lossy `target_bpp` or `compression_ratio` | Actual OpenJPEG reduction and decode-area APIs |
| OpenJPH | `application_journey` | `coding: ht`; `decomposition_levels`; lossy `qstep` | CLI `-skip_res d,d`; ROI is unsupported |

`decomposition_levels` is required explicitly for every encode request, so an
omitted setting cannot select different defaults across adapters.
Lossy Emuella requires a finite positive `target_bpp` exactly representable by its
public `f32` API. OpenJPEG maps target bpp to
`precision * components / target_bpp`, then uses the public encoder's floating
compression-ratio parameter with irreversible coding and one quality layer.
These codecs have different rate controllers: the OpenJPEG value requests a rate
allocation target and is not an Emuella-style strict codestream budget guarantee.
Actual encoded size and distortion must be compared at every point. Explicit
`compression_ratio` and `target_bpp` are mutually exclusive. OpenJPH's `qstep`
is a separate quantisation parameter, never relabelled as a bpp target. Lossless
rate settings and missing lossy rate settings are rejected.

The default profiles use one tile, LRCP and one layer. Emuella
classic RGB automatically applies the reversible colour transform for lossless
coding and the irreversible colour transform for target-rate coding; its public
`EncodeOptions` has no MCT toggle. Emuella greyscale and the bounded HT encoder
profiles use no MCT. OpenJPEG explicitly disables MCT and OpenJPH sets
`-colour_trans false`. Consequently these adapters compare equivalent native
output semantics with different encoder colour-transform policies, not identical
encoding profiles. Interpret compressed size and timing with that difference in
view. Every successful encode response records its effective coding family,
decomposition count and MCT policy in `diagnostics.encode_profile`, including
uninstrumented runs; these are fixed profile facts, not diagnostic measurements. Decode cases accept only the
`coding` setting and the access settings below: decomposition count and rate
are encoder requests and must be removed when constructing a decode case. Unknown parameters, unsupported thread
budgets, incompatible boundaries and unsupported codec profiles return explicit
non-success responses. Malformed inputs, digest changes, incorrect samples and
internal execution failures return `failed`. The pinned Emuella facade flattens
its rate-unattainable errors into three documented error-detail strings; those
exact strings map to `unattainable_rate`, and no other error is reclassified.

### General lossless encoding

The default pin predates the general encoder. To enable that additional
operation, build from clean benchmark and codec checkouts with a fresh target
directory for each arm. For example, the following uses the revision exercised
by the authored CI controls.

```sh
python3 scripts/build-workers.py --general-encode \
  --emuella-source /checkout/emuella-j2k \
  --emuella-revision a1d6ca6993b8c81100dee5b0d72356776cbc7802 \
  --output /approved/scratch/general-worker
```

The helper checks the resolved lock and Cargo's library artefacts against the
requested checkout, including transitive codec crates. It rejects non-local,
duplicate, missing, mixed or cached codec libraries and unexpected features.
The facade, core, codestream and transform require `parallel`. Only those four
follow the optional SIMD switch. The HT crate's `std` support always enables
accelerator SIMD. The sidecar adds `benchmark` (revision and tree),
`resolved_emuella_manifests`, `emuella_worker_sha256` and
`emuella_libraries_sha256`. Check the compiler commands, configuration and
environment separately when qualifying build equivalence.

Use this worker's usual JSON definition with `pair`. Set the case's `threads`
to the requested budget, 1 to 64, and supply every field of `settings`.

```json
{
  "encoder": "general", "coding": "classic", "decomposition_levels": 2,
  "mct": true, "tile_width": 2048, "tile_height": 2048,
  "guard_bits": 2, "bypass": false
}
```

The input is native packed grey or RGB U8 or U16_LE without a separate
reference. Both image and tile grid start at zero. Use positive tile dimensions
and set `mct` to false for greyscale. RGB admits either setting. Classic takes
two guard bits and either no style or selective bypass alone. For HT cleanup
use `"coding": "ht"`, three guard bits and `"bypass": false`. All cases use
reversible 5/3 without quantisation, unit sampling, 64 × 64 code-blocks,
precinct exponents 15, LRCP, one complete layer and one tile-part per tile.
The profile is unrestricted, without overrides, optional markers or extensions.

The ordinary caller prepares borrowed components and passes the explicit
budget through `GeneralEncodeControl::with_max_threads`. Timing surrounds
`encode_general_with`, including its own scoped threads, joins and complete
stream construction. The Rayon pool is still sized for the verification
decode. `diagnostics.encode_profile` reports the public operation, maximum
threads and coding choices. The budget alone establishes no actual parallelism.
Omit `encoder` and all general-only settings to keep using the bounded APIs.
Workers built without the feature reject the new settings.

### Complete Emuella codestreams

Every successful Emuella encode batch records the complete stream SHA-256
and number of verified outputs in `diagnostics.encode_output.sha256` and
`verified_outputs`. Digests must agree across all warm-ups and samples.
Hashing and native verification decode occur outside timing. Compare these
receipts across builds separately from the timing verdict.

`emuella-worker --export-encode CASE NEW_CODESTREAM` runs a single **untimed**
general or bounded classic lossless D2 encode with the case's thread budget.
Supply an encode case without a reference. The worker verifies the input
digest and exact native reconstruction before creating the stream exclusively.
It prints a JSON object with `sha256`, `bytes`, `source_exact` and
`encode_profile`. Use the stream with independent readers or as a fixed input
to both arms of a decode comparison. The earlier `--export-lossless` interface
remains restricted to its single-thread bounded batch.

### Emuella decode accesses

An Emuella decode case may declare `access`; encode cases and the other workers
reject it. Every access delivers the same packed interleaved output, so its
correctness, `output_bytes` and digest compare directly with the headline decode.

| `access` | Timed operation per sample |
|---|---|
| `decode` (default) | `decode`, or `decode_partial` for a region or reduction |
| `decode_into` | Whole-image `decode_into` into caller-owned interleaved storage |
| `decode_into_planar` | Whole-image `decode_into` into caller-owned planar storage, one plane per component; the output is interleaved outside timing for verification |
| `indexed_window_walk` | One `Part1SourceIndex` and one reused `Part1DecodeWorkspace`; for each component in turn, each window is prepared as a one-component request and executed into a freshly allocated plane, then placed in the output |
| `source_window_walk` | As `indexed_window_walk`, but without an index: each window is prepared by `prepare_part1_decode_from_source` over the same source |
| `workspace_window_sequence` | One reused `Part1DecodeWorkspace`; each window is decoded by `decode_partial_into_with_workspace` into a freshly allocated interleaved window, then placed in the output |

The three windowed accesses require an explicit integer `window` from 1 to 65536.
Windows form a grid anchored at the image origin, visited row by row and clipped
at the right and bottom image edges, as the GDAL plugin reads its blocks. The
case's region, or the whole image, must follow that grid: it starts on a window
boundary and each extent is a multiple of `window` unless it reaches the image
edge. `indexed_window_walk` mirrors the plugin's per-band block reads through the
C ABI: one index and workspace for the walk, one prepared request and plane
allocation per window. Construction of the index and workspace is inside every
timed sample, because each sample opens the source afresh. `source_window_walk`
mirrors the plugin's default mode, without `JP2EMUELLA_REQUIRE_SOURCE_INDEX`,
which prepares each block read from the source with no index. `decode_into` and
`decode_into_planar` size their target with `decode_shape` once outside timing
and receive freshly zeroed caller storage before each sample, also outside
timing; the decode call alone is timed. A planar request for whole components
is the one `decode_into` admitted to the direct selective component route (R12)
before codec `2d528c3`; the general path now writes both planar and interleaved
storage directly. Both are whole-image only,
and every access other than `decode` rejects reductions. A missing, misplaced or unaligned access setting is
`unsupported`; a malformed `window` value fails the batch.

The headline `decode` access, alone, also accepts `max_quality_layers`, an
integer from 1 to 65535. The worker passes it as the quality-layer limit of
`decode` or `decode_partial`, and of the route diagnostic below, so a case
reaches a codec's layer-limited dispatch; the declared output and reference
must be those of the limited decode. Any other access, and an encode, reject
it as `unsupported`; a malformed value fails the batch.

A one-component image also accepts `planar_component`, whose only value is the
integer 0. The worker then selects component zero in planar storage, as a
single-band block reader does, for a region or reduced `decode` and for every
window of `workspace_window_sequence`, including the route diagnostics below.
The delivered samples are the same. Before codec `85fc6c0` only this request
shape reached the codec's profile-scoped partial route for irreversible HT
(R14); the general path now serves it. Every other use is `unsupported`; a
malformed value fails the batch.

Every successful Emuella decode response records
`diagnostics.decode_output`: the access, the SHA-256 of the decoded output, the
number of outputs it covers and `headline_verified`. All warm-up and measured
outputs of a batch must have the same digest. For any access other than `decode`
the worker then runs the headline `decode` of the same case once, after the
samples and outside timing, and fails the batch unless its digest matches. One
case passes without that check: a lossless `indexed_window_walk` or
`source_window_walk` whose headline `decode` is unsupported, because a
source-backed walk can serve a stream that the same codec's partial decode
refuses. The response then records `headline_verified: false` and the reason in
`headline_refusal`, and a diagnostic request omits the route observations. The
outputs of that batch have still matched the reference exactly. The digest is a
bit-identity receipt across batches and builds: the
[fixed-pair runner](comparisons.md#fixed-pair-protocols) compares it across both
sides of a pair. It identifies decoded samples that the response never carries.

### Derivative partial references

`emuella-worker --export-reference CASE NEW_REFERENCE` writes the reference
that a `decode` endpoint compares against, when no approved product holds one.
`CASE` is a JSON decode case in the request's case form; the worker validates
it as a decode of a declared input with no reference, native colour, a `j2k`
container, the `decode` access and one of two requests: a lossless `classic`
region or reduction, or a lossy `ht` decode of the whole image, a region or a
reduction, optionally with `planar_component`. It refuses any other case before
it writes. The worker checks the input as a batch does (codestream
validation, the declared geometry and the coding), then decodes the request
through `SourceDecoder`, which serves every request on the general Part 1 path
alone, and checks the declared output geometry. It also runs the routed
`decode` or `decode_partial` of the same request, whose output is compared and discarded. It then creates
`NEW_REFERENCE` exclusively, leaving any existing path untouched, writes the
general path's output and prints one JSON summary: the reference's SHA-256 and
size, the general path, the route that the routed call took and whether its
output is identical. A routed mismatch is reported, not refused, so the
caller decides; the reference is always the general path's output.
[`retirement_register.py references`](engine-route-retirement.md) and
[`retirement_register.py ht`](engine-route-p6-retirement.md) drive this entry
point for the retirement registers; it is not part of a timed batch.

### Derivative HT inputs

`emuella-worker --export-ht CASE NEW_CODESTREAM` writes the HT codestream of one
`ht` encode case, when no approved product holds one. `CASE` is a JSON encode
case in the request's case form, with no reference, `decomposition_levels` and,
for a lossy stream, `target_bpp`, as an encode batch declares them. The worker
refuses any other case before it writes. It checks the source's declared
SHA-256, encodes it, decodes the stream with the headline `decode` and compares
the result with the source: a lossless stream must reproduce it exactly, and a
lossy one must reach the case's `minimum_psnr_db`. It then creates
`NEW_CODESTREAM` exclusively and prints one JSON summary: the stream's SHA-256
and size, whether it is exact, its PSNR and the route of the checking decode.
[`retirement_register.py ht`](engine-route-p6-retirement.md) drives this entry
point; it is not part of a timed batch.

### Generated inputs

`emuella-worker --export-generated CASE NEW_CODESTREAM NEW_REFERENCE` writes a
project-authored input and the region reference that windowed endpoints compare
against, for an image that no catalogued product supplies. `CASE` is a JSON
decode case in the request's case form: lossless, native colour, a `j2k`
container, `classic` coding and no other setting, one unsigned 16-bit
component, an output region and no reference. Its input's provenance names the
`recipe`, which must be the one this worker holds, and the `layout`,
`tiles-1024` or `precincts-1024`. The worker refuses any other case before it
writes. It encodes the recipe's scene over the declared geometry, decodes the
whole image and the region through `prepare_part1_decode_from_source`, and
requires both to equal the scene. It then creates both files exclusively and
prints one JSON summary of their SHA-256 and sizes. The case's declared input
digest is not checked, because the stream does not exist yet; the caller
compares it with the summary.
[`retirement_register.py generate`](engine-route-retirement.md) drives this
entry point; it is not part of a timed batch.

OpenJPH supports exactly one requested thread because this CLI exposes no thread
budget control. Its worker requires an existing explicitly authorised derivative
store through `EMUELLA_BENCHMARK_DERIVATIVE_STORE`. Set this only when the input's
existing rights permit these PNM/codestream derivatives in that store. The worker
exclusively creates a randomly named private batch directory there and removes
only that owned directory afterwards. An existing path is never adopted for
cleanup; a name collision cannot delete its contents.
Project-authored inputs need no external corpus; protected inputs require the
applicable existing authority. No payload or external program output enters the
JSON response or public evidence.

## Measurement and diagnostics

Every native timed call includes codec creation/allocation and complete requested
output production. Decode layout conversion and OpenJPEG sample packing are
inside the timer; file reads, input digest checks, reference loading, metric
calculation and encode verification decodes are outside it. Inputs are loaded
once per fresh process batch. No prepared context or reusable scratch survives
between headline samples. Warmups execute the same operation and are verified;
all measured outputs contribute to aggregate correctness. A single invalid
output invalidates the batch rather than disappearing from its samples.

OpenJPH timing includes process launch, the codec application's IO and output
reading. Every compression or expansion removes its previous output before
launch and requires a newly created regular output file, including verification
expansion. This prevents an exit-zero command that omits output from reusing a
warmup result. Output cleanup and freshness checks are included in the relevant
application operation timer. Encode also includes raw-to-PNM packing/writing;
verification expansion and its cleanup are outside the encoder timer. Decode
stages the warm codestream before sampling and reads/validates each generated
PNM during the timed journey. This boundary is
not comparable with native codec-operation samples.

Native workers report observed Linux `/proc/self/status` `VmHWM` in bytes. This
is the peak RSS of the entire batch process, including setup and verification;
it is not a codec-only peak allocation measurement. The headline cross-check
of a non-default decode access runs after RSS is read, so it never raises the
reported peak. The peak does include the reference, held as 32-bit samples,
and every buffer held for verification after the timed call: a 32-bit
expansion of the output and, for the planar access, an interleaved copy. These
can exceed the codec's own working set and so set the peak, so a peak-RSS
ratio compares whole batch processes, not codec allocations alone. OpenJPH leaves RSS absent
because the wrapper's peak would not measure its codec child.

Diagnostic Emuella requests perform a separate prepared Part 1 decode after the
headline samples through the public facade (`prepare_part1_decode`, then
`execute_prepared_part1_decode` with work counters) and the same thread budget.
The diagnostics record `preparation_ns`, `execution_output_verified` and
`execution_work`: executed code blocks, Tier-1 coefficients, DWT and synthesis
work counters, windowed and full synthesis component tiles, the workspace's
retained heap bytes and `execution_ns`. Diagnostic output is verified against the
headline native decode. Diagnostic decode requests also name the codec's
dispatch route, through the core diagnostic entry points `decode_with_route` and
`decode_partial_with_route` outside timing, among the other diagnostic observations: `headline_route` for
the headline request, whose routed output must match the recorded
`decode_output` digest, and, for a windowed access, `first_window_route` for the
first window of its sequence as an interleaved partial decode. A non-default
access has no route entry point of its own, so these name the route of the
equivalent `decode` or window `decode_partial`, not of the access itself.
For `decode_into_planar`, a diagnostic request also repeats the planar decode
once through `decode_into_with_workspace` with a fresh workspace, outside
timing, checks its digest against `decode_output`, and records
`decode_into_workspace_retained_bytes`. Only a component request decoded on
the general Part 1 path uses that workspace, so a non-zero value shows that the
request took it; before codec `2d528c3` it showed that the request reached R12.
The facade exposes no plan memory, planned parallelism or
preparation phase timings, so these are no longer recorded. Unsupported diagnostic routes include
`diagnostics.unsupported_reason` while retaining the independently valid headline
measurements. If preparation succeeds but diagnostic execution is unsupported,
that reason remains alongside the preparation observations. OpenJPEG and OpenJPH
have no diagnostic instrumentation; both encode and decode diagnostic requests
return an explicit `diagnostics.unsupported_reason` with their separately
verified headline results. Fixed encoder profile facts never count as diagnostic
observations. Diagnostic data never replaces or subdivides the headline sample
vector.

## Verification

```sh
cargo fmt --manifest-path workers/Cargo.toml -- --check
cargo clippy --manifest-path workers/Cargo.toml --all-targets -- -D warnings
python3 scripts/run-nextest.py workers-release --manifest-path workers/Cargo.toml --release
cargo test --manifest-path workers/Cargo.toml --release --doc
```

Install the pre-built Nextest 0.9.146 release as described in the root README.
The runner explicitly loads the root-owned configuration for this independent
Cargo workspace. `workers-release` preserves the documented release selection;
CI uses `workers-ci --manifest-path workers/Cargo.toml --all-targets` and retains
the separately filtered `workers-classic-ci` authored stream regression with
its existing codec path overrides and lockfile restoration. For a local debug
check, use `workers --manifest-path workers/Cargo.toml --all-targets`, followed
by `cargo test --manifest-path workers/Cargo.toml --doc`.

Each selection has its own fresh JUnit report and invocation record in the root
`target/nextest/`, or in `EMUELLA_NEXTEST_REPORT_DIR`. Cargo target-directory
overrides do not move those reports. The test runner does not participate in
identified worker builds or change the build helper's source snapshot,
feature, profile or provenance contracts.

The authored native matrix checks grey/RGB U8/U16 and eight-band U16, two threads,
full-range values and distinct band order, exact round trips,
all-output metric counts, actual RSS, unknown settings, changed input digests,
diagnostic execution/output equivalence and distinct unattainable-rate outcomes.
Native MSI tests also prove Emuella-to-OpenJPEG and OpenJPEG-to-Emuella full-reference
interoperability, reject unsupported requests, and exercise truncated envelopes,
marker lengths, tile-part lengths and coding overrides before timing.
A generated COD-profile regression also checks that classic RGB U8/U16 streams
signal MCT at zero, one and two decomposition levels.
The repository's qualification journey additionally exercises common codestream
decode, independently generated partial references, lossy points and OpenJPH
application journeys. Unsupported profiles remain visible in those results.

OpenJPH fault-injection tests preserve an existing scratch sentinel and simulate
successful commands that stop producing output after warmup, separately for
compression, measured expansion and verification expansion. Diagnostic encode
and decode responses from both external adapters pass the common response
validator with their explicit unsupported capability disposition.
