"""Explicit recovery of inactive local DSH owners; never inferred from age."""
import contextlib,fcntl,hashlib,io,json,os,subprocess,tarfile,uuid
from pathlib import Path
from factory_team import TeamError,external_reservations,folder,main_repo,now,read

SESSION_LOG_GLOBS=('*/*/session.v3.jsonl.zstd','*/*/session.v4.jsonl.zstd')

def session_headers(root):
    result={}
    # Un directorio de sesión puede conservar v3 y v4 tras la migración de DSH;
    # la identidad coincide entre formatos y el último patrón (v4) gana.
    latest={}
    for pattern in SESSION_LOG_GLOBS:
        for path in Path(root).glob(pattern):latest[path.parent]=path
    for path in sorted(latest.values(),key=lambda p:p.parent.name):
        process=subprocess.Popen(['zstd','-dc',str(path)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
        try:
            header=json.loads(process.stdout.readline())
            if header.get('type')!='session' or not isinstance(header.get('id'),str):raise ValueError('cabecera inválida')
            if header['id'] in result:raise TeamError('Identidad de sesión duplicada; conserva las reservas: '+header['id'])
            result[header['id']]={'path':path,'parent':header.get('parentSession')}
        except (ValueError,KeyError) as e:raise TeamError('Registro de sesión ilegible; no se pueden verificar descendientes: '+str(path)) from e
        finally:process.stdout.close();process.terminate();process.wait()
    return result

def owner_sessions(work_id,headers):
    ids={sid for sid in headers if work_id.startswith('s-'+hashlib.sha256(sid.encode()).hexdigest()[:16]+'-')}
    if len(ids)!=1:raise TeamError('Propietario de sesión no identificado de forma única.')
    while True:
        children={sid for sid,h in headers.items() if h['parent'] in ids}-ids
        if not children:return ids
        ids.update(children)

@contextlib.contextmanager
def session_leases(ids,headers,verified_idle=()):
    verified_idle=set(verified_idle)
    with contextlib.ExitStack() as stack:
        for sid in sorted(ids):
            lock=headers[sid]['path'].parent/'session.lock'
            if lock.is_symlink() or not lock.is_file():raise TeamError('Falta lease verificable: '+sid)
            file=stack.enter_context(lock.open('r+'))
            try:fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                if sid not in verified_idle:raise TeamError('La sesión o un descendiente sigue cargado/activo; requiere confirmación inactiva del runtime: '+sid)
            held=os.fstat(file.fileno());current=lock.stat()
            if (held.st_dev,held.st_ino)!=(current.st_dev,current.st_ino):raise TeamError('Cambió el lease durante la comprobación.')
        yield

def active_cwd(repo):
    base=str(Path(repo).resolve())
    for process in Path('/proc').iterdir():
        if not process.name.isdigit() or int(process.name)==os.getpid():continue
        try:
            if process.stat().st_uid!=os.getuid():continue
            cwd=os.readlink(process/'cwd')
            if cwd==base or cwd.startswith(base+'/'):return int(process.name)
        except (FileNotFoundError,ProcessLookupError,PermissionError):continue
    return None

def snapshot(repo,dest):
    def git(*args):return subprocess.check_output(['git','-C',str(repo),*args])
    dest.mkdir(parents=True)
    (dest/'staged.patch').write_bytes(git('diff','--cached','--binary'))
    (dest/'working.patch').write_bytes(git('diff','--binary'))
    files=set(git('diff','--name-only','-z','HEAD').split(b'\0'))|set(git('ls-files','--others','--exclude-standard','-z').split(b'\0'))
    manifest=[];total=0
    with tarfile.open(dest/'files.tar.gz','w:gz',dereference=False) as archive:
        for raw in sorted(files):
            if not raw:continue
            name=os.fsdecode(raw)
            if name=='.software-factory' or name.startswith('.software-factory/'):continue
            path=Path(repo)/name
            if path.is_symlink():
                link=os.readlink(path);info=tarfile.TarInfo(name);info.type=tarfile.SYMTYPE;info.linkname=link;archive.addfile(info);manifest.append({'path':name,'symlink':link})
            elif path.is_file():
                if path.stat().st_size+total>64*1024*1024:raise TeamError('WIP supera 64 MiB; conservar reserva para respaldo específico.')
                data=path.read_bytes();total+=len(data);info=tarfile.TarInfo(name);info.size=len(data);info.mode=path.stat().st_mode&0o777;archive.addfile(info,io.BytesIO(data));manifest.append({'path':name,'sha256':hashlib.sha256(data).hexdigest()})
            elif not path.exists():manifest.append({'path':name,'deleted':True})
            else:raise TeamError('Archivo especial sin respaldo seguro: '+name)
    for item in manifest:
        path=Path(repo)/item['path']
        if 'sha256' in item and hashlib.sha256(path.read_bytes()).hexdigest()!=item['sha256']:raise TeamError('WIP cambió durante el respaldo.')
        if 'symlink' in item and os.readlink(path)!=item['symlink']:raise TeamError('Cambió enlace durante respaldo.')
        if item.get('deleted') and (path.exists() or path.is_symlink()):raise TeamError('Reapareció un archivo durante el respaldo.')
    result={'head':git('rev-parse','HEAD').decode().strip(),'branch':git('branch','--show-current').decode().strip(),'files':manifest,'bytes':total}
    (dest/'snapshot.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');return result

def recover(repo,reason,session_root=None,*,actor='',verified_idle_sessions=()):
    if not reason:raise TeamError('Recuperación requiere autorización explícita y motivo.')
    import factory as f
    repo=main_repo(repo);headers=session_headers(session_root or Path.home()/'.dsh/sessions')
    directory=folder(repo);directory.mkdir(parents=True,exist_ok=True)
    with (directory/'recovery.lock').open('a') as batchlock,(directory/'registry.lock').open('a') as teamlock:
        try:
            fcntl.flock(batchlock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            fcntl.flock(teamlock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise TeamError('Ya hay una recuperación en curso.')
        rows=external_reservations(repo);archive=directory/'recoveries'/uuid.uuid4().hex;archive.mkdir(parents=True)
        states=__import__('factory_team').all_states(repo)
        managed={task['work_id'] for state in states if (not actor or state.get('owner')==actor) and not state.get('closed') for task in state.get('tasks',[]) if task.get('work_id')}
        verified_idle=set(verified_idle_sessions)
        # Capture every marker before end-work may clear a duplicate in the principal.
        (archive/'owners.json').write_text(json.dumps([{**r,'owner':json.loads((Path(r['repo'])/'.software-factory/owner.json').read_text())} for r in rows],ensure_ascii=False,indent=2))
        result={'at':now(),'reason':reason,'archive':str(archive),'closed':[],'blocked':[],'preserved_duplicates':[]}
        for index,row in enumerate(sorted(rows,key=lambda r:r['repo']==str(repo))):
            checkout=Path(row['repo']);owner=checkout/'.software-factory/owner.json'
            if not owner.exists():result['preserved_duplicates'].append(row);continue
            try:
                if row['work_id'] in managed:raise TeamError('Reserva del equipo actual; usa reconcile/resume-task, no recuperación de reservas antiguas.')
                ids=owner_sessions(row['work_id'],headers)
                with session_leases(ids,headers,verified_idle),f.workspace_lock(checkout):
                    current=json.loads(owner.read_text())
                    if current.get('work_id')!=row['work_id']:raise TeamError('Cambió el propietario; vuelve a inspeccionar.')
                    pid=active_cwd(checkout)
                    if pid:raise TeamError('Proceso con cwd dentro del checkout: '+str(pid))
                    control=checkout/'.software-factory/work'/row['work_id']
                    if f._evaluation_active(control):raise TeamError('Evaluación activa.')
                    snap=snapshot(checkout,archive/str(index))
                    token=f.WORK_ID.set(row['work_id'])
                    try:
                        with contextlib.redirect_stdout(io.StringIO()):f.end_work(checkout,lock_held=True)
                    finally:f.WORK_ID.reset(token)
                    for managed_state in states:
                        task=next((item for item in managed_state.get('tasks',[]) if item.get('work_id')==row['work_id']),None)
                        if not task:continue
                        owner_id=managed_state['owner']
                        import factory_team as team
                        state_dir=team.state_folder(repo,owner_id)
                        if state_dir==folder(repo):
                            current=managed_state;recovered=team.task_of(current,task['id'])
                            current['paused']=True
                            current['pause_reason']='Reserva recuperada por otra sesión autorizada; WIP y evidencia respaldados.'
                            if recovered['status']!='integrated':recovered.update(status='interrupted',stage='interrupted',activation_settled=True,note='Reserva transferida con respaldo; inspecciona el archivo antes de reanudar.',updated_at=now())
                            team.save(state_dir,current,'reservation-recovered',recovered['id'])
                        else:
                            with team.transaction(repo,owner_id) as (current,state_dir):
                                recovered=team.task_of(current,task['id'])
                                current['paused']=True
                                current['pause_reason']='Reserva recuperada por otra sesión autorizada; WIP y evidencia respaldados.'
                                if recovered['status']!='integrated':recovered.update(status='interrupted',stage='interrupted',activation_settled=True,note='Reserva transferida con respaldo; inspecciona el archivo antes de reanudar.',updated_at=now())
                                team.save(state_dir,current,'reservation-recovered',recovered['id'])
                    result['closed'].append({**row,'snapshot':str(archive/str(index)),'wip_files':len(snap['files'])})
            except (TeamError,f.FactoryError,OSError,ValueError,subprocess.SubprocessError) as e:result['blocked'].append({**row,'reason':str(e)})
            (archive/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
        (archive/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
        return result
