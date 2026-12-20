"""Authored fixed-pair declarations, retained runs and deadlines; no codec is run."""
import copy
import importlib.util
import json
import os
import signal
import subprocess
from pathlib import Path
import stat
import sys
import tempfile
import time
import unittest

SPEC = importlib.util.spec_from_file_location(
    'fixed_pair', Path(__file__).resolve().parents[1] / 'scripts/fixed_pair.py')
fp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fp)

DIGEST = 'a' * 64


def case(case_id):
    return dict(id=case_id, input=dict(path='/authored/input.j2k', sha256='0' * 64),
                image=dict(width=8, height=8, components=1, precision=8, signed=False),
                operation='decode', settings={'access': 'indexed_window_walk', 'window': 256},
                threads=1, output={})


def declaration(policy=fp.RETIREMENT, endpoints=('one', 'eight')):
    acceptance = dict(dict(pairs=20), policy=policy, **fp.POLICIES[policy])
    return dict(schema=fp.SCHEMA, name='authored', acceptance=acceptance, timeout_ms=1000,
                max_observation_seconds=7200 if policy == fp.RETIREMENT else 3600,
                endpoints=[case(e) for e in endpoints])


def batch(case_id, round_, index, digest=DIGEST, rss=1000, status='ok'):
    diagnostics = {} if digest is None else {'decode_output': {'sha256': digest}}
    return dict(case_id=case_id, round=round_, execution_index=index, status=status, detail=None,
                response=dict(samples_ns=[1], peak_rss_bytes=rss, diagnostics=diagnostics))


def incomplete(run, case_id, round_, status):
    """Mark one retained batch as the harness records a batch without a response."""
    for b in run['batches']:
        if (b['case_id'], b['round']) == (case_id, round_):
            b.update(status=status, detail=status, response=None)


def runs(design, pairs=20):
    """An AB/BA paired sequence exactly as the harness `pair` command orders it."""
    a, b, index = [], [], 0
    for r in range(pairs):
        for c in design['cases']:
            first, second = (a, b) if r % 2 == 0 else (b, a)
            first.append(batch(c['id'], r, index))
            second.append(batch(c['id'], r, index + 1))
            index += 2
    return [dict(experiment=design, pair_id='pair-1', batches=x) for x in (a, b)]


def comparison(endpoints, upper=0.01, peaks=(1000, 1000), observed=20, verdict='equivalent'):
    measurement = lambda peak: dict(peak_rss_bytes=peak, rss_observed_batches=observed)
    return dict(verdict=verdict, baseline_source_identity='codec-main',
                candidate_source_identity='codec-candidate',
                cases=[dict(case_id=e, verdict=verdict, relative_interval_99=[-0.01, upper],
                            baseline_measurements=measurement(peaks[0]),
                            candidate_measurements=measurement(peaks[1])) for e in endpoints])


class Declarations(unittest.TestCase):
    def test_retirement_design_is_fixed_by_the_policy(self):
        design = fp.experiment(declaration())
        self.assertEqual(design['protocol']['rounds'], 20)
        self.assertEqual((design['protocol']['samples_per_batch'], design['protocol']['warmup']),
                         (1, 0))
        self.assertEqual([c['id'] for c in design['cases']], ['one', 'eight'])
        for key, value in (('pairs', 21), ('time_upper_bound', 0.06), ('rss_percent', 111)):
            changed = declaration()
            changed['acceptance'][key] = value
            with self.assertRaisesRegex(ValueError, 'fixes'):
                fp.validate(changed)

    def test_declarations_reject_unregistered_or_incomplete_contracts(self):
        cases = [('acceptance', dict(policy='route-retirement-policy/v2', pairs=20)),
                 ('schema', 'emuella-fixed-pair-protocol/v0'),
                 ('endpoints', []),
                 ('endpoints', [case('same'), case('same')]),
                 ('unexpected', True),
                 ('max_observation_seconds', 7201),
                 ('timeout_ms', 0)]
        for key, value in cases:
            changed = declaration()
            changed[key] = value
            with self.assertRaises(ValueError, msg=key):
                fp.validate(changed)
        extra = declaration()
        extra['acceptance']['outliers'] = 'removed'
        with self.assertRaises(ValueError):
            fp.validate(extra)

    def test_discovery_has_its_own_window_and_pair_range(self):
        discovery = declaration(fp.DISCOVERY)
        discovery['acceptance']['pairs'] = 5
        self.assertEqual(fp.validate(discovery), 5)
        for pairs in (4, 1001, True):
            discovery['acceptance']['pairs'] = pairs
            with self.assertRaises(ValueError):
                fp.validate(discovery)
        discovery['acceptance']['pairs'] = 20
        discovery['max_observation_seconds'] = 3601
        with self.assertRaisesRegex(ValueError, 'max_observation_seconds'):
            fp.validate(discovery)

    def test_admission_bounds_the_worst_case_before_any_process(self):
        # 80 processes (2 sides x 20 pairs x 2 endpoints), each bounded by the
        # timeout plus the per-process harness margin, then the session margin:
        # (89.150 + 0.100) x 80 + 60 = 7200 s.
        self.assertEqual((fp.HARNESS_MS_PER_PROCESS, fp.HARNESS_SECONDS_PER_SESSION), (100, 60))
        protocol = declaration()
        protocol['timeout_ms'] = 89_151
        with self.assertRaisesRegex(ValueError, 'admission refused: worst case 7201 s'):
            fp.validate(protocol)
        protocol['timeout_ms'] = 89_150
        self.assertEqual(fp.validate(protocol), 20)


