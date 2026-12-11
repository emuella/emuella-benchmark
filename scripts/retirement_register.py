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
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "fixed_pair", Path(__file__).resolve().parent / "fixed_pair.py")
fixed_pair = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fixed_pair)

ROOT = Path(__file__).resolve().parents[1]
P4 = ROOT / "docs/evidence/engine-route-p4-retirement-register.json"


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", type=Path, default=P4,
                        help="the frozen register (default: the P4 register)")
    commands = parser.add_subparsers(dest="command", required=True)
    bind = commands.add_parser("declare", help="write the runnable declaration")
    bind.add_argument("--testdata", type=Path, required=True,
                      help="the testdata artefacts root holding the approved stores")
    bind.add_argument("output", type=Path)
    check = commands.add_parser("verify", help="check a retained fixed-pair output")
    check.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "declare":
        protocol = declare(args.testdata, args.register)
        fixed_pair.write_new(args.output, protocol)
        print(json.dumps(dict(name=protocol["name"], endpoints=len(protocol["endpoints"]))))
    else:
        register = verify(args.output, args.register)
        print(json.dumps(dict(name=register["protocol"]["name"], frozen="pass",
                              register_sha256=register["register_sha256"])))


if __name__ == "__main__":
    main()
