"""Cross-model address tables published by research repositories (config/address-maps.json).

om-emu keeps, for each body it ports, a table from addresses in its reference build (OM-1 1.9) to the same thing in
that body. Two bodies that share a reference address therefore share a routine or variable. The tables are read as
data, never run, and are candidates: they are one project's work, cover a few thousand addresses per body, and hold
for one firmware file each. No firmware or Ghidra is needed to use them."""
import re

from . import catalog
from .common import CONFIG, WorkbenchError, read_json

MODEL = re.compile(r"^  (E\d{3}): \{$", re.M)
FIELD = {'name': re.compile(r"^    name: '([^']+)'", re.M), 'file': re.compile(r"\bbin: '([^']+)'"),
         'base': re.compile(r"^    image_base: (0x[0-9a-fA-F]+)", re.M)}
PAIR = re.compile(r'(0x[0-9a-fA-F]{8}): (0x[0-9a-fA-F]{8})\b')


def for_repo(repo):
    return [m for m in read_json(CONFIG / 'address-maps.json')['maps'] if m['repo'].lower() == repo.lower()]


def models(text):
    """{code: {name, file, base}} from the models file; a model missing any of the three is left out."""
    marks, result = list(MODEL.finditer(text)), {}
    for i, mark in enumerate(marks):
        entry = text[mark.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        found = {key: pattern.search(entry) for key, pattern in FIELD.items()}
        if all(found.values()):
            result[mark.group(1)] = {key: m.group(1) for key, m in found.items()}
            result[mark.group(1)]['base'] = int(found['base'].group(1), 16)
    return result


def runtime(address, base, load):
    """An address in the main program as loaded, moved to where it runs. Anything else is already runtime."""
    return address - load + base if load <= address < load + 0x10000000 else address


def parse(table, models_text, reference, load):
    """[(model, name, firmware file, reference address, address)], both addresses in runtime form."""
    known = models(models_text)
    if reference not in known:
        raise WorkbenchError('address map: no entry for the reference model ' + reference)
    end = re.search(r'^\};', table, re.M)  # the first table only; the ones after it hold other facts
    table = table[:end.start()] if end else table
    marks, rows = list(MODEL.finditer(table)), {}
    for i, mark in enumerate(marks):
        code = mark.group(1)
        if code not in known:
            continue
        for ref, address in PAIR.findall(table[mark.end():marks[i + 1].start() if i + 1 < len(marks) else len(table)]):
            ref = runtime(int(ref, 16), known[reference]['base'], load)
            rows[code, ref] = runtime(int(address, 16), known[code]['base'], load)
            rows[reference, ref] = ref
    return [(code, known[code]['name'], known[code]['file'], ref, address) for (code, ref), address in rows.items()]


def index(db, repo, revision, path):
    """Replace this repository's rows. A table that has moved or changed shape gives none, and says so."""
    db.execute('DELETE FROM address_map WHERE repo=?', (repo,))
    count = 0
    for spec in for_repo(repo):
        files = [path / spec['table'], path / spec['models']]
        rows = parse(*(f.read_text(encoding='utf-8') for f in files), spec['reference'], int(spec['load_address'], 16)) \
            if all(f.is_file() for f in files) else []
        db.executemany('INSERT INTO address_map VALUES (?,?,?,?,?,?,?)', ((repo, revision) + row for row in rows))
        count += len(rows)
        if not rows:
            raise WorkbenchError('%s: no address table at %s any more; update config/address-maps.json'
                                 % (repo, spec['table']))
    return count


def written_forms(target, repo):
    """[offset]: what to add to a runtime address to get the other form this repository writes it in."""
    if not target.get('runtime_base'):
        return []
    return [int(spec['load_address'], 16) - int(target['runtime_base'], 16) for spec in for_repo(repo)]


def counterparts(db, target, ranges):
    """[(address here, reference address, {file: (model, name, address)})] for mapped addresses in RANGES."""
    result = []
    for start, end in ranges:
        for repo, ref, address in db.execute(
                'SELECT repo, ref, address FROM address_map WHERE file=? AND address BETWEEN ? AND ? ORDER BY address',
                (target['stock_file'], start, end)).fetchall():
            others = {f: (model, name, there) for model, name, f, there in db.execute(
                'SELECT model, name, file, address FROM address_map WHERE repo=? AND ref=? AND file!=?',
                (repo, ref, target['stock_file']))}
            result.append((repo, address, ref, others))
    return result


def nearest(db, target, address):
    """The closest mapped address on each side: how far away the table's knowledge is."""
    rows = [db.execute('SELECT %s(address) FROM address_map WHERE file=? AND address%s?' % (f, op),
                       (target['stock_file'], address)).fetchone()[0] for f, op in (('max', '<'), ('min', '>'))]
    return [r for r in rows if r is not None]


def firmware_by_file():
    return {t['stock_file']: slug for slug, t in catalog.targets().items() if t['stock_file']}
