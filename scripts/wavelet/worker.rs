//! In-memory public codec operations on authored greyscale and RGB profiles.
//! Build outside the benchmark workspace against the codec revision under test.
use emuella_j2k::*;
use std::fs::{self, File};
use std::io::Write;
use std::time::Instant;

#[cfg(feature = "meter")]
mod meter {
    include!(env!("WAVELET_METER"));
}

#[derive(Clone, Copy)]
enum Quantisation {
    Reversible,
    Derived,
    Expounded,
}

#[derive(Clone, Copy)]
struct Profile {
    side: u32,
    bits: u8,
    tile: u32,
    ht: bool,
    quantisation: Quantisation,
    rgb: bool,
    // The small-tile series controls both tile-part division and TLM.
    small_tiles: Option<(GeneralEncodeTileParts, bool)>,
}

impl Profile {
    fn named(name: &str) -> Self {
        use Quantisation::*;
        let (side, bits, tile, ht, quantisation) = match name {
            "H" => (4096, 12, 4096, true, Reversible),
            "L" => (4096, 8, 4096, true, Derived),
            "V" => (4096, 8, 4096, true, Expounded),
            "T" => (4096, 12, 1024, true, Reversible),
            "C" | "R" => (2048, 8, 1024, false, Reversible),
            "D" => (2048, 8, 2048, false, Derived),
            "A" => (4096, 8, 1024, false, Reversible),
            "B" => (4096, 12, 1024, false, Reversible),
            "G" => (4096, 8, 4096, false, Reversible),
            "I" => (2048, 8, 2048, true, Derived),
            "M" | "N" | "O" => (4096, 8, 128, false, Reversible),
            "Q" => (256, 8, 128, false, Reversible),
            _ => panic!("unknown profile"),
        };
        Self {
            side,
            bits,
            tile,
            ht,
            quantisation,
            rgb: matches!(name, "R" | "I"),
            small_tiles: match name {
                "M" | "Q" => Some((GeneralEncodeTileParts::ByResolution, true)),
                "N" => Some((GeneralEncodeTileParts::ByResolution, false)),
                "O" => Some((GeneralEncodeTileParts::Single, false)),
                _ => None,
            },
        }
    }

    fn channels(self) -> usize {
        if self.rgb { 3 } else { 1 }
    }

    fn stride(self, width: u32) -> usize {
        width as usize * usize::from(self.bits.div_ceil(8))
    }

    fn generate(self, seed: u32) -> Vec<u8> {
        let mut raw =
            Vec::with_capacity(self.stride(self.side) * self.side as usize * self.channels());
        for channel in 0..self.channels() {
            self.append_plane(&mut raw, seed.wrapping_add(channel as u32));
        }
        raw
    }

    fn append_plane(self, raw: &mut Vec<u8>, seed: u32) {
        for y in 0..self.side {
            for x in 0..self.side {
                let mut v = (x + 4099 * y).wrapping_add(seed.wrapping_mul(2_654_435_761));
                v = (v ^ (v >> 16)).wrapping_mul(2_246_822_519);
                v = (v ^ (v >> 13)).wrapping_mul(3_266_489_917);
                v ^= v >> 16;
                let edge = 53 * ((x / 127 + y / 193) % 2);
                let u = ((x + 4 * y) / 13 + edge + v % 9).wrapping_sub(4) as u8;
                if self.bits == 8 {
                    raw.push(u);
                } else {
                    let value = (u16::from(u) << 4) | ((v >> 12) & 15) as u16;
                    raw.extend(value.to_le_bytes());
                }
            }
        }
    }

