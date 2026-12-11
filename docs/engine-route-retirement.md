# Engine-route retirement register

**Protocol declaration only.** This document freezes the endpoint register for
the prepared-family route retirements (R12, R20 and R23) under workspace
decision 0007, `route-retirement-policy/v1`, before any observation. It
carries no measurement and retires no route.

## Frozen register

[`docs/evidence/engine-route-p4-retirement-register.json`](evidence/engine-route-p4-retirement-register.json)
is the frozen declaration (`emuella-fixed-pair-protocol/v1`). Its SHA-256 as
committed is
`dcab88719a36a957b14068603169f49b7e2a4dde08bc9de0168b62c343bf4e42`. Any change
to it is a new register and needs a new declaration before observation. It
supersedes the first register,
`5f947dd6a2303152154f74ebbc9c342d8d5b1923fa906242620839876f9c2d2d`, which had
eight endpoints and was never observed.

Every endpoint runs at 1 and 8 workers, for twelve endpoints:

| Endpoint | Route | Input | Access |
| --- | --- | --- | --- |
| `mansfield-rgb16-indexed-walk-256-t{1,8}` | R23, indexed | Mansfield RGB16, style 0 | `indexed_window_walk` 256 |
| `mansfield-rgb16-source-walk-256-t{1,8}` | R23, non-indexed | Mansfield RGB16, style 0 | `source_window_walk` 256 |
| `mansfield-rgb16-window-sequence-256-t{1,8}` | R20 | Mansfield RGB16, style 0 | `workspace_window_sequence` 256 |
| `mansfield-rgb8-decode-into-planar-t{1,8}` | R12 | Mansfield RGB8, style 0 | `decode_into_planar` |
| `mansfield-rgb8-region-2048-t{1,8}` | R20, region | Mansfield RGB8, style 0 | `decode` of region (1401, 352), 2048×2048 |
| `mansfield-pan16-reduced-1-t{1,8}` | R20, reduced | Mansfield PAN16, style 0 | `decode` at reduction 1, 2426×1376 |

The inputs are the `rareplanes-expanded-v1` classic development streams for
Mansfield `94_104001000B823500` (RGB16 1213×688 and RGB8 4851×2752, three
unsigned components; PAN16 4851×2752, one unsigned 16-bit component), with
lossless references from its `prepared-final` products or, for a partial
request, from the derivative child below. Each is named by its store path relative to the testdata artefacts
root and by SHA-256:

| Store path | SHA-256 |
| --- | --- |
| `…/streams/94_104001000B823500-RGB16-style0.j2k` | `ae846b763aa7a6016772ab2fce5711cb68f739568bec89529bb604bdce2449cc` |
| `…/prepared-final/94_104001000B823500/RGB16.raw` | `11b98f162a80c8d45a50f2ca3f1bc4e8b6d763aa4cc4af6401f340244b074573` |
| `…/streams/94_104001000B823500-RGB8-style0.j2k` | `7597ea19ecbae88a95afb53941291c3bd601c8340e8e5117cf6943905724fbbc` |
| `…/prepared-final/94_104001000B823500/RGB8.raw` | `4b3b0f7baf1b13d65fff072ad1f52c7861388463a9b349918b3324d494660fd1` |
| `…/streams/94_104001000B823500-PAN16-style0.j2k` | `edc93d3ed08b4c3e8ee5a619079d3995f6416dc65874ecf767b14761390ee713` |

The region and reduced endpoints use the headline `decode` access, which calls
`decode_partial`. Their references are derivative data that no approved
product holds, generated locally under the programme's settled decision 17 as
one new child of `rareplanes-expanded-v1`, under the store's existing rights
review, and never published or redistributed:

| Store path | SHA-256 |
| --- | --- |
| `…/engine-route-p4-partial-references-v2/94_104001000B823500-RGB8-style0-region-1401-352-2048x2048.raw` | `11bf4ee7f15f6d9a50628a9116b980c449d0b5b1d39b1bc1c2a4865b14be76bb` |
| `…/engine-route-p4-partial-references-v2/94_104001000B823500-PAN16-style0-reduced-1.raw` | `7fa80c5f28bb494100f1bf1c5f9c39a18a087d9f5731254c9233dbed853fd92f` |

