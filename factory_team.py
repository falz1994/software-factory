#!/usr/bin/env python3
"""Persistent, cooperative reservations for one-session Software Factory teams.

The DSH plugin owns native child lifecycle. This module never launches LLMs,
reclaims leases by age, or deploys. Its stdin/stdout bridge uses structured JSON.
"""
from __future__ import annotations
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import uuid

# Helpers imported by the stdin bridge must share its exception and lock types.
if __name__=='__main__':sys.modules.setdefault('factory_team',sys.modules[__name__])

class TeamError(RuntimeError): pass

HELD = {'starting', 'working', 'blocked', 'interrupted', 'ready', 'integrating'}
OCCUPIED = {'starting', 'working', 'blocked', 'interrupted'}

def occupies(task):return task['status'] in OCCUPIED or (task['status'] in ('ready','integrating') and not task.get('activation_settled',False))

def now(): return dt.datetime.now(dt.timezone.utc).isoformat()
def git(repo, *args, timeout=60):
    try:p = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as error:raise TeamError('Git excedió el tiempo permitido; conserva el estado y diagnostica: '+str(args[0])) from error
    if p.returncode: raise TeamError(p.stderr.strip() or 'Git falló')
    return p.stdout.strip()
def main_repo(repo):
    return Path(git(repo, 'rev-parse', '--path-format=absolute', '--git-common-dir')).parent.resolve()
def folder(repo): return main_repo(repo) / '.software-factory/orchestration'
def session_folder(repo,actor):
    if not isinstance(actor,str) or not actor:raise TeamError('Falta identidad de sesión.')
    key=hashlib.sha256(actor.encode()).hexdigest()
    return folder(repo)/'sessions'/key
def state_folder(repo,actor):
    legacy=folder(repo)/'state.json'
    if legacy.exists():
        try:
            if json.loads(legacy.read_text()).get('owner')==actor:return folder(repo)
        except (ValueError,AttributeError):raise TeamError('Registro de equipo ilegible; recuperar, no reiniciar.')
    return session_folder(repo,actor)
def read(repo,actor=None):
    root=folder(repo)
    legacy=root/'state.json'
    if actor is not None:
        path=session_folder(repo,actor)/'state.json'
        if not path.exists():
            # Read v27's single-team layout for the original owner only.
            if legacy.exists():
                try:
                    old=json.loads(legacy.read_text())
                    if old.get('owner')==actor:path=legacy
                except (ValueError,AttributeError):pass
    elif legacy.exists():
        path=legacy
    else:
        paths=sorted((root/'sessions').glob('*/state.json')) if (root/'sessions').exists() else []
        if len(paths)!=1:return None
        path=paths[0]
    if not path.exists(): return None
    try:
        state = json.loads(path.read_text())
        if state['version'] != 1: raise ValueError('versión')
        return state
    except (ValueError, KeyError, TypeError) as e: raise TeamError('Registro de equipo ilegible; recuperar, no reiniciar.') from e

def all_states(repo):
    root=folder(repo);paths=[]
    if (root/'state.json').exists():paths.append(root/'state.json')
    sessions=root/'sessions'
    if sessions.exists():paths.extend(sorted(sessions.glob('*/state.json')))
    states=[]
    for path in paths:
        try:
            state=json.loads(path.read_text())
            if state.get('version')!=1:raise ValueError('versión')
            states.append(state)
        except (ValueError,KeyError,TypeError,AttributeError) as e:raise TeamError('Registro de equipo ilegible; recuperar, no reiniciar.') from e
    return states

@contextlib.contextmanager
def transaction(repo, actor, *, create=False):
    directory = state_folder(repo,actor)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / 'registry.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = read(repo,actor)
        if state and state['owner'] != actor and not (create and state.get('closed')): raise TeamError('El equipo pertenece a otra sesión; solo status es de lectura compartida.')
        if not state and not create:
            if any(s.get('owner')!=actor and not s.get('closed') for s in all_states(repo)):raise TeamError('El equipo de otra sesión está aislado; esta sesión debe crear su propio plan.')
            raise TeamError('Falta el plan de equipo.')
        yield state, directory

def save(directory, state, event, task=None):
    state['revision'] += 1; state['updated_at'] = now()
    stamp = f"{state['revision']:06d}-{uuid.uuid4().hex}"
    history = directory / 'history'; history.mkdir(exist_ok=True)
    data = json.dumps(state, ensure_ascii=False, indent=2) + '\n'
    (history / (stamp + '.json')).write_text(data)
    pending = directory / (stamp + '.tmp'); pending.write_text(data); os.replace(pending, directory / 'state.json')
    with (directory / 'events.jsonl').open('a') as log:
        log.write(json.dumps({'at':state['updated_at'], 'revision':state['revision'], 'event':event, 'task':task}, ensure_ascii=False)+'\n')

def path_spec(value):
    if not isinstance(value, str) or not value or '\\' in value or any(c in value for c in '*?['):
        raise TeamError('Rutas exactas o directorios con / final, sin globs.')
    p = PurePosixPath(value)
    if p.is_absolute() or '..' in p.parts or '.' == value or p.as_posix() != value.rstrip('/') or p.parts[0] in ('.git', '.software-factory'):
        raise TeamError('Ruta relativa inválida o de control: '+value)
    return value

def overlaps(a, b):
    return a.rstrip('/') == b.rstrip('/') or (a.endswith('/') and b.startswith(a)) or (b.endswith('/') and a.startswith(b))
def covered(path, specs): return any(path == x or (x.endswith('/') and path.startswith(x)) for x in specs)
def conflicts(a, b):
    reasons = []
    for x in a['write_paths']:
        for y in b['write_paths'] + b['read_paths']:
            if overlaps(x,y): reasons.append('archivo: '+x+' / '+y)
    for x in a['read_paths']:
        for y in b['write_paths']:
            if overlaps(x,y): reasons.append('dependencia: '+x+' / '+y)
    for x in a['resources']:
        for y in b['resources']:
            if x['name'] == y['name'] and 'write' in (x['mode'],y['mode']): reasons.append('recurso: '+x['name'])
    return sorted(set(reasons))

