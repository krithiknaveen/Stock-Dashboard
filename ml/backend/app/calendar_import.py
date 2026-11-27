"""Import operator-reviewed calendar entries; no generated dates or inferred timestamps."""
import argparse,csv,os
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
from .intelligence import Store,digest,safeurl,text,utcnow

def read_events(path):
    result=[]
    with open(path,encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            day=datetime.strptime(r['date'],'%Y-%m-%d').date().isoformat(); title=text(r['title']); country=text(r['country'],60); url=safeurl(r['source_url']); publisher=text(r['publisher'],100); kind=text(r['category'],60); importance=r['importance']
            if not title or not country or not url or not publisher or not kind or importance not in ('1','2','3'): raise ValueError('Missing/invalid event fields')
            result.append({'id':digest(day+title+country),'title':title,'date':day,'time':None,'country':country,'source':'Operator import (unverified) — '+publisher,'url':url,'importance':importance,'high_attention':importance=='3','actual':None,'forecast':None,'previous':None,'category':kind})
            if len(result)>500: raise ValueError('Maximum 500 rows')
    return result

def main():
    load_dotenv(); p=argparse.ArgumentParser(description=__doc__);p.add_argument('csv');p.add_argument('--reviewed',action='store_true');a=p.parse_args()
    if not a.reviewed:p.error('Check official source links and dates before passing --reviewed')
    rows=read_events(a.csv);Store(Path(os.getenv('DATA_DIR','data'))).save('Operator calendar',utcnow(),rows);print(f'Imported {len(rows)} operator-reviewed but independently unverified events.')
if __name__=='__main__':main()
