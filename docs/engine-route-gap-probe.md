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
Vegas payload and its prepared source are from `spacenet-psrgb16-v1`.

The lossy Vegas cases check a 60 dB PSNR floor, against the 16-bit peak,
against the prepared source. The data are 11-bit, so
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
and are an upper bound on its cost. The worker's diagnostic `preparation_ns`
and `execution_work` come from a separate in-memory `prepare_part1_decode`
and `execute_prepared_part1_decode` of the headline request, which the probe
does not redirect. On the probe side they describe the prepared engine, not
the general path, so this document cites neither.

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
`decode` and the first window's `decode_partial`, not for the access itself.
The prepared plans of both walks have no route entry point and no fallback,
so a completed walk on the baseline is the prepared Part 1 route (R23)
itself. Planar `decode_into` reports the route of the equivalent `decode`;
its direct selective component route (R12) shows instead as a non-zero
`decode_into_workspace_retained_bytes` in the diagnostic run.

## The walks and the GDAL plugin

`indexed_window_walk` reads an in-memory `SliceSource` through a
`Part1SourceIndex` with default index limits; `source_window_walk` prepares
each window afresh from the same in-memory source with
`prepare_part1_decode_from_source`. Both decode components in order. The GDAL
plugin reads a positioned callback source with explicit ceilings. By default
it prepares each block read with `prepare_part1_decode_from_source`, which
`source_window_walk` matches; with `JP2EMUELLA_REQUIRE_SOURCE_INDEX` it
prepares through a source index, which `indexed_window_walk` matches.

The judgement for the register is that the remaining differences, the
in-memory source and the default limits, change the cost of reading the
source. They do not change the engine that decodes the block, which is the
gap this probe measures, so both walks are sound endpoints for the prepared
engine's decode in the plugin's two modes. The plugin's own tests and budget
assertions at the repin remain the evidence for its source reads.

## Discovery session results

**Discovery evidence only; never headline evidence.** One session ran the
frozen register under the installed balanced reservation (`balanced-reusable`)
on 12 December 2026, on systemd 262 and Linux 7.2.7, the first live lease on
those versions. The reservation's setup and its restoration both verified.

| Identity | Value |
| --- | --- |
| Baseline workers | `emuella-j2k@a143253adea3cbac5701ebf19d5095ad355ee4c2` (codec `main`) |
| Probe workers | `emuella-j2k@c5075c097c9872504f5ac64ca0912168dbdab225` (local, unpublished) |
| Runner and harness | this repository at `7f71e386f48228f64eaf694161ce33d795ca71f3` |
| Protocol SHA-256 | `323b748e626f88137f84856ba53fa4732788aca8dd167d2d280a9cd0437500d8` |
| Register SHA-256 | `2879f37f53750241226ff8500d36b70f3c51b0290e062b845403a7f3f6ec9cfb` |
| Reservation lease | `b350b158-e808-40a2-b3ba-2001537aec9e` |
| Restoration receipt SHA-256 | `499f376caf816e1d95587c277e9be7550fae87b34f882c844d54b602f59921a5` |
| Launcher verification receipt SHA-256 | `6cc5ad93d54fcfe980fae42566623aa5fc9b60b77a8c34f71f85e7cce40dcc37` |

Five pairs of twenty endpoints completed in 251 seconds, against the
admitted 3,480. No batch was incomplete, and the slowest median, 3.34
seconds, sat well inside the 17-second batch timeout. The frozen-register,
fixed-pair-design and bit-identity checks all passed, and the disposition is
`diagnostic`. Every endpoint's output was bit-identical between the builds.
The lossy Vegas controls, identical between the builds, scored 85.5 dB against
the prepared source.

