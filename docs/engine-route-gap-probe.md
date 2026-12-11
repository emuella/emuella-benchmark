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

| Operation | Input | Access |
| --- | --- | --- |
| Whole-image classic decode | Mansfield `94_104001000B823500` PAN16 and RGB8, style 0 | `decode` |
| Whole-image `decode_into` | Mansfield RGB8, style 0 | `decode_into` |
| GDAL-style indexed block walk | Mansfield RGB16, style 0 | `indexed_window_walk` 256 |
| Classic window sequence | Mansfield RGB16, style 0 | `workspace_window_sequence` 256 |
| Whole-image HT lossy decode | SpaceNet Vegas `img1454` HT payload | `decode` |
| HT lossy window sequence | SpaceNet Vegas `img1454` HT payload | `workspace_window_sequence` 256 |

The Mansfield streams are from `rareplanes-expanded-v1`, with references from
its `prepared-final` products; the Vegas payload and its prepared source are
from `spacenet-psrgb16-v1`. The lossy Vegas cases check a 60 dB PSNR floor,
against the 16-bit peak, against the prepared source. The data are 11-bit, so
an all-zero decode would score only about 43 dB. The floor makes no quality
claim; the guard between the builds is the bit-identity receipt. Five fixed pairs and a 25-second batch timeout bound the worst
case at 3,574 seconds with the runner's harness margin, inside the one-hour
discovery window.

The baseline workers are built from codec `main`. The probe workers are built
from a local, unpublished commit on the same revision. Its dispatch sends to
the general Part 1 path every component decode, every partial decode,
`decode_into`, the workspace window sequence and plans prepared from a
`Part1SourceIndex`. It refuses rather than falling back: a decode the general
path declines, or a source index the general decoder cannot open, fails the
batch. It does not redirect presentation decodes or the non-indexed
`prepare_part1_decode_from_source`, which this register does not call. The
probe gives the general path the worker's thread budget. The probe build
is diagnostic, is never pushed, and is identified here only by its local
revision.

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
