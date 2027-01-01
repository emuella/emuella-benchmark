# External wavelet decoders

Use this optional Linux comparator with the [wavelet probe](wavelet-probe.md)
on trusted, locally generated raw codestreams. It calls the public library
APIs directly. The regular benchmark workers and their timing contracts are
unchanged. Building requires Python 3.11 or later, a C++20 compiler named
`c++`, `ldd` and installed development packages for OpenJPEG 2.5.4 and
OpenJPH 0.32.0, discoverable by `pkg-config`.

Set `ordinary` to the wavelet worker path and choose a new output directory
outside the checkout.

```sh
out=/tmp/external-probe
python3 scripts/wavelet/external.py "$out"
"$ordinary" H generate 17 "$out/raw"
"$ordinary" H encode 1 "$out/raw" export "$out/stream"
"$out/external" openjph H whole 1 "$out/stream" verify "$out/raw"
```

`build.json` records the compiler, command, package versions, source,
builder and binary hashes and the resolved shared libraries with SHA-256
hashes. The builder checks both installed codec library paths against the
loader's resolution. Recheck the complete library map and binary hash in
the measurement environment. Keep the benchmark revision, host controls,
stream identity and expected output digest with the results.

## Operations

Run `external ENGINE PROFILE OP 1 INPUT export|verify OUTPUT` once per fresh
process. All accepted inputs have unsigned, full-resolution samples.

| Engine | Profile | Operation | Output |
| --- | --- | --- | --- |
| `openjpeg` | A, B, R | `whole`, `centre` | Reversible grey U8, grey U12 or planar RGB U8 after inverse RCT |
| `openjpeg` | M, N | `whole`, `centre`, `once` | Reversible grey U8 with four parts per tile, with and without TLM respectively |
| `openjph` | H | `whole` | Reversible grey U12 |
| `openjph` | V | `whole` | Irreversible grey U8 with scalar-expounded quantisation |

OpenJPH 0.32.0 rejects L's scalar-derived QCD at header read. An L invocation
propagates that failure. Keep it separate from V and use the same V stream
for both decoders. Compare lossy reconstructions before measuring and
record any differences. Verify each decoder against its own frozen output.

A and B use a four-by-four grid of 1024-square tiles with one part per
tile. A single tile is a different workload and fails admission.
The OpenJPEG area API requests the central 512-square crop for `centre`
and the top-left 128-square tile for `once`. Both include opening the codec.
The caller owns the full tile-part inventory and stream selection. The
worker checks main-header TLM presence and quantisation, the first tile's
declared part count on A/B and M/N, image and tile geometry and component format.
It rejects other engines, settings and thread counts. OpenJPEG uses its
single calling thread by default. The worker refuses `OPJ_NUM_THREADS`.
OpenJPH has no thread setting in this API.

The timer includes stream and decoder creation, header read, decode, packing
and decoder destruction. Both libraries return integer samples. Reversible
packing rejects out-of-range samples. Irreversible OpenJPH rows can overshoot
the U8 range and are saturated to 0–255 during packing. U12 occupies two
little-endian bytes. Input file reads, main-header preflight, option setup
and reference comparison or export are outside the timer. `export` creates
a new file exclusively. `verify` requires byte equality. Only a successful
call writes JSON with `operation_ns`, `output_bytes` and `rss_bytes`, the
process high-water RSS through the operation before output handling.
Retain all failed calls separately.

## Focused checks

The opt-in checks also need `opj_compress`, `ojph_compress` and `ojph_expand`.
They build a separate `external-test` for 256-square authored inputs and
64-square centre crops, with the normal 128-square corner. A and B keep
the four-by-four grid using 64-square tiles. These checks cover
packing, independent crops, TLM, rejection paths and lossy agreement with
the installed OpenJPH application's PGM output. These checks supply no
performance evidence.

```sh
EMUELLA_WAVELET_EXTERNAL_TEST=1 python3 -m unittest discover -s tests -p test_wavelet_external.py
```