| Endpoint | Input (store path, SHA-256 prefix) | Dimensions | Access | Workers | Main median ms | Probe median ms | Main peak RSS MiB | Probe peak RSS MiB | Bit identity | Main route | Probe route |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| mansfield-pan16-decode-t1 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-PAN16-style0.j2k` `edc93d3ed08b` | 4851x2752x1 u16 | decode | 1 | 1382.3 | 1414.3 | 147 | 173 | pass | owned-baseline | general-part1 |
| mansfield-pan16-decode-t8 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-PAN16-style0.j2k` `edc93d3ed08b` | 4851x2752x1 u16 | decode | 8 | 221.8 | 195.8 | 198 | 173 | pass | owned-baseline | general-part1 |
| mansfield-rgb8-decode-t1 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-RGB8-style0.j2k` `7597ea19ecba` | 4851x2752x3 u8 | decode | 1 | 1765.0 | 1841.7 | 362 | 401 | pass | owned-baseline | general-part1 |
| mansfield-rgb8-decode-t8 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-RGB8-style0.j2k` `7597ea19ecba` | 4851x2752x3 u8 | decode | 8 | 279.4 | 283.2 | 364 | 401 | pass | owned-baseline | general-part1 |
| mansfield-rgb8-decode-into-planar-t1 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-RGB8-style0.j2k` `7597ea19ecba` | 4851x2752x3 u8 | decode_into_planar | 1 | 1812.2 | 1822.0 | 402 | 401 | pass | owned-baseline | general-part1 |
| mansfield-rgb8-decode-into-planar-t8 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-RGB8-style0.j2k` `7597ea19ecba` | 4851x2752x3 u8 | decode_into_planar | 8 | 1809.8 | 270.3 | 402 | 401 | pass | owned-baseline | general-part1 |
| mansfield-rgb16-indexed-walk-256-t1 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-RGB16-style0.j2k` `ae846b763aa7` | 1213x688x3 u16 | indexed_window_walk 256 | 1 | 3011.8 | 3305.3 | 35 | 37 | pass | owned-baseline; window part1-selective | general-part1; window general-part1 |
| mansfield-rgb16-indexed-walk-256-t8 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-RGB16-style0.j2k` `ae846b763aa7` | 1213x688x3 u16 | indexed_window_walk 256 | 8 | 3004.2 | 499.6 | 35 | 39 | pass | owned-baseline; window part1-selective | general-part1; window general-part1 |
| mansfield-rgb16-source-walk-256-t1 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-RGB16-style0.j2k` `ae846b763aa7` | 1213x688x3 u16 | source_window_walk 256 | 1 | 3002.9 | 3340.0 | 35 | 35 | pass | owned-baseline; window part1-selective | general-part1; window general-part1 |
| mansfield-rgb16-source-walk-256-t8 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-RGB16-style0.j2k` `ae846b763aa7` | 1213x688x3 u16 | source_window_walk 256 | 8 | 3003.1 | 543.3 | 35 | 36 | pass | owned-baseline; window part1-selective | general-part1; window general-part1 |
| mansfield-rgb16-window-sequence-256-t1 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-RGB16-style0.j2k` `ae846b763aa7` | 1213x688x3 u16 | workspace_window_sequence 256 | 1 | 1006.9 | 1104.8 | 35 | 33 | pass | owned-baseline; window part1-selective | general-part1; window general-part1 |
| mansfield-rgb16-window-sequence-256-t8 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-RGB16-style0.j2k` `ae846b763aa7` | 1213x688x3 u16 | workspace_window_sequence 256 | 8 | 1006.2 | 174.3 | 36 | 34 | pass | owned-baseline; window part1-selective | general-part1; window general-part1 |
| mansfield-rgb8-region-2048-t1 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-RGB8-style0.j2k` `7597ea19ecba` | 2048x2048x3 u8 | decode region (1401, 352) | 1 | 790.6 | 803.6 | 213 | 245 | pass | part1-selective | general-part1 |
| mansfield-rgb8-region-2048-t8 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-RGB8-style0.j2k` `7597ea19ecba` | 2048x2048x3 u8 | decode region (1401, 352) | 8 | 789.9 | 143.9 | 204 | 245 | pass | part1-selective | general-part1 |
| mansfield-pan16-reduced-1-t1 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-PAN16-style0.j2k` `edc93d3ed08b` | 2426x1376x1 u16 | decode reduction 1 | 1 | 357.0 | 363.8 | 77 | 96 | pass | part1-selective | general-part1 |
| mansfield-pan16-reduced-1-t8 | `rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500-PAN16-style0.j2k` `edc93d3ed08b` | 2426x1376x1 u16 | decode reduction 1 | 8 | 61.0 | 58.0 | 79 | 96 | pass | part1-selective | general-part1 |
| vegas-ht-lossy-decode-t1 | `spacenet-psrgb16-v1/lossy-vegas-candidate/representation/payload.j2c` `aef628a9bc99` | 1300x1300x3 u16 | decode | 1 | 134.0 | 134.8 | 66 | 66 | pass | general-part1 | general-part1 |
| vegas-ht-lossy-decode-t8 | `spacenet-psrgb16-v1/lossy-vegas-candidate/representation/payload.j2c` `aef628a9bc99` | 1300x1300x3 u16 | decode | 8 | 27.0 | 25.7 | 92 | 92 | pass | general-part1 | general-part1 |
| vegas-ht-lossy-window-sequence-256-t1 | `spacenet-psrgb16-v1/lossy-vegas-candidate/representation/payload.j2c` `aef628a9bc99` | 1300x1300x3 u16 | workspace_window_sequence 256 | 1 | 426.0 | 397.4 | 61 | 61 | pass | general-part1; window general-part1 | general-part1; window general-part1 |
| vegas-ht-lossy-window-sequence-256-t8 | `spacenet-psrgb16-v1/lossy-vegas-candidate/representation/payload.j2c` `aef628a9bc99` | 1300x1300x3 u16 | workspace_window_sequence 256 | 8 | 204.8 | 173.9 | 61 | 61 | pass | general-part1; window general-part1 | general-part1; window general-part1 |

The harness's own verdicts were: improved at 8 workers for planar
`decode_into`, both walks, the window sequence and the region (each by 82
to 85 per cent), and the PAN16 decode at 8 workers and the Vegas window
sequence at both budgets (by 7 to 15 per cent); regressed at 1 worker for
the source walk (+11.2 per cent) and the window sequence (+9.7 per cent);
and equivalent or inconclusive elsewhere. These verdicts are discovery
observations, not acceptance.

### Gap summary

- At 1 worker the general path is within about 4 per cent of every routed
  decode except the window sequence (+9.7 per cent) and the two walks. The
  indexed walk's +9.4 per cent is the harness's mean; its median, in the
  table, is +9.7 per cent. The source walk's is +11.2 per cent. The walk
  figures are upper bounds, because the probe still prepares each plan with
  the prepared engine.
- At 8 workers the routed baselines for R12, R20's window sequence and
  region, and R23's walks barely move from their 1-worker times; the
  general path's parallel decode is five to seven times faster on each.
- R11's whole-image decodes at 1 worker have medians +2.3 per cent (PAN16)
  and +4.3 per cent (RGB8) on the probe; at 8 the general path is 12 per
  cent faster on PAN16 and level on RGB8. R20's reduction is level at 1
  worker and about 5 per cent faster at 8, which the harness found
  inconclusive.
- The probe's peak RSS is 17 to 41 MiB higher on the whole-image RGB8 decode,
  the region, the reduction and the 1-worker PAN16 decode, and 25 MiB lower
  on the 8-worker PAN16 decode. Elsewhere it is within 4 MiB of the
  baseline.
- The Vegas HT controls take the general route on both builds. Their window
  sequence is faster on the probe. The probe's window sequence writes
  straight into the caller's window, which may explain it, but that
  mechanism is inferred, not measured. No HT endpoint reaches R7, R8 or R14.
