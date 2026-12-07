"""Append-only proposals, independent from execution contracts and worker slots."""
import contextlib, fcntl, hashlib, html, json, os, uuid
from pathlib import Path
from factory_team import TeamError, main_repo, now, read, task_of, covered

@contextlib.contextmanager
def locked(repo):
    directory=main_repo(repo)/'.software-factory/backlog';directory.mkdir(parents=True,exist_ok=True)
    with (directory/'ideas.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        path=directory/'ideas.json'
        data=json.loads(path.read_text()) if path.exists() else {'version':1,'ideas':[]}
        if data.get('version')!=1 or not isinstance(data.get('ideas'),list):raise TeamError('Registro de propuestas ilegible; recuperar sin reemplazarlo.')
        yield directory,data

def save(directory,data):
    temp=directory/(uuid.uuid4().hex+'.tmp');temp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n');os.replace(temp,directory/'ideas.json')

def document(path):
    if not isinstance(path,str) or not path or Path(path).is_absolute() or '..' in Path(path).parts or '\\' in path or not path.endswith('.md') or path.startswith(('.git/','.software-factory/')) or Path(path).name.upper() in ('AGENTS.MD','CLAUDE.MD','SKILL.MD'):raise TeamError('Indica documento Markdown relativo de backlog, no instrucciones ni control.')
    return path

def proposals(repo):
    with locked(repo) as (_,data):return {'ideas':data['ideas'],'note':'Propuestas registradas; no autorizan ejecución. El documento canónico puede estar pendiente de sincronización.'}

def record(repo,actor,title,description,priority='media',backlog_path='specs/backlog.md'):
    if not actor or not isinstance(title,str) or not title.strip() or not isinstance(description,str) or not description.strip():raise TeamError('Indica título y descripción literal de la idea.')
    if len(title)>200 or len(description)>20000:raise TeamError('Idea demasiado extensa; acotar el registro.')
    if priority not in ('baja','media','alta'):raise TeamError('Prioridad inválida.')
    path=document(backlog_path)
    key=hashlib.sha256(json.dumps([title.strip(),description.strip(),path],ensure_ascii=False).encode()).hexdigest()
    with locked(repo) as (directory,data):
        existing=next((i for i in data['ideas'] if i['dedupe']==key),None)
        if existing:return {'idea':existing,'duplicate':True,'execution_started':False,'canonical_document_updated':False}
        idea={'id':f"IDEA-{len(data['ideas'])+1:04d}",'title':title.strip(),'description':description.strip(),'priority':priority,'status':'propuesto','execution_authorized':False,'created_at':now(),'source_session':actor,'backlog_path':path,'dedupe':key}
        data['ideas'].append(idea);save(directory,data)
        return {'idea':idea,'duplicate':False,'execution_started':False,'canonical_document_updated':False}

def block(idea):
    # Quote user text; it cannot inject another proposal marker or document section.
    title=html.escape(idea['title']).replace('\n',' ')
    body='\n'.join('> '+html.escape(line) for line in idea['description'].splitlines())
    return f"<!-- factory-idea:{idea['id']} -->\n\n### {idea['id']} · {title}\n\nEstado: propuesto · Prioridad: {idea['priority']} · Registrado: {idea['created_at']}\n\n{body}\n\nEjecución pendiente de autorización.\n\n<!-- /factory-idea:{idea['id']} -->\n"

def sync(repo,actor,ident):
    # Never modify the principal checkout while another candidate is reviewed.
    from factory_team import transaction
    with transaction(repo,actor) as (state,_):
        if state['paused'] or not state['integration'] or state['integration']['task']!=ident:raise TeamError('Sincroniza únicamente durante el turno propio de integración.')
        task=task_of(state,ident)
        if task['status']!='integrating':raise TeamError('La entrega no está en integración.')
        checkout=Path(task['repo']).resolve();allowed=task.get('integration_paths',[])
        with locked(repo) as (_,data):
            groups={}
            for idea in data['ideas']:groups.setdefault(document(idea['backlog_path']),[]).append(idea)
            updates=[]
            for relative,ideas in groups.items():
                if not covered(relative,allowed):raise TeamError('El documento debe declararse en integration_paths antes de sincronizar: '+relative)
                target=checkout/relative
                if not target.resolve().is_relative_to(checkout):raise TeamError('El backlog no puede apuntar fuera del checkout.')
                original=target.read_bytes().decode('utf-8') if target.exists() else '# Propuestas pendientes\n'
                if any(x in original for x in ('<<<<<<<','>>>>>>>')):raise TeamError('Backlog con conflicto; resolver antes de sincronizar.')
                additions=[]
                for idea in ideas:
                    start=f"<!-- factory-idea:{idea['id']} -->";end=f"<!-- /factory-idea:{idea['id']} -->"
                    if start in original:
                        if original.count(start)!=1 or original.count(end)!=1:raise TeamError('Marcadores de propuesta inconsistentes.')
                        # Preserve later status edits made in the canonical backlog.
                        continue
                    additions.append(block(idea))
                if additions:updates.append((target,original+('' if original.endswith('\n\n') else '\n\n')+'\n'.join(additions)))
            for target,content in updates:
                target.parent.mkdir(parents=True,exist_ok=True);temp=target.with_name(target.name+'.'+uuid.uuid4().hex+'.tmp');temp.write_text(content);os.replace(temp,target)
            return {'updated_files':[str(p) for p,_ in updates],'requires_commit_and_reevaluation':bool(updates),'execution_started':False,'note':'Las propuestas siguen sin autorizar ejecución. Publicación requiere el flujo normal.'}
