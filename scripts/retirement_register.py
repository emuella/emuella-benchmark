#!/usr/bin/env python3
"""Frozen endpoint registers for engine-route retirement confirmations.

A frozen register is a committed `emuella-fixed-pair-protocol/v1` declaration
whose assets name store-relative paths: each asset's `path` equals its
`provenance.store_path`, so the committed file carries no machine path.
`declare` binds it to one testdata artefacts root, refusing any file whose
SHA-256 differs from the frozen identity, and writes the runnable declaration
for `fixed_pair.py run`. `verify` checks that a retained fixed-pair output ran
exactly the frozen register. Neither command changes, copies or publishes a
store file.

Three registers are committed: P4's, for the prepared-family routes R12, R20
and R23 (the default), and, selected with `--register`, P5's, for R11
(`owned-baseline`), and P6's, for the HT routes R7, R8 and R14. P5's one
derivative reference is P4's region reference, read in place; it generates none.

`references` generates the register's derivative references, the region and
reduced outputs that no approved product holds, as new files in one new child
of `rareplanes-expanded-v1` (the programme's settled decision 17: local, under
the store's existing rights review, never published or redistributed). An
Emuella worker built from codec `main` writes each from the general Part 1
path alone; the command records their lineage beside them and changes no
existing store file.

`generate` writes the register's project-authored inputs, whose component is
over the general Part 1 path's 64 Mi samples, and their region references as
one new child of the artefacts root (settled decision 22: generated without
external input, local, never published). It needs a worker built at codec
`a143253`, the last revision that serves such a component.

`ht` writes the P6 register's HT streams, the source crops they encode and
the general path's references for its lossy requests, as one new child of
`rareplanes-expanded-v1` under the same settled decision 17. The licence notice
and attribution are written first. It needs a worker built from codec `main`.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

SPEC = importlib.util.spec_from_file_location(
    "fixed_pair", Path(__file__).resolve().parent / "fixed_pair.py")
fixed_pair = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fixed_pair)

ROOT = Path(__file__).resolve().parents[1]
P4 = ROOT / "docs/evidence/engine-route-p4-retirement-register.json"
P5 = ROOT / "docs/evidence/engine-route-p5-retirement-register.json"
P6 = ROOT / "docs/evidence/engine-route-p6-retirement-register.json"
# The one new child of the approved store that holds the derivative references.
DERIVED = "rareplanes-expanded-v1/engine-route-p4-partial-references-v2"
# The store's retained CC BY-SA 4.0 notice, as its rights review recorded it.
NOTICE = "rareplanes-expanded-v1/source/LICENSE.txt"
NOTICE_SHA256 = "f627ad059128fa5246a21e25759c1d33e35c4bb6287d636c4b970f7df57e7eba"
ATTRIBUTION = ("J. Shermeyer, T. Hossler, A. Van Etten, D. Hogan, R. Lewis and D. Kim; "
               "In-Q-Tel - CosmiQ Works and AI.Reverie; RarePlanes Dataset, June 2020")
LINEAGE_SCHEMA = "emuella-derivative-reference-lineage/v1"
# The one new child of the artefacts root that holds the project-authored inputs.
GENERATED = "engine-route-p4-above-cap-v1"
GENERATED_SCHEMA = "emuella-generated-input-lineage/v1"
# The one new child of the approved store that holds P6's HT derivatives.
HT = "rareplanes-expanded-v1/engine-route-p6-ht-v1"
HT_SCHEMA = "emuella-ht-derivative-lineage/v1"
# A lossy stream whose decode is further than this from its source is refused.
HT_SOURCE_FLOOR_DB = 30.0


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def assets(protocol):
    """Every input and reference asset of the register, in order."""
    for endpoint in protocol["endpoints"]:
        for key in ("input", "reference"):
            if endpoint.get(key) is not None:
                yield endpoint[key]


def load_frozen(path=P4):
    """The frozen register, checked as a declaration with store-relative assets."""
    protocol = json.loads(Path(path).read_text())
    fixed_pair.validate(protocol)
    for asset in assets(protocol):
        store_path = (asset.get("provenance") or {}).get("store_path")
        if not isinstance(store_path, str) or asset.get("path") != store_path \
                or Path(store_path).is_absolute() or ".." in Path(store_path).parts:
            raise ValueError("a frozen asset path must equal its relative store path")
    return protocol


def declare(testdata, path=P4):
    """The frozen register bound to `testdata`, after checking every store file."""
    protocol = load_frozen(path)
    for asset in assets(protocol):
        located = Path(testdata) / asset["provenance"]["store_path"]
        if sha256_file(located) != asset["sha256"]:
            raise ValueError(f"store file differs from its frozen identity: "
                             f"{asset['provenance']['store_path']}")
        asset["path"] = str(located)
    fixed_pair.validate(protocol)
    return protocol


def unbound(protocol):
    """A bound declaration with each asset path restored to its store path."""
    protocol = json.loads(json.dumps(protocol))
    for asset in assets(protocol):
        asset["path"] = (asset.get("provenance") or {}).get("store_path")
    return protocol


def verify(output, path=P4):
    """Raise unless a retained fixed-pair output froze exactly this register."""
    register = json.loads((Path(output) / "register.json").read_text())
    if register.get("schema") != fixed_pair.REGISTER_SCHEMA:
        raise ValueError("not a fixed-pair register record")
    if unbound(register["protocol"]) != load_frozen(path):
        raise ValueError("the retained run did not freeze the committed register")
    return register


def request(endpoint):
    """The endpoint's output request: everything but its id and thread budget."""
    case = fixed_pair.normalise(endpoint)
    return {key: value for key, value in case.items() if key not in ("id", "threads")}


