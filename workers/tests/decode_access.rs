//! Declared decode accesses on authored inputs, each checked against the
//! headline decode and between accesses through the reported output digest.
use emuella_benchmark::contract::*;
use emuella_benchmark_workers::generated;
use emuella_j2k as codec;
use serde_json::json;
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, fs, path::Path, process::Command};

const WIDTH: u32 = 75;
const HEIGHT: u32 = 53;

fn asset(dir: &Path, name: &str, bytes: &[u8]) -> Asset {
    let path = dir.join(name);
    fs::write(&path, bytes).unwrap();
    Asset {
        path,
        sha256: format!("{:x}", Sha256::digest(bytes)),
        provenance: BTreeMap::new(),
    }
}
fn samples(components: u16, precision: u8) -> Vec<u8> {
    let count = WIDTH as usize * HEIGHT as usize * usize::from(components);
    (0..count)
        .flat_map(|p| {
            let value = ((p * 977 + p * p * 3 + p / 7) & ((1_usize << precision) - 1)) as u16;
            if precision == 8 {
                vec![value as u8]
            } else {
                value.to_le_bytes().to_vec()
            }
        })
        .collect()
}
fn info(components: u16, precision: u8) -> codec::ImageInfo {
    codec::ImageInfo::new(
        WIDTH,
        HEIGHT,
        components,
        if precision == 8 {
            codec::SampleFormat::U8
        } else {
            codec::SampleFormat::U16_LE
        },
        if components == 1 {
            codec::ColorModel::Grayscale
        } else {
            codec::ColorModel::Rgb
        },
        codec::ComponentLayout::Interleaved,
    )
    .unwrap()
}
/// A decode case over an authored stream; `reference` holds the expected output.
fn case(
    dir: &Path,
    stream: &[u8],
    reference: &[u8],
    components: u16,
    precision: u8,
    coding: &str,
    lossless: bool,
) -> Case {
    let image = ImageSpec {
        width: WIDTH,
        height: HEIGHT,
        components,
        precision,
        signed: false,
    };
    Case {
        id: "access".into(),
        input: asset(dir, "authored.j2k", stream),
        reference: Some(asset(dir, "reference.raw", reference)),
        image: image.clone(),
        operation: Operation::Decode,
        settings: BTreeMap::from([("coding".into(), json!(coding))]),
        threads: 2,
        output: OutputSemantics {
            colour: "native".into(),
            layout: "interleaved".into(),
            container: "j2k".into(),
            lossless,
            reduction: 0,
            region: None,
            image,
            minimum_psnr_db: (!lossless).then_some(1.0),
        },
    }
}
fn classic(dir: &Path, components: u16, precision: u8) -> Case {
    let raw = samples(components, precision);
    let stream = codec::encode(
        codec::ImageView::Interleaved {
            info: &info(components, precision),
            samples: &raw,
            stride_bytes: WIDTH as usize * usize::from(components) * usize::from(precision / 8),
        },
        &codec::EncodeOptions::default()
            .with_format(codec::OutputFormat::J2kCodestream)
            .with_decomposition_levels(2),
    )
    .unwrap();
    case(dir, &stream, &raw, components, precision, "classic", true)
}
/// HT lossy stream; the reference is the facade's own whole-image decode.
fn ht_lossy(dir: &Path, components: u16) -> Case {
    let raw = samples(components, 8);
    let stream = codec::encode_htj2k_lossy(
        codec::ImageView::Interleaved {
            info: &info(components, 8),
            samples: &raw,
            stride_bytes: WIDTH as usize * usize::from(components),
        },
        &codec::Htj2kLossyEncodeOptions::new(2.0),
    )
    .unwrap();
    let decoded = codec::decode(
        &stream,
        &codec::DecodeOptions::default()
            .with_mode(codec::DecodeMode::Components)
            .with_target_layout(codec::ComponentLayout::Interleaved),
    )
    .unwrap();
    let codec::ImageData::Interleaved(reference) = decoded.data else {
        panic!("interleaved decode expected");
    };
    case(dir, &stream, &reference, components, 8, "ht", false)
}
fn with_access(mut c: Case, access: &str, window: Option<u32>) -> Case {
    c.settings.insert("access".into(), json!(access));
    if let Some(window) = window {
        c.settings.insert("window".into(), json!(window));
    }
    c
}
fn invoke(dir: &Path, case: Case) -> WorkerResponse {
    invoke_with(dir, case, false)
}
fn invoke_with(dir: &Path, case: Case, diagnostic: bool) -> WorkerResponse {
    let request = WorkerRequest {
        schema_version: SCHEMA_VERSION,
        request_id: "access".into(),
        case,
        protocol: Protocol {
            warmup: 1,
            samples_per_batch: 2,
            ..Default::default()
        },
        diagnostic,
    };
    let input = dir.join("request.json");
    let output = dir.join("response.json");
    fs::write(&input, serde_json::to_vec(&request).unwrap()).unwrap();
    assert!(
        Command::new(env!("CARGO_BIN_EXE_emuella-worker"))
            .arg("--request")
            .arg(&input)
            .arg("--response")
            .arg(&output)
            .status()
            .unwrap()
            .success()
    );
    let response = serde_json::from_slice(&fs::read(&output).unwrap()).unwrap();
    fs::remove_file(&output).unwrap();
    emuella_benchmark::runner::validate_response(&request, &response).unwrap();
    response
}
fn output(response: &WorkerResponse, access: &str) -> String {
    assert_eq!(response.status, WorkerStatus::Ok, "{:?}", response.message);
    let record = &response.diagnostics["decode_output"];
    assert_eq!(record["access"], json!(access));
    assert_eq!(record["headline_verified"], json!(access != "decode"));
    assert_eq!(record["verified_outputs"], json!(3));
    record["sha256"].as_str().unwrap().to_owned()
}
const ACCESSES: [(&str, Option<u32>); 6] = [
    ("decode", None),
    ("decode_into", None),
    ("decode_into_planar", None),
    ("indexed_window_walk", Some(32)),
    ("source_window_walk", Some(32)),
    ("workspace_window_sequence", Some(32)),
];

