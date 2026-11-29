"""Experimental Korean market timing checklist. No trades, forecast dates or allocations.

Market cap, NSI and daily-average exports must be sourced explicitly; an
ordinary exports growth series, OECD CLI or US M2 is never substituted.
HP uses trailing windows only. Thresholds are research hypotheses.
"""
from datetime import date,timedelta
from math import log,exp,sqrt,isfinite
from statistics import mean,median
from .analysis import month_before,cycle
from .market_diagnosis import number

VERSION='kr-timing-v1'
SPECS={
 'nsi':('한국은행 뉴스심리지수','지수','D',7,'https://ecos.bok.or.kr/'),
 'exports':('한국 전체 일평균 통관 수출','억 달러/조업일','M',75,'https://www.motir.go.kr/'),
 'm2':('한국 M2 평잔 원계열','십억 원','M',105,'https://ecos.bok.or.kr/'),
 'gdp':('한국 명목 GDP 원계열 분기액','십억 원','Q',190,'https://ecos.bok.or.kr/'),
 'market_cap':('유가증권시장 월말 시가총액','십억 원','M',105,'https://ecos.bok.or.kr/'),
}
NOTE='검증 전 탐색 규칙. 시장 전체의 분할매수·비중축소 검토 조건이며 개별 종목 매매 지시나 확률이 아닙니다. 금리차·HP·밸류에이션만으로 매매하지 마세요.'
def valid_rows(rows,asof,max_age,positive=False):
    rows=list(rows or [])
    if not rows:return []
    if any(not isinstance(d,date) or not number(v) or (positive and v<=0) for d,v in rows):return []
    if any(b[0]<=a[0] for a,b in zip(rows,rows[1:])):return []
    if not 0<=(asof-rows[-1][0]).days<=max_age:return []
    return rows
def consecutive(rows,n,gap):
    part=rows[-n:]
    return part if len(part)==n and all(0<(b[0]-a[0]).days<=gap for a,b in zip(part,part[1:])) else []
def hp_endpoint(values,lam=1600):
    """Solve (I + lambda D'D) trend by banded Cholesky, on log prices."""
    if len(values)<3 or any(not number(x) or x<=0 for x in values):return None
    y=[log(x) for x in values];n=len(y)
    d=[1.]*n;a=[0.]*n;b=[0.]*n
    for j in range(n-2):
        d[j]+=lam;d[j+1]+=4*lam;d[j+2]+=lam
        a[j+1]-=2*lam;a[j+2]-=2*lam;b[j+2]+=lam
    l=[0.]*n;m=[0.]*n;k=[0.]*n;z=[0.]*n
    for i in range(n):
        if i>=2:k[i]=b[i]/l[i-2]
        if i>=1:m[i]=(a[i]-(k[i]*m[i-1] if i>=2 else 0))/l[i-1]
        l[i]=sqrt(d[i]-m[i]**2-k[i]**2)
        z[i]=(y[i]-(m[i]*z[i-1] if i else 0)-(k[i]*z[i-2] if i>=2 else 0))/l[i]
    return round((exp(y[-1]-z[-1]/l[-1])-1)*100,6)
def hp_signal(rows):
    part=consecutive(rows,121,10)
    if not part:return None
    a=hp_endpoint([v for _,v in part[-120:]])
    b=hp_endpoint([v for _,v in part[:-1]])
    if a is None or b is None:return None
    # Prior window independently fitted, not prior residual of today's fit.
    state='회복 확인' if b<=-3 and a>b and a<0 else '과열 둔화' if b>=3 and a<b and a>0 else '침체' if a<=-3 else '과열' if a>=3 else '중립'
    return dict(value=a,previous=b,period=str(part[-1][0]),previous_period=str(part[-2][0]),state=state)
def monthly_close(rows,asof):
    result={}
    for d,v in rows:
        m=d.replace(day=1);end=month_before(m,-1)-timedelta(days=1)
        if end<asof and 0<=(end-d).days<=7:result[m]=v
    return result
