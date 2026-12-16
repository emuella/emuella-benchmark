# HT retirement register

**Protocol declaration only.** This document freezes the endpoint register for
the retirement of the native HT decode routes under workspace decision 0007,
`route-retirement-policy/v1`, before any observation: R7 (`ht-lossy-full`,
whole-image irreversible 9/7), R8 (`ht-lossless-native`, whole-image
reversible) and R14 (`ht-lossy-partial`, region and reduced irreversible). It
carries no measurement and retires no route. The
[prepared-family register](engine-route-retirement.md) is its P4 counterpart;
its acceptance, incomplete-batch interpretations and confirmation procedure
apply here unchanged.

## Frozen register

[`docs/evidence/engine-route-p6-retirement-register.json`](evidence/engine-route-p6-retirement-register.json)
is the frozen declaration (`emuella-fixed-pair-protocol/v1`). Its SHA-256 as
committed is
`dced6bf061f85d58b7dd5da63f479f180bf5ce3a4273637c8840f86ad13354c3`. Any change
to it is a new register and needs a new declaration before observation.

Every endpoint runs at 1 and 8 workers, for 28 endpoints, each with packed
interleaved output compared against a raw reference:

| Endpoint | Route | Input | Request |
| --- | --- | --- | --- |
| `mansfield-pan16-lossless-l1-t{1,8}` | R8 | Mansfield PAN16, one level | `decode`, 4851×2752 |
| `mansfield-rgb8-lossless-l{0,1}-t{1,8}` | R8 | Mansfield RGB8, no level and one | `decode`, 4851×2752 |
| `mansfield-rgb16-lossless-l1-t{1,8}` | R8 | Mansfield RGB16, one level | `decode`, 1213×688 |
| `tok-rgb8-lossless-l{0,1}-t{1,8}` | R8 | Tok RGB8 crop, no level and one | `decode`, 10240×1581 |
| `mansfield-rgb16-lossy-t{1,8}` | R7 | Mansfield RGB16, 9 bpp | `decode`, 1213×688 |
| `mansfield-rgb8-lossy-t{1,8}` | R7 | Mansfield RGB8 crop, 6 bpp | `decode`, 1024×1024 |
| `mansfield-pan16-lossy-t{1,8}` | R7 | Mansfield PAN16 crop, 4 bpp | `decode`, 1024×1024 |
| `tok-rgb8-lossy-t{1,8}` | R7 | Tok RGB8 crop, 6 bpp | `decode`, 1024×1024 |
| `mansfield-pan16-lossy-window-sequence-256-t{1,8}` | R14, windowed | Mansfield PAN16 crop, 4 bpp | `workspace_window_sequence` 256 |
| `mansfield-pan16-lossy-region-640-t{1,8}` | R14, region | Mansfield PAN16 crop, 4 bpp | `decode` of region (192, 192), 640×640 |
| `mansfield-pan16-lossy-region-640-reduced-1-t{1,8}` | R14, reduced region | Mansfield PAN16 crop, 4 bpp | `decode` of that region at reduction 1, 320×320 |
| `tok-pan16-lossy-window-sequence-256-t{1,8}` | R14, windowed | Tok PAN16 crop, 4 bpp | `workspace_window_sequence` 256 |

The routes are observed ones. Five diagnostic batches of each endpoint on the real
streams, with a worker built from codec `main`
`2d528c379924be88c2a639d1968bf96a240a6978`, were all exact, at both worker
counts:

| Endpoints | Reported `DecodeRoute` |
| --- | --- |
| `…-lossless-l{0,1}` | `ht-lossless-native` (R8) |
| `…-lossy` | `ht-lossy-full` (R7) |
| `…-region-640`, `…-region-640-reduced-1` | `ht-lossy-partial` (R14) |
| `…-window-sequence-256` | `ht-lossy-partial` (R14) for the first window, the only one the diagnostic reports |

Each asset is named by its store path relative to the testdata artefacts root
and by SHA-256. `…/ht/` is `rareplanes-expanded-v1/engine-route-p6-ht-v1/` and
`…/prepared-final/` is under the same store:

| Store path | SHA-256 |
| --- | --- |
| `…/ht/94_104001000B823500-PAN16-ht-lossless-l1.j2k` | `6b755d4a6543fbde83c5167852451848643630aa29a0d4ea42c9d0529b254329` |
| `…/ht/94_104001000B823500-RGB8-ht-lossless-l0.j2k` | `13a059f3a77f3d710414f79007167e584335173f0795948488b7a45d7bffba09` |
| `…/ht/94_104001000B823500-RGB8-ht-lossless-l1.j2k` | `91b3e2bc950ca366d5f0e6e026800a0cf699e2771f1f9cee45c7504b8657fbc7` |
| `…/ht/94_104001000B823500-RGB16-ht-lossless-l1.j2k` | `4ba63f3cf2600ed7adc1f271a1f7a50bd7c97bb0135d85b42375375490472550` |
| `…/ht/105_104001002F92BB00-RGB8-crop-0-0-10240x1581-ht-lossless-l0.j2k` | `69a5366b5802d6dc2226853c80215f6cac53270c181c842a4c1df1d43a18ebbf` |
| `…/ht/105_104001002F92BB00-RGB8-crop-0-0-10240x1581-ht-lossless-l1.j2k` | `617d29ecf91298051276375b06236bf19b5f7d5cc4000510ca8908fe00187c2d` |
| `…/ht/94_104001000B823500-RGB16-ht-lossy-9bpp.j2k` | `b8fbe2bffa4392e1552512646028019eb50701f927b5961a138bc101c81bc397` |
| `…/ht/94_104001000B823500-RGB8-crop-1913-864-1024x1024-ht-lossy-6bpp.j2k` | `3be7c3d4943eddab1a728eb8754c5d18177e58c6eef4e97f501620b80528814a` |
| `…/ht/94_104001000B823500-PAN16-crop-1913-864-1024x1024-ht-lossy-4bpp.j2k` | `18e45eb93a13417a4827e41e54c0a3905ba9b8a82cb795540b7351b5960aada8` |
| `…/ht/105_104001002F92BB00-RGB8-crop-4813-278-1024x1024-ht-lossy-6bpp.j2k` | `05527512fa816f031aa967b01f67ffb8c9ec2beb26cae484186229285062deb1` |
| `…/ht/105_104001002F92BB00-PAN16-crop-4813-278-1024x1024-ht-lossy-4bpp.j2k` | `337adaae892148a31be16b4f517a7cb4db41dfdc78bf1e2abea8ef6001e0bf86` |
| `…/prepared-final/94_104001000B823500/PAN16.raw` | `6d2a3d930510b887641bff4c7aec491181828e5eabe950447088cb481f13e90c` |
| `…/prepared-final/94_104001000B823500/RGB8.raw` | `4b3b0f7baf1b13d65fff072ad1f52c7861388463a9b349918b3324d494660fd1` |
| `…/prepared-final/94_104001000B823500/RGB16.raw` | `11b98f162a80c8d45a50f2ca3f1bc4e8b6d763aa4cc4af6401f340244b074573` |
| `…/ht/105_104001002F92BB00-RGB8-crop-0-0-10240x1581.raw` | `f02c10aa3b036facfb3500983a91b6dc73ef8466fc573e5631cb959f20cef6b8` |
| `…/ht/94_104001000B823500-RGB16-ht-lossy-9bpp-whole.raw` | `b1257869c987c24a967a0130975724560e41139936257d1f00df7326de847b58` |
| `…/ht/94_104001000B823500-RGB8-crop-1913-864-1024x1024-ht-lossy-6bpp-whole.raw` | `b89c63c7bae1a2076ad65ad8a5e7af44f14db65c7748e3e48fe962a2826e6583` |
| `…/ht/94_104001000B823500-PAN16-crop-1913-864-1024x1024-ht-lossy-4bpp-whole.raw` | `8048946cc387223ddb5adbcf921ff7400a9f52d6ce4c57be80829548b33bfdea` |
| `…/ht/105_104001002F92BB00-RGB8-crop-4813-278-1024x1024-ht-lossy-6bpp-whole.raw` | `d755472e5a142d39f9baebfc106f2a10a576b9790395f9ba0a6e3e5f24bd58b6` |
| `…/ht/94_104001000B823500-PAN16-crop-1913-864-1024x1024-ht-lossy-4bpp-region-192-192-640x640.raw` | `4408ae40d66f4fa48f96fe969e6d367e5c73a7d58a870cf101f14bc8ab1065bd` |
| `…/ht/94_104001000B823500-PAN16-crop-1913-864-1024x1024-ht-lossy-4bpp-region-192-192-640x640-reduced-1.raw` | `376e250cae5aab34236e16aa2bcebd7c724c6db167bdc45a8abb0751ed3f070e` |
| `…/ht/105_104001002F92BB00-PAN16-crop-4813-278-1024x1024-ht-lossy-4bpp-whole.raw` | `13957098d1ccd175be775bfb0e64aee67a12e11b72dcd87f7f7609a6fd78046c` |