#[test]
fn every_classic_access_matches_the_headline_decode() {
    for (components, precision) in [(1, 8), (3, 8), (1, 16), (3, 16)] {
        let temp = tempfile::tempdir().unwrap();
        let base = classic(temp.path(), components, precision);
        let digests: Vec<_> = ACCESSES
            .iter()
            .map(|(access, window)| {
                let response = invoke(temp.path(), with_access(base.clone(), access, *window));
                assert!(response.correctness.as_ref().unwrap().exact);
                assert!(response.peak_rss_bytes.is_some_and(|x| x > 0));
                output(&response, access)
            })
            .collect();
        let reference = fs::read(base.reference.as_ref().unwrap().path.clone()).unwrap();
        assert!(
            digests
                .iter()
                .all(|d| *d == format!("{:x}", Sha256::digest(&reference))),
            "{components}x{precision}: {digests:?}"
        );
    }
}

#[test]
fn windowed_accesses_cover_an_aligned_region_like_the_partial_decode() {
    let temp = tempfile::tempdir().unwrap();
    let mut base = classic(temp.path(), 3, 8);
    // Columns 32..75 reach the right edge; rows 0..32 are one grid row.
    let region = Region {
        x: 32,
        y: 0,
        width: WIDTH - 32,
        height: 32,
    };
    let raw = samples(3, 8);
    let crop: Vec<u8> = (0..32)
        .flat_map(|y| {
            let start = (y * WIDTH as usize + 32) * 3;
            raw[start..start + (WIDTH as usize - 32) * 3].to_vec()
        })
        .collect();
    base.reference = Some(asset(temp.path(), "crop.raw", &crop));
    base.output.region = Some(region);
    base.output.image.width = WIDTH - 32;
    base.output.image.height = 32;
    let digest = format!("{:x}", Sha256::digest(&crop));
    for (access, window) in [
        ("decode", None),
        ("indexed_window_walk", Some(32)),
        ("source_window_walk", Some(32)),
        ("source_window_walk", Some(16)),
        ("workspace_window_sequence", Some(32)),
        ("workspace_window_sequence", Some(16)),
    ] {
        let response = invoke(temp.path(), with_access(base.clone(), access, window));
        assert_eq!(output(&response, access), digest, "{access} {window:?}");
    }
}

#[test]
fn ht_lossy_accesses_match_the_headline_decode() {
    for components in [1, 3] {
        let temp = tempfile::tempdir().unwrap();
        let base = ht_lossy(temp.path(), components);
        let digest = format!(
            "{:x}",
            Sha256::digest(fs::read(&base.reference.as_ref().unwrap().path).unwrap())
        );
        for (access, window) in [
            ("decode", None),
            ("decode_into", None),
            ("decode_into_planar", None),
            ("workspace_window_sequence", Some(32)),
        ] {
            let response = invoke(temp.path(), with_access(base.clone(), access, window));
            assert!(response.correctness.as_ref().unwrap().exact);
            assert_eq!(output(&response, access), digest, "{components} {access}");
        }
    }
}

