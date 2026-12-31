"""Build one probe against a clean local Emuella revision with locked inputs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tomllib


WORKERS = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'build-workers.py'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(path, *args):
    return subprocess.check_output(['git', '-C', path, *args], text=True).strip()


def check_lock(original, resolved):
    source = tomllib.loads(original.read_text())['package']
    for entry in tomllib.loads(resolved.read_text())['package']:
        if entry['name'] == 'wavelet-probe':
            continue
        if not any(all(entry.get(k) == other.get(k)
                       for k in ('name', 'version', 'source', 'checksum'))
                   for other in source):
            raise ValueError(f"unexpected dependency {entry['name']}")


def build(codec, revision, out):
    def verify():
        if git(codec, 'rev-parse', 'HEAD') != revision or git(codec, 'status', '--porcelain'):
            raise ValueError('expected clean checkout at the full requested revision')

    verify()
    if out.is_relative_to(codec):
        raise ValueError('build outside the source checkout')
    inputs = WORKERS['build_environment'](os.environ)
    configs = WORKERS['cargo_config_files'](codec, os.environ)
    if configs or inputs.keys() - {'CARGO_HOME'}:
        raise ValueError('expected defaults without build overrides or Cargo config')
    out.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).with_name('worker.rs')
    shutil.copyfile(source, out / 'worker.rs')
    lock = codec / 'Cargo.lock'
    shutil.copyfile(lock, out / 'Cargo.lock')
    facade = json.dumps(str(codec / 'crates/emuella-j2k'), ensure_ascii=False)
    (out / 'Cargo.toml').write_text(f'''[workspace]
[package]
name = "wavelet-probe"
edition = "2024"
version = "0.0.0"
publish = false
[[bin]]
name = "wavelet-probe"
path = "worker.rs"
[dependencies]
emuella-j2k = {{path = {facade}, features = ["parallel", "simd"]}}
[features]
meter = []
[profile.release]
lto = "thin"
codegen-units = 1
''')
    meter = codec / 'crates/emuella-j2k-test-support/examples/support/allocation_meter.rs'
    env = dict(os.environ, WAVELET_METER=str(meter), CARGO_TARGET_DIR=str(out / 'target'))

    def run(*args):
        return subprocess.check_output(args, env=env, cwd=codec, text=True)

    args = ['--manifest-path', str(out / 'Cargo.toml'), '--offline']
    meta = json.loads(run('cargo', 'metadata', '--format-version', '1', *args))
    check_lock(lock, out / 'Cargo.lock')
    packages = {p['id']: p for p in meta['packages']}
    local = {}
    for node in meta['resolve']['nodes']:
        pkg = packages[node['id']]
        if pkg['source'] is None and pkg['name'] != 'wavelet-probe':
            manifest = Path(pkg['manifest_path']).resolve().relative_to(codec)
            if pkg['name'] in local or str(manifest) != f"crates/{pkg['name']}/Cargo.toml":
                raise ValueError('unexpected local library')
            local[pkg['name']] = node['features']
    if not {'parallel', 'simd'}.issubset(local['emuella-j2k']):
        raise ValueError('missing requested features')
    run('cargo', 'test', '--locked', *args)
    binaries = {}
    for name, features in [('ordinary', []), ('meter', ['--features', 'meter'])]:
        run('cargo', 'build', '--release', '--locked', *args, *features)
        shutil.copy2(out / 'target/release/wavelet-probe', out / name)
        binaries[name] = digest(out / name)
    verify()
    record = dict(commit=revision, tree=git(codec, 'rev-parse', 'HEAD^{tree}'),
                  rustc=run('rustc', '-Vv'), cargo=run('cargo', '-V'),
                  worker=digest(out / 'worker.rs'), meter=digest(meter),
                  builder=digest(Path(__file__)), environment=inputs, configs=configs,
                  source_lock=digest(lock), lock=digest(out / 'Cargo.lock'),
                  features=local, binaries=binaries)
    (out / 'build.json').write_text(json.dumps(record, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('codec', type=Path)
    parser.add_argument('revision')
    parser.add_argument('output', type=Path)
    cli = parser.parse_args()
    build(cli.codec.resolve(), cli.revision, cli.output.resolve())
