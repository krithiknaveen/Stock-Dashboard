"""Daily, split-adjusted OHLCV ingestion. No synthetic fallback in research runs."""
import hashlib, json, re
from pathlib import Path
import numpy as np
import pandas as pd

FIELDS=['open','high','low','close','volume']

def validate(frame):
    d=frame.copy(); d.columns=[str(c).lower().strip() for c in d.columns]
    if 'date' in d: d=d.set_index('date')
    d.index=pd.DatetimeIndex(pd.to_datetime(d.index,errors='raise')).tz_localize(None).normalize()
    if d.index.has_duplicates or not d.index.is_monotonic_increasing: raise ValueError('Dates must be unique and ascending')
    d=d[FIELDS].apply(pd.to_numeric,errors='raise')
    if not np.isfinite(d.to_numpy()).all() or (d.iloc[:,:4]<=0).any().any() or (d.volume<0).any(): raise ValueError('Invalid OHLCV')
    if (d.high<d[['open','close','low']].max(axis=1)).any() or (d.low>d[['open','close','high']].min(axis=1)).any(): raise ValueError('Invalid candle bounds')
    return d

def download(symbol,start,end):
    if not re.fullmatch(r'[A-Z0-9&.^_-]{1,30}',symbol): raise ValueError('Invalid ticker')
    import yfinance as yf
    # Yahoo historical OHLC is split-adjusted; do not use total-return adjusted OHLC for fills.
    df=yf.Ticker(symbol).history(start=start,end=end,auto_adjust=False,actions=True,raise_errors=True,timeout=20)
    if df.empty: raise ValueError(f'No bars for {symbol}')
    # Avoid pretending a split-adjusted share count is an actual historical lot.
    if 'Stock Splits' in df and (df['Stock Splits']!=0).any(): raise ValueError(f'{symbol}: split in requested window; use a split-free interval in this release')
    return validate(df)

def load_csv(path): return validate(pd.read_csv(path,float_precision="round_trip"))

def fingerprint(d): return hashlib.sha256(d.to_csv().encode()).hexdigest()

def fixture(n=800,seed=42):
    rng=np.random.default_rng(seed); idx=pd.bdate_range('2018-01-01',periods=n); c=100*np.exp(np.cumsum(rng.normal(.0003,.015,n))); o=c*np.exp(rng.normal(0,.004,n)); return validate(pd.DataFrame({'open':o,'high':np.maximum(c,o)*1.008,'low':np.minimum(c,o)*.992,'close':c,'volume':rng.integers(100000,500000,n)},index=idx))

def feature_matrix(d,b):
    # Same-day closing information only; entry at next open. Benchmark must cover each stock session.
    if not d.index.isin(b.index).all(): raise ValueError('Benchmark missing stock sessions')
    b=b.reindex(d.index); c=d.close; r=c.pct_change(); br=b.close.pct_change(); delta=c.diff(); gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean(); loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    x=pd.DataFrame({'ret1':r,'ret5':c.pct_change(5),'ret20':c.pct_change(20),'vol20':r.rolling(20).std(),'ma20':c/c.rolling(20).mean()-1,'ma50':c/c.rolling(50).mean()-1,'rsi':(gain/(gain+loss)).fillna(.5),'range':(d.high-d.low)/c,'volume_ratio':d.volume/d.volume.rolling(20).mean()-1,'market_ret5':b.close.pct_change(5),'market_vol20':br.rolling(20).std(),'relative_ret20':c.pct_change(20)-b.close.pct_change(20)},index=d.index)
    x=x.replace([np.inf,-np.inf],np.nan)
    return x

def features(d,b,horizon=5):
    x=feature_matrix(d,b)
    y=d.close.shift(-horizon)/d.open.shift(-1)-1
    out=x.copy(); out['forward_return']=y; out['label_end']=pd.Series(d.index,index=d.index).shift(-horizon); return out.dropna(),list(x.columns)
