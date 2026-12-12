# R11 retirement register

**Protocol declaration only.** This document freezes the endpoint register for
the retirement of R11, the whole-image `owned-baseline` decode route and its
region form, under workspace decision 0007, `route-retirement-policy/v1`,
before any observation. It carries no measurement and retires no route. The
[prepared-family register](engine-route-retirement.md) is its P4 counterpart;
its acceptance, incomplete-batch interpretations and confirmation procedure
apply here unchanged.

## Frozen register

[`docs/evidence/engine-route-p5-retirement-register.json`](evidence/engine-route-p5-retirement-register.json)
is the frozen declaration (`emuella-fixed-pair-protocol/v1`). Its SHA-256 as
committed is
`9456d33268ddd2c9e68870a59de3f8b7ff4210b17cae1cd7b166c527016efe39`. Any change
to it is a new register and needs a new declaration before observation.

Every endpoint runs at 1 and 8 workers, for 22 endpoints, each a lossless
classic `decode` with the headline access and packed interleaved output:

| Endpoint | R11 form | Input | Request |
| --- | --- | --- | --- |
| `mansfield-pan16-style{0,1}-t{1,8}` | whole image | Mansfield PAN16 | `decode`, 4851×2752 |
| `mansfield-rgb8-style{0,1}-t{1,8}` | whole image | Mansfield RGB8 | `decode`, 4851×2752 |
| `mansfield-rgb16-style{0,1}-t{1,8}` | whole image | Mansfield RGB16 | `decode`, 1213×688 |
| `mansfield-ms16-style0-t{1,8}` | whole image | Mansfield MS16, style 0 | `decode`, 1213×688 |
| `tok-rgb8-style{0,1}-t{1,8}` | whole image | Tok RGB8 | `decode`, 10651×1581 |
| `mansfield-rgb8-region-2048-t{1,8}` | region | Mansfield RGB8, style 0 | `decode_partial` of region (1401, 352), 2048×2048 |
| `mansfield-pan16-layers-1-t{1,8}` | layer-limited | Mansfield PAN16, style 0 | `decode` with `max_quality_layers` 1, 4851×2752 |

The inputs are the Mansfield and Tok streams of the recorded real-scene
classic protocol ([real-scene classic](real-scene-classic.md)) that R11 serves
and the benchmark workers admit: the development role's Mansfield
`94_104001000B823500` streams and the regression role's Tok
`105_104001002F92BB00` streams in `rareplanes-expanded-v1`, in code-block
style 0 and style 1 (selective arithmetic-coding bypass). All are single-tile,
single-layer, reversible 5/3 streams with two decomposition levels, which is
the profile R11 serves. PAN16 is one unsigned 16-bit component, RGB8 and RGB16
three unsigned components and MS16 eight unsigned 16-bit components. The
whole-image PAN16 and RGB8 Mansfield style 0 endpoints are P1's gap-probe
endpoints.

Two sets of recorded inputs are not in the register:

- **Mansfield MS16 style 1.** The workers' native eight-band admission
  ([native MSI](native-msi.md)) refuses any coding override, including style
  1's bypass flag, so every batch of it is `unsupported` and could carry no
  bit-identity receipt. R11's bypass decoding stays covered by the four other
  style 1 inputs, and its eight-component path by MS16 style 0.
- **The validation role's Boca Raton `106_10400100413CDF00` streams**
  (`real-scene-viewing-classic-validation-v1`, the same four products in both
  styles). The programme's R11 register brief names the Mansfield and Tok
  inputs, and the Boca streams were neither route-probed nor timed for it.
  Adding them would also not fit one session: 36 endpoints admit a batch
  timeout of at most about 4.8 seconds within the two-hour window, little
  headroom over the likely one-worker batch of Boca RGB8: at 5577×5036 it has
  about 1.7 times the pixels of Tok RGB8, whose slowest batch below took 2.5
  seconds. This register therefore
  supports a retirement claim over the Mansfield and Tok inputs only, not over
  every recorded protocol input.

Each asset is named by its store path relative
to the testdata artefacts root and by SHA-256:

