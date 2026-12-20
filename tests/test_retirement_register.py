"""The frozen P4, P5 and P6 retirement registers and their binding to authored stores; no codec is run."""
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


TILES = 'scene-u16-8500x8300-tiles-1024.j2k'
TILES_SHA256 = '5834e922cbc0156cc68c26d2010c33fa7daa7dcdbd2c56af7952984c51055b3a'
PRECINCTS = 'scene-u16-8500x8300-precincts-1024.j2k'
PRECINCTS_SHA256 = '7afd6bc3e678da01930ef174e54a4bd3d43bd5c2ac2e727d58b0e95ec3b23cdf'
SCENE_REGION_SHA256 = '8c4796acedb6969909f32f40400c647e2a6177b309d78dc8c129fdaed4e8f66b'


def image(width, height, components, precision):
    return dict(width=width, height=height, components=components, precision=precision,
                signed=False)


class FrozenP4Register(unittest.TestCase):
    def setUp(self):
        self.protocol = rr.load_frozen()

    def test_register_is_the_p4_retirement_design(self):
        protocol = self.protocol
        self.assertEqual(protocol['acceptance'], dict(
            policy=fp.RETIREMENT, pairs=20, time_upper_bound=0.05, rss_percent=110))
        self.assertEqual((protocol['timeout_ms'], protocol['max_observation_seconds']),
                         (9_000, 7200))
        # (9 s + 0.1 s) x 720 processes + 60 s = 6,612 s, inside the two-hour window.
        self.assertEqual(fp.validate(protocol), 20)
        expected = []
        for stem, stream, access, window in (
                ('mansfield-rgb16-indexed-walk-256', RGB16, 'indexed_window_walk', 256),
                ('mansfield-rgb16-source-walk-256', RGB16, 'source_window_walk', 256),
                ('mansfield-rgb16-window-sequence-256', RGB16, 'workspace_window_sequence', 256),
                ('mansfield-rgb8-decode-into-planar', RGB8, 'decode_into_planar', None),
                ('mansfield-rgb8-region-2048', RGB8, 'decode', None),
                ('mansfield-pan16-reduced-1', PAN16, 'decode', None),
                ('generated-tiles-indexed-walk-256', TILES, 'indexed_window_walk', 256),
                ('generated-tiles-source-walk-256', TILES, 'source_window_walk', 256),
                ('generated-precincts-window-sequence-256', PRECINCTS,
                 'workspace_window_sequence', 256)):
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
        for endpoint in self.protocol['endpoints'][:12]:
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

    def test_generated_endpoints_window_a_component_over_the_general_cap(self):
        layouts = {TILES: ('tiles-1024', TILES_SHA256),
                   PRECINCTS: ('precincts-1024', PRECINCTS_SHA256)}
        scene = image(8500, 8300, 1, 16)
        self.assertGreater(scene['width'] * scene['height'], 64 << 20)
        for endpoint in self.protocol['endpoints'][12:]:
            stream, reference = endpoint['input'], endpoint['reference']
            layout, digest = layouts[Path(stream['path']).name]
            self.assertEqual(stream, dict(
                path=f'{rr.GENERATED}/{Path(stream["path"]).name}', sha256=digest,
                provenance=dict(store_path=stream['path'], layout=layout,
                                recipe='emuella-generated-scene-u16-v1')))
            stem = Path(stream['path']).stem
            path = f'{rr.GENERATED}/{stem}-region-6656-6400-1844x1900.raw'
            self.assertEqual(reference, dict(path=path, sha256=SCENE_REGION_SHA256,
                                             provenance=dict(store_path=path)))
            self.assertEqual((endpoint['image'], endpoint['operation']), (scene, 'decode'))
            self.assertEqual(endpoint['output'], dict(
                colour='native', container='j2k', layout='interleaved', lossless=True,
                minimum_psnr_db=None, reduction=0, image=dict(scene, width=1844, height=1900),
                region=dict(x=6656, y=6400, width=1844, height=1900)))
        self.assertEqual(list(rr.generated(self.protocol)),
                         [f'{rr.GENERATED}/{TILES}', f'{rr.GENERATED}/{PRECINCTS}'])

    def test_the_recipe_and_documentation_match_the_register(self):
        source = (rr.ROOT / 'workers/src/generated.rs').read_text()
        self.assertIn('RECIPE: &str = "emuella-generated-scene-u16-v1"', source)
        document = (rr.ROOT / 'docs/engine-route-retirement.md').read_text()
        self.assertIn(f'`{rr.sha256_file(rr.P4)}`', document)
        for asset in rr.assets(self.protocol):
            self.assertIn(f'`{asset["sha256"]}`', document, asset['path'])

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


