"""Public research repositories the Atlas cites: clone, detect updates and index their text.

Repositories are cloned shallow at their default branch into public/repos and treated as DATA: nothing in
them is executed, built or installed (Atlas AGENTS.md). Git LFS objects are not fetched. The Atlas-reviewed
revisions are kept alongside, so an agent can tell "what the Atlas read" from "what upstream says now".
"""
import hashlib
import os
from pathlib import Path
import re
import subprocess

from . import addressmap, catalog
from .common import ATLAS, WorkbenchError, log, now
from . import store

TEXT = {'.md', '.txt', '.rst', '.py', '.c', '.h', '.s', '.S', '.asm', '.inc', '.js', '.mjs', '.ts', '.json',
        '.yaml', '.yml', '.toml', '.csv', '.java', '.sh', '.ld', '.lds', '.html', '.ipynb', '.go', '.rs',
        '.sleigh', '.slaspec', '.sinc', '.cspec', '.pspec', '.ldefs', '.ini', '.cfg', ''}
MAX_BYTES = 2 * 1024 * 1024
ADDRESS = re.compile(r'(?<![0-9A-Za-z_])0x([4-9a-bA-B][0-9a-fA-F]{7})(?![0-9A-Za-z_])')


def _git(*args, check=True, **kwargs):
    env = dict(os.environ, GIT_LFS_SKIP_SMUDGE='1', GIT_TERMINAL_PROMPT='0')
    return subprocess.run(['git'] + [str(a) for a in args], check=check, capture_output=True, text=True,
                          env=env, **kwargs)


def entries(names=()):
    every = catalog.research_repositories()
    if not names:
        return every
    wanted = {n.lower() for n in names}
    chosen = [e for e in every if e['repo'].lower() in wanted or e['repo'].split('/')[1].lower() in wanted]
    if len(chosen) != len(wanted):
        raise WorkbenchError('unknown research repository in %s; known: %s' % (
            ', '.join(names), ', '.join(e['repo'] for e in every)))
    return chosen


def local_path(ws, entry):
    if entry['repo'].lower() == catalog.ATLAS_REPO:
        return ATLAS  # the Atlas indexes itself from this checkout
    return ws.repos_dir() / catalog.repo_path(entry)


def remote_head(entry):
    result = _git('ls-remote', entry['url'], 'HEAD', check=False, timeout=120)
    if result.returncode:
        return None, (result.stderr.strip().splitlines() or ['unreachable'])[-1]
    return result.stdout.split()[0] if result.stdout else None, None