    fn encode(self, raw: &[u8], threads: usize) -> (Measurement, Vec<u8>) {
        let stride = self.stride(self.side);
        let plane_bytes = stride * self.side as usize;
        assert_eq!(raw.len(), plane_bytes * self.channels());
        // Spell out the same steps as L for decoders that need every sub-band.
        let steps = [8, 8, 8, 8, 7, 7, 7, 6, 6, 6, 5, 5, 5, 4, 4, 4]
            .map(|exponent| GeneralEncodeStep::new(exponent, 0).unwrap());
        let quantisation = match self.quantisation {
            Quantisation::Reversible => GeneralEncodeQuantization::Reversible,
            Quantisation::Derived => GeneralEncodeQuantization::ScalarDerived(steps[0]),
            Quantisation::Expounded => GeneralEncodeQuantization::ScalarExpounded(&steps),
        };
        let components: Vec<_> = raw
            .chunks_exact(plane_bytes)
            .map(|plane| {
                GeneralEncodeComponent::new(self.bits, false, plane, stride)
                    .with_guard_bits(3)
                    .with_quantization(quantisation)
            })
            .collect();
        let image = GeneralEncodeImage::new(self.side, self.side, &components);
        let mut options = GeneralEncodeOptions::default()
            .with_decomposition_levels(5)
            .with_component_transform(self.rgb)
            .with_tile_size(self.tile, self.tile);
        if self.ht {
            options = options.with_block_coder(GeneralEncodeBlockCoder::HighThroughput(
                GeneralEncodeHtPasses::Cleanup,
            ));
        }
        let mut markers = GeneralEncodeMarkers::default();
        if let Some((division, tlm)) = self.small_tiles {
            options = options
                .with_decomposition_levels(3)
                .with_tile_parts(division);
            markers = markers.with_tile_part_lengths(tlm);
        }
        let control = GeneralEncodeControl::default().with_max_threads(threads);
        measure(|| encode_general_with(&image, &options, &markers, &control).unwrap())
    }

    fn decode(self, stream: &[u8], operation: &str, threads: usize) -> (Measurement, Vec<u8>) {
        let limits = DecodeLimits::default().with_max_threads(threads);
        let (size, (measurement, image)) = if operation == "whole" {
            let options = DecodeOptions::default()
                .with_mode(DecodeMode::Components)
                .with_target_layout(ComponentLayout::Planar)
                .with_limits(limits);
            (self.side, measure(|| decode(stream, &options).unwrap()))
        } else {
            let options = PartialDecodeOptions::default()
                .with_limits(limits)
                .with_target_layout(ComponentLayout::Planar)
                .with_component_domain(ComponentDomain::Image);
            let (size, options) = match operation {
                "centre" if self.side >= 512 => {
                    let offset = (self.side - 512) / 2;
                    (
                        512,
                        options.with_region(Some(Region {
                            x: offset,
                            y: offset,
                            width: 512,
                            height: 512,
                        })),
                    )
                }
                "reduced" => (
                    self.side / 4,
                    options.with_resolution(ResolutionLevel::Reduced { discard_levels: 2 }),
                ),
                "open" | "first" | "warm" | "next" | "combined" | "once"
                    if self.small_tiles.is_some() =>
                {
                    (
                        self.tile,
                        options.with_region(Some(Region {
                            x: 0,
                            y: 0,
                            width: self.tile,
                            height: self.tile,
                        })),
                    )
                }
                _ => panic!("unsupported operation for profile"),
            };
            let result = match operation {
                "centre" | "reduced" | "once" => {
                    measure(|| decode_partial(stream, &options).unwrap())
                }
                _ => source_decode(stream, operation, options),
            };
            (size, result)
        };
        assert_eq!((image.info.width, image.info.height), (size, size));
        assert_eq!(usize::from(image.info.components), self.channels());
        assert_eq!(image.info.sample_format.bits_per_sample, self.bits);
        assert!(!image.info.sample_format.signed);
        let ImageData::Planes(mut planes) = image.data else {
            panic!("expected planar output")
        };
        assert_eq!(planes.len(), self.channels());
        for plane in &planes {
            assert_eq!(plane.len(), self.stride(size) * size as usize);
        }
        let output = if self.rgb {
            planes.concat()
        } else {
            planes.pop().unwrap()
        };
        (measurement, output)
    }
}