def validate_task(task):
    if not isinstance(task,dict) or not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', str(task.get('id',''))): raise TeamError('ID de pendiente inválido.')
    for key in ('title','analysis'):
        if not isinstance(task.get(key),str) or not task[key].strip(): raise TeamError('Falta '+key+' y análisis de dependencias del pendiente.')
    for key in ('write_paths','read_paths','depends_on','resources'):
        if not isinstance(task.get(key),list): raise TeamError('Falta lista '+key)
    if not task['write_paths']: raise TeamError('Declara qué archivos modificará el pendiente.')
    for x in task['write_paths']+task['read_paths']: path_spec(x)
    integration=task.get('integration_paths',[])
    if not isinstance(integration,list):raise TeamError('integration_paths requiere lista de documentos.')
    for x in integration:
        path_spec(x)
        if not x.endswith('.md') or Path(x).name.upper() in ('AGENTS.MD','CLAUDE.MD','SKILL.MD'):raise TeamError('integration_paths solo admite documentación de entrega, no instrucciones/código.')
    if not task['resources']: raise TeamError('Declara recursos/dominios compartidos, incluso cuando no se modifican.')
    for item in task['resources']:
        if not isinstance(item,dict) or not isinstance(item.get('name'),str) or not item['name'].strip() or item.get('mode') not in ('read','write'): raise TeamError('Recurso requiere name y mode read/write.')
    commands=task.get('dev_commands',[])
    if not isinstance(commands,list) or any(not isinstance(c,list) or not c or any(not isinstance(w,str) or not w for w in c) for c in commands):raise TeamError('dev_commands requiere listas argv exactas.')
    # Validar la forma contra el guard del ejecutor: declarar argv que nunca puede
    # pasar obliga a un ciclo bloqueado→amend→resume completo (lecciones v29 y P363
    # del 2026-12-05). Vale para todo plan, con o sin reserva aún creada.
    for argv in commands:
        # La orden debe poder invocarse EXACTAMENTE como se declara: tokens sin
        # espacios (el guard los tokeniza igual) o la forma ["bash","-c","<orden
        # completa>"], que el ejecutor escribe entre comillas. Las formas rotas
        # (p. ej. ["bash","-c","cd","backend","&&",...]) tokenizan distinto a como
        # se declaran y obligan al ciclo bloqueado→amend→resume.
        if not (all(' ' not in w for w in argv) or (len(argv)==3 and argv[0]=='bash' and argv[1]=='-c')):
            raise TeamError('dev_commands: cada entrada debe ser argv ejecutable tal cual (tokens sin espacios) o exactamente ["bash","-c","<orden completa entre comillas>"]: '+str(argv))
        for word in argv:
            if word in ('cd','&&','||',';','|','&'):
                raise TeamError('dev_commands: el guard del ejecutor rechaza composición de shell y cd como tokens propios; declara la orden completa como un solo token entre comillas (p. ej. ["bash","-c","cd backend && npx prisma generate"]): '+str(argv))
            if word.startswith('../') or word=='..':
                raise TeamError('dev_commands: el guard rechaza rutas ../; usa rutas relativas dentro del checkout (p. ej. --cache .software-factory/npm-cache): '+word)
        if 'FACTORY_ALLOW_RETRY=' in ' '.join(argv):
            raise TeamError('dev_commands: no declare FACTORY_ALLOW_RETRY; use amend authorize_reevaluate para autorizar la reevaluación de un solo uso.')
    if task.get('repo'):
        for argv in commands:
            for word in argv:
                if ('/checkouts/' in word or '.software-factory/orchestration' in word) and task['repo'] not in word:
                    raise TeamError('dev_commands: el token menciona checkouts ajenos y el guard lo rechazará; los comandos propios deben incluir el checkout exacto ('+task['repo']+'): '+word)
    contract = task.get('contract')
    if not isinstance(contract,dict) or contract.get('planning_version') != 20: raise TeamError('Cada pendiente necesita contrato funcional/documental v20.')
    if contract.get('preservation_mode')=='light' and any(x not in contract.get('light_paths',[]) for x in integration):raise TeamError('Los documentos de integración de modo light deben estar previstos en light_paths.')
    import factory as f
    with tempfile.NamedTemporaryFile(mode='w',suffix='.json') as temp:
        json.dump(contract,temp); temp.flush()
        try: f.load_contract(Path.cwd(),Path(temp.name))
        except f.FactoryError as e: raise TeamError(str(e)) from e

def task_of(state, ident):
    for t in state['tasks']:
        if t['id'] == ident: return t
    raise TeamError('Pendiente no registrado: '+str(ident))

def external_reservations(repo, allowed=()):
    # No inferred ownership: opaque work in another session is conservatively held.
    raw=subprocess.check_output(['git','-C',str(repo),'worktree','list','--porcelain','-z'])
    owners=[]
    for value in raw.split(b'\0'):
        if not value.startswith(b'worktree '):continue
        checkout=Path(os.fsdecode(value[9:]));path=checkout/'.software-factory/owner.json'
        if not path.exists():continue
        try:owner=json.loads(path.read_text())['work_id']
        except (ValueError,KeyError,TypeError):raise TeamError('Reserva externa ilegible: '+str(checkout))
        if owner not in allowed:owners.append({'repo':str(checkout),'work_id':owner})
    return owners

def inspect_reservations(repo):
    import factory as f
    rows=external_reservations(repo)
    for row in rows:
        checkout=Path(row['repo']);control=checkout/'.software-factory/work'/row['work_id']
        row['has_work']=control.is_dir()
        row['dirty']=bool(git(checkout,'status','--porcelain','--untracked-files=all','--','.',':(exclude).software-factory'))
        row['evaluation_active']=f._evaluation_active(control)
        row['recommendation']='Verificar actividad del propietario y cerrar con end-work conservando evidencia. La edad no demuestra abandono.'
    return {'reservations':rows,'note':'Diagnóstico sin liberar reservas. gc no cierra recursivamente trabajos con evidencia.'}

