"""Refuse an unpinned worker before any codec operation."""
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

probe = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/wavelet/build.py'))


class ProbeTests(unittest.TestCase):
    def test_dependency_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source'
            selected = root / 'selected'
            library = '[[package]]\nname="codec"\nversion="0.1.0"\n'
            dep = '[[package]]\nname="other"\nversion="1"\nsource="registry+a"\nchecksum="one"\n'
            worker = '[[package]]\nname="wavelet-probe"\nversion="0.0.0"\n'
            source.write_text(library + dep)
            selected.write_text(worker + dep)
            probe['check_lock'](source, selected)
            for key in ('version', 'name', 'source', 'checksum'):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    selected.write_text(worker + dep.replace(key + '="', key + '="unexpected'))
                    probe['check_lock'](source, selected)

    def test_wrong_head_dirty_source_and_overrides_fail_before_output(self):
        with tempfile.TemporaryDirectory() as directory:
            codec = Path(directory) / 'source'
            out = Path(directory) / 'out'
            for responses in (['other'], ['exact', ' M changed'], ['exact', '']):
                with patch('subprocess.check_output', side_effect=responses), \
                        patch.dict('os.environ', {'RUSTFLAGS': '-O'}), \
                        self.assertRaises(ValueError):
                    probe['build'](codec, 'exact', out)
                self.assertFalse(out.exists())
