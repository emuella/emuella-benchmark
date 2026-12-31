# Vertical wavelet probe

Use this separate Linux executable for an end-to-end comparison of two
trusted local Emuella revisions. The regular benchmark protocol and pinned
adapters are unchanged. This probe includes general encode and synthetic
single-component inputs. It measures one codec call in a fresh process.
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

| Name | Side | Bits | Tile side | Coder | Wavelet |
| --- | ---: | ---: | ---: | --- | --- |
| H | 4096 | 12 | 4096 | HT cleanup | reversible |
| L | 4096 | 8 | 4096 | HT cleanup | irreversible |
| T | 4096 | 12 | 1024 | HT cleanup | reversible |
| C | 2048 | 8 | 1024 | classic | reversible |
| D | 2048 | 8 | 2048 | classic | irreversible |

The generator produces packed unsigned greyscale from a 32-bit seed.
The integer recipe in [worker.rs](../scripts/wavelet/worker.rs) combines
ramps, steps and bounded noise with wraparound. Twelve-bit samples occupy
two little-endian bytes each. All streams use five levels, one LRCP layer,
64-square blocks and three guard bits. Irreversible coding uses a
scalar-derived step with exponent 8 and mantissa 0.

Pass a profile, `encode`, `whole`, `centre` (512-square crop) or `reduced`
(discard two levels), a thread budget of 1 or 8, the input path, then
`export` or `verify` and the expected output path. Export creates a new file.
Verify requires byte equality. Use the same baseline stream for both
decoders, compare lossless results with the input, derive crops independently
and export reference reconstructions for irreversible and reduced outputs.
Use the same raw input and compare encoded bytes for encoding.

The ordinary executable reports nanoseconds. The diagnostic executable
reports the peak live requested bytes above the starting level and refuses
a diagnostic call of ten seconds or more. Both include output length and
process high-water RSS in bytes through the operation, before file comparison.
Input reads, option setup, verification and export are outside the timer.
Discard no failed calls. The caller owns study design, resource limits,
isolation, retention of failures, output hashes and statistical comparison.
