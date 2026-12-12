# Engine-route discovery gap probe

**Discovery evidence only.** This is a diagnostic comparison under
`fixed-pair-discovery/v1`. It carries no acceptance, is never headline
evidence and retires no route. Its purpose is to choose realistic inputs and a
provisional endpoint register for the engine-route retirements, and to show the
size of the gap between each routed decode and the general Part 1 path.

## Method

`scripts/route_gap_probe.py declare --testdata ARTEFACTS OUT` writes the
declaration from the approved stores under one testdata artefacts root. It
hashes each input and reference and changes neither. The register holds one
or more endpoints per consumer operation, each at 1 and 8 workers:

| Operation | Route | Input | Access |
| --- | --- | --- | --- |
| Whole-image classic decode | R11 | Mansfield `94_104001000B823500` PAN16 and RGB8, style 0 | `decode` |
| Whole-image planar `decode_into` | R12 | Mansfield RGB8, style 0 | `decode_into_planar` |
| GDAL-style indexed block walk | R23, indexed | Mansfield RGB16, style 0 | `indexed_window_walk` 256 |
| GDAL-style block walk without an index | R23, non-indexed | Mansfield RGB16, style 0 | `source_window_walk` 256 |
| Classic window sequence | R20 | Mansfield RGB16, style 0 | `workspace_window_sequence` 256 |
| Classic region | R20, region | Mansfield RGB8, style 0 | `decode` of region (1401, 352), 2048×2048 |
| Classic reduction | R20, reduced | Mansfield PAN16, style 0 | `decode` at reduction 1, 2426×1376 |
| Whole-image HT lossy decode | control | SpaceNet Vegas `img1454` HT payload | `decode` |
| HT lossy window sequence | control | SpaceNet Vegas `img1454` HT payload | `workspace_window_sequence` 256 |

The Route column is the route each endpoint is chosen to reach on codec
`main`; the routes each build actually took are measured, not assumed. The
Vegas HT input already routes to the general path on `main`, so its two
endpoints are controls: they reach none of R7, R8 or R14, and no approved
store holds a realistic HT input that does.

The Mansfield streams are from `rareplanes-expanded-v1`, with references from
its `prepared-final` products. The region and reduced endpoints have
derivative references, which no approved product holds; they are read from
`rareplanes-expanded-v1/engine-route-p4-partial-references-v2`, the local
child of that store that the
[P4 retirement register](engine-route-retirement.md) generated under the
programme's settled decision 17. They are the same files, with the same
SHA-256, as that register's. The superseded `-v1` child is never read. The
Vegas payload and its prepared source are from `spacenet-psrgb16-v1`. The lossy Vegas cases check a 60 dB PSNR floor,
against the 16-bit peak, against the prepared source. The data are 11-bit, so
an all-zero decode would score only about 43 dB. The floor makes no quality
claim; the guard between the builds is the bit-identity receipt. Five fixed
pairs of twenty endpoints and a 17-second batch timeout bound the worst case
at 3,480 seconds with the runner's harness margins, inside the one-hour
discovery window.

The baseline workers are built from codec `main`. The probe workers are built
from a local, unpublished commit on the same revision. Its dispatch sends to
the general Part 1 path every component decode, every partial decode,
`decode_into`, the workspace window sequence (written straight into the
caller's window), plans prepared from a `Part1SourceIndex`, which share one
general `SourceDecoder` on the index's source, and plans prepared by
`prepare_part1_decode_from_source`, each of which opens its own general
`SourceDecoder` on the source. It refuses rather than falling back: a decode
the general path declines, or a source the general decoder cannot open, fails
the batch. It does not redirect presentation decodes or the in-memory
`prepare_part1_decode`, which this register does not time. The probe gives
the general path the worker's thread budget. The probe build is diagnostic,
is never pushed, and is identified here only by its local revision.

A probe plan is still prepared by the prepared engine, for its output
description, before the general decoder serves its execution. Both walk
endpoints' probe times therefore include work the general path would not do,
and are an upper bound on its cost. The probe's prepared-decode work counters
and preparation timings describe that unused preparation, not the general
path, so this document cites neither.

`fixed_pair.py run` runs the register once, under the installed balanced
reservation. `scripts/route_gap_probe.py routes` writes the same design as a
diagnostic experiment. `emuella-benchmark diagnose` then runs it outside the
reservation and outside timing, once per endpoint and build, to name each
route. `scripts/route_gap_probe.py report` renders the retained output. Each
row gives the store path and SHA-256 prefix, dimensions, access, workers, median
time and peak RSS on each side, the fixed-pair bit-identity receipt, and the
routes. Peak RSS is `VmHWM` of the whole batch process, including reference
and verification buffers.

The routes are the codec's own diagnostic names for the equivalent headline
`decode` and the first window's `decode_partial`. The prepared indexed plan has
no route entry point and no fallback, so a completed walk on the baseline is
the prepared Part 1 route itself.

## The indexed walk and the GDAL plugin

`indexed_window_walk` reads an in-memory `SliceSource` through a
`Part1SourceIndex` with default index limits, and decodes components in order.
The GDAL plugin reads a positioned callback source with explicit ceilings. By
default, without `JP2EMUELLA_REQUIRE_SOURCE_INDEX`, it prepares each block read
with the non-indexed `prepare_part1_decode_from_source`.

The judgement for the register is that these differences change the cost of
reading the source and of preparing each request. They do not change the
engine that decodes the block, which is the gap this probe measures. The walk
is therefore a sound endpoint for the prepared engine's decode, and it matches
the plugin's indexed mode. It does not measure the plugin's default
non-indexed preparation. For that mode the retirement relies on the plugin's
own tests and budget assertions at the repin.