#[test]
fn diagnostics_name_the_headline_and_first_window_routes() {
    // Each authored case writes its assets under its own directory.
    let temp = tempfile::tempdir().unwrap();
    let ht_temp = tempfile::tempdir().unwrap();
    let classic = classic(temp.path(), 3, 8);
    let ht = ht_lossy(ht_temp.path(), 3);
    let cases = ACCESSES
        .iter()
        .map(|(access, window)| (classic.clone(), *access, *window))
        .chain(
            [("decode", None), ("workspace_window_sequence", Some(32))]
                .into_iter()
                .map(|(access, window)| (ht.clone(), access, window)),
        );
    for (base, access, window) in cases {
        let coding = base.settings["coding"].clone();
        let response = invoke_with(temp.path(), with_access(base, access, window), true);
        // The worker fails the request unless the routed headline output
        // matches this recorded digest.
        output(&response, access);
        // Routes sit beside `unsupported_reason` when the prepared diagnostic
        // decode is unsupported, as for HT, and under `observations` otherwise.
        let observed = response
            .diagnostics
            .get("observations")
            .cloned()
            .unwrap_or_else(|| serde_json::to_value(&response.diagnostics).unwrap());
        assert!(
            observed["headline_route"]
                .as_str()
                .is_some_and(|r| !r.is_empty()),
            "{coding} {access}: {observed}"
        );
        assert_eq!(
            observed["first_window_route"].is_string(),
            window.is_some(),
            "{coding} {access}: {observed}"
        );
        assert_eq!(
            observed["decode_into_workspace_retained_bytes"].is_u64(),
            access == "decode_into_planar",
            "{coding} {access}: {observed}"
        );
    }
    // Timed requests carry no route observation.
    let response = invoke(temp.path(), with_access(classic, "decode", None));
    assert!(!response.diagnostics.contains_key("observations"));
    assert!(!response.diagnostics.contains_key("headline_route"));
}

#[test]
fn planar_decode_into_keeps_the_general_path_workspace() {
    // Only a component request decoded on the general Part 1 path uses the
    // reusable workspace, so retained bytes show that a planar target took it.
    for (components, precision) in [(1, 8), (3, 16)] {
        let temp = tempfile::tempdir().unwrap();
        let base = classic(temp.path(), components, precision);
        let response = invoke_with(
            temp.path(),
            with_access(base, "decode_into_planar", None),
            true,
        );
        output(&response, "decode_into_planar");
        let observed = &response.diagnostics["observations"];
        assert!(
            observed["decode_into_workspace_retained_bytes"]
                .as_u64()
                .is_some_and(|bytes| bytes > 0),
            "{components}x{precision}: {observed}"
        );
    }
}

#[test]
fn every_call_runs_on_an_ordinary_thread_with_the_global_budget() {
    let temp = tempfile::tempdir().unwrap();
    for (threads, access, window) in [
        (1, "decode", None),
        (8, "decode", None),
        (8, "decode_into", None),
        (8, "decode_into_planar", None),
        (8, "indexed_window_walk", Some(32)),
        (8, "source_window_walk", Some(32)),
        (3, "workspace_window_sequence", Some(32)),
    ] {
        let mut c = with_access(classic(temp.path(), 3, 8), access, window);
        c.threads = threads;
        let response = invoke(temp.path(), c);
        assert_eq!(
            response.diagnostics["execution_context"],
            json!({
                "kind": "direct_global",
                "global_threads": threads,
                "caller_in_rayon_pool": false,
            }),
            "{threads} {access}"
        );
    }
}

#[test]
fn undeclared_or_unaligned_accesses_are_explicitly_unsupported() {
    let temp = tempfile::tempdir().unwrap();
    let base = classic(temp.path(), 1, 8);
    let unsupported = |c: Case, why: &str| {
        let response = invoke(temp.path(), c);
        assert_eq!(response.status, WorkerStatus::Unsupported, "{why}");
        assert!(response.samples_ns.is_empty() && response.correctness.is_none());
    };
    unsupported(
        with_access(base.clone(), "imaginary", None),
        "unknown access",
    );
    unsupported(
        with_access(base.clone(), "indexed_window_walk", None),
        "missing window",
    );
    unsupported(
        with_access(base.clone(), "source_window_walk", None),
        "missing window",
    );
    unsupported(
        with_access(base.clone(), "decode_into_planar", Some(32)),
        "window on a planar whole request",
    );
    unsupported(
        with_access(base.clone(), "decode_into", Some(32)),
        "window on a whole request",
    );
    let mut misaligned = with_access(base.clone(), "indexed_window_walk", Some(32));
    misaligned.output.region = Some(Region {
        x: 16,
        y: 0,
        width: 32,
        height: 32,
    });
    misaligned.output.image.width = 32;
    misaligned.output.image.height = 32;
    unsupported(misaligned, "region off the window grid");
    let mut short = with_access(base.clone(), "workspace_window_sequence", Some(32));
    short.output.region = Some(Region {
        x: 0,
        y: 0,
        width: 40,
        height: 32,
    });
    short.output.image.width = 40;
    short.output.image.height = 32;
    unsupported(short, "region ending inside a grid cell");
    let mut reduced = with_access(base.clone(), "decode_into", None);
    reduced.output.reduction = 1;
    reduced.output.image.width = WIDTH.div_ceil(2);
    reduced.output.image.height = HEIGHT.div_ceil(2);
    unsupported(reduced, "reduction outside decode");
    let mut region = with_access(base.clone(), "decode_into", None);
    region.output.region = Some(Region {
        x: 0,
        y: 0,
        width: 32,
        height: 32,
    });
    region.output.image.width = 32;
    region.output.image.height = 32;
    unsupported(region.clone(), "decode_into is whole-image only");
    region
        .settings
        .insert("access".into(), json!("decode_into_planar"));
    unsupported(region, "decode_into_planar is whole-image only");
    let mut reduced = with_access(base.clone(), "decode_into_planar", None);
    reduced.output.reduction = 1;
    reduced.output.image.width = WIDTH.div_ceil(2);
    reduced.output.image.height = HEIGHT.div_ceil(2);
    unsupported(reduced, "planar reduction outside decode");
    let mut encode = with_access(base, "decode", None);
    encode.operation = Operation::Encode;
    encode.input = encode.reference.take().unwrap();
    encode
        .settings
        .insert("decomposition_levels".into(), json!(2));
    unsupported(encode, "access on encode");
}