class Assessment(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def retain(self, protocol, pair_runs=None, compared=None):
        output = self.root / f'output-{len(list(self.root.iterdir()))}'
        output.mkdir()
        design = fp.experiment(protocol)
        fp.write_new(output / 'register.json', dict(
            schema=fp.REGISTER_SCHEMA, protocol=protocol, protocol_sha256='1' * 64,
            register_sha256=fp.sha256(fp.canonical(protocol['endpoints'])), frozen_unix_ms=1))
        fp.write_new(output / 'experiment.json', design)
        pair_runs = runs(design) if pair_runs is None else pair_runs
        compared = comparison([c['id'] for c in design['cases']]) if compared is None else compared
        for name, run in zip(('baseline', 'candidate'), pair_runs):
            (output / 'pair' / name).mkdir(parents=True)
            fp.write_new(output / 'pair' / name / 'run.json', run)
        fp.write_new(output / 'pair' / 'comparison.json', compared)
        return fp.assess(output)

    def test_identical_bounded_outputs_are_eligible_for_review(self):
        result = self.retain(declaration())
        self.assertEqual(result['disposition'], 'eligible_for_review', result['reasons'])
        self.assertEqual(result['evidence'], dict(
            frozen_register='pass', fixed_pair_design='pass',
            bit_identity={'one': 'pass', 'eight': 'pass'}))

    def test_minimal_declarations_match_the_harness_record(self):
        protocol = declaration()
        for endpoint in protocol['endpoints']:
            del endpoint['settings']
        protocol['endpoints'][0]['output'] = dict(
            colour='native', layout='interleaved', container='j2k', lossless=True, reduction=0,
            image=dict(width=8, height=8, components=1, precision=8, signed=False))
        # The harness's serde record of the same experiment, written out independently.
        recorded = copy.deepcopy(fp.experiment(declaration()))
        recorded['cases'] = copy.deepcopy(protocol['endpoints'])
        for case in recorded['cases']:
            case.update(settings={}, reference=None)
            case['input']['provenance'] = {}
            case['output'].update(region=None, minimum_psnr_db=None)
        self.assertEqual(fp.experiment(protocol), recorded)
        result = self.retain(protocol, runs(json.loads(json.dumps(recorded))))
        self.assertEqual(result['evidence']['fixed_pair_design'], 'pass')
        self.assertEqual(result['disposition'], 'eligible_for_review', result['reasons'])

    def test_rss_boundary_is_exact_and_time_bound_is_inclusive(self):
        protocol = declaration()
        at = self.retain(protocol, compared=comparison(['one', 'eight'], 0.05, (1000, 1100)))
        self.assertEqual(at['disposition'], 'eligible_for_review')
        over = self.retain(protocol, compared=comparison(['one', 'eight'], 0.0501, (1000, 1101)))
        self.assertEqual(over['disposition'], 'ineligible')
        self.assertEqual(len(over['reasons']), 3)
        self.assertEqual(over['reasons'][-1], fp.FAILED_ATTEMPT)

    def test_changed_output_is_ineligible_and_absent_digest_is_blocked(self):
        protocol = declaration()
        design = fp.experiment(protocol)
        changed = runs(design)
        changed[1]['batches'][-1]['response']['diagnostics']['decode_output']['sha256'] = 'b' * 64
        result = self.retain(protocol, changed)
        self.assertEqual(result['disposition'], 'ineligible')
        self.assertEqual(result['evidence']['bit_identity']['one'], 'pass')
        self.assertEqual(result['evidence']['bit_identity']['eight'], 'fail')
        absent = runs(design)
        absent[0]['batches'][0]['response']['diagnostics'] = {}
        result = self.retain(protocol, absent)
        self.assertEqual(result['disposition'], 'blocked')
        self.assertNotIn('one', result['evidence']['bit_identity'])

    def test_a_headline_verification_difference_is_reported_without_deciding(self):
        protocol = declaration()
        verified = runs(fp.experiment(protocol))
        for run in verified:
            for b in run['batches']:
                b['response']['diagnostics']['decode_output']['headline_verified'] = True
        self.assertEqual(self.retain(protocol, verified)['headline_verified_differences'], {})

        def candidate(record):
            changed = copy.deepcopy(verified)
            for b in changed[1]['batches']:
                if b['case_id'] == 'eight':
                    b['response']['diagnostics'] = record(
                        b['response']['diagnostics']['decode_output'])
            return self.retain(protocol, changed)

        refused = candidate(lambda output: {'decode_output': dict(
            output, headline_verified=False, headline_refusal='refused')})
        self.assertEqual(refused['headline_verified_differences'],
                         {'eight': {'baseline': [True], 'candidate': [False]}})
        # The report changes neither the receipts nor the disposition.
        self.assertEqual(refused['evidence']['bit_identity'], {'one': 'pass', 'eight': 'pass'})
        self.assertEqual(refused['disposition'], 'eligible_for_review', refused['reasons'])
        unreported = candidate(lambda output: {'decode_output': dict(sha256=output['sha256'])})
        self.assertEqual(unreported['headline_verified_differences'],
                         {'eight': {'baseline': [True], 'candidate': [None]}})
        # A side without any decode output record has no headline value to
        # compare; its missing receipt already blocks the assessment.
        absent = candidate(lambda output: {})
        self.assertEqual(absent['headline_verified_differences'], {})
        self.assertEqual(absent['disposition'], 'blocked')

    def test_candidate_incomplete_batch_is_a_failed_attempt(self):
        protocol = declaration()
        design = fp.experiment(protocol)
        pair_runs = runs(design)
        candidate = pair_runs[1]
        incomplete(candidate, 'one', 3, 'timeout')
        incomplete(candidate, 'one', 7, 'timeout')
        incomplete(candidate, 'eight', 5, 'crashed')
        incomplete(candidate, 'eight', 6, 'timeout')
        result = self.retain(protocol, pair_runs)
        self.assertEqual(result['disposition'], 'ineligible')
        self.assertEqual(result['incomplete_batches'], {
            'baseline': {}, 'candidate': {'one': {'timeout': 2},
                                          'eight': {'crashed': 1, 'timeout': 1}}})
        self.assertEqual(result['reasons'], [
            'candidate timed out: eight (1), one (2)', 'candidate failed: eight (crashed 1)',
            fp.FAILED_ATTEMPT])
        # The design itself was followed: no batch was replaced or repeated.
        self.assertEqual(result['evidence']['fixed_pair_design'], 'pass')
        # A failed side is named apart from a timed-out one, and the other
        # endpoints' receipts and timing do not rescue the attempt.
        failed_only = runs(design)
        incomplete(failed_only[1], 'eight', 0, 'failed')
        result = self.retain(protocol, failed_only)
        self.assertEqual(result['disposition'], 'ineligible')
        self.assertEqual(result['evidence']['bit_identity'], {'one': 'pass'})
        self.assertEqual(result['reasons'], [
            'candidate failed: eight (failed 1)', fp.FAILED_ATTEMPT])
        timed_out_only = runs(design)
        incomplete(timed_out_only[1], 'one', 19, 'timeout')
        self.assertEqual(self.retain(protocol, timed_out_only)['reasons'], [
            'candidate timed out: one (1)', fp.FAILED_ATTEMPT])

    def test_candidate_incomplete_batch_reports_a_differing_output_too(self):
        protocol = declaration()
        pair_runs = runs(fp.experiment(protocol))
        incomplete(pair_runs[1], 'one', 2, 'unsupported')
        pair_runs[1]['batches'][-1]['response']['diagnostics']['decode_output']['sha256'] = \
            'b' * 64
        result = self.retain(protocol, pair_runs)
        self.assertEqual(result['disposition'], 'ineligible')
        self.assertEqual(result['reasons'], [
            'candidate failed: one (unsupported 1)', 'output differs from the baseline: eight',
            fp.FAILED_ATTEMPT])

    def test_receipt_missing_beside_a_candidate_incomplete_batch_is_blocked(self):
        protocol = declaration()
        pair_runs = runs(fp.experiment(protocol))
        incomplete(pair_runs[1], 'one', 2, 'timeout')
        # An `ok` batch without a digest is missing evidence, not a failure.
        for b in pair_runs[0]['batches']:
            if b['case_id'] == 'eight':
                b['response']['diagnostics'] = {}
                break
        result = self.retain(protocol, pair_runs)
        self.assertEqual(result['disposition'], 'blocked')
        self.assertEqual(result['reasons'], ['missing bit-identity receipt: eight'])

    def test_baseline_incomplete_batch_invalidates_the_session(self):
        protocol = declaration()
        design = fp.experiment(protocol)
        invalid = 'session invalid: it counts against the session cap but not as an attempt'
        for status in ('timeout', 'failed', 'crashed'):
            with self.subTest(status=status):
                pair_runs = runs(design)
                incomplete(pair_runs[0], 'eight', 4, status)
                result = self.retain(protocol, pair_runs)
                self.assertEqual(result['disposition'], 'blocked')
                self.assertEqual(result['incomplete_batches'], {
                    'baseline': {'eight': {status: 1}}, 'candidate': {}})
                named = 'timed out: eight (1)' if status == 'timeout' \
                    else f'failed: eight ({status} 1)'
                self.assertEqual(result['reasons'], ['baseline ' + named, invalid])
        # Whatever the candidate shows, the baseline side decides first; the
        # record still keeps both sides.
        both = runs(design)
        incomplete(both[0], 'eight', 5, 'crashed')
        incomplete(both[0], 'eight', 6, 'timeout')
        incomplete(both[1], 'one', 3, 'timeout')
        result = self.retain(protocol, both)
        self.assertEqual(result['disposition'], 'blocked')
        self.assertEqual(result['incomplete_batches'], {
            'baseline': {'eight': {'crashed': 1, 'timeout': 1}},
            'candidate': {'one': {'timeout': 1}}})
        self.assertEqual(result['reasons'], [
            'baseline timed out: eight (1)', 'baseline failed: eight (crashed 1)', invalid])

    def test_incomplete_batch_record_has_the_helper_evidence_shape(self):
        """The workspace helper reads this record as `evidence["incomplete_batches"]`."""
        protocol = declaration()
        complete = self.retain(protocol)
        self.assertEqual(complete['incomplete_batches'], {'baseline': {}, 'candidate': {}})
        pair_runs = runs(fp.experiment(protocol))
        incomplete(pair_runs[0], 'one', 0, 'timeout')
        incomplete(pair_runs[1], 'one', 1, 'failed')
        incomplete(pair_runs[1], 'eight', 2, 'failed')
        incomplete(pair_runs[1], 'eight', 3, 'failed')
        record = self.retain(protocol, pair_runs)['incomplete_batches']
        self.assertEqual(record, json.loads(json.dumps(record)))
        # The helper's own conditions: exactly the two sides, register endpoints
        # only, and a nonempty status count map without `ok` and with positive counts.
        self.assertEqual(set(record), set(fp.SIDES))
        for per_endpoint in record.values():
            self.assertLessEqual(set(per_endpoint), {'one', 'eight'})
            for statuses in per_endpoint.values():
                self.assertTrue(statuses)
                self.assertNotIn('ok', statuses)
                self.assertTrue(all(isinstance(k, str) and k for k in statuses))
                self.assertTrue(all(type(n) is int and n > 0 for n in statuses.values()))
        self.assertEqual(record['candidate'], {'one': {'failed': 1}, 'eight': {'failed': 2}})

    def test_undefined_interval_counts_as_a_failed_attempt(self):
        protocol = declaration()
        compared = comparison(['one', 'eight'], verdict='inconclusive')
        compared['cases'][1]['relative_interval_99'] = None
        result = self.retain(protocol, compared=compared)
        self.assertEqual(result['disposition'], 'ineligible')
        self.assertEqual(result['reasons'], [
            'time rule not met, relative interval undefined (inconclusive): eight',
            fp.FAILED_ATTEMPT])
        # Memory is still assessed on that endpoint.
        compared['cases'][1]['candidate_measurements']['peak_rss_bytes'] = 1101
        self.assertEqual(len(self.retain(protocol, compared=compared)['reasons']), 3)
        # A defined but straddling inconclusive interval is judged on its upper bound.
        straddling = comparison(['one', 'eight'], upper=0.04, verdict='inconclusive')
        self.assertEqual(self.retain(protocol, compared=straddling)['disposition'],
                         'eligible_for_review')
        # Any other endpoint without an interval is invalid evidence, not a failure.
        absent = comparison(['one', 'eight'])
        absent['cases'][0]['relative_interval_99'] = None
        result = self.retain(protocol, compared=absent)
        self.assertEqual(result['disposition'], 'blocked')
        self.assertIn('timing evidence', result['reasons'][0])

    def test_rss_must_be_observed_in_every_fresh_process(self):
        result = self.retain(declaration(), compared=comparison(['one', 'eight'], observed=19))
        self.assertEqual(result['disposition'], 'blocked')
        self.assertIn('peak RSS not observed', result['reasons'][0])

    def test_altered_designs_are_invalid_evidence(self):
        protocol = declaration()
        design = fp.experiment(protocol)
        alterations = []
        swapped = runs(design)  # Baseline first in an odd round.
        for side in swapped:
            for b in side['batches']:
                if b['round'] == 1:
                    b['execution_index'] ^= 1
        alterations.append(swapped)
        dropped = runs(design)
        dropped[1]['batches'].pop()
        alterations.append(dropped)
        replaced = runs(design)
        replaced[0]['batches'].append(batch('one', 3, 999))
        alterations.append(replaced)
        repeated = runs(design)
        repeated[0]['batches'][0]['response']['samples_ns'] = [1, 1]
        alterations.append(repeated)
        warmed = copy.deepcopy(design)
        warmed['protocol']['warmup'] = 1
        alterations.append([dict(r, experiment=warmed) for r in runs(design)])
        for altered in alterations:
            result = self.retain(protocol, altered)
            self.assertEqual(result['disposition'], 'blocked')
            self.assertEqual(result['evidence']['fixed_pair_design'], 'fail')

    def test_shared_identity_and_partial_coverage_are_blocked(self):
        protocol = declaration()
        same = comparison(['one', 'eight'])
        same['candidate_source_identity'] = same['baseline_source_identity']
        self.assertIn('distinct', self.retain(protocol, compared=same)['reasons'][0])
        partial = comparison(['one'])
        self.assertIn('coverage', self.retain(protocol, compared=partial)['reasons'][0])
        invalid = comparison(['one', 'eight'], verdict='invalid')
        self.assertIn('invalid', self.retain(protocol, compared=invalid)['reasons'][0])

    def test_discovery_reports_receipts_without_acceptance(self):
        protocol = declaration(fp.DISCOVERY)
        result = self.retain(protocol, compared=comparison(['one', 'eight'], 0.5, (1, 900)))
        self.assertEqual(result['disposition'], 'diagnostic')
        self.assertEqual(result['evidence']['bit_identity'], {'one': 'pass', 'eight': 'pass'})


class Execution(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def harness(self, body):
        path = self.root / 'benchmark'
        path.write_text(f'#!{sys.executable}\n{body}\n')
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path

    def test_register_is_frozen_before_the_harness_starts(self):
        protocol = declaration(fp.DISCOVERY)
        (self.root / 'protocol.json').write_text(json.dumps(protocol))
        harness = self.harness(
            'import json, pathlib, sys\n'
            'out = pathlib.Path(sys.argv[5])\n'
            'frozen = json.loads((out.parent / "register.json").read_text())\n'
            'print(frozen["schema"], sys.argv[1:5] == ["pair", str(out.parent / "experiment.json"),'
            ' "base.json", "cand.json"])\n'
            'sys.exit(1)')
        result = fp.run(harness, self.root / 'protocol.json', 'base.json', 'cand.json',
                        self.root / 'out')
        self.assertEqual(result['execution']['exit_code'], 1)
        self.assertEqual(result['disposition'], 'blocked')
        self.assertIn('did not complete', result['reasons'][0])
        self.assertEqual((self.root / 'out/pair.log').read_text().split(),
                         [fp.REGISTER_SCHEMA, 'True'])
        self.assertEqual(json.loads((self.root / 'out/result.json').read_text()), result)
        with self.assertRaises(FileExistsError):
            fp.run(harness, self.root / 'protocol.json', 'base.json', 'cand.json',
                   self.root / 'out')

    def test_deadline_stops_the_whole_process_group(self):
        protocol = declaration(fp.DISCOVERY, endpoints=('one',))
        protocol['acceptance']['pairs'] = 5
        protocol['timeout_ms'] = 100
        protocol['max_observation_seconds'] = 1
        # A one-second window admits nothing with the harness margins in place.
        for name in ('HARNESS_MS_PER_PROCESS', 'HARNESS_SECONDS_PER_SESSION'):
            self.addCleanup(setattr, fp, name, getattr(fp, name))
            setattr(fp, name, 0)
        (self.root / 'protocol.json').write_text(json.dumps(protocol))
        marker = self.root / 'child.pid'
        harness = self.harness(
            'import subprocess, sys, time\n'
            # Like the harness, start the worker in its own process group.
            'child = subprocess.Popen(["sleep", "30"], process_group=0)\n'
            f'open({str(marker)!r}, "w").write(str(child.pid))\n'
            'time.sleep(30)')
        started = time.monotonic()
        result = fp.run(harness, self.root / 'protocol.json', 'b', 'c', self.root / 'out')
        self.assertLess(time.monotonic() - started, 10)
        self.assertTrue(result['execution']['deadline_expired'])
        self.assertEqual(result['disposition'], 'blocked')
        self.assertGone(int(marker.read_text()))

    def test_evidence_cap_stops_the_harness_during_the_run(self):
        protocol = declaration(fp.DISCOVERY, endpoints=('one',))
        protocol['acceptance']['pairs'] = 5
        (self.root / 'protocol.json').write_text(json.dumps(protocol))
        marker = self.root / 'child.pid'
        harness = self.harness(
            'import pathlib, subprocess, sys, time\n'
            'child = subprocess.Popen(["sleep", "30"], process_group=0)\n'
            f'open({str(marker)!r}, "w").write(str(child.pid))\n'
            'out = pathlib.Path(sys.argv[5]); out.mkdir()\n'
            '(out / "batch.json").write_bytes(b"x" * 4096)\n'
            'time.sleep(30)')
        original = fp.EVIDENCE_BYTES
        fp.EVIDENCE_BYTES = 4096
        self.addCleanup(setattr, fp, 'EVIDENCE_BYTES', original)
        started = time.monotonic()
        result = fp.run(harness, self.root / 'protocol.json', 'b', 'c', self.root / 'out')
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(result['execution']['exit_code'], None)
        self.assertTrue(result['execution']['evidence_cap_exceeded'])
        self.assertFalse(result['execution']['deadline_expired'])
        self.assertEqual(result['disposition'], 'blocked')
        self.assertIn('during the run', result['reasons'][0])
        self.assertGone(int(marker.read_text()))

    def test_harness_within_the_cap_runs_to_completion(self):
        protocol = declaration(fp.DISCOVERY, endpoints=('one',))
        protocol['acceptance']['pairs'] = 5
        (self.root / 'protocol.json').write_text(json.dumps(protocol))
        harness = self.harness('import time; time.sleep(1.5)')
        result = fp.run(harness, self.root / 'protocol.json', 'b', 'c', self.root / 'out')
        self.assertEqual(result['execution']['exit_code'], 0)
        self.assertFalse(result['execution']['evidence_cap_exceeded'])
        self.assertIn('did not complete', result['reasons'][0])

    def assertGone(self, child):
        for _ in range(50):
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            self.fail('worker process outlived the harness')

    def test_sigterm_stops_the_harness_and_its_workers(self):
        marker = self.root / 'child.pid'
        harness = self.harness(
            'import subprocess, sys, time\n'
            'child = subprocess.Popen(["sleep", "30"], process_group=0)\n'
            f'open({str(marker)!r}, "w").write(str(child.pid))\n'
            'time.sleep(30)')
        runner = subprocess.Popen([sys.executable, '-c', (
            'import importlib.util, sys\n'
            f'spec = importlib.util.spec_from_file_location("fp", {str(SPEC.origin)!r})\n'
            'fp = importlib.util.module_from_spec(spec); spec.loader.exec_module(fp)\n'
            f'fp.invoke([{str(harness)!r}], {str(self.root / "log")!r}, 60)')])
        for _ in range(100):
            if marker.exists() and marker.read_text():
                break
            time.sleep(0.05)
        runner.send_signal(signal.SIGTERM)
        self.assertEqual(runner.wait(timeout=10), 128 + signal.SIGTERM)
        self.assertGone(int(marker.read_text()))

    def interrupted_stop(self, seconds):
        """Run `invoke` with a SIGTERM sent to the runner while it stops the tree."""
        child_marker, harness_marker = self.root / 'child.pid', self.root / 'harness.pid'
        harness = self.harness(
            'import os, subprocess, sys, time\n'
            f'open({str(harness_marker)!r}, "w").write(str(os.getpid()))\n'
            'child = subprocess.Popen(["sleep", "30"], process_group=0)\n'
            f'open({str(child_marker)!r}, "w").write(str(child.pid))\n'
            'time.sleep(30)')
        runner = subprocess.Popen([sys.executable, '-c', (
            'import importlib.util, os, signal, sys\n'
            f'spec = importlib.util.spec_from_file_location("fp", {str(SPEC.origin)!r})\n'
            'fp = importlib.util.module_from_spec(spec); spec.loader.exec_module(fp)\n'
            'table = fp.process_table\n'
            'def interrupted():\n'
            '    os.kill(os.getpid(), signal.SIGTERM)\n'
            '    return table()\n'
            'fp.process_table = interrupted\n'
            f'fp.invoke([{str(harness)!r}], {str(self.root / "log")!r}, {seconds})')])
        return runner, child_marker, harness_marker

    def wait_for(self, *markers):
        for _ in range(200):
            if all(m.exists() and m.read_text() for m in markers):
                return
            time.sleep(0.05)
        self.fail('authored harness did not start')

    def test_sigterm_during_the_deadline_stop_still_kills_every_group(self):
        runner, child, harness = self.interrupted_stop(2)
        self.assertEqual(runner.wait(timeout=20), 128 + signal.SIGTERM)
        self.assertGone(int(child.read_text()))
        self.assertGone(int(harness.read_text()))

    def test_second_sigterm_during_the_stop_still_kills_every_group(self):
        runner, child, harness = self.interrupted_stop(60)
        self.wait_for(child, harness)
        runner.send_signal(signal.SIGTERM)
        self.assertEqual(runner.wait(timeout=20), 128 + signal.SIGTERM)
        self.assertGone(int(child.read_text()))
        self.assertGone(int(harness.read_text()))

    def test_admission_refusal_starts_nothing(self):
        protocol = declaration()
        protocol['timeout_ms'] = 3_600_000
        (self.root / 'protocol.json').write_text(json.dumps(protocol))
        harness = self.harness(f'open({str(self.root / "started")!r}, "w")')
        with self.assertRaisesRegex(ValueError, 'admission refused'):
            fp.run(harness, self.root / 'protocol.json', 'b', 'c', self.root / 'out')
        self.assertFalse((self.root / 'out').exists())
        self.assertFalse((self.root / 'started').exists())


if __name__ == '__main__':
    unittest.main()
