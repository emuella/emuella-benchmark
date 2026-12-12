#!/usr/bin/env python3
"""Engine-route discovery gap probe: declare its endpoint register and report it.

`declare` writes a `fixed-pair-discovery/v1` declaration for `fixed_pair.py`
from the approved stores under one testdata artefacts root, hashing each input
and reference without changing either. `routes` writes the matching diagnostic
experiment, for `emuella-benchmark diagnose`, which names each endpoint's codec
route outside timing. `report` renders a retained fixed-pair output and the
route diagnostics of both builds as a Markdown discovery summary: identities,
dimensions, operation, workers, median time, peak RSS, bit-identity receipt and
route. A discovery summary is diagnostic and never headline evidence; it carries
no corpus bytes, pixels or machine paths.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import statistics

SPEC = importlib.util.spec_from_file_location(
    "fixed_pair", Path(__file__).resolve().parent / "fixed_pair.py")
fixed_pair = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fixed_pair)

NAME = "engine-route-gap-probe-discovery"
WORKERS = (1, 8)
PAIRS = 5
MANSFIELD = "rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/94_104001000B823500"
MANSFIELD_REFERENCE = "rareplanes-expanded-v1/prepared-final/94_104001000B823500"
# The local derivative child of settled decision 17 that holds the partial
# references; the superseded `-v1` child is never read.
PARTIAL_REFERENCES = "rareplanes-expanded-v1/engine-route-p4-partial-references-v2"
VEGAS = "spacenet-psrgb16-v1/lossy-vegas-candidate/representation/payload.j2c"
VEGAS_REFERENCE = "spacenet-psrgb16-v1/prepared-candidate/RGB-PanSharpen_AOI_2_Vegas_img1454.raw"
# Lossy Vegas output is checked against its prepared source. Against the 16-bit
# peak, an all-zero decode of these 11-bit data scores about 43 dB; this floor
# makes no quality claim, and bit identity guards the comparison.
VEGAS_PSNR_FLOOR_DB = 60.0
PRODUCTS = {
    "pan16": (MANSFIELD + "-PAN16-style0.j2k", MANSFIELD_REFERENCE + "/PAN16.raw", 4851, 2752, 1, 16),
    "rgb8": (MANSFIELD + "-RGB8-style0.j2k", MANSFIELD_REFERENCE + "/RGB8.raw", 4851, 2752, 3, 8),
    "rgb16": (MANSFIELD + "-RGB16-style0.j2k", MANSFIELD_REFERENCE + "/RGB16.raw", 1213, 688, 3, 16),
    "vegas": (VEGAS, VEGAS_REFERENCE, 1300, 1300, 3, 16),
}
# Partial requests of the headline `decode` access, which calls
# `decode_partial`, with their references in the derivative child:
# (region, reduction, output width, output height, reference).
PARTIALS = {
    "region-2048": (dict(x=1401, y=352, width=2048, height=2048), 0, 2048, 2048,
                    PARTIAL_REFERENCES
                    + "/94_104001000B823500-RGB8-style0-region-1401-352-2048x2048.raw"),
    "reduced-1": (None, 1, 2426, 1376,
                  PARTIAL_REFERENCES + "/94_104001000B823500-PAN16-style0-reduced-1.raw"),
}
# One or more endpoints per consumer operation:
# (stem, product, access, window, partial request or None).
OPERATIONS = (
    ("mansfield-pan16-decode", "pan16", "decode", None, None),
    ("mansfield-rgb8-decode", "rgb8", "decode", None, None),
    ("mansfield-rgb8-decode-into-planar", "rgb8", "decode_into_planar", None, None),
    ("mansfield-rgb16-indexed-walk-256", "rgb16", "indexed_window_walk", 256, None),
    ("mansfield-rgb16-source-walk-256", "rgb16", "source_window_walk", 256, None),
    ("mansfield-rgb16-window-sequence-256", "rgb16", "workspace_window_sequence", 256, None),
    ("mansfield-rgb8-region-2048", "rgb8", "decode", None, "region-2048"),
    ("mansfield-pan16-reduced-1", "pan16", "decode", None, "reduced-1"),
    ("vegas-ht-lossy-decode", "vegas", "decode", None, None),
    ("vegas-ht-lossy-window-sequence-256", "vegas", "workspace_window_sequence", 256, None),
)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def asset(root, relative):
    path = Path(root) / relative
    return dict(path=str(path), sha256=sha256_file(path),
                provenance={"store_path": relative})


def endpoints(root):
    """Every operation at each worker count, hashing each store file once."""
    assets = {}
    for key, (stream, reference, *_rest) in PRODUCTS.items():
        assets[key] = (asset(root, stream), asset(root, reference))
    for key, (*_request, reference) in PARTIALS.items():
        assets[key] = asset(root, reference)
    register = []
    for stem, key, access, window, partial in OPERATIONS:
        _stream, _reference, width, height, components, precision = PRODUCTS[key]
        lossless = key != "vegas"
        image = dict(width=width, height=height, components=components, precision=precision,
                     signed=False)
        output = dict(colour="native", layout="interleaved", container="j2k",
                      lossless=lossless, reduction=0, image=image,
                      minimum_psnr_db=None if lossless else VEGAS_PSNR_FLOOR_DB)
        reference = assets[key][1]
        if partial is not None:
            region, reduction, out_width, out_height, _path = PARTIALS[partial]
            output.update(reduction=reduction,
                          image=dict(image, width=out_width, height=out_height))
            if region is not None:
                output["region"] = region
            reference = assets[partial]
        settings = {"coding": "classic" if lossless else "ht", "access": access}
        if window is not None:
            settings["window"] = window
        for workers in WORKERS:
            register.append(dict(
                id=f"{stem}-t{workers}", input=assets[key][0], reference=reference,
                image=image, operation="decode", settings=settings, threads=workers,
                output=output))
    return register


def declaration(root, timeout_ms):
    register = endpoints(root)
    protocol = dict(
        schema=fixed_pair.SCHEMA, name=NAME,
        acceptance=dict(policy=fixed_pair.DISCOVERY, pairs=PAIRS), timeout_ms=timeout_ms,
        max_observation_seconds=fixed_pair.OBSERVATION_SECONDS[fixed_pair.DISCOVERY],
        environment_tags={"evidence": "discovery", "condition": "balanced-reusable"},
        endpoints=register)
    fixed_pair.validate(protocol)
    return protocol


def routes_experiment(protocol):
    """The frozen design's cases, for a separate diagnostic route run per build."""
    return fixed_pair.experiment(protocol)


