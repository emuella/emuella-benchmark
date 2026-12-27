//! The lossless D2 general encoder. The default pinned facade predates it.
use super::*;

pub(super) fn validate_request(r: &WorkerRequest) -> Result<()> {
    validate(
        r,
        Boundary::CodecOperation,
        &[
            "encoder",
            "coding",
            "decomposition_levels",
            "mct",
            "tile_width",
            "tile_height",
            "guard_bits",
            "bypass",
        ],
    )?;
    let c = &r.case;
    if c.operation != Operation::Encode
        || !c.output.lossless
        || c.reference.is_some()
        || !matches!(c.image.components, 1 | 3)
        || usize::from(c.threads) > codec::GeneralEncodeControl::MAX_THREADS
        || string(c, "encoder", "")? != "general"
        || levels(c, 0)? != 2
    {
        return Err("unsupported general encoder request: requires lossless grey or RGB D2, no reference and at most 64 threads".into());
    }
    Ok(())
}

pub(super) fn with_encoder<T>(
    c: &Case,
    view: codec::ImageView<'_>,
    use_call: impl FnOnce(&dyn Fn() -> Result<Vec<u8>>, Value) -> Result<T>,
) -> Result<T> {
    use codec::{GeneralEncodeBlockCoder as Coder, GeneralEncodeCodeBlockStyle as Style};
    let flag = |key: &str| {
        c.settings
            .get(key)
            .and_then(Value::as_bool)
            .ok_or_else(|| format!("unsupported general encode without an explicit boolean {key}"))
    };
    let dimension = |key: &str| {
        c.settings
            .get(key)
            .and_then(Value::as_u64)
            .and_then(|n| u32::try_from(n).ok())
            .filter(|&n| n > 0)
            .ok_or_else(|| format!("unsupported general encode without a positive u32 {key}"))
    };
    let mct = flag("mct")?;
    if mct && c.image.components != 3 {
        return Err("unsupported component transform on greyscale".into());
    }
    let (width, height) = (dimension("tile_width")?, dimension("tile_height")?);
    let coding = string(c, "coding", "")?;
    let bypass = flag("bypass")?;
    let (coder, guard_bits) = match (coding, bypass) {
        ("classic", _) => (Coder::Classic, 2),
        ("ht", false) => (
            Coder::HighThroughput(codec::GeneralEncodeHtPasses::Cleanup),
            3,
        ),
        _ => return Err("unsupported general coding family or bypass setting".into()),
    };
    if c.settings.get("guard_bits") != Some(&json!(guard_bits)) {
        return Err(format!(
            "unsupported general {coding} encode without guard_bits={guard_bits}"
        ));
    }

    let mut components = codec::general_encode_components(view).map_err(error)?;
    for component in &mut components {
        component.guard_bits = Some(guard_bits);
    }
    let image = codec::GeneralEncodeImage::new(c.image.width, c.image.height, &components);
    let options = codec::GeneralEncodeOptions::default()
        .with_decomposition_levels(2)
        .with_code_block_exponents(6, 6)
        .with_code_block_style(if bypass { Style::BYPASS } else { Style::NONE })
        .with_block_coder(coder)
        .with_progression(codec::ProgressionOrder::Lrcp)
        .with_component_transform(mct)
        .with_tile_size(width, height)
        .with_precinct_exponents([(15, 15); 33])
        .with_tile_parts(codec::GeneralEncodeTileParts::Single)
        .with_profile(codec::GeneralEncodeProfile::Unrestricted);
    let markers = codec::GeneralEncodeMarkers::default();
    let control = codec::GeneralEncodeControl::default().with_max_threads(usize::from(c.threads));
    let tiles = u64::from(image.width.div_ceil(width)) * u64::from(image.height.div_ceil(height));
    let profile = json!({
        "encoder": "general",
        "operation": "encode_general_with",
        "max_threads": control.max_threads,
        "coding": coding,
        "ht_passes": (coding == "ht").then_some("cleanup"),
        "bypass": bypass,
        "guard_bits": guard_bits,
        "transform": "reversible_53",
        "decomposition_levels": options.decomposition_levels,
        "multiple_component_transform": if mct { "reversible_colour_transform" } else { "none" },
        "progression_order": "lrcp",
        "quality_layers": 1,
        "tile_width": width,
        "tile_height": height,
        "tiles": tiles,
        "tile_parts_per_tile": 1,
        "code_block_exponents": options.code_block_exponents,
        "precinct_exponents": &options.precinct_exponents[..3],
    });
    use_call(
        &|| codec::encode_general_with(&image, &options, &markers, &control).map_err(error),
        profile,
    )
}
