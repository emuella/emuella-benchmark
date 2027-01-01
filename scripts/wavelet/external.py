"""Build a Linux wavelet comparator against installed OpenJPEG and OpenJPH."""
import argparse
import json
from pathlib import Path
import runpy
import shlex
import shutil
import subprocess


HERE = Path(__file__).resolve().parent
WORKERS = runpy.run_path(str(HERE.parent / 'build-workers.py'))
sha = WORKERS['sha']


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def libraries(binary, expected):
    paths = WORKERS['libraries'](binary)
    for lib in expected:
        path = lib.resolve(strict=True)
        if path not in paths:
            raise ValueError(f'expected shared library {path} was not loaded')
    return {str(p): sha(p) for p in paths}


def build(out, *, tiny_test=False):
    if out.is_relative_to(HERE.parents[1]):
        raise ValueError('build outside the source checkout')
    source = HERE / 'external.cpp'
    packages = {'libopenjp2': '2.5.4', 'openjph': '0.32.0'}
    expected = []
    for name, version in packages.items():
        if output('pkg-config', '--modversion', name) != version:
            raise ValueError(f'expected {name} {version}')
        directory = Path(output('pkg-config', '--variable=libdir', name))
        expected.append(directory / ('libopenjp2.so' if name == 'libopenjp2' else 'libopenjph.so'))
    flags = shlex.split(output('pkg-config', '--cflags', '--libs', *packages))
    rpath = [f'-Wl,-rpath,{lib.parent}' for lib in expected]
    compiler = str(Path(shutil.which('c++')).resolve(strict=True))
    out.mkdir(parents=True, exist_ok=False)
    binary = out / ('external-test' if tiny_test else 'external')
    if tiny_test:
        flags.append('-DWAVELET_TINY_TEST')
    command = [compiler, '-std=c++20', '-O3', '-DNDEBUG', '-Wall', '-Wextra', '-Werror',
               str(source), '-o', str(binary), *flags, *rpath]
    subprocess.run(command, check=True)
    record = dict(command=command, tiny_test=tiny_test, compiler=output(compiler, '--version'),
                  compiler_sha256=sha(compiler), packages=packages,
                  source=sha(source), builder=sha(__file__),
                  sha256=sha(binary), libraries=libraries(binary, expected))
    (out / 'build.json').write_text(json.dumps(record, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    build(parser.parse_args().output.resolve())