// Count positioned reads only for diagnostics. The ordinary executable
// passes the codec's slice adapter directly to the decoder.
#[cfg(any(feature = "meter", test))]
mod diagnostic {
    use super::*;
    use std::sync::atomic::{AtomicU64, Ordering::Relaxed};

    pub struct CountedSource<'a> {
        data: SliceSource<'a>,
        calls: AtomicU64,
        bytes: AtomicU64,
    }

    impl<'a> CountedSource<'a> {
        pub fn new(data: SliceSource<'a>) -> Self {
            Self {
                data,
                calls: AtomicU64::new(0),
                bytes: AtomicU64::new(0),
            }
        }
    }

    impl CodestreamSource for CountedSource<'_> {
        fn len(&self) -> std::result::Result<u64, SourceError> {
            self.data.len()
        }

        fn read_exact_at(
            &self,
            offset: u64,
            destination: &mut [u8],
        ) -> std::result::Result<(), SourceError> {
            self.calls.fetch_add(1, Relaxed);
            self.bytes.fetch_add(destination.len() as u64, Relaxed);
            self.data.read_exact_at(offset, destination)
        }

        fn metrics(&self) -> Option<SourceMetrics> {
            let mut counts = SourceMetrics::default();
            counts.source_read_operations = self.calls.load(Relaxed);
            counts.source_bytes_requested = self.bytes.load(Relaxed);
            Some(counts)
        }
    }
}

fn source_decode(
    stream: &[u8],
    operation: &str,
    mut options: PartialDecodeOptions,
) -> (Measurement, Image) {
    let source = SliceSource::new(stream);
    #[cfg(any(feature = "meter", test))]
    let source = diagnostic::CountedSource::new(source);
    let open = || SourceDecoder::open(&source).unwrap();
    match operation {
        "open" => {
            let (measurement, decoder) = measure_source(&source, open);
            (measurement, decoder.decode(&options).unwrap())
        }
        "combined" => {
            let (measurement, (_decoder, image)) = measure_source(&source, || {
                let decoder = open();
                let image = decoder.decode(&options).unwrap();
                // Keep decoder destruction outside the measured operation.
                (decoder, image)
            });
            (measurement, image)
        }
        "first" | "warm" | "next" => {
            let decoder = open();
            if operation != "first" {
                drop(decoder.decode(&options).unwrap());
                if operation == "next" {
                    let region = options.region.as_mut().unwrap();
                    region.x += region.width;
                }
            }
            measure_source(&source, || decoder.decode(&options).unwrap())
        }
        _ => unreachable!(),
    }
}

struct Measurement {
    value: u128,
    rss_bytes: u64,
    reads: Option<(u64, u64)>,
}

fn measure_source<T>(
    source: &impl CodestreamSource,
    operation: impl FnOnce() -> T,
) -> (Measurement, T) {
    let before = source.metrics();
    let (mut measurement, output) = measure(operation);
    measurement.reads = before.zip(source.metrics()).map(|(a, b)| {
        (
            b.source_read_operations - a.source_read_operations,
            b.source_bytes_requested - a.source_bytes_requested,
        )
    });
    (measurement, output)
}

fn measure<T>(operation: impl FnOnce() -> T) -> (Measurement, T) {
    #[cfg(feature = "meter")]
    let baseline = meter::reset();
    let start = Instant::now();
    let result = operation();
    let value = start.elapsed().as_nanos();
    #[cfg(feature = "meter")]
    let value = {
        assert!(value < 10_000_000_000, "diagnostic deadline exceeded");
        meter::peak_since(baseline) as u128
    };
    (
        Measurement {
            value,
            rss_bytes: high_water_rss(),
            reads: None,
        },
        result,
    )
}