class FrozenP6Register(unittest.TestCase):
    def setUp(self):
        self.protocol = rr.load_frozen(rr.P6)

    def test_register_is_the_p6_ht_design(self):
        protocol = self.protocol
        self.assertEqual(protocol['acceptance'], dict(
            policy=fp.RETIREMENT, pairs=20, time_upper_bound=0.05, rss_percent=110))
        self.assertEqual((protocol['timeout_ms'], protocol['max_observation_seconds']),
                         (6_000, 7200))
        # (6 s + 0.1 s) x 1,120 processes + 60 s = 6,892 s, inside the two-hour window.
        self.assertEqual(fp.validate(protocol), 20)
        sequence = ('workspace_window_sequence', None, 0)
        region = (192, 192, 640, 640)
        expected = {
            'mansfield-pan16-lossless-l1': ('decode', None, 0),
            'mansfield-rgb8-lossless-l0': ('decode', None, 0),
            'mansfield-rgb8-lossless-l1': ('decode', None, 0),
            'mansfield-rgb16-lossless-l1': ('decode', None, 0),
            'tok-rgb8-lossless-l0': ('decode', None, 0),
            'tok-rgb8-lossless-l1': ('decode', None, 0),
            'mansfield-rgb16-lossy': ('decode', None, 0),
            'mansfield-rgb8-lossy': ('decode', None, 0),
            'mansfield-pan16-lossy': ('decode', None, 0),
            'tok-rgb8-lossy': ('decode', None, 0),
            'mansfield-pan16-lossy-window-sequence-256': sequence,
            'mansfield-pan16-lossy-region-640': ('decode', region, 0),
            'mansfield-pan16-lossy-region-640-reduced-1': ('decode', region, 1),
            'tok-pan16-lossy-window-sequence-256': sequence,
        }
        actual = {}
        for endpoint in protocol['endpoints']:
            settings, output = endpoint['settings'], endpoint['output']
            self.assertEqual(settings['coding'], 'ht')
            windowed = settings['access'] == 'workspace_window_sequence'
            self.assertEqual(settings.get('window'), 256 if windowed else None)
            crop = output['region'] and tuple(output['region'][k]
                                              for k in ('x', 'y', 'width', 'height'))
            actual[endpoint['id']] = (settings['access'], crop, output['reduction'])
            # A partial request selects component zero in planar storage, the
            # one shape that reaches R14.
            partial = windowed or crop is not None or output['reduction'] != 0
            self.assertEqual(settings.get('planar_component'), 0 if partial else None)
            if partial:
                self.assertEqual((endpoint['image']['components'],
                                  endpoint['image']['precision']), (1, 16))
            lossless = '-lossless-' in endpoint['id']
            self.assertEqual(output['lossless'], lossless)
            self.assertEqual(output['minimum_psnr_db'], None if lossless else 200)
        self.assertEqual(actual, {f'{stem}-t{threads}': request
                                  for stem, request in expected.items() for threads in (1, 8)})
        self.assertEqual(len(protocol['endpoints']), 28)

    def test_every_stream_has_one_complete_recipe_over_an_approved_source(self):
        streams = rr.ht_streams(self.protocol)
        self.assertEqual(len(streams), 11)
        for store_path, stream in streams.items():
            provenance, image = stream['asset']['provenance'], stream['image']
            self.assertRegex(provenance['source'],
                             r'^rareplanes-expanded-v1/prepared-final/'
                             r'(94_104001000B823500|105_104001002F92BB00)/')
            lossy = 'target_bpp' in provenance
            self.assertEqual('-ht-lossy-' in store_path, lossy)
            size = tuple(map(int, provenance['source_size'].split('x')))
            if 'source_crop' in provenance:
                x, y, width, height = map(int, provenance['source_crop'].split(','))
                self.assertLessEqual((x + width, y + height), size)
                self.assertLessEqual(y + height, size[1])
                size = (width, height)
            self.assertEqual((image['width'], image['height']), size)
            # The codec's encoder caps: 1 Mi pixels lossy, 16 Mi lossless.
            self.assertLessEqual(size[0] * size[1], 1 << 20 if lossy else 1 << 24)
            self.assertEqual(provenance['decomposition_levels'] == '2', lossy)
        # A lossless endpoint compares with the raw that its stream encodes.
        for endpoint in self.protocol['endpoints']:
            if endpoint['output']['lossless']:
                provenance = endpoint['input']['provenance']
                self.assertEqual(endpoint['reference']['path'],
                                 rr.ht_crop_path(provenance) or provenance['source'])
        self.assertEqual(len(rr.ht_references(self.protocol)), 7)

    def test_documentation_records_every_identity(self):
        document = (rr.ROOT / 'docs/engine-route-p6-retirement.md').read_text()
        self.assertIn(f'`{rr.sha256_file(rr.P6)}`', document)
        for asset in rr.assets(self.protocol):
            self.assertIn(f'`{asset["sha256"]}`', document, asset['path'])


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


