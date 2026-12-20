import pandas as pd, json, re, datetime as dt, sys
K='/home/claude/fb/reports/kit/'; OUT='/home/claude/fb/reports/2026-12-20/'
import os; os.makedirs(OUT, exist_ok=True)
d=pd.read_csv('/home/claude/fb/data/prices.csv'); d=d[d['rank']==1].copy()
d['ts']=pd.to_datetime(d.checked_at_utc); d=d.sort_values('ts'); d['cd']=d.checked_at_sgt.str[:10]
fd=dt.date.fromisoformat
fmtd=lambda s:fd(s).strftime('%a %-d %b')
deps=sorted(d.depart.unique())
# ---- latest / first / week range
g=d.groupby('depart').price_per_person_sgd
last=d.groupby('depart').tail(1).set_index('depart')
first=d.groupby('depart').head(1).set_index('depart').price_per_person_sgd
wk=d[d.ts>=d.ts.max()-pd.Timedelta(days=7)].groupby('depart').price_per_person_sgd
t=pd.DataFrame({'now':last.price_per_person_sgd,'first':first,'wlo':wk.min(),'whi':wk.max(),'lo':g.min()}).round(0)
t['chg']=t.now-t['first']; t=t.sort_values(['now','chg'])
c0,c1=fd(d.cd.min()),fd(d.cd.max())
rng=f"{c0.strftime('%-d %b')}–{c1.strftime('%-d %b %Y')}"
NOTE=f"Data: Google Flights · Flight Scout bot<br>Hourly checks · {rng}<br>Not financial advice"
mn=t.now.min(); best=t[t.now<=mn+0.5].index.tolist(); plan=t.loc['2027-06-01','now']
save=round((plan-mn)*7/10)*10
# ---- heatmap columns (every 4 days)
cols=[]; x=c0
while x<=c1: cols.append(x); x+=dt.timedelta(days=4)
if (c1-cols[-1]).days>=2: cols=cols[1:]+[c1]  # keep 8 incl latest
cols=cols[-8:]
rows=[]
for dep in deps:
    s=d[d.depart==dep]; r=[]
    for cday in cols:
        w=s[(s.cd<=cday.isoformat())&(s.cd>=(cday-dt.timedelta(days=2)).isoformat())]
        r.append(None if w.empty else int(round(w.price_per_person_sgd.iloc[-1])))
    rows.append([dep,r])
