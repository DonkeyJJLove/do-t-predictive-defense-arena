"""Transactional world state and append-only hash-linked observation journal.

The journal attests what this application wrote, not independent truth about a
compromised host. The private experiment ledger resides in a separate service.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .common import canonical, digest, uid


# Retained raw SQLite values are immutable scalars. Beyond either bound we
# rescan and rehash the overflow on every call, retaining one continuity hash.
_PREFIX_ROWS = 16_384
_PREFIX_BYTES = 32 * 1024 * 1024
_PREFIX_BATCH = 128
_COLUMNS = ("seq", "id", "run_id", "task_id", "kind", "actor", "time", "data",
            "previous_hash", "hash")


def _invalid(checked):
    return {"valid": False, "checked": checked, "first_invalid": checked + 1}


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = str(path)
        self.lock = threading.RLock()
        self._verified_rows = []
        self._verified_bytes = 0
        self._verified_count = 0
        self._verified_head = "0" * 64
        self._overflow_digest = None
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS objects(category TEXT,key TEXT,payload TEXT,PRIMARY KEY(category,key));
        CREATE TABLE IF NOT EXISTS task_index(id TEXT PRIMARY KEY,run_id TEXT,state TEXT,closed_at REAL);
        CREATE INDEX IF NOT EXISTS task_active ON task_index(run_id,closed_at,state);
        CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT UNIQUE,run_id TEXT,
          task_id TEXT,kind TEXT,actor TEXT,time REAL,data TEXT,previous_hash TEXT,hash TEXT);
        CREATE INDEX IF NOT EXISTS events_run_seq ON events(run_id,seq);
        CREATE INDEX IF NOT EXISTS events_task_kind ON events(task_id,kind,seq);
        CREATE INDEX IF NOT EXISTS events_kind ON events(kind,seq);
        """)
        self.db.execute("INSERT OR IGNORE INTO task_index SELECT key,json_extract(payload,'$.run_id'),json_extract(payload,'$.state'),json_extract(payload,'$.closed_at') FROM objects WHERE category='task'")

    @contextmanager
    def tx(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

    def put(self, category, key, value):
        self.db.execute("INSERT INTO objects VALUES(?,?,?) ON CONFLICT(category,key) DO UPDATE SET payload=excluded.payload",
                        (category, key, canonical(value).decode()))
        if category == "task":
            self.db.execute("INSERT INTO task_index VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET run_id=excluded.run_id,state=excluded.state,closed_at=excluded.closed_at",
                            (key, value["run_id"], value["state"], value.get("closed_at")))

    def get(self, category, key, default=None):
        row = self.db.execute("SELECT payload FROM objects WHERE category=? AND key=?", (category, key)).fetchone()
        return json.loads(row[0]) if row else default

    def all(self, category):
        return [json.loads(row[0]) for row in self.db.execute("SELECT payload FROM objects WHERE category=? ORDER BY rowid", (category,))]

    def recent(self, category, limit=256):
        values = [json.loads(row[0]) for row in self.db.execute("SELECT payload FROM objects WHERE category=? ORDER BY rowid DESC LIMIT ?", (category, limit))]
        return list(reversed(values))

    def active_tasks(self, run_ids):
        if not run_ids: return []
        query = "SELECT o.payload FROM task_index t JOIN objects o ON o.category='task' AND o.key=t.id WHERE t.closed_at IS NULL AND t.run_id IN (" + ",".join("?" for _ in run_ids) + ") ORDER BY t.rowid LIMIT 256"
        return [json.loads(row[0]) for row in self.db.execute(query, list(run_ids))]

    def latest_seq(self):
        return self.db.execute("SELECT COALESCE(MAX(seq),0) FROM events").fetchone()[0]

    def event(self, kind, actor, data, run_id="", task_id="", happened_at=None):
        previous = self.db.execute("SELECT hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        e = {"id": uid(), "run_id": run_id, "task_id": task_id, "kind": kind, "actor": actor,
             "time": time.time(), "data": data, "previous_hash": previous[0] if previous else "0" * 64}
        if happened_at is not None:
            e["data"] = {**data, "event_time": happened_at, "received_at": e["time"]}
        e["hash"] = digest(e)
        cursor = self.db.execute("INSERT INTO events(id,run_id,task_id,kind,actor,time,data,previous_hash,hash) VALUES(?,?,?,?,?,?,?,?,?)",
                               (e["id"], run_id, task_id, kind, actor, e["time"], canonical(e["data"]).decode(), e["previous_hash"], e["hash"]))
        e["seq"] = cursor.lastrowid
        return e

    def events(self, *, after=0, upto=None, run_id=None, task_id=None, limit=500, source_only=False):
        where, values = ["seq>?"], [after]
        if upto is not None:
            where.append("seq<=?"); values.append(upto)
        if run_id:
            where.append("run_id=?"); values.append(run_id)
        if task_id:
            where.append("task_id=?"); values.append(task_id)
        if source_only:
            where.append("kind NOT LIKE 'meta.%' AND kind NOT LIKE 'observer.%' AND kind NOT LIKE 'agent.heartbeat'")
        values.append(limit)
        rows = self.db.execute("SELECT * FROM events WHERE " + " AND ".join(where) + " ORDER BY seq LIMIT ?", values)
        return [{**dict(row), "data": json.loads(row["data"])} for row in rows]

    def validate_chain(self, run_id=None, *, full=False):
        """Check the global journal in a single SQLite read snapshot.

        The legacy run_id parameter never narrows the linked sequence. Every
        call reads every row. Full mode also parses and hashes the previously
        verified prefix. Both modes enforce continuity against the same
        per-Store anchor. This is not a persistent or external checkpoint.
        """
        with self.lock:
            owned = not self.db.in_transaction
            cursor = self.db.cursor()
            cursor.row_factory = None
            try:
                if owned:
                    self.db.execute("BEGIN")
                # The sequence also catches deletion of a final event before
                # the first check, including a deletion in another connection.
                sequence = cursor.execute("SELECT seq FROM sqlite_sequence WHERE name='events'").fetchone()
                cursor.execute("SELECT " + ",".join(_COLUMNS) + " FROM events ORDER BY seq")
                pending = []
                result, size, overflow = self._scan_journal(cursor, sequence, full, pending)
                cursor.close()
                if owned:
                    self.db.execute("COMMIT")
            except BaseException:
                cursor.close()
                if owned and self.db.in_transaction:
                    self.db.execute("ROLLBACK")
                raise
            # A caller-managed write transaction may still roll back. Never
            # install its provisional observations as a committed checkpoint.
            if owned and result["valid"]:
                self._verified_rows.extend(pending)
                self._verified_bytes = size
                self._verified_count = result["checked"]
                self._verified_head = result["head_sha256"]
                self._overflow_digest = overflow
            return result

    def _scan_journal(self, cursor, sequence, full, pending):
        prefix = self._verified_rows
        retained = len(prefix)
        size = self._verified_bytes
        count, previous = 0, "0" * 64
        if not full:
            # Tuple/list equality compares all columns including sequence,
            # raw JSON, actor, timestamps and both hashes. Comparing blocks
            # avoids re-decoding JSON or running Python for every old row.
            while count < retained:
                end = min(count + _PREFIX_BATCH, retained)
                rows = cursor.fetchmany(end - count)
                if rows != prefix[count:end]:
                    for row in rows:
                        if row != prefix[count]:
                            break
                        count += 1
                    return _invalid(count), None, None
                count = end
            if retained:
                previous = prefix[-1][-1]

        overflow = hashlib.sha256() if self._overflow_digest is not None else None
        for row in cursor:
            if row[0] != count + 1 or row[-2] != previous or type(row[7]) is not str:
                return _invalid(count), None, None
            if count < retained and row != prefix[count]:
                return _invalid(count), None, None
            event = dict(zip(_COLUMNS[1:-1], row[1:-1]))
            try:
                event["data"] = json.loads(event["data"])
                if digest(event) != row[-1]:
                    return _invalid(count), None, None
            except (TypeError, ValueError, RecursionError, OverflowError):
                return _invalid(count), None, None

            if count >= retained:
                if overflow is None and count < _PREFIX_ROWS:
                    # Include the tuple, owned values and list slot overhead.
                    cost = sys.getsizeof(row) + sum(map(sys.getsizeof, row)) + 16
                    if size + cost <= _PREFIX_BYTES:
                        pending.append(row)
                        size += cost
                    else:
                        overflow = hashlib.sha256()
                elif overflow is None:
                    overflow = hashlib.sha256()
                if overflow is not None:
                    # The normal event hash ignores raw JSON whitespace. Bind
                    # the original representation too, even outside the cache.
                    overflow.update(canonical(row))
            count, previous = count + 1, row[-1]
            if count == self._verified_count and self._overflow_digest is not None:
                if previous != self._verified_head or overflow.digest() != self._overflow_digest:
                    # No row-level history for the overflow. Only the exact
                    # retained prefix is certified when its suffix diverges.
                    return _invalid(retained), None, None

        if count < self._verified_count or sequence != ((count,) if count else None):
            return _invalid(count), None, None
        result = {"valid": True, "checked": count, "head_sha256": previous,
                  "scope": "application_journal_not_external_notarization"}
        return result, size, overflow.digest() if overflow is not None else None

    def close(self):
        with self.lock:
            self.db.close()
            self._verified_rows.clear()
            self._verified_bytes = 0