def derived(protocol):
    """Each derivative reference path with the one request it answers, in order."""
    requests = {}
    for endpoint in protocol["endpoints"]:
        reference = endpoint.get("reference") or {}
        store_path = reference.get("provenance", {}).get("store_path", "")
        if not store_path.startswith(DERIVED + "/"):
            continue
        output = endpoint["output"]
        if output.get("region") is None and output["reduction"] == 0:
            raise ValueError(f"a whole-image endpoint needs no derivative reference: "
                             f"{endpoint['id']}")
        if requests.setdefault(store_path, request(endpoint)) != request(endpoint):
            raise ValueError(f"endpoints sharing {store_path} request different outputs")
    return requests


def whole_image_reference(protocol, case):
    """The approved whole-image lossless reference of the case's input, if any."""
    for endpoint in protocol["endpoints"]:
        output = endpoint["output"]
        reference = endpoint.get("reference")
        if reference is not None and endpoint["input"]["sha256"] == case["input"]["sha256"] \
                and output["lossless"] and output.get("region") is None \
                and output["reduction"] == 0 \
                and not reference["provenance"]["store_path"].startswith(DERIVED + "/"):
            return reference
    return None


def crop(raw, image, region):
    """The region's rows of a packed interleaved raw image."""
    pixel = image["components"] * image["precision"] // 8
    row = image["width"] * pixel
    if len(raw) != row * image["height"]:
        raise ValueError("whole-image reference size differs from its declared image")
    return b"".join(raw[y * row + region["x"] * pixel:
                        y * row + (region["x"] + region["width"]) * pixel]
                    for y in range(region["y"], region["y"] + region["height"]))


def codec_build(build):
    """The worker and lineage identity of a `build-workers.py` output directory."""
    provenance = Path(build) / "build-provenance.json"
    worker = Path(build) / "emuella-worker"
    built = json.loads(provenance.read_text())
    if not worker.is_file() or built.get("emuella_tree") is None:
        raise ValueError("generation needs a worker built from a codec checkout "
                         "(build-workers.py --emuella-source)")
    return worker, dict(emuella_revision=built["emuella_revision"],
                        emuella_tree=built["emuella_tree"], profile=built["profile"],
                        features=built["features"], worker_sha256=sha256_file(worker),
                        build_provenance_sha256=sha256_file(provenance),
                        worker_source_sha256=built["source_sha256"])