## The HT inputs

The programme's increment 1 probe found no approved stream that reaches R7 or
R14, and only four conformance streams that reach R8. The store's other HT
derivatives are tiled, six-level viewer streams outside these routes'
single-tile profiles. The register's streams are therefore derivative data, generated locally under the programme's settled decision
17 from the approved `prepared-final` raws of the development role's Mansfield
`94_104001000B823500` and the regression role's Tok `105_104001002F92BB00`.
They sit in one new child of `rareplanes-expanded-v1` under the store's
existing rights review, and are never published or redistributed:

```sh
python3 scripts/build-workers.py --output BUILD --emuella-source CODEC --emuella-revision 2d528c379924be88c2a639d1968bf96a240a6978
python3 scripts/retirement_register.py --register docs/evidence/engine-route-p6-retirement-register.json ht --testdata ARTEFACTS --build BUILD
```

`ht` checks the store's licence notice and every approved source, creates the
child exclusively and writes the notice and the attribution first. It never
opens an existing child. Each stream's whole recipe is its input's provenance
in the register: the source's store path, SHA-256 and size, the crop if any,
the decomposition levels and, for a lossy stream, the target rate. Codec
`main`'s own encoders write the streams through the worker's
[`--export-ht`](workers.md#derivative-ht-inputs), which refuses a lossless
stream that does not decode to its source and a lossy one under 30 dB. The
child's `lineage.json` records the source, build and request identities, each
stream's fidelity and the route of each routed decode. A generated file that
differs from its frozen digest fails the command after the lineage is written.

**References.** A lossless endpoint compares exactly with the raw that its
stream encodes: the approved `prepared-final` product, or its crop in the
child. No approved product holds the exact output of a lossy stream, so each
lossy endpoint compares with the general Part 1 path's output, written by
[`--export-reference`](workers.md#derivative-partial-references) through
`SourceDecoder` alone. The lossy endpoints declare a 200 dB floor. One
least-significant-bit error in one sample of these images is at most about
161 dB, so only an exact output passes. At `2d528c3` the routed decode reproduced
every one of these references exactly.

**Sizes and rates.** The codec's lossy HT profile, at encode and at decode, is
at most 1,048,576 pixels with one or three components of 8 or 16 bits and two
9/7 levels. Mansfield RGB16 fits it whole at 1213×688. The other lossy inputs
are 1024×1024 crops from the middle of each scene: (1913, 864) in Mansfield
and (4813, 278) in Tok. The lossless HT encoder takes at most 16 Mi pixels, and
Tok's 10651×1581 is over that, so its lossless input is the 10240×1581 crop at
the origin. The rates are high-quality archive rates: 4 bpp
for 16-bit PAN, 6 bpp for RGB8 and 9 bpp for RGB16. The streams reach 47.3 dB (Mansfield
RGB8), 49.4 dB (Tok RGB8), 70.2 dB (RGB16), 75.2 dB (Mansfield PAN16) and
80.5 dB (Tok PAN16) against their sources, with a 16-bit peak of 65535 for
the 16-bit products.

**R14's request shape.** At codec `main` `2d528c3`, R14 serves only a request
for component zero, in planar storage, of a one-component unsigned 16-bit
stream, for a region or for a reduction by at most two levels, without a tile
or quality-layer limit. The register's R14 endpoints therefore read the PAN16
crops with the worker's `planar_component`
[setting](workers.md#emuella-decode-accesses), which is how a band reader such
as the GDAL plugin asks for a block. The same request for interleaved samples
returns identical output through another route.

## Forms with no endpoint

- **Larger lossy images (R7, R14).** Their profile refuses any image over
  1,048,576 pixels, so a whole real scene other than RGB16 never reaches them.
- **Lossy RGB partial requests.** R14 admits one unsigned 16-bit component
  only. A region or reduction of any other HT stream is served elsewhere.
- **R8 with two or three decomposition levels, with several tiles, with signed
  or subsampled components, or with non-zero origins.** R8 admits these, but
  Emuella's HT encoder writes one tile, zero origins and no level or one, so
  no committed encoder can make a realistic stream of them. Their parity rests on
  codec fixtures.
- **MS16.** The HT encoders take one or three components, so the eight-band
  product has no HT stream.
- **Level-0 Mansfield PAN16 (R8) and the whole PAN16 crop at reduction 1
  (R14).** The routes serve both, but they are too short for a 5% bound on one
  operation per process; see [precision](#admission-and-precision). R8's
  parallel level-0 form is measured on the two RGB8 inputs, and R14's
  reduced form on the region. The retirement's parity tests carry the
  whole-image reduction.
- **RGB16 without decomposition (R8).** It is smaller still.

## Components over 64 Mi samples

The general Part 1 path decodes at most 64 Mi samples per component, which cost
the prepared family's retirement a second attempt. For the HT routes at codec
`main` `2d528c3`:

- **R7 and R14: no.** Their decode-side profile refuses more than 1,048,576
  pixels, or a codestream over 32 MiB.
- **R8: yes, for a single tile.** Its single-tile decode has no sample limit; only
  its multi-tile level-0 form is limited, to 16 Mi component samples. A
  project-authored probe took the codec's own stream of a 64×64 8-bit image,
  set its size to 8448×8192 (66 Mi samples) and gave it empty packets. With no
  level and with one, R8 decoded it as `ht-lossless-native`, while
  `SourceDecoder` refused it: "the general Part 1 path decodes 1 to 64 Mi
  samples per component". At 8192×8192, exactly 64 Mi, both decoded it with identical
  output.

This register has no endpoint for that case, unlike the prepared-family one.
The HT encoder refuses images over 16 Mi pixels, so no committed encoder can write
such a stream with image content, and the crafted empty-packet stream would
time only a fill of one value. The case is one of admission, not of time: a retirement of R8 that
leaves the general path's limit in place would refuse a stream that
`2d528c3` decodes. It belongs in the retirement's own parity tests, as a
crafted codec fixture.

## Admission and precision

The declaration sets a 6-second batch timeout and the two-hour observation
window. With the runner's harness margins, 100 ms for each of the 1,120
processes and 60 s for the session, the worst case is 6,892 seconds, so the
runner admits it.

A trial before the freeze ran the whole declaration design on project-authored
stand-ins of the same geometry, with one worker built from this change and
codec `main` `2d528c3` on both sides, so every true difference is zero.
Every batch was exact, and a session took under five minutes. Two findings
shaped the register:

- **Only R8's level-0 form runs in parallel.** At 8 workers the level-0 decodes
  ran about four times faster than at 1. The level-1 R8, R7 and R14 decodes took the
  same time at both, so their 8-worker endpoints guard the candidate, not a
  parallel baseline.
- **Placement and short operations dominate the noise.** Without CPU
  affinity, the host's two unequal cache domains gave the same decode two
  speeds, and seven and nine of 30 endpoints exceeded the +5% bound with identical
  workers in two sessions. Pinned to CPUs 0–7, as the reservation runs, two did: level-0 PAN16
  at 8 workers (an 18 ms decode, up to +7.9%), which this register drops, and
  RGB8 lossy at 1 worker (+5.5%), which passed on repetition. The whole-image
  reduction takes 5.5 ms and exceeded the bound in three of four sessions, so
  it is dropped too.

A second pinned trial, with Tok RGB8 level 0 in PAN16's place, met a burst of
other load in five of its 20 rounds. Every batch that the burst slowed was a
lossless one, and seven of those 12 endpoints then exceeded the bound. A
confirmation therefore needs the reserved CPUs and no concurrent work, and an
equal-speed candidate can still fail it on noise.

## Running a confirmation

The acquisition-code review gate in the workspace's measurement delegation
rules must pass before any corpus execution. Then:

```sh
python3 scripts/retirement_register.py --register docs/evidence/engine-route-p6-retirement-register.json declare --testdata ARTEFACTS OUT/protocol.json
python3 scripts/fixed_pair.py run --benchmark HARNESS OUT/protocol.json BASELINE CANDIDATE OUT/run
python3 scripts/retirement_register.py --register docs/evidence/engine-route-p6-retirement-register.json verify OUT/run
```

`declare` refuses any store file whose digest differs from the frozen
identity. `verify` checks that the retained run froze exactly this register,
and refuses a run of the P4 or P5 register. Publish only identities,
dimensions, error figures, verdicts, routes, times and memory.
