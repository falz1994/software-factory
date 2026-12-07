"""FIFO for the single verification slot. The OS lock remains authoritative."""
import contextlib
import fcntl
import json
import os
import uuid
from pathlib import Path

@contextlib.contextmanager
def ledger(repo):
    import factory_team as team
    directory=team.folder(repo);directory.mkdir(parents=True,exist_ok=True)
    with (directory/'verification-queue.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        path=directory/'verification.json'
        data=json.loads(path.read_text()) if path.exists() else {'version':1,'active':None,'waiting':[]}
        if data.get('version')!=1:raise team.TeamError('Cola de verificación ilegible; conserva evidencia.')
        eligible={t['work_id'] for state in team.all_states(repo) for t in state.get('tasks',[]) if t['status'] in ('starting','working','blocked','interrupted','integrating')}
        data['waiting']=[row for row in data['waiting'] if row['work_id'] in eligible]
        yield data
        pending=path.with_suffix('.'+uuid.uuid4().hex+'.tmp');pending.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n');os.replace(pending,path)

def snapshot(repo):
    import factory_team as team
    path=team.folder(repo)/'verification.json'
    data=json.loads(path.read_text()) if path.exists() else {'version':1,'active':None,'waiting':[]}
    eligible={t['work_id'] for state in team.all_states(repo) for t in state.get('tasks',[]) if t['status'] in ('starting','working','blocked','interrupted','integrating')}
    data['waiting']=[row for row in data['waiting'] if row['work_id'] in eligible]
    lockpath=team.folder(repo)/'verification.lock'
    if lockpath.exists():
        with lockpath.open('r') as lock:
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                data['active']=None
            except BlockingIOError:
                if not data.get('active'):data['active']={'work_id':None,'note':'Lock ocupado; propietario no registrado.'}
    return data

@contextlib.contextmanager
def slot(repo,work_id):
    import factory_team as team
    directory=team.folder(repo)
    with (directory/'verification.lock').open('a') as lock:
        acquired=True
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:acquired=False
        waiting=False
        with ledger(repo) as queue:
            # Existing waiters get the next turn before another stage can leapfrog.
            waiting=not acquired or bool(queue['waiting'] and queue['waiting'][0]['work_id']!=work_id)
            if waiting:
                if not any(row['work_id']==work_id for row in queue['waiting']):queue['waiting'].append({'work_id':work_id,'since':team.now()})
            else:
                queue['waiting']=[row for row in queue['waiting'] if row['work_id']!=work_id]
                queue['active']={'work_id':work_id,'pid':os.getpid(),'since':team.now()}
        if waiting:
            with ledger(repo) as queue:
                for row in queue['waiting']:
                    if row['work_id']==work_id:row['dispatched']=False
            raise team.TeamError('Otra verificación de equipo está activa o tiene prioridad; registrado en cola FIFO. El orquestador reanuda al liberarse, sin sondeos.')
        try:yield
        finally:
            with ledger(repo) as queue:
                fcntl.flock(lock,fcntl.LOCK_UN)
                queue['active']=None
