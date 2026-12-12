"""The frozen P4 and P5 retirement registers and their binding to authored stores; no codec is run."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import os
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location(
    'retirement_register', Path(__file__).resolve().parents[1] / 'scripts/retirement_register.py')
rr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rr)
fp = rr.fixed_pair

RGB16 = '94_104001000B823500-RGB16-style0.j2k'
RGB8 = '94_104001000B823500-RGB8-style0.j2k'
REGION = '94_104001000B823500-RGB8-style0-region-1401-352-2048x2048.raw'
PAN16 = '94_104001000B823500-PAN16-style0.j2k'
REDUCED = '94_104001000B823500-PAN16-style0-reduced-1.raw'
REGION_SHA256 = '11bf4ee7f15f6d9a50628a9116b980c449d0b5b1d39b1bc1c2a4865b14be76bb'
REDUCED_SHA256 = '7fa80c5f28bb494100f1bf1c5f9c39a18a087d9f5731254c9233dbed853fd92f'


class FrozenP4Register(unittest.TestCase):
    def setUp(self):
        self.protocol = rr.load_frozen()

    def test_register_is_the_p4_retirement_design(self):
        protocol = self.protocol
        self.assertEqual(protocol['acceptance'], dict(
            policy=fp.RETIREMENT, pairs=20, time_upper_bound=0.05, rss_percent=110))
        self.assertEqual((protocol['timeout_ms'], protocol['max_observation_seconds']),
                         (14_000, 7200))
        # (14 s + 0.1 s) x 480 processes + 60 s = 6,828 s, inside the two-hour window.
        self.assertEqual(fp.validate(protocol), 20)
        expected = []
        for stem, stream, access, window in (
                ('mansfield-rgb16-indexed-walk-256', RGB16, 'indexed_window_walk', 256),
                ('mansfield-rgb16-source-walk-256', RGB16, 'source_window_walk', 256),
                ('mansfield-rgb16-window-sequence-256', RGB16, 'workspace_window_sequence', 256),
                ('mansfield-rgb8-decode-into-planar', RGB8, 'decode_into_planar', None),
                ('mansfield-rgb8-region-2048', RGB8, 'decode', None),
                ('mansfield-pan16-reduced-1', PAN16, 'decode', None)):
            for threads in (1, 8):
                expected.append((f'{stem}-t{threads}', stream, access, window, threads))
        self.assertEqual([(e['id'], Path(e['input']['path']).name, e['settings']['access'],
                           e['settings'].get('window'), e['threads'])
                          for e in protocol['endpoints']], expected)

    def test_endpoints_read_the_approved_store_and_its_derivative_child(self):
        identities = {
            RGB16: 'ae846b763aa7a6016772ab2fce5711cb68f739568bec89529bb604bdce2449cc',
            RGB8: '7597ea19ecbae88a95afb53941291c3bd601c8340e8e5117cf6943905724fbbc',
            PAN16: 'edc93d3ed08b4c3e8ee5a619079d3995f6416dc65874ecf767b14761390ee713',
            'RGB16.raw': '11b98f162a80c8d45a50f2ca3f1bc4e8b6d763aa4cc4af6401f340244b074573',
            'RGB8.raw': '4b3b0f7baf1b13d65fff072ad1f52c7861388463a9b349918b3324d494660fd1',
            REGION: REGION_SHA256,
            REDUCED: REDUCED_SHA256}
        rgb8 = dict(components=3, height=2752, precision=8, signed=False, width=4851)
        partials = {
            'mansfield-rgb8-region-2048': (REGION, dict(x=1401, y=352, width=2048, height=2048),
                                           0, dict(rgb8, width=2048, height=2048)),
            'mansfield-pan16-reduced-1': (REDUCED, None, 1, dict(
                rgb8, components=1, precision=16, width=2426, height=1376))}
        for endpoint in self.protocol['endpoints']:
            output = endpoint['output']
            self.assertTrue(output['lossless'])
            self.assertEqual(endpoint['settings']['coding'], 'classic')
            for asset in (endpoint['input'], endpoint['reference']):
                self.assertTrue(asset['path'].startswith('rareplanes-expanded-v1/'))
                self.assertEqual(asset['sha256'], identities[Path(asset['path']).name])
            partial = partials.get(endpoint['id'].rsplit('-t', 1)[0])
            if partial is None:
                self.assertIsNone(output.get('region'), endpoint['id'])
                self.assertEqual(output['reduction'], 0, endpoint['id'])
                self.assertFalse(endpoint['reference']['path'].startswith(rr.DERIVED))
                continue
            name, region, reduction, image = partial
            self.assertEqual((output.get('region'), output['reduction'], output['image']),
                             (region, reduction, image), endpoint['id'])
            self.assertEqual(endpoint['reference']['path'], f'{rr.DERIVED}/{name}')
        self.assertEqual(list(rr.derived(self.protocol)),
                         [f'{rr.DERIVED}/{REGION}', f'{rr.DERIVED}/{REDUCED}'])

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


DEVELOPMENT = 'rareplanes-expanded-v1/real-scene-viewing-classic-development-v1/streams/'
REGRESSION = 'rareplanes-expanded-v1/real-scene-viewing-classic-regression-v1/streams/'
FINAL = 'rareplanes-expanded-v1/prepared-final/'
MANSFIELD, TOK = '94_104001000B823500', '105_104001002F92BB00'
P5_IDENTITIES = {
    f'{DEVELOPMENT}{MANSFIELD}-MS16-style0.j2k':
        '19b8b3e545fe2dd9d7789c5ae2dbc6893111ac5c9aab7e2dea70c8f88713f319',
    f'{DEVELOPMENT}{MANSFIELD}-PAN16-style0.j2k':
        'edc93d3ed08b4c3e8ee5a619079d3995f6416dc65874ecf767b14761390ee713',
    f'{DEVELOPMENT}{MANSFIELD}-PAN16-style1.j2k':
        '2b757758be6b4be2f29dd1af5b10a5d44e6894bc4ef296f23fbbad2e94a276c7',
    f'{DEVELOPMENT}{MANSFIELD}-RGB16-style0.j2k':
        'ae846b763aa7a6016772ab2fce5711cb68f739568bec89529bb604bdce2449cc',
    f'{DEVELOPMENT}{MANSFIELD}-RGB16-style1.j2k':
        '9e444c320a97937863a45d4fad62b691e9df6c769a51c484bfb2c0f4afcd74d0',
    f'{DEVELOPMENT}{MANSFIELD}-RGB8-style0.j2k':
        '7597ea19ecbae88a95afb53941291c3bd601c8340e8e5117cf6943905724fbbc',
    f'{DEVELOPMENT}{MANSFIELD}-RGB8-style1.j2k':
        'b6f438af686ac459e0e22cfe250b5915310549d37be02ad709abde14cc16fd76',
    f'{REGRESSION}{TOK}-RGB8-style0.j2k':
        'a8a451ea5546191ae6d9f93d01f8f77b6a805a7bcf751aae5ce4a0d7fd53f3b1',
    f'{REGRESSION}{TOK}-RGB8-style1.j2k':
        'f51c171520d37b34df93791a18ae9d6e89916ee9a8477b414be98e25723bd052',
    f'{FINAL}{MANSFIELD}/MS16.raw':
        'aa82d48ac75adc0424759a8522f94ae93a58559917a66ea0d2d63bb93d5aa687',
    f'{FINAL}{MANSFIELD}/PAN16.raw':
        '6d2a3d930510b887641bff4c7aec491181828e5eabe950447088cb481f13e90c',
    f'{FINAL}{MANSFIELD}/RGB16.raw':
        '11b98f162a80c8d45a50f2ca3f1bc4e8b6d763aa4cc4af6401f340244b074573',
    f'{FINAL}{MANSFIELD}/RGB8.raw':
        '4b3b0f7baf1b13d65fff072ad1f52c7861388463a9b349918b3324d494660fd1',
    f'{FINAL}{TOK}/RGB8.raw':
        'b9e235b021ae5780242804fa52df39522dda9560836f31407a178bf5145b248c',
    f'{rr.DERIVED}/{REGION}': REGION_SHA256}


def image(width, height, components, precision):
    return dict(width=width, height=height, components=components, precision=precision,
                signed=False)


class FrozenP5Register(unittest.TestCase):
    def setUp(self):
        self.protocol = rr.load_frozen(rr.P5)

    def test_register_is_the_p5_r11_design(self):
        protocol = self.protocol
        self.assertEqual(protocol['acceptance'], dict(
            policy=fp.RETIREMENT, pairs=20, time_upper_bound=0.05, rss_percent=110))
        self.assertEqual((protocol['timeout_ms'], protocol['max_observation_seconds']),
                         (7000, 7200))
        self.assertEqual(protocol['environment_tags']['routes'], 'R11')
        # (7 s + 0.1 s) x 880 processes + 60 s = 6,308 s, inside the two-hour window.
        self.assertEqual(fp.validate(protocol), 20)
        expected = []
        # The workers' native eight-band admission refuses MS16 style 1.
        for product in ('PAN16', 'RGB8', 'RGB16', 'MS16'):
            for style in (0,) if product == 'MS16' else (0, 1):
                expected.append((f'mansfield-{product.lower()}-style{style}',
                                 f'{DEVELOPMENT}{MANSFIELD}-{product}-style{style}.j2k',
                                 f'{FINAL}{MANSFIELD}/{product}.raw', {}))
        for style in (0, 1):
            expected.append((f'tok-rgb8-style{style}', f'{REGRESSION}{TOK}-RGB8-style{style}.j2k',
                             f'{FINAL}{TOK}/RGB8.raw', {}))
        expected.append(('mansfield-rgb8-region-2048', f'{DEVELOPMENT}{RGB8}',
                         f'{rr.DERIVED}/{REGION}', {}))
        expected.append(('mansfield-pan16-layers-1', f'{DEVELOPMENT}{PAN16}',
                         f'{FINAL}{MANSFIELD}/PAN16.raw', dict(max_quality_layers=1)))
        self.assertEqual(
            [(e['id'], e['input']['path'], e['reference']['path'], e['settings'], e['threads'])
             for e in protocol['endpoints']],
            [(f'{stem}-t{threads}', stream, reference,
              dict(access='decode', coding='classic', **settings), threads)
             for stem, stream, reference, settings in expected for threads in (1, 8)])

    def test_endpoints_read_the_approved_stores_and_p4s_region_reference(self):
        products = dict(MS16=image(1213, 688, 8, 16), PAN16=image(4851, 2752, 1, 16),
                        RGB16=image(1213, 688, 3, 16), RGB8=image(4851, 2752, 3, 8))
        for endpoint in self.protocol['endpoints']:
            output = endpoint['output']
            self.assertEqual((endpoint['operation'], output['lossless'], output['layout'],
                              output['reduction']), ('decode', True, 'interleaved', 0))
            for asset in (endpoint['input'], endpoint['reference']):
                self.assertEqual(asset['sha256'], P5_IDENTITIES[asset['path']], asset['path'])
            name = Path(endpoint['input']['path']).name
            declared = image(10651, 1581, 3, 8) if name.startswith(TOK) \
                else products[name.split('-')[1]]
            self.assertEqual(endpoint['image'], declared, endpoint['id'])
            if endpoint['id'].startswith('mansfield-rgb8-region-2048-'):
                self.assertEqual((output['region'], output['image']), (
                    dict(x=1401, y=352, width=2048, height=2048),
                    dict(declared, width=2048, height=2048)))
            else:
                self.assertIsNone(output.get('region'), endpoint['id'])
                self.assertEqual(output['image'], declared, endpoint['id'])
        self.assertEqual({asset['path'] for asset in rr.assets(self.protocol)},
                         set(P5_IDENTITIES))

    def test_the_region_reference_answers_p4s_identical_request(self):
        # P5 creates no derivative data: its one partial reference is P4's,
        # generated for exactly the same request.
        p4, p5 = rr.derived(rr.load_frozen()), rr.derived(self.protocol)
        self.assertEqual(list(p5), [f'{rr.DERIVED}/{REGION}'])
        self.assertEqual(p5[f'{rr.DERIVED}/{REGION}'], p4[f'{rr.DERIVED}/{REGION}'])

    def test_documentation_records_the_committed_sha256(self):
        digest = rr.sha256_file(rr.P5)
        document = (rr.ROOT / 'docs/engine-route-p5-retirement.md').read_text()
        self.assertIn(f'`{digest}`', document)


class Binding(unittest.TestCase):
    """`declare` and `verify` against an authored store tree."""

    REGISTER = rr.P4

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.testdata = self.root / 'artefacts'
        protocol = rr.load_frozen(self.REGISTER)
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
        changes = [('timeout_ms', 13_000), ('name', 'other')]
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



class BindingP5(Binding):
    """The same binding checks for the P5 register, which refuses P4's runs."""

    REGISTER = rr.P5

    def test_verify_refuses_the_other_register(self):
        p4 = Binding('test_verify_accepts_only_the_frozen_register')
        p4.setUp()
        self.addCleanup(p4.doCleanups)
        retained = p4.retained(rr.declare(p4.testdata, p4.frozen))
        with self.assertRaisesRegex(ValueError, 'did not freeze'):
            rr.verify(retained, self.frozen)

