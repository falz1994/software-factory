#!/usr/bin/env python3
"""Resume uso reportado por DSH para una sesión y sus descendientes locales.

No consulta proveedores ni imprime mensajes, credenciales o argumentos de herramientas.
"""
import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

FIELDS=('inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens','totalTokens')

def header(path):
 p=subprocess.Popen(['zstd','-dc','--',str(path)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',errors='strict')
 try:
  line=p.stdout.readline()
  if not line:raise ValueError('archivo sin cabecera')
  obj=json.loads(line)
  if obj.get('type')!='session' or not isinstance(obj.get('id'),str):raise ValueError('cabecera de sesión inválida')
  return obj
 finally:
  p.stdout.close()
  if p.poll() is None:p.terminate()
  p.wait()

def read_usage(path):
 rows=defaultdict(lambda:dict.fromkeys(FIELDS,0));messages=0;without=0;missing=dict.fromkeys(FIELDS,0)
 p=subprocess.Popen(['zstd','-dc','--',str(path)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='strict')
 try:
  for line in p.stdout:
   e=json.loads(line)
   if e.get('type')!='assistant/message':continue
   messages+=1; d=e.get('data') or {};u=d.get('usage')
   if not isinstance(u,dict):without+=1;continue
   source=(d.get('message') or {}).get('source') or {}
   key=(source.get('provider') or 'desconocido',source.get('model') or 'desconocido')
   for field in FIELDS:
    if field not in u:missing[field]+=1
    n=u.get(field,0)
    if not isinstance(n,int) or isinstance(n,bool) or n<0:raise ValueError('uso inválido: '+field)
    rows[key][field]+=n
  err=p.stderr.read();code=p.wait()
  if code:raise ValueError('no se pudo descomprimir la sesión ('+str(code)+')')
  return rows,messages,without,missing
 finally:
  p.stdout.close();p.stderr.close()
  if p.poll() is None:p.kill();p.wait()

def main():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('--session-dir',required=True,help='Carpeta de DSH que contiene los directorios de sesiones del proyecto.')
 ap.add_argument('--session-id',required=True,help='ID exacto de la sesión raíz.')
 args=ap.parse_args();root=Path(args.session_dir).expanduser().resolve()
 if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',args.session_id) or not root.is_dir():
  ap.error('ID o carpeta inválidos')
 try:
  entries={};warnings=[]
  latest={}
  for g in ('*/session.v3.jsonl.zstd','*/session.v4.jsonl.zstd'):
   for q in root.glob(g):latest[q.parent]=q
  for p in sorted(latest.values(),key=lambda q:q.parent.name):
   try:h=header(p)
   except (OSError,ValueError,json.JSONDecodeError,UnicodeError):warnings.append(p.parent.name);continue
   if h['id'] in entries:raise ValueError('ID de sesión duplicado: '+h['id'])
   entries[h['id']]={'file':p,'parent':h.get('parentSession')}
  if args.session_id not in entries:raise ValueError('no se encontró la sesión raíz en la carpeta indicada')
  selected={args.session_id};pending=True
  while pending:
   found={sid for sid,e in entries.items() if e['parent'] in selected}-selected
   pending=bool(found);selected.update(found)
  by_model=defaultdict(lambda:dict.fromkeys(FIELDS,0));sessions=[]
  for sid in sorted(selected):
   rows,messages,without,missing=read_usage(entries[sid]['file']);models=[]
   for (provider,model),usage in sorted(rows.items()):
    models.append({'provider':provider,'model':model,**usage})
    for field in FIELDS:by_model[(provider,model)][field]+=usage[field]
   sessions.append({'session_id':sid,'parent_session':entries[sid]['parent'],'messages':messages,'messages_without_usage':without,'missing_usage_fields':missing,'models':models})
  print(json.dumps({'root_session':args.session_id,'sessions':sessions,'by_model':[{'provider':k[0],'model':k[1],**v} for k,v in sorted(by_model.items())],
   'unreadable_headers':warnings,'note':'Solo mensajes de modelos registrados por DSH en esta carpeta. Los jueces llamados por factory.py y otras sesiones/proveedores pueden faltar. Los campos ausentes no se suman y se indican por sesión en missing_usage_fields; no se estima cuota ni dinero.'},ensure_ascii=False,indent=2))
  return 0
 except (OSError,ValueError,json.JSONDecodeError,UnicodeError) as e:
  print('ERROR: '+str(e),file=sys.stderr);return 2

if __name__=='__main__':sys.exit(main())