class BindingP6(BindingP5):
    """The same binding checks for the P6 register, which refuses P4's runs."""

    REGISTER = rr.P6


# Stands in for `emuella-worker --export-reference`: writes the bytes FAKE_EXPORT
# names for the case's id and reports them as the worker does.
FAKE_WORKER = """#!/usr/bin/env python3
import hashlib, json, os, sys
from pathlib import Path
assert sys.argv[1] == '--export-reference'
# The child's notice and attribution come before any reference.
child = Path(sys.argv[3]).parent
assert (child / 'LICENSE.txt').exists() and (child / 'ATTRIBUTION.md').exists()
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


# Stands in for `emuella-worker --export-generated`: writes a stream and a
# region that name the case, or fails for the layout named by FAKE_REFUSAL.
FAKE_GENERATOR = """#!/usr/bin/env python3
import hashlib, json, os, sys
assert sys.argv[1] == '--export-generated'
case = json.load(open(sys.argv[2]))
assert case['reference'] is None and case['threads'] == 1
assert case['settings'] == {'coding': 'classic'}
layout = case['input']['provenance']['layout']
if layout == os.environ.get('FAKE_REFUSAL'):
    sys.exit('the generated stream does not decode to its scene')
summary = dict(scene_identical=True)
for key, path in zip(('stream', 'reference'), sys.argv[3:], strict=True):
    data = f'{key} {layout}'.encode()
    with open(path, 'xb') as handle:
        handle.write(data)
    summary[key] = dict(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))
print(json.dumps(summary))
"""


# Stands in for `emuella-worker --export-ht` and `--export-reference`: a stream
# is its source behind a prefix of its settings, and a reference the request's
# bytes. It requires the child's notice and attribution to be there already.
FAKE_HT_WORKER = """#!/usr/bin/env python3
import hashlib, json, os, sys
from pathlib import Path
mode, case, path = sys.argv[1], json.load(open(sys.argv[2])), Path(sys.argv[3])
assert (path.parent / 'LICENSE.txt').exists() and (path.parent / 'ATTRIBUTION.md').exists()
assert case['reference'] is None and case['threads'] == 1
source = open(case['input']['path'], 'rb').read()
assert hashlib.sha256(source).hexdigest() == case['input']['sha256']
if mode == '--export-ht':
    assert case['operation'] == 'encode'
    assert case['output']['lossless'] == ('target_bpp' not in case['settings'])
    data = json.dumps(case['settings'], sort_keys=True).encode() + source
    summary = dict(source_exact=case['output']['lossless'], routed_route='ht')