fn high_water_rss() -> u64 {
    let status = fs::read_to_string("/proc/self/status").unwrap();
    let high = status
        .lines()
        .find_map(|line| line.strip_prefix("VmHWM:"))
        .unwrap();
    high.trim()
        .strip_suffix(" kB")
        .unwrap()
        .parse::<u64>()
        .unwrap()
        * 1024
}

fn save(path: &str, bytes: &[u8]) {
    File::create_new(path).unwrap().write_all(bytes).unwrap();
}

fn main() {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    let profile = Profile::named(&args[0]);
    if args[1] == "generate" {
        assert_eq!(args.len(), 4);
        save(&args[3], &profile.generate(args[2].parse().unwrap()));
        return;
    }
    assert_eq!(args.len(), 6);
    let threads = args[2].parse().unwrap();
    assert!(matches!(threads, 1 | 8));
    let input = fs::read(&args[3]).unwrap();
    let (measurement, output) = match args[1].as_str() {
        "encode" => profile.encode(&input, threads),
        operation => profile.decode(&input, operation, threads),
    };
    match args[4].as_str() {
        "export" => save(&args[5], &output),
        "verify" => assert!(fs::read(&args[5]).unwrap() == output, "output mismatch"),
        _ => panic!("expected export or verify"),
    }
    let key = if cfg!(feature = "meter") {
        "peak_requested_bytes"
    } else {
        "operation_ns"
    };
    let extra = match measurement.reads {
        Some((reads, bytes)) => {
            format!(",\"source_read_operations\":{reads},\"source_bytes_requested\":{bytes}")
        }
        None => String::new(),
    };
    println!(
        "{{\"{key}\":{},\"rss_bytes\":{},\"output_bytes\":{}{extra}}}",
        measurement.value,
        measurement.rss_bytes,
        output.len()
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn authored_values_include_wraparound_and_little_endian_low_bits() {
        let mut profile = Profile::named("C");
        profile.side = 2;
        assert_eq!(profile.generate(17), [2, 254, 3, 255]);
        profile.bits = 12;
        assert_eq!(profile.generate(71), [231, 15, 214, 15, 44, 0, 24, 0]);
    }

    #[test]
    fn reversible_round_trip_and_parallel_agreement() {
        for name in ["H", "T", "C", "A", "B", "G", "R"] {
            let mut profile = Profile::named(name);
            profile.tile = if profile.tile == profile.side {
                128
            } else {
                64
            };
            profile.side = 128;
            let raw = profile.generate(17);
            let (_, stream) = profile.encode(&raw, 1);
            assert_eq!(profile.encode(&raw, 8).1, stream);
            assert_eq!(profile.decode(&stream, "whole", 8).1, raw);
        }
    }

    #[test]
    fn rgb_uses_planar_seeds_and_reconstructs_image_components() {
        let grey = Profile {
            side: 64,
            ..Profile::named("C")
        };
        let expected = [u32::MAX, 0, 1].map(|seed| grey.generate(seed)).concat();
        for (name, transform) in [
            ("R", WaveletTransform::Reversible53),
            ("I", WaveletTransform::Irreversible97),
        ] {
            let profile = Profile {
                side: 64,
                tile: 64,
                ..Profile::named(name)
            };
            assert_eq!(profile.generate(u32::MAX), expected);
            // Distinct constant primaries expose omitted inverse transforms or plane swaps.
            let raw = [16, 96, 224].map(|sample| vec![sample; 64 * 64]).concat();
            let (_, stream) = profile.encode(&raw, 1);
            let coding = inspect_coding(&stream).unwrap().unwrap();
            assert!(coding.component_transform);
            assert_eq!(coding.components.len(), 3);
            assert!(coding.components.iter().all(|c| c.transform == transform));
            let (_, reconstructed) = profile.decode(&stream, "whole", 1);
            assert!(
                reconstructed
                    .iter()
                    .zip(raw)
                    .all(|(&a, b)| a.abs_diff(b) <= u8::from(name == "I"))
            );
            assert_eq!(profile.decode(&stream, "reduced", 1).1.len(), 3 * 16 * 16);
        }
    }

    #[test]
    fn expounded_steps_match_the_derived_reconstruction() {
        let profile = |name| Profile {
            side: 128,
            tile: 128,
            ..Profile::named(name)
        };
        let (derived, expounded) = (profile("L"), profile("V"));
        let raw = derived.generate(17);
        let a = derived.encode(&raw, 1).1;
        let b = expounded.encode(&raw, 1).1;
        assert_ne!(a, b);
        assert_eq!(
            derived.decode(&a, "whole", 1).1,
            expounded.decode(&b, "whole", 1).1
        );
    }

    #[test]
    fn small_tiles_signal_the_requested_parts_and_length_table() {
        for (name, parts, tlm) in [
            ("M", 4, true),
            ("N", 4, false),
            ("O", 1, false),
            ("Q", 4, true),
        ] {
            let mut profile = Profile::named(name);
            assert_eq!(profile.side, if name == "Q" { 256 } else { 4096 });
            assert_eq!(profile.tile, 128);
            profile.side = 256;
            let (_, stream) = profile.encode(&profile.generate(17), 1);
            let coding = inspect_coding(&stream).unwrap().unwrap();
            assert_eq!(coding.layers, 1);
            assert_eq!(coding.progression_order, ProgressionOrder::Lrcp);
            assert_eq!(coding.components[0].decomposition_levels, 3);

            // Walk marker lengths and Psot to avoid matching bytes inside payloads.
            let mut tail = &stream[2..];
            let mut saw_tlm = false;
            while !tail.starts_with(&[0xff, 0x90]) {
                saw_tlm |= tail.starts_with(&[0xff, 0x55]);
                let length = u16::from_be_bytes(tail[2..4].try_into().unwrap());
                tail = &tail[2 + usize::from(length)..];
            }
            assert_eq!(saw_tlm, tlm);
            for tile in 0..4u16 {
                for part in 0..parts {
                    assert_eq!(tail[..4], [0xff, 0x90, 0, 10]);
                    assert_eq!(tail[4..6], tile.to_be_bytes());
                    assert_eq!(tail[10..12], [part, parts]);
                    let length = u32::from_be_bytes(tail[6..10].try_into().unwrap());
                    tail = &tail[length as usize..];
                }
            }
            assert_eq!(tail, [0xff, 0xd9]);
        }
    }

    #[test]
    fn regional_operations_return_the_requested_tile_and_isolate_source_reads() {
        let profile = Profile::named("Q");
        let raw = profile.generate(17);
        let (_, stream) = profile.encode(&raw, 1);
        let call = |operation: &str| {
            let (measurement, pixels) = profile.decode(&stream, operation, 1);
            let x = if operation == "next" { 128 } else { 0 };
            let expected: Vec<_> = raw
                .chunks_exact(256)
                .take(128)
                .flat_map(|row| &row[x..x + 128])
                .copied()
                .collect();
            assert_eq!(pixels, expected, "{operation}");
            measurement.reads
        };
        assert_eq!(call("once"), None);
        let open = call("open").unwrap();
        let first = call("first").unwrap();
        assert!(open.0 > 0 && open.1 > 0 && first.0 > 0 && first.1 > 0);
        assert_eq!(call("combined"), Some((open.0 + first.0, open.1 + first.1)));
        let warm = call("warm").unwrap();
        assert!(warm.0 <= first.0 && warm.1 <= first.1);
        assert!(call("next").is_some());
    }

    #[test]
    #[should_panic(expected = "unsupported operation for profile")]
    fn source_operations_require_the_small_tile_profiles() {
        Profile::named("A").decode(&[], "first", 1);
    }
}
