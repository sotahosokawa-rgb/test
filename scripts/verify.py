import glob, gzip, json, pandas as pd, numpy as np
recs = []
for f in glob.glob('od/*/*.jsonl.gz'):
    for l in gzip.open(f, 'rt', encoding='utf-8'):
        r = json.loads(l)
        if r.get('kind') == 'odds': recs.append(r)
races = pd.read_csv('dkp/races.csv', dtype={'venue': str}); ent = pd.read_csv('dkp/entries.csv', dtype={'venue': str, 'pos_raw': str})
pay = pd.read_csv('dkp/payouts.csv', dtype={'venue': str, 'combo': str})
races['hd'] = races.date.str.replace('-', ''); races['key'] = races.hd + races.venue + races.rno.astype(str).str.zfill(2)
print('races', len(races), races.hd.value_counts().sort_index().to_dict())
od = pd.DataFrame([dict(key=r['hd'] + r['jcd'] + str(r['rno']).zfill(2), tag=r['tag'], page=r['page'], st=r.get('status'), err=r.get('error'), r=r) for r in recs])
od['t'] = np.where(od.tag.str.startswith('final'), 'final', od.tag)
for page in ['odds2tf', 'oddstf', 'odds3t']:
    x = od[(od.page == page) & od.err.isna()]
    cov = {t: round(float(races.key.isin(x[x.t == t].key).mean()), 4) for t in ['T-10', 'T-5', 'T-2', 'T-1', 'final']}
    fin = x[(x.t == 'final') & (x.st == 'final')]
    cov['final_confirmed'] = round(float(races.key.isin(fin.key).mean()), 4)
    print(page, cov)
x = od[(od.page == 'oddstf') & od.err.isna() & (od.t == 'T-2')]
races['has'] = races.key.isin(x.key)
print('T-2 coverage by day', races.groupby('hd').has.mean().round(4).to_dict())
ent['hd'] = ent.date.str.replace('-', ''); ent['key'] = ent.hd + ent.venue + ent.rno.astype(str).str.zfill(2)
refund = set(ent[ent.pos_raw.isin(['F', 'L0', 'L1', 'K0', 'K1', '欠', 'L', 'K'])].key)
pay['hd'] = pay.date.str.replace('-', ''); pay['key'] = pay.hd + pay.venue + pay.rno.astype(str).str.zfill(2)
P = pay.groupby(['key', 'bet']).apply(lambda g: dict(zip(g.combo, g.amount)), include_groups=False).to_dict()
fin = od[(od.t == 'final') & (od.st == 'final') & od.err.isna()].drop_duplicates(['key', 'page'], keep='last')
res = {}
for _, row in fin.iterrows():
    if row.key in refund: continue
    r = row.r
    if row.page == 'odds2tf': checks = [('exacta', r.get('exacta', {})), ('quinella', r.get('quinella', {}))]
    elif row.page == 'oddstf': checks = [('win', r.get('win', {}))]
    elif row.page == 'odds3t': checks = [('trifecta', r.get('odds', {}))]
    else: checks = []
    for bet, o in checks:
        pm = P.get((row.key, bet))
        if not pm: continue
        for c, a in pm.items():
            if not str(c).replace('-', '').replace('=', '').isdigit(): continue
            oc = o.get(c) or o.get(str(c))
            if oc is None and bet == 'win' and isinstance(o, dict): oc = o.get(int(c))
            ok = oc is not None and round(float(oc) * 100) == a
            res.setdefault(bet, [0, 0]); res[bet][0] += ok; res[bet][1] += 1
print('final odds x100 == payout (返還除外):', {k: f'{v[0]}/{v[1]}' for k, v in res.items()})
