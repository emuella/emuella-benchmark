//! A single in-memory public codec operation on an authored greyscale profile.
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
struct Profile {
    side: u32,
    bits: u8,
    tile: u32,
    ht: bool,
    lossy: bool,
}

impl Profile {
    fn named(name: &str) -> Self {
        let (side, bits, tile, ht, lossy) = match name {
            "H" => (4096, 12, 4096, true, false),
            "L" => (4096, 8, 4096, true, true),
            "T" => (4096, 12, 1024, true, false),
            "C" => (2048, 8, 1024, false, false),
            "D" => (2048, 8, 2048, false, true),
            _ => panic!("unknown profile"),
        };
        Self {
            side,
            bits,
            tile,
            ht,
            lossy,
        }
    }

    fn stride(self, width: u32) -> usize {
        width as usize * usize::from(self.bits.div_ceil(8))
    }

    fn generate(self, seed: u32) -> Vec<u8> {
        let mut raw = Vec::with_capacity(self.stride(self.side) * self.side as usize);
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
        raw
    }

    fn encode(self, raw: &[u8], threads: usize) -> (u128, Vec<u8>) {
        let stride = self.stride(self.side);
        assert_eq!(raw.len(), stride * self.side as usize);
        let mut component =
            GeneralEncodeComponent::new(self.bits, false, raw, stride).with_guard_bits(3);
        if self.lossy {
            component = component.with_quantization(GeneralEncodeQuantization::ScalarDerived(
                GeneralEncodeStep::new(8, 0).unwrap(),
            ));
        }
        let components = [component];
        let image = GeneralEncodeImage::new(self.side, self.side, &components);
        let mut options = GeneralEncodeOptions::default()
            .with_decomposition_levels(5)
            .with_tile_size(self.tile, self.tile);
        if self.ht {
            options = options.with_block_coder(GeneralEncodeBlockCoder::HighThroughput(
                GeneralEncodeHtPasses::Cleanup,
            ));
        }
        let markers = GeneralEncodeMarkers::default();
        let control = GeneralEncodeControl::default().with_max_threads(threads);
        measure(|| encode_general_with(&image, &options, &markers, &control).unwrap())
    }

    fn decode(self, stream: &[u8], operation: &str, threads: usize) -> (u128, Vec<u8>) {
        let limits = DecodeLimits::default().with_max_threads(threads);
        let (size, (elapsed, image)) = if operation == "whole" {
            let options = DecodeOptions::default()
                .with_mode(DecodeMode::Components)
                .with_target_layout(ComponentLayout::Planar)
                .with_limits(limits);
            (self.side, measure(|| decode(stream, &options).unwrap()))
        } else {
            let mut options = PartialDecodeOptions::default();
            options.limits = limits;
            options.target_layout = ComponentLayout::Planar;
            let size = match operation {
                "centre" => {
                    let offset = (self.side - 512) / 2;
                    options.region = Some(Region {
                        x: offset,
                        y: offset,
                        width: 512,
                        height: 512,
                    });
                    512
                }
                "reduced" => {
                    options.resolution = ResolutionLevel::Reduced { discard_levels: 2 };
                    self.side / 4
                }
                _ => panic!("unknown operation"),
            };
            (size, measure(|| decode_partial(stream, &options).unwrap()))
        };
        assert_eq!((image.info.width, image.info.height), (size, size));
        assert_eq!(image.info.components, 1);
        assert_eq!(image.info.sample_format.bits_per_sample, self.bits);
        assert!(!image.info.sample_format.signed);
        let ImageData::Planes(mut planes) = image.data else {
            panic!("expected planar output")
        };
        assert_eq!(planes.len(), 1);
        let plane = planes.pop().unwrap();
        assert_eq!(plane.len(), self.stride(size) * size as usize);
        (elapsed, plane)
    }
}

fn measure<T>(operation: impl FnOnce() -> T) -> (u128, T) {
    #[cfg(feature = "meter")]
    let baseline = meter::reset();
    let start = Instant::now();
    let result = operation();
    let elapsed = start.elapsed().as_nanos();
    #[cfg(feature = "meter")]
    {
        assert!(elapsed < 10_000_000_000, "diagnostic deadline exceeded");
        (meter::peak_since(baseline) as u128, result)
    }
    #[cfg(not(feature = "meter"))]
    (elapsed, result)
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
    let status = fs::read_to_string("/proc/self/status").unwrap();
    let high = status
        .lines()
        .find_map(|line| line.strip_prefix("VmHWM:"))
        .unwrap();
    let bytes = high
        .trim()
        .strip_suffix(" kB")
        .unwrap()
        .parse::<u64>()
        .unwrap()
        * 1024;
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
    println!(
        "{{\"{key}\":{measurement},\"rss_bytes\":{bytes},\"output_bytes\":{}}}",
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
        for name in ["H", "C"] {
            let mut profile = Profile::named(name);
            profile.side = 128;
            profile.tile = 64;
            let raw = profile.generate(17);
            let (_, stream) = profile.encode(&raw, 1);
            assert_eq!(profile.encode(&raw, 8).1, stream);
            assert_eq!(profile.decode(&stream, "whole", 8).1, raw);
        }
    }
}
