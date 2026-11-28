import argparse
import hashlib
import ipaddress
import re
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
STATE_TABLES = ('members', 'wishes', 'plan', 'records', 'photos', 'ratings', 'daily')


def code_files():
    templates = ROOT / 'deploy' / 'nas'
    files = {p.relative_to(templates).as_posix(): p.read_bytes()
             for p in templates.rglob('*') if p.is_file()}
    files['backend/requirements.txt'] = (ROOT / 'requirements.txt').read_bytes()
    package = ROOT / 'menu'
    for path in sorted(package.iterdir()):
        if path.is_file() and path.suffix in {'.py', '.json'}:
            files['backend/menu/' + path.name] = path.read_bytes()
    web = package / 'web'
    files['web/public/index.html'] = (web / 'index.html').read_bytes()
    for name in ('app.js', 'style.css'):
        files['web/public/assets/' + name] = (web / name).read_bytes()
    for path in sorted((web / 'food').glob('*.jpg')):
        files['web/public/assets/food/' + path.name] = path.read_bytes()
    script = 'web/start-web.sh'
    files[script] = files[script].replace(b'\r\n', b'\n')
    files['MANIFEST_SHA256.txt'] = ''.join(
        f'{hashlib.sha256(content).hexdigest()}  {name}\n' for name, content in sorted(files.items())
    ).encode('utf-8')
    return files


def snapshot_state(source, target):
    target.mkdir()
    source_db = (source / 'menu.sqlite3').resolve()
    uri = source_db.as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as live, closing(sqlite3.connect(target / 'menu.sqlite3')) as copy:
        live.backup(copy)
        copy.execute('PRAGMA journal_mode = DELETE')
        if copy.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ValueError('SQLite snapshot failed integrity_check')
        if copy.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('SQLite snapshot has orphaned records')
        photo_ids = [row[0] for row in copy.execute('SELECT id FROM photos')]
        counts = {table: copy.execute(f'SELECT count(*) FROM {table}').fetchone()[0] for table in STATE_TABLES}
    shutil.copyfile(source / 'local-access.json', target / 'local-access.json')
    for folder, suffix in (('originals', ''), ('uploads', '.jpg'), ('thumbnails', '.jpg')):
        (target / folder).mkdir()
        for photo_id in photo_ids:
            if not re.fullmatch(r'[a-f0-9]{32}', photo_id):
                raise ValueError('Invalid photo identifier in the database')
            name = photo_id + suffix
            shutil.copyfile(source / folder / name, target / folder / name)
    return counts


def stage_files(files, destination, source, bind, port):
    if destination.exists():
        raise FileExistsError(destination)
    with TemporaryDirectory(prefix='.family-menu-', dir=destination.parent) as temporary:
        staged = Path(temporary) / 'ready'
        for name, content in files.items():
            path = staged / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            if hashlib.sha256(path.read_bytes()).digest() != hashlib.sha256(content).digest():
                raise OSError(f'NAS file verification failed: {name}')
        (staged / '.env').write_text(f'WEB_PORT={port}\nWEB_BIND={bind}\n', encoding='ascii')
        if source:
            with TemporaryDirectory(prefix='family-menu-state-') as local:
                snapshot = Path(local) / 'state'
                counts = snapshot_state(source, snapshot)
                shutil.copytree(snapshot, staged / 'state')
                for original in snapshot.rglob('*'):
                    if original.is_file():
                        copied = staged / 'state' / original.relative_to(snapshot)
                        if hashlib.sha256(copied.read_bytes()).digest() != hashlib.sha256(original.read_bytes()).digest():
                            raise OSError(f'NAS state copy verification failed: {original.name}')
                print('State snapshot:', ', '.join(f'{k}={v}' for k, v in counts.items()))
        else:
            (staged / 'state').mkdir()
        if destination.exists():
            raise FileExistsError(destination)
        staged.rename(destination)


def main():
    parser = argparse.ArgumentParser(description='Package the app for Docker and optionally stage a first install.')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--stage', type=Path)
    parser.add_argument('--from-data', type=Path)
    parser.add_argument('--bind', type=ipaddress.IPv4Address, default=ipaddress.IPv4Address('0.0.0.0'))
    parser.add_argument('--port', type=int, default=8081)
    args = parser.parse_args()
    if args.from_data and not args.stage:
        parser.error('--from-data requires --stage')
    if not 1 <= args.port <= 65535:
        parser.error('--port must be between 1 and 65535')
    output = args.output or ROOT / 'exports' / f"family-menu-nas-{datetime.now():%Y%m%d-%H%M%S}.zip"
    output.parent.mkdir(parents=True, exist_ok=True)
    files = code_files()
    with ZipFile(output, 'x', compression=ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            archive.writestr(name, content)
    print(f'Code package: {output.resolve()}')
    if args.stage:
        stage_files(files, args.stage, args.from_data, args.bind, args.port)
        print(f'NAS staging directory: {args.stage}')


if __name__ == '__main__':
    main()
