"""What a person asks first: does this computer have what the workbench needs, what is set up here, and what
can be deleted."""
import os
import platform
import shutil
import sys

from . import cache, toolchain
from .common import log

GB = 1 << 30
LEFTOVERS = (  # (where, pattern, what it is)
    ('private/analysis', '*.replaced-*', 'analysis replaced by a later restore'),
    ('private/analysis', '*.rejected-*', 'restored analysis that failed its check'),
    ('private/analysis', '*.restoring', 'interrupted restore'),
    ('private/analysis', '*/projects.incomplete-*', 'interrupted analysis'),
    ('private', 'cache-upload/*', 'interrupted cache upload'),
    ('private', 'cache-download/*', 'interrupted cache download'),
    ('private/stock', '*.part', 'interrupted firmware download'),
    ('.', 'bundle-*.restoring', 'interrupted bundle restore'),
    ('runtime', '*.part', 'interrupted tool install'),
    ('runtime', '*.zip', 'downloaded tool archive'),
    ('runtime', '*.tar.gz', 'downloaded tool archive'),
    ('runtime', 'gortex/*/*.tar.gz', 'downloaded tool archive'),
)


def _memory():
    try:
        return os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES')
    except (AttributeError, ValueError, OSError):
        return None


def checks(ws):
    """[{check, result: ok | missing | note, detail}]. `missing` stops research or analysis; `note` does not."""
    rows = []

    def add(check, result, detail):
        rows.append({'check': check, 'result': result, 'detail': detail})

    add('Python', 'ok' if sys.version_info >= (3, 10) else 'missing', platform.python_version() + ' (3.10 or later)')
    for tool, why in (('git', 'research repositories'), ('curl', 'tool downloads'), ('tar', 'tool installs'),
                      ('unzip', 'tool installs')):
        found = shutil.which(tool)
        add(tool, 'ok' if found else 'missing' if tool == 'git' or toolchain.automatic() else 'note',
            found or 'not found; needed for ' + why)
    probe = ws.root
    while not probe.exists():
        probe = probe.parent
    free = shutil.disk_usage(probe).free / GB
    add('disk', 'ok' if free >= 10 else 'note', '%.0f GB free at %s (research 2 GB; analysis about 10 GB for three '
        'firmware)' % (free, ws.root))
    memory = _memory()
    add('memory', 'note' if memory is None or memory < 6 * GB else 'ok',
        'unknown' if memory is None else '%.0f GB (each parallel analysis takes about 4 GB)' % (memory / GB))
    if toolchain.ghidra_present(ws):
        add('Ghidra', 'ok', str(toolchain.ghidra_home(ws)))
    elif sys.platform == 'win32':
        add('Ghidra', 'note', 'analysis needs WSL2 on Windows; `setup --research-only` works here')
    elif toolchain.automatic():
        add('Ghidra', 'note', 'not installed yet; `setup` installs it (about 700 MB to download)')
    else:
        add('Ghidra', 'note', 'install Ghidra %s and a JDK 21 yourself, set GHIDRA_HOME and JAVA_HOME, then run '
            '`toolchain`' % toolchain.PINS['ghidra_version'])
    add('research index', 'ok' if ws.public_index().is_file() else 'note',
        'built' if ws.public_index().is_file() else 'not built yet; run `setup --research-only` or `setup`')
    add('private cache', 'ok' if cache.remote(ws) else 'note',
        'configured' if cache.remote(ws) else 'none (optional): analyses are made on this computer')
    return rows


def checks_text(rows):
    lines = ['%-8s %-15s %s' % (r['result'], r['check'], r['detail']) for r in rows]
    missing = [r['check'] for r in rows if r['result'] == 'missing']
    return '\n'.join(lines + ['', 'Missing: ' + ', '.join(missing) if missing else 'Ready.'])


def status_text(result, ws, targets):
    lines = ['Workspace: ' + result['workspace'], '']
    for slug, row in result['firmware'].items():
        covered = result['coverage'].get(slug)
        failed = [(step, v) for step, v in row.items() if isinstance(v, dict) and v.get('status') in ('failed', 'incomplete',
                  'unsupported')] if isinstance(row, dict) else []
        if failed:
            step, value = failed[0]
            state = '%s %s: %s' % (step, value['status'], value.get('error') or value.get('reason') or 'see its log')
        elif covered:
            state = 'ready: %d functions, %d of %d Atlas addresses in functions' % (
                covered['functions'], covered['atlas_addresses_in_functions'], covered['atlas_addresses'])
        else:
            state = 'not set up' if row == 'not set up' else 'started, not finished: run setup again'
        lines.append('%-13s %-31s %s' % (slug, targets[slug]['camera'], state))
    for camera in result['cameras_without_firmware_record']:
        lines.append('%-13s %-31s %s' % ('', camera, 'no firmware record in the Atlas'))
    lines += ['', 'Research index: ' + ('built' if ws.public_index().is_file() else 'not built')]
    for name, rows in (('Private cache', result.get('private_cache')), ('Upstream', result.get('research'))):
        if isinstance(rows, dict):
            lines.append('%s: %s' % (name, rows.get('error') or rows.get('note') or
                                     '%d snapshots' % len(rows.get('snapshots', []))))
        elif rows is not None:
            changed = [r['repo'] for r in rows if r.get('changed_upstream')]
            errors = [r['repo'] for r in rows if r.get('error')]
            lines.append('%s: %s' % (name, 'changed since indexing: ' + ', '.join(changed) if changed else 'no changes'))
            if errors:
                lines.append('Unreachable: ' + ', '.join(errors))
    return '\n'.join(lines)


def _size(path):
    if path.is_file():
        return path.stat().st_size
    return sum(p.lstat().st_size for p in path.rglob('*') if not p.is_dir())


def clean(ws, apply=False):
    """Leftovers only: never an analysis in use, an index, stock files or a cache. Run it with nothing else
    running, since an upload in progress looks like an interrupted one."""
    rows = []
    for folder, pattern, what in LEFTOVERS:
        for path in sorted((ws.root / folder).glob(pattern)):
            rows.append({'path': str(path.relative_to(ws.root)), 'what': what, 'mb': round(_size(path) / 1e6, 1)})
            if apply:
                shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
                log('deleted ' + str(path))
    return {'deleted' if apply else 'would_delete': rows, 'mb': round(sum(r['mb'] for r in rows), 1),
            'note': None if apply or not rows else 'a replaced analysis can hold your own Ghidra edits: check, then add --apply'}
