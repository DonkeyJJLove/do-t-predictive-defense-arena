"""One serialization of journal data. Local, single producer, trusted SQLite.

Store writes data as UTF-8 canonical JSON. Reuse those bytes when retrieving
a complete event. Raw bytes never come from the observer, remote clients or
model output. JSON strings are always escaped by the stdlib encoder. The
offline validator re-encodes each delivered frame and verifies the byte stream.
"""
import hashlib
import json
import math
import time
from json.encoder import encode_basestring as q

from .common import uid

encode = json.JSONEncoder(ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                           allow_nan=False).encode

def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError('invalid journal time')
    return repr(value)


def source_bytes(store, run_id, after=0):
    # Same selector, ordering and bound as the original Store.events source call.
    records = store.db.execute("""SELECT actor,data,hash,id,kind,previous_hash,
        run_id,seq,task_id,time FROM events WHERE seq>? AND run_id=?
        AND kind NOT LIKE 'meta.%' AND kind NOT LIKE 'observer.%'
        AND kind NOT LIKE 'agent.heartbeat' ORDER BY seq LIMIT 10000""",(after,run_id))
    return [('{"actor":'+q(actor)+',"data":'+data+',"hash":'+q(h)+',"id":'+q(eid)
             +',"kind":'+q(kind)+',"previous_hash":'+q(previous)+',"run_id":'+q(rid)
             +',"seq":'+str(seq)+',"task_id":'+q(tid)+',"time":'+_number(at)+'}').encode()
            for actor,data,h,eid,kind,previous,rid,seq,tid,at in records]


def write_measurement(store, task, data):
    """Same event hash, SQL insert and durable transaction as Store.event.
    Encode the data field once for both the hash and the journal column.
    """
    prior = store.db.execute('SELECT hash FROM events ORDER BY seq DESC LIMIT 1').fetchone()
    previous = prior[0] if prior else '0'*64
    eid, at, tid, rid = uid(), time.time(), task['id'], task['run_id']
    encoded = encode(data)
    event = ('{"actor":"application","data":'+encoded+',"id":'+q(eid)
             +',"kind":"measurement.receipt","previous_hash":'+q(previous)+',"run_id":'+q(rid)
             +',"task_id":'+q(tid)+',"time":'+_number(at)+'}')
    h = hashlib.sha256(event.encode()).hexdigest()
    cursor = store.db.execute("""INSERT INTO events(id,run_id,task_id,kind,actor,time,data,previous_hash,hash)
        VALUES(?,?,?,?,?,?,?,?,?)""",(eid,rid,tid,'measurement.receipt','application',at,encoded,previous,h))
    return dict(id=eid, seq=cursor.lastrowid, hash=h)
