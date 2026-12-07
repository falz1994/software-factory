#!/usr/bin/env python3
"""Registra marcas declaradas y resume consumo DSH por fase y modelo."""
import argparse, collections, datetime, json, re, subprocess, sys
from pathlib import Path

PHASES=('investigacion','planificacion','implementacion','pruebas','revision','integracion','publicacion','espera','sin_clasificar')
FIELDS=('inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens','totalTokens')
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('mark','report'));p.add_argument('--session-file',required=True);p.add_argument('--phase',choices=PHASES);p.add_argument('--task',default='');p.add_argument('--marks',required=True);a=p.parse_args()
 try:
  source=Path(a.session_file).resolve(); marks=Path(a.marks).resolve()
  if a.action=='mark':
   if not a.phase:raise ValueError('mark necesita --phase')
   if not re.fullmatch(r'[A-Za-z0-9_-]{0,80}',a.task):raise ValueError('task inválida')
   marks.parent.mkdir(parents=True,exist_ok=True)
   row={'time_ms':int(datetime.datetime.now(datetime.timezone.utc).timestamp()*1000),'phase':a.phase,'task':a.task,'session_file':str(source)}
   with marks.open('a',encoding='utf-8') as out:out.write(json.dumps(row,ensure_ascii=False)+'\n')
   print(json.dumps(row));return 0
  entries=[]
  if marks.exists():
   for line in marks.read_text().splitlines():
    row=json.loads(line)
    if row.get('session_file')==str(source) and row.get('phase') in PHASES:entries.append(row)
  entries.sort(key=lambda r:r['time_ms']);index=0;phase='sin_clasificar';task='';rows=collections.defaultdict(lambda:{'calls':0,'missing_usage':0,'missing_fields':dict.fromkeys(FIELDS,0),**dict.fromkeys(FIELDS,0)})
  proc=subprocess.Popen(['zstd','-dc','--',str(source)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
  for line in proc.stdout:
   event=json.loads(line)
   if event.get('type')!='assistant/message':continue
   while index<len(entries) and entries[index]['time_ms']<=event.get('time',0):phase=entries[index]['phase'];task=entries[index]['task'];index+=1
   data=event.get('data',{});source_info=data.get('message',{}).get('source',{});key=(phase,task,source_info.get('provider','desconocido'),source_info.get('model','desconocido'))
   row=rows[key];row['calls']+=1;usage=data.get('usage')
   if not isinstance(usage,dict):row['missing_usage']+=1;continue
   for field in FIELDS:
    val=usage.get(field)
    if type(val) is int and val>=0:row[field]+=val
    else:row['missing_fields'][field]+=1
  stderr=proc.stderr.read();code=proc.wait()
  if code:raise ValueError('No se pudo leer sesión: '+stderr[:200])
  print(json.dumps({'rows':[{'phase':k[0],'task':k[1],'provider':k[2],'model':k[3],**v} for k,v in sorted(rows.items())],'marks':len(entries),'note':'Fases declaradas; cada respuesta se asigna por su hora de registro. Una respuesta que cruza un cambio de fase es aproximada. Campos ausentes no se estiman; no incluye jueces externos, hijos ni dinero.'},ensure_ascii=False,indent=2));return 0
 except (OSError,ValueError,KeyError,json.JSONDecodeError) as e:print('ERROR:',e,file=sys.stderr);return 1
if __name__=='__main__':sys.exit(main())
