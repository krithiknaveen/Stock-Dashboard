"""CLI: python -m ml.train --symbol INFY.NS --start 2018-01-01 --end 2026-11-27"""
import argparse,json,os,tempfile
from datetime import datetime,timezone
from pathlib import Path
from .data import download,load_csv,fixture
from .pipeline import run
from .backtest import Costs

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--symbol',default='SBIN.NS'); p.add_argument('--start',default='2020-01-01'); p.add_argument('--end',default=datetime.now().date().isoformat(),help='Exclusive end date'); p.add_argument('--stock-csv'); p.add_argument('--nifty-csv'); p.add_argument('--fixture',action='store_true'); p.add_argument('--epochs',type=int,default=8); p.add_argument('--horizon',type=int,default=5); p.add_argument('--threshold',type=float,default=.65); p.add_argument('--capital',type=float,default=1_000_000); p.add_argument('--output'); p.add_argument('--no-shap',action='store_true'); p.add_argument('--cost-config',help='JSON object of Costs overrides'); a=p.parse_args()
    from dotenv import load_dotenv
    load_dotenv(); base=Path(os.getenv('DATA_DIR','data')); base.mkdir(parents=True,exist_ok=True)
    if a.fixture:
        if a.stock_csv or a.nifty_csv: p.error('Fixture cannot be combined with real sources')
        d,b=fixture(),fixture(seed=21); source='synthetic_fixture'
    elif a.stock_csv and a.nifty_csv: d,b=load_csv(a.stock_csv),load_csv(a.nifty_csv); source='user_csv_unverified'
    elif a.stock_csv or a.nifty_csv: p.error('Supply both CSVs')
    else: d,b=download(a.symbol,a.start,a.end),download('^NSEI',a.start,a.end); source='yahoo_daily_unverified'
    costs=Costs(**json.loads(Path(a.cost_config).read_text())) if a.cost_config else Costs()
    if any(not isinstance(v,(int,float)) or not __import__('math').isfinite(v) or v<0 for v in costs.__dict__.values()): p.error('Invalid costs')
    report=run(d,b,a.symbol,source,costs=costs,horizon=a.horizon,threshold=a.threshold,capital=a.capital,epochs=a.epochs,explain=not a.no_shap); report['generated_at']=datetime.now(timezone.utc).isoformat(); report['run_id']=report['generated_at'].replace(':','-');
    from importlib.metadata import version
    report['dependencies']={k:version(k) for k in ['numpy','pandas','scikit-learn','xgboost','lightgbm','torch','shap']}
    dest=Path(a.output) if a.output else base/('fixture_report.json' if a.fixture else 'model_report.json'); dest.parent.mkdir(parents=True,exist_ok=True)
    if a.fixture and dest.name=='model_report.json': p.error('Fixture cannot replace market report')
    # Persist exact normalized input data alongside report for replay.
    snapshot=dest.parent/(dest.stem+'_'+report['run_id']); snapshot.mkdir(); d.to_csv(snapshot/'stock.csv',index_label='date'); b.to_csv(snapshot/'nifty.csv',index_label='date'); report['input_snapshot']=snapshot.name
    with tempfile.NamedTemporaryFile(mode='w',dir=dest.parent,delete=False,encoding='utf8') as fp: json.dump(report,fp,allow_nan=False); tmp=fp.name
    os.replace(tmp,dest); print(f'{source}: {len(report["folds"])} folds; report saved to {dest}')
if __name__=='__main__': main()