else:
    assert mode == '--export-reference' and case['operation'] == 'decode'
    data = json.dumps([case['settings'], case['output']], sort_keys=True).encode()
    summary = dict(general_path='SourceDecoder', routed_route='ht',
                   routed_identical=os.environ.get('FAKE_HT_MISMATCH') != case['id'])
with open(path, 'xb') as handle:
    handle.write(data)
print(json.dumps(dict(summary, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))))
"""


class HtDerivatives(unittest.TestCase):
    """`ht` against an authored store with the register's design over small images."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.testdata = self.root / 'artefacts'
        protocol = rr.load_frozen(rr.P6)
        self.sources = {}
        for endpoint in protocol['endpoints']:
            provenance, shape = endpoint['input']['provenance'], endpoint['image']
            source = provenance['source']
            pixel = shape['components'] * shape['precision'] // 8
            if source not in self.sources:
                content = bytes((i * 7 + len(self.sources)) % 251 for i in range(8 * 6 * pixel))
                located = self.testdata / source
                located.parent.mkdir(parents=True, exist_ok=True)
                located.write_bytes(content)
                self.sources[source] = content
            provenance['source_sha256'] = hashlib.sha256(self.sources[source]).hexdigest()
            provenance['source_size'] = '8x6'
            width, height = 8, 6
            if 'source_crop' in provenance:
                provenance['source_crop'] = '2,1,4,3'
                width, height = 4, 3
            shape.update(width=width, height=height)
            reference = endpoint['reference']
            if reference['path'] in self.sources:
                reference['sha256'] = provenance['source_sha256']
            elif endpoint['output']['lossless']:
                reference['path'] = rr.ht_crop_path(provenance)
                reference['provenance']['store_path'] = reference['path']
        notice = self.testdata / rr.NOTICE
        notice.parent.mkdir(parents=True)
        notice.write_bytes(b'notice')
        original = rr.NOTICE_SHA256
        rr.NOTICE_SHA256 = hashlib.sha256(b'notice').hexdigest()
        self.addCleanup(setattr, rr, 'NOTICE_SHA256', original)
        self.build = self.root / 'build'
        self.build.mkdir()
        worker = self.build / 'emuella-worker'
        worker.write_text(FAKE_HT_WORKER)
        worker.chmod(0o755)
        (self.build / 'build-provenance.json').write_text(json.dumps(dict(
            emuella_revision='a' * 40, emuella_tree='b' * 40, profile='release',
            features=['parallel'], source_sha256={'workers/src/bin/emuella.rs': 'c' * 64})))
        self.frozen = self.root / 'frozen.json'
        self.child = self.testdata / rr.HT
        self.protocol = protocol
        self.freeze(protocol)

    def freeze(self, protocol):
        self.frozen.write_text(json.dumps(protocol))

    def fill(self):
        """Freeze the identities that a first generation records."""
        with self.assertRaisesRegex(RuntimeError, 'differs from its frozen identity'):
            rr.ht(self.testdata, self.build, self.frozen)
        for asset in rr.assets(self.protocol):
            asset['sha256'] = rr.sha256_file(self.testdata / asset['path'])
        self.freeze(self.protocol)
        self.child.rename(self.root / 'first')

    def test_ht_fills_one_new_child_that_the_register_then_declares(self):
        self.fill()
        lineage = rr.ht(self.testdata, self.build, self.frozen)
        self.assertEqual(json.loads((self.child / 'lineage.json').read_text()), lineage)
        self.assertEqual((self.child / 'LICENSE.txt').read_bytes(), b'notice')
        self.assertEqual((len(lineage['crops']), len(lineage['streams']),
                          len(lineage['references'])), (4, 11, 7))
        files = {Path(record['store_path']).name for key in ('crops', 'streams', 'references')
                 for record in lineage[key]}
        self.assertEqual({p.name for p in self.child.iterdir()},
                         files | {'LICENSE.txt', 'ATTRIBUTION.md', 'lineage.json'})
        for record in lineage['crops']:
            whole = self.sources[record['source']['store_path']]
            pixel = record['image']['components'] * record['image']['precision'] // 8
            self.assertEqual((self.testdata / record['store_path']).read_bytes(), b''.join(
                whole[(y * 8 + 2) * pixel:(y * 8 + 6) * pixel] for y in (1, 2, 3)))
        for record in lineage['streams']:
            lossy = '-ht-lossy-' in record['store_path']
            self.assertEqual('target_bpp' in record['settings'], lossy)
            self.assertEqual('-crop-' in record['encoder_input']['store_path'],
                             '-crop-' in record['store_path'])
        rr.declare(self.testdata, self.frozen)
        for source, content in self.sources.items():
            self.assertEqual((self.testdata / source).read_bytes(), content)

    def test_a_mismatch_fails_after_recording_it(self):
        self.fill()
        name = '94_104001000B823500-RGB16-ht-lossy-9bpp-whole'
        os.environ['FAKE_HT_MISMATCH'] = name
        self.addCleanup(os.environ.pop, 'FAKE_HT_MISMATCH', None)
        with self.assertRaisesRegex(RuntimeError, f'^routed decode differs from .*{name}.raw$'):
            rr.ht(self.testdata, self.build, self.frozen)
        lineage = json.loads((self.child / 'lineage.json').read_text())
        self.assertEqual([Path(r['store_path']).stem for r in lineage['references']
                          if not r['routed_identical']], [name])

    def test_nothing_is_created_over_a_child_or_from_a_changed_store(self):
        source = self.testdata / next(iter(self.sources))
        content = source.read_bytes()
        source.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'differs from its frozen identity'):
            rr.ht(self.testdata, self.build, self.frozen)
        source.write_bytes(content)
        (self.testdata / rr.NOTICE).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'licence notice'):
            rr.ht(self.testdata, self.build, self.frozen)
        (self.testdata / rr.NOTICE).write_bytes(b'notice')
        self.assertFalse(self.child.exists())
        self.child.mkdir()
        (self.child / 'kept').write_bytes(b'kept')
        with self.assertRaises(FileExistsError):
            rr.ht(self.testdata, self.build, self.frozen)
        self.assertEqual([p.name for p in self.child.iterdir()], ['kept'])

    def test_a_derivative_has_one_recipe_and_one_request(self):
        recipe = copy.deepcopy(self.protocol)
        recipe['endpoints'][0]['input']['provenance']['decomposition_levels'] = '0'
        with self.assertRaisesRegex(ValueError, 'declare different streams'):
            rr.ht_streams(recipe)
        shared = copy.deepcopy(self.protocol)
        region = next(e for e in shared['endpoints'] if '-region-640-t1' in e['id'])
        region['output']['region']['x'] += 1
        with self.assertRaisesRegex(ValueError, 'request different outputs'):
            rr.ht_references(shared)
        for register in (rr.P4, rr.P5):
            with self.assertRaisesRegex(ValueError, 'no HT derivative'):
                rr.ht(self.testdata, self.build, register)