`retirement_register.py references` wrote them with an Emuella worker built
from codec `main` at `d489a33c883a7f04f3c77fd884d3d8230522629e`. The worker's
`--export-reference` mode decodes each through `SourceDecoder`, which serves
every request on the general Part 1 path alone, so a reference never comes
from the route a confirmation measures
([workers](workers.md#derivative-partial-references)). The command creates the
child exclusively, beside a copy of the store's licence notice, an attribution
and `lineage.json`, and changes no existing store file. The lineage records
the source, build and request identities and two checks made at generation:
the routed `decode_partial` at that revision took `part1-selective` (R20) for
both requests and reproduced each reference exactly, and the region equals the
same crop of the approved lossless `RGB8.raw`. The reduced reference has no
such independent product: it is the general path's synthesis of the retained
levels, never a resize of the full image. Apart from that child, the register
reads the approved stores in place.

The reduced endpoint reads PAN16 because codec `main` serves a reduced request
on the three-component streams, which use the multiple component
transformation, through `general-part1`, not R20: on RGB8 and RGB16, reduction
1 or 2, whole image or with the endpoint's region, took `general-part1`, while
PAN16 and MS16 took `part1-selective`. An endpoint that R20 does not serve at
the baseline could not show its retirement. The first child generated for this
register, `…/engine-route-p4-partial-references-v1`, holds that RGB8 reduced
reference and the same region reference; the register does not read it, and
it stays in place because removing materialised data needs its own
authority.

`source_window_walk` matches the GDAL plugin's default mode, which prepares
each block read with `prepare_part1_decode_from_source`; `indexed_window_walk`
matches the plugin with `JP2EMUELLA_REQUIRE_SOURCE_INDEX`. `decode_into_planar`
asks for whole components in planar storage, the request shape that
`decode_into` admits to its direct selective component route. A diagnostic
batch confirms that route with a non-zero
`decode_into_workspace_retained_bytes` ([workers](workers.md#emuella-decode-accesses)).

## Acceptance

Acceptance is decision 0007's, unchanged: 20 fresh-process AB/BA pairs per
endpoint, a 99% upper bound on the relative time change of at most +5%, the
candidate's peak RSS at most 110% of the baseline's with RSS observed in all 20
processes per side, and bit-identical outputs. A failed confirmation allows one
further attempt.

The runner's dispositions follow decision 0007's interpretations of incomplete
evidence and the workspace helper's `retirement` route. `ineligible` is always
a failed attempt; `blocked` is never an attempt.

- **Undefined interval.** When an endpoint's comparison is `inconclusive`
  because its noise interval reaches zero, the comparator leaves its relative
  interval undefined. An undefined interval cannot show the +5% bound, so the
  runner reports the attempt `ineligible` with that endpoint named, and it
  counts as a failed attempt. The thresholds do not change.
- **Incomplete batches.** A batch that times out, fails, crashes, is
  unsupported or is otherwise not `ok` leaves its endpoint without a
  bit-identity receipt. On the candidate side it makes the attempt
  `ineligible`, a failed attempt, whatever the other endpoints show; no
  observation is replaced. On the baseline side it makes the session
  `blocked`: a control that did not complete cannot show the candidate
  failing or passing, so the session is invalid. It counts against the
  engine-route consolidation plan's session cap of two confirmation sessions
  per retirement phase, but not as an attempt, whatever the candidate side
  shows. The reasons name a timed-out
  side apart from a side whose batches failed otherwise. `result.json` keeps
  the top-level `incomplete_batches` record, side to endpoint to harness
  status to count, with both sides always present; the caller passes it to
  the workspace helper as `evidence["incomplete_batches"]`.
- **Memory.** Peak RSS is the batch process's `VmHWM`, which includes the
  loaded reference and every verification buffer. The worker holds the
  reference as 32-bit samples, about 160 MB for RGB8 and 10 MB for RGB16.
  After the timed call, verification adds a 32-bit expansion of the output and,
  for the planar access, an interleaved copy. On the RGB8 planar (R12)
  endpoint about 400 MB is then live, against about 200 MB plus the codec's
  working set during the call, so the peak is set during verification unless
  the codec needs more than about 200 MB. That endpoint's memory receipt
  therefore detects codec growth only above roughly 240 MB and does not show
  codec-memory parity; on the RGB16 endpoints growth below about 10 MB is
  masked in the same way. This is the whole-process quantity decision 0007
  measures, and the thresholds are unchanged.

## Admission and session caps

The declaration sets a 14-second batch timeout and the two-hour observation
window. With the runner's harness margins, 100 ms for each of the 480
processes and 60 s for the session, the worst case is 6,828 seconds, so the
runner admits it; the first register's 20-second timeout would not admit
twelve endpoints. A local smoke ran the register's twelve endpoints on
project-authored stand-ins at the same geometry, with stand-in derivative
references from the same command: all 480 processes completed exactly in 936
seconds, and the slowest timed sample took 3.6 seconds. Real streams may be
slower, so the 14-second timeout is unconfirmed until a confirmation's first
session. The runner stops the harness at the window's end, on SIGTERM
or once the output exceeds the 2 GiB evidence cap, which it measures every
second during the run.

## Running a confirmation

The acquisition-code review gate in the workspace's measurement delegation
rules must pass before any corpus execution. Then:

```sh
python3 scripts/retirement_register.py declare --testdata ARTEFACTS OUT/protocol.json
python3 scripts/fixed_pair.py run --benchmark HARNESS OUT/protocol.json BASELINE CANDIDATE OUT/run
python3 scripts/retirement_register.py verify OUT/run
```

`declare` refuses any store file whose digest differs from the frozen
identity. `verify` checks that the retained run froze exactly this register.
Publish only identities, dimensions, error figures, verdicts, routes, times
and memory.