def load(path):
    return json.loads(Path(path).read_text())


def route(run_path, case_id):
    """The routes a diagnostic run observed for one case, or a stated absence."""
    if not Path(run_path).is_file():
        return "not observed"
    names = set()
    for batch in load(run_path)["batches"]:
        if batch["case_id"] != case_id:
            continue
        diagnostics = (batch.get("response") or {}).get("diagnostics") or {}
        observed = diagnostics.get("observations", diagnostics)
        headline = observed.get("headline_route")
        if batch["status"] != "ok" or not isinstance(headline, str):
            return "not observed"
        window = observed.get("first_window_route")
        names.add(headline if window is None else f"{headline}; window {window}")
    return " / ".join(sorted(names)) if names else "not observed"


def side(run, case_id):
    """Median sample and largest peak RSS of one side's batches, when all completed."""
    batches = [b for b in run["batches"] if b["case_id"] == case_id]
    samples = [s for b in batches if b["status"] == "ok" for s in b["response"]["samples_ns"]]
    peaks = [b["response"].get("peak_rss_bytes") for b in batches if b["status"] == "ok"]
    if not batches or len(samples) != len(batches) or None in peaks:
        return None, None
    return statistics.median(samples), max(peaks)


def milliseconds(ns):
    return "-" if ns is None else f"{ns / 1e6:.1f}"