#[test]
fn a_malformed_window_fails_the_batch() {
    let temp = tempfile::tempdir().unwrap();
    let c = with_access(classic(temp.path(), 1, 8), "indexed_window_walk", None);
    for window in [json!(0), json!(65537), json!("32"), json!(1.5)] {
        let mut c = c.clone();
        c.settings.insert("window".into(), window.clone());
        let response = invoke(temp.path(), c);
        assert_eq!(response.status, WorkerStatus::Failed, "{window}");
        assert!(
            response
                .message
                .as_deref()
                .is_some_and(|m| m.contains("window must be")),
            "{window}"
        );
    }
}

fn with_layers(mut c: Case, layers: serde_json::Value) -> Case {
    c.settings.insert("max_quality_layers".into(), layers);
    c
}

#[test]
fn a_layer_limit_reaches_the_headline_decode_and_its_route() {
    // The authored streams carry one quality layer, so any admitted limit
    // returns the whole lossless output, for the whole image and a region.
    let temp = tempfile::tempdir().unwrap();
    for (components, precision) in [(1, 16), (3, 8)] {
        let base = with_access(classic(temp.path(), components, precision), "decode", None);
        let reference = fs::read(base.reference.as_ref().unwrap().path.clone()).unwrap();
        let digest = format!("{:x}", Sha256::digest(&reference));
        for layers in [1, 3] {
            let limited = with_layers(base.clone(), json!(layers));
            let response = invoke(temp.path(), limited.clone());
            assert!(response.correctness.as_ref().unwrap().exact);
            assert_eq!(output(&response, "decode"), digest);
            let response = invoke_with(temp.path(), limited, true);
            assert_eq!(output(&response, "decode"), digest);
            // As for HT, the routes sit beside `unsupported_reason` when the
            // prepared diagnostic decode refuses the limit.
            let observed = response
                .diagnostics
                .get("observations")
                .cloned()
                .unwrap_or_else(|| serde_json::to_value(&response.diagnostics).unwrap());
            assert!(
                observed["headline_route"]
                    .as_str()
                    .is_some_and(|route| !route.is_empty()),
                "{components}x{precision} {layers}: {observed}"
            );
        }
    }
    let mut region = with_layers(
        with_access(classic(temp.path(), 3, 8), "decode", None),
        json!(1),
    );
    region.output.region = Some(Region {
        x: 32,
        y: 0,
        width: WIDTH - 32,
        height: 32,
    });
    region.output.image.width = WIDTH - 32;
    region.output.image.height = 32;
    let raw = samples(3, 8);
    let crop: Vec<u8> = (0..32)
        .flat_map(|y| {
            let start = (y * WIDTH as usize + 32) * 3;
            raw[start..start + (WIDTH as usize - 32) * 3].to_vec()
        })
        .collect();
    region.reference = Some(asset(temp.path(), "layer-crop.raw", &crop));
    let response = invoke(temp.path(), region);
    assert_eq!(
        output(&response, "decode"),
        format!("{:x}", Sha256::digest(&crop))
    );
}

#[test]
fn a_layer_limit_outside_the_headline_decode_is_unsupported() {
    let temp = tempfile::tempdir().unwrap();
    let base = classic(temp.path(), 3, 8);
    for (access, window) in ACCESSES.iter().skip(1) {
        let response = invoke(
            temp.path(),
            with_layers(with_access(base.clone(), access, *window), json!(1)),
        );
        assert_eq!(response.status, WorkerStatus::Unsupported, "{access}");
    }
    let mut encode = with_layers(base, json!(1));
    encode.operation = Operation::Encode;
    encode.input = encode.reference.take().unwrap();
    encode
        .settings
        .insert("decomposition_levels".into(), json!(2));
    let response = invoke(temp.path(), encode);
    assert_eq!(response.status, WorkerStatus::Unsupported, "encode");
}