vals=[v for _,r in rows for v in r if v]
lo,hi=min(vals),max(vals)
D={'cols':[c.strftime('%-d') for c in cols],'mons':[c.strftime('%b').upper() for c in cols],'rows':rows}
# ---- best time to buy (vs each flight's 7-day rolling median, removes the downtrend)
d2=d.set_index('ts'); base=d2.groupby('depart').price_per_person_sgd.transform(lambda s:s.rolling('7D',center=True,min_periods=1).median())
d['diff']=(d2.price_per_person_sgd-base).values
DOW=['Mon','Tue','Wed','Thu','Fri','Sat','Sun']
m=d.pivot_table(index='check_dow',columns='check_hour_sgt',values='diff',aggfunc='mean').reindex(DOW).reindex(columns=range(24))
M={k:[None if pd.isna(v) else round(float(v),1) for v in r] for k,r in m.iterrows()}
cells=sorted((v,k,h) for k,r in M.items() for h,v in enumerate(r) if v is not None)
fh=lambda h:('12am' if h==0 else f'{h}am' if h<12 else '12pm' if h==12 else f'{h-12}pm')
cheap=' · '.join(f"{k} {fh(h)}" for v,k,h in cells[:3]); dear=f"{cells[-1][1]} {fh(cells[-1][2])}"
gap=int(max(abs(c[0]) for c in cells)+0.999)
# ===== 1 heatmap
h=open(K+'heatmap_template.html').read()
h=re.sub(r'const D=\{.*?\};',lambda _:'const D='+json.dumps(D)+';',h,flags=re.S)
h=re.sub(r'const M=\{.*?\};',lambda _:'const M='+json.dumps(M)+';',h,flags=re.S)
h=h.replace('(v-781)/(1120-781)',f'(v-{lo-1})/({hi+1}-{lo-1})')
h=h.replace("D.cols.map(c=>`<div class=\"h\">${c}<br>NOV</div>`)","D.cols.map((c,i)=>`<div class=\"h\">${c}<br>${D.mons[i]}</div>`)")
h=re.sub(r'Cheapest: <b>.*?</b>',f'Cheapest: <b>{cheap}</b>',h); h=re.sub(r'Priciest: <b>.*?</b>',f'Priciest: <b>{dear}</b>',h)
h=re.sub(r'Early signal:.*?</div>',f'{(c1-c0).days+1} days of data; gaps under S${gap} per person, so timing barely matters.</div>',h)
cards=[(f"S${mn:,.0f}","Cheapest: "+" & ".join(fmtd(x) for x in best[:2])),(f"S${plan:,.0f}","Planned Tue 1 Jun departure"),(f"S${save:,.0f}",f"Saved for 7 by flying {fd(best[0]).strftime('%-d %b')}")]
h=re.sub(r'<div class="cards">.*?</div>\n<div class="foot">','<div class="cards">\n'+''.join(f' <div class="card"><b>{a}</b><span>{b}</span></div>\n' for a,b in cards)+'</div>\n<div class="foot">',h,flags=re.S)
h=re.sub(r'Data: Google Flights.*?Not financial advice',NOTE,h,flags=re.S)
h=h.replace('so far · vs each flight\'s usual price','so far · vs each flight\'s price that week')
open(OUT+'1.html','w').write(h)
# ===== 2 cheapest dates
c=open(K+'cheapest_dates_template.html').read()
lo2,hi2=t.wlo.min(),t.whi.max(); pos=lambda v:(v-lo2)/(hi2-lo2)*100
R=''
for i,(dep,r) in enumerate(t.iterrows(),1):
    cls='r'+(' top' if i<=2 else '')+(' plan' if dep=='2027-06-01' else '')
    ch=f'<span class="flat">● flat</span>' if abs(r.chg)<10 else (f'<span class="dn">▼ S${-r.chg:.0f}</span>' if r.chg<0 else f'<span class="up">▲ S${r.chg:.0f}</span>')
    R+=(f'<div class="{cls}"><div class="k">{i}</div><div class="dd">{fd(dep).strftime("%-d %b")}<small>{fd(dep).strftime("%a")}</small></div>\n'
        f'<div class="p">S${r.now:,.0f}<small>S${r.now*7:,.0f} for 7</small></div><div class="ch">{ch}</div>'
        f'<div class="rb"><i style="left:{pos(r.wlo):.1f}%;width:{max(1.5,pos(r.whi)-pos(r.wlo)):.1f}%"></i><b style="left:{pos(r.now):.1f}%"></b></div></div>')
c=re.sub(r'(<div class="hd">.*?</div></div>\n).*?(\n<div class="leg">)',lambda m_:m_.group(1)+R+m_.group(2),c,flags=re.S)
c=c.replace("<div>SINCE 18 NOV</div>",f"<div>SINCE {c0.strftime('%-d %b').upper()}</div>").replace("ranked by today's fare",f"ranked by latest fare ({c1.strftime('%-d %b')})")
c=re.sub(r'Data: Google Flights.*?Not financial advice',NOTE,c,flags=re.S)
open(OUT+'2.html','w').write(c)
json.dump(dict(t=t.reset_index().to_dict('records'),cheap=cheap,dear=dear,gap=gap,save=save,rng=rng,n=len(d)),open('/home/claude/build/stats.json','w'),default=str,indent=1)
print(t.to_string()); print(cheap,'|',dear,gap,save,rng,len(d),cols)
