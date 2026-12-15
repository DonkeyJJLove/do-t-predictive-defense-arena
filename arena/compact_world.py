"""Private local document trial. The local producer is trusted, the wire is
not an authentication mechanism. Reuse never grants publication rights.
Every call acquires the SQLite write lock and emits a new receipt.
"""
import hashlib
import json
from operator import itemgetter
from dataclasses import dataclass, replace
import time

from .certified_observation import CertifiedWorld, CertificateError, FULL_QUERIES, _projected_values
from .common import APIError, digest
from .stored_frames import encode, write_measurement

clock = time.process_time_ns
wall = time.perf_counter_ns
SCHEMA = 'arena.compact-observation/v2'

@dataclass(frozen=True, slots=True)
class Base:
    run_id: str
    task_id: str
    candidate_hash: str
    queries: tuple
    revision: tuple
    scope: str
    cert: str
    values: str
    raw: str
    id: str
    seq: int
    receipt_hash: str
    deadline: float
    visible_at: float
    retained_rows: int
    checked: float

# Keep the counter schema of CertifiedWorld.observation_stats. Sum each
# column in ledger order, including the floating-point wall-time column.
_STATS = {key: itemgetter(key) for key in (
    "rows_read", "actual_source_rows", "actual_scope_task_reads", "read_receipt_rows", "output_receipt_rows",
    "authorization_reads_from_task_row", "source_row_lookups", "source_lookup_misses", "metadata_rows",
    "metadata_statements", "journal_rows", "journal_read_rows", "journal_write_rows", "filesystem_checks",
    "full_reads", "cache_hits", "invalidations", "cpu_ns", "wall_ms", "source_acquisition_cpu_ns",
    "reconstruction_cpu_ns", "serialization_cpu_ns", "journal_cpu_ns", "commit_cpu_ns")}


def _export_row(row):
    # The receipt, certificate and cost fields are immutable scalar values.
    # Each public result owns its lists, dictionaries and nested JSON rows.
    result = row.copy()
    result["certificate"] = row["certificate"].copy()
    result["cost"] = row["cost"].copy()
    if row["measurement"] is not None:
        result["measurement"] = json.loads(row["measurement"])
        result["scope"] = json.loads(row["scope"])
    return result