def ratio_reference(label,num,den,anchor,step,n,max_age,asof):
    """Current ratio and median of exact consecutive prior periods."""
    out={'name':label,'value':None,'reference':None,'gap_pct':None,'period':None,'state':'판단 보류','samples':0}
    if not anchor or not 0<=(asof-anchor).days<=max_age:return out
    seq=[]
    for j in range(n+1):
        d=month_before(anchor,j*step);a=num.get(d);b=den.get(d)
        if not number(a) or not number(b) or min(a,b)<=0:return out
        v=a/b
        if not number(v):return out
        seq.append(v)
    center=median(seq[1:]);gap=(seq[0]/center-1)*100
    if not number(gap):return out
    out.update(value=round(seq[0],8),reference=round(center,8),gap_pct=round(gap,4),period=str(anchor),samples=n,state='낮은 수준' if gap<=-20 else '높은 수준' if gap>=20 else '중립')
    return out
def evaluate(asof,usable,aux,busy=False):
    def macro(k,age,positive=False):return valid_rows(usable.get(k,[]),asof,age,positive) if not busy else []
    def extra(k,positive=True):
        return valid_rows(aux.get(k,[]),asof,SPECS[k][3],positive) if not busy else []
    leading=macro('kr_leading',75); c=cycle(leading)
    direction='개선' if c.get('phase') in ('회복','확장') else '악화' if c.get('phase') in ('둔화','하강') else '중립' if c.get('phase')=='보합' else '판단 보류'
    checks=[{'id':'cycle','name':'경기선행지수 순환변동치','state':direction,'value':c.get('value'),'unit':'pt','period':c.get('date'),'detail':c.get('reason'),'source':'https://kosis.kr/'}]
    news=consecutive(extra('nsi'),14,4)
    nsi=mean(v for _,v in news[-7:]) if news else None
    prev=mean(v for _,v in news[:7]) if news else None
    state='판단 보류' if not news else '개선' if nsi>=100 and nsi>prev else '악화' if nsi<100 and nsi<prev else '중립'
    checks.append({'id':'nsi','name':'뉴스심리지수 최근 7개 관측 평균','value':round(nsi,4) if news else None,'unit':'pt','period':str(news[-1][0]) if news else None,'state':state,'detail':'직전 7개 관측 평균 '+str(round(prev,4))+' · 100 기준' if news else '일별 공식 NSI 14개 연속 관측 필요','source':SPECS['nsi'][4]})
    a=dict(macro('kr10y',7));b=dict(macro('kr3y',7));pairs=sorted(set(a)&set(b));rate=macro('kr_rate',7)
    # Latest on each curve must match; never silently carry forward one side.
    part=consecutive([(d,a[d]-b[d]) for d in pairs],21,10)
    rstate='판단 보류';gap=None;rp=None;rd='동일 날짜 국고채 3·10년 21개 관측 필요'
    if part and pairs[-1]==max(a)==max(b):
        first,last=part[0][0],part[-1][0];gap=a[last]-b[last];rp=str(last)
        da=a[last]-a[first];db=b[last]-b[first]
        rstate='금리 부담' if da>0 and db>0 else '금리 완화' if da<0 and db<0 else '혼조'
        rd=f'10년 {a[last]:.3f}% ({da:+.3f}%p), 3년 {b[last]:.3f}% ({db:+.3f}%p), 금리차 {gap:+.3f}%p. 역전·해소 단독 해석 금지.'
    checks.append({'id':'rates','name':'국고채 10년−3년 금리차','value':round(gap,6) if gap is not None else None,'unit':'%p','period':rp,'state':rstate,'detail':rd,'source':'https://ecos.bok.or.kr/'})
    checks.append({'id':'policy','name':'한국은행 기준금리 (참고)','value':rate[-1][1] if rate else None,'unit':'%','period':str(rate[-1][0]) if rate else None,'state':'관측' if rate else '판단 보류','detail':'정책금리와 시장금리는 별개이며 단독 방향 신호로 사용하지 않음.','source':'https://ecos.bok.or.kr/'})
    ex=extra('exports');em=dict(ex);ey=None;ep=None
    if ex:
        ed,v=ex[-1];old=em.get(month_before(ed,12))
        if number(old) and old>0 and month_before(ed,-1)<=asof:
            ey=(v/old-1)*100;ep=str(ed)
    checks.append({'id':'exports','name':'일평균 전체 수출 전년비','value':round(ey,4) if ey is not None else None,'unit':'% YoY','period':ep,'state':'판단 보류' if ey is None else '개선' if ey>0 else '악화' if ey<0 else '중립','detail':'산업통상부 공식 조업일수 보정 월간 통관 수출 (사용자 확인 등록 자료). 총액/달력 일수 대체 금지.','source':SPECS['exports'][4]})
    price=macro('kospi',7,True);hp=hp_signal(price)
    checks.append({'id':'hp','name':'코스피 HP 추세 괴리','value':hp['value'] if hp else None,'unit':'%','period':hp['period'] if hp else None,'state':hp['state'] if hp else '판단 보류','detail':('직전 독립 추세 괴리 '+str(hp['previous'])+'% · ' if hp else '')+'120개 저장 관측, 로그가격, lambda=1600, ±3% 탐색 기준. 후행·끝점 오차 가능.','source':'https://ecos.bok.or.kr/'})
    cap=dict(extra('market_cap'));money=dict(extra('m2'));gdp=dict(extra('gdp'));px=monthly_close(price,asof)
    # Quarter-end market cap, compare to sum of the four completed nominal quarters.
    qcap={month_before(d,2):v for d,v in cap.items() if d.month in (3,6,9,12)}
    annual={}
    for d in gdp:
        vals=[gdp.get(month_before(d,3*j)) for j in range(4)]
        if all(number(v) and v>0 for v in vals) and month_before(d,-3)<=asof:annual[d]=sum(vals)
    def anchor(a,b):return max(set(a)&set(b),default=None)
    vals=[ratio_reference('코스피 / 일평균 수출',px,em,anchor(px,em),1,36,105,asof),
          ratio_reference('코스피 시총 / M2',cap,money,anchor(cap,money),1,36,135,asof),
          ratio_reference('분기말 코스피 시총 / 최근 4분기 명목 GDP',qcap,annual,anchor(qcap,annual),3,12,220,asof)]
    by={x['id']:x for x in checks};directions=[by[k]['state'] for k in ('cycle','nsi','exports')]
    complete=not busy and all(by[k]['state']!='판단 보류' for k in ('cycle','nsi','exports','rates','hp')) and all(x['gap_pct'] is not None for x in vals)
    cheap=sum(v['state']=='낮은 수준' for v in vals);rich=sum(v['state']=='높은 수준' for v in vals)
    improved=directions.count('개선');worse=directions.count('악화')
    state='판단 보류'
    if complete:
        if worse>=2 and (rich>=2 or rstate=='금리 부담' or hp['state']=='과열 둔화'):state='비중축소 검토'
        elif rich>=2 and hp['state']=='과열 둔화':state='차익실현 검토'
        elif improved>=2 and worse==0 and rstate!='금리 부담' and rich==0 and (cheap>=2 or hp['state']=='회복 확인'):state='분할매수 검토'
        else:state='관망·조건 확인'
    return {'version':VERSION,'asof':str(asof),'state':state,'complete':complete,'checks':checks,'valuation':vals,'note':NOTE,'conditions':['분할매수: 경기·심리·수출 중 2개 이상 개선, 악화 없음, 금리 동반 상승 아님, 고평가 참고 없음, 2개 가치비율 낮거나 HP 침체 후 회복','비중축소: 경기·심리·수출 중 2개 이상 악화 및 2개 가치비율 높음/금리 동반 상승/HP 과열 둔화 중 하나','차익실현: 2개 가치비율 높음 및 HP 과열 둔화','필수 자료나 비교 이력이 부족하면 판단 보류. 참고비율은 직전 36개월/12분기 중앙값 대비 ±20% 탐색 기준이며 적정주가 아님.']}
