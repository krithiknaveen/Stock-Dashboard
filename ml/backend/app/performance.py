import json,os
from pathlib import Path
from fastapi import APIRouter
router=APIRouter(prefix='/api/performance')
@router.get('')
def performance():
    root=Path(__file__).resolve().parents[2]; path=Path(os.getenv('DATA_DIR',str(root/'data')))/'model_report.json'
    if not path.exists(): return {'status':'not_evaluated','message':'No market-data evaluation has been run. Follow the README to train on real historical data.'}
    try:
        report=json.loads(path.read_text()); assert report['schema']==1 and report['source'] in ('yahoo_daily_unverified','user_csv_unverified') and report['folds'] and report['predictions']; return {'status':'evaluated_unverified','report':report}
    except (OSError,ValueError,KeyError,TypeError,AssertionError): return {'status':'invalid','message':'Report is invalid or synthetic. Re-run market-data evaluation.'}

@router.get('/drift')
def drift_report():
    root=Path(os.getenv('DATA_DIR',str(Path(__file__).resolve().parents[2]/'data')))/'maintenance'; rows=[]
    for p in sorted(root.glob('*.NS.json'))[:100]:
        try:
            d=json.loads(p.read_text());
            if d.get('symbol')+'.json'!=p.name or d.get('source')!='yahoo_daily_unverified':continue
            rows.append(d)
        except (OSError,ValueError,TypeError):continue
    return {'status':'available' if rows else 'not_checked','reports':rows,'note':'PSI is a distribution diagnostic, not measured future prediction accuracy.'}