#[test]
fn a_malformed_layer_limit_fails_the_batch() {
    let temp = tempfile::tempdir().unwrap();
    let c = classic(temp.path(), 1, 8);
    for layers in [json!(0), json!(65536), json!("1"), json!(1.5), json!(-1)] {
        let response = invoke(temp.path(), with_layers(c.clone(), layers.clone()));
        assert_eq!(response.status, WorkerStatus::Failed, "{layers}");
        assert!(
            response
                .message
                .as_deref()
                .is_some_and(|m| m.contains("max_quality_layers must be")),
            "{layers}"
        );
    }
}

/// Run `--export-reference` on `case`, writing `path`; the parsed summary on
/// success, or the error text on refusal.
fn export(dir: &Path, case: &Case, path: &Path) -> std::result::Result<serde_json::Value, String> {
    export_mode("--export-reference", dir, case, &[path])
}
fn export_mode(
    mode: &str,
    dir: &Path,
    case: &Case,
    paths: &[&Path],
) -> std::result::Result<serde_json::Value, String> {
    let request = dir.join("export-case.json");
    fs::write(&request, serde_json::to_vec(case).unwrap()).unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_emuella-worker"))
        .arg(mode)
        .arg(&request)
        .args(paths)
        .output()
        .unwrap();
    fs::remove_file(&request).unwrap();
    if result.status.success() {
        Ok(serde_json::from_slice(&result.stdout).unwrap())
    } else {
        Err(String::from_utf8(result.stderr).unwrap())
    }
}

#[test]
fn exported_partial_references_are_the_general_path_output() {
    let temp = tempfile::tempdir().unwrap();
    let full = classic(temp.path(), 3, 8);
    let mut region = full.clone();
    region.reference = None;
    region.settings.insert("access".into(), json!("decode"));
    region.output.region = Some(Region {
        x: 13,
        y: 7,
        width: 41,
        height: 29,
    });
    region.output.image.width = 41;
    region.output.image.height = 29;
    let mut reduced = full.clone();
    reduced.reference = None;
    reduced.output.reduction = 1;
    reduced.output.image.width = WIDTH.div_ceil(2);
    reduced.output.image.height = HEIGHT.div_ceil(2);
    // The authored stream is lossless, so the region is a crop of its samples.
    let raw = samples(3, 8);
    let crop: Vec<u8> = (7..36)
        .flat_map(|y| raw[(y * WIDTH as usize + 13) * 3..(y * WIDTH as usize + 54) * 3].to_vec())
        .collect();
    let stream = fs::read(&full.input.path).unwrap();
    let codec::ImageData::Interleaved(reduction) = codec::decode_partial(
        &stream,
        &codec::PartialDecodeOptions::default()
            .with_resolution(codec::ResolutionLevel::Reduced { discard_levels: 1 })
            .with_target_layout(codec::ComponentLayout::Interleaved),
    )
    .unwrap()
    .data
    else {
        panic!("interleaved partial decode expected");
    };
    for (name, mut c, expected) in [("region", region, crop), ("reduced", reduced, reduction)] {
        let path = temp.path().join(format!("{name}.raw"));
        let summary = export(temp.path(), &c, &path).unwrap();
        let written = fs::read(&path).unwrap();
        assert_eq!(written, expected, "{name}");
        assert_eq!(summary["sha256"], json!(sha256(&written)), "{name}");
        assert_eq!(summary["bytes"], json!(written.len()), "{name}");
        assert_eq!(summary["general_path"], json!("SourceDecoder"), "{name}");
        assert_eq!(summary["routed_identical"], json!(true), "{name}");
        assert!(
            summary["routed_route"]
                .as_str()
                .is_some_and(|r| !r.is_empty())
        );
        // The written reference serves the ordinary decode batch exactly.
        c.reference = Some(Asset {
            path: path.clone(),
            sha256: sha256(&written),
            provenance: BTreeMap::new(),
        });
        let response = invoke(temp.path(), c);
        assert!(response.correctness.as_ref().unwrap().exact, "{name}");
        assert_eq!(output(&response, "decode"), sha256(&written), "{name}");
    }
}

#[test]
fn reference_export_refuses_other_cases_and_existing_paths() {
    let temp = tempfile::tempdir().unwrap();
    let mut region = classic(temp.path(), 1, 8);
    region.reference = None;
    region.output.region = Some(Region {
        x: 0,
        y: 0,
        width: 16,
        height: 16,
    });
    region.output.image.width = 16;
    region.output.image.height = 16;
    let existing = temp.path().join("existing.raw");
    fs::write(&existing, b"kept").unwrap();
    assert!(export(temp.path(), &region, &existing).is_err());
    assert_eq!(fs::read(&existing).unwrap(), b"kept");
    let mut whole = classic(temp.path(), 1, 8);
    whole.reference = None;
    let mut declared = region.clone();
    declared.reference = Some(classic(temp.path(), 1, 8).reference.unwrap());
    let windowed = with_access(region.clone(), "workspace_window_sequence", Some(16));
    let mut lossy = region.clone();
    lossy.output.lossless = false;
    lossy.output.minimum_psnr_db = Some(1.0);
    let mut ht = region.clone();
    ht.settings.insert("coding".into(), json!("ht"));
    let mut threads = region.clone();
    threads.threads = 0;
    let mut changed = region.clone();
    changed.input.sha256 = sha256(b"another stream");
    for (name, c) in [
        ("whole image", whole),
        ("declared reference", declared),
        ("windowed access", windowed),
        ("lossy", lossy),
        ("ht", ht),
        ("invalid case", threads),
        ("changed input", changed),
    ] {
        let path = temp.path().join("refused.raw");
        assert!(export(temp.path(), &c, &path).is_err(), "{name}");
        assert!(!path.exists(), "{name}");
    }
}

