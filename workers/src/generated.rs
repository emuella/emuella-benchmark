//! Project-authored inputs for registers that need an image no
//! catalogued product supplies.
//!
//! Each sample is a pure integer function of its position, so the image needs
//! no external input, no stored seed file and no floating-point arithmetic,
//! and it is identical on every platform. Changing any constant here is a new
//! recipe: give it a new name.
use crate::Result;
use emuella_j2k as codec;
use std::ops::Range;

/// The identity of [`sample`] and [`encode`]'s parameters, which a generated
/// input declares as its `recipe` provenance.
pub const RECIPE: &str = "emuella-generated-scene-u16-v1";
/// The side of the scene's cells.
pub const CELL: u32 = 1024;

/// SplitMix64's finaliser over a lattice position.
fn mix(x: u32, y: u32, salt: u32) -> u32 {
    let mut h =
        ((u64::from(x) << 32) | u64::from(y)) ^ u64::from(salt).wrapping_mul(0x9e37_79b9_7f4a_7c15);
    h = (h ^ (h >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
    h = (h ^ (h >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
    (h ^ (h >> 31)) as u32
}
/// Bilinear interpolation of 10-bit lattice values spaced `cell` samples
/// apart: smooth relief in 0..=1023. `cell` is at most 1024, so the weighted
/// sum fits.
fn relief(x: u32, y: u32, cell: u32, salt: u32) -> u32 {
    let (column, row, right, down) = (x / cell, y / cell, x % cell, y % cell);
    let at = |dx: u32, dy: u32| mix(column + dx, row + dy, salt) & 1023;
    let upper = at(0, 0) * (cell - right) + at(1, 0) * right;
    let lower = at(0, 1) * (cell - right) + at(1, 1) * right;
    (upper * (cell - down) + lower * down) / (cell * cell)
}
/// A sharp-edged, flat-topped rectangle in one of every three 80-sample cells.
fn structure(x: u32, y: u32) -> u32 {
    let shape = mix(x / 80, y / 80, 4);
    let (column, row) = (x % 80, y % 80);
    let (left, top) = (4 + (shape & 15), 4 + ((shape >> 4) & 15));
    let (width, height) = (16 + ((shape >> 8) & 31), 16 + ((shape >> 13) & 31));
    let inside = (left..left + width).contains(&column) && (top..top + height).contains(&row);
    if shape.is_multiple_of(3) && inside {
        200 + ((shape >> 18) & 255)
    } else {
        0
    }
}
/// A contrast target near the corner of every cell: 16-sample patches of
/// vertical bars, horizontal bars and checks, one and then two samples wide,
/// alternating 0 and 2,047.
///
/// The codec's lossless writer sets each subband's quantisation exponent from
/// the largest coefficient it sees. The target holds the scene's largest
/// coefficient of every subband, so every cell gets the same exponents.
fn target(x: u32, y: u32) -> Option<u32> {
    let (column, row) = ((x % CELL).checked_sub(32)?, (y % CELL).checked_sub(32)?);
    if column >= 96 || row >= 16 {
        return None;
    }
    let patch = column / 16;
    let (bar, line) = (x >> (patch / 3), y >> (patch / 3));
    let on = match patch % 3 {
        0 => bar,
        1 => line,
        _ => bar + line,
    };
    Some((on & 1) * 2047)
}
/// Whether a position is in the blank gutter between cells, 16 samples wide on
/// each side of every cell boundary. It is wider than the support of two 5/3
/// decomposition levels, so a cell's coefficients do not depend on its
/// neighbours, even within one tile.
fn gutter(x: u32, y: u32) -> bool {
    let near = |at: u32| !(16..CELL - 16).contains(&(at % CELL));
    near(x) || near(y)
}
/// The scene at (`x`, `y`), a mosaic of [`CELL`]-sided images: each has a
/// blank gutter and a contrast target, and otherwise three octaves of smooth
/// relief, the structures and three bits of texture. It stays within 11 bits,
/// like satellite panchromatic imagery held in 16-bit samples.
pub fn sample(x: u32, y: u32) -> u16 {
    let value = if gutter(x, y) {
        0
    } else if let Some(contrast) = target(x, y) {
        contrast
    } else {
        100 + relief(x, y, 512, 1)
            + relief(x, y, 64, 2) / 4
            + relief(x, y, 16, 3) / 16
            + structure(x, y)
            + (mix(x, y, 5) & 7)
    };
    value as u16
}
/// An area of the scene as packed little-endian rows.
pub fn samples(x: u32, y: u32, width: u32, height: u32) -> Vec<u8> {
    let mut packed = Vec::with_capacity(width as usize * height as usize * 2);
    for row in y..y + height {
        for column in x..x + width {
            packed.extend_from_slice(&sample(column, row).to_le_bytes());
        }
    }
    packed
}
/// The extents of the cells along one image axis.
pub fn cells(extent: u32) -> impl Iterator<Item = Range<u32>> {
    (0..extent)
        .step_by(CELL as usize)
        .map(move |start| start..start.saturating_add(CELL).min(extent))
}
/// How a generated stream holds the image's [`CELL`]-sided cells.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Layout {
    /// One tile for each cell, as satellite products are usually tiled, with
    /// two decomposition levels.
    Tiles,
    /// One tile for the whole image, whose precincts are the cells, with one
    /// decomposition level: the most for which codecs before `2d528c3` served
    /// windows of a tile with several precincts.
    Precincts,
}
impl Layout {
    /// The layout that an input's `layout` provenance names.
    pub fn from_name(name: &str) -> Option<Self> {
        match name {
            "tiles-1024" => Some(Self::Tiles),
            "precincts-1024" => Some(Self::Precincts),
            _ => None,
        }
    }
    fn levels(self) -> u8 {
        match self {
            Self::Tiles => 2,
            Self::Precincts => 1,
        }
    }
}

const SOT: [u8; 2] = [0xff, 0x90];
const SOD: [u8; 2] = [0xff, 0x93];
const EOC: [u8; 2] = [0xff, 0xd9];
/// Bytes of an SOT marker segment: the marker, Lsot, Isot (2), Psot (4), TPsot
/// and TNsot.
const SOT_LENGTH: usize = 12;

/// The scene as a raw lossless classic codestream in one quality layer.
///
/// The codec's writer admits at most 16 Mi samples, so this encodes each cell
/// as its own one-tile image and joins the packets under one main header.
/// Cell boundaries fall on multiples of the code-block partition at every
/// level, so a cell codes the same at any origin. For [`Layout::Precincts`] a
/// cell's packets, one for each resolution, are the packets of one precinct
/// in position order (PCRL).
pub fn encode(width: u32, height: u32, layout: Layout) -> Result<Vec<u8>> {
    let mut header: Option<Vec<u8>> = None;
    let mut body = Vec::new();
    let mut count = 0;
    for rows in cells(height) {
        for columns in cells(width) {
            let cell = encode_cell(&columns, &rows, layout.levels())?;
            let (cell_header, packets) = split(&cell).ok_or("unexpected cell codestream")?;
            let cell_header = main_header(cell_header, width, height, layout)?;
            if *header.get_or_insert_with(|| cell_header.clone()) != cell_header {
                return Err("cells need different main headers".into());
            }
            if layout == Layout::Tiles {
                body.extend_from_slice(&tile_part_header(count, packets.len())?);
            }
            body.extend_from_slice(packets);
            count += 1;
        }
    }
    let mut joined = header.ok_or("a generated image needs an extent")?;
    if layout == Layout::Precincts {
        joined.extend_from_slice(&tile_part_header(0, body.len())?);
    }
    joined.extend_from_slice(&body);
    joined.extend_from_slice(&EOC);
    Ok(joined)
}
/// One cell as the codec's own lossless codestream.
fn encode_cell(columns: &Range<u32>, rows: &Range<u32>, levels: u8) -> Result<Vec<u8>> {
    let (width, height) = (columns.end - columns.start, rows.end - rows.start);
    let info = codec::ImageInfo::new(
        width,
        height,
        1,
        codec::SampleFormat::U16_LE,
        codec::ColorModel::Grayscale,
        codec::ComponentLayout::Interleaved,
    )
    .map_err(|e| format!("{e:?}"))?;
    codec::encode(
        codec::ImageView::Interleaved {
            info: &info,
            samples: &samples(columns.start, rows.start, width, height),
            stride_bytes: width as usize * 2,
        },
        &codec::EncodeOptions::default()
            .with_format(codec::OutputFormat::J2kCodestream)
            .with_decomposition_levels(levels),
    )
    .map_err(|e| format!("{e:?}"))
}
/// The SOT segment and SOD marker of a tile's only tile-part.
fn tile_part_header(tile: u32, packets: usize) -> Result<[u8; SOT_LENGTH + SOD.len()]> {
    let mut header = [0; SOT_LENGTH + SOD.len()];
    let tile = u16::try_from(tile).map_err(|e| e.to_string())?;
    let length = u32::try_from(header.len() + packets).map_err(|e| e.to_string())?;
    header[..2].copy_from_slice(&SOT);
    header[2..4].copy_from_slice(&10_u16.to_be_bytes());
    header[4..6].copy_from_slice(&tile.to_be_bytes());
    header[6..10].copy_from_slice(&length.to_be_bytes());
    header[11] = 1;
    header[12..].copy_from_slice(&SOD);
    Ok(header)
}
/// A codestream's main header and packets, or none if it is not exactly one
/// tile in one tile-part, with no tile-part header segments.
fn split(stream: &[u8]) -> Option<(&[u8], &[u8])> {
    let mut at = 2;
    while stream.get(at..at + 2)? != SOT {
        at += 2 + usize::from(u16::from_be_bytes(*stream.get(at + 2..)?.first_chunk()?));
    }
    let (header, tile_part) = stream.split_at(at);
    let packets = tile_part
        .get(SOT_LENGTH + SOD.len()..)?
        .strip_suffix(&EOC)?;
    tile_part
        .starts_with(&tile_part_header(0, packets.len()).ok()?)
        .then_some((header, packets))
}
/// A cell's main header, restated for the whole image in `layout`.
fn main_header(cell: &[u8], width: u32, height: u32, layout: Layout) -> Result<Vec<u8>> {
    let mut header = cell.to_vec();
    // After SOC: SIZ, of 41 bytes for one component, then COD, of 12 bytes
    // when it declares no precincts.
    if header.get(2..6) != Some(&[0xff, 0x51, 0, 41])
        || header.get(45..50) != Some(&[0xff, 0x52, 0, 12, 0])
        || header.get(54) != Some(&layout.levels())
    {
        return Err("unexpected main header".into());
    }
    let (tile_width, tile_height) = match layout {
        Layout::Tiles => (CELL, CELL),
        Layout::Precincts => (width, height),
    };
    for (at, value) in [
        (8, width),
        (12, height),
        (24, tile_width),
        (28, tile_height),
    ] {
        header[at..at + 4].copy_from_slice(&value.to_be_bytes());
    }
    if layout == Layout::Precincts {
        // Scod declares precincts, the progression order is PCRL and the
        // precinct sizes follow the transform, from the lowest resolution.
        let levels = layout.levels();
        header[48] += levels + 1;
        header[49] = 1;
        header[50] = 3;
        let full = CELL.ilog2() as u8;
        header.splice(
            59..59,
            (0..=levels).rev().map(|level| (full - level) * 0x11),
        );
    }
    Ok(header)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_recipe_is_frozen_and_stays_within_eleven_bits() {
        // Both sides of a gutter edge, a fine and a coarse target patch, and
        // three positions of the scene itself, one in its last cell.
        let chosen = [
            (15, 500),
            (16, 500),
            (33, 40),
            (82, 40),
            (511, 64),
            (700, 900),
            (8499, 8299),
        ]
        .map(|(x, y)| sample(x, y));
        assert_eq!(chosen, [0, 338, 2047, 2047, 371, 927, 906]);
        let packed = samples(8000, 8100, 500, 200);
        assert_eq!(packed.len(), 500 * 200 * 2);
        assert_eq!(packed[500 * 2 + 2..][..2], sample(8001, 8101).to_le_bytes());
        let values = packed
            .as_chunks::<2>()
            .0
            .iter()
            .map(|pair| u16::from_le_bytes(*pair));
        assert!(values.clone().max().unwrap() <= 2047);
        assert!(values.clone().max().unwrap() > values.min().unwrap() + 400);
    }

    #[test]
    fn cells_cover_an_extent_once() {
        assert_eq!(
            cells(1024).map(|cell| cell.len()).collect::<Vec<_>>(),
            [1024]
        );
        assert_eq!(
            cells(2100).collect::<Vec<_>>(),
            [0..1024, 1024..2048, 2048..2100]
        );
    }
}
