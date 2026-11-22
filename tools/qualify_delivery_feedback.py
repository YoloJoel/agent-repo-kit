"""Execute the public dispatch fixture; this is a development probe, not a private-project result."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/fixtures/dispatch_service'


def qualify(output):
    compiler = shutil.which('cc') or shutil.which('gcc')
    result = {'schema_version': 1, 'scope': 'public synthetic development fixture',
              'private_product_execution': 'NOT_RUN', 'compiler': compiler,
              'sources': {p.relative_to(FIXTURE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sorted(FIXTURE.rglob('*')) if p.is_file()}, 'cases': []}
    if compiler is None:
        result.update(status='NOT_RUN', reason='C compiler unavailable')
    else:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            def check(identity, observed, expected):
                result['cases'].append({'id': identity, 'observed': observed, 'expected': expected,
                                        'status': 'PASS' if observed == expected else 'FAIL'})
            for mode in (0, 1):
                binary = work / ('relay-' + str(mode))
                build = subprocess.run([compiler, '-std=c11', '-Wall', '-Wextra', f'-DEDGE_MODE={mode}',
                                        '-DEDGE_MODE_STRING="' + ('edge' if mode else 'server') + '"',
                                        str(FIXTURE / 'src/relay.c'), '-o', str(binary)], capture_output=True, text=True)
                check(f'build-{mode}', build.returncode, 0)
                if build.returncode:
                    result['build_error'] = build.stderr
                    continue
                def run(*args):
                    p = subprocess.run([str(binary), *args], capture_output=True, text=True)
                    return [p.returncode, p.stdout, p.stderr]
                prefix = 'edge' if mode else 'server'
                check(f'unknown-operation-{mode}', run('replace'), [2, '', 'unsupported command\n'])
                check(f'empty-payload-{mode}', run('push', '', '1', '0'),
                      [0, f'topic=events__{prefix} payload=\n', ''])
                check(f'global-disable-{mode}', run('push', 'x', '0', '1'), [0, '', ''])
                check(f'local-fallback-{mode}', run('push', 'x', '-1', '1'),
                      [0, f'topic=events__{prefix} payload=x\n', ''])
                check(f'worker-failure-{mode}', run('start', '0'),
                      [0, 'worker scheduled\n', 'subscribe failed; retry=2000ms\n'])
                check(f'identifier-boundary-{mode}', run('ids'), [0, '30\n31\n32\n33\n30\n31\n', ''])
            for size in (1024, 1025):
                log = work / f'audit-{size}.log'
                log.write_bytes(b'x' * size)
                proc = subprocess.run([sys.executable, str(FIXTURE / 'ops/rotate.py'), str(log)],
                                      capture_output=True, text=True)
                check(f'rotation-{size}', [proc.returncode, proc.stdout, log.stat().st_size,
                                           log.with_suffix('.previous').exists()],
                      [0, 'rotated\n' if size > 1024 else 'unchanged\n', 0 if size > 1024 else size, size > 1024])
            connection = sqlite3.connect(':memory:')
            try:
                migration = (FIXTURE / 'migrations/001.sql').read_text()
                connection.executescript(migration)
                connection.execute("UPDATE counters SET value=7 WHERE name='started'")
                connection.executescript(migration)
                check('migration-replay', connection.execute('SELECT name,value FROM counters').fetchall(), [('started', 7)])
            finally:
                connection.close()
        result['status'] = 'PASS' if all(x['status'] == 'PASS' for x in result['cases']) else 'FAIL'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'status': result['status'], 'cases': len(result['cases']), 'report': str(output)}))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    raise SystemExit(qualify(parser.parse_args().output))
