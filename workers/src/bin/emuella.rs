use emuella_benchmark::contract::*;
use emuella_benchmark_workers::*;
use emuella_j2k as codec;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::time::Instant;

#[cfg(feature = "general-encode")]
#[path = "emuella/general.rs"]
mod general;

fn error(e: codec::J2kError) -> String {
    if let codec::J2kError::Unsupported { detail, .. } = &e
        && [
            "target-rate budget is smaller than the irreducible valid codestream",
            "target-rate budget is not attainable within the qualified non-padding tolerance",
            "irreversible HT target rate is unattainable within the bounded non-padding tolerance",
        ]
        .contains(&detail.as_str())
    {
        return format!("unattainable_rate: {detail}");
    }
    let text = format!("{e:?}");
    if text.starts_with("Unsupported") {
        format!("unsupported codec profile: {text}")
    } else {
        text
    }
}
/// The case's quality-layer limit, `max_quality_layers`: an integer from 1 to
/// 65535 on the headline `decode` access of a decode case, or none. The same
/// limit reaches `decode`, `decode_partial` and the diagnostic route entry
/// points; every other access and encode refuse it as unsupported.
fn max_quality_layers(c: &Case) -> Result<Option<u16>> {
    let Some(value) = c.settings.get("max_quality_layers") else {
        return Ok(None);
    };
    if c.operation != Operation::Decode || string(c, "access", "decode")? != "decode" {
        return Err("unsupported max_quality_layers: requires the headline decode access".into());
    }
    value
        .as_u64()
        .filter(|layers| (1..=u64::from(u16::MAX)).contains(layers))
        .map(|layers| Some(layers as u16))
        .ok_or_else(|| "max_quality_layers must be an integer in 1..=65535".into())
}
/// Whether the case requests component zero in planar storage, as a
/// single-band block reader does: the setting `planar_component` with the value
/// 0. Before codec `85fc6c0` only such a request reached the codec's
/// profile-scoped partial route for irreversible HT (R14); the general path now
/// serves it with the same samples. It selects the one component of a
/// one-component image for a region or reduced `decode` and for
/// `workspace_window_sequence`; every other use is refused as unsupported.
fn planar_component(c: &Case) -> Result<bool> {
    let Some(value) = c.settings.get("planar_component") else {
        return Ok(false);
    };
    if value.as_u64() != Some(0) {
        return Err("planar_component must be the integer 0".into());
    }
    let partial = match string(c, "access", "decode")? {
        "decode" => c.output.region.is_some() || c.output.reduction != 0,
        "workspace_window_sequence" => true,
        _ => false,
    };
    if c.operation != Operation::Decode || !partial || c.image.components != 1 {
        return Err(
            "unsupported planar_component: requires a partial decode of one component".into(),
        );
    }
    Ok(true)
}
/// `options` with the case's component selection and target layout: the codec's
/// defaults, or component zero in planar storage.
fn selected(c: &Case, options: codec::PartialDecodeOptions) -> codec::PartialDecodeOptions {
    if planar_component(c) == Ok(true) {
        options
            .with_components(codec::ComponentSelection::Indices(vec![0]))
            .with_target_layout(codec::ComponentLayout::Planar)
    } else {
        options
    }
}
fn partial(c: &Case) -> codec::PartialDecodeOptions {
    let options = codec::PartialDecodeOptions::default()
        .with_max_quality_layers(max_quality_layers(c).ok().flatten())
        .with_region(c.output.region.as_ref().map(|r| codec::Region {
            x: r.x,
            y: r.y,
            width: r.width,
            height: r.height,
        }))
        .with_resolution(if c.output.reduction == 0 {
            codec::ResolutionLevel::Full
        } else {
            codec::ResolutionLevel::Reduced {
                discard_levels: c.output.reduction,
            }
        });
    selected(c, options)
}
/// One window's request in a `workspace_window_sequence`: interleaved, or the
/// case's planar component.
fn window_request(c: &Case, window: codec::Region) -> codec::PartialDecodeOptions {
    let options = codec::PartialDecodeOptions::default()
        .with_region(Some(window))
        .with_target_layout(codec::ComponentLayout::Interleaved);
    selected(c, options)
}
fn full_options() -> codec::DecodeOptions {
    options_for(codec::ComponentLayout::Interleaved)
}
fn options_for(layout: codec::ComponentLayout) -> codec::DecodeOptions {
    codec::DecodeOptions::default()
        .with_mode(codec::DecodeMode::Components)
        .with_target_layout(layout)
}
fn pixels(image: codec::Image, expected: &ImageSpec) -> Result<Vec<u8>> {
    let info = &image.info;
    if info.width != expected.width
        || info.height != expected.height
        || info.components != expected.components
        || info.sample_format.bits_per_sample != expected.precision
        || info.sample_format.signed != expected.signed
    {
        return Err("decoded output metadata differs from requested semantics".into());
    }
    match image.data {
        codec::ImageData::Interleaved(x) => Ok(x),
        codec::ImageData::Planes(planes) => {
            let bytes = usize::from(expected.precision / 8);
            let count = expected.width as usize * expected.height as usize;
            if planes.len() != usize::from(expected.components)
                || planes.iter().any(|p| p.len() != count * bytes)
            {
                return Err("non-uniform output component geometry".into());
            }
            let mut packed = Vec::with_capacity(expected.byte_count().unwrap());
            for pixel in 0..count {
                for plane in &planes {
                    packed.extend_from_slice(&plane[pixel * bytes..(pixel + 1) * bytes]);
                }
            }
            Ok(packed)
        }
    }
}
fn decode(bytes: &[u8], c: &Case) -> Result<Vec<u8>> {
    let image = if c.output.region.is_some() || c.output.reduction != 0 {
        codec::decode_partial(bytes, &partial(c))
    } else {
        codec::decode(
            bytes,
            &full_options().with_max_quality_layers(max_quality_layers(c)?),
        )
    }
    .map_err(error)?;
    pixels(image, &c.output.image)
}
/// A declared decode access. Every access other than `decode` is verified
/// against the headline decode of the same case, outside timing, unless a
/// lossless source-backed walk serves a stream that the headline refuses.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Access {
    /// `decode`, or `decode_partial` for a region or reduction.
    Decode,
    /// Whole-image `decode_into` caller-owned interleaved storage.
    DecodeInto,
    /// Whole-image `decode_into` caller-owned planar storage, one plane per
    /// component.
    DecodeIntoPlanar,
    /// One `Part1SourceIndex` and reused `Part1DecodeWorkspace` serving a
    /// declared grid of one-component windows, as an indexed block reader does.
    IndexedWindowWalk,
    /// One source and reused `Part1DecodeWorkspace`, each window of the
    /// declared grid prepared afresh by `prepare_part1_decode_from_source`, as
    /// a block reader without a source index does.
    SourceWindowWalk,
    /// `decode_partial_into_with_workspace` over a declared window grid with
    /// one reused `Part1DecodeWorkspace`.
    WorkspaceWindowSequence,
}
impl Access {
    fn name(self) -> &'static str {
        match self {
            Self::Decode => "decode",
            Self::DecodeInto => "decode_into",
            Self::DecodeIntoPlanar => "decode_into_planar",
            Self::IndexedWindowWalk => "indexed_window_walk",
            Self::SourceWindowWalk => "source_window_walk",
            Self::WorkspaceWindowSequence => "workspace_window_sequence",
        }
    }
    /// Whether a lossless batch of this access stands without its headline
    /// check when the headline decode fails with `error`: a source-backed walk
    /// can serve a stream that the same codec's partial decode refuses.
    fn outserves_headline(self, lossless: bool, error: &str) -> bool {
        lossless
            && error.starts_with("unsupported")
            && matches!(self, Self::IndexedWindowWalk | Self::SourceWindowWalk)
    }
}
fn access(c: &Case) -> Result<(Access, Option<u32>)> {
    if c.operation == Operation::Encode
        && (c.settings.contains_key("access") || c.settings.contains_key("window"))
    {
        return Err("unsupported access or window setting for encode".into());
    }
    let access = match string(c, "access", "decode")? {
        "decode" => Access::Decode,
        "decode_into" => Access::DecodeInto,
        "decode_into_planar" => Access::DecodeIntoPlanar,
        "indexed_window_walk" => Access::IndexedWindowWalk,
        "source_window_walk" => Access::SourceWindowWalk,
        "workspace_window_sequence" => Access::WorkspaceWindowSequence,
        other => return Err(format!("unsupported decode access {other}")),
    };
    let windowed = matches!(
        access,
        Access::IndexedWindowWalk | Access::SourceWindowWalk | Access::WorkspaceWindowSequence
    );
    let window = match (windowed, c.settings.get("window")) {
        (true, Some(value)) => Some(
            value
                .as_u64()
                .filter(|window| (1..=65536).contains(window))
                .ok_or("window must be an integer in 1..=65536")? as u32,
        ),
        (true, None) => {
            return Err(format!(
                "unsupported {} without an explicit window",
                access.name()
            ));
        }
        (false, Some(_)) => {
            return Err(format!("unsupported window setting for {}", access.name()));
        }
        (false, None) => None,
    };
    if access != Access::Decode && c.output.reduction != 0 {
        return Err(format!("unsupported {} with reduction", access.name()));
    }
    if matches!(access, Access::DecodeInto | Access::DecodeIntoPlanar) && c.output.region.is_some()
    {
        return Err(format!(
            "unsupported {} region: whole-image only",
            access.name()
        ));
    }
    Ok((access, window))
}
/// The declared area: the output region, or the whole image.
fn area(c: &Case) -> codec::Region {
    c.output.region.as_ref().map_or(
        codec::Region {
            x: 0,
            y: 0,
            width: c.image.width,
            height: c.image.height,
        },
        |r| codec::Region {
            x: r.x,
            y: r.y,
            width: r.width,
            height: r.height,
        },
    )
}
/// The declared window sequence: the image-anchored `window` grid over the
/// area, row-major. The area must follow that grid, so that every window is
/// one whole grid cell clipped only by the image edge.
fn windows(c: &Case, window: u32) -> Result<Vec<codec::Region>> {
    let area = area(c);
    let aligned = |start: u32, extent: u32, limit: u32| {
        start.is_multiple_of(window)
            && (extent.is_multiple_of(window) || start.checked_add(extent) == Some(limit))
    };
    let (Some(right), Some(bottom)) = (
        area.x.checked_add(area.width),
        area.y.checked_add(area.height),
    ) else {
        return Err("window area overflows".into());
    };
    if !aligned(area.x, area.width, c.image.width) || !aligned(area.y, area.height, c.image.height)
    {
        return Err(
            "unsupported window area: it must follow the image-anchored window grid".into(),
        );
    }
    let mut sequence = vec![];
    for y in (area.y..bottom).step_by(window as usize) {
        for x in (area.x..right).step_by(window as usize) {
            sequence.push(codec::Region {
                x,
                y,
                width: window.min(right - x),
                height: window.min(bottom - y),
            });
        }
    }
    Ok(sequence)
}
/// Copy `samples` (`components_in` interleaved per pixel, rows of `window.width`)
/// into interleaved `output` at `window`, starting at output component `first`.
fn place(
    output: &mut [u8],
    c: &Case,
    window: &codec::Region,
    samples: &[u8],
    components_in: usize,
    first: usize,
) {
    let spec = &c.output.image;
    let bytes = usize::from(spec.precision / 8);
    let components = usize::from(spec.components);
    let origin = area(c);
    let pixel_in = components_in * bytes;
    for row in 0..window.height as usize {
        let source =
            &samples[row * window.width as usize * pixel_in..][..window.width as usize * pixel_in];
        let y = (window.y - origin.y) as usize + row;
        let start = (y * spec.width as usize + (window.x - origin.x) as usize) * components * bytes;
        if components_in == components {
            output[start..start + source.len()].copy_from_slice(source);
        } else {
            for (pixel, value) in source.chunks_exact(pixel_in).enumerate() {
                let at = start + pixel * components * bytes + first * bytes;
                output[at..at + pixel_in].copy_from_slice(value);
            }
        }
    }
}
fn output_buffer(c: &Case) -> Result<Vec<u8>> {
    Ok(vec![
        0_u8;
        c.output
            .image
            .byte_count()
            .ok_or("output byte count overflows")?
    ])
}
/// Caller storage for `decode_into`, written before timing so that first-touch
/// page faults fall outside the timed call.
fn touched_output_buffer(c: &Case) -> Result<Vec<u8>> {
    // `black_box` hides the zeroed allocation, so the fill is a real write.
    let mut output = std::hint::black_box(output_buffer(c)?);
    output.fill(0);
    Ok(output)
}
fn expected_format(spec: &ImageSpec) -> codec::SampleFormat {
    if spec.precision == 8 {
        codec::SampleFormat::U8
    } else {
        codec::SampleFormat::U16_LE
    }
}
/// The caller's sizing step for whole-image `decode_into` into `layout`,
/// outside timing.
fn decode_into_info(
    input: &[u8],
    c: &Case,
    layout: codec::ComponentLayout,
) -> Result<codec::ImageInfo> {
    let shape = codec::decode_shape(input, &options_for(layout)).map_err(error)?;
    let spec = &c.output.image;
    if shape.width != spec.width
        || shape.height != spec.height
        || shape.output_components != spec.components
        || shape.sample_format != expected_format(spec)
    {
        return Err("decode_into shape differs from requested semantics".into());
    }
    codec::ImageInfo::new(
        shape.width,
        shape.height,
        shape.output_components,
        shape.sample_format,
        shape.color_model,
        layout,
    )
    .map_err(error)
}
fn decode_into(input: &[u8], info: &codec::ImageInfo, mut output: Vec<u8>) -> Result<Vec<u8>> {
    let stride_bytes = info.width as usize
        * usize::from(info.components)
        * usize::from(info.sample_format.bits_per_sample / 8);
    codec::decode_into(
        input,
        &mut codec::ImageViewMut::Interleaved {
            info,
            samples: &mut output,
            stride_bytes,
        },
        &full_options(),
    )
    .map_err(error)?;
    Ok(output)
}
/// Caller storage for planar `decode_into`: one plane per component, written
/// before timing like [`touched_output_buffer`].
fn touched_planes(c: &Case) -> Result<Vec<Vec<u8>>> {
    let spec = &c.output.image;
    let plane = usize::try_from(u64::from(spec.width) * u64::from(spec.height))
        .ok()
        .and_then(|samples| samples.checked_mul(usize::from(spec.precision / 8)))
        .ok_or("output plane byte count overflows")?;
    let mut planes = std::hint::black_box(vec![vec![0_u8; plane]; usize::from(spec.components)]);
    for plane in &mut planes {
        plane.fill(0);
    }
    Ok(planes)
}
/// Run `call` on a planar target over `planes`, one tightly packed plane per
/// component.
fn with_planar_target(
    info: &codec::ImageInfo,
    planes: &mut [Vec<u8>],
    call: impl FnOnce(&mut codec::ImageViewMut<'_>) -> codec::Result<()>,
) -> Result<()> {
    let stride_bytes = info.width as usize * usize::from(info.sample_format.bits_per_sample / 8);
    let mut views = planes
        .iter_mut()
        .map(|plane| {
            codec::PlaneMut::new(
                plane,
                info.width,
                info.height,
                stride_bytes,
                info.sample_format,
            )
        })
        .collect::<codec::Result<Vec<_>>>()
        .map_err(error)?;
    call(&mut codec::ImageViewMut::Planar {
        info,
        planes: &mut views,
    })
    .map_err(error)
}
fn decode_into_planar(
    input: &[u8],
    info: &codec::ImageInfo,
    mut planes: Vec<Vec<u8>>,
) -> Result<Vec<Vec<u8>>> {
    with_planar_target(info, &mut planes, |target| {
        codec::decode_into(input, target, &options_for(codec::ComponentLayout::Planar))
    })?;
    Ok(planes)
}
/// Pack equal planes into the interleaved output every access delivers.
fn interleave(c: &Case, planes: &[Vec<u8>]) -> Result<Vec<u8>> {
    let bytes = usize::from(c.output.image.precision / 8);
    let mut output = output_buffer(c)?;
    let pixel = planes.len() * bytes;
    for (component, plane) in planes.iter().enumerate() {
        if plane.len() * planes.len() != output.len() {
            return Err("planar output size differs from requested semantics".into());
        }
        for (index, sample) in plane.chunks_exact(bytes).enumerate() {
            let at = index * pixel + component * bytes;
            output[at..at + bytes].copy_from_slice(sample);
        }
    }
    Ok(output)
}
/// One fresh index and workspace per sample, then every component's windows
/// in turn, one prepared single-component request each, as a block reader
/// fetches one band's blocks.
fn indexed_window_walk(input: &[u8], c: &Case, sequence: &[codec::Region]) -> Result<Vec<u8>> {
    let index = codec::Part1SourceIndex::new(codec::SliceSource::new(input)).map_err(error)?;
    window_walk(c, sequence, |request| index.prepare(request))
}
/// The same walk without a source index: each window's request is prepared
/// from the source afresh, as the GDAL plugin's default mode does.
fn source_window_walk(input: &[u8], c: &Case, sequence: &[codec::Region]) -> Result<Vec<u8>> {
    let source = codec::SliceSource::new(input);
    window_walk(c, sequence, |request| {
        codec::prepare_part1_decode_from_source(&source, request)
    })
}
/// One reused workspace, then every component's windows in turn, each
/// prepared by `prepare` as a one-component request and executed into a
/// freshly allocated plane.
fn window_walk<'s>(
    c: &Case,
    sequence: &[codec::Region],
    mut prepare: impl FnMut(
        codec::Part1ComponentDecodeRequest<'_>,
    ) -> codec::Result<codec::PreparedPart1Decode<'s>>,
) -> Result<Vec<u8>> {
    let spec = &c.output.image;
    let bytes = usize::from(spec.precision / 8);
    let mut output = output_buffer(c)?;
    let mut workspace = codec::Part1DecodeWorkspace::new();
    for component in 0..spec.components {
        for window in sequence {
            let prepared = prepare(codec::Part1ComponentDecodeRequest {
                component_indices: &[component],
                region: codec::TileRegionRequest {
                    x: window.x,
                    y: window.y,
                    width: window.width,
                    height: window.height,
                },
                discard_levels: 0,
                max_layers: None,
            })
            .map_err(error)?;
            let info = prepared.info().clone();
            let [plane] = prepared.component_info() else {
                return Err("walked window did not return one component".into());
            };
            if plane.width != window.width
                || plane.height != window.height
                || plane.sample_format != expected_format(spec)
            {
                return Err("walked window geometry differs from requested semantics".into());
            }
            let stride = window.width as usize * bytes;
            let mut samples = vec![0_u8; stride * window.height as usize];
            {
                let mut planes = [codec::PlaneMut::new(
                    &mut samples,
                    window.width,
                    window.height,
                    stride,
                    plane.sample_format,
                )
                .map_err(error)?];
                codec::execute_prepared_part1_decode(
                    &prepared,
                    &mut codec::ImageViewMut::Planar {
                        info: &info,
                        planes: &mut planes,
                    },
                    &mut workspace,
                    &codec::Part1ExecutionOptions::default(),
                )
                .map_err(error)?;
            }
            place(&mut output, c, window, &samples, 1, usize::from(component));
        }
    }
    Ok(output)
}
/// The caller's sizing step for the window sequence, outside timing.
fn window_template(input: &[u8], c: &Case) -> Result<codec::ImageInfo> {
    let info = codec::decode_partial_info(input, &window_request(c, area(c))).map_err(error)?;
    let spec = &c.output.image;
    if info.width != spec.width
        || info.height != spec.height
        || info.components != spec.components
        || info.sample_format != expected_format(spec)
    {
        return Err("window sequence shape differs from requested semantics".into());
    }
    Ok(info)
}
/// One fresh workspace per sample, reused by every window in turn.
fn workspace_window_sequence(
    input: &[u8],
    c: &Case,
    sequence: &[codec::Region],
    template: &codec::ImageInfo,
) -> Result<Vec<u8>> {
    let components = usize::from(template.components);
    let bytes = usize::from(template.sample_format.bits_per_sample / 8);
    let mut output = output_buffer(c)?;
    let mut workspace = codec::Part1DecodeWorkspace::new();
    for window in sequence {
        let info = codec::ImageInfo::new(
            window.width,
            window.height,
            template.components,
            template.sample_format,
            template.color_model,
            template.layout,
        )
        .map_err(error)?;
        let stride_bytes = window.width as usize * components * bytes;
        let mut samples = vec![0_u8; stride_bytes * window.height as usize];
        let mut decode_window = |target: &mut codec::ImageViewMut<'_>| {
            let request = window_request(c, *window);
            codec::decode_partial_into_with_workspace(input, target, &request, &mut workspace)
                .map_err(error)
        };
        if template.layout == codec::ComponentLayout::Planar {
            // One component, so its plane is the packed window.
            let mut planes = [codec::PlaneMut::new(
                &mut samples,
                window.width,
                window.height,
                stride_bytes,
                template.sample_format,
            )
            .map_err(error)?];
            decode_window(&mut codec::ImageViewMut::Planar {
                info: &info,
                planes: &mut planes,
            })?;
        } else {
            decode_window(&mut codec::ImageViewMut::Interleaved {
                info: &info,
                samples: &mut samples,
                stride_bytes,
            })?;
        }
        place(&mut output, c, window, &samples, components, 0);
    }
    Ok(output)
}
fn sha256(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
/// The case's headline call through the codec's core diagnostic entry point.
fn headline_with_route(
    stream: &[u8],
    c: &Case,
) -> Result<(codec::Image, emuella_j2k_core::DecodeRoute)> {
    if c.output.region.is_some() || c.output.reduction != 0 {
        emuella_j2k_core::decode_partial_with_route(stream, &partial(c))
    } else {
        emuella_j2k_core::decode_with_route(
            stream,
            &full_options().with_max_quality_layers(max_quality_layers(c)?),
        )
    }
    .map_err(error)
}
/// The routes the codec reports, through its core diagnostic entry points, for
/// the case's headline call and, for a windowed access, for the first window
/// of its sequence. Outside timing; the routed headline output must match the
/// recorded digest. A non-default access reports no route of its own: these
/// name the route of the equivalent headline or window `decode_partial`.
/// Planar `decode_into` also reports the bytes its reusable workspace retains
/// after one call, which only a component request decoded on the general Part 1
/// path uses.
fn routes(
    stream: &[u8],
    c: &Case,
    access: Access,
    window: Option<u32>,
    digest: &str,
) -> Result<serde_json::Map<String, serde_json::Value>> {
    let (image, route) = headline_with_route(stream, c)?;
    if sha256(&pixels(image, &c.output.image)?) != digest {
        return Err("routed headline output differs from the recorded digest".into());
    }
    let mut observed = serde_json::Map::new();
    observed.insert("headline_route".into(), serde_json::json!(route.name()));
    if let Some(window) = window {
        let first = *windows(c, window)?
            .first()
            .ok_or("window sequence is empty")?;
        let (_, route) =
            emuella_j2k_core::decode_partial_with_route(stream, &window_request(c, first))
                .map_err(error)?;
        observed.insert("first_window_route".into(), serde_json::json!(route.name()));
    }
    if access == Access::DecodeIntoPlanar {
        let info = decode_into_info(stream, c, codec::ComponentLayout::Planar)?;
        let mut planes = touched_planes(c)?;
        let mut workspace = codec::Part1DecodeWorkspace::new();
        with_planar_target(&info, &mut planes, |target| {
            codec::decode_into_with_workspace(
                stream,
                target,
                &options_for(codec::ComponentLayout::Planar),
                &mut workspace,
            )
        })?;
        if sha256(&interleave(c, &planes)?) != digest {
            return Err("workspace planar output differs from the recorded digest".into());
        }
        observed.insert(
            "decode_into_workspace_retained_bytes".into(),
            serde_json::json!(workspace.retained_heap_bytes()),
        );
    }
    Ok(observed)
}
/// Refuse a decode input whose stream, geometry or coding family differs from
/// the case's declared source image.
fn check_decode_input(input: &[u8], c: &Case, coding: &str) -> Result<()> {
    msi::validate_stream(input, &c.image)?;
    let metadata = codec::inspect(input, &codec::InspectOptions::default()).map_err(error)?;
    let actual = metadata
        .image
        .ok_or("codec did not report input geometry")?;
    if actual.width != c.image.width
        || actual.height != c.image.height
        || actual.components != c.image.components
        || actual.sample_format.bits_per_sample != c.image.precision
        || actual.sample_format.signed != c.image.signed
    {
        return Err("input metadata differs from declared source image".into());
    }
    let expected = if coding == "classic" {
        codec::EntropyCoder::ClassicTier1
    } else {
        codec::EntropyCoder::HtBlockCoding
    };
    if metadata.codestream.and_then(|x| x.entropy_coder) != Some(expected) {
        return Err("input coding family differs from requested coding".into());
    }
    Ok(())
}
/// Write the general Part 1 path's output for one `decode` case as a new raw
/// reference at `path`, and describe it. The case is a lossless classic region
/// or reduction, or any irreversible HT request: no approved product holds the
/// exact output of a lossy stream, even for the whole image.
///
/// The reference comes from `SourceDecoder`, which serves every request
/// through the general path alone, never from the routed `decode_partial`
/// that a retirement confirmation measures. The routed output is decoded once
/// more only to report its route and whether it equals the reference, which
/// is what a confirmation's baseline must reproduce. The path must not exist.
fn export_reference(c: &Case, path: &std::path::Path) -> Result<serde_json::Value> {
    // `Case::validate` requires a decode reference, which is what this
    // writes, so the input stands in for it during validation only.
    let mut checked = c.clone();
    checked.reference = Some(c.input.clone());
    checked.validate().map_err(|e| e.to_string())?;
    let partial_request = c.output.region.is_some() || c.output.reduction != 0;
    let (coding, setting) = if c.output.lossless {
        ("classic", "access")
    } else {
        ("ht", "planar_component")
    };
    if c.operation != Operation::Decode
        || c.reference.is_some()
        || c.output.colour != "native"
        || c.output.container != "j2k"
        || c.settings
            .keys()
            .any(|key| key != "coding" && key != "access" && key != setting)
        || string(c, "coding", "")? != coding
        || string(c, "access", "decode")? != "decode"
        || (c.output.lossless && !partial_request)
    {
        return Err(
            "reference export requires a native decode case with no reference: a lossless \
             classic region or reduction, or a lossy ht request"
                .into(),
        );
    }
    planar_component(c)?;
    let input = asset(&c.input)?;
    check_decode_input(&input, c, coding)?;
    let general = codec::SourceDecoder::open(codec::SliceSource::new(&input))
        .and_then(|decoder| decoder.decode(&partial(c)))
        .map_err(error)?;
    let general = pixels(general, &c.output.image)?;
    let (routed, route) = headline_with_route(&input, c)?;
    let routed_identical = pixels(routed, &c.output.image)? == general;
    write_new(path, &general)?;
    Ok(serde_json::json!({
        "sha256": sha256(&general),
        "bytes": general.len(),
        "general_path": "SourceDecoder",
        "routed_route": route.name(),
        "routed_identical": routed_identical,
    }))
}
/// Write a project-authored lossless classic stream for one region `decode`
/// case at `stream`, the region's reference at `reference`, and describe both.
///
/// The case's input provenance names the `recipe` and `layout`; the image is
/// that recipe over the case's declared geometry ([`generated::encode`]). The
/// reference is the region as `prepare_part1_decode_from_source` decodes it,
/// the one request form that, before codec `2d528c3`, served every layout of a
/// component over 64 Mi samples. The stream is lossless, so that decode of
/// every row of cells, and the reference, must equal the same area of the
/// scene; the export is refused otherwise. Neither path may exist, and a
/// refused case creates neither.
fn export_generated(
    c: &Case,
    stream: &std::path::Path,
    reference: &std::path::Path,
) -> Result<serde_json::Value> {
    // As in `export_reference`, the input stands in for the reference that
    // this writes. The caller compares the input's declared digest with the
    // written stream's, which this reports.
    let mut checked = c.clone();
    checked.reference = Some(c.input.clone());
    checked.validate().map_err(|e| e.to_string())?;
    let provenance = |key| c.input.provenance.get(key).map(String::as_str);
    let layout = provenance("layout").and_then(generated::Layout::from_name);
    let (Some(layout), Some(region)) = (layout, &c.output.region) else {
        return Err("a generated input requires a known layout and an output region".into());
    };
    if c.operation != Operation::Decode
        || c.reference.is_some()
        || !c.output.lossless
        || c.output.reduction != 0
        || c.output.colour != "native"
        || c.output.container != "j2k"
        || !c.settings.keys().eq(["coding"])
        || string(c, "coding", "")? != "classic"
        || (c.image.components, c.image.precision, c.image.signed) != (1, 16, false)
        || provenance("recipe") != Some(generated::RECIPE)
    {
        return Err(format!(
            "a generated input requires a lossless native classic region decode case of one \
             unsigned 16-bit component, with no reference and the recipe {}",
            generated::RECIPE
        ));
    }
    let encoded = generated::encode(c.image.width, c.image.height, layout)?;
    check_decode_input(&encoded, c, "classic")?;
    let decoded = |region: Region| {
        let mut part = c.clone();
        part.output.image.width = region.width;
        part.output.image.height = region.height;
        let expected = generated::samples(region.x, region.y, region.width, region.height);
        part.output.region = Some(region);
        let decoded = source_window_walk(&encoded, &part, &[area(&part)])?;
        if decoded != expected {
            return Err("the generated stream does not decode to its scene".to_owned());
        }
        Ok(decoded)
    };
    for rows in generated::cells(c.image.height) {
        decoded(Region {
            x: 0,
            y: rows.start,
            width: c.image.width,
            height: rows.end - rows.start,
        })?;
    }
    let region = decoded(region.clone())?;
    write_new(stream, &encoded)?;
    write_new(reference, &region)?;
    Ok(serde_json::json!({
        "stream": { "sha256": sha256(&encoded), "bytes": encoded.len() },
        "reference": { "sha256": sha256(&region), "bytes": region.len() },
        "scene_identical": true,
    }))
}
/// The decomposition levels and the target rate of a case. Only a lossy encode
/// has a rate; it requires two levels and an `f32` rate.
fn encode_settings(c: &Case) -> Result<(u8, f32)> {
    let levels = levels(c, if c.output.lossless { 0 } else { 2 })?;
    if !c.output.lossless && c.operation == Operation::Encode && levels != 2 {
        return Err("unsupported lossy decomposition count (requires 2)".into());
    }
    if c.output.lossless || c.operation == Operation::Decode {
        return Ok((levels, 1.0));
    }
    if !c.settings.contains_key("target_bpp") {
        return Err("unsupported lossy encode without target_bpp".into());
    }
    let rate = number(c, "target_bpp", 1.0)?;
    if (rate as f32) as f64 != rate {
        return Err("unsupported target_bpp: must be exactly representable as f32".into());
    }
    Ok((levels, rate as f32))
}
/// The facade's description of the case's packed interleaved source image.
fn source_info(c: &Case) -> Result<codec::ImageInfo> {
    codec::ImageInfo::new(
        c.image.width,
        c.image.height,
        c.image.components,
        expected_format(&c.image),
        if c.image.components == 1 {
            codec::ColorModel::Grayscale
        } else if c.image.components == 3 {
            codec::ColorModel::Rgb
        } else {
            codec::ColorModel::Unknown
        },
        codec::ComponentLayout::Interleaved,
    )
    .map_err(error)
}
fn source_view<'a>(input: &'a [u8], info: &'a codec::ImageInfo) -> codec::ImageView<'a> {
    codec::ImageView::Interleaved {
        info,
        samples: input,
        stride_bytes: info.width as usize
            * usize::from(info.components)
            * usize::from(info.sample_format.bits_per_sample / 8),
    }
}
fn encode(
    input: &[u8],
    c: &Case,
    info: &codec::ImageInfo,
    coding: &str,
    levels: u8,
    rate: f32,
) -> Result<Vec<u8>> {
    let view = source_view(input, info);
    match (coding, c.output.lossless) {
        ("ht", true) => codec::encode_htj2k(
            view,
            &codec::Htj2kEncodeOptions::default().with_decomposition_levels(levels),
        ),
        ("ht", false) => {
            codec::encode_htj2k_lossy(view, &codec::Htj2kLossyEncodeOptions::new(rate))
        }
        _ => codec::encode(
            view,
            &codec::EncodeOptions::default()
                .with_format(codec::OutputFormat::J2kCodestream)
                .with_decomposition_levels(levels)
                .with_transform(if c.output.lossless {
                    codec::WaveletTransform::Reversible53
                } else {
                    codec::WaveletTransform::Irreversible97
                })
                .with_quality(if c.output.lossless {
                    codec::EncodeQuality::Lossless
                } else {
                    codec::EncodeQuality::TargetRate {
                        bits_per_pixel: rate,
                    }
                }),
        ),
    }
    .map_err(error)
}
/// Prepare one direct call for both batch sampling and untimed export. Borrowed
/// input descriptors and general encoder settings live outside every timer.
fn with_encoder<T>(
    c: &Case,
    input: &[u8],
    use_call: impl FnOnce(&dyn Fn() -> Result<Vec<u8>>, Value) -> Result<T>,
) -> Result<T> {
    raw(input, &c.image)?;
    let info = source_info(c)?;
    #[cfg(feature = "general-encode")]
    if c.settings.contains_key("encoder") {
        return general::with_encoder(c, source_view(input, &info), use_call);
    }
    let coding = string(c, "coding", "classic")?;
    let (levels, rate) = encode_settings(c)?;
    let mct = if coding == "classic" && c.image.components == 3 {
        if c.output.lossless {
            "reversible_colour_transform"
        } else {
            "irreversible_colour_transform"
        }
    } else {
        "none"
    };
    use_call(
        &|| encode(input, c, &info, coding, levels, rate),
        encode_profile(coding, levels, mct),
    )
}

/// Export the exact lossless stream without taking a timing sample.
fn export_encode(c: Case, stream: &std::path::Path) -> Result<Value> {
    let request = WorkerRequest {
        schema_version: SCHEMA_VERSION,
        request_id: c.id.clone(),
        case: c,
        protocol: Protocol::default(),
        diagnostic: false,
    };
    let c = &request.case;
    if c.operation != Operation::Encode
        || !c.output.lossless
        || c.reference.is_some()
        || levels(c, 0)? != 2
        || (!c.settings.contains_key("encoder") && string(c, "coding", "")? != "classic")
    {
        return Err(
            "export requires a general or classic lossless D2 encode without a reference".into(),
        );
    }
    validate_operation(&request)?;
    let input = asset(&c.input)?;
    setup_threads(c)?;
    with_encoder(c, &input, |encode, profile| {
        let encoded = encode()?;
        if decode(&encoded, c)? != input {
            return Err("encoded stream does not decode to its source".into());
        }
        write_new(stream, &encoded)?;
        Ok(json!({
            "sha256": sha256(&encoded),
            "bytes": encoded.len(),
            "source_exact": true,
            "encode_profile": profile,
        }))
    })
}
/// Write the HT codestream of one `ht` encode case at `stream`, and describe it.
///
/// The case's settings are those of an encode batch: `decomposition_levels`,
/// and `target_bpp` for a lossy stream. The written stream's headline decode is
/// compared with the source: a lossless stream must reproduce it exactly, and a
/// lossy one must reach the case's PSNR floor. The export is refused otherwise.
/// The path must not exist, and a refused case creates nothing.
fn export_ht(c: &Case, stream: &std::path::Path) -> Result<serde_json::Value> {
    let request = WorkerRequest {
        schema_version: SCHEMA_VERSION,
        request_id: c.id.clone(),
        case: c.clone(),
        protocol: Protocol::default(),
        diagnostic: false,
    };
    validate(
        &request,
        Boundary::CodecOperation,
        &["coding", "decomposition_levels", "target_bpp"],
    )?;
    if c.operation != Operation::Encode
        || c.reference.is_some()
        || string(c, "coding", "")? != "ht"
        || (c.output.lossless && c.settings.contains_key("target_bpp"))
    {
        return Err("ht export requires an ht encode case with no reference".into());
    }
    let (levels, rate) = encode_settings(c)?;
    let input = asset(&c.input)?;
    let source = raw(&input, &c.image)?;
    let encoded = encode(&input, c, &source_info(c)?, "ht", levels, rate)?;
    let (decoded, route) = headline_with_route(&encoded, c)?;
    let decoded = raw(&pixels(decoded, &c.output.image)?, &c.output.image)?;
    let quality = emuella_benchmark::metrics::measure(&source, &decoded, &c.output.image)
        .map_err(|e| e.to_string())?;
    if c.output.lossless && !quality.exact {
        return Err("the ht stream does not decode to its source".into());
    }
    if let (Some(psnr), Some(floor)) = (quality.psnr_db, c.output.minimum_psnr_db)
        && psnr < floor
    {
        return Err(format!(
            "the ht stream's PSNR of {psnr} dB is below the case's floor"
        ));
    }
    write_new(stream, &encoded)?;
    Ok(serde_json::json!({
        "sha256": sha256(&encoded),
        "bytes": encoded.len(),
        "source_exact": quality.exact,
        "source_psnr_db": quality.psnr_db,
        "routed_route": route.name(),
    }))
}
/// Create `path` exclusively with `bytes`.
fn write_new(path: &std::path::Path, bytes: &[u8]) -> Result<()> {
    use std::io::Write;
    std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .and_then(|mut file| file.write_all(bytes))
        .map_err(|e| e.to_string())
}
fn validate_operation(r: &WorkerRequest) -> Result<(Access, Option<u32>, &str)> {
    #[cfg(feature = "general-encode")]
    if r.case.settings.contains_key("encoder") {
        general::validate_request(r)?;
        return Ok((Access::Decode, None, string(&r.case, "coding", "")?));
    }
    validate(
        r,
        Boundary::CodecOperation,
        &[
            "coding",
            "decomposition_levels",
            "target_bpp",
            "access",
            "window",
            "max_quality_layers",
            "planar_component",
        ],
    )?;
    let c = &r.case;
    let (access, window) = access(c)?;
    max_quality_layers(c)?;
    planar_component(c)?;
    let coding = string(c, "coding", "classic")?;
    if !["classic", "ht"].contains(&coding) {
        return Err("unsupported coding family".into());
    }
    if c.operation == Operation::Decode
        && (c.settings.contains_key("decomposition_levels")
            || c.settings.contains_key("target_bpp"))
    {
        return Err("unsupported decode encoder settings".into());
    }
    if c.output.lossless && c.settings.contains_key("target_bpp") {
        return Err("unsupported lossless target_bpp".into());
    }
    Ok((access, window, coding))
}
fn setup_threads(c: &Case) -> Result<()> {
    // Each batch is a fresh process with one request. The process-global pool
    // carries the thread budget and this ordinary thread issues every codec
    // call, so the codec's parallel paths are not behind a nested-pool guard.
    rayon::ThreadPoolBuilder::new()
        .num_threads(usize::from(c.threads))
        .build_global()
        .map_err(|e| e.to_string())
}
fn run(r: &WorkerRequest, export: Option<&std::path::Path>) -> Result<WorkerResponse> {
    if export.is_some()
        && (r.case.operation != Operation::Encode
            || !r.case.output.lossless
            || r.case.settings.contains_key("encoder")
            || r.case.settings.get("coding") != Some(&serde_json::json!("classic"))
            || r.case.settings.get("decomposition_levels") != Some(&serde_json::json!(2))
            || r.case.threads != 1
            || r.protocol.warmup != 0
            || r.protocol.samples_per_batch != 1
            || r.diagnostic)
    {
        return Err("export requires one classic lossless D2 single-thread encode, without warmup or diagnostics".into());
    }
    let (access, window, coding) = validate_operation(r)?;
    let c = &r.case;
    let input = asset(&c.input)?;
    if c.operation == Operation::Decode {
        check_decode_input(&input, c, coding)?;
    }
    setup_threads(c)?;
    let execution_context = serde_json::json!({
        "kind": "direct_global",
        "global_threads": rayon::current_num_threads(),
        "caller_in_rayon_pool": rayon::current_thread_index().is_some(),
    });
    let mut encode_profile = None;
    let mut diagnostic_stream = None;
    let mut digests = vec![];
    let mut result = {
        if c.operation == Operation::Encode {
            with_encoder(c, &input, |encode, profile| {
                encode_profile = Some(profile);
                let result = run_samples(r, encode, |stream| {
                    digests.push(sha256(&stream));
                    if let Some(path) = export {
                        write_new(path, &stream)?;
                    }
                    Ok((
                        raw(&decode(&stream, c)?, &c.output.image)?,
                        stream.len() as u64,
                    ))
                })?;
                if r.diagnostic {
                    diagnostic_stream = Some(encode()?);
                }
                Ok(result)
            })
        } else {
            let record = |bytes: Vec<u8>| {
                digests.push(sha256(&bytes));
                Ok((raw(&bytes, &c.output.image)?, bytes.len() as u64))
            };
            match (access, window) {
                (Access::Decode, _) => run_samples(r, || decode(&input, c), record),
                (Access::DecodeInto, _) => {
                    let info = decode_into_info(&input, c, codec::ComponentLayout::Interleaved)?;
                    run_prepared_samples(
                        r,
                        || touched_output_buffer(c),
                        |output| decode_into(&input, &info, output),
                        record,
                    )
                }
                (Access::DecodeIntoPlanar, _) => {
                    let info = decode_into_info(&input, c, codec::ComponentLayout::Planar)?;
                    let mut record = record;
                    run_prepared_samples(
                        r,
                        || touched_planes(c),
                        |planes| decode_into_planar(&input, &info, planes),
                        |planes| record(interleave(c, &planes)?),
                    )
                }
                (Access::IndexedWindowWalk, Some(window)) => {
                    let sequence = windows(c, window)?;
                    run_samples(r, || indexed_window_walk(&input, c, &sequence), record)
                }
                (Access::SourceWindowWalk, Some(window)) => {
                    let sequence = windows(c, window)?;
                    run_samples(r, || source_window_walk(&input, c, &sequence), record)
                }
                (Access::WorkspaceWindowSequence, Some(window)) => {
                    let sequence = windows(c, window)?;
                    let template = window_template(&input, c)?;
                    run_samples(
                        r,
                        || workspace_window_sequence(&input, c, &sequence, &template),
                        record,
                    )
                }
                _ => Err("windowed access lacks its window".into()),
            }
        }
    }?;
    let digest = digests.first().ok_or("no verified output")?;
    if digests.iter().any(|other| other != digest) {
        return Err("output changed between samples".into());
    }
    // Peak RSS was observed above; the headline cross-check below is outside it.
    let decode_output = if c.operation == Operation::Decode {
        let mut record = serde_json::json!({
            "access": access.name(),
            "sha256": digest,
            "verified_outputs": digests.len(),
            "headline_verified": access != Access::Decode,
        });
        if access != Access::Decode {
            match decode(&input, c) {
                Ok(headline) if sha256(&headline) == *digest => {}
                Ok(_) => {
                    return Err(format!(
                        "{} output differs from headline decode",
                        access.name()
                    ));
                }
                // A source-backed walk can serve a stream that this codec's
                // partial decode refuses. `record` has already required every
                // lossless output to equal the reference exactly.
                Err(refusal) if access.outserves_headline(c.output.lossless, &refusal) => {
                    record["headline_verified"] = serde_json::json!(false);
                    record["headline_refusal"] = serde_json::json!(refusal);
                }
                Err(e) => return Err(e),
            }
        }
        Some(record)
    } else {
        None
    };
    if r.diagnostic {
        let stream = diagnostic_stream.unwrap_or(input);
        if let Some(record) = &decode_output
            && record.get("headline_refusal").is_none()
        {
            let digest = record["sha256"].as_str().ok_or("missing decode digest")?;
            let observed = routes(&stream, c, access, window, digest)?;
            result.diagnostics.extend(observed);
        }
        let started = Instant::now();
        match codec::prepare_part1_decode(&stream, &partial(c)) {
            Ok(plan) => {
                result.diagnostics.insert(
                    "preparation_ns".into(),
                    serde_json::json!(started.elapsed().as_nanos() as u64),
                );
                let info = plan.info().clone();
                let stride =
                    info.width as usize * usize::from(info.sample_format.bits_per_sample / 8);
                let mut buffers =
                    vec![vec![0_u8; stride * info.height as usize]; usize::from(info.components)];
                let mut planes = buffers
                    .iter_mut()
                    .map(|b| {
                        codec::PlaneMut::new(b, info.width, info.height, stride, info.sample_format)
                    })
                    .collect::<codec::Result<Vec<_>>>()
                    .map_err(error)?;
                let mut target = codec::ImageViewMut::Planar {
                    info: &info,
                    planes: &mut planes,
                };
                let mut workspace = codec::Part1DecodeWorkspace::new();
                let started = Instant::now();
                let counters = codec::execute_prepared_part1_decode(
                    &plan,
                    &mut target,
                    &mut workspace,
                    &codec::Part1ExecutionOptions::default().with_collect_work_counters(true),
                );
                let execution_ns = started.elapsed().as_nanos() as u64;
                match counters {
                    Ok(work) => {
                        let diagnostic_pixels = pixels(
                            codec::Image {
                                info: info.clone(),
                                component_info: plan.component_info().to_vec(),
                                data: codec::ImageData::Planes(buffers),
                            },
                            &c.output.image,
                        )?;
                        if diagnostic_pixels != decode(&stream, c)? {
                            return Err(
                                "diagnostic prepared output differs from headline decode".into()
                            );
                        }
                        result
                            .diagnostics
                            .insert("execution_output_verified".into(), serde_json::json!(true));
                        result.diagnostics.insert(
                            "execution_work".into(),
                            serde_json::json!({
                                "code_blocks_decoded": work.code_blocks_decoded,
                                "tier1_coefficients": work.tier1_coefficients,
                                "dwt_samples": work.dwt_samples,
                                "synthesis_coefficients_loaded": work.synthesis_coefficients_loaded,
                                "synthesis_horizontal_values": work.synthesis_horizontal_values,
                                "synthesis_vertical_values": work.synthesis_vertical_values,
                                "synthesis_lifting_updates": work.synthesis_lifting_updates,
                                "synthesis_output_samples": work.synthesis_output_samples,
                                "windowed_synthesis_component_tiles":
                                    work.windowed_synthesis_component_tiles,
                                "full_synthesis_component_tiles":
                                    work.full_synthesis_component_tiles,
                                "retained_workspace_bytes": workspace.retained_heap_bytes(),
                                "execution_ns": execution_ns,
                            }),
                        );
                    }
                    Err(e) => {
                        result.diagnostics.insert(
                            "execution_diagnostics_unsupported".into(),
                            serde_json::json!(format!("{e:?}")),
                        );
                    }
                }
            }
            Err(e) => {
                result.diagnostics.insert(
                    "unsupported_reason".into(),
                    serde_json::json!(format!("{e:?}")),
                );
            }
        }
    }
    if r.diagnostic && !result.diagnostics.contains_key("unsupported_reason") {
        let observations = std::mem::take(&mut result.diagnostics);
        result
            .diagnostics
            .insert("observations".into(), serde_json::json!(observations));
    }
    if let Some(profile) = encode_profile {
        result.diagnostics.insert("encode_profile".into(), profile);
        result.diagnostics.insert(
            "encode_output".into(),
            json!({"sha256": digest, "verified_outputs": digests.len()}),
        );
    }
    if let Some(value) = decode_output {
        result.diagnostics.insert("decode_output".into(), value);
    }
    result
        .diagnostics
        .insert("execution_context".into(), execution_context);
    Ok(result)
}
fn main() {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    if args.first().is_some_and(|arg| arg == "--export-lossless") {
        let result = (|| -> Result<()> {
            if args.len() != 4 {
                return Err(
                    "usage: worker --export-lossless REQUEST RESPONSE NEW_CODESTREAM".into(),
                );
            }
            let request =
                serde_json::from_slice(&std::fs::read(&args[1]).map_err(|e| e.to_string())?)
                    .map_err(|e| e.to_string())?;
            let response = run(&request, Some(std::path::Path::new(&args[3])))?;
            use std::io::Write;
            std::fs::OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&args[2])
                .map_err(|e| e.to_string())?
                .write_all(&serde_json::to_vec_pretty(&response).map_err(|e| e.to_string())?)
                .map_err(|e| e.to_string())?;
            Ok(())
        })();
        if let Err(error) = result {
            eprintln!("{error}");
            std::process::exit(1);
        }
    } else if args.first().is_some_and(|arg| arg == "--export-reference") {
        let result = (|| -> Result<()> {
            if args.len() != 3 {
                return Err("usage: worker --export-reference CASE NEW_REFERENCE".into());
            }
            let case = serde_json::from_slice(&std::fs::read(&args[1]).map_err(|e| e.to_string())?)
                .map_err(|e| e.to_string())?;
            let summary = export_reference(&case, std::path::Path::new(&args[2]))?;
            println!("{summary}");
            Ok(())
        })();
        if let Err(error) = result {
            eprintln!("{error}");
            std::process::exit(1);
        }
    } else if args.first().is_some_and(|arg| arg == "--export-encode") {
        let result = (|| -> Result<()> {
            if args.len() != 3 {
                return Err("usage: worker --export-encode CASE NEW_CODESTREAM".into());
            }
            let case = serde_json::from_slice(&std::fs::read(&args[1]).map_err(|e| e.to_string())?)
                .map_err(|e| e.to_string())?;
            let summary = export_encode(case, std::path::Path::new(&args[2]))?;
            println!("{summary}");
            Ok(())
        })();
        if let Err(error) = result {
            eprintln!("{error}");
            std::process::exit(1);
        }
    } else if args.first().is_some_and(|arg| arg == "--export-ht") {
        let result = (|| -> Result<()> {
            if args.len() != 3 {
                return Err("usage: worker --export-ht CASE NEW_CODESTREAM".into());
            }
            let case = serde_json::from_slice(&std::fs::read(&args[1]).map_err(|e| e.to_string())?)
                .map_err(|e| e.to_string())?;
            let summary = export_ht(&case, std::path::Path::new(&args[2]))?;
            println!("{summary}");
            Ok(())
        })();
        if let Err(error) = result {
            eprintln!("{error}");
            std::process::exit(1);
        }
    } else if args.first().is_some_and(|arg| arg == "--export-generated") {
        let result = (|| -> Result<()> {
            if args.len() != 4 {
                return Err(
                    "usage: worker --export-generated CASE NEW_CODESTREAM NEW_REFERENCE".into(),
                );
            }
            let case = serde_json::from_slice(&std::fs::read(&args[1]).map_err(|e| e.to_string())?)
                .map_err(|e| e.to_string())?;
            let summary = export_generated(
                &case,
                std::path::Path::new(&args[2]),
                std::path::Path::new(&args[3]),
            )?;
            println!("{summary}");
            Ok(())
        })();
        if let Err(error) = result {
            eprintln!("{error}");
            std::process::exit(1);
        }
    } else {
        main_worker(|request| run(request, None));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_lossless_source_walk_outserves_a_refused_headline() {
        let refused = "unsupported: spatial multi-tile decode";
        for (access, expected) in [
            (Access::Decode, false),
            (Access::DecodeInto, false),
            (Access::DecodeIntoPlanar, false),
            (Access::WorkspaceWindowSequence, false),
            (Access::IndexedWindowWalk, true),
            (Access::SourceWindowWalk, true),
        ] {
            assert_eq!(access.outserves_headline(true, refused), expected);
            assert!(!access.outserves_headline(false, refused));
            assert!(!access.outserves_headline(true, "invalid codestream"));
        }
    }
}
