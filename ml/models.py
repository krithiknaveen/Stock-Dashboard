import numpy as np
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from xgboost import XGBClassifier
from lightgbm import LGBMClassifier
import torch
from torch import nn

class SequenceNet(nn.Module):
    def __init__(self,p):
        super().__init__(); self.lstm=nn.LSTM(p,16,batch_first=True); self.out=nn.Linear(16,1)
    def forward(self,x): return self.out(self.lstm(x)[0][:,-1]).squeeze(-1)

def sequences(x,lookback=12):
    # Causal windows ending on the feature date. Initial rows padded with first observed row.
    return np.stack([np.concatenate([np.repeat(x[:1],max(0,lookback-i-1),axis=0),x[max(0,i-lookback+1):i+1]]) for i in range(len(x))]).astype('float32')

class Ensemble:
    def __init__(self,seed=42,epochs=8): self.seed=seed; self.epochs=epochs
    def fit(self,x,labels,train,cal):
        if len(set(labels[train]))<2 or len(set(labels[cal]))<2: raise ValueError('Train and calibration windows need both classes')
        self.xgb=XGBClassifier(n_estimators=60,max_depth=3,learning_rate=.05,subsample=.9,colsample_bytree=.9,n_jobs=1,random_state=self.seed,eval_metric='logloss')
        self.lgb=LGBMClassifier(n_estimators=60,max_depth=3,num_leaves=7,learning_rate=.05,verbosity=-1,n_jobs=1,random_state=self.seed)
        self.xgb.fit(x[train],labels[train]); self.lgb.fit(x[train],labels[train]); self.scaler=StandardScaler().fit(x[train]); seq=sequences(self.scaler.transform(x)); self.seq=seq
        torch.manual_seed(self.seed); torch.set_num_threads(1); self.net=SequenceNet(x.shape[1]); opt=torch.optim.Adam(self.net.parameters(),lr=.003); loss=nn.BCEWithLogitsLoss(); gen=torch.Generator().manual_seed(self.seed)
        a=torch.tensor(seq[train]); b=torch.tensor(labels[train],dtype=torch.float32)
        self.net.train()
        for _ in range(self.epochs):
            for ids in torch.randperm(len(a),generator=gen).split(64):
                opt.zero_grad(); err=loss(self.net(a[ids]),b[ids]); err.backward(); opt.step()
        # Regularized logistic stacking on strictly later disjoint calibration data.
        self.meta=LogisticRegression(C=.5,random_state=self.seed).fit(self.raw(x,cal),labels[cal]); return self
    def raw(self,x,ids):
        self.net.eval()
        with torch.no_grad(): p=torch.sigmoid(self.net(torch.tensor(sequences(self.scaler.transform(x))[ids]))).numpy()
        return np.column_stack([self.xgb.predict_proba(x[ids])[:,1],self.lgb.predict_proba(x[ids])[:,1],p])
    def predict(self,x,ids): return self.meta.predict_proba(self.raw(x,ids))[:,1]
    def explain(self,x,ids,names):
        # Exact tree SHAP of XGBoost raw margin; explicitly not full-ensemble attribution.
        import shap
        values=np.asarray(shap.TreeExplainer(self.xgb).shap_values(x[ids])); return [[{'feature':names[j],'xgb_log_odds_contribution':float(v[j])} for j in np.argsort(np.abs(v))[-3:][::-1]] for v in values]
