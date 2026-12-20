#!/usr/bin/env python3
"""Fixed-pair runner for a declared endpoint register and acceptance policy.

A protocol declaration names its endpoints (one benchmark case each) and one
registered acceptance policy. The runner freezes the register before any
observation, refuses a design whose worst case, harness overhead included,
exceeds the policy's observation window, runs the harness `pair` command under
that deadline and the session evidence cap, and derives bit-identity receipts,
the fixed-pair design receipt and the declared acceptance from the retained
runs. It never edits, reruns or replaces a batch.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import time

SCHEMA = "emuella-fixed-pair-protocol/v1"
REGISTER_SCHEMA = "emuella-fixed-pair-register/v1"
RESULT_SCHEMA = "emuella-fixed-pair-result/v1"
RETIREMENT = "route-retirement-policy/v1"
DISCOVERY = "fixed-pair-discovery/v1"
# Decision 0007's fixed design and margins, and decision 4's session caps.
# A declaration must restate a policy's constants exactly.
POLICIES = {
    RETIREMENT: dict(pairs=20, time_upper_bound=0.05, rss_percent=110),
    DISCOVERY: dict(),
}
OBSERVATION_SECONDS = {RETIREMENT: 7200, DISCOVERY: 3600}
EVIDENCE_BYTES = 2 * 1024**3
# How often the running harness's evidence is measured against the cap.
EVIDENCE_POLL_SECONDS = 1
# Admission margin for harness work outside every worker's batch timeout: per
# process (request, spawn, polling, response and batch records) and per session
# (identities, asset digests, run records and the comparison).
HARNESS_MS_PER_PROCESS = 100
HARNESS_SECONDS_PER_SESSION = 60
TIMING_VERDICTS = ("improved", "equivalent", "inconclusive", "regressed")
SIDES = ("baseline", "candidate")
# Every `ineligible` result ends with this; the caller knows the attempt number.
FAILED_ATTEMPT = "a failed attempt: the route stays with its gap recorded"
PROTOCOL_KEYS = {"schema", "name", "acceptance", "timeout_ms", "max_observation_seconds",
                 "environment_tags", "endpoints"}
# Fields the harness serialises with a default when a declaration omits them.
CASE_DEFAULTS = dict(reference=None, settings={})
OUTPUT_DEFAULTS = dict(region=None, minimum_psnr_db=None)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def integer(value, low, high, name):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer in {low}..={high}")
    return value


def validate(protocol):
    """Return the declared pair count after checking the whole declaration."""
    if not isinstance(protocol, dict) or set(protocol) - PROTOCOL_KEYS:
        raise ValueError("protocol declaration has unknown or missing fields")
    if protocol.get("schema") != SCHEMA:
        raise ValueError(f"protocol schema must be {SCHEMA}")
    if not isinstance(protocol.get("name"), str) or not protocol["name"]:
        raise ValueError("protocol needs a name")
    acceptance = protocol.get("acceptance")
    if not isinstance(acceptance, dict) or acceptance.get("policy") not in POLICIES:
        raise ValueError("acceptance must name a registered policy: " + ", ".join(POLICIES))
    policy = acceptance["policy"]
    constants = POLICIES[policy]
    if set(acceptance) != {"policy", "pairs", *constants}:
        raise ValueError(f"{policy} acceptance declares exactly: pairs, " + ", ".join(constants))
    for key, value in constants.items():
        if acceptance[key] != value or type(acceptance[key]) is not type(value):
            raise ValueError(f"{policy} fixes {key} at {value}")
    pairs = integer(acceptance["pairs"], 5, 1000, "pairs")
    if policy == RETIREMENT and pairs != 20:
        raise ValueError(f"{policy} fixes pairs at 20")
    timeout = integer(protocol.get("timeout_ms"), 1, 3_600_000, "timeout_ms")
    window = integer(protocol.get("max_observation_seconds"), 1, OBSERVATION_SECONDS[policy],
                     "max_observation_seconds")
    tags = protocol.get("environment_tags", {})
    if not isinstance(tags, dict) or not all(isinstance(v, str) for v in tags.values()):
        raise ValueError("environment_tags must map names to strings")
    endpoints = protocol.get("endpoints")
    if not isinstance(endpoints, list) or not endpoints:
        raise ValueError("protocol needs a nonempty endpoint register")
    ids = [e.get("id") if isinstance(e, dict) else None for e in endpoints]
    if not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("endpoint ids must be unique nonempty strings")
    # Every endpoint runs once per side per pair, each process bounded by the
    # timeout, plus the harness's own work around the processes.
    processes = 2 * pairs * len(endpoints)
    worst = math.ceil((timeout + HARNESS_MS_PER_PROCESS) * processes / 1000) \
        + HARNESS_SECONDS_PER_SESSION
    if worst > window:
        raise ValueError(f"admission refused: worst case {worst} s exceeds the "
                         f"{window} s observation window")
    return pairs


def normalise(endpoint):
    """The endpoint as the harness records it in run.json, defaults included."""
    case = dict(CASE_DEFAULTS, **endpoint)
    for key in ("input", "reference"):
        if isinstance(case[key], dict):
            case[key] = dict(dict(provenance={}), **case[key])
    if isinstance(case.get("output"), dict):
        case["output"] = dict(OUTPUT_DEFAULTS, **case["output"])
    return case


def experiment(protocol):
    pairs = validate(protocol)
    return dict(schema_version=1, name=protocol["name"],
                protocol=dict(rounds=pairs, samples_per_batch=1, warmup=0,
                              timeout_ms=protocol["timeout_ms"], boundary="codec_operation",
                              context_policy="fresh_process_per_batch",
                              cache_policy="warm_input", practical_relative_threshold=0.05),
                environment_tags=protocol.get("environment_tags", {}),
                cases=[normalise(e) for e in protocol["endpoints"]])


def write_new(path, value):
    with open(path, "x") as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.write("\n")


class Terminated(Exception):
    pass


def terminate(signum, frame):
    # Hold any further SIGTERM from here, so none can interrupt the stop that
    # follows before `stop_tree` masks it; the runner then exits with 143.
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    raise Terminated


def process_table():
    """Map each live process to its parent and process group, from /proc."""
    table = {}
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            except (OSError, IndexError):
                continue
            table[int(entry.name)] = (int(fields[1]), int(fields[2]))
    return table


def stop_tree(process):
    """Stop the harness and every descendant's process group.

    The harness starts each worker in its own process group, so killing the
    harness group alone would leave an in-flight worker running. The harness
    group is stopped first so it cannot start another worker meanwhile.
    SIGTERM is held until every group is killed and the harness reaped, so a
    second SIGTERM cannot leave the harness stopped with its groups alive; a
    held SIGTERM is delivered once the stop completes.
    """
    held = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    try:
        try:
            os.killpg(process.pid, signal.SIGSTOP)
        except ProcessLookupError:
            pass  # The harness group ended just before the stop.
        table = process_table()
        groups, frontier = {process.pid}, [process.pid]
        while frontier:
            parent = frontier.pop()
            for pid, (ppid, group) in table.items():
                if ppid == parent:
                    groups.add(group)
                    frontier.append(pid)
        for group in groups:
            try:
                os.killpg(group, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait()
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, held)


def invoke(command, log, seconds, evidence=None):
    """Run the harness under a deadline and, given an evidence directory, the cap.

    Returns `(exit_code, None)` when the harness exits, or `(None, reason)`
    after stopping its whole tree, where `reason` is `deadline` or
    `evidence_cap`. SIGTERM also stops the tree and ends the runner with 143.
    """
    original = signal.pthread_sigmask(signal.SIG_BLOCK, set())
    previous = signal.signal(signal.SIGTERM, terminate)
    stopping = False
    try:
        with open(log, "x") as output:
            process = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT,
                                       start_new_session=True)
            deadline = time.monotonic() + seconds
            try:
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        stop_tree(process)
                        return None, "deadline"
                    try:
                        return process.wait(timeout=min(remaining, EVIDENCE_POLL_SECONDS)), None
                    except subprocess.TimeoutExpired:
                        pass
                    if evidence is not None and evidence_bytes(evidence) > EVIDENCE_BYTES:
                        stop_tree(process)
                        return None, "evidence_cap"
            except Terminated:
                stopping = True
                # A SIGTERM held during a completed stop arrives once it ends.
                if process.returncode is None:
                    stop_tree(process)
                raise SystemExit(128 + signal.SIGTERM)
    except Terminated:
        # A SIGTERM held while the deadline stopped the harness.
        stopping = True
        raise SystemExit(128 + signal.SIGTERM)
    finally:
        signal.signal(signal.SIGTERM, previous)
        # A terminating runner keeps any later SIGTERM held until it exits.
        if not stopping:
            signal.pthread_sigmask(signal.SIG_SETMASK, original)


def run(benchmark, declaration, baseline, candidate, output):
    text = Path(declaration).read_bytes()
    protocol = json.loads(text)
    design = experiment(protocol)
    output = Path(output)
    output.mkdir()
    # The register is frozen on disk before the first worker process starts.
    write_new(output / "register.json", dict(
        schema=REGISTER_SCHEMA, protocol=protocol, protocol_sha256=sha256(text),
        register_sha256=sha256(canonical(protocol["endpoints"])),
        frozen_unix_ms=int(time.time() * 1000)))
    write_new(output / "experiment.json", design)
    started = time.monotonic()
    code, stopped = invoke([str(benchmark), "pair", str(output / "experiment.json"),
                            str(baseline), str(candidate), str(output / "pair")],
                           output / "pair.log", protocol["max_observation_seconds"], output)
    elapsed = time.monotonic() - started
    result = assess(output, dict(exit_code=code, elapsed_seconds=round(elapsed, 3),
                                 deadline_expired=stopped == "deadline",
                                 evidence_cap_exceeded=stopped == "evidence_cap"))
    write_new(output / "result.json", result)
    return result


def load(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def evidence_bytes(root):
    """Bytes of every regular file under `root`; a file removed meanwhile counts nothing."""
    total = 0
    for path in Path(root).rglob("*"):
        try:
            if path.is_file():
                total += path.stat().st_size
        except FileNotFoundError:
            pass
    return total


def incomplete_batches(runs):
    """Each side's batches that did not complete, by endpoint and harness status.

    The record is the workspace helper's `evidence["incomplete_batches"]`:
    side -> endpoint -> status other than `ok` -> positive count, with both
    sides always present and an endpoint listed only when it has such a batch.
    """
    found = {side: {} for side in SIDES}
    for side, run in zip(SIDES, runs):
        for batch in run["batches"]:
            if batch["status"] != "ok":
                statuses = found[side].setdefault(batch["case_id"], {})
                statuses[batch["status"]] = statuses.get(batch["status"], 0) + 1
    return found


def incomplete_reasons(found, sides=SIDES):
    """A timed-out side is reported apart from a side whose batches failed otherwise."""
    reasons = []
    for side in sides:
        timed_out, failed = [], []
        for endpoint, statuses in sorted(found.get(side, {}).items()):
            if statuses.get("timeout"):
                timed_out.append(f"{endpoint} ({statuses['timeout']})")
            others = {k: v for k, v in statuses.items() if k != "timeout"}
            if others:
                failed.append(f"{endpoint} (" + ", ".join(
                    f"{status} {count}" for status, count in sorted(others.items())) + ")")
        if timed_out:
            reasons.append(f"{side} timed out: " + ", ".join(timed_out))
        if failed:
            reasons.append(f"{side} failed: " + ", ".join(failed))
    return reasons


def digests(run, case_id):
    """Every measured output digest for one endpoint, or None when any is absent."""
    found = []
    for batch in run["batches"]:
        if batch["case_id"] != case_id:
            continue
        record = ((batch.get("response") or {}).get("diagnostics") or {}).get("decode_output")
        if batch["status"] != "ok" or not isinstance(record, dict) \
                or not isinstance(record.get("sha256"), str):
            return None
        found.append(record["sha256"])
    return found or None


def headline_verified_differences(runs, endpoints):
    """Each endpoint whose sides report different `headline_verified` values.

    A side's values are the distinct `diagnostics.decode_output.headline_verified`
    values of its batches that carry a decode output record, an absent value
    as None, in a fixed order. An endpoint is listed only when both sides carry
    such a record and their values differ: one side's headline `decode`
    succeeded where the other's was refused, which the bit-identity receipt of
    the measured outputs does not show. This is reported for the caller's
    retirement test and decides no disposition.
    """
    found = {}
    for endpoint in endpoints:
        sides = {}
        for side, run in zip(SIDES, runs):
            values = []
            for batch in run["batches"]:
                record = ((batch.get("response") or {}).get("diagnostics") or {}) \
                    .get("decode_output")
                if batch["case_id"] == endpoint and isinstance(record, dict) \
                        and record.get("headline_verified") not in values:
                    values.append(record.get("headline_verified"))
            sides[side] = sorted(values, key=lambda value: json.dumps(value, sort_keys=True))
        if all(sides.values()) and sides["baseline"] != sides["candidate"]:
            found[endpoint] = sides
    return found


def design_receipt(runs, frozen, pairs):
    """'pass' only for the frozen experiment as an unaltered AB/BA fixed-pair sequence."""
    if any(r["experiment"] != frozen for r in runs) or runs[0]["pair_id"] is None \
            or runs[0]["pair_id"] != runs[1]["pair_id"]:
        return "fail"
    protocol = frozen["protocol"]
    if (protocol["rounds"], protocol["samples_per_batch"], protocol["warmup"],
            protocol["context_policy"]) != (pairs, 1, 0, "fresh_process_per_batch"):
        return "fail"
    for case in frozen["cases"]:
        index = []
        for run in runs:
            batches = {b["round"]: b for b in run["batches"] if b["case_id"] == case["id"]}
            if sorted(batches) != list(range(pairs)) or \
                    len([b for b in run["batches"] if b["case_id"] == case["id"]]) != pairs:
                return "fail"
            if any(b["response"] is not None and len(b["response"]["samples_ns"]) > 1
                   for b in batches.values()):
                return "fail"
            index.append({r: b["execution_index"] for r, b in batches.items()})
        for r in range(pairs):
            first, second = (index[0][r], index[1][r]) if r % 2 == 0 else (index[1][r], index[0][r])
            if second != first + 1:
                return "fail"
    return "pass"


def assess(output, execution=None):
    """Derive receipts and the declared acceptance from a retained output directory."""
    output = Path(output)
    register = load(output / "register.json")
    frozen = load(output / "experiment.json")
    result = dict(schema=RESULT_SCHEMA, execution=execution or {}, reasons=[])

    def finish(disposition, *reasons):
        result["disposition"] = disposition
        result["reasons"] = list(reasons)
        return result

    if register is None or frozen is None or register.get("schema") != REGISTER_SCHEMA:
        return finish("blocked", "missing frozen register or experiment")
    protocol = register["protocol"]
    policy = protocol["acceptance"]["policy"]
    pairs = protocol["acceptance"]["pairs"]
    result.update(name=protocol["name"], policy=policy, pairs=pairs,
                  protocol_sha256=register["protocol_sha256"],
                  register_sha256=register["register_sha256"],
                  endpoints=[e["id"] for e in protocol["endpoints"]])
    size = evidence_bytes(output)
    result["evidence_bytes"] = size
    if result["execution"].get("deadline_expired"):
        return finish("blocked", "observation window expired; the harness was stopped")
    if result["execution"].get("evidence_cap_exceeded"):
        return finish("blocked", "evidence exceeded the 2 GiB session cap during the run; "
                      "the harness was stopped")
    comparison = load(output / "pair" / "comparison.json")
    runs = [load(output / "pair" / side / "run.json") for side in SIDES]
    if comparison is None or None in runs:
        return finish("blocked", "the harness did not complete a paired comparison")
    result["comparison"] = comparison
    result["incomplete_batches"] = incomplete_batches(runs)
    result["headline_verified_differences"] = headline_verified_differences(
        runs, result["endpoints"])
    frozen_ok = sha256(canonical(protocol["endpoints"])) == register["register_sha256"] \
        and experiment(protocol) == frozen
    receipts = {}
    for endpoint in result["endpoints"]:
        observed = [digests(run, endpoint) for run in runs]
        if None not in observed:
            receipts[endpoint] = "pass" if len(set(observed[0] + observed[1])) == 1 else "fail"
    result["evidence"] = dict(
        frozen_register="pass" if frozen_ok else "fail",
        fixed_pair_design=design_receipt(runs, frozen, pairs),
        bit_identity=receipts)
    if size > EVIDENCE_BYTES:
        return finish("blocked", "evidence exceeds the 2 GiB session cap")
    if policy == DISCOVERY:
        return finish("diagnostic", "discovery evidence carries no acceptance")
    return retirement(result, comparison)


def retirement(result, comparison):
    """Decision 0007 on every endpoint, with the workspace helper's dispositions.

    The dispositions follow decision 0007's interpretations of incomplete
    evidence and the workspace helper's `retirement` route: `ineligible` is
    always a failed attempt and `blocked` never is. A baseline-side incomplete
    batch invalidates the session (`blocked`; it counts against the session cap
    but not as an attempt), whatever the candidate shows. A candidate-side
    incomplete batch, a differing output or an undefined relative interval
    (`inconclusive`) is `ineligible`. Only the caller knows the attempt number
    and that the baseline is codec `main` just before the retirement.
    """
    def finish(disposition, *reasons):
        result["disposition"] = disposition
        result["reasons"] = list(reasons)
        return result

    evidence, endpoints = result["evidence"], result["endpoints"]
    if not comparison.get("baseline_source_identity") or \
            comparison.get("baseline_source_identity") == comparison.get("candidate_source_identity"):
        return finish("blocked", "baseline and candidate need distinct source identities")
    unsound = [k for k in ("frozen_register", "fixed_pair_design") if evidence[k] != "pass"]
    if unsound:
        return finish("blocked", "missing or invalid confirmation design: " + ", ".join(unsound))
    incomplete = result["incomplete_batches"]
    if incomplete["baseline"]:
        # A control that did not complete cannot show the candidate failing.
        return finish("blocked", *incomplete_reasons(incomplete, ("baseline",)),
                      "session invalid: it counts against the session cap but not as an attempt")
    # An endpoint with an incomplete batch has no receipt; that batch decides it.
    missing = [e for e in endpoints
               if e not in incomplete["candidate"] and e not in evidence["bit_identity"]]
    if missing:
        return finish("blocked", "missing bit-identity receipt: " + ", ".join(missing))
    differs = [e for e in endpoints if evidence["bit_identity"].get(e) == "fail"]
    if differs or incomplete["candidate"]:
        reasons = incomplete_reasons(incomplete, ("candidate",))
        if differs:
            reasons.append("output differs from the baseline: " + ", ".join(differs))
        return finish("ineligible", *reasons, FAILED_ATTEMPT)
    cases = comparison.get("cases", [])
    if sorted(c.get("case_id") for c in cases) != sorted(endpoints):
        return finish("blocked", "comparison coverage differs from the frozen endpoint register")
    if comparison.get("verdict") not in TIMING_VERDICTS:
        return finish("blocked", "invalid or incomparable timing evidence")
    slower, undefined, larger = [], [], []
    for case in cases:
        interval = case.get("relative_interval_99")
        # The comparator leaves an inconclusive endpoint's interval undefined
        # when its noise interval reaches zero. That cannot show the +5% bound,
        # so it does not meet the time rule.
        if case.get("verdict") == "inconclusive" and interval is None:
            undefined.append(case["case_id"])
        elif case.get("verdict") not in TIMING_VERDICTS or interval is None \
                or len(interval) != 2 or not all(math.isfinite(v) for v in interval) \
                or interval[0] > interval[1]:
            return finish("blocked", "missing or invalid per-endpoint timing evidence")
        peaks = []
        for side in ("baseline_measurements", "candidate_measurements"):
            summary = case.get(side) or {}
            peak = summary.get("peak_rss_bytes")
            if type(peak) is not int or peak <= 0 or \
                    summary.get("rss_observed_batches") != result["pairs"]:
                return finish("blocked", "peak RSS not observed in every fresh process: "
                              + case["case_id"])
            peaks.append(peak)
        if interval is not None and interval[1] > POLICIES[RETIREMENT]["time_upper_bound"]:
            slower.append(case["case_id"])
        # Integer arithmetic keeps the 110% boundary exact.
        if peaks[1] * 100 > peaks[0] * POLICIES[RETIREMENT]["rss_percent"]:
            larger.append(case["case_id"])
    reasons = []
    if slower:
        reasons.append("time upper bound above +5%: " + ", ".join(slower))
    if undefined:
        reasons.append("time rule not met, relative interval undefined (inconclusive): "
                       + ", ".join(undefined))
    if larger:
        reasons.append("peak RSS above 110% of the baseline: " + ", ".join(larger))
    if reasons:
        return finish("ineligible", *reasons, FAILED_ATTEMPT)
    return finish("eligible_for_review",
                  "retirement performance accepted; baseline_main_before_retirement, "
                  "the retirement test and review remain the caller's")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("run", help="freeze, admit, run and assess one fixed-pair protocol")
    start.add_argument("--benchmark", type=Path, required=True)
    for name in ("protocol", "baseline", "candidate", "output"):
        start.add_argument(name, type=Path)
    check = commands.add_parser("assess", help="reassess a retained output directory")
    check.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        result = run(args.benchmark, args.protocol, args.baseline, args.candidate, args.output)
    else:
        result = assess(args.output, (load(args.output / "result.json") or {}).get("execution"))
    print(json.dumps({k: result.get(k) for k in ("name", "policy", "disposition", "reasons")}))


if __name__ == "__main__":
    main()