/// An HT encode case of the authored samples, with `settings` as an encode
/// batch declares them; `target_bpp` makes it lossy.
fn ht_encode(dir: &Path, components: u16, precision: u8, settings: serde_json::Value) -> Case {
    let raw = samples(components, precision);
    let mut c = case(dir, b"", &raw, components, precision, "ht", true);
    c.operation = Operation::Encode;
    c.threads = 1;
    c.input = c.reference.take().unwrap();
    c.output.lossless = settings.get("target_bpp").is_none();
    c.output.minimum_psnr_db = (!c.output.lossless).then_some(1.0);
    for (key, value) in settings.as_object().unwrap() {
        c.settings.insert(key.clone(), value.clone());
    }
    c
}
fn export_ht(
    dir: &Path,
    case: &Case,
    path: &Path,
) -> std::result::Result<serde_json::Value, String> {
    export_mode("--export-ht", dir, case, &[path])
}
/// The decode case of the stream that `export_ht` writes for `encode`, with no
/// reference yet.
fn ht_decode(dir: &Path, encode: &Case) -> Case {
    let path = dir.join("exported.j2k");
    let summary = export_ht(dir, encode, &path).unwrap();
    let stream = fs::read(&path).unwrap();
    assert_eq!(summary["sha256"], json!(sha256(&stream)));
    assert_eq!(summary["bytes"], json!(stream.len()));
    assert_eq!(summary["source_exact"], json!(encode.output.lossless));
    assert_eq!(summary["source_psnr_db"].is_null(), encode.output.lossless);
    let mut c = encode.clone();
    c.operation = Operation::Decode;
    c.settings = BTreeMap::from([("coding".into(), json!("ht"))]);
    c.input = asset(dir, "authored.j2k", &stream);
    c.reference = None;
    c.threads = 2;
    c
}
fn observed_route(response: &WorkerResponse, key: &str) -> serde_json::Value {
    let observations = response.diagnostics.get("observations");
    observations
        .and_then(|observed| observed.get(key))
        .or_else(|| response.diagnostics.get(key))
        .cloned()
        .unwrap_or_default()
}

#[test]
fn exported_ht_streams_decode_through_the_general_path() {
    // Before codec `85fc6c0` the lossless streams took `ht-lossless-native`
    // and the lossy ones `ht-lossy-full`; the general path now serves every
    // one with the same samples.
    let route = "general-part1";
    for (components, precision, settings) in [
        (1, 16, json!({"decomposition_levels": 0})),
        (3, 8, json!({"decomposition_levels": 1})),
        (1, 16, json!({"decomposition_levels": 2, "target_bpp": 8.0})),
        (3, 8, json!({"decomposition_levels": 2, "target_bpp": 6.0})),
    ] {
        let temp = tempfile::tempdir().unwrap();
        let encode = ht_encode(temp.path(), components, precision, settings);
        let mut c = ht_decode(temp.path(), &encode);
        let path = temp.path().join("whole.raw");
        if encode.output.lossless {
            // The source is the approved reference, so none is exported.
            assert!(export(temp.path(), &c, &path).is_err());
            c.reference = Some(encode.input.clone());
        } else {
            let summary = export(temp.path(), &c, &path).unwrap();
            assert_eq!(summary["routed_identical"], json!(true));
            assert_eq!(summary["routed_route"], json!(route));
            c.reference = Some(asset(temp.path(), "kept.raw", &fs::read(&path).unwrap()));
            // No inexact output reaches this floor.
            c.output.minimum_psnr_db = Some(200.0);
        }
        let response = invoke_with(temp.path(), c, true);
        output(&response, "decode");
        assert!(response.correctness.as_ref().unwrap().exact);
        assert_eq!(observed_route(&response, "headline_route"), json!(route));
    }
}

