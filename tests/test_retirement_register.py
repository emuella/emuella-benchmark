"""The frozen P4 retirement register and its binding to authored stores; no codec is run."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location(
    'retirement_register', Path(__file__).resolve().parents[1] / 'scripts/retirement_register.py')
rr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rr)
fp = rr.fixed_pair

RGB16 = '94_104001000B823500-RGB16-style0.j2k'
RGB8 = '94_104001000B823500-RGB8-style0.j2k'


class FrozenP4Register(unittest.TestCase):
    def setUp(self):
        self.protocol = rr.load_frozen()

    def test_register_is_the_p4_retirement_design(self):
        protocol = self.protocol
        self.assertEqual(protocol['acceptance'], dict(
            policy=fp.RETIREMENT, pairs=20, time_upper_bound=0.05, rss_percent=110))
        self.assertEqual((protocol['timeout_ms'], protocol['max_observation_seconds']),
                         (20_000, 7200))
        # (20 s + 0.1 s) x 320 processes + 60 s, inside the two-hour window.
        self.assertEqual(fp.validate(protocol), 20)
        expected = []
        for stem, stream, access, window in (
                ('mansfield-rgb16-indexed-walk-256', RGB16, 'indexed_window_walk', 256),
                ('mansfield-rgb16-source-walk-256', RGB16, 'source_window_walk', 256),
                ('mansfield-rgb16-window-sequence-256', RGB16, 'workspace_window_sequence', 256),
                ('mansfield-rgb8-decode-into-planar', RGB8, 'decode_into_planar', None)):
            for threads in (1, 8):
                expected.append((f'{stem}-t{threads}', stream, access, window, threads))
        self.assertEqual([(e['id'], Path(e['input']['path']).name, e['settings']['access'],
                           e['settings'].get('window'), e['threads'])
                          for e in protocol['endpoints']], expected)

    def test_endpoints_are_whole_image_lossless_reads_of_the_approved_store(self):
        identities = {
            RGB16: 'ae846b763aa7a6016772ab2fce5711cb68f739568bec89529bb604bdce2449cc',
            RGB8: '7597ea19ecbae88a95afb53941291c3bd601c8340e8e5117cf6943905724fbbc',
            'RGB16.raw': '11b98f162a80c8d45a50f2ca3f1bc4e8b6d763aa4cc4af6401f340244b074573',
            'RGB8.raw': '4b3b0f7baf1b13d65fff072ad1f52c7861388463a9b349918b3324d494660fd1'}
        for endpoint in self.protocol['endpoints']:
            # Region and reduced partials wait on derivative references (Q3).
            self.assertIsNone(endpoint['output'].get('region'), endpoint['id'])
            self.assertEqual(endpoint['output']['reduction'], 0, endpoint['id'])
            self.assertTrue(endpoint['output']['lossless'])
            self.assertEqual(endpoint['settings']['coding'], 'classic')
            for asset in (endpoint['input'], endpoint['reference']):
                self.assertTrue(asset['path'].startswith('rareplanes-expanded-v1/'))
                self.assertEqual(asset['sha256'], identities[Path(asset['path']).name])

    def test_committed_register_refuses_machine_paths(self):
        for path in ('/data/rareplanes-expanded-v1/x.j2k', '../x.j2k', 'elsewhere.j2k'):
            changed = copy.deepcopy(self.protocol)
            changed['endpoints'][0]['input']['path'] = path
            if path != 'elsewhere.j2k':
                changed['endpoints'][0]['input']['provenance']['store_path'] = path
            with tempfile.TemporaryDirectory() as root:
                frozen = Path(root) / 'register.json'
                frozen.write_text(json.dumps(changed))
                with self.assertRaisesRegex(ValueError, 'store path', msg=path):
                    rr.load_frozen(frozen)


class Binding(unittest.TestCase):
    """`declare` and `verify` against an authored store tree."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.testdata = self.root / 'artefacts'
        protocol = rr.load_frozen()
        for asset in rr.assets(protocol):
            located = self.testdata / asset['path']
            located.parent.mkdir(parents=True, exist_ok=True)
            content = asset['path'].encode()
            located.write_bytes(content)
            asset['sha256'] = hashlib.sha256(content).hexdigest()
        self.frozen = self.root / 'frozen.json'
        self.frozen.write_text(json.dumps(protocol))
        self.protocol = protocol

    def test_declare_binds_every_asset_after_checking_its_identity(self):
        bound = rr.declare(self.testdata, self.frozen)
        for asset in rr.assets(bound):
            self.assertEqual(Path(asset['path']),
                             self.testdata / asset['provenance']['store_path'])
        self.assertEqual(rr.unbound(bound), self.protocol)
        (self.testdata / self.protocol['endpoints'][-1]['reference']['path']).write_bytes(b'x')
        with self.assertRaisesRegex(ValueError, 'differs from its frozen identity'):
            rr.declare(self.testdata, self.frozen)

    def retained(self, protocol):
        output = self.root / f'out-{len(list(self.root.iterdir()))}'
        output.mkdir()
        fp.write_new(output / 'register.json', dict(
            schema=fp.REGISTER_SCHEMA, protocol=protocol, protocol_sha256='1' * 64,
            register_sha256=fp.sha256(fp.canonical(protocol['endpoints'])), frozen_unix_ms=1))
        return output

    def test_verify_accepts_only_the_frozen_register(self):
        bound = rr.declare(self.testdata, self.frozen)
        self.assertEqual(rr.verify(self.retained(bound), self.frozen)['protocol'], bound)
        changes = [('timeout_ms', 19_000), ('name', 'other')]
        for key, value in changes:
            changed = copy.deepcopy(bound)
            changed[key] = value
            with self.assertRaisesRegex(ValueError, 'did not freeze', msg=key):
                rr.verify(self.retained(changed), self.frozen)
        dropped = copy.deepcopy(bound)
        dropped['endpoints'].pop()
        with self.assertRaisesRegex(ValueError, 'did not freeze'):
            rr.verify(self.retained(dropped), self.frozen)
        window = copy.deepcopy(bound)
        window['endpoints'][0]['settings']['window'] = 512
        with self.assertRaisesRegex(ValueError, 'did not freeze'):
            rr.verify(self.retained(window), self.frozen)


if __name__ == '__main__':
    unittest.main()