def close_reservation(repo,target,work_id,reason):
    if not reason:raise TeamError('Cerrar una reserva requiere motivo autorizado.')
    rows=external_reservations(repo)
    if not any(Path(r['repo']).resolve()==Path(target).resolve() and r['work_id']==work_id for r in rows):raise TeamError('Reserva registrada no coincide; vuelve a inspeccionar.')
    import factory as f
    checkout=Path(target).resolve()
    if git(checkout,'status','--porcelain','--untracked-files=all','--','.',':(exclude).software-factory'):raise TeamError('La reserva tiene cambios sin commit; su dueño debe preservarlos antes del cierre.')
    token=f.WORK_ID.set(work_id)
    try:
        with contextlib.redirect_stdout(sys.stderr):f.end_work(checkout)
    except f.FactoryError as e:raise TeamError(str(e)) from e
    finally:f.WORK_ID.reset(token)
    directory=folder(repo);directory.mkdir(parents=True,exist_ok=True)
    with (directory/'maintenance.jsonl').open('a') as out:out.write(json.dumps({'at':now(),'repo':str(checkout),'work_id':work_id,'reason':reason},ensure_ascii=False)+'\n')
    return {'closed':work_id,'repo':str(checkout),'evidence_preserved':True}

def required_files_of_contract(contract):
    """Archivos que las pruebas del contrato exigen existir (test -f X): si
    review_paths no los asigna, factory.py bloquea estimate/evaluate con
    'review_paths incompleto o ajeno' después de implementar (lección P329)."""
    files=set()
    for t in contract.get('tasks',[]):
        for argv in t.get('pruebas') or []:
            text=' '.join(argv if isinstance(argv,list) else [str(argv)])
            for m in re.finditer(r'\btest\s+-f\s+([^\s\'"]+)',text):
                files.add(m.group(1))
    return files

def check_contract_consistency(task):
    contract=task['contract'];tasks=contract.get('tasks',[])
    if not any('review_paths' in t for t in tasks):return
    required=required_files_of_contract(contract)
    assigned={p for t in tasks for p in t.get('review_paths',[])}
    missing=sorted(required-assigned)
    if missing:raise TeamError('Contrato inconsistente: las pruebas exigen archivos que review_paths no asigna ('+', '.join(missing)+'); agrégalos a review_paths o quita la prueba, porque factory.py exige que el conjunto cambiado sea exactamente review_paths.')

def inherit_plan_integration_paths(plan):
    """integration_paths declarados a nivel de plan valen para cada pendiente; así la
    documentación canónica del turno de integración no se rechaza por reserva."""
    defaults=plan.get('integration_paths') or []
    if not isinstance(defaults,list):raise TeamError('integration_paths a nivel de plan requiere lista.')
    for t in plan['tasks']:
        if defaults and not t.get('integration_paths'):t['integration_paths']=list(defaults)

def create_plan(repo, actor, plan):
    if not actor: raise TeamError('Falta identidad de sesión.')
    if not isinstance(plan,dict) or not isinstance(plan.get('tasks'),list) or not plan['tasks']: raise TeamError('Plan requiere tasks.')
    if plan.get('max_workers',2) not in (1,2) or type(plan.get('max_workers',2)) is not int: raise TeamError('Piloto limitado a uno o dos ejecutores.')
    opaque=external_reservations(repo)
    if opaque:raise TeamError('Hay trabajos activos sin manifiesto de equipo; cerrarlos antes del piloto: '+json.dumps(opaque,ensure_ascii=False))
    inherit_plan_integration_paths(plan)
    ids=set(); deliveries=set()
    for t in plan['tasks']:
        validate_task(t)
        check_contract_consistency(t)
        if t['id'] in ids or t['contract']['delivery_id'] in deliveries: raise TeamError('Pendientes/delivery_id duplicados.')
        ids.add(t['id']);deliveries.add(t['contract']['delivery_id'])
    if plan.get('max_workers',2)>1:
        for i,a in enumerate(plan['tasks']):
            for b in plan['tasks'][i+1:]:
                shared=set(a['write_paths'])&set(b['write_paths'])
                docs=[x for x in shared if x.endswith('.md')]
                if docs:raise TeamError('Documentación compartida en write_paths: '+', '.join(docs)+'. Usa notas propias por pendiente y reserva los documentos canónicos en integration_paths del padre; ajusta criterios y pruebas explícitamente.')
    visiting=set();seen=set();byid={t['id']:t for t in plan['tasks']}
    def visit(ident):
        if ident in visiting: raise TeamError('Dependencia circular.')
        if ident in seen:return
        visiting.add(ident)
        for dep in byid[ident]['depends_on']:
            if dep not in ids: raise TeamError('Dependencia desconocida: '+str(dep))
            visit(dep)
        visiting.remove(ident);seen.add(ident)
    for ident in ids:visit(ident)
    with transaction(repo,actor,create=True) as (prior,directory):
        if prior and not prior.get('closed'): raise TeamError('Ya existe un equipo; conservar su historial y usar amend para ajustar pendientes.')
        prefix='s-'+hashlib.sha256(actor.encode()).hexdigest()[:16]+'-'
        state={'version':1,'team_id':uuid.uuid4().hex,'owner':actor,'main_repo':str(main_repo(repo)),'target_branch':git(repo,'branch','--show-current'),'base_head':git(repo,'rev-parse','HEAD'),'max_workers':plan.get('max_workers',2),'paused':False,'integration':None,'revision':0,'created_at':now(),'tasks':[]}
        if not state['target_branch']:raise TeamError('La integración necesita una rama destino explícita, no HEAD detached.')
        for t in plan['tasks']:
            state['tasks'].append({**t,'status':'pending','stage':'pending','work_id':prefix+'team-'+state['team_id'][:8]+'-'+t['id'],'updated_at':now(),'child_id':None})
        save(directory,state,'plan')
    return status(repo,actor)

