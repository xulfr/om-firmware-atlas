"""Workbench checks that need no firmware, Ghidra or network: inventory, decoding, privacy guards, MCP."""
import io
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'workbench'))
from wb import (acquire, addressmap, analyse, cache, catalog, commands, container, health, mcp, query,  # noqa: E402
                repos, store, toolchain)
from wb.common import State, Workspace, WorkbenchError, write_json  # noqa: E402


def oe_component(payload, kind=0x100, address=0x40780000):
    """Encode one OE component the way the decoder expects (test-only inverse)."""
    header = bytearray(32)
    header[:4] = b'OE\x48\x01'
    struct.pack_into('<IIHxxH', header, 8, address, len(payload), 1, kind)
    inverse = tuple(container.PERM.index(i) for i in range(16))
    flipped = bytes(b ^ 0xFF for b in payload)
    stored = bytearray(len(payload))
    for i, src in enumerate(inverse):
        stored[i::16] = flipped[src::16]
    trailer = bytearray(header[:28] + bytes(4))
    total = sum(v[0] for v in struct.iter_unpack('<I', bytes(header) + payload + bytes(trailer)))
    struct.pack_into('<I', trailer, 28, -total & 0xFFFFFFFF)
    return bytes(header) + bytes(stored) + bytes(trailer)


class CatalogueTests(unittest.TestCase):
    def test_every_firmware_record_becomes_a_target(self):
        targets = catalog.targets()
        self.assertGreaterEqual(len(targets), 10)
        for target in targets.values():
            self.assertRegex(target['stock_file'], r'^OLY_E_\d{3}_\d{4}_0000_0000\.BIN$')
            self.assertTrue(target['runtime_base'], target['id'] + ' has no runtime base')

    def test_observations_never_override_an_atlas_digest(self):
        observed = json.loads((ROOT / 'workbench/config/acquisition-observed.json').read_text())['firmware']
        for name, row in observed.items():
            record = catalog.targets()[name]
            self.assertEqual(record['expected_source'], 'workbench-observation', name)
            self.assertRegex(row['sha256'], r'^[0-9a-f]{64}$')

    def test_overrides_name_real_targets(self):
        overrides = json.loads((ROOT / 'workbench/config/targets.json').read_text())['targets']
        known = {catalog.slug(r['id']) for r in catalog._records('firmware')}
        self.assertLessEqual(set(overrides), known)

    def test_camera_selection_accepts_names_ids_and_codes(self):
        for wanted in ('OM-5 Mark II', 'om5-ii', 'camera.om5-ii', 'E148'):
            self.assertEqual([t['id'] for t in catalog.select(cameras_wanted=[wanted])], ['om5-ii-1100'])
        self.assertEqual([t['id'] for t in catalog.select(cameras_wanted=['E140'])], ['em10-iv-1100'])
        with self.assertRaises(WorkbenchError):
            catalog.select(cameras_wanted=['E-PL7'])  # no firmware record: reported, not guessed

    def test_seeds_only_make_functions_of_documented_entries(self):
        for seed in catalog.seeds('em5-iii-1700'):
            self.assertRegex(seed['name'], r'^atlas_\w+$')
        self.assertTrue(any(s['function'] for s in catalog.seeds('em5-iii-1700')))

    def test_research_repositories_include_cited_upstreams(self):
        names = {r['repo'].lower() for r in catalog.research_repositories()}
        self.assertIn('xulfr/caduceus-om5', names)
        self.assertIn('nsud-dev/olympus-firmware-notes', names)
        self.assertIn(catalog.ATLAS_REPO, names)  # the Atlas searches itself
        self.assertIn(catalog.ATLAS_REPO, repos.for_cameras({'camera.om3'}))


