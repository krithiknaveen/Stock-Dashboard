from dataclasses import dataclass,asdict
import numpy as np
import pandas as pd

@dataclass(frozen=True)
class Costs:
    brokerage_rate:float=0.; brokerage_cap:float=20.; stt:float=.001; exchange:float=.0000297; sebi:float=.000001; gst:float=.18; stamp:float=.00015; dp_sell:float=15.34; slippage:float=.0005; stcg:float=.20; ltcg:float=.125; ltcg_exemption:float=125000.; cess:float=.04
    def fee(self,amount,buy):
        brokerage=min(amount*self.brokerage_rate,self.brokerage_cap); service=brokerage+amount*(self.exchange+self.sebi)
        return service*(1+self.gst)+amount*self.stt+(amount*self.stamp if buy else self.dp_sell)
    def reserve(self,gain,entry,exit):
        # Conservative per-trade reserve: no loss offsets or annual exemption assumed for short trades.
        # Long term helper assumes exemption unused; benchmark is gross, not a taxable security.
        long=exit>entry+pd.DateOffset(months=12)
        return max(0,gain-(self.ltcg_exemption if long else 0))*(self.ltcg if long else self.stcg)*(1+self.cess)

def simulate(d,benchmark,pred,threshold=.65,capital=1_000_000,horizon=5,costs=Costs()):
    if horizon<2 or not 0.5<=threshold<=1 or capital<=0: raise ValueError('Invalid simulation settings')
    start=d.index.get_loc(pred.index[0])+1; end=d.index.get_loc(pred.index[-1])+horizon
    cash=float(capital); pos=None; trades=[]; equity=[]; signals=[]; first_b=benchmark.loc[d.index[start],'open']; pmap=pred.to_dict()
    for i in range(start,end+1):
        date=d.index[i]; row=d.iloc[i]; decision=d.index[i-1]; prob=pmap.get(decision); exited=False
        if prob is not None:
            state='below threshold' if prob<threshold else 'position occupied' if pos else 'eligible'; record={'decision':str(decision.date()),'probability':float(prob),'status':state}; signals.append(record)
            if state=='eligible':
                price=float(row.open)*(1+costs.slippage); qty=int(cash/price)
                while qty>0 and qty*price+costs.fee(qty*price,True)>cash: qty-=1
                if qty:
                    fee=costs.fee(qty*price,True); cash-=qty*price+fee; pos=(i,price,qty,fee,record); record['status']='entered'
                else: record['status']='insufficient cash'
        if pos and i==pos[0]+horizon-1:
            j,entry,qty,bfee,record=pos; price=float(row.close)*(1-costs.slippage); proceeds=qty*price; sfee=costs.fee(proceeds,False); net=proceeds-sfee-qty*entry-bfee; tax=costs.reserve(net+costs.stt*(qty*entry+proceeds),d.index[j],date); cash+=proceeds-sfee-tax
            trade={'decision':record['decision'],'entry_date':str(d.index[j].date()),'exit_date':str(date.date()),'entry':entry,'exit':price,'qty':qty,'fees':bfee+sfee,'tax_reserve':tax,'net_pnl':net-tax,'net_return':(net-tax)/(qty*entry+bfee)}; trades.append(trade); record['status']='closed'; record['net_pnl']=net-tax; pos=None
        equity.append({'date':str(date.date()),'strategy':cash+(pos[2]*float(row.close) if pos else 0),'nifty':capital*float(benchmark.loc[date,'close'])/first_b})
    values=np.array([capital]+[e['strategy'] for e in equity]); returns=values[1:]/values[:-1]-1; dd=values/np.maximum.accumulate(values)-1; gains=[t['net_pnl'] for t in trades]; wins=sum(g>0 for g in gains); losses=sum(g<0 for g in gains)
    return {'threshold':threshold,'trades':trades,'signals':signals,'equity':equity,'metrics':{'trades':len(trades),'win_rate':wins/len(trades) if trades else None,'win_loss_count_ratio':wins/losses if losses else None,'avg_trade_return':float(np.mean([t['net_return'] for t in trades])) if trades else None,'net_return':float(values[-1]/capital-1),'nifty_gross_return':equity[-1]['nifty']/capital-1,'max_drawdown':float(-dd.min()),'sharpe_zero_rf':float(np.sqrt(252)*returns.mean()/returns.std(ddof=1)) if len(returns)>1 and returns.std(ddof=1)>0 else None,'fees':sum(t['fees'] for t in trades),'tax_reserve':sum(t['tax_reserve'] for t in trades)}}