def add_tasks(repo,actor,plan):
    if not isinstance(plan,dict) or not isinstance(plan.get('tasks'),list) or not plan['tasks']:raise TeamError('add requiere pendientes autorizados completos.')
    with transaction(repo,actor) as (state,directory):
        if state.get('closed') or state['paused']:raise TeamError('Equipo cerrado o pausado; revisa su estado antes de añadir pendientes.')
        inherit_plan_integration_paths(plan)
        additions=plan['tasks'];all_tasks=state['tasks']+additions;ids=set();deliveries=set()
        for task in all_tasks:
            if task in additions:
                validate_task(task)
                check_contract_consistency(task)
            if task['id'] in ids or task['contract']['delivery_id'] in deliveries:raise TeamError('Pendiente/delivery_id ya registrado; no duplicar trabajo.')
            ids.add(task['id']);deliveries.add(task['contract']['delivery_id'])
        byid={t['id']:t for t in all_tasks};seen=set();visiting=set()
        def visit(ident):
            if ident in visiting:raise TeamError('Dependencia circular.')
            if ident in seen:return
            visiting.add(ident)
            for dep in byid[ident]['depends_on']:
                if dep not in ids:raise TeamError('Dependencia desconocida: '+str(dep))
                visit(dep)
            visiting.remove(ident);seen.add(ident)
        for ident in ids:visit(ident)
        prefix='s-'+hashlib.sha256(actor.encode()).hexdigest()[:16]+'-'
        for task in additions:
            state['tasks'].append({**task,'status':'pending','stage':'pending','work_id':prefix+'team-'+state['team_id'][:8]+'-'+task['id'],'updated_at':now(),'child_id':None})
        save(directory,state,'add')
    return status(repo,actor)

def blockers(state,task):
    result=[]
    if state['paused']:result.append('equipo pausado')
    for dep in task['depends_on']:
        if task_of(state,dep)['status']!='integrated':result.append('depende de '+dep)
    for other in state['tasks']:
        if other['id']!=task['id'] and other['status'] in HELD:
            result += [other['id']+': '+x for x in conflicts(task,other)]
    if sum(occupies(t) for t in state['tasks'] if t['id']!=task['id'])>=state['max_workers']:result.append('límite de ejecutores')
    return result

def status(repo,actor=None):
    state=read(repo,actor)
    if state is None:return {'configured':False}
    result={k:v for k,v in state.items() if k!='tasks'}
    result['tasks']=[{k:v for k,v in t.items() if k not in ('token','contract')} for t in state['tasks']]
    for t in result['tasks']:
        t['blockers']=blockers(state,t) if t['status']=='pending' else []
        t['seconds_since_update']=round((dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(t['updated_at'])).total_seconds())
    result['counts']={s:sum(t['status']==s for t in state['tasks']) for s in ('pending','starting','working','blocked','interrupted','ready','integrating','integrated','abandoned')}
    result['occupied_slots']=sum(occupies(t) for t in state['tasks'])
    from factory_verification import snapshot
    verification=snapshot(repo)
    if actor is not None:
        owned={task['work_id'] for task in state['tasks']}
        if verification.get('active') and verification['active'].get('work_id') not in owned:verification['active']={'work_id':None,'note':'Otra sesión usa el turno compartido de verificación.'}
        verification['waiting']=[row for row in verification.get('waiting',[]) if row.get('work_id') in owned]
    result['verification']=verification
    try:
        dirty=git(main_repo(repo),'status','--porcelain','--untracked-files=no','--','.',':(exclude).software-factory').strip()
        if dirty:
            result['target_dirty']={'files':dirty.splitlines(),'note':'El destino de integración tiene cambios rastreados sin commit (probablemente de otra sesión); begin/finish-integration los rechazará hasta commitearlos como su unidad o apartarlos.'}
    except TeamError:pass
    result['note']='Edad de estado no prueba actividad ni autoriza liberar reservas. Confirmar actividad con el runtime nativo.'
    return result

def changed_paths(repo,base):
    paths=git(repo,'diff','--name-only','--no-renames',base,'--','.').splitlines()
    paths+=git(repo,'ls-files','--others','--exclude-standard').splitlines()
    return [x for x in paths if x!='.software-factory' and not x.startswith('.software-factory/')]

def audit_paths(task):
    unexpected=[x for x in changed_paths(task['repo'],task.get('integration_base',task['base_head'])) if not covered(x,task['write_paths']+(task.get('integration_paths',[]) if task['status']=='integrating' else []))]
    if unexpected:raise TeamError('Cambios fuera de la reserva: '+', '.join(unexpected[:12]))

def verify_ready(task):
    audit_paths(task)
    if git(task['repo'],'status','--porcelain','--untracked-files=all','--','.',':(exclude).software-factory'):raise TeamError('Ready exige cambios propios commiteados.')
    import factory as f
    token=f.WORK_ID.set(task['work_id'])
    try:errors=f.verify(Path(task['repo']),True)
    finally:f.WORK_ID.reset(token)
    if errors:raise TeamError('Falta aprobación vigente: '+'; '.join(errors))
    return git(task['repo'],'rev-parse','HEAD')

def reserve(repo,actor,ident):
    import factory as f
    with transaction(repo,actor) as (state,directory):
        task=task_of(state,ident)
        if task['status']!='pending':raise TeamError('El pendiente ya fue asignado; no duplicar ejecutores.')
        opaque=external_reservations(repo,[t['work_id'] for t in state['tasks']])
        if opaque:raise TeamError('Apareció una reserva externa; revisar antes de asignar: '+json.dumps(opaque,ensure_ascii=False))
        why=blockers(state,task)
        if why:raise TeamError('; '.join(why))
        name='team-'+state['team_id'][:8]+'-'+ident
        token=f.WORK_ID.set(task['work_id'])
        try:
            with contextlib.redirect_stdout(sys.stderr):f.start_work_cmd(Path(state['main_repo']),name,'',False,isolated_deps=True)
        except f.FactoryError as e:raise TeamError(str(e)) from e
        finally:f.WORK_ID.reset(token)
        checkout=Path(state['main_repo'])/'.software-factory/checkouts'/name
        control=checkout/'.software-factory/work'/task['work_id'];control.mkdir(parents=True,exist_ok=True)
        (control/'contract.json').write_text(json.dumps(task['contract'],ensure_ascii=False,indent=2)+'\n')
        task.update(dispatch_label='Factory '+state['team_id'][:8]+' '+ident+' · '+task['title'],repo=str(checkout),base_head=git(checkout,'rev-parse','HEAD'),status='starting',stage='starting',activation_settled=False,token=uuid.uuid4().hex,updated_at=now())
        save(directory,state,'reserve',ident)
        return {**task,'parent_id':actor,'main_repo':state['main_repo']}