class ContainerTests(unittest.TestCase):
    def test_component_round_trip_and_checksum(self):
        payload = bytes(range(256)) * 4
        components, error = container.parse(oe_component(payload))
        self.assertIsNone(error)
        self.assertEqual(components[0]['payload'], payload)
        self.assertEqual(components[0]['kind'], 0x100)

    def test_unparseable_tail_is_reported_not_hidden(self):
        data = oe_component(bytes(64)) + b'XX' + bytes(62)
        components, error = container.parse(data)
        self.assertEqual(len(components), 1)
        self.assertIn('no OE component', error)

    def test_corrupt_checksum_is_reported(self):
        data = bytearray(oe_component(bytes(64)))
        data[40] ^= 1
        self.assertIn('checksum', container.parse(bytes(data))[1])

    def test_olycompress_expands_in_place(self):
        raw = b'ABCDABCDABCDABCD' * 8
        block = bytes([0x4f]) + b'ABCD' + struct.pack('<H', 4) + bytes([raw.__len__() - 8 - 15]) + bytes([0x00])
        stored = container.OLYCOMPRESS + struct.pack('<II', len(block), len(raw)) + bytes(8) + block
        stored += bytes(len(raw) - len(stored)) if len(stored) < len(raw) else b''
        expanded, spans = container.expand(stored)
        self.assertEqual(expanded[:len(raw)], raw)
        self.assertEqual(spans[0]['raw'], len(raw))

    def test_base_inference_finds_the_load_address(self):
        base = 0x60021020
        image = bytearray(0x4000)
        for i in range(40):
            at = 0x2000 + i * 32
            image[at:at + 12] = b'string %04d\0' % i
            struct.pack_into('<I', image, i * 4, base + at)
        found, votes, _ = container.infer_base(bytes(image))
        self.assertEqual(found, base)
        self.assertGreater(container.string_pointer_score(bytes(image), base)['score'], 0.5)


