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
        protocol = declaration()
        protocol['timeout_ms'] = 90_001  # 90.001 s x 2 sides x 20 pairs x 2 endpoints
        with self.assertRaisesRegex(ValueError, 'admission refused'):
            fp.validate(protocol)
        protocol['timeout_ms'] = 90_000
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
        self.assertEqual(len(over['reasons']), 2)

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