def mebibytes(size):
    return "-" if size is None else f"{size / 2**20:.0f}"


def report(output, baseline_routes, probe_routes):
    """Markdown rows for every frozen endpoint, from retained evidence only."""
    output = Path(output)
    register = load(output / "register.json")
    result = load(output / "result.json")
    runs = [load(output / "pair" / name / "run.json") for name in ("baseline", "candidate")]
    receipts = result.get("evidence", {}).get("bit_identity", {})
    lines = [
        "| Endpoint | Input (store path, SHA-256 prefix) | Dimensions | Access | Workers "
        "| Main median ms | Probe median ms | Main peak RSS MiB | Probe peak RSS MiB "
        "| Bit identity | Main route | Probe route |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for endpoint in register["protocol"]["endpoints"]:
        case_id, output_spec = endpoint["id"], endpoint["output"]
        image, settings = output_spec["image"], endpoint["settings"]
        access = settings["access"] + (f" {settings['window']}" if "window" in settings else "")
        region = output_spec.get("region")
        if region is not None:
            access += f" region ({region['x']}, {region['y']})"
        if output_spec.get("reduction"):
            access += f" reduction {output_spec['reduction']}"
        (main_ns, main_rss), (probe_ns, probe_rss) = (side(r, case_id) for r in runs)
        dimensions = f"{image['width']}x{image['height']}x{image['components']} " \
                     f"u{image['precision']}"
        identity = f"`{endpoint['input']['provenance']['store_path']}` " \
                   f"`{endpoint['input']['sha256'][:12]}`"
        lines.append(" | ".join([
            f"| {case_id}", identity, dimensions, access, str(endpoint["threads"]),
            milliseconds(main_ns), milliseconds(probe_ns), mebibytes(main_rss),
            mebibytes(probe_rss), receipts.get(case_id, "no receipt"),
            route(Path(baseline_routes) / case_id / "run.json", case_id),
            route(Path(probe_routes) / case_id / "run.json", case_id)]) + " |")
    summary = dict(name=result.get("name"), policy=result.get("policy"),
                   disposition=result.get("disposition"), pairs=result.get("pairs"),
                   protocol_sha256=result.get("protocol_sha256"),
                   register_sha256=result.get("register_sha256"),
                   frozen_register=result.get("evidence", {}).get("frozen_register"),
                   fixed_pair_design=result.get("evidence", {}).get("fixed_pair_design"),
                   baseline_source=runs[0].get("worker", {}).get("source_identity"),
                   probe_source=runs[1].get("worker", {}).get("source_identity"),
                   elapsed_seconds=result.get("execution", {}).get("elapsed_seconds"),
                   evidence_bytes=result.get("evidence_bytes"))
    return summary, "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    declare = commands.add_parser("declare", help="write the discovery declaration")
    declare.add_argument("--testdata", type=Path, required=True,
                         help="the testdata artefacts root holding the approved stores")
    declare.add_argument("--timeout-ms", type=int, default=17_000)
    declare.add_argument("output", type=Path)
    routes = commands.add_parser("routes", help="write the diagnostic route experiment")
    routes.add_argument("declaration", type=Path)
    routes.add_argument("output", type=Path)
    render = commands.add_parser("report", help="render the discovery rows")
    render.add_argument("output", type=Path, help="retained fixed-pair output directory")
    render.add_argument("baseline_routes", type=Path, help="baseline diagnose output directory")
    render.add_argument("probe_routes", type=Path, help="probe diagnose output directory")
    args = parser.parse_args()
    if args.command == "declare":
        fixed_pair.write_new(args.output, declaration(args.testdata, args.timeout_ms))
    elif args.command == "routes":
        fixed_pair.write_new(args.output, routes_experiment(load(args.declaration)))
    else:
        summary, table = report(args.output, args.baseline_routes, args.probe_routes)
        print(json.dumps(summary, indent=2, sort_keys=True))
        print()
        print(table, end="")


if __name__ == "__main__":
    main()
