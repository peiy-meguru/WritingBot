"""Build redistributable archives from the repository root; never archive a build tree."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import zipfile

DEST = Path('out/release')


def archive(path, files):
    def members():
        for name, data in sorted(files.items()):
            if not data or str(Path.cwd()).encode() in data or Path.cwd().as_posix().encode() in data:
                raise ValueError(f'Empty file or embedded build path: {name}')
            yield 'InkRail/' + name, data

    if path.suffix == '.zip':
        with zipfile.ZipFile(path, 'w') as out:
            for name, data in members():
                out.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    else:
        with tarfile.open(path, 'w:gz') as out:
            for name, data in members():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755 if name.endswith('/bench') else 0o644
                out.addfile(info, BytesIO(data))


SMOKE = '''
from pathlib import Path
from tempfile import TemporaryDirectory
from ink.__main__ import WEB, STATIC
from ink.documents import compose_document
from ink.proof import Bench, compare
assert all((WEB / name).is_file() for name, _ in STATIC.values())
with TemporaryDirectory() as work:
    bench = Bench(work)
    assert bench.exe.parent == Path('native')
    page = compose_document(dict(text='山高水长', font='brush'))
    result = compare(bench.imprint(page, preview=True), bench.imprint(page))
    print(result)
    assert result['verified']
'''


def studio(work, browser=False):
    from mechanics.simulation import EXE, compile_bench, native_manifest
    from .audit import allowed_files
    # The source archive has no Git metadata. Use the same literal paths as the index audit.
    approved = allowed_files(Path('.gitignore').read_text(encoding='utf-8'))
    paths = [name for name in approved if name.startswith(('ink/', 'web/'))]
    paths += ['control/motion.c', 'control/motion.h', 'requirements-studio.txt']
    paths += ['mechanics/' + name for name in (
        'bench.c', 'plant.c', 'plant.h', 'simulation.py', 'support.py', 'contact.py',
        'pins.py', 'geometry.py', 'constraints.py', 'omega.py')]
    paths.append('docs/quickstart.md')
    files = {}
    for name in paths:
        path = Path(name)
        if name not in approved or path.resolve() != Path.cwd() / path:
            raise ValueError(f'Unapproved source: {name}')
        files[name] = path.read_bytes()
    files['README.md'] = files.pop('docs/quickstart.md')
    exe = work / EXE.name
    compile_bench(exe)
    manifest = native_manifest(exe)
    files['native/' + exe.name] = exe.read_bytes()
    files['native/manifest.json'] = json.dumps(manifest, indent=2).encode()
    system = {'win32': 'windows', 'linux': 'linux'}[sys.platform]
    ext = '.zip' if system == 'windows' else '.tar.gz'
    path = work / f"InkRail-{system}-{manifest['arch']}{ext}"
    archive(path, files)
    if ext == '.zip':
        with zipfile.ZipFile(path) as src:
            src.extractall(work)
    else:
        with tarfile.open(path) as src:
            src.extractall(work, filter='data')
    # -E ignores inherited Python paths; only the extracted app and installed wheels can load.
    app = work / 'InkRail'
    subprocess.run([sys.executable, '-E', '-X', 'utf8', '-c', SMOKE], cwd=app, check=True)
    if browser:
        # Only the test driver stays in the source tree. Launch the server from the delivery.
        env = dict(os.environ, PYTHONNOUSERSITE='1')
        env.pop('PYTHONPATH', None)
        subprocess.run(['node', Path('tests/browser.mjs').resolve(), sys.executable],
                       cwd=app, env=env, check=True)
        if (app / 'out/native').exists():
            raise RuntimeError('Browser test rebuilt the bundled controller')
    return path


def firmware(work):
    build = Path('out/esp')
    config = json.loads((build/'flasher_args.json').read_bytes())
    images = {'0x0': 'bootloader/bootloader.bin', '0x8000': 'partition_table/partition-table.bin',
              '0x10000': 'inkrail.bin'}
    settings = dict(flash_mode='dio', flash_size='16MB', flash_freq='80m')
    if (config['extra_esptool_args']['chip'] != 'esp32s3' or config['flash_files'] != images
            or config['flash_settings'] != settings):
        raise ValueError('Unexpected target, flash settings or partition layout')
    files, args = {}, []
    for offset, name in images.items():
        data = (build / name).read_bytes()
        if offset == '0x8000':
            if not data.startswith(b'\xaa\x50') or len(data) > 4096:
                raise ValueError('Invalid partition table')
        elif (not data.startswith(b'\xe9') or data[12:14] != b'\x09\0'
              or len(data) > (0x8000 if offset == '0x0' else 0x177000)):
            raise ValueError(f'Invalid ESP32-S3 image: {name}')
        files[Path(name).name] = data
        args.extend([offset, Path(name).name])
    files['README.txt'] = (
        'InkRail R2S / ESP32-S3-DevKitC-1 N16R8 (16 MB)\n'
        'Prototype, simulation tested only. Inspect wiring and calibration before use.\n'
        'Disconnect motor power. In this folder, replace PORT with the USB serial port.\n'
        'python -m esptool --chip esp32s3 --port PORT write-flash '
        '--flash-mode dio --flash-size 16MB --flash-freq 80m ' + ' '.join(args) + '\n').encode()
    path = work / 'InkRail-esp32s3.zip'
    archive(path, files)
    with zipfile.ZipFile(path) as src:
        if src.testzip() is not None:
            raise ValueError('Corrupt firmware archive')
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', choices=['studio', 'firmware'])
    parser.add_argument('--browser', action='store_true', help='verify the extracted studio in Chromium')
    args = parser.parse_args()
    if args.browser and args.target != 'studio':
        parser.error('--browser requires studio')
    DEST.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=DEST) as tmp:
        built = studio(Path(tmp), args.browser) if args.target == 'studio' else firmware(Path(tmp))
        path = built.replace(DEST / built.name)
        print(sha256(path.read_bytes()).hexdigest(), path)


if __name__ == '__main__':
    main()
