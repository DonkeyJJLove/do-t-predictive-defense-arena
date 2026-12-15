"""Continuity and compatibility of the bounded SQLite journal checkpoint."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from arena.common import canonical, digest
from arena.storage import Store


class JournalCacheTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "journal.sqlite"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)

    def append(self, count=1, store=None):
        target = store or self.store
        with target.tx():
            return [target.event("document.read", "application", {"value": i, "text": "Łódź"},
                                 "r"+str(i%2), "t") for i in range(count)]

    def valid(self, length):
        fast = self.store.validate_chain()
        self.assertTrue(fast["valid"])
        self.assertEqual(fast["checked"], length)
        self.assertEqual(fast, self.store.validate_chain(full=True))
        self.assertFalse(self.store.db.in_transaction)
        return fast

    def invalid(self, expected):
        for mode in (False, True, False):
            result = self.store.validate_chain(full=mode)
            self.assertEqual(result, {"valid":False, "checked":expected-1, "first_invalid":expected})
        self.assertFalse(self.store.db.in_transaction)

    def test_append_hashes_only_new_values_and_full_replays_all(self):
        self.assertEqual(self.valid(0)["head_sha256"], "0"*64)
        events = self.append(275)
        with patch("arena.storage.digest", wraps=digest) as rehash:
            first = self.store.validate_chain("r1")
            self.assertEqual(first, {"valid":True, "checked":275, "head_sha256":events[-1]["hash"],
                                     "scope":"application_journal_not_external_notarization"})
            self.assertEqual(rehash.call_count, 275)
            first["head_sha256"] = "changed"
            self.assertEqual(self.store.validate_chain(run_id="r0")["head_sha256"], events[-1]["hash"])
            self.assertEqual(rehash.call_count, 275)
            self.store.validate_chain(full=True)
            self.assertEqual(rehash.call_count, 550)
        with closing(Store(self.path)) as second:
            self.append(3, second)
        with patch("arena.storage.digest", wraps=digest) as rehash:
            self.assertEqual(self.store.validate_chain()["checked"], 278)
            self.assertEqual(rehash.call_count, 3)
        self.valid(278)
        self.assertIs(self.store.db.row_factory, sqlite3.Row)

    def test_all_old_columns_are_compared_including_raw_json(self):
        self.append(260)
        self.valid(260)
        with closing(sqlite3.connect(self.path, isolation_level=None)) as other:
            for field in ("id","run_id","task_id","actor","kind","time","data","previous_hash","hash"):
                with self.subTest(field=field):
                    value = other.execute("SELECT "+field+" FROM events WHERE seq=132").fetchone()[0]
                    changed = value+1 if field == "time" else value+" "
                    other.execute("UPDATE events SET "+field+"=? WHERE seq=132", (changed,))
                    self.invalid(132)
                    other.execute("UPDATE events SET "+field+"=? WHERE seq=132", (value,))
            self.valid(260)

    def test_provisional_transaction_never_promoted_even_if_rolled_back(self):
        self.append(3)
        self.valid(3)
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with self.store.tx():
                self.store.event("provisional", "application", {"value":5})
                self.assertEqual(self.store.validate_chain()["checked"],4)
                self.assertEqual(self.store._verified_count,3)
                raise RuntimeError("abort")
        self.valid(3)
        self.append(1)
        self.valid(4)

    def test_shorter_snapshot_cannot_become_new_anchor_after_restore(self):
        self.append(2)
        with closing(sqlite3.connect(":memory:")) as earlier:
            self.store.db.backup(earlier)
            self.append(3)
            self.valid(5)
            with closing(sqlite3.connect(self.path)) as second:
                earlier.backup(second)
            self.invalid(3)
            self.assertEqual(self.store._verified_count, 5)
            self.append(5)  # A valid but divergent, now longer branch.
            self.invalid(3)
            with closing(Store(self.path)) as independent:
                self.assertTrue(independent.validate_chain(full=True)["valid"])

    def test_gap_and_tail_deletion_even_before_cold_read(self):
        self.append(4)
        self.store.db.execute("DELETE FROM events WHERE seq=4")
        self.invalid(4)
        self.store.db.execute("UPDATE events SET seq=4 WHERE seq=3")
        self.invalid(3)
        self.store.db.execute("DELETE FROM events")
        self.invalid(1)

    def test_order_and_rehashed_replacement_do_not_rebind(self):
        self.append(4)
        self.valid(4)
        with self.store.tx():
            self.store.db.execute("UPDATE events SET seq=-2 WHERE seq=2")
            self.store.db.execute("UPDATE events SET seq=2 WHERE seq=3")
            self.store.db.execute("UPDATE events SET seq=3 WHERE seq=-2")
        self.invalid(2)
        with self.store.tx():
            previous = "0"*64
            for event in self.store.events():
                seq = event.pop("seq")
                event.pop("hash")
                event["previous_hash"] = previous
                new = digest(event)
                self.store.db.execute("UPDATE events SET previous_hash=?, hash=? WHERE seq=?",(previous,new,seq))
                previous = new
        self.invalid(2)

    def test_malformed_new_tail_never_installs_a_partial_checkpoint(self):
        self.append(3)
        self.valid(3)
        self.append(3)
        self.store.db.execute("UPDATE events SET data='{' WHERE seq=6")
        self.invalid(6)
        self.assertEqual(len(self.store._verified_rows),3)
        self.assertEqual(self.store._verified_count,3)

    def test_memory_bound_preserves_tail_representation_and_anchors(self):
        with patch("arena.storage._PREFIX_ROWS", 2):
            self.append(4)
            self.valid(4)
            self.append(1)
            self.valid(5)
            self.assertEqual(len(self.store._verified_rows),2)
            with patch("arena.storage.digest", wraps=digest) as rehash:
                self.store.validate_chain()
                self.assertEqual(rehash.call_count,3)
            self.store.db.execute("UPDATE events SET data=data||' ' WHERE seq=5")
            self.invalid(3)  # First uncertified row of the nonresident suffix.
            self.store.db.execute("UPDATE events SET data=rtrim(data) WHERE seq=5")
            self.valid(5)
            self.store.db.execute("DELETE FROM events WHERE seq=5")
            self.invalid(5)

    def test_byte_budget_can_retain_no_rows(self):
        with patch("arena.storage._PREFIX_BYTES",1):
            event = self.append(1)[0]
            self.valid(1)
            self.assertEqual(self.store._verified_bytes,0)
            event.pop("seq")
            event.pop("hash")
            event["data"]["value"] = 80
            self.store.db.execute("UPDATE events SET data=?, hash=? WHERE seq=1",
                                  (canonical(event["data"]).decode(), digest(event)))
            self.invalid(1)

    def test_one_snapshot_while_other_connection_appends(self):
        self.append(3)
        with closing(Store(self.path)) as other:
            calls = []
            def writing_digest(value):
                if not calls:
                    calls.append(True)
                    self.append(1, other)
                return digest(value)
            with patch("arena.storage.digest", side_effect=writing_digest):
                result = self.store.validate_chain()
                self.assertTrue(result["valid"])
                self.assertEqual(result["checked"],3)
            self.valid(4)

    def test_validation_exception_releases_read_transaction(self):
        self.append(1)
        with patch("arena.storage.digest", side_effect=RuntimeError("aborted")):
            with self.assertRaisesRegex(RuntimeError, "aborted"):
                self.store.validate_chain()
        self.assertFalse(self.store.db.in_transaction)
        self.assertEqual(self.store._verified_count,0)
        self.valid(1)


if __name__ == "__main__":
    unittest.main()
