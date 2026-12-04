"""Export/import labeled snapshots through the operator API; never copies credentials."""
import argparse
import json
import os
from pathlib import Path
import httpx

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['export','import'])
    parser.add_argument('path',type=Path)
    parser.add_argument('--url',default='http://localhost:8000')
    args=parser.parse_args()
    token=os.environ.get('OPERATOR_TOKEN')
    if not token: parser.error('Load OPERATOR_TOKEN from local environment; do not paste it in arguments.')
    with httpx.Client(base_url=args.url,headers={'Authorization':'Bearer '+token},timeout=60) as client:
        if args.action=='export':
            if args.path.exists(): parser.error('Output already exists; choose a new path to preserve the source.')
            args.path.parent.mkdir(parents=True,exist_ok=True)
            partial=args.path.with_name(args.path.name+'.partial')
            count=0; seen=set()
            with partial.open('x',encoding='utf-8') as file:
                for endpoint,field,initial in [('export','after_id',0),('imported','after_key','')]:
                    cursor=initial
                    while True:
                        response=client.get('/api/v1/dataset/captures/'+endpoint,params={field:cursor,'include_imports':'false'})
                        response.raise_for_status();page=response.json()
                        for capture in page['items']:
                            if capture['capture_id'] in seen:continue
                            seen.add(capture['capture_id']);count+=1
                            file.write(json.dumps(capture,ensure_ascii=False,allow_nan=False)+'\n')
                        next_cursor=page['next_'+field]
                        if next_cursor is None:break
                        if next_cursor==cursor:raise ValueError('Export cursor did not advance')
                        cursor=next_cursor
            partial.rename(args.path)
            print(f'Exported {count} captures. Contains participant data; keep out of Git.')
        else:
            count=0
            with args.path.open(encoding='utf-8') as file:
                for line in file:
                    if not line.strip(): continue
                    result=client.post('/api/v1/dataset/captures/import',json=json.loads(line));result.raise_for_status(); count+=1
            print(f'Validated/imported {count} captures (retries are idempotent).')

if __name__=='__main__': main()