class CompactWorld(CertifiedWorld):
    def __init__(self, path, conditional_reuse=False, *, cache_limit=64, ledger_limit=8192):
        super().__init__(path, conditional_reuse, cache_limit=cache_limit, ledger_limit=ledger_limit)
        # One additional reference per retained receipt, bounded by the same
        # ledger_limit. Never drop earlier entries on a restore or task close.
        self._ledger_by_run = {}

    def _rows(self, run_id):
        return self._ledger if run_id is None else self._ledger_by_run.get(run_id, ())

    def _active(self):
        # Only runs owning open tasks can contribute. Preserve the final
        # active_tasks selection and order, including its 256-task limit.
        # These lookups occur on the same connection under the caller's lock.
        rows = self.store.db.execute(
            "SELECT DISTINCT run_id FROM task_index WHERE closed_at IS NULL")
        runs = {}
        for (rid,) in rows:
            run = self.store.get("run", rid)
            if run is not None and run.get("id") == rid and run["status"] == "running":
                runs[rid] = run
        return [(task, runs[task["run_id"]]) for task in self.store.active_tasks(runs)]

    def evidence(self, body):
        if type(body) is not dict:
            raise APIError(400, 'measurement_body_required')
        q = body.get('queries', [])
        tid = body.get('task_id','')
        if (type(q) is not list or len(q) > 3 or type(tid) is not str
                or any(type(v) is not str or v not in FULL_QUERIES for v in q)):
            raise APIError(400,'bounded_measurements_required')
        with self.store.lock:
            try:
                if len(self._ledger) >= self.ledger_limit:
                    raise CertificateError('acquisition_ledger_capacity_reached')
                return self._capture(body, tid, tuple(q))
            except BaseException:
                self._cache.clear()
                self._failed_acquisitions += 1
                raise

    def _capture(self, body, tid, query):
        start, startwall = clock(), wall()
        cost = dict.fromkeys(('actual_source_rows','actual_scope_task_reads','read_receipt_rows',
          'output_receipt_rows','authorization_reads_from_task_row','source_row_lookups',
          'source_lookup_misses','metadata_rows','metadata_statements','filesystem_checks',
          'invalidations','reconstruction_cpu_ns','source_acquisition_cpu_ns',
          'serialization_cpu_ns','base_lookup_cpu_ns','journal_read_rows'), 0)
        cost['queries'] = len(query)
        with self.store.tx():
            validate = clock()
            self._check_connection(cost)
            certificate = self._read_certificate(cost)
            revision = tuple(certificate.items())
            base = self._cache.get(tid)
            checked = time.time()
            reuse = bool(self.conditional_reuse and base and base.task_id == tid
                         and query == base.queries and base.revision == revision
                         and base.checked <= checked and self._entry_time_allows(base, checked))
            cost['certificate_cpu_ns'] = clock() - validate
            if reuse:
                before = clock()
                prior = self.store.db.execute('SELECT hash FROM events WHERE seq=? AND id=?',
                                              (base.seq, base.id)).fetchone()
                cost['journal_read_rows'] += int(prior is not None)
                if prior is None or prior[0] != base.receipt_hash:
                    raise CertificateError('missing_current_base_receipt')
                checked = time.time()
                reuse = base.checked <= checked and self._entry_time_allows(base, checked)
                cost['base_lookup_cpu_ns'] = clock() - before
            if reuse:
                task = {'id':tid, 'run_id':base.run_id}
                scope_json = raw_json = None
                projected = {'complete': True}
                candidate, deadline, visible = base.candidate_hash, base.deadline, base.visible_at
                sh, ch, vh, rh = base.scope, base.cert, base.values, base.raw
                eligible = True
            else:
                if self._cache.pop(tid, None) is not None:
                    cost['invalidations'] += 1
                stamp = clock()
                task = self._object('task', tid, cost)
                if task is None:
                    raise APIError(404,'task_not_found')
                if task['id'] != tid:
                    raise CertificateError('task_identity_mismatch')
                deadline = task['contract']['deadline']
                visible = task.get('evidence_visible_at', 0)
                raw = self._fresh_values(task, query, time.time(), cost)
                checked = time.time()
                eligible = (len(query) == 3 and set(query) == set(FULL_QUERIES)
                            and raw['complete'] is True and self._time_and_lifecycle_allow(task, checked))
                cost['source_acquisition_cpu_ns'] = clock()-stamp
                stamp = clock()
                scope = self._scope(task, query)
                candidate = scope['candidate_hash']
                projected = _projected_values(raw)
                # Reuse the canonical text needed for both digests as the
                # immutable ledger payload. No alias to the returned frame.
                scope_json, raw_json = encode(scope), encode(raw)
                sh = hashlib.sha256(scope_json.encode()).hexdigest()
                rh = hashlib.sha256(raw_json.encode()).hexdigest()
                ch, vh = digest(certificate), digest(projected)
                cost['serialization_cpu_ns'] = clock()-stamp
            if 'candidate_hash' in body and body['candidate_hash'] != candidate:
                raise APIError(409,'measurement_scope_candidate_mismatch')
            cutoff = self.store.latest_seq()
            cost['journal_read_rows'] += 1 + int(cutoff > 0)
            cost['journal_rows'] = cost['journal_read_rows']
            cost['journal_write_rows'] = 1
            cost['rows_read'] = cost['actual_source_rows'] + cost['metadata_rows'] + cost['journal_read_rows']
            cost['full_reads'], cost['cache_hits'] = int(not reuse), int(reuse)
            binding = dict(queries=list(query), scope=sh, cert=ch, values=vh, eligible=eligible,
                           checked=checked, deadline=deadline, visible=visible, mode='ref' if reuse else 'full')
            if reuse:
                binding.update(base_id=base.id, base_seq=base.seq, base_hash=base.receipt_hash)
            stamp = clock()
            event = write_measurement(self.store, task, {
                'queries': list(query), 'source_cutoff': cutoff, 'complete': projected['complete'],
                'binding': binding, 'raw_sha256': rh, 'cost': {k:cost[k] for k in
                    ('rows_read','actual_source_rows','metadata_rows','journal_read_rows')}})
            cost['journal_cpu_ns'] = clock()-stamp
            self._check_connection(cost)
            stamp = clock()
        cost['commit_cpu_ns'] = clock()-stamp
        binding['receipt_hash'] = event['hash']
        if not reuse:
            binding.update(base_id=event['id'], base_seq=event['seq'], base_hash=event['hash'])
            if self.conditional_reuse and eligible:
                self._cache[tid] = Base(task['run_id'],tid,candidate,query,revision,sh,ch,vh,rh,
                    event['id'],event['seq'],event['hash'],deadline,visible,
                    len(raw['reads'])+len(raw['outputs'])+1,checked)
                while len(self._cache) > self.cache_limit:
                    self._cache.popitem(last=False)
                    self._evicted_entries += 1
        else:
            self._cache[tid] = replace(base, checked=checked)
            self._cache.move_to_end(tid)
        projected.update(candidate_hash=candidate, source_cutoff=cutoff)
        frame = dict(id=event['id'], seq=event['seq'], task_id=tid, actor='application',
                     kind='evidence.measured', data=projected, binding=binding)
        row = dict(task_id=tid,run_id=task['run_id'],receipt_id=event['id'],
            receipt_seq=event['seq'],receipt_hash=event['hash'],certificate=certificate,
            scope=scope_json,measurement=raw_json,cost=cost)
        self._ledger.append(row)
        self._ledger_by_run.setdefault(task['run_id'], []).append(row)
        cost['cpu_ns'], cost['wall_ms'] = clock()-start,(wall()-startwall)/1e6
        return dict(frame=frame, receipt_seq=event['seq'], cost=cost.copy())

    def acquisition_ledger(self, run_id=None, task_id=None):
        with self.store.lock:
            return [_export_row(row) for row in self._rows(run_id)
                    if task_id is None or row["task_id"] == task_id]

    def observation_stats(self, run_id=None):
        with self.store.lock:
            costs = [row["cost"] for row in self._rows(run_id)]
            entries = [e for e in self._cache.values() if run_id is None or e.run_id == run_id]
            return {"acquisitions": len(costs),
                    "counters": {key: sum(map(get, costs)) for key, get in _STATS.items()},
                    "retained_cache_tasks": len(entries),
                    "retained_cache_rows": sum(e.retained_rows for e in entries),
                    "adapter_failed_acquisitions": self._failed_acquisitions,
                    "adapter_released_entries": self._released_entries,
                    "adapter_evicted_entries": self._evicted_entries}

    def export(self, run_id):
        result = super().export(run_id)
        ledger = result['certified_observation']
        ledger['schema'] = SCHEMA
        for key in ('certificate_cpu_ns','base_lookup_cpu_ns'):
            ledger['counters'][key] = sum(v['cost'][key] for v in ledger['acquisitions'])
        return result

