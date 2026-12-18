"""No production entry point. Run only on a temporary Git storage and output."""
import json
import os
import sys
from pathlib import Path

from . import checkpoint as cp
from .hosted import HostedReader
from .projection import need, sha, read


def exercise(reader):
    import test_mc01_prod_r2_persistent as r2
    from mc01_recovery import STATE, SNAPSHOT
    import mc01_prod_milestone as ms
    import mc01_prod_runtime as rt

    need(os.environ['GIT_ALLOW_PROTOCOL'] == 'file', 'local Git only')
    fx = r2.Persistent('test_zero_and_disabled_continuity')
    try:
        fx.setUp()
        fx.zero()
        output = fx.t.o.current()
        fx.t.svc.patrimony = reader
        head, status = fx.step('2026-12-10T00:15:00Z')  # synthetic Intake clock
        need('PATRIMONY_STORED' in status, 'census not stored')
        stored = fx.t.s.read(head)
        record = ms.compatibility(stored)[1][cp.KEY]
        need(record['observation'] == reader.acquire(), 'wrong stored census')
        again, status = fx.step('2026-12-10T00:15:00Z')
        need(again == head and 'PATRIMONY_REPLAY' in status
             and output == fx.t.o.current(), 'replay changed state or output')
        trial = cp.review_projection(stored)
        need(read(trial, sha(trial))['observation'] == record['observation'], 'CAS projection')
    finally:
        fx.doCleanups()

    # Render the same persisted record over the reviewed public Garden base.
    # No public Git ref is opened for writing, even in the fixture.
    files = {STATE: Path(os.environ['PATRIMONY_CHECKPOINT']).read_bytes(),
             SNAPSHOT: Path(os.environ['PATRIMONY_LEGACY']).read_bytes()}
    need(sha(files[STATE]) == '8ef0efc08cab144fd4103711c05b9408ad17310af37308ea0f795ef2d6f6a328'
         and sha(files[SNAPSHOT]) == 'f04ec110540309dff93d9f374d72bba109f31cac9fc7118ec66848939a94b45f',
         'public base mismatch')
    base, state = ms.compatibility(files)
    need(cp.KEY not in state, 'unexpected existing census')
    state[cp.KEY] = record
    candidate = ms.pack(base, state)
    need(candidate[SNAPSHOT] == files[SNAPSHOT]
         and rt.consumer_state(candidate) == rt.consumer_state(files), 'legacy changed')
    raw = cp.review_projection(candidate)
    doc = read(raw, sha(raw))
    need(doc['observation'] == record['observation'] and not doc['publication_authorized']
         and doc['credit_delta'] == 0, 'unqualified projection')
    return raw


if __name__ == '__main__':
    try:
        result = exercise(HostedReader(os.environ))
        with Path(sys.argv[1]).open('xb') as f:
            f.write(result)
        print('PATRIMONY_CAS_REPLAY_PASS projection=' + sha(result))
        print('PATRIMONY_REVIEW_METRICS ' + json.dumps(json.loads(result)['observation']['metrics'], sort_keys=True))
    except Exception:
        raise SystemExit('PATRIMONY_CAS_REVIEW_HOLD') from None