def export(worker, mode, case, *paths):
    """The worker's summary of one export of `case` to new `paths`."""
    with tempfile.TemporaryDirectory() as scratch:
        case_path = Path(scratch) / "case.json"
        case_path.write_text(json.dumps(case))
        result = subprocess.run([str(worker), mode, str(case_path), *map(str, paths)],
                                capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{mode} failed for {case['id']}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def store_notice(testdata):
    """The approved store's licence notice, after checking its identity."""
    notice = testdata / NOTICE
    if sha256_file(notice) != NOTICE_SHA256:
        raise ValueError(f"the store's licence notice differs from {NOTICE_SHA256}")
    return notice


def new_child(child, notice, modifications):
    """Create a derivative child, with its licence notice and attribution first."""
    child.mkdir()
    shutil.copyfile(notice, child / "LICENSE.txt")
    if sha256_file(child / "LICENSE.txt") != NOTICE_SHA256:
        raise RuntimeError("copied licence notice differs from the store's")
    with open(child / "ATTRIBUTION.md", "x") as handle:
        handle.write(
            f"RarePlanes Dataset, June 2020: {ATTRIBUTION}.\n"
            "CC BY-SA 4.0: https://creativecommons.org/licenses/by-sa/4.0/\n"
            f"Modifications: {modifications}. lineage.json retains source, build and request "
            "identities. Local use only; not for publication or redistribution.\n")


def references(testdata, build, path=P4):
    """Generate the register's derivative references into their new child.

    `build` is a `build-workers.py` output directory for codec `main`. The
    child must not exist. Each reference is the worker's general-path export.
    A region of a lossless input must also equal the same crop of the input's
    approved whole-image reference. The lineage records the source, build and
    request identities, the route the routed `decode_partial` takes and
    whether it reproduces the reference; any mismatch raises after the
    lineage is written, so the evidence stays beside the references.
    """
    protocol = load_frozen(path)
    testdata = Path(testdata)
    requests = derived(protocol)
    if not requests:
        raise ValueError("the register declares no derivative reference")
    notice = store_notice(testdata)
    worker, generator = codec_build(build)
    child = testdata / DERIVED
    new_child(child, notice, "region and reduced-resolution decodes of lossless JPEG 2000 "
              "derivatives of the prepared-final raw products, as raw packed interleaved samples")
    records, failures = [], []
    for store_path, case in requests.items():
        case = json.loads(json.dumps(case))
        case.update(id=Path(store_path).stem, threads=1, reference=None)
        case["input"]["path"] = str(testdata / case["input"]["provenance"]["store_path"])
        located = testdata / store_path
        summary = export(worker, "--export-reference", case, located)
        if sha256_file(located) != summary["sha256"]:
            raise RuntimeError(f"written reference differs from its export: {store_path}")
        region = case["output"]["region"]
        whole = whole_image_reference(protocol, case)
        source_crop = None
        if region is not None and case["output"]["reduction"] == 0 and whole is not None:
            approved = (testdata / whole["provenance"]["store_path"]).read_bytes()
            if fixed_pair.sha256(approved) != whole["sha256"]:
                raise ValueError(f"store file differs from its frozen identity: "
                                 f"{whole['provenance']['store_path']}")
            source_crop = dict(
                store_path=whole["provenance"]["store_path"], sha256=whole["sha256"],
                identical=fixed_pair.sha256(crop(approved, case["image"], region))
                == summary["sha256"])
        records.append(dict(
            store_path=store_path, sha256=summary["sha256"], bytes=summary["bytes"],
            input=dict(store_path=case["input"]["provenance"]["store_path"],
                       sha256=case["input"]["sha256"]),
            region=region, reduction=case["output"]["reduction"],
            image=case["output"]["image"], general_path=summary["general_path"],
            routed_route=summary["routed_route"],
            routed_identical=summary["routed_identical"], source_crop=source_crop))
        if not summary["routed_identical"]:
            failures.append(f"routed decode_partial differs from {store_path}")
        if source_crop is not None and not source_crop["identical"]:
            failures.append(f"approved whole-image crop differs from {store_path}")
    fixed_pair.write_new(child / "lineage.json", dict(
        schema=LINEAGE_SCHEMA, attribution=ATTRIBUTION, licence="CC BY-SA 4.0",
        notice_sha256=NOTICE_SHA256, authority="engine-route consolidation plan, "
        "settled decision 17: local derivatives under rareplanes-expanded-v1, never published",
        register=protocol["name"],
        generator=generator,
        references=records))
    if failures:
        raise RuntimeError("; ".join(failures))
    return records


def ht_streams(protocol):
    """Each HT derivative stream path with its asset and image, in order.

    The asset's provenance is the stream's whole recipe, in strings: the
    approved `source`, its `source_sha256` and `source_size` (`WIDTHxHEIGHT`),
    an optional `source_crop` (`X,Y,WIDTH,HEIGHT`), the `decomposition_levels`
    and, for a lossy stream, the `target_bpp`.
    """
    streams = {}
    for endpoint in protocol["endpoints"]:
        asset = endpoint["input"]
        store_path = asset.get("provenance", {}).get("store_path", "")
        if not store_path.startswith(HT + "/"):
            continue
        stream = dict(asset=asset, image=endpoint["image"])
        if streams.setdefault(store_path, stream) != stream:
            raise ValueError(f"endpoints declare different streams at {store_path}")
    return streams


def ht_crop_path(provenance):
    """The store path of a recipe's source crop in the HT child, or none."""
    if "source_crop" not in provenance:
        return None
    x, y, width, height = provenance["source_crop"].split(",")
    source = Path(provenance["source"])
    return f"{HT}/{source.parent.name}-{source.stem}-crop-{x}-{y}-{width}x{height}.raw"


def ht_references(protocol):
    """Each lossy HT reference path with its asset and the one request it answers.

    A window sequence over the whole image delivers the whole-image output, so
    it shares that request's reference; a region or reduced request keeps the
    component selection that the endpoint makes.
    """
    references = {}
    for endpoint in protocol["endpoints"]:
        asset = endpoint["reference"]
        store_path = asset.get("provenance", {}).get("store_path", "")
        if not store_path.startswith(HT + "/") or endpoint["output"]["lossless"]:
            continue
        case = request(endpoint)
        partial = case["output"]["region"] is not None or case["output"]["reduction"] != 0
        case["settings"] = {key: value for key, value in case["settings"].items()
                            if key == "coding" or (partial and key == "planar_component")}
        if references.setdefault(store_path, case) != case:
            raise ValueError(f"endpoints sharing {store_path} request different outputs")
    return references


def ht_source(testdata, provenance):
    """The recipe's approved source bytes, checked against their identity."""
    approved = (testdata / provenance["source"]).read_bytes()
    if fixed_pair.sha256(approved) != provenance["source_sha256"]:
        raise ValueError(f"store file differs from its frozen identity: {provenance['source']}")
    return approved


def ht(testdata, build, path=P6):
    """Generate the register's HT streams, source crops and lossy references.

    `build` is a `build-workers.py` output directory for codec `main`. The
    child must not exist; the store's licence notice and the attribution are
    its first files. Every approved source is checked before the child is made.
    The worker refuses a lossless stream that does not decode to its source.
    The lineage records the source, build and request identities and the route
    of each routed decode. A digest that differs from the frozen register, or a
    routed decode that differs from its reference, raises after the lineage is
    written, so the evidence stays beside the files.
    """
    protocol = load_frozen(path)
    testdata = Path(testdata)
    streams, requests = ht_streams(protocol), ht_references(protocol)
    if not streams:
        raise ValueError("the register declares no HT derivative stream")
    notice = store_notice(testdata)
    for stream in streams.values():
        ht_source(testdata, stream["asset"]["provenance"])
    worker, generator = codec_build(build)
    child = testdata / HT
    new_child(child, notice, "crops of the prepared-final raw products, lossless and lossy "
              "HTJ2K encodings of those products and crops, and whole-image, region and "
              "reduced-resolution decodes of the lossy encodings, as raw packed interleaved "
              "samples")
    frozen = {asset["provenance"]["store_path"]: asset["sha256"] for asset in assets(protocol)}
    crops, encoded, records, failures = {}, [], [], []

    def check(store_path, digest):
        if sha256_file(testdata / store_path) != digest:
            raise RuntimeError(f"written file differs from its export: {store_path}")
        if frozen.get(store_path, digest) != digest:
            failures.append(f"generated file differs from its frozen identity: {store_path}")

    for store_path, stream in streams.items():
        provenance, image = stream["asset"]["provenance"], stream["image"]
        source, digest = provenance["source"], provenance["source_sha256"]
        cropped = ht_crop_path(provenance)
        if cropped is not None:
            if cropped not in crops:
                width, height = map(int, provenance["source_size"].split("x"))
                region = dict(zip(("x", "y", "width", "height"),
                                  map(int, provenance["source_crop"].split(",")), strict=True))
                samples = crop(ht_source(testdata, provenance),
                               dict(image, width=width, height=height), region)
                with open(testdata / cropped, "xb") as handle:
                    handle.write(samples)
                crops[cropped] = dict(store_path=cropped, sha256=fixed_pair.sha256(samples),
                                      bytes=len(samples), region=region, image=image,
                                      source=dict(store_path=source, sha256=digest))
                check(cropped, crops[cropped]["sha256"])
            source, digest = cropped, crops[cropped]["sha256"]
        settings = dict(coding="ht", decomposition_levels=int(provenance["decomposition_levels"]))
        lossless = "target_bpp" not in provenance
        if not lossless:
            settings["target_bpp"] = float(provenance["target_bpp"])
        summary = export(worker, "--export-ht", dict(
            id=Path(store_path).stem, operation="encode", threads=1, image=image,
            input=dict(path=str(testdata / source), sha256=digest), reference=None,
            settings=settings, output=dict(
                colour="native", container="j2k", layout="interleaved", image=image,
                lossless=lossless, reduction=0, region=None,
                minimum_psnr_db=None if lossless else HT_SOURCE_FLOOR_DB)),
            testdata / store_path)
        check(store_path, summary["sha256"])
        encoded.append(dict(summary, store_path=store_path, settings=settings, image=image,
                            encoder_input=dict(store_path=source, sha256=digest)))
    written = {record["store_path"]: record["sha256"] for record in encoded}
    for store_path, case in requests.items():
        stream = case["input"]["provenance"]["store_path"]
        case = dict(case, id=Path(store_path).stem, threads=1, reference=None,
                    input=dict(path=str(testdata / stream), sha256=written[stream]))
        summary = export(worker, "--export-reference", case, testdata / store_path)
        check(store_path, summary["sha256"])
        records.append(dict(
            summary, store_path=store_path, settings=case["settings"],
            input=dict(store_path=stream, sha256=written[stream]),
            region=case["output"]["region"], reduction=case["output"]["reduction"],
            image=case["output"]["image"]))
        if not summary["routed_identical"]:
            failures.append(f"routed decode differs from {store_path}")
    lineage = dict(
        schema=HT_SCHEMA, attribution=ATTRIBUTION, licence="CC BY-SA 4.0",
        notice_sha256=NOTICE_SHA256, authority="engine-route consolidation plan, "
        "settled decision 17: local derivatives under rareplanes-expanded-v1, never published",
        register=protocol["name"], generator=generator, crops=list(crops.values()),
        streams=encoded, references=records)
    fixed_pair.write_new(child / "lineage.json", lineage)
    if failures:
        raise RuntimeError("; ".join(failures))
    return lineage


def generated(protocol):
    """Each project-authored input path with its one generation case, in order.

    The case is the headline `decode` of the endpoints' shared region, with the
    reference that the endpoints compare against.
    """
    cases = {}
    for endpoint in protocol["endpoints"]:
        store_path = endpoint["input"].get("provenance", {}).get("store_path", "")
        if not store_path.startswith(GENERATED + "/"):
            continue
        case = request(endpoint)
        case["settings"] = dict(coding=case["settings"]["coding"])
        if cases.setdefault(store_path, case) != case:
            raise ValueError(f"endpoints sharing {store_path} request different outputs")
    return cases


def generate(testdata, build, path=P4):
    """Generate the register's project-authored inputs and region references.

    `build` is a `build-workers.py` output directory for codec `a143253`. The
    child must not exist. The worker refuses to write a stream that does not
    decode to its scene. The lineage records the build and recipe identities;
    a digest that differs from the frozen register raises after the lineage is
    written, so the evidence stays beside the files.
    """
    protocol = load_frozen(path)
    testdata = Path(testdata)
    cases = generated(protocol)
    if not cases:
        raise ValueError("the register declares no project-authored input")
    worker, generator = codec_build(build)
    child = testdata / GENERATED
    child.mkdir()
    records, failures = [], []
    for store_path, case in cases.items():
        frozen = dict(stream=case["input"], reference=case["reference"])
        files = {key: asset["provenance"]["store_path"] for key, asset in frozen.items()}
        case = dict(case, id=Path(store_path).stem, threads=1, reference=None)
        summary = export(worker, "--export-generated", case,
                         *(testdata / name for name in files.values()))
        for key, name in files.items():
            if sha256_file(testdata / name) != summary[key]["sha256"]:
                raise RuntimeError(f"written file differs from its export: {name}")
            if summary[key]["sha256"] != frozen[key]["sha256"]:
                failures.append(f"generated file differs from its frozen identity: {name}")
        records.append(dict(
            {key: dict(summary[key], store_path=name) for key, name in files.items()},
            recipe=case["input"]["provenance"]["recipe"],
            layout=case["input"]["provenance"]["layout"], image=case["image"],
            region=case["output"]["region"], scene_identical=summary["scene_identical"]))
    fixed_pair.write_new(child / "lineage.json", dict(
        schema=GENERATED_SCHEMA, origin="project-authored by emuella-benchmark "
        "workers/src/generated.rs, with no external input",
        authority="engine-route consolidation plan, settled decision 22: local, never published",
        register=protocol["name"], generator=generator, inputs=records))
    if failures:
        raise RuntimeError("; ".join(failures))
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", type=Path, default=P4,
                        help="the frozen register (default: the P4 register; P5's and P6's "
                        "are docs/evidence/engine-route-p{5,6}-retirement-register.json)")
    commands = parser.add_subparsers(dest="command", required=True)
    bind = commands.add_parser("declare", help="write the runnable declaration")
    bind.add_argument("--testdata", type=Path, required=True,
                      help="the testdata artefacts root holding the approved stores")
    bind.add_argument("output", type=Path)
    check = commands.add_parser("verify", help="check a retained fixed-pair output")
    check.add_argument("output", type=Path)
    for name, summary, codec in (
            ("references", "generate the derivative references", "main"),
            ("generate", "generate the project-authored inputs", "a143253"),
            ("ht", "generate the HT streams and references", "main")):
        writer = commands.add_parser(name, help=summary)
        writer.add_argument("--testdata", type=Path, required=True,
                            help="the testdata artefacts root holding the approved stores")
        writer.add_argument("--build", type=Path, required=True,
                            help=f"a build-workers.py output directory for codec {codec}")
    args = parser.parse_args()
    if args.command == "references":
        for record in references(args.testdata, args.build, args.register):
            print(json.dumps({key: record[key] for key in (
                "store_path", "sha256", "bytes", "routed_route", "routed_identical")}
                | dict(source_crop=record["source_crop"] and record["source_crop"]["identical"])))
    elif args.command == "generate":
        for record in generate(args.testdata, args.build, args.register):
            print(json.dumps({key: record[key] for key in (
                "stream", "reference", "layout", "scene_identical")}))
    elif args.command == "ht":
        lineage = ht(args.testdata, args.build, args.register)
        for key in ("crops", "streams", "references"):
            for record in lineage[key]:
                print(json.dumps({name: record[name] for name in (
                    "store_path", "sha256", "bytes", "source_exact", "source_psnr_db",
                    "routed_route", "routed_identical") if name in record}))
    elif args.command == "declare":
        protocol = declare(args.testdata, args.register)
        fixed_pair.write_new(args.output, protocol)
        print(json.dumps(dict(name=protocol["name"], endpoints=len(protocol["endpoints"]))))
    else:
        register = verify(args.output, args.register)
        print(json.dumps(dict(name=register["protocol"]["name"], frozen="pass",
                              register_sha256=register["register_sha256"])))


if __name__ == "__main__":
    main()