def head(path):
    result = _git('-C', path, 'rev-parse', 'HEAD', check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def sync(ws, entry):
    """Clone or fast-forward one repository. Returns its status row."""
    path = local_path(ws, entry)
    row = {'repo': entry['repo'], 'path': str(path), 'atlas_revisions': entry['revisions']}
    if path == ATLAS:
        row.update(revision=head(path), status='local-checkout')
        return row
    before = head(path)
    try:
        if before is None:
            path.parent.mkdir(parents=True, exist_ok=True)
            _git('clone', '-q', '--depth', '1', '--no-tags', entry['url'], path, timeout=900)
        else:
            _git('-C', path, 'fetch', '-q', '--depth', '1', 'origin', 'HEAD', timeout=900)
            _git('-C', path, 'reset', '-q', '--hard', 'FETCH_HEAD')
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        row.update(status='unavailable', error=str(getattr(exc, 'stderr', exc)).strip()[-300:], revision=before)
        return row
    after = head(path)
    row.update(revision=after, previous=before, status='cloned' if before is None else
               ('updated' if after != before else 'unchanged'))
    row['atlas_reviewed_head'] = after in entry['revisions']
    return row


def checkout_path(path, url, revision):
    """Make PATH a shallow clone of URL at exactly REVISION (fetched by commit id)."""
    path = Path(path)
    if not (path / '.git').is_dir():
        path.mkdir(parents=True, exist_ok=True)
        _git('init', '-q', path)
        _git('-C', path, 'remote', 'add', 'origin', url)
    if head(path) != revision:
        _git('-C', path, 'fetch', '-q', '--depth', '1', 'origin', revision, timeout=900)
        _git('-C', path, '-c', 'advice.detachedHead=false', 'checkout', '-q', '--force', 'FETCH_HEAD')
    return head(path)


def checkout(ws, entry, revision):
    return checkout_path(local_path(ws, entry), entry['url'], revision)


def licence(path):
    for name in ('LICENSE', 'LICENSE.md', 'LICENSE.txt', 'COPYING', 'LICENCE'):
        candidate = Path(path) / name
        if candidate.is_file():
            first = next((line.strip() for line in candidate.read_text(errors='replace').splitlines()
                          if line.strip()), '')
            return '%s: %s' % (name, first[:80])
    return None


def _files(path):
    if (Path(path) / '.git').exists():
        listed = _git('-C', path, 'ls-files', '-z', check=False).stdout.split('\0')
    else:
        listed = [str(p.relative_to(path)) for p in Path(path).rglob('*') if p.is_file()]
    for relative in listed:
        if not relative:
            continue
        full = Path(path) / relative
        if full.suffix not in TEXT or not full.is_file() or full.stat().st_size > MAX_BYTES:
            continue
        yield relative, full


MODEL_BLOCK = re.compile(r'^(\s*)[\'"]?(E\d{3})[\'"]?\s*:\s*[\[{]')
MAPPED = re.compile(r'\s*:\s*(?:0x[0-9a-fA-F]+|null)\b')
CONTEXT = 240


def _context(line, match):
    """The line, or the part of a long one around the address."""
    text = line.strip()
    if len(text) <= CONTEXT:
        return text
    at = match.start() - (len(line) - len(line.lstrip()))
    start = max(0, min(at - CONTEXT // 2, len(text) - CONTEXT))
    return text[start:start + CONTEXT]


def mentions(text, relative, cameras, names):
    """(line, address, context, cameras, scope) for each firmware address in one file.

    An address means nothing without its body. In a project that covers several cameras, the file's path or
    the per-model table around the line (`E147: { ...`) says which; otherwise every camera of the project
    stays possible and the scope is 'project', not 'camera'."""
    named = catalog.cameras_named(relative, names) if len(cameras) != 1 else None
    default = (named, 'camera') if named is not None else (cameras, 'camera' if len(cameras) == 1 else 'project')
    block = None  # (indent, cameras) of the per-model table being read
    for number, line in enumerate(text.splitlines(), 1):
        opened = MODEL_BLOCK.match(line) if len(cameras) != 1 else None
        if opened:
            block = (len(opened.group(1)), catalog.cameras_named(opened.group(2), names))
        elif block and line.strip() and len(line) - len(line.lstrip()) <= block[0]:
            block = None
        where, scope = (block[1], 'camera') if block else default
        for match in ADDRESS.finditer(line):
            # in a table `reference address: this model's address`, the key belongs to the reference body
            key = block is not None and MAPPED.match(line, match.end())
            yield (number, int(match.group(1), 16), _context(line, match),
                   '' if key else ','.join(sorted(where)), 'reference' if key else scope)


def _key(entry, revision, cameras):
    """What the rows of a repository depend on: its files, the cameras it covers and the code that reads them."""
    parts = [revision, cameras] + [Path(__file__).with_name(n).read_text(encoding='utf-8')
                                   for n in ('repos.py', 'addressmap.py')] + addressmap.for_repo(entry['repo'])
    return hashlib.sha256(repr(parts).encode()).hexdigest()


def index(ws, entry):
    """Rebuild this repository's rows in the public index. Firmware-free by construction: only files from a
    public repository go in."""
    path = local_path(ws, entry)
    revision = head(path)
    cameras, names = cameras_of(entry), catalog._model_names()
    db = store.public_db(ws, create=True)
    key = _key(entry, revision, cameras) if path != ATLAS else None  # this checkout may hold uncommitted edits
    done = db.execute('SELECT files FROM repositories WHERE repo=? AND key=?', (entry['repo'], key)).fetchone()
    if done:
        db.close()
        return done[0]
    count = 0
    with db:
        db.execute('DELETE FROM documents_fts WHERE repo=?', (entry['repo'],))
        db.execute('DELETE FROM documents WHERE repo=?', (entry['repo'],))
        db.execute('DELETE FROM mentions WHERE repo=?', (entry['repo'],))
        for relative, full in _files(path):
            if path == ATLAS and relative.startswith(('views/', 'site/', '.build/')):
                continue  # generated copies of records
            data = full.read_bytes()
            if b'\0' in data[:4096]:
                continue
            text = data.decode('utf-8', errors='replace')
            db.execute('INSERT INTO documents(repo, revision, path, kind, bytes) VALUES (?,?,?,?,?)',
                       (entry['repo'], revision, relative, full.suffix.lstrip('.') or 'text', len(data)))
            db.execute('INSERT INTO documents_fts VALUES (?,?,?)', (entry['repo'], relative, text))
            db.executemany('INSERT INTO mentions(repo, revision, path, line, address, context, cameras, scope) '
                           'VALUES (?,?,?,?,?,?,?,?)', ((entry['repo'], revision, relative) + row for row in
                                                        mentions(text, relative, cameras, names)))
            count += 1
        try:
            addressmap.index(db, entry['repo'], revision, path)
        except WorkbenchError as exc:
            log(str(exc))
        db.execute('INSERT OR REPLACE INTO repositories(repo, revision, indexed_at, files, licence, key) '
                   'VALUES (?,?,?,?,?,?)', (entry['repo'], revision, now(), count, licence(path), key))
    db.close()
    return count


def for_cameras(cameras):
    """Repositories worth reading for these cameras: theirs, the general tools, and the Atlas."""
    projects = catalog.project_cameras()
    covered = [(entry['repo'], cameras_of(entry, projects)) for entry in catalog.research_repositories()]
    return [repo for repo, theirs in covered if not theirs or set(theirs) & set(cameras)]


def cameras_of(entry, projects=None):
    """Cameras covered by the projects of one research repository."""
    projects = catalog.project_cameras() if projects is None else projects
    return sorted({c for p in entry['projects'] for c in projects.get(p, ())})


def freshness(ws, names=(), remote=True):
    """Per repository: Atlas-reviewed revisions, the indexed revision and (optionally) upstream HEAD."""
    db = store.public_db(ws, create=True)
    indexed = {r[0]: r for r in db.execute('SELECT repo, revision, indexed_at, files FROM repositories')}
    db.close()
    rows = []
    for entry in entries(names):
        row = {'repo': entry['repo'], 'atlas_revisions': entry['revisions'][-3:],
               'indexed_revision': indexed.get(entry['repo'], (None, None))[1],
               'indexed_at': indexed.get(entry['repo'], (None, None, None))[2]}
        if remote and local_path(ws, entry) != ATLAS:
            upstream, error = remote_head(entry)
            row['upstream_head'] = upstream
            if error:
                row['error'] = error
            row['changed_upstream'] = bool(upstream and upstream != row['indexed_revision'])
            row['atlas_has_seen_upstream_head'] = upstream in entry['revisions'] if upstream else None
        rows.append(row)
    return rows
