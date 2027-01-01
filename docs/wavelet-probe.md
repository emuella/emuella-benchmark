# Vertical wavelet probe

Use this separate Linux executable for an end-to-end comparison of two
trusted local Emuella revisions. The regular benchmark protocol and pinned
adapters are unchanged. This probe includes general encode, whole and
regional decode, and synthetic greyscale and RGB inputs. Each invocation
measures one operation in a fresh process.
It cannot attribute elapsed time to a particular kernel.

Use Python 3.11 or later, the codec's toolchain, a populated offline Cargo
cache, no build overrides or Cargo configuration, a clean checkout with
the allocation meter in test support and a fresh external output directory.

```sh
codec=../emuella-j2k
revision=$(git -C "$codec" rev-parse HEAD)
out=/tmp/probe-a
python3 scripts/wavelet/build.py "$codec" "$revision" "$out"
"$out/ordinary" H generate 17 "$out/raw"
"$out/ordinary" H encode 1 "$out/raw" export "$out/stream"
"$out/ordinary" H whole 1 "$out/stream" verify "$out/raw"
"$out/meter" H whole 8 "$out/stream" verify "$out/raw"
```

The builder checks the resolved dependency identities against the source
lock, runs the worker tests and records tool, feature, lock, source and
binary identities in `build.json`. Keep the resolved lock with these records.
It builds release binaries with thin LTO, one codegen unit, SIMD and parallel
support. Record the host, CPU controls and runtime environment separately.

## Profiles

| Name | Side | Bits | Tile side | Coder | Wavelet | Components |
| --- | ---: | ---: | ---: | --- | --- | --- |
| H | 4096 | 12 | 4096 | HT cleanup | reversible | grey |
| L | 4096 | 8 | 4096 | HT cleanup | irreversible | grey |
| V | 4096 | 8 | 4096 | HT cleanup | irreversible, expounded | grey |
| T | 4096 | 12 | 1024 | HT cleanup | reversible | grey |
| C | 2048 | 8 | 1024 | classic | reversible | grey |
| D | 2048 | 8 | 2048 | classic | irreversible | grey |
| A | 4096 | 8 | 1024 | classic | reversible | grey |
| B | 4096 | 12 | 1024 | classic | reversible | grey |
| G | 4096 | 8 | 4096 | classic | reversible | grey |
| R | 2048 | 8 | 1024 | classic | reversible | RGB with RCT |
| I | 2048 | 8 | 2048 | HT cleanup | irreversible | RGB with ICT |
| M, N, O | 4096 | 8 | 128 | classic | reversible | grey |
| Q | 256 | 8 | 128 | classic | reversible | grey |

The generator produces packed unsigned samples from a 32-bit seed.
The integer recipe in [worker.rs](../scripts/wavelet/worker.rs) combines
ramps, steps and bounded noise with wraparound. Twelve-bit samples occupy
two little-endian bytes each. RGB input and decoded output concatenate
the R, G and B planes in that order. The generator increments the seed
by one per plane, wrapping at 32 bits. Decoding returns image components
after the inverse component transform.

Every stream uses one LRCP layer, 64-square blocks and three guard bits.
Profiles with tiles larger than 128 use five decomposition levels and
one tile-part per tile. L, D and I use a scalar-derived step with exponent
8 and mantissa 0. V makes L's steps explicit for readers that require
scalar-expounded quantisation. Its 16 exponents in sub-band order are
`8 8 8 8 7 7 7 6 6 6 5 5 5 4 4 4`, each with mantissa 0.

M, N, O and Q use three decomposition levels. M and N split each tile
by resolution into four tile-parts, giving 4096 parts across 1024 tiles.
M lists their lengths in a TLM marker segment. N omits TLM. O has one
tile-part per tile and no TLM. Q is a four-tile version of M for tests,
with 16 tile-parts and TLM.

## Operations

Pass a profile, an operation, a thread budget of 1 or 8, the input path, then
`export` or `verify` and the expected output path. Export creates a new file.
Verify requires byte equality. Use `encode` for raw input, `whole` for
full reconstruction, `centre` for a 512-square crop (except Q) or
`reduced` to discard two levels. Use the same baseline stream for both
decoders, compare lossless results with the input, derive crops independently
and export reference reconstructions for irreversible and reduced outputs.
Use the same raw input and compare encoded bytes for encoding.

M, N, O and Q also support the following operations on a 128-square
region at the origin. Each returns the pixels of tile 0 except `next`,
which returns tile 1 at (128, 0). All positioned reads use immutable
in-memory bytes. The thread budget applies to decoding. Opening the
source has no thread option.

| Operation | Before measurement | Measured work |
| --- | --- | --- |
| `once` | Prepare the region | One in-memory `decode_partial` |
| `open` | Prepare the source | `SourceDecoder::open` alone. Decode tile 0 afterwards to verify the result. |
| `combined` | Prepare the source | Open and decode tile 0 |
| `first` | Open | Decode tile 0 |
| `warm` | Open and decode tile 0 | Decode tile 0 again on the same decoder |
| `next` | Open and decode tile 0 | Decode tile 1 on the same decoder |

This small example extracts the two reference tiles directly from the
raw input.

```sh
"$out/ordinary" Q generate 17 "$out/q.raw"
"$out/ordinary" Q encode 1 "$out/q.raw" export "$out/q.j2k"
python3 - "$out" <<'PY'
from pathlib import Path
import sys

root = Path(sys.argv[1])
raw = (root / "q.raw").read_bytes()
for index, x in enumerate((0, 128)):
    with (root / f"tile{index}").open("xb") as tile:
        for row in range(128):
            start = 256 * row + x
            tile.write(raw[start:start + 128])
PY
"$out/ordinary" Q open 1 "$out/q.j2k" verify "$out/tile0"
"$out/meter" Q next 8 "$out/q.j2k" verify "$out/tile1"
```

The ordinary executable reports `operation_ns`. The diagnostic executable
reports `peak_requested_bytes` above the starting level and refuses a
measured operation of ten seconds or more. For positioned reads it also
reports `source_read_operations` and `source_bytes_requested` during the
measured work only. These count calls to `read_exact_at` and the sum of
their requested lengths, including repeated ranges. Both executables
report `output_bytes` and process high-water `rss_bytes` through the measured
operation, including preparation. File reads, option setup, decoder
destruction, plane concatenation, verification and export are outside the
timer. The `open` verification decode also follows the memory snapshots.
Discard no failed calls. The caller owns study design, resource limits,
isolation, retention of failures, output hashes and statistical comparison.

For matched single-thread decodes on selected streams, see the
[installed OpenJPEG and OpenJPH adapters](wavelet-external.md).