| Store path | SHA-256 |
| --- | --- |
| `…/streams/94_104001000B823500-PAN16-style0.j2k` | `edc93d3ed08b4c3e8ee5a619079d3995f6416dc65874ecf767b14761390ee713` |
| `…/streams/94_104001000B823500-PAN16-style1.j2k` | `2b757758be6b4be2f29dd1af5b10a5d44e6894bc4ef296f23fbbad2e94a276c7` |
| `…/streams/94_104001000B823500-RGB8-style0.j2k` | `7597ea19ecbae88a95afb53941291c3bd601c8340e8e5117cf6943905724fbbc` |
| `…/streams/94_104001000B823500-RGB8-style1.j2k` | `b6f438af686ac459e0e22cfe250b5915310549d37be02ad709abde14cc16fd76` |
| `…/streams/94_104001000B823500-RGB16-style0.j2k` | `ae846b763aa7a6016772ab2fce5711cb68f739568bec89529bb604bdce2449cc` |
| `…/streams/94_104001000B823500-RGB16-style1.j2k` | `9e444c320a97937863a45d4fad62b691e9df6c769a51c484bfb2c0f4afcd74d0` |
| `…/streams/94_104001000B823500-MS16-style0.j2k` | `19b8b3e545fe2dd9d7789c5ae2dbc6893111ac5c9aab7e2dea70c8f88713f319` |
| `…/streams/105_104001002F92BB00-RGB8-style0.j2k` | `a8a451ea5546191ae6d9f93d01f8f77b6a805a7bcf751aae5ce4a0d7fd53f3b1` |
| `…/streams/105_104001002F92BB00-RGB8-style1.j2k` | `f51c171520d37b34df93791a18ae9d6e89916ee9a8477b414be98e25723bd052` |
| `…/prepared-final/94_104001000B823500/PAN16.raw` | `6d2a3d930510b887641bff4c7aec491181828e5eabe950447088cb481f13e90c` |
| `…/prepared-final/94_104001000B823500/RGB8.raw` | `4b3b0f7baf1b13d65fff072ad1f52c7861388463a9b349918b3324d494660fd1` |
| `…/prepared-final/94_104001000B823500/RGB16.raw` | `11b98f162a80c8d45a50f2ca3f1bc4e8b6d763aa4cc4af6401f340244b074573` |
| `…/prepared-final/94_104001000B823500/MS16.raw` | `aa82d48ac75adc0424759a8522f94ae93a58559917a66ea0d2d63bb93d5aa687` |
| `…/prepared-final/105_104001002F92BB00/RGB8.raw` | `b9e235b021ae5780242804fa52df39522dda9560836f31407a178bf5145b248c` |
| `…/engine-route-p4-partial-references-v2/94_104001000B823500-RGB8-style0-region-1401-352-2048x2048.raw` | `11bf4ee7f15f6d9a50628a9116b980c449d0b5b1d39b1bc1c2a4865b14be76bb` |

The streams sit under `real-scene-viewing-classic-development-v1/streams/`
(Mansfield) and `real-scene-viewing-classic-regression-v1/streams/` (Tok). The
whole-image references are the scenes' approved lossless `prepared-final`
products. The register creates no derivative data: the region endpoint reads
the [P4 register's](engine-route-retirement.md) region reference in place,
which answers exactly the same request, and the layer-limited endpoint
compares against the whole lossless image, because a limit of one layer on a
single-layer stream retains every coding pass.

### Why these forms

At codec `main` `2d528c379924be88c2a639d1968bf96a240a6978`, a whole-image
component decode of these streams takes `owned-baseline` (R11), with or
without a quality-layer limit; the limited call goes through R11's
layer-selecting entry point. A full-resolution, single-tile region request on
RGB8 takes R11's region form, which reports `part1-selective`. Interleaved
whole-image `decode_into` makes the same R11 decode and adds a copy into the
caller's storage, so the whole-image endpoints carry its R11 work; planar
`decode_into` of whole components takes the direct selective component route
(R12), not R11. Before the freeze, a diagnostic batch of each endpoint
other than the layer-limited one, at one worker on the real streams with a
worker built from codec `main` `2d528c3`, reported `owned-baseline` for every
whole-image endpoint and `part1-selective` for the region.

The layer-limited form needs a stream with more than one layer to change the
decoded output, and no recorded protocol input has one: every classic stream
in `rareplanes-expanded-v1` carries a single layer. The endpoint therefore
exercises R11's limited dispatch on a realistic input with a limit that
retains every layer. The Emuella worker's `max_quality_layers` setting
([workers](workers.md#emuella-decode-accesses)) carries the limit into
`decode`. The reported route name, `owned-baseline`, does not distinguish R11's
limited branch from its unlimited one, and the worker's own tests, on
single-layer authored streams, show only that a limited case decodes exactly.

## Admission

The declaration sets a 7-second batch timeout and the two-hour observation
window. With the runner's harness margins, 100 ms for each of the 880
processes and 60 s for the session, the worst case is 6,308 seconds, so the
runner admits it. A discovery run before the freeze, with a worker built from
benchmark `main` and codec `main` `2d528c3`, ran five batches of each
endpoint other than the layer-limited one on the real streams: every batch
was exact, and the slowest took 2.5 seconds from request to response, Tok
RGB8 style 0 at one worker, so the timeout leaves nearly threefold headroom.
The layer-limited endpoint decodes the same stream as the whole-image PAN16
style 0 endpoint, whose slowest batch took 1.5 seconds.

## Running a confirmation

The acquisition-code review gate in the workspace's measurement delegation
rules must pass before any corpus execution. Then:

```sh
python3 scripts/retirement_register.py --register docs/evidence/engine-route-p5-retirement-register.json declare --testdata ARTEFACTS OUT/protocol.json
python3 scripts/fixed_pair.py run --benchmark HARNESS OUT/protocol.json BASELINE CANDIDATE OUT/run
python3 scripts/retirement_register.py --register docs/evidence/engine-route-p5-retirement-register.json verify OUT/run
```

`declare` refuses any store file whose digest differs from the frozen
identity. `verify` checks that the retained run froze exactly this register,
and refuses a run of the P4 register. Publish only identities, dimensions,
error figures, verdicts, routes, times and memory.
