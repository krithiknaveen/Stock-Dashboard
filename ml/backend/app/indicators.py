"""Causal indicators, in bar units. None denotes unavailable/warm-up."""
from statistics import mean, pstdev

def rolling(a,n,fn=mean):
 return [fn(a[i-n+1:i+1]) if i>=n-1 else None for i in range(len(a))]

def smooth(a,n,alpha):
 out=[]; seed=[]; prev=None
 for x in a:
  if x is None: out.append(None); seed=[]; prev=None; continue
  if prev is None:
   seed.append(x)
   if len(seed)==n: prev=mean(seed)
  else: prev=prev+alpha*(x-prev)
  out.append(prev)
 return out

def ema(a,n): return smooth(a,n,2/(n+1))
def wilder(a,n): return smooth(a,n,1/n)

def indicators(bars, intraday=False):
 c=[b['close'] for b in bars]; h=[b['high'] for b in bars]; l=[b['low'] for b in bars]
 delta=[None]+[c[i]-c[i-1] for i in range(1,len(c))] if c else []
 gain=wilder([None if x is None else max(x,0) for x in delta],14); loss=wilder([None if x is None else max(-x,0) for x in delta],14)
 rsi=[None if g is None or z is None else 50 if g==z==0 else 100 if z==0 else 100-100/(1+g/z) for g,z in zip(gain,loss)]
 e12,e26=ema(c,12),ema(c,26); macd=[a-b if a is not None and b is not None else None for a,b in zip(e12,e26)]; signal=ema(macd,9)
 mid=rolling(c,20); sd=rolling(c,20,pstdev)
 tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) if i else h[i]-l[i] for i in range(len(c))]; atr=wilder(tr,14); atr10=wilder(tr,10)
 st=[]; direction=[]; fu=fl=prev=None; pv=vv=0; day=None; vwap=[]; complete=True
 for i,b in enumerate(bars):
  if atr10[i] is None: st.append(None); direction.append(None)
  else:
   m=(h[i]+l[i])/2; u=m+3*atr10[i]; d=m-3*atr10[i]
   if fu is None: fu,fl=u,d; trend=-1
   else:
    fu=u if u<fu or c[i-1]>fu else fu; fl=d if d>fl or c[i-1]<fl else fl
    trend=(1 if c[i]>fu else -1) if prev==-1 else (-1 if c[i]<fl else 1)
   prev=trend; st.append(fl if trend==1 else fu); direction.append(trend)
  if b['session']!=day: day=b['session']; pv=vv=0; complete=True
  v=b['volume']; complete=complete and v is not None
  if v is not None: pv+=(h[i]+l[i]+c[i])/3*v; vv+=v
  vwap.append(pv/vv if intraday and complete and vv else None)
 return {'sma20':mid,'sma50':rolling(c,50),'sma200':rolling(c,200),'ema20':ema(c,20),'rsi':rsi,'macd':macd,'macd_signal':signal,'macd_hist':[a-b if a is not None and b is not None else None for a,b in zip(macd,signal)],'bb_upper':[a+2*b if a is not None else None for a,b in zip(mid,sd)],'bb_lower':[a-2*b if a is not None else None for a,b in zip(mid,sd)],'atr':atr,'supertrend':st,'supertrend_direction':direction,'vwap':vwap,'support':rolling(l,20,min),'resistance':rolling(h,20,max)}
