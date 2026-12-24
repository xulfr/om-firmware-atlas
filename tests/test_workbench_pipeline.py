"""The whole workbench on made-up firmware: decode, Ghidra analysis, export, index, every query, and a
private-cache round trip into a second workspace.

Needs the pinned toolchain (about 700 MB, installed into the default workspace on first use), so it runs only
when asked: OMFW_PIPELINE_TEST=1 python -m unittest tests.test_workbench_pipeline"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import fake_firmware as fake
from wb import analyse, cache, catalog, commands, query, store, toolchain
from wb.common import Workspace

BODIES = {'om3-1100': 0x11112222, 'om5-1200': 0x33334444}


def at(offset):
    return '0x%08x' % (fake.BASE + offset)


@unittest.skipUnless(os.environ.get('OMFW_PIPELINE_TEST') == '1', 'set OMFW_PIPELINE_TEST=1 (needs the toolchain)')
class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)
        toolchain.ensure_ghidra(Workspace())
        cls.targets = {name: dict(target, expected_sha256=None, runtime_base='0x%08x' % fake.BASE)
                       for name, target in catalog.targets().items() if name in BODIES}
        records = mock.patch.object(catalog, 'address_records', side_effect=lambda firmware: [
            {'record_id': 'reference.made-up.shared', 'title': 'Shared', 'category': 'function', 'path': 'x',
             'space': 'runtime-cached', 'address': at(fake.SHARED)}] if firmware == 'om3-1100' else [])
        records.start()
        cls.addClassCleanup(records.stop)
        cls.ws = cls.workspace('first')
        cls.ws.stock_dir().mkdir(parents=True)
        for name, target in cls.targets.items():
            (cls.ws.stock_dir() / target['stock_file']).write_bytes(fake.update_file(BODIES[name]))
            steps = analyse.run_target(cls.ws, target, download=False)['steps']
            assert steps['export']['status'] == 'done', steps
        cls.indexed = cls.index(cls.ws)

    @classmethod
    def workspace(cls, name):
        ws = Workspace(cls.folder / name)
        ws.root.mkdir()
        ws.runtime.symlink_to(Workspace().runtime)
        return ws

    @staticmethod
    def index(ws):
        return commands.cmd_index(ws, commands._Args(firmware=list(BODIES), camera=None, repo=None, no_research=True,
                                                     no_gortex=True, firmware_graph=False))['private']

    def test_functions_calls_and_atlas_links(self):
        shared = query.function(self.ws, 'om3-1100', 'atlas_shared')
        self.assertEqual(shared['function'], at(fake.SHARED))
        self.assertEqual([c['addr'] for c in shared['callers']['items']], [at(fake.INNER)])
        self.assertEqual(shared['strings'], [fake.MESSAGE.decode()])
        self.assertEqual(shared['atlas'][0]['relation'], 'entry')
        path = query.callpath(self.ws, 'om3-1100', 'image_entry', 'atlas_shared')['path']
        self.assertEqual([p['addr'] for p in path], [at(fake.ENTRY), at(fake.INNER), at(fake.SHARED)])

    def test_split_function_does_not_own_what_lies_between_its_parts(self):
        db = store.private_db(self.ws)
        self.addCleanup(db.close)
        self.assertEqual(len(store.body(db, 'om3-1100', fake.BASE + fake.SPLIT)), 2)
        for offset, owner in ((fake.TAIL, fake.SPLIT), (fake.INNER, fake.INNER), (fake.TAIL - 0x10, None)):
            self.assertEqual(store.containing(db, 'om3-1100', fake.BASE + offset),
                             None if owner is None else fake.BASE + owner)

    def test_pseudocode_and_searches(self):
        self.assertIn('return', query.pseudocode(self.ws, 'om3-1100', at(fake.SHARED))['code'])
        self.assertEqual(len(query.search(self.ws, 'buffer too small', 'strings')['hits']), 2)
        self.assertEqual(query.search(self.ws, 'atlas_shared', fw='om3-1100')['hits'][0]['firmware'], 'om3-1100')

    def test_users_of_a_string(self):
        found = query.data_users(self.ws, 'om3-1100', at(fake.STRING))
        self.assertEqual([u['function'] for u in found['users']], [at(fake.SHARED)])

    def test_same_routine_is_found_in_the_other_body(self):
        found = query.equivalents(self.ws, 'om3-1100', 'atlas_shared')['candidates']
        self.assertEqual([(c['firmware'], c['addr']) for c in found], [('om5-1200', at(fake.SHARED))])
        self.assertIn('fid-full', found[0]['evidence'])
        self.assertTrue(any(e.startswith('string-anchor') for e in found[0]['evidence']))

    def test_cache_round_trip_restores_and_indexes_every_body(self):
        remote = str(self.folder / 'cache.git')
        subprocess.run(['git', 'init', '-q', '--bare', remote], check=True)
        second = self.workspace('second')
        for ws in (self.ws, second):
            cache.configure(ws, remote, confirmed_private=True)
        for name, target in self.targets.items():
            cache.save(self.ws, name)  # saved after indexing: its state says "indexed"
            self.assertEqual(cache.restore(second, target), 0)
        found = cache.snapshots(remote, 'om3-1100')[0]
        self.assertEqual(cache._manifest(second, remote, found)['firmware'], 'om3-1100')
        self.index(second)
        self.assertEqual(query.coverage(second), query.coverage(self.ws))
        self.assertEqual(set(query.coverage(second)), set(BODIES))


if __name__ == '__main__':
    unittest.main()