def retry_reserve(repo,actor,ident,reason):
    if not reason:raise TeamError('Reintentar inicio requiere motivo y confirmación nativa de que no existe hijo.')
    with transaction(repo,actor) as (state,directory):
        t=task_of(state,ident)
        if t['status']!='interrupted' or t.get('child_id'):raise TeamError('Solo se reintenta un inicio sin hijo confirmado; usa resume-task si existe.')
        why=blockers(state,t)
        if why:raise TeamError('; '.join(why))
        audit_paths(t)
        t.update(status='starting',stage='starting',token=uuid.uuid4().hex,activation_settled=False,note=reason,updated_at=now())
        save(directory,state,'retry-start',ident)
        return {**t,'parent_id':actor,'main_repo':state['main_repo']}

def bind(repo,actor,ident,child,token):
    with transaction(repo,actor) as (state,directory):
        t=task_of(state,ident)
        if t.get('token')!=token or (t.get('child_id') and t['child_id']!=child):raise TeamError('Asignación de agente inválida.')
        if t.get('child_id')==child:return {k:v for k,v in t.items() if k not in ('contract','token')}
        if t['status'] not in ('starting','interrupted'):raise TeamError('El pendiente ya no admite una vinculación nueva.')
        t.update(child_id=child,status='interrupted' if state['paused'] or t['status']=='interrupted' else 'working',stage='interrupted' if state['paused'] or t['status']=='interrupted' else 'preparing',updated_at=now());save(directory,state,'bind',ident)
        return {k:v for k,v in t.items() if k not in ('contract','token')}

def update(repo,actor,ident,stage,note,*,child=None):
    if stage not in ('preparing','implementation','tests','blocked','ready','interrupted'):raise TeamError('Etapa inválida.')
    with transaction(repo,actor) as (state,directory):
        t=task_of(state,ident)
        if child and t.get('child_id')!=child:raise TeamError('El agente no pertenece a este pendiente.')
        integrating=t['status']=='integrating' and (state.get('integration') or {}).get('task')==ident
        if t['status'] not in OCCUPIED and not integrating:raise TeamError('Pendiente sin ejecutor activo.')
        if state['paused'] and stage not in ('blocked','interrupted'):raise TeamError('Equipo pausado.')
        if stage in ('blocked','interrupted'):
            try:audit_paths(t)
            except TeamError as e:note=note+' · '+str(e)
        else:audit_paths(t)
        if stage=='ready':t['ready_head']=verify_ready(t)
        t.update(status='integrating' if integrating else stage if stage in ('ready','blocked','interrupted') else 'working',stage=stage,note=note,updated_at=now())
        save(directory,state,'progress',ident)
        if stage=='interrupted':
            from factory_verification import ledger
            with ledger(repo) as queue:queue['waiting']=[row for row in queue['waiting'] if row['work_id']!=t['work_id']]
    return status(repo,actor)

def pause(repo,actor,paused,reason):
    if not reason:raise TeamError('La pausa/reanudación requiere motivo.')
    with transaction(repo,actor) as (state,directory):
        state['paused']=paused;state['pause_reason']=reason
        save(directory,state,'pause' if paused else 'resume')
    return status(repo,actor)

def amend(repo,actor,ident,manifest,reason,authorize_reevaluate=False):
    if not reason:raise TeamError('Ampliar alcance requiere motivo autorizado.')
    with transaction(repo,actor) as (state,directory):
        t=task_of(state,ident)
        if t['status'] not in ('pending','blocked','interrupted'):raise TeamError('Detener y bloquear al ejecutor antes de revisar su reserva.')
        candidate={**t,**manifest}
        if any(k not in ('write_paths','read_paths','resources','analysis','dev_commands','contract','integration_paths','integration_base') for k in manifest):raise TeamError('Amend revisa rutas, recursos, comandos, análisis, contrato e integration_base; conserva identidad.')
        validate_task(candidate)
        if authorize_reevaluate:t['reevaluate_authorized']=True
        if 'integration_base' in manifest:
            if not t.get('repo') or t['status'] not in ('blocked','interrupted'):raise TeamError('integration_base solo se reubica en una unidad bloqueada o interrumpida con checkout propio.')
            value=manifest['integration_base']
            if value is not None:
                if not isinstance(value,str) or not re.fullmatch(r'[a-fA-F0-9]{7,64}',value):raise TeamError('integration_base exige un SHA de commit (o null para volver a la base original).')
                probe=subprocess.run(['git','-C',str(t['repo']),'merge-base','--is-ancestor',value,'HEAD'],capture_output=True)
                if probe.returncode!=0:raise TeamError('integration_base debe ser un commit contenido en el HEAD del checkout propio.')
        if t['status']!='pending':
            why=[other['id']+': '+x for other in state['tasks'] if other['id']!=ident and other['status'] in HELD for x in conflicts(candidate,other)]
            if why:raise TeamError('; '.join(why))
        if 'contract' in manifest:
            if manifest['contract']['delivery_id']!=t['contract']['delivery_id']:raise TeamError('La revisión conserva delivery_id.')
            if t.get('repo'):
                import factory as f
                checkout=Path(t['repo']);token=f.WORK_ID.set(t['work_id'])
                try:
                    with f.workspace_lock(checkout):
                        f.ensure_owner(checkout);path=f.contract_path(checkout);prior=path.read_bytes()
                        # Un baseline pasado es evidencia ejecutada bajo su plan. Si la
                        # enmienda cambia los argv de preservation, la copia de control y el
                        # archivo inmutable dejarían de coincidir y preflight abortaría con
                        # «historial distinto» (lección P363 del 2026-12-05). La regla honesta
                        # es abrir una unidad nueva con baseline fresco, no reescribir
                        # evidencia sellada.
                        base_path=f.control_dir(checkout)/'baseline.json'
                        if base_path.is_file():
                            prior_record=json.loads(base_path.read_text())
                            if prior_record.get('status')=='passed' and prior_record.get('plan')!=f.preservation_plan(manifest['contract']):
                                raise TeamError('La enmienda cambia el plan de preservación sobre un baseline ya pasado; la copia de control y el archivo inmutable quedarían con historial distinto. Abre una unidad nueva con baseline fresco o revierte los argv de preservation al plan archivado.')
                        path.write_text(json.dumps(manifest['contract'],ensure_ascii=False,indent=2)+'\n')
                        try:
                            if f.scope_path(checkout).exists():
                                f.seal_scope(checkout,reason=reason)
                                # Si el baseline aún no pasó (p. ej. falló y el ejecutor va a
                                # repetirlo), alinear su plan con el contrato vigente evita un
                                # falso «plan/base diferentes» en el reintento. Sobre un baseline
                                # pasado el cambio de plan ya se rechazó arriba: no se toca.
                                base_path=f.control_dir(checkout)/'baseline.json'
                                if base_path.is_file():
                                    record=json.loads(base_path.read_text())
                                    if record.get('plan')!=f.preservation_plan(manifest['contract']):
                                        record['plan']=f.preservation_plan(manifest['contract'])
                                        record['plan_amended_at']=now()
                                        base_path.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n')
                            else:f.load_contract(checkout)
                        except Exception:path.write_bytes(prior);raise
                except f.FactoryError as e:raise TeamError(str(e)) from e
                finally:f.WORK_ID.reset(token)
        t.update(manifest);t.update(note=reason,updated_at=now());save(directory,state,'amend',ident)
    return status(repo,actor)