# Stands in for `emuella-worker --export-reference`: writes the bytes FAKE_EXPORT
# names for the case's id and reports them as the worker does.
FAKE_WORKER = """#!/usr/bin/env python3
import hashlib, json, os, sys
assert sys.argv[1] == '--export-reference'
case = json.load(open(sys.argv[2]))
assert case['reference'] is None and case['threads'] == 1
assert open(case['input']['path'], 'rb').read()
plan = json.loads(os.environ['FAKE_EXPORT'])[case['id']]
data = bytes.fromhex(plan['hex'])
with open(sys.argv[3], 'xb') as handle:
    handle.write(data)
print(json.dumps(dict(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data),
                      general_path='SourceDecoder', routed_route='part1-selective',
                      routed_identical=plan.get('routed_identical', True))))
"""


class DerivedReferences(unittest.TestCase):
    """`references` against an authored store with the register's design at 8x6."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.testdata = self.root / 'artefacts'
        protocol = rr.load_frozen()
        small = dict(components=3, height=6, precision=8, signed=False, width=8)
        self.whole = bytes(range(144))
        for endpoint in protocol['endpoints']:
            if Path(endpoint['input']['path']).name == PAN16:
                endpoint['image'] = dict(small, components=1, precision=16)
                endpoint['output']['image'] = dict(small, components=1, precision=16,
                                                   width=4, height=3)
            if Path(endpoint['input']['path']).name != RGB8:
                continue
            endpoint['image'] = dict(small)
            output = endpoint['output']
            if output.get('region'):
                output['region'] = dict(x=2, y=1, width=4, height=3)
                output['image'] = dict(small, width=4, height=3)
            else:
                output['image'] = dict(small)
        for asset in rr.assets(protocol):
            if asset['path'].startswith(rr.DERIVED):
                continue
            located = self.testdata / asset['path']
            located.parent.mkdir(parents=True, exist_ok=True)
            content = self.whole if located.name == 'RGB8.raw' else asset['path'].encode()
            located.write_bytes(content)
            asset['sha256'] = hashlib.sha256(content).hexdigest()
        notice = self.testdata / rr.NOTICE
        notice.parent.mkdir(parents=True)
        notice.write_bytes(b'notice')
        self.patch(rr, 'NOTICE_SHA256', hashlib.sha256(b'notice').hexdigest())
        self.frozen = self.root / 'frozen.json'
        self.frozen.write_text(json.dumps(protocol))
        self.build = self.root / 'build'
        self.build.mkdir()
        worker = self.build / 'emuella-worker'
        worker.write_text(FAKE_WORKER)
        worker.chmod(0o755)
        (self.build / 'build-provenance.json').write_text(json.dumps(dict(
            emuella_revision='a' * 40, emuella_tree='b' * 40, profile='release',
            features=['parallel'], source_sha256={'workers/src/bin/emuella.rs': 'c' * 64})))
        self.crop = b''.join(self.whole[(y * 8 + 2) * 3:(y * 8 + 6) * 3] for y in (1, 2, 3))
        self.export(region=dict(hex=self.crop.hex()), reduced=dict(hex='ab' * 24))

    def patch(self, module, name, value):
        original = getattr(module, name)
        setattr(module, name, value)
        self.addCleanup(setattr, module, name, original)

    def export(self, region, reduced):
        plan = {Path(REGION).stem: region, Path(REDUCED).stem: reduced}
        os.environ['FAKE_EXPORT'] = json.dumps(plan)
        self.addCleanup(os.environ.pop, 'FAKE_EXPORT', None)

    def lineage(self):
        return json.loads((self.testdata / rr.DERIVED / 'lineage.json').read_text())

    def test_references_fill_one_new_child_with_their_lineage(self):
        records = rr.references(self.testdata, self.build, self.frozen)
        child = self.testdata / rr.DERIVED
        self.assertEqual(sorted(p.name for p in child.iterdir()),
                         sorted(['ATTRIBUTION.md', 'LICENSE.txt', 'lineage.json',
                                 REGION, REDUCED]))
        self.assertEqual((child / REGION).read_bytes(), self.crop)
        self.assertEqual((child / 'LICENSE.txt').read_bytes(), b'notice')
        lineage = self.lineage()
        self.assertEqual(lineage['references'], records)
        self.assertEqual(lineage['generator']['emuella_revision'], 'a' * 40)
        self.assertEqual(lineage['generator']['worker_sha256'],
                         hashlib.sha256(FAKE_WORKER.encode()).hexdigest())
        region, reduced = records
        self.assertEqual((region['store_path'], region['region'], region['reduction']),
                         (f'{rr.DERIVED}/{REGION}', dict(x=2, y=1, width=4, height=3), 0))
        self.assertEqual(region['source_crop']['identical'], True)
        self.assertEqual(region['sha256'], hashlib.sha256(self.crop).hexdigest())
        self.assertEqual((reduced['reduction'], reduced['source_crop']), (1, None))
        self.assertTrue(all(r['routed_identical'] for r in records))
        # Every store file outside the new child is unchanged.
        self.assertEqual((self.testdata / 'rareplanes-expanded-v1/prepared-final'
                          '/94_104001000B823500/RGB8.raw').read_bytes(), self.whole)

    def test_an_existing_child_is_never_reused(self):
        child = self.testdata / rr.DERIVED
        child.mkdir(parents=True)
        (child / 'kept').write_bytes(b'kept')
        with self.assertRaises(FileExistsError):
            rr.references(self.testdata, self.build, self.frozen)
        self.assertEqual([p.name for p in child.iterdir()], ['kept'])

    def test_a_changed_notice_or_codec_free_build_creates_nothing(self):
        (self.testdata / rr.NOTICE).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'licence notice'):
            rr.references(self.testdata, self.build, self.frozen)
        (self.testdata / rr.NOTICE).write_bytes(b'notice')
        provenance = json.loads((self.build / 'build-provenance.json').read_text())
        (self.build / 'build-provenance.json').write_text(
            json.dumps(dict(provenance, emuella_tree=None)))
        with self.assertRaisesRegex(ValueError, 'codec checkout'):
            rr.references(self.testdata, self.build, self.frozen)
        self.assertFalse((self.testdata / rr.DERIVED).exists())

    def test_a_routed_or_source_mismatch_fails_after_recording_it(self):
        self.export(region=dict(hex=('00' * 36)), reduced=dict(hex='ab' * 24,
                                                               routed_identical=False))
        with self.assertRaisesRegex(RuntimeError, f'whole-image crop differs from .*{REGION}; '
                                    f'routed decode_partial differs from .*{REDUCED}'):
            rr.references(self.testdata, self.build, self.frozen)
        region, reduced = self.lineage()['references']
        self.assertFalse(region['source_crop']['identical'])
        self.assertFalse(reduced['routed_identical'])

    def test_a_derivative_reference_answers_one_partial_request(self):
        protocol = json.loads(self.frozen.read_text())
        shared = copy.deepcopy(protocol)
        region = next(e for e in shared['endpoints'] if e['id'].startswith('mansfield-rgb8-region'))
        region['output']['region']['x'] = 3
        with self.assertRaisesRegex(ValueError, 'request different outputs'):
            rr.derived(shared)
        whole = copy.deepcopy(protocol)
        planar = next(e for e in whole['endpoints'] if e['settings']['access'] == 'decode_into_planar')
        planar['reference'] = copy.deepcopy(region['reference'])
        with self.assertRaisesRegex(ValueError, 'whole-image endpoint'):
            rr.derived(whole)


if __name__ == '__main__':
    unittest.main()
