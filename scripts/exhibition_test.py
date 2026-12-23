import pandas as pd, numpy as np, lightgbm as lgb, gzip, json
from scipy.optimize import minimize
W='/home/claude/test_work/out/'
K=['date','venue','rno','boat']
e=pd.read_csv(W+'entries.csv',usecols=K+['finish','exhibition','st_flag'])
p=pd.read_csv(W+'program.csv',usecols=K+['reg','age','weight','cls','nat_win','nat_2r','loc_win','loc_2r','motor_2r','boat_2r'])
r=pd.read_csv(W+'races.csv',usecols=['date','venue','rno','weather','wind_dir','wind_speed','wave'])
d=p.merge(e,on=K).merge(r,on=K[:3]).drop_duplicates(K)
d=d.sort_values(K).reset_index(drop=True)
g=d.groupby(K[:3],sort=False)
ok=(g.boat.transform('size')==6)&(g.exhibition.transform('count')==6)&(g.finish.transform(lambda s:0).eq(0))
d=d[ok]
win=(d.finish==1).astype(int); d=d[win.groupby([d.date,d.venue,d.rno]).transform('sum')==1].reset_index(drop=True)
d['cls']=d.cls.map({'A1':3,'A2':2,'B1':1,'B2':0})
g=d.groupby(K[:3],sort=False)
base=['boat','venue','age','weight','cls','nat_win','nat_2r','loc_win','loc_2r','motor_2r','boat_2r']
for c in ['cls','nat_win','loc_win','motor_2r','weight']:
    d[c+'_d']=d[c]-g[c].transform('mean'); base.append(c+'_d')
d['exh_d']=d.exhibition-g.exhibition.transform('mean')
d['exh_r']=g.exhibition.rank()
d['exh_z']=d.exh_d/g.exhibition.transform('std').replace(0,np.nan)
d['wdir']=d.wind_dir.astype('category').cat.codes; d['wth']=d.weather.astype('category').cat.codes
extra=['exhibition','exh_d','exh_r','exh_z','wind_speed','wave','wdir','wth']
d['y']=(d.finish==1).astype(int)
tr=d.date<'2023-07-01'; es=(d.date>='2023-07-01')&(d.date<'2023-10-01'); ev=d.date>='2023-10-01'
print('races',len(d)//6,'train',tr.sum()//6,'earlystop',es.sum()//6,'eval',ev.sum()//6)
out=d[ev][K+['y','st_flag']].copy()
for name,f in [('base',base),('exh',base+extra)]:
    m=lgb.train(dict(objective='binary',learning_rate=0.03,num_leaves=63,min_data_in_leaf=500,feature_fraction=0.9,verbose=-1,num_threads=2,seed=1),
        lgb.Dataset(d[tr][f],d[tr].y),3000,valid_sets=[lgb.Dataset(d[es][f],d[es].y)],callbacks=[lgb.early_stopping(100,verbose=False)])
    pr=m.predict(d[ev][f]).reshape(-1,6); pr/=pr.sum(1,keepdims=True)
    out['p_'+name]=pr.ravel()
    print(name,'trees',m.best_iteration,'win logloss',-np.log(pr.ravel()[out.y.values==1]).mean(),'top1',(pr.argmax(1)==out.y.values.reshape(-1,6).argmax(1)).mean())
out.to_pickle('/home/claude/test_work/pred.pkl')
# ---- market comparison on exacta (final odds)
combos=[(i,j) for i in range(6) for j in range(6) if i!=j]
I=np.array([c[0] for c in combos]); J=np.array([c[1] for c in combos])
od={}
for l in gzip.open('/mnt/user-data/uploads/Documents/boatrace/dev_exacta_202310_202409.jsonl.gz','rt'):
    j=json.loads(l); x=j['exacta']
    v=[x.get(f'{a+1}-{b+1}') for a,b in combos]
    if all(isinstance(t,(int,float)) and t>0 for t in v):
        h=str(j['hd']); od[(f'{h[:4]}-{h[4:6]}-{h[6:]}',int(j['jcd']),int(j['rno']))]=v
py=pd.read_csv(W+'payouts.csv'); py=py[(py.bet=='exacta')&(py.date>='2023-10-01')]
pay={(a,b,c):(x,float(y)) for a,b,c,x,y in zip(py.date,py.venue,py.rno,py.combo,py.amount) if x!='特払い'}
keys=list(zip(out.date.values[::6],out.venue.values[::6],out.rno.values[::6]))
pb=out.p_base.values.reshape(-1,6); px=out.p_exh.values.reshape(-1,6)
fl=out.st_flag.isin(['F','L']).values.reshape(-1,6)
rows=[];O=[];win_=[];pays=[]
for n,k in enumerate(keys):
    if k in od and k in pay:
        a,b=map(int,pay[k][0].split('-')); rows.append(n);O.append(od[k]);win_.append(combos.index((a-1,b-1)));pays.append(pay[k][1])
rows=np.array(rows);O=np.array(O,float);win_=np.array(win_);pays=np.array(pays)
q=1/O;q/=q.sum(1,keepdims=True)
dates=np.array([keys[n][0] for n in rows]); fit=dates<'2024-04-01'; te=~fit
print('odds races',len(rows),'fit',fit.sum(),'test',te.sum(),'winner-odds*100==payout',np.mean(np.abs(O[np.arange(len(rows)),win_]*100-pays)<1))
refund=(fl[rows][:,I]|fl[rows][:,J])
def probs(t,X):
    u=X@t;u-=u.max(1,keepdims=True);P=np.exp(u);return P/P.sum(1,keepdims=True)
def ll(P,m):return -np.log(P[np.arange(len(P)),win_[m]])
res={}
for name,pm in [('market',None),('base',pb),('exh',px)]:
    f=[np.log(q)]
    if pm is not None:
        s=np.log(pm[rows]); f+=[s[:,I],s[:,J]]
    X=np.stack(f,2)
    def obj(t):
        P=probs(t,X[fit]); Y=np.zeros_like(P);Y[np.arange(len(P)),win_[fit]]=1
        return ll(P,fit).mean(), np.einsum('nk,nkf->f',P-Y,X[fit])/len(P)
    t=minimize(obj,np.r_[1.0,np.zeros(X.shape[2]-1)],jac=True,method='BFGS').x
    P=probs(t,X[te]); res[name]=ll(P,te)
    print(name,'coef',t.round(3),'test logloss',res[name].mean())
    for th in (1.0,1.1,1.2,1.3):
        bet=(P*O[te]>th)&~refund[te]
        hit=bet[np.arange(len(P)),win_[te]]
        nb=bet.sum(); ret=(hit*pays[te]/100).sum()
        per=hit*pays[te]/100-bet.sum(1)
        rng=np.random.default_rng(0);bs=[]
        nr=bet.sum(1);gr=hit*pays[te]/100
        for _ in range(1000):
            s=rng.integers(0,len(P),len(P));bs.append(gr[s].sum()/max(nr[s].sum(),1))
        print('  EV>',th,'bets',int(nb),'hits',int(hit.sum()),'ROI',round(ret/max(nb,1),3),'95%',np.percentile(bs,[2.5,97.5]).round(3))
for a,b in [('market','base'),('base','exh'),('market','exh')]:
    df=res[a]-res[b];print(a,'-',b,df.mean(),'t',df.mean()/df.std()*len(df)**.5)
