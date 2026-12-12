"""Authored stand-in stores and retained runs for the route gap probe; no codec is run."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location(
    'route_gap_probe', Path(__file__).resolve().parents[1] / 'scripts/route_gap_probe.py')
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)
fp = probe.fixed_pair


def authored_root(root):
    """Small authored bytes at every store path; the declaration only hashes them."""
    relatives = [r for stream, reference, *_ in probe.PRODUCTS.values()
                 for r in (stream, reference)]
    relatives += [partial[-1] for partial in probe.PARTIALS.values()]
    for relative in relatives:
        path = Path(root) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(relative.encode())


def batch(case_id, round_, index, digest, ns, rss, route, window=None, status='ok'):
    observations = {'headline_route': route}
    if window:
        observations['first_window_route'] = window
    return dict(case_id=case_id, round=round_, execution_index=index, status=status, detail=None,
                response=dict(samples_ns=[ns], peak_rss_bytes=rss,
                              diagnostics={'decode_output': {'sha256': digest},
                                           'observations': observations}))


class Declaration(unittest.TestCase):
    def test_register_covers_every_operation_at_one_and_eight_workers(self):
        with tempfile.TemporaryDirectory() as root:
            authored_root(root)
            protocol = probe.declaration(root, 17_000)
        ids = [e['id'] for e in protocol['endpoints']]
        self.assertEqual(len(ids), 2 * len(probe.OPERATIONS))
        self.assertEqual(len(ids), 20)
        self.assertEqual(protocol['acceptance'], {'policy': fp.DISCOVERY, 'pairs': 5})
        self.assertEqual(protocol['environment_tags']['evidence'], 'discovery')
        for stem, key, access, window, partial in probe.OPERATIONS:
            for workers in (1, 8):
                endpoint = protocol['endpoints'][ids.index(f'{stem}-t{workers}')]
                self.assertEqual(endpoint['threads'], workers)
                self.assertEqual(endpoint['settings']['access'], access)
                self.assertEqual(endpoint['settings'].get('window'), window)
                stream, reference, width, height = probe.PRODUCTS[key][:4]
                self.assertEqual(endpoint['input']['provenance'], {'store_path': stream})
                self.assertEqual(endpoint['input']['sha256'],
                                 hashlib.sha256(stream.encode()).hexdigest())
                self.assertEqual((endpoint['image']['width'], endpoint['image']['height']),
                                 (width, height))
                if partial is not None:
                    region, reduction, width, height, reference = probe.PARTIALS[partial]
                    self.assertEqual(endpoint['output'].get('region'), region)
                    self.assertEqual(endpoint['output']['reduction'], reduction)
                    self.assertEqual(endpoint['settings']['access'], 'decode')
                else:
                    self.assertEqual(endpoint['output']['reduction'], 0)
                    self.assertNotIn('region', endpoint['output'])
                self.assertEqual((endpoint['output']['image']['width'],
                                  endpoint['output']['image']['height']), (width, height))
                self.assertEqual(endpoint['reference']['provenance'], {'store_path': reference})
                self.assertEqual(endpoint['reference']['sha256'],
                                 hashlib.sha256(reference.encode()).hexdigest())
                lossless = key != 'vegas'
                self.assertEqual(endpoint['output']['lossless'], lossless)
                self.assertEqual(endpoint['output']['minimum_psnr_db'],
                                 None if lossless else probe.VEGAS_PSNR_FLOOR_DB)

    def test_inputs_stay_inside_the_approved_stores(self):
        stores = ('rareplanes-expanded-v1/', 'spacenet-psrgb16-v1/')
        relatives = [r for stream, reference, *_ in probe.PRODUCTS.values()
                     for r in (stream, reference)]
        for relative in relatives:
            self.assertTrue(relative.startswith(stores), relative)
        # Derivative references come only from the decision 17 child, never `-v1`.
        for *_request, relative in probe.PARTIALS.values():
            self.assertTrue(relative.startswith(probe.PARTIAL_REFERENCES + '/'), relative)
            self.assertTrue(probe.PARTIAL_REFERENCES.startswith('rareplanes-expanded-v1/'))
            self.assertTrue(probe.PARTIAL_REFERENCES.endswith('-v2'))
            relatives.append(relative)
        for relative in relatives:
            self.assertNotIn('Khartoum', relative)
            self.assertNotIn('..', Path(relative).parts)

    def test_admission_bounds_the_declared_worst_case(self):
        with tempfile.TemporaryDirectory() as root:
            authored_root(root)
            # 200 processes (both sides of 5 pairs of 20 endpoints) at 17.6 s plus
            # 100 ms each, and 60 s for the session, is exactly 3600 s.
            probe.declaration(root, 17_600)
            with self.assertRaisesRegex(ValueError, 'admission refused'):
                probe.declaration(root, 17_601)

    def test_a_missing_store_file_refuses_the_declaration(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(FileNotFoundError):
                probe.declaration(root, 17_000)

    def test_route_experiment_is_the_frozen_design(self):
        with tempfile.TemporaryDirectory() as root:
            authored_root(root)
            protocol = probe.declaration(root, 17_000)
        self.assertEqual(probe.routes_experiment(protocol), fp.experiment(protocol))


class Report(unittest.TestCase):
    def retained(self, root, protocol, probe_digest='b' * 64, probe_status='ok'):
        output = Path(root) / 'out'
        output.mkdir()
        (output / 'register.json').write_text(json.dumps(dict(
            schema=fp.REGISTER_SCHEMA, protocol=protocol,
            protocol_sha256='1' * 64, register_sha256='2' * 64)))
        design = fp.experiment(protocol)
        (output / 'experiment.json').write_text(json.dumps(design))
        sides = dict(baseline=[], candidate=[])
        index = 0
        for r in range(5):
            for c in design['cases']:
                order = ('baseline', 'candidate') if r % 2 == 0 else ('candidate', 'baseline')
                for name in order:
                    first = c['id'] == design['cases'][0]['id']
                    digest = probe_digest if name == 'candidate' and first else 'a' * 64
                    status = probe_status if name == 'candidate' and first else 'ok'
                    ns = (1 + r) * 1_000_000 * (2 if name == 'candidate' else 1)
                    sides[name].append(batch(c['id'], r, index, digest, ns, 2**20 * (r + 1),
                                             'owned-baseline'))
                    sides[name][-1]['status'] = status
                    index += 1
        for name, batches in sides.items():
            (output / 'pair' / name).mkdir(parents=True)
            (output / 'pair' / name / 'run.json').write_text(json.dumps(dict(
                experiment=design, pair_id='p', batches=batches,
                worker=dict(source_identity=f'emuella-j2k@{name}'))))
        (output / 'pair' / 'comparison.json').write_text(json.dumps(dict(cases=[])))
        result = fp.assess(output, dict(exit_code=0, elapsed_seconds=1.0, deadline_expired=False))
        (output / 'result.json').write_text(json.dumps(result))
        routes = {}
        for name, route, window in (('main', 'owned-baseline', 'part1-selective'),
                                    ('probe', 'general-part1', 'general-part1')):
            routes[name] = Path(root) / name
            for c in design['cases']:
                (routes[name] / c['id']).mkdir(parents=True)
                windowed = 'window' in c['settings']
                (routes[name] / c['id'] / 'run.json').write_text(json.dumps(dict(batches=[
                    batch(c['id'], 0, 0, 'a' * 64, 1, 1, route, window if windowed else None)])))
        return output, routes

    def test_rows_carry_identity_time_memory_receipt_and_route(self):
        with tempfile.TemporaryDirectory() as root:
            authored_root(root)
            protocol = probe.declaration(root, 17_000)
            output, routes = self.retained(root, protocol)
            summary, table = probe.report(output, routes['main'], routes['probe'])
        rows = table.splitlines()[2:]
        self.assertEqual(len(rows), len(protocol['endpoints']))
        self.assertEqual(summary['disposition'], 'diagnostic')
        self.assertEqual(summary['probe_source'], 'emuella-j2k@candidate')
        first = rows[0].split(' | ')
        self.assertEqual(first[0], '| mansfield-pan16-decode-t1')
        self.assertIn(probe.PRODUCTS['pan16'][0], first[1])
        self.assertEqual(first[2], '4851x2752x1 u16')
        # Medians of 1..5 ms and 2..10 ms; peaks are the largest of each side.
        self.assertEqual(first[5:9], ['3.0', '6.0', '5', '5'])
        self.assertEqual(first[9], 'fail')
        self.assertEqual(first[10:], ['owned-baseline', 'general-part1 |'])
        region = next(r for r in rows if 'region-2048-t1' in r).split(' | ')
        self.assertEqual(region[2], '2048x2048x3 u8')
        self.assertEqual(region[3], 'decode region (1401, 352)')
        reduced = next(r for r in rows if 'reduced-1-t8' in r).split(' | ')
        self.assertEqual(reduced[2], '2426x1376x1 u16')
        self.assertEqual(reduced[3], 'decode reduction 1')
        walk = next(r for r in rows if 'indexed-walk-256-t8' in r).split(' | ')
        self.assertEqual(walk[3], 'indexed_window_walk 256')
        self.assertEqual(walk[9], 'pass')
        self.assertEqual(walk[10], 'owned-baseline; window part1-selective')
        self.assertNotIn(str(root), table)

    def test_incomplete_sides_and_absent_routes_are_stated(self):
        with tempfile.TemporaryDirectory() as root:
            authored_root(root)
            protocol = probe.declaration(root, 17_000)
            output, routes = self.retained(root, protocol, probe_status='failed')
            (routes['probe'] / protocol['endpoints'][1]['id'] / 'run.json').unlink()
            _summary, table = probe.report(output, routes['main'], routes['probe'])
        first, second = (r.split(' | ') for r in table.splitlines()[2:4])
        self.assertEqual(first[6], '-')
        self.assertEqual(first[9], 'no receipt')
        self.assertEqual(second[11], 'not observed |')


if __name__ == '__main__':
    unittest.main()