def resume_task(repo,actor,ident):
    with transaction(repo,actor) as (state,directory):
        t=task_of(state,ident)
        integrating=t['status']=='integrating' and (state.get('integration') or {}).get('task')==ident
        if (t['status'] not in ('blocked','interrupted','ready') and not integrating) or not t.get('child_id'):raise TeamError('No hay un agente asignado que reanudar.')
        if not t.get('activation_settled'):raise TeamError('Espera el fin de activación antes de reanudar.')
        why=blockers(state,t)
        if why:raise TeamError('; '.join(why))
        t.update(status='integrating' if integrating else 'working',stage='preparing',activation_settled=False,updated_at=now());save(directory,state,'resume-task',ident)
        if integrating:
            t['integration_worker_resumed']=True;save(directory,state,'resume-integration-worker',ident)
        from factory_verification import ledger
        with ledger(repo) as queue:
            for row in queue['waiting']:
                if row['work_id']==t['work_id']:row['dispatched']=True
        return {**t,'parent_id':actor}

def integration(repo,actor,ident,finish=False,*,resume=False,reason=''):
    with transaction(repo,actor) as (state,directory):
        t=task_of(state,ident);target=Path(state['main_repo'])
        if state['paused']:raise TeamError('Equipo pausado.')
        if git(target,'branch','--show-current')!=state['target_branch']:raise TeamError('Cambió la rama destino.')
        if git(target,'status','--porcelain','--untracked-files=no','--','.',':(exclude).software-factory'):raise TeamError('La carpeta destino tiene cambios; no se alteran.')
        if not finish:
            if state['integration'] or (t['status']!='ready' and not (resume and t['status']=='blocked' and t.get('integration_base'))):raise TeamError('Integración ocupada o pendiente sin ready.')
            if resume and not reason:raise TeamError('Reanudar integración requiere diagnóstico y motivo.')
            if not t.get('activation_settled'):raise TeamError('El ejecutor aún no confirmó fin de activación; esperar su evento.')
            if not resume:verify_ready(t)
            state['integration']={'task':ident,'target_head':git(target,'rev-parse','HEAD')};t['status']='integrating';t['integration_base']=state['integration']['target_head'];t['integration_worker_resumed']=False
            save(directory,state,'begin-integration',ident)
            return {**state['integration'],'repo':t['repo'],'work_id':t['work_id'],'instruction':'Integrar la base destino en la rama del pendiente si cambió; reevaluar el commit resultante antes de finish-integration. No publicar desde el ejecutor.'}
        lease=state['integration']
        if not lease or lease['task']!=ident or t['status']!='integrating':raise TeamError('Sin turno de integración propio.')
        if not t.get('activation_settled'):raise TeamError('El ejecutor aún está activo; espera su fin antes de cerrar integración.')
        if t.get('integration_worker_resumed') and t.get('stage')!='ready':raise TeamError('El ejecutor de integración no confirmó ready; conserva el turno.')
        if git(target,'rev-parse','HEAD')!=lease['target_head']:raise TeamError('La base destino cambió; detener y revisar la integración.')
        head=verify_ready(t)
        git(t['repo'],'merge-base','--is-ancestor',lease['target_head'],head)
        git(target,'merge','--ff-only',head)
        t.update(status='integrated',stage='integrated',integrated_head=head,updated_at=now());state['integration']=None
        save(directory,state,'finish-integration',ident)
    return status(repo,actor)

