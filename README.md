# Emuella benchmark

A Rust library and CLI for reproducible codec experiments, isolated worker
execution and conservative baseline/candidate timing feedback. Versioned JSON
contracts retain input digests, source/build identities, machine configuration,
applied settings, correctness metrics and every raw timing batch. No hosted
service, asset acquisition or automatic publication is involved.

## Build and verify

Development and normal CI use the exact Rust 1.99.0 pin in
`rust-toolchain.toml`, including the separate workers. The root package's
compatibility floor remains Rust 1.88, checked explicitly with 1.88.0 in CI.
Python 3 is required for corpus tooling tests:

```sh
cargo build --release
sh scripts/check.sh
```

Install the pre-built `cargo-nextest` 0.9.146 release before verification; local
checks require at least that version. CI uses the pinned installer with checksum
verification and no source-build fallback, independently of the tested Rust
toolchain. Ordinary Rust tests use Nextest; Cargo runs doctests separately.
The existing locked Rust 1.88.0 compilation lane also executes root tests and
doctests with that compiler. No compiler or dependency pin changes are required.

Each test selection retains a fresh JUnit report and `invocation.json` under
`target/nextest/CONFIGURATION-*/`, including local canonical checks. Set
`EMUELLA_NEXTEST_REPORT_DIR` to an external report directory when needed. Report
location is independent of `CARGO_TARGET_DIR` and `--target-dir`; those select
build artefacts only. Previous reports survive subsequent invocations, and a
failed invocation never reuses an earlier report. CI uploads each job's reports
on success or failure. The configuration gives five-second slow-test warnings,
zero retries and no hard timeout; CI continues through test failures.

The root package has no sibling codec dependency. Codec workers are separately
built adapters; see [worker documentation](docs/workers.md). Tests use a
project-authored synthetic protocol worker and require no external corpus.

## Run an experiment

```sh
emuella-benchmark run experiment.json worker.json new-run-directory
emuella-benchmark pair experiment.json baseline-worker.json candidate-worker.json new-pair-directory
emuella-benchmark compare new-pair-directory/baseline new-pair-directory/candidate --json
emuella-benchmark report new-pair-directory/baseline new-pair-directory/candidate comparison.html
emuella-benchmark points run-a run-b factual-points.json
emuella-benchmark series factual-series.html run-a run-b
emuella-benchmark diagnose experiment.json worker.json case-id new-diagnostic-directory
```

Output directories must not already exist. The manifest records intent; each
batch records its request, response and logs; `run.json` is written only after
completion and final identity checks. Interrupted runs remain incomplete evidence
and cannot be silently consumed as completed runs. No pixels appear in JSON or
HTML reports. Worker logs may contain adapter diagnostics: workers must not print
pixel payloads or secrets.

[Composed journeys](docs/composed-journeys.md) separately admit persistent application/cache/GPU traces.
[Protocol](docs/protocol.md) defines the JSON fields and measurement contract.
[Comparison methodology](docs/comparisons.md) explains uncertainty and verdicts.
[Multi-run series](docs/series.md) describes factual rate/distortion and progress extracts.
[Vertical wavelet probe](docs/wavelet-probe.md) exercises 8-bit and 12-bit synthetic profiles in a separate Linux executable.
[Controlled measurement stability](docs/measurement-stability.md) supplies an opt-in, reservation-gated identical-binary protocol.
[Balanced production A/A results](docs/balanced-measurement-stability-results.md) retain the completed twelve-session precision finding and its limits.
[Corpus integration](docs/corpus.md) describes runtime catalogue identities.
[Refreshed Emuella–OpenJPEG results](docs/openjpeg-refresh-results.md) compare matched classic profiles and CPU budgets.
[Packed encoder qualification](docs/classic-encoder-kernel-results.md) compares the retained reference with the qualified encoder and a fresh OpenJPEG anchor.
[Finite forward 5/3 v2 result](docs/classic-forward53-finite-confirmation-v2.md) records the unresolved critical gate, unchanged production decision and bounded runner.
[Parallel forward 5/3 dispatch result](docs/classic-forward53-parallel-dispatch.md) records the unresolved serial non-regression gate, source-only archive and unchanged production decision.
[Caller-boundary mechanism experiment](docs/classic-forward53-caller-boundary.md) records the completed three-arm result with no supported intervention benefit and unchanged production.
[Finite entropy result](docs/classic-entropy-hot-loop-results.md) records the rejected decoder decision-path variants and retained independent oracle.
[Retained D2 confirmation](docs/mq-d2-incremental-confirmation-results.md) records its fresh not-selected outcome under the incremental policy.
[Engine-route discovery gap probe](docs/engine-route-gap-probe.md) compares routed decodes with the forced general path on realistic inputs; discovery evidence only.
[Engine-route retirement register](docs/engine-route-retirement.md) freezes the prepared-family confirmation endpoints under decision 0007; a protocol declaration with no observation.
[R11 retirement register](docs/engine-route-p5-retirement.md) freezes the `owned-baseline` confirmation endpoints under decision 0007; a protocol declaration with no observation.
[HT retirement register](docs/engine-route-p6-retirement.md) freezes the HT route (R7, R8 and R14) confirmation endpoints under decision 0007; a protocol declaration with no observation.
[RarePlanes calibration](docs/rareplanes-calibration.md) describes the bounded
full-location real-scene probe.

The CLI returns 0 for timing improvement/equivalence, 2 for regression, 3 for
inconclusive timing and 4 for invalid/not-comparable coverage. Execution errors
return 1. `run` returns 4 if any batch is unsuccessful; `report` returns 0 when the
HTML file is written, regardless of its displayed verdict.

Licensed under Apache-2.0. This repository does not grant rights to external
codecs, corpus assets or standards material.

## Real-codec qualification and calibration

```sh
python3 scripts/build-workers.py --output /path/to/new-worker-build
python3 scripts/qualify.py --benchmark /path/to/emuella-benchmark \
  --workers /path/to/new-worker-build --catalogue /path/to/emuella-testdata \
  --output /path/to/new-qualification
python3 scripts/calibrate.py --benchmark /path/to/emuella-benchmark \
  --test-worker /path/to/protocol-test-worker \
  --experiment /path/to/new-qualification/inputs/experiment.json \
  --output /path/to/new-calibration
```

Worker builds default to the historical release profile with parallel support
and no optional SIMD. Add `--profile perf` for the tuned worker profile or
`--simd` with either profile. See [build provenance and compiler overrides](docs/workers.md).

Qualification requires a clean committed benchmark source (the explicitly labelled
`--allow-dirty-probe` mode is exploratory only). It exercises shared lossless codestreams, native encode/decode,
partial output, threads, lossy measured points, diagnostics and HTJ2K. `--quick`
selects two inputs for the separate real-worker CI job. Qualification retains
unsupported/unattainable lossy points and reports actual coverage; it does not
assert that every requested rate is attainable. Calibration uses explicitly
synthetic timed copy/sleep operations to validate acquisition and verdict paths;
its results are not codec performance measurements. See [calibration evidence](docs/calibration.md).
