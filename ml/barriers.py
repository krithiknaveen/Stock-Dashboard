"""Daily OHLC paper execution, conservative same-bar ambiguity; no live fills."""
import math
import pandas as pd
from .backtest import Costs

def levels(reference):
    if not math.isfinite(reference) or reference<=0: raise ValueError('Invalid reference')
    return dict(entry_low=reference*.995,entry_high=reference*1.005,stop=reference*.98,target=reference*1.04)

def size(capital,risk,entry,stop,costs=Costs(),allocation=.20):
    if not all(math.isfinite(x) for x in (capital,risk,entry,stop,allocation)) or not (capital>0 and 0<risk<=.02 and 0<stop<entry and 0<allocation<=1): raise ValueError('Invalid risk inputs')
    # Risk includes estimated entry/exit fees, adverse stop slippage, not gap risk.
    fill=entry*(1+costs.slippage); exit=stop*(1-costs.slippage)
    hi=int(capital*allocation/fill); lo=0
    while lo<hi:
        q=(lo+hi+1)//2; buy=q*fill; sell=q*exit; fee=costs.fee(buy,True)
        if buy+fee<=capital*allocation and buy-sell+fee+costs.fee(sell,False)<=capital*risk: lo=q
        else: hi=q-1
    q=lo; buy=q*fill; sell=q*exit
    return {'qty':q,'capital_required':buy+costs.fee(buy,True) if q else 0,'planned_loss':buy-sell+costs.fee(buy,True)+costs.fee(sell,False) if q else 0,'risk_budget':capital*risk,'reward_risk':None}

def replay(bars,decision,plan,horizon,capital=1e6,risk=.01,costs=Costs()):
    """Order valid only at next open; no optimistic intrabar limit fills."""
    rows=bars.loc[bars.index>pd.Timestamp(decision)].iloc[:horizon]
    if rows.empty: return {'status':'awaiting_entry'}
    first=rows.iloc[0]; o=float(first.open)
    if not plan['entry_low']<=o<=plan['entry_high']: return {'status':'expired_no_entry','entry_date':str(rows.index[0].date())}
    q=size(capital,risk,plan['entry_high'],plan['stop'],costs)['qty']
    if not q: return {'status':'insufficient_capital'}
    entry=o*(1+costs.slippage); buy=q*entry; bf=costs.fee(buy,True)
    for i,(date,row) in enumerate(rows.iterrows()):
        if row.open<=plan['stop']: raw=float(row.open); status='stop_gap'
        elif row.open>=plan['target']: raw=plan['target']; status='target_gap_conservative'
        elif row.low<=plan['stop']: raw=plan['stop']; status='stop_loss' # stop first if both touched
        elif row.high>=plan['target']: raw=plan['target']; status='target'
        elif i==horizon-1: raw=float(row.close); status='time_exit'
        else: continue
        exit=raw*(1-costs.slippage); sell=q*exit; sf=costs.fee(sell,False); pnl=sell-buy-bf-sf; tax=costs.reserve(pnl+costs.stt*(buy+sell),rows.index[0],date)
        return dict(status=status,entry_date=str(rows.index[0].date()),exit_date=str(date.date()),entry=entry,exit=exit,qty=q,fees=bf+sf,tax_reserve=tax,net_pnl=pnl-tax,net_return=(pnl-tax)/(buy+bf))
    return {'status':'open_paper','entry_date':str(rows.index[0].date()),'entry':entry,'qty':q}

def evaluate(bars,predictions,horizon,threshold,costs=Costs()):
    # Use non-overlapping full outcome windows even if an early stop/target occurs.
    records=[]; next_i=0; capital=1e6
    for p in predictions:
        i=bars.index.get_loc(pd.Timestamp(p['date']))
        if i<next_i or p['probability_up']<threshold or p['expected_gross_return']<=0: continue
        if i+horizon>=len(bars): continue
        next_i=i+horizon+1; r=replay(bars,p['date'],levels(float(bars.close.iloc[i])),horizon,capital,costs=costs)
        records.append({'decision':p['date'],'probability':p['probability_up'],**r}); capital+=r.get('net_pnl',0)
    closed=[r for r in records if 'net_pnl' in r]; wins=sum(r['net_pnl']>0 for r in closed)
    return {'records':records,'selected':len(records),'trades':len(closed),'wins':wins,'win_rate':wins/len(closed) if closed else None,'net_return':capital/1e6-1,'threshold':threshold,'risk_fraction':.01,'allocation_cap':.20,'initial_capital':1e6}