def merge_integration_base(repo,actor,ident):
    """Merge only the recorded integration target, never arbitrary refs or main."""
    import factory as f
    with transaction(repo,actor) as (state,directory):
        t=task_of(state,ident);lease=state.get('integration')
        if state['paused'] or not lease or lease['task']!=ident or t['status']!='integrating':raise TeamError('Merge requiere turno de integración propio y equipo habilitado.')
        if not t.get('activation_settled'):raise TeamError('Espera el fin del ejecutor antes de incorporar la base.')
        target=Path(state['main_repo']);checkout=Path(t['repo'])
        if git(target,'rev-parse','HEAD')!=lease['target_head']:raise TeamError('Cambió la base destino; revisa la integración.')
        token=f.WORK_ID.set(t['work_id'])
        try:
            with f.workspace_lock(checkout):
                f.ensure_owner(checkout)
                if f._evaluation_active(f.control_dir(checkout)):raise TeamError('Evaluación activa; espera antes de incorporar la base.')
                if git(checkout,'status','--porcelain','--untracked-files=no'):raise TeamError('Checkout con cambios rastreados; se conservan antes del merge.')
                # Before the merge, target-only changes are not this worker's edits.
                common=git(checkout,'merge-base','HEAD',lease['target_head'])
                audit_paths({**t,'integration_base':common})
                try:git(checkout,'merge','--no-edit',lease['target_head'])
                except TeamError as error:
                    t.update(note='Merge sin completar; conserva archivos y turno: '+str(error),updated_at=now());save(directory,state,'merge-base-conflict',ident)
                    raise
                audit_paths(t)
                # Previsión de presupuesto tras el merge: el diff que los jueces verán
                # contra la base registrada puede crecer con lo incorporado; avisar aquí
                # evita descubrir el margen agotado en evaluate, ya con el turno gastado.
                forecast=''
                try:
                    projected=subprocess.run(['git','-C',str(checkout),'diff','--no-color',lease['target_head'],'HEAD'],capture_output=True,text=True,timeout=120)
                    if projected.returncode==0:
                        size=len(projected.stdout)+len(projected.stderr)
                        cap=getattr(f,'MAX_CHANGE_CHARS',400_000)
                        pct=round(100*size/cap,1) if cap else 0
                        forecast=f'Diff proyectado contra la base registrada: {size} de {cap} caracteres ({pct}%).'
                        if cap and size>cap:forecast+=' Supera el tope: poda o divide antes de evaluate.'
                        elif cap and size>0.9*cap:forecast+=' Margen bajo: considera podar antes de evaluate.'
                except (OSError,subprocess.TimeoutExpired):pass
                t.update(note='Base incorporada; reevalúa el commit antes de finish-integration. '+forecast,updated_at=now());save(directory,state,'merge-integration-base',ident)
        finally:f.WORK_ID.reset(token)
    return {**status(repo,actor),'instruction':'Reanuda el mismo hijo con resume-task para reevaluar; conserva el turno. Espera ready y fin antes de finish-integration.','forecast':forecast}

def sync_target(repo,actor,reason):
    """Fetch the configured origin and fast-forward only; never merge on main."""
    import factory as f
    if not isinstance(reason,str) or not reason.strip():raise TeamError('Sincronizar requiere motivo autorizado.')
    target=main_repo(repo)
    with transaction(target,actor,create=True) as (state,directory),f.workspace_lock(target):
        if state and (state['paused'] or state.get('integration')):raise TeamError('Equipo pausado o integración activa; conserva el destino.')
        if f.owner_path(target).exists():raise TeamError('Hay una reserva en el destino; conserva el trabajo antes de sincronizar.')
        branch=git(target,'branch','--show-current')
        if not branch or (state and branch!=state['target_branch']):raise TeamError('Rama destino inválida o cambió de identidad.')
        if git(target,'status','--porcelain','--untracked-files=no'):raise TeamError('Destino con cambios rastreados; no se alteran.')
        before=git(target,'rev-parse','HEAD')
        git(target,'fetch','--no-tags','origin',branch,timeout=45)
        remote=git(target,'rev-parse','FETCH_HEAD')
        git(target,'merge','--ff-only',remote)
        if state:save(directory,state,'sync-target')
        return {'before':before,'head':git(target,'rev-parse','HEAD'),'remote_head':remote,'reason':reason,'instruction':'Si existe divergencia, Git conserva el árbol y rechaza el avance. Nunca reset/force ni aprobación heredada.'}

def settled(repo,actor,child,reason):
    with transaction(repo,actor) as (state,directory):
        t=next((t for t in state['tasks'] if t.get('child_id')==child),None)
        if not t:return status(repo,actor)
        t['activation_settled']=True;t['last_stop_reason']=reason;t['updated_at']=now()
        if t['status'] in ('starting','working'):
            t.update(status='interrupted',stage='interrupted',note='Activación terminó sin ready confirmado: '+reason)
        save(directory,state,'settled',t['id'])
    return status(repo,actor)

def close_team(repo,actor):
    with transaction(repo,actor) as (state,directory):
        if state['integration'] or any(t['status']!='integrated' for t in state['tasks']):raise TeamError('Cerrar exige todos los pendientes integrados.')
        import factory as f
        for t in state['tasks']:
            if not f.owner_path(Path(t['repo'])).exists():continue
            token=f.WORK_ID.set(t['work_id'])
            try:
                with contextlib.redirect_stdout(sys.stderr):f.end_work(Path(t['repo']))
            finally:f.WORK_ID.reset(token)
        state['closed']=True;save(directory,state,'close')
    return status(repo,actor)

def abort_integration(repo,actor,reason):
    if not reason:raise TeamError('Abortar integración requiere motivo.')
    with transaction(repo,actor) as (state,directory):
        if not state['integration']:raise TeamError('No hay integración activa.')
        t=task_of(state,state['integration']['task'])
        t.update(status='blocked',stage='blocked',note=reason,updated_at=now())
        state['integration']=None;save(directory,state,'abort-integration',t['id'])
    return status(repo,actor)

def abandon_unit(repo,actor,ident,reason):
    """Válvula de escape con autorización del dueño: cierra una unidad cuya evaluación
    es imposible por un invariante (p. ej. base divergente), conservando rama y evidencia.
    Si con ella todo queda integrado o abandonado, cierra el equipo y permite re-planificar."""
    if not reason:raise TeamError('Abandonar una unidad exige motivo autorizado del dueño.')
    with transaction(repo,actor) as (state,directory):
        t=task_of(state,ident)
        if t['status'] in ('integrated','abandoned'):raise TeamError('La unidad ya está cerrada: '+t['status'])
        if t['status'] in ('starting','working'):raise TeamError('El ejecutor sigue activo; stop-task antes de abandonar.')
        if state['integration'] and state['integration'].get('task')==ident:
            if not t.get('activation_settled'):raise TeamError('El ejecutor de integración sigue activo; espera su fin de activación.')
            state['integration']=None
        if t.get('repo'):
            import factory as f
            checkout=Path(t['repo'])
            dirty=git(checkout,'status','--porcelain','--untracked-files=all','--','.',':(exclude).software-factory').strip()
            if dirty:raise TeamError('La unidad tiene cambios sin commit; su dueño debe preservarlos (commit o end-work) antes de abandonar.')
            if f.owner_path(checkout).exists():
                token=f.WORK_ID.set(t['work_id'])
                try:f.end_work(checkout)
                finally:f.WORK_ID.reset(token)
        t['status']='abandoned';t['stage']='abandoned';t['note']=reason;t['activation_settled']=True;t['updated_at']=now()
        save(directory,state,'abandon-unit',ident)
        if state['integration'] is None and all(x['status'] in ('integrated','abandoned') for x in state['tasks']):
            state['closed']=True;save(directory,state,'close-after-abandon',ident)
    return status(repo,actor)