#[test]
fn a_planar_component_serves_the_same_lossy_ht_partial_output() {
    // Before codec `85fc6c0` only the planar request reached `ht-lossy-partial`
    // (R14); the general path now serves both forms with the same samples.
    let temp = tempfile::tempdir().unwrap();
    let settings = json!({"decomposition_levels": 2, "target_bpp": 8.0});
    let whole = ht_decode(temp.path(), &ht_encode(temp.path(), 1, 16, settings));
    let region = Region {
        x: 13,
        y: 7,
        width: 41,
        height: 29,
    };
    let mut reduced = whole.clone();
    reduced.output.reduction = 1;
    reduced.output.image.width = WIDTH.div_ceil(2);
    reduced.output.image.height = HEIGHT.div_ceil(2);
    let mut windowed = whole.clone();
    windowed.output.region = Some(region);
    windowed.output.image.width = 41;
    windowed.output.image.height = 29;
    let sequence = with_access(whole, "workspace_window_sequence", Some(32));
    for (name, mut c, key) in [
        ("region", windowed, "headline_route"),
        ("reduced", reduced, "headline_route"),
        ("sequence", sequence, "first_window_route"),
    ] {
        let mut exported = c.clone();
        if name == "sequence" {
            // The sequence delivers the whole image, so it shares its reference.
            exported.settings.remove("access");
            exported.settings.remove("window");
        } else {
            exported
                .settings
                .insert("planar_component".into(), json!(0));
        }
        let path = temp.path().join(format!("{name}.raw"));
        let summary = export(temp.path(), &exported, &path).unwrap();
        assert_eq!(summary["routed_identical"], json!(true), "{name}");
        c.reference = Some(asset(temp.path(), "kept.raw", &fs::read(&path).unwrap()));
        c.output.minimum_psnr_db = Some(200.0);
        let other = invoke_with(temp.path(), c.clone(), true);
        assert_eq!(other.status, WorkerStatus::Ok, "{:?}", other.message);
        assert!(other.correctness.as_ref().unwrap().exact, "{name}");
        assert_eq!(
            observed_route(&other, key),
            json!("general-part1"),
            "{name}"
        );
        c.settings.insert("planar_component".into(), json!(0));
        let response = invoke_with(temp.path(), c, true);
        assert_eq!(response.status, WorkerStatus::Ok, "{:?}", response.message);
        assert!(response.correctness.as_ref().unwrap().exact, "{name}");
        assert_eq!(
            observed_route(&response, key),
            json!("general-part1"),
            "{name}"
        );
        assert_eq!(
            response.diagnostics["decode_output"]["sha256"],
            other.diagnostics["decode_output"]["sha256"],
            "{name}"
        );
    }
}

#[test]
fn a_planar_component_outside_a_partial_decode_is_refused() {
    let planar = |mut c: Case, value: serde_json::Value| {
        c.settings.insert("planar_component".into(), value);
        c
    };
    let temp = tempfile::tempdir().unwrap();
    let whole = classic(temp.path(), 1, 8);
    let mut reduced = whole.clone();
    reduced.output.reduction = 1;
    let colour_temp = tempfile::tempdir().unwrap();
    let mut colour = classic(colour_temp.path(), 3, 8);
    colour.output.reduction = 1;
    let mut encode = whole.clone();
    encode.operation = Operation::Encode;
    for (name, c) in [
        ("whole image", whole.clone()),
        ("three components", colour),
        ("encode", encode),
        (
            "decode_into",
            with_access(whole.clone(), "decode_into", None),
        ),
        ("walk", with_access(whole, "source_window_walk", Some(32))),
    ] {
        let response = invoke(temp.path(), planar(c, json!(0)));
        assert_eq!(response.status, WorkerStatus::Unsupported, "{name}");
    }
    for value in [json!(1), json!("0"), json!(null)] {
        let response = invoke(temp.path(), planar(reduced.clone(), value.clone()));
        assert_eq!(response.status, WorkerStatus::Failed, "{value}");
    }
}

#[test]
fn ht_export_refuses_other_cases_and_existing_paths() {
    let temp = tempfile::tempdir().unwrap();
    let lossless = ht_encode(temp.path(), 1, 8, json!({"decomposition_levels": 1}));
    let existing = temp.path().join("existing.j2k");
    fs::write(&existing, b"kept").unwrap();
    assert!(export_ht(temp.path(), &lossless, &existing).is_err());
    assert_eq!(fs::read(&existing).unwrap(), b"kept");
    let with = |key: &str, value: serde_json::Value| {
        let mut c = lossless.clone();
        c.settings.insert(key.into(), value);
        c
    };
    let mut decode = lossless.clone();
    decode.operation = Operation::Decode;
    decode.reference = Some(lossless.input.clone());
    let mut floor = ht_encode(
        temp.path(),
        1,
        8,
        json!({"decomposition_levels": 2, "target_bpp": 2.0}),
    );
    floor.output.minimum_psnr_db = Some(200.0);
    let mut changed = lossless.clone();
    changed.input.sha256 = sha256(b"another source");
    for (name, c) in [
        ("classic", with("coding", json!("classic"))),
        ("lossless rate", with("target_bpp", json!(2.0))),
        ("access", with("access", json!("decode"))),
        ("decode", decode),
        ("below the floor", floor),
        ("changed source", changed),
    ] {
        let path = temp.path().join("refused.j2k");
        assert!(export_ht(temp.path(), &c, &path).is_err(), "{name}");
        assert!(!path.exists(), "{name}");
    }
}

