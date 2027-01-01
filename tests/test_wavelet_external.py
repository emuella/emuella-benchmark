"""Dependency checks and opt-in, small black-box decoder journeys."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch


probe = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/wavelet/external.py'))


class BuildTests(unittest.TestCase):
    def test_unexpected_library_rejected_even_with_same_name(self):
        with tempfile.TemporaryDirectory() as directory:
            actual = Path(directory) / 'libopenjp2.so'
            expected = Path(directory) / 'other' / actual.name
            expected.parent.mkdir()
            expected.write_bytes(b'expected')
            actual.write_bytes(b'other')
            with patch.dict(probe['WORKERS'], libraries=lambda _: [actual]):
                with self.assertRaises(ValueError):
                    probe['libraries']('worker', [expected])
                self.assertEqual(probe['libraries']('worker', [actual]),
                                 {str(actual): probe['sha'](actual)})


@unittest.skipUnless(os.getenv('EMUELLA_WAVELET_EXTERNAL_TEST'), 'opt-in installed codecs')
class ExternalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.root = Path(directory.name)
        probe['build'](cls.root / 'build', tiny_test=True)
        cls.worker = cls.root / 'build/external-test'

    def invoke(self, name, operation, stream, expected, *, mode='verify', threads=1,
               success=True, engine=None):
        if not engine:
            engine = 'openjph' if name in ('H', 'V', 'L') else 'openjpeg'
        result = subprocess.run([self.worker, engine, name, operation, str(threads), stream,
                                 mode, expected], capture_output=True, text=True)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report['output_bytes'], expected.stat().st_size)
            self.assertGreater(report['operation_ns'], 0)
            self.assertGreater(report['rss_bytes'], 0)
        else:
            self.assertGreater(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, '')

    def test_planar_rct_and_regions(self):
        planes = [bytes((i + i // 256 * 7 + c * 73) % 256 for i in range(256 ** 2))
                  for c in range(3)]
        image = self.root / 'rgb.ppm'
        image.write_bytes(b'P6\n256 256\n255\n' + b''.join(map(bytes, zip(*planes))))
        stream = self.root / 'rgb.j2k'
        encode('opj_compress', '-i', image, '-o', stream, '-mct', '1', '-t', '128,128')
        expected = self.root / 'rgb.raw'
        expected.write_bytes(b''.join(planes))
        self.invoke('R', 'whole', stream, expected)
        expected.write_bytes(b''.join(p[y * 256 + 96:y * 256 + 160] for p in planes for y in range(96, 160)))
        self.invoke('R', 'centre', stream, expected)
        self.invoke('R', 'whole', stream, expected, success=False)
        self.invoke('R', 'whole', stream, expected, mode='export', success=False)

    def test_classic_areas_and_tlm(self):
        grey = bytes((i + i // 256 * 7) % 256 for i in range(256 ** 2))
        image = self.root / 'grey.pgm'
        image.write_bytes(b'P5\n256 256\n255\n' + grey)
        tiled = self.root / 'tiled.j2k'
        encode('opj_compress', '-i', image, '-o', tiled, '-GuardBits', '3', '-t', '64,64')
        full = self.root / 'full'
        full.write_bytes(grey)
        self.invoke('A', 'whole', tiled, full)
        single = self.root / 'single.j2k'
        encode('opj_compress', '-i', image, '-o', single, '-GuardBits', '3')
        self.invoke('A', 'whole', single, full, success=False)
        divided = self.root / 'divided.j2k'
        encode('opj_compress', '-i', image, '-o', divided, '-GuardBits', '3',
               '-t', '64,64', '-n', '4', '-TP', 'R')
        self.invoke('A', 'whole', divided, full, success=False)
        with patch.dict(os.environ, OPJ_NUM_THREADS='8'):
            self.invoke('A', 'whole', tiled, full, success=False)
        crop = self.root / 'crop'
        crop.write_bytes(b''.join(grey[y * 256 + 96:y * 256 + 160] for y in range(96, 160)))
        self.invoke('A', 'centre', tiled, crop)
        corner = self.root / 'corner'
        corner.write_bytes(b''.join(grey[y * 256:y * 256 + 128] for y in range(128)))
        for name, flags in [('M', ['-TLM']), ('N', [])]:
            stream = self.root / f'{name}.j2k'
            encode('opj_compress', '-i', image, '-o', stream, '-t', '128,128',
                   '-n', '4', '-TP', 'R', *flags)
            self.invoke(name, 'once', stream, corner)
            self.invoke('M' if name == 'N' else 'N', 'once', stream, corner, success=False)
            self.invoke(name, 'once', stream, corner, threads=8, success=False)
            self.invoke(name, 'whole', stream, corner, engine='openjph', success=False)
            self.invoke(name, 'reduced', stream, corner, success=False)
            stream.write_bytes(stream.read_bytes()[:-2])
            self.invoke(name, 'once', stream, corner, success=False)

    def test_unsigned_little_endian(self):
        pixels = b''.join(((i * 59) % 4096).to_bytes(2, 'little') for i in range(256 ** 2))
        raw = self.root / 'twelve.rawl'
        raw.write_bytes(pixels)
        stream = self.root / 'twelve.j2k'
        settings = ['-F', '256,256,1,12,u', '-GuardBits', '3']
        encode('opj_compress', '-i', raw, '-o', stream, *settings, '-t', '64,64')
        single = self.root / 'single-twelve.j2k'
        encode('opj_compress', '-i', raw, '-o', single, *settings)
        self.invoke('B', 'whole', single, raw, success=False)
        self.invoke('B', 'whole', stream, raw)
        self.invoke('A', 'whole', stream, raw, success=False)
        yuv = self.root / 'twelve.yuv'
        yuv.write_bytes(pixels)
        ht = self.root / 'twelve.j2c'
        encode('ojph_compress', '-i', yuv, '-o', ht, '-dims', '{256,256}', '-num_comps', '1',
               '-signed', 'false', '-bit_depth', '12', '-downsamp', '{1,1}', '-reversible', 'true')
        self.invoke('H', 'whole', ht, raw)
        self.invoke('H', 'centre', ht, raw, success=False)

    def test_irreversible_export(self):
        image = self.root / 'lossy.pgm'
        header = b'P5\n256 256\n255\n'
        image.write_bytes(header + bytes((i * 13 ^ i // 17) % 256 for i in range(256 ** 2)))
        stream = self.root / 'lossy.j2c'
        encode('ojph_compress', '-i', image, '-o', stream, '-reversible', 'false', '-qstep', '0.04')
        pgm = self.root / 'reference.pgm'
        subprocess.run(['ojph_expand', '-i', stream, '-o', pgm], check=True, stdout=subprocess.DEVNULL)
        expected = self.root / 'lossy.raw'
        self.invoke('V', 'whole', stream, expected, mode='export')
        self.assertEqual(pgm.read_bytes(), header + expected.read_bytes())
        self.invoke('V', 'whole', stream, expected)
        self.invoke('L', 'whole', stream, expected, success=False)


def encode(*args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL)