def consume_reevaluation(repo,work_id,repo_path):
    """Consume la marca de reevaluación de un solo uso (amend authorize_reevaluate).
    La escritura es del dueño del equipo; factory.py (ejecutor) solo la consulta."""
    target=str(Path(repo_path).resolve())
    for state in all_states(repo):
        t=next((x for x in state['tasks'] if x.get('work_id')==work_id and str(Path(x.get('repo') or '').resolve())==target),None)
        if not t or not t.get('reevaluate_authorized'):continue
        directory=state_folder(repo,state['owner'])
        with (directory/'registry.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            try:
                fresh=read(repo,state['owner'])
                tt=next((x for x in fresh['tasks'] if x.get('work_id')==work_id),None)
                if tt and tt.get('reevaluate_authorized'):
                    tt['reevaluate_authorized']=False;tt['updated_at']=now();save(directory,fresh,'consume-reevaluation',tt['id'])
                    return True
            finally:fcntl.flock(lock,fcntl.LOCK_UN)
    return False

def review_base(repo,work_id,original):
    task=next((t for state in all_states(repo) for t in state['tasks'] if t.get('repo')==str(Path(repo).resolve()) and t['work_id']==work_id),None)
    base=task.get('integration_base',original) if task else original
    probe=subprocess.run(['git','-C',str(repo),'merge-base','--is-ancestor',original,base],capture_output=True)
    if probe.returncode!=0:
        # Bases divergentes (p. ej. otra sesión reaplicó esta entrega sobre otra línea en
        # vez de mergearla): la ancestría lineal no existe ni puede existir. La revisión
        # usa entonces la base de integración real, siempre que comparta historia con la
        # base del contrato y esté contenida en HEAD; el reporte registra review_base_head.
        common=subprocess.run(['git','-C',str(repo),'merge-base',original,base],capture_output=True)
        if common.returncode!=0:raise TeamError('Base de integración inválida: no comparte historia con la base del contrato; integra la base ajena en la unidad o replanifica sobre ella.')
    git(repo,'merge-base','--is-ancestor',base,'HEAD')
    return base

@contextlib.contextmanager
def stage_slot(repo,work_id):
    """One expensive factory stage at a time across all bound team worktrees."""
    state=next((s for s in all_states(repo) if not s.get('closed') and any(t.get('repo')==str(Path(repo).resolve()) and t['work_id']==work_id for t in s['tasks'])),None)
    if not state:yield;return
    t=next((t for t in state['tasks'] if t.get('repo')==str(Path(repo).resolve()) and t['work_id']==work_id),None)
    if not t:yield;return
    if state['paused'] or t['status'] not in ('working','integrating') or t.get('stage') in ('blocked','interrupted'):raise TeamError('Equipo pausado o ejecutor sin permiso activo.')
    audit_paths(t)
    from factory_verification import slot
    with slot(repo,work_id):
        yield
        audit_paths(t)

def dispatch(request):
    repo=Path(request['repo']).resolve();action=request['action'];actor=request.get('actor','')
    if action=='recover-reservations':
        from factory_recovery import recover
        return recover(repo,request.get('reason',''),actor=actor,verified_idle_sessions=request.get('verified_idle_sessions',[]))
    if action=='merge-integration-base':return merge_integration_base(repo,actor,request['task'])
    if action=='sync-target':return sync_target(repo,actor,request.get('reason',''))
    if action in ('record-idea','list-ideas','sync-ideas'):
        import factory_ideas as ideas
        if action=='list-ideas':return ideas.proposals(repo)
        if action=='record-idea':return ideas.record(repo,actor,request.get('title'),request.get('description'),request.get('priority','media'),request.get('backlog_path','specs/backlog.md'))
        return ideas.sync(repo,actor,request['task'])
    if action=='status':return status(repo,actor)
    if action=='inspect-reservations':return inspect_reservations(repo)
    if action=='close-reservation':return close_reservation(repo,request['target_repo'],request['work_id'],request.get('reason',''))
    if action=='plan':return create_plan(repo,actor,request['plan'])
    if action=='add':return add_tasks(repo,actor,request['plan'])
    if action=='reserve':return reserve(repo,actor,request['task'])
    if action=='recover-bind':
        state=read(repo,actor)
        if not state or state['owner']!=actor:raise TeamError('Solo el dueño reconcilia hijos.')
        t=task_of(state,request['task'])
        return bind(repo,actor,t['id'],request['child'],t['token'])
    if action=='retry-reserve':return retry_reserve(repo,actor,request['task'],request.get('reason',''))
    if action=='bind':return bind(repo,actor,request['task'],request['child'],request['token'])
    if action=='progress':return update(repo,actor,request['task'],request['stage'],request.get('note',''),child=request.get('child'))
    if action in ('pause','resume'):return pause(repo,actor,action=='pause',request.get('reason',''))
    if action=='settled':return settled(repo,actor,request['child'],request.get('reason','unknown'))
    if action=='close':return close_team(repo,actor)
    if action=='abort-integration':return abort_integration(repo,actor,request.get('reason',''))
    if action=='abandon-unit':return abandon_unit(repo,actor,request['task'],request.get('reason',''))
    if action=='amend':return amend(repo,actor,request['task'],request['manifest'],request.get('reason',''),authorize_reevaluate=bool(request.get('authorize_reevaluate')))
    if action=='resume-task':return resume_task(repo,actor,request['task'])
    if action=='resume-integration':return integration(repo,actor,request['task'],resume=True,reason=request.get('reason',''))
    if action in ('begin-integration','finish-integration'):return integration(repo,actor,request['task'],action=='finish-integration')
    raise TeamError('Acción de equipo desconocida.')

if __name__=='__main__':
    try:print(json.dumps({'ok':True,'result':dispatch(json.load(sys.stdin))},ensure_ascii=False))
    except (TeamError,OSError,ValueError,KeyError,TypeError) as e:
        print(json.dumps({'ok':False,'error':str(e)},ensure_ascii=False));sys.exit(1)