class PrivacyTests(unittest.TestCase):
    """Private material must be impossible to add by accident: no workspace in a repo, nothing tracked."""

    def test_workspace_inside_a_git_tree_is_refused(self):
        with mock.patch.dict(os.environ, {'OMFW_ALLOW_IN_GIT': ''}):
            with self.assertRaises(WorkbenchError):
                Workspace(ROOT / '.workbench').check_location()

    def test_default_workspace_is_outside_this_repository(self):
        with mock.patch.dict(os.environ, {'OMFW_WORKBENCH': ''}):
            self.assertFalse(str(Workspace().root).startswith(str(ROOT)))

    def test_no_firmware_derived_files_are_tracked(self):
        tracked = subprocess.run(['git', '-C', str(ROOT), 'ls-files', '-z'], capture_output=True, text=True)
        if tracked.returncode:
            self.skipTest('not a git checkout')
        forbidden = re.compile(r'(\.BIN|\.bin|\.gpr|\.rep/|\.sqlite|\.idx|/decomp/\d{4}\.c|functions\.jsonl|'
                               r'calls\.jsonl|strings\.jsonl)$|\.rep/', re.I)
        marker = re.compile(rb'^/\* @function 0x[0-9a-f]{8} \S+ \*/$', re.M)
        for name in filter(None, tracked.stdout.split('\0')):
            self.assertIsNone(forbidden.search(name), 'firmware-derived file tracked: ' + name)
            path = ROOT / name
            if path.is_file() and path.stat().st_size < 4 << 20:
                self.assertIsNone(marker.search(path.read_bytes()), 'pseudocode in tracked file: ' + name)

    def test_cache_refuses_a_public_remote(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(cache, 'visibility', return_value='public'):
            with self.assertRaises(WorkbenchError):
                cache.require_private(Workspace(folder), 'https://github.com/example/public')

    def test_cache_checks_the_visibility_of_the_exact_repository(self):
        asked = []

        def github(url, timeout):  # owner/my.cache is public; any other name is a 404, as for a private one
            asked.append(url)
            if url == 'https://api.github.com/repos/owner/my.cache':
                return io.BytesIO(b'{"private": false}')
            raise urllib.error.HTTPError(url, 404, 'Not Found', {}, None)

        with mock.patch.object(cache.urllib.request, 'urlopen', github):
            for url in ('https://github.com/owner/my.cache', 'https://github.com/owner/my.cache.git',
                        'https://github.com/owner/my.cache/', 'https://github.com/owner/my.cache.git/'):
                self.assertEqual(cache.visibility(url), 'public', url)
            self.assertEqual(cache.visibility('https://github.com/owner/plain-name.git'), 'private')
            self.assertEqual(asked[-1], 'https://api.github.com/repos/owner/plain-name')
            asked.clear()
            for url in ('https://github.com/owner/my.cache/tree/main', 'https://github.com/owner/my.cache?tab=readme',
                        'https://github.com/owner', 'git@github.com:owner/my.cache.git'):
                self.assertEqual(cache.visibility(url), 'unknown', url)  # not guessed: needs confirmation
            self.assertEqual(asked, [])

    def test_cache_needs_confirmation_when_visibility_is_unknown(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(cache, 'visibility', return_value='unknown'), \
                mock.patch.dict(os.environ, {'OMFW_CACHE_CONFIRMED_PRIVATE': ''}):
            ws = Workspace(folder)
            with self.assertRaises(WorkbenchError):
                cache.require_private(ws, 'https://example.invalid/cache.git')
            cache.configure(ws, 'https://example.invalid/cache.git', confirmed_private=True)
            self.assertEqual(cache.require_private(ws, 'https://example.invalid/cache.git'), 'unknown')

    def test_cache_location_is_never_in_tracked_config(self):
        for path in (ROOT / 'workbench/config').glob('*.json'):
            self.assertNotIn('caduceus-ghidra-cache', path.read_text(), path.name)


class IndexTests(unittest.TestCase):
    def test_pseudocode_shards_split_per_function(self):
        text = ('/* header */\n\n/* @function 0x60021020 image_entry */\nvoid f(void) { }\n\n'
                '/* @function 0x60021040 FUN_60021040 */\nint g(void) { return 1; }\n')
        rows = list(store.split_shard(text))
        self.assertEqual([r[0] for r in rows], ['0x60021020', '0x60021040'])
        self.assertIn('return 1', rows[1][2])

    def test_address_mentions(self):
        line = 'hook at 0x6041521b; not 0x123, not 600210200, and `0x60023818`'
        self.assertEqual([m.group(1) for m in repos.ADDRESS.finditer(line)], ['6041521b', '60023818'])


class ResearchLinkTests(unittest.TestCase):
    """Mentions are scoped to the camera's projects and repeated lines collapse, using synthetic indexes."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.ws = Workspace(self.folder.name)
        db = store.connect(self.ws.private_index(), store.PRIVATE_SCHEMA)
        db.execute("INSERT INTO functions(fw, addr, end, name) VALUES ('om3-1100', ?, ?, 'f')",
                   (0x60518573, 0x60518700))
        db.commit()
        db.close()
        public = store.public_db(self.ws, create=True)
        rows = [('androidfanman/caduceus-om3', 'releases/v%d/patch.json' % v, 216, 0x60518615, '"addr": "0x60518615"',
                 'camera.om3', 'camera') for v in range(5)]
        rows.append(('androidfanman/caduceus-om3', 'firmware/build.py', 34, 0x60518615, "HOOKS = {0x60518615}",
                     'camera.om3', 'camera'))
        rows.append(('cakelesscoder/caduceus-ep7', 'notes.md', 1, 0x60518615, 'same number, other camera',
                     'camera.ep7', 'camera'))
        public.executemany("INSERT INTO mentions VALUES (?,'r',?,?,?,?,?,?)", rows)
        public.commit()
        public.close()

    def tearDown(self):
        self.folder.cleanup()

    def test_mentions_are_camera_scoped_and_collapsed(self):
        result = query.research(self.ws, 'om3-1100', 0x60518573)
        self.assertEqual(result['raw_mentions'], 6)  # the E-P7 file is another coordinate system
        self.assertEqual(len(result['mentions']), 2)
        patch = next(m for m in result['mentions'] if m['path'].endswith('patch.json'))
        self.assertEqual(patch['copies'], 5)

    def test_mentions_about_this_camera_come_before_possible_ones(self):
        public = store.public_db(self.ws)
        public.execute("INSERT INTO mentions VALUES ('a/many', 'r', 'x.md', 1, ?, 'maybe', 'camera.om3,camera.om5', 'project')",
                       (0x60518615,))
        public.commit()
        public.close()
        scopes = [m['scope'] for m in query.research(self.ws, 'om3-1100', 0x60518573)['mentions']]
        self.assertEqual(scopes, ['camera', 'camera', 'project'])

    def test_update_maps_new_mentions_to_functions(self):
        entry = {'repo': 'androidfanman/caduceus-om3', 'projects': ['project.caduceus-om3']}
        before = {m for m in commands._mention_set(self.ws, entry['repo']) if 'HOOKS' not in m[1]}
        with mock.patch.object(commands, '_complete', return_value=True):
            added = commands._new_mentions(self.ws, entry, before)
        self.assertEqual(added['count'], 1)
        self.assertEqual(added['items'][0]['functions'], {'om3-1100': '0x60518573'})


def write_export(ws, slug, functions, strings=()):
    """A finished analysis on disk without Ghidra. FUNCTIONS: (addr, end, name, string addrs[, body])."""
    folder = ws.analysis_dir(slug)
    (folder / 'export/decomp').mkdir(parents=True)
    rows = [dict({'addr': f[0], 'end': f[1], 'name': f[2], 'name_source': 'DEFAULT', 'size': 16, 'fid_full': None,
                  'fid_specific': None, 'fid_units': 0, 'indirect_calls': 0, 'callers': [], 'callees': [],
                  'strings': list(f[3]), 'shard': 0}, **({'body': f[4]} if len(f) > 4 else {})) for f in functions]
    texts = [{'addr': a, 'value': v, 'functions': [f[0] for f in functions if a in f[3]]} for a, v in strings]
    for name, items in (('functions', rows), ('strings', texts), ('calls', [])):
        (folder / 'export' / (name + '.jsonl')).write_text(''.join(json.dumps(i) + '\n' for i in items))
    (folder / 'export/decomp/0000.c').write_text(''.join(
        '/* @function %s %s */\nvoid %s(void) { }\n' % (f[0], f[2], f[2]) for f in functions))
    write_json(folder / 'export/meta.json', {'program_sha256': slug, 'functions': len(rows), 'decompiled': len(rows)})
    write_json(folder / 'inventory.json', {'camera': 'x', 'stock_sha256': 'x', 'main': {'runtime_base': '0x60021020'}})
    state = State(ws, slug)
    for step in ('inventory', 'analyse', 'export'):
        state.record(step, 'done', 'key')


def index(ws, *slugs):
    return commands.cmd_index(ws, commands._Args(firmware=list(slugs), camera=None, repo=None, no_research=True,
                                                 no_gortex=True, firmware_graph=False))['private']


class WorkspaceCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ws = Workspace(folder.name)


class StaleIndexTests(WorkspaceCase):
    ONE = [('0x60021020', '0x60021030', 'one', ())]

    def test_restored_firmware_is_indexed_whatever_its_saved_state_says(self):
        for slug in ('om3-1100', 'om5-1200'):
            write_export(self.ws, slug, self.ONE)
            State(self.ws, slug).record('index', 'done', slug + ':1')  # as saved by an older workbench
        index(self.ws, 'om3-1100', 'om5-1200')
        self.assertEqual(set(query.coverage(self.ws)), {'om3-1100', 'om5-1200'})
        self.assertEqual(index(self.ws, 'om3-1100'), {'om3-1100': 'up to date'})

    def test_new_atlas_records_reach_an_indexed_firmware(self):
        write_export(self.ws, 'om3-1100', self.ONE)
        with mock.patch.object(catalog, 'address_records', return_value=[]):
            index(self.ws, 'om3-1100')
        record = {'address': '0x60021024', 'record_id': 'reference.new', 'category': 'function', 'title': 'New', 'path': 'p'}
        with mock.patch.object(catalog, 'address_records', return_value=[record]):
            self.assertIn('1 Atlas links changed', index(self.ws, 'om3-1100')['om3-1100'])
            self.assertEqual(index(self.ws, 'om3-1100')['om3-1100'], 'up to date')
        self.assertEqual(query.function(self.ws, 'om3-1100', 'one')['atlas'][0]['record_id'], 'reference.new')


class FailureTests(WorkspaceCase):
    def test_one_unreachable_download_does_not_stop_the_others(self):
        target = dict(catalog.targets()['om3-1100'])
        with mock.patch.object(acquire, 'offered', side_effect=urllib.error.URLError('offline')), \
                mock.patch.object(Path, 'home', return_value=self.ws.root):
            step = analyse.run_target(self.ws, target)['steps']['acquire']
        self.assertEqual(step['status'], 'failed')
        self.assertIn('offline', step['error'])

    def test_incomplete_setup_exits_with_an_error(self):
        args = commands._Args(firmware=['om3-1100'], camera=None, force=False, no_cache=True, stock_dir=None,
                              no_download=True, threads=None, jobs=1, save=False, no_research=True, no_gortex=True,
                              firmware_graph=False, research_only=False)
        with mock.patch.object(toolchain, 'ensure_ghidra'), mock.patch.object(Path, 'home', return_value=self.ws.root):
            report, code = commands.cmd_setup(self.ws, args)
        self.assertEqual(code, 1)
        self.assertIn('acquire', report['firmware']['om3-1100']['incomplete'])

    def test_update_can_set_up_new_firmware(self):
        args = commands._Args(offline=True, apply=True, analyse_new=True, save=False, stock_dir=None)
        with mock.patch.object(toolchain, 'ensure_ghidra'), mock.patch.object(
                analyse, 'run_target', side_effect=lambda ws, t, *a: {'firmware': t['id'], 'steps': {}}):
            report, code = commands.cmd_update(self.ws, args)
        self.assertEqual(set(report['applied_firmware']['firmware'].values()), {'generated'})
        self.assertEqual(code, 0)

    def test_saving_what_was_never_analysed_is_an_error(self):
        args = commands._Args(action='save', firmware=['om3-1100'], camera=None)
        with self.assertRaisesRegex(WorkbenchError, 'om3-1100'):
            commands.cmd_cache(self.ws, args)


class SearchTests(WorkspaceCase):
    def test_best_match_comes_first(self):
        db = store.public_db(self.ws, create=True)
        db.execute("INSERT INTO documents_fts VALUES ('a/a', 'aside.md', ?)", ('filler words ' * 200 + 'boot loop',))
        db.execute("INSERT INTO documents_fts VALUES ('b/b', 'about.md', 'boot loop: why the boot loop happens')")
        db.commit()
        db.close()
        hits = query.search(self.ws, 'boot loop', 'research')['hits']
        self.assertEqual([h['path'] for h in hits], ['about.md', 'aside.md'])

    def test_a_string_with_many_users_here_is_no_anchor(self):
        write_export(self.ws, 'om3-1100', [('0x60021020', '0x60021030', 'one', ['0x60030000']),
                                           ('0x60021040', '0x60021050', 'two', ['0x60030000', '0x60030020'])],
                     [('0x60030000', 'shared message'), ('0x60030020', 'own message')])
        write_export(self.ws, 'om5-1200', [('0x60021060', '0x60021070', 'other', ['0x60030000', '0x60030020'])],
                     [('0x60030000', 'shared message'), ('0x60030020', 'own message')])
        index(self.ws, 'om3-1100', 'om5-1200')
        self.assertEqual(query.equivalents(self.ws, 'om3-1100', 'one')['candidates'], [])
        self.assertEqual(query.equivalents(self.ws, 'om3-1100', 'two')['candidates'][0]['evidence'],
                         ['string-anchor: own message'])

    def test_split_function_owns_only_its_parts(self):
        write_export(self.ws, 'om3-1100', [
            ('0x60021020', '0x60021210', 'split', (), [['0x60021020', '0x60021030'], ['0x60021200', '0x60021210']]),
            ('0x60021100', '0x60021110', 'inner', ())])
        index(self.ws, 'om3-1100')
        db = store.private_db(self.ws)
        self.addCleanup(db.close)
        owners = [store.containing(db, 'om3-1100', a) for a in (0x60021024, 0x60021104, 0x60021204, 0x60021180)]
        self.assertEqual(owners, [0x60021020, 0x60021100, 0x60021020, None])


class MentionScopeTests(unittest.TestCase):
    """An address belongs to the body its file or table is about, not to every camera of the project."""
    CAMERAS = ['camera.om3', 'camera.om5', 'camera.om5-ii']

    def scan(self, text, path='notes.md', cameras=None):
        return [(hex(m[1]), m[3], m[4]) for m in
                repos.mentions(text, path, self.CAMERAS if cameras is None else cameras, catalog._model_names())]

    def test_per_model_table(self):
        text = 'T = {\n  E147: {\n    0x60000001: 0x60000002, 0x60000003: null,\n  },\n  E148: { a: 0x60000004 },\n};\n0x60000005\n'
        self.assertEqual(self.scan(text), [
            ('0x60000001', '', 'reference'), ('0x60000002', 'camera.om3', 'camera'), ('0x60000003', '', 'reference'),
            ('0x60000004', 'camera.om5-ii', 'camera'), ('0x60000005', ','.join(self.CAMERAS), 'project')])

    def test_path_names_the_body(self):
        for path, camera in (('fw/om5ii/layout.ld', 'camera.om5-ii'), ('fw/om5/layout.ld', 'camera.om5'),
                             ('src/om5m2/fw.ld', 'camera.om5-ii'), ('maps/E133.json', '')):
            self.assertEqual(self.scan('0x60000001', path), [('0x60000001', camera, 'camera')], path)
        self.assertEqual(self.scan('0x60000001', 'E133.md', ['camera.om3']), [('0x60000001', 'camera.om3', 'camera')])

    def test_long_lines_show_the_address(self):
        line = 'x' * 5000 + ' 0x60000001 ' + 'y' * 5000
        context = next(repos.mentions(line, 'a.json', ['camera.om3'], []))[2]
        self.assertIn('0x60000001', context)
        self.assertLessEqual(len(context), repos.CONTEXT)


class AddressMapTests(WorkspaceCase):
    MODELS = """export const MODELS = {
  E143: {
    name: 'OM-1', bin: 'OLY_E_143_1900_0000_0000.BIN', version: '1.9',
    image_base: 0x60021020,
  },
  E147: {
    name: 'OM-3', bin: 'OLY_E_147_1100_0000_0000.BIN', version: '1.1',
    image_base: 0x60021020,
  },
  E142: {
    name: 'E-P7', bin: 'OLY_E_142_1100_0000_0000.BIN', version: '1.1',
    image_base: 0x60020020,
  },
  E133: {
    name: 'E-PL9', bin: 'OLY_E_133_1100_0000_0000.BIN', version: '1.1',
    image_base: 0x60021020,
  },
};
"""
    TABLE = """export const PORTS = {
  E147: {
    0x50000100: 0x50000200, 0xa0000000: 0xa0000010, 0x50000300: null,
  },
  E142: {
    0x50000100: 0x50000400,
  },
  E133: {
    0x50000100: 0x50000500,
  },
};
export const FACTS = {
  E147: {
    0x50000100: 0x50009999,
  },
};
"""

    def setUp(self):
        super().setUp()
        repo = Path(self.ws.root) / 'repo'
        (repo / 'emu/src/fw').mkdir(parents=True)
        (repo / 'emu/src/fw/ports.mjs').write_text(self.TABLE)
        (repo / 'emu/src/fw/models.mjs').write_text(self.MODELS)
        self.repo, self.db = repo, store.public_db(self.ws, create=True)
        self.addCleanup(self.db.close)
        addressmap.index(self.db, 'flatpanda/om-emu', 'r', repo)
        self.db.commit()

    def test_tables_become_runtime_addresses_of_named_files(self):
        rows = {(m, hex(ref), hex(a)) for m, ref, a in self.db.execute('SELECT model, ref, address FROM address_map')}
        self.assertEqual(rows, {
            ('E147', '0x60021120', '0x60021220'), ('E147', '0xa0000000', '0xa0000010'),
            ('E142', '0x60021120', '0x60020420'), ('E133', '0x60021120', '0x60021520'),
            ('E143', '0x60021120', '0x60021120'), ('E143', '0xa0000000', '0xa0000000')})

    def test_map_answers_without_an_analysis(self):
        found = query.address_map(self.ws, 'om3-1100', '0x60021220')['items'][0]['counterparts']
        self.assertEqual({(c['firmware'], c['address']) for c in found}, {
            ('om1-1900', '0x60021120'), ('ep7-1100', '0x60020420'), (None, '0x60021520')})  # None: a body with no firmware record
        missing = query.address_map(self.ws, 'om3-1100', '0x60021300')
        self.assertEqual((missing['items'], missing['nearest_mapped']), ([], ['0x60021220', '0xa0000010']))

    def test_a_moved_table_is_reported(self):
        (self.repo / 'emu/src/fw/ports.mjs').unlink()
        with self.assertRaisesRegex(WorkbenchError, 'address-maps.json'):
            addressmap.index(self.db, 'flatpanda/om-emu', 'r', self.repo)

    def test_mapped_function_is_a_candidate(self):
        write_export(self.ws, 'om3-1100', [('0x60021200', '0x60021230', 'here', ())])
        write_export(self.ws, 'ep7-1100', [('0x60020400', '0x60020430', 'there', ())])
        index(self.ws, 'om3-1100', 'ep7-1100')
        found = query.equivalents(self.ws, 'om3-1100', 'here')['candidates']
        self.assertEqual([(c['firmware'], c['name']) for c in found], [('ep7-1100', 'there')])
        self.assertTrue(found[0]['evidence'][0].startswith('address-map: 0x60021220 = 0x60020420'))

    def test_mentions_in_load_addresses_are_found(self):
        write_export(self.ws, 'om3-1100', [('0x60021200', '0x60021230', 'here', ())])
        index(self.ws, 'om3-1100')
        self.db.execute("INSERT INTO mentions VALUES ('flatpanda/om-emu', 'r', 'E147.md', 1, ?, 'at 0x50000200', "
                        "'camera.om3', 'camera')", (0x50000200,))
        self.db.commit()
        found = query.research(self.ws, 'om3-1100', 0x60021200)['mentions']
        self.assertEqual([m['address'] for m in found], ['0x60021220'])


class DataUserTests(WorkspaceCase):
    def test_users_of_a_table_and_a_string(self):
        write_export(self.ws, 'om3-1100', [('0x60021020', '0x60021030', 'one', ['0x60030000'])],
                     [('0x60030000', 'message')])
        path = self.ws.analysis_dir('om3-1100') / 'export/functions.jsonl'
        path.write_text(json.dumps(dict(json.loads(path.read_text()), data_refs=['0x60040004', '0xStack[0x0]'])) + '\n')
        index(self.ws, 'om3-1100')
        table = query.data_users(self.ws, 'om3-1100', '0x60040000', span=8)
        self.assertEqual([(u['address'], u['name']) for u in table['users']], [('0x60040004', 'one')])
        text = query.data_users(self.ws, 'om3-1100', '0x60030000')
        self.assertEqual((text['string'], text['count']), ('message', 1))
        self.assertEqual(query.data_users(self.ws, 'om3-1100', '0x60040000')['count'], 0)

    def test_an_index_from_an_older_workbench_is_loaded_again(self):
        write_export(self.ws, 'om3-1100', StaleIndexTests.ONE)
        index(self.ws, 'om3-1100')
        db = store.private_db(self.ws)
        db.execute('DELETE FROM layout')
        db.commit()
        db.close()
        self.assertFalse(store.is_current(self.ws, 'om3-1100'))


class HealthTests(WorkspaceCase):
    def test_clean_lists_leftovers_and_deletes_only_when_told(self):
        write_export(self.ws, 'om3-1100', StaleIndexTests.ONE)
        old = self.ws.private / 'analysis/om3-1100.replaced-1'
        old.mkdir()
        (old / 'x').write_text('x')
        self.assertEqual([r['path'] for r in health.clean(self.ws)['would_delete']],
                         ['private/analysis/om3-1100.replaced-1'])
        self.assertTrue(old.is_dir())
        health.clean(self.ws, apply=True)
        self.assertFalse(old.exists())
        self.assertTrue((self.ws.analysis_dir('om3-1100') / 'export/meta.json').is_file())

    def test_doctor_and_status_read_as_text(self):
        self.assertIn('Python', health.checks_text(health.checks(self.ws)))
        result = commands.cmd_status(self.ws, commands._Args(remote=False))
        self.assertIn('not set up', health.status_text(result, self.ws, catalog.targets()))


class ResearchIndexTests(WorkspaceCase):
    def test_unchanged_repository_is_not_indexed_again(self):
        entry = {'repo': 'a/b', 'url': 'x', 'projects': [], 'revisions': [], 'sources': []}
        path = repos.local_path(self.ws, entry)
        path.mkdir(parents=True)
        git = ['git', '-C', str(path), '-c', 'user.name=t', '-c', 'user.email=t@invalid']
        subprocess.run(git + ['init', '-q'], check=True)
        for text in ('0x60000001', '0x60000002 0x60000003'):
            (path / 'a.md').write_text(text)
            subprocess.run(git + ['add', '.'], check=True)
            subprocess.run(git + ['commit', '-q', '-m', 'x'], check=True)
            self.assertEqual(repos.index(self.ws, entry), 1)
            with mock.patch.object(repos, '_files', side_effect=AssertionError('read again')):
                self.assertEqual(repos.index(self.ws, entry), 1)
        self.assertEqual(len(commands._mention_set(self.ws, 'a/b')), 2)


class ToolchainTests(unittest.TestCase):
    def test_java_home_resolves_macos_bundle_layout(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {'JAVA_HOME': '/elsewhere'}):
            ws = Workspace(folder)
            local = ws.runtime / toolchain.PINS['jdk_dir']
            local.mkdir(parents=True)
            self.assertEqual(toolchain.java_home(ws), local)  # Linux layout: the directory is the home
            bundle = local / 'Contents' / 'Home'
            (bundle / 'bin').mkdir(parents=True)
            self.assertEqual(toolchain.java_home(ws), local)  # incomplete bundle: no java binary yet
            (bundle / 'bin' / 'java').touch()
            self.assertEqual(toolchain.java_home(ws), bundle)

    def test_manual_install_adds_mn103_without_downloading(self):
        with tempfile.TemporaryDirectory() as folder:
            ghidra, jdk = Path(folder) / 'ghidra', Path(folder) / 'jdk'
            env = {'GHIDRA_HOME': str(ghidra), 'JAVA_HOME': str(jdk)}
            with mock.patch.dict(os.environ, env), mock.patch.object(toolchain.sys, 'platform', 'darwin'), \
                    mock.patch.object(toolchain, '_download') as download, \
                    mock.patch.object(toolchain, '_install_mn103') as install:
                ws = Workspace(Path(folder) / 'ws')
                with self.assertRaisesRegex(WorkbenchError, 'GHIDRA_HOME .* and JAVA_HOME'):
                    toolchain.ensure_ghidra(ws)
                for path in (ghidra / 'support' / 'analyzeHeadless', jdk / 'bin' / 'java'):
                    path.parent.mkdir(parents=True)
                    path.touch()
                props = ghidra / 'Ghidra' / 'application.properties'
                props.parent.mkdir()
                props.write_text('application.version=11.2\n')
                with self.assertRaisesRegex(WorkbenchError, 'Ghidra 11.2'):
                    toolchain.ensure_ghidra(ws)
                props.write_text('application.version=%s\n' % toolchain.PINS['ghidra_version'])
                install.assert_not_called()

                def fake_install(ws, home):
                    languages = home / 'Ghidra/Processors/MN103/data/languages'
                    languages.mkdir(parents=True)
                    (languages / 'mn103.sla').touch()
                install.side_effect = fake_install
                self.assertEqual(toolchain.ensure_ghidra(ws)['mn103_commit'], toolchain.PINS['mn103_commit'])
                download.assert_not_called()
                install.assert_called_once_with(ws, ghidra)
                self.assertEqual(json.loads((ghidra / 'om-workbench-toolchain.json').read_text())['source'], 'manual')

    def test_interrupted_unpack_is_not_trusted(self):
        with tempfile.TemporaryDirectory() as folder:
            ws, archive = Workspace(folder), Path(folder) / 'a.zip'
            ws.runtime.mkdir()
            archive.touch()
            target = ws.runtime / 'tool'

            def unpack(command, fail=False):
                (Path(command[-1]) / 'tool').mkdir()
                if fail:
                    raise KeyboardInterrupt
            with mock.patch.object(toolchain, 'run', side_effect=lambda c: unpack(c, fail=True)):
                with self.assertRaises(KeyboardInterrupt):
                    toolchain._unpack(['unzip'], archive, target, '-d', ws)
            self.assertFalse(target.exists())
            with mock.patch.object(toolchain, 'run', side_effect=unpack):
                toolchain._unpack(['unzip'], archive, target, '-d', ws)
            self.assertTrue(target.is_dir())
            self.assertFalse(archive.exists())

    def test_mn103_install_refuses_locally_modified_module(self):
        with tempfile.TemporaryDirectory() as folder:
            ws, home = Workspace(Path(folder) / 'ws'), Path(folder) / 'ghidra'
            (ws.runtime / 'ghidra-mn103' / '.git').mkdir(parents=True)
            dirty = subprocess.CompletedProcess([], 0, stdout=' M MN103/data/languages/mn103.sinc\n')
            with mock.patch.object(toolchain, 'run', return_value=dirty):
                with self.assertRaisesRegex(WorkbenchError, 'local changes'):
                    toolchain._install_mn103(ws, home)
            self.assertFalse((home / 'Ghidra/Processors/MN103').exists())


class McpTests(unittest.TestCase):
    def test_initialize_and_list_tools(self):
        with tempfile.TemporaryDirectory() as folder:
            ws = Workspace(folder)
            stdin = io.StringIO('\n'.join(json.dumps(m) for m in (
                {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}},
                {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
                {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
                 'params': {'name': 'wb_function', 'arguments': {'fw': 'om5-ii-1100', 'what': 'malloc'}}})) + '\n')
            stdout = io.StringIO()
            mcp.serve(ws, stdin, stdout)
            replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
            self.assertEqual([r['id'] for r in replies], [1, 2, 3])
            self.assertIn('wb_equivalents', {t['name'] for t in replies[1]['result']['tools']})
            self.assertTrue(replies[2]['result']['isError'])  # no index in an empty workspace: an error, not a crash

    def test_every_failure_answers_its_own_request(self):
        with tempfile.TemporaryDirectory() as folder:
            ws = Workspace(folder)
            store.public_db(ws, create=True).close()
            call = {'jsonrpc': '2.0', 'id': 7, 'method': 'tools/call', 'params': {
                'name': 'wb_search', 'arguments': {'text': 'boot AND', 'scope': 'research'}}}
            stdout = io.StringIO()
            with mock.patch.object(query, 'pseudocode', side_effect=RuntimeError('broken')), \
                    mock.patch.object(sys, 'stderr', io.StringIO()):
                mcp.serve(ws, io.StringIO('\n'.join((json.dumps(call), json.dumps(dict(call, id=8, params={
                    'name': 'wb_code', 'arguments': {'fw': 'x', 'what': 'y'}})), '{not json')) + '\n'), stdout)
            replies = [json.loads(line) for line in stdout.getvalue().splitlines()]
            self.assertEqual([r['id'] for r in replies], [7, 8, None])
            self.assertIn('search syntax', replies[0]['result']['content'][0]['text'])
            self.assertEqual(replies[2]['error']['code'], -32700)


if __name__ == '__main__':
    unittest.main()