/// A generation case over a 2x2-cell image, with a region that spans all four
/// cells. The declared input identity is unused until the stream exists.
fn generation(layout: &str) -> Case {
    let image = ImageSpec {
        width: 1300,
        height: 1100,
        components: 1,
        precision: 16,
        signed: false,
    };
    Case {
        id: "generated".into(),
        input: Asset {
            path: "ungenerated.j2k".into(),
            sha256: "0".repeat(64),
            provenance: BTreeMap::from([
                ("recipe".into(), generated::RECIPE.into()),
                ("layout".into(), layout.into()),
            ]),
        },
        reference: None,
        operation: Operation::Decode,
        settings: BTreeMap::from([("coding".into(), json!("classic"))]),
        threads: 1,
        output: OutputSemantics {
            colour: "native".into(),
            layout: "interleaved".into(),
            container: "j2k".into(),
            lossless: true,
            reduction: 0,
            region: Some(Region {
                x: 768,
                y: 768,
                width: 532,
                height: 332,
            }),
            image: ImageSpec {
                width: 532,
                height: 332,
                ..image.clone()
            },
            minimum_psnr_db: None,
        },
        image,
    }
}

#[test]
fn generated_inputs_decode_to_their_scene_through_every_windowed_access() {
    for layout in ["tiles-1024", "precincts-1024"] {
        let temp = tempfile::tempdir().unwrap();
        let mut c = generation(layout);
        let (stream, reference) = (temp.path().join("g.j2k"), temp.path().join("g.raw"));
        let generate = |stream: &Path, reference: &Path| {
            export_mode(
                "--export-generated",
                temp.path(),
                &generation(layout),
                &[stream, reference],
            )
        };
        let summary = generate(&stream, &reference).unwrap();
        let (encoded, region) = (fs::read(&stream).unwrap(), fs::read(&reference).unwrap());
        assert_eq!(region, generated::samples(768, 768, 532, 332), "{layout}");
        for (key, bytes) in [("stream", &encoded), ("reference", &region)] {
            assert_eq!(
                summary[key],
                json!({"sha256": sha256(bytes), "bytes": bytes.len()}),
                "{layout} {key}"
            );
        }
        assert_eq!(summary["scene_identical"], json!(true), "{layout}");
        // An independent whole-image decode agrees with the scene.
        let options =
            codec::DecodeOptions::default().with_target_layout(codec::ComponentLayout::Interleaved);
        let codec::ImageData::Interleaved(whole) = codec::decode(&encoded, &options).unwrap().data
        else {
            panic!("interleaved decode expected");
        };
        assert_eq!(whole, generated::samples(0, 0, 1300, 1100), "{layout}");
        // The files are never overwritten, and generation is repeatable.
        assert!(generate(&stream, &temp.path().join("new.raw")).is_err());
        let (again, again_region) = (temp.path().join("a.j2k"), temp.path().join("a.raw"));
        assert_eq!(generate(&again, &again_region).unwrap(), summary);

        c.input.path = stream;
        c.input.sha256 = sha256(&encoded);
        c.reference = Some(Asset {
            path: reference,
            sha256: sha256(&region),
            provenance: BTreeMap::new(),
        });
        for access in [
            "indexed_window_walk",
            "source_window_walk",
            "workspace_window_sequence",
        ] {
            let response = invoke(temp.path(), with_access(c.clone(), access, Some(256)));
            assert!(response.correctness.as_ref().unwrap().exact, "{layout}");
            assert_eq!(output(&response, access), sha256(&region), "{layout}");
        }
    }
}

#[test]
fn generation_refuses_other_cases_before_writing() {
    let temp = tempfile::tempdir().unwrap();
    let base = generation("tiles-1024");
    let mut whole = base.clone();
    whole.output.region = None;
    whole.output.image = whole.image.clone();
    let mut declared = base.clone();
    declared.reference = Some(declared.input.clone());
    let mut recipe = base.clone();
    recipe
        .input
        .provenance
        .insert("recipe".into(), "another".into());
    let mut ht = base.clone();
    ht.settings.insert("coding".into(), json!("ht"));
    let mut rgb = base.clone();
    rgb.image.components = 3;
    rgb.output.image.components = 3;
    for (name, c) in [
        ("whole image", whole),
        ("declared reference", declared),
        ("another recipe", recipe),
        ("unknown layout", generation("strips")),
        ("ht", ht),
        ("three components", rgb),
        (
            "windowed access",
            with_access(base, "source_window_walk", Some(256)),
        ),
    ] {
        let (stream, reference) = (temp.path().join("r.j2k"), temp.path().join("r.raw"));
        let refused = export_mode(
            "--export-generated",
            temp.path(),
            &c,
            &[&stream, &reference],
        );
        assert!(refused.is_err(), "{name}");
        assert!(!stream.exists() && !reference.exists(), "{name}");
    }
}
fn sha256(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
