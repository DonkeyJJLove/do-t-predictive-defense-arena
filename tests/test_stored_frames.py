import json
from pathlib import Path
import tempfile
import unittest

from arena.compact_world import CompactWorld
from arena.world import World
from arena.stored_frames import source_bytes, write_measurement
from arena.common import canonical


class StoredFrames(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.w = CompactWorld(Path(tmp.name)/'w.db', conditional_reuse=True)
        self.s = self.w.store
        self.addCleanup(self.s.close)

    def test_hash_and_wire_equivalence(self):
        tid, rid = 'a,{"}Ł\\č', 'α\n🐱"'
        with self.s.tx():
            for n in range(10):
                data = {'nested': ['test🌙', tid, {'q':rid,'t':True,'amount':1e-12}], 'n':n, 'a':None}
                self.s.event('document.read', 'reader\\☃', data, rid, tid)
                self.s.event('meta.test', 'skip', {}, rid, tid)
                self.s.event('document.read', 'skip', data, rid+'other', tid)
                written = write_measurement(self.s, {'id':tid, 'run_id':rid}, data)
                actual = self.s.events(after=written["seq"]-1, limit=1)[0]
                self.assertEqual({k:actual[k] for k in written},written)
        self.assertTrue(self.s.validate_chain()['valid'])
        for after in (0,1,16,30,40):
            expected = self.s.events(run_id=rid, after=after, limit=10000, source_only=True)
            self.assertEqual([canonical(e) for e in expected],source_bytes(self.s,rid,after))

    def test_active_equivalence(self):
        for i in range(8):
            specs = [{'documents':i+2, 'fault':'none', 'seed':i*128+j} for j in range(3)]
            r = self.w.start({'mode':'preventive','specs':specs,'model':False})
            self.assertEqual(World._active(self.w),self.w._active())
            self.w.claim('planner')
            self.assertEqual(World._active(self.w),self.w._active())
            self.w.stop(r['id'])
            self.assertEqual(World._active(self.w),self.w._active())
            self.assertFalse(self.w._active())

    def test_failed_write_rolls_back(self):
        with self.assertRaises(ValueError),self.s.tx():
            write_measurement(self.s,dict(id='t',run_id='r'), {'amount':float('nan')})
        self.assertEqual(self.s.latest_seq(),0)