class GeneratedInputs(unittest.TestCase):
    """`generate` with a stand-in worker and a register frozen to its output."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.testdata = self.root / 'artefacts'
        self.testdata.mkdir()
        protocol = rr.load_frozen()
        for endpoint in protocol['endpoints'][12:]:
            layout = endpoint['input']['provenance']['layout']
            for key, asset in (('stream', endpoint['input']),
                               ('reference', endpoint['reference'])):
                asset['sha256'] = hashlib.sha256(f'{key} {layout}'.encode()).hexdigest()
        self.frozen = self.root / 'frozen.json'
        self.freeze(protocol)
        self.build = self.root / 'build'
        self.build.mkdir()
        worker = self.build / 'emuella-worker'
        worker.write_text(FAKE_GENERATOR)
        worker.chmod(0o755)
        self.provenance(emuella_tree='b' * 40)

    def freeze(self, protocol):
        self.protocol = protocol
        self.frozen.write_text(json.dumps(protocol))

    def provenance(self, emuella_tree):
        (self.build / 'build-provenance.json').write_text(json.dumps(dict(
            emuella_revision='a' * 40, emuella_tree=emuella_tree, profile='release',
            features=['parallel'], source_sha256={'workers/src/generated.rs': 'c' * 64})))

    def lineage(self):
        return json.loads((self.testdata / rr.GENERATED / 'lineage.json').read_text())

    def test_generate_fills_one_new_child_with_the_frozen_files(self):
        records = rr.generate(self.testdata, self.build, self.frozen)
        self.assertEqual([p.name for p in self.testdata.iterdir()], [rr.GENERATED])
        paths = {asset['path']: asset['sha256'] for endpoint in self.protocol['endpoints'][12:]
                 for asset in (endpoint['input'], endpoint['reference'])}
        self.assertEqual(len(paths), 4)
        for path, digest in paths.items():
            self.assertEqual(rr.sha256_file(self.testdata / path), digest)
        child = self.testdata / rr.GENERATED
        self.assertEqual({p.name for p in child.iterdir()},
                         {Path(path).name for path in paths} | {'lineage.json'})
        lineage = self.lineage()
        self.assertEqual(lineage['inputs'], records)
        self.assertEqual([r['layout'] for r in records], ['tiles-1024', 'precincts-1024'])
        self.assertTrue(all(r['scene_identical'] for r in records))
        self.assertEqual(records[0]['region'], dict(x=6656, y=6400, width=1844, height=1900))
        self.assertEqual(lineage['generator']['emuella_revision'], 'a' * 40)
        with self.assertRaises(FileExistsError):
            rr.generate(self.testdata, self.build, self.frozen)

    def test_a_file_that_is_not_the_frozen_one_fails_after_recording_it(self):
        changed = copy.deepcopy(self.protocol)
        for endpoint in changed['endpoints'][12:]:
            if endpoint['input']['provenance']['layout'] == 'precincts-1024':
                endpoint['input']['sha256'] = '0' * 64
        self.freeze(changed)
        with self.assertRaisesRegex(RuntimeError, f'^[^;]*frozen identity: .*{PRECINCTS}$'):
            rr.generate(self.testdata, self.build, self.frozen)
        self.assertEqual(len(self.lineage()['inputs']), 2)

    def test_a_refused_export_or_codec_free_build_leaves_no_lineage(self):
        self.provenance(emuella_tree=None)
        with self.assertRaisesRegex(ValueError, 'codec checkout'):
            rr.generate(self.testdata, self.build, self.frozen)
        self.assertEqual(list(self.testdata.iterdir()), [])
        self.provenance(emuella_tree='b' * 40)
        os.environ['FAKE_REFUSAL'] = 'precincts-1024'
        self.addCleanup(os.environ.pop, 'FAKE_REFUSAL', None)
        with self.assertRaisesRegex(RuntimeError, 'does not decode to its scene'):
            rr.generate(self.testdata, self.build, self.frozen)
        self.assertFalse((self.testdata / rr.GENERATED / 'lineage.json').exists())

    def test_only_a_register_with_generated_inputs_is_generated(self):
        with self.assertRaisesRegex(ValueError, 'no project-authored input'):
            rr.generate(self.testdata, self.build, rr.P5)
        changed = copy.deepcopy(self.protocol)
        changed['endpoints'][12]['output']['region']['x'] = 6400
        with self.assertRaisesRegex(ValueError, 'request different outputs'):
            rr.generated(changed)


if __name__ == '__main__':
    unittest.main()
