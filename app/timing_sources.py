"""ECOS timing inputs using the existing configured key, exact identities and units.

Separate caches avoid changing the established indicator catalog and never mix
old and new statistical definitions. No credentials in stored rows or errors.
"""
from datetime import date,timedelta
import csv,io,re,logging
from . import providers as p
from .analysis import month_before
from .entry_exit import SPECS,monthly_close
from .market_diagnosis import number
from .db import DEMO

def norm(v):return re.sub(r'[\s(),·.,\-]','',str(v or '')).lower()
# Fixed published candidates; verify returned codes, names, units every run.
CANDIDATES={'m2':('161Y006','BBHA00','M'),'gdp':('200Y105','1400','Q'),'market_cap':('802Y001','0183000','D')}
def date_of(raw,freq):
    s=str(raw or '')
    if freq=='Q':
        m=re.fullmatch(r'(\d{4})Q([1-4])',s)
        if not m:raise ValueError('quarter')
        return date(int(m[1]),1+3*(int(m[2])-1),1)
    fmt=r'\d{8}' if freq=='D' else r'\d{6}'
    if not re.fullmatch(fmt,s):raise ValueError('period')
    return p.period(s)
def request_period(d,freq):
    return f'{d.year}Q{(d.month-1)//3+1}' if freq=='Q' else d.strftime('%Y%m%d' if freq=='D' else '%Y%m')
def pages(client,key,service,tail='',size=1000):
    rows=[];offset=1
    for _ in range(100):
        j=p.get(client,f'https://ecos.bok.or.kr/api/{service}/{key}/json/kr/{offset}/{offset+size-1}/'+tail).json()
        block=j.get(service)
        if not isinstance(block,dict):raise p.DataError('ECOS '+service+' 응답 없음')
        batch=block.get('row',[])
        if not isinstance(batch,list) or any(not isinstance(r,dict) for r in batch):raise p.DataError('ECOS 행 형식 오류')
        rows.extend(batch);offset+=len(batch)
        if offset>int(block.get('list_total_count',len(rows))):return rows
        if not batch:raise p.DataError('ECOS 불완전 페이지')
    raise p.DataError('ECOS 페이지 제한')
def valid_name(kind,stat,item,unit):
    s,i,u=norm(stat),norm(item),norm(unit)
    if kind=='nsi':
        return '뉴스심리지수' in s and i in ('뉴스심리지수','뉴스심리지수nsi','nsi') and u in ('지수','pt','100','기준100','장기평균100','')
    if kind=='m2':
        return 'm2' in s and '평잔' in s and '원계열' in s and i in ('m2','m2평잔','m2평잔원계열','광의통화m2','광의통화m2평잔원계열') and u=='십억원'
    if kind=='gdp':
        return ('gdp' in s or '국내총생산' in s) and '원계열' in s and '명목' in s and i in ('국내총생산','국내총생산gdp','gdp') and u=='십억원'
    if kind=='market_cap':
        return ('주식' in s or '증권' in s) and '시가총액' in i and ('kospi' in i or '유가증권' in i or '코스피' in i) and 'kosdaq' not in i and '코스닥' not in i and u in ('억원','십억원')
    return False
def find_spec(client,key,asof,kind,tables=None):
    if tables is None:tables=pages(client,key,'StatisticTableList')
    found=set()
    freq={'nsi':'D','m2':'M','gdp':'Q','market_cap':'D'}[kind]
    max_age={'nsi':14,'m2':105,'gdp':190,'market_cap':14}[kind]
    for t in tables:
        code=str(t.get('STAT_CODE') or '')
        name=norm(t.get('STAT_NAME'))
        candidate={'nsi':'뉴스심리지수' in name,'m2':'m2' in name and '평잔' in name and '원계열' in name,'gdp':('gdp' in name or '국내총생산' in name) and '명목' in name and '원계열' in name,'market_cap':'주식' in name or '증권' in name}[kind]
        if not re.fullmatch(r'[0-9A-Z]+',code) or not candidate or t.get('SRCH_YN')=='N' or any(x in name for x in ('구지표','구계열','폐지','구편제')):continue
        for item in pages(client,key,'StatisticItemList',code):
            if item.get('CYCLE')!=freq or not valid_name(kind,t.get('STAT_NAME'),item.get('ITEM_NAME'),item.get('UNIT_NAME')):continue
            # Parent/child dimensions cannot be safely fetched as a single item.
            if item.get('P_ITEM_CODE') not in (None,'','*'):continue
            try:end=date_of(item.get('END_TIME'),freq)
            except ValueError:continue
            ic=str(item.get('ITEM_CODE') or '')
            if 0<=(asof-end).days<=max_age and re.fullmatch(r'[0-9A-Za-z*]+',ic):found.add((code,ic,freq))
    if len(found)!=1:raise p.DataError('현행 ECOS 통계 항목 단일 식별 실패: '+kind)
    return next(iter(found))
def normalize_rows(kind,spec,rows,asof,start):
    code,item,freq=spec;out={};units=set()
    for r in rows:
        if r.get('STAT_CODE')!=code or r.get('ITEM_CODE1')!=item or any(r.get('ITEM_CODE'+str(i)) not in (None,'') for i in (2,3,4)):
            raise p.DataError('ECOS 계열 식별 불일치')
        if not valid_name(kind,r.get('STAT_NAME'),r.get('ITEM_NAME1'),r.get('UNIT_NAME')):
            raise p.DataError('ECOS 항목명/단위 불일치')
        unit=norm(r.get('UNIT_NAME'));units.add(unit)
        try:d=date_of(r.get('TIME'),freq)
        except ValueError:raise p.DataError('ECOS 관측일 형식 오류') from None
        v=p.number(r.get('DATA_VALUE'))
        if not start<=d<=asof or v is None or v<=0:continue
        if kind=='market_cap' and unit=='억원':v/=10
        if d in out and out[d]!=v:raise p.DataError('ECOS 동일 관측일 복수 값')
        out[d]=v
    if len(units)!=1 or not out:raise p.DataError('ECOS 자료 없음/단위 혼합')
    if kind=='market_cap':out=monthly_close(sorted(out.items()),asof)
    elif freq=='M':out={d:v for d,v in out.items() if month_before(d,-1)<=asof}
    elif freq=='Q':out={d:v for d,v in out.items() if month_before(d,-3)<=asof}
    if not out:raise p.DataError('완료된 관측기간 없음')
    return [{'date':str(d),'value':v,'identity':code+':'+item+':'+freq,'origin':'ecos'} for d,v in sorted(out.items())]
def collect_aux(client,cfg,asof,full=True):
    from . import kr_market as km
    from .exports_press import collect_exports
    key=cfg.get('ECOS_API_KEY','').strip()
    tables=None
    for kind in ('nsi','m2','gdp','market_cap'):
        cache='timing:'+kind
        try:
            if not key or key=='sample':raise p.NotConfigured('ECOS 실제 인증키 필요')
            start=asof-timedelta(days=90) if kind=='nsi' else month_before(asof,72)
            def fetch(spec):
                code,item,freq=spec
                rows=pages(client,key,'StatisticSearch',f'{code}/{freq}/{request_period(start,freq)}/{request_period(asof,freq)}/{item}')
                parsed=normalize_rows(kind,spec,rows,asof,start)
                if (asof-date.fromisoformat(parsed[-1]['date'])).days>SPECS[kind][3]:
                    raise p.DataError('ECOS 계열 최신 관측값 부족')
                return parsed
            parsed=None
            if kind in CANDIDATES:
                try:parsed=fetch(CANDIDATES[kind])
                except (p.DataError,ValueError):pass
            if parsed is None:
                if tables is None:tables=pages(client,key,'StatisticTableList')
                parsed=fetch(find_spec(client,key,asof,kind,tables))
            km.store(cache,parsed,merge=False)
        except Exception as e:
            message=str(e) if isinstance(e,(p.NotConfigured,p.DataError)) else type(e).__name__
            km.store(cache,error=message)
    try:collect_exports(client,asof,full=full)
    except Exception:
        logging.getLogger(__name__).warning('Public exports collection failed; previous data preserved')
def parse_exports(content,asof):
    reader=csv.DictReader(io.StringIO(content.lstrip('\ufeff')))
    if reader.fieldnames!=['date','daily_exports_usd_100m']:raise ValueError('CSV header')
    out={}
    for r in reader:
        if None in r or len(out)>=400:raise ValueError('CSV row limit')
        d=date.fromisoformat(r['date'])
        if str(d)!=r['date'] or d.day!=1 or d<date(1990,1,1) or month_before(d,-1)>asof or d in out:raise ValueError('date')
        v=p.number(r['daily_exports_usd_100m'])
        if v is None or not 0<v<=10000:raise ValueError('value')
        out[d]=v
    if not out:raise ValueError('empty')
    return [{'date':str(d),'value':v,'identity':'MOTIR:daily-average-exports:USD100M','origin':'manual_official'} for d,v in sorted(out.items())]
def read_aux(asof,demo=DEMO):
    from . import kr_market as km
    aux={};status={}
    for kind,(name,unit,freq,max_age,url) in SPECS.items():
        if demo:
            dates=[asof-timedelta(days=i) for i in range(30,0,-1)] if freq=='D' else [month_before(asof,i) for i in range(72,0,-1) if freq!='Q' or month_before(asof,i).month in (1,4,7,10)]
            anchors={'nsi':101,'exports':25,'m2':4000000,'gdp':600000,'market_cap':2200000}
            rows=[(d,anchors[kind]*(1+i*.001)) for i,d in enumerate(dates)]
            obj={'state':'demo','message':'가상 자료','updated':None};identity='demo'
        else:
            obj=km.cached('timing:'+kind);rows=[];identity=None
            origin='manual_official' if kind=='exports' else 'ecos'
            if kind=='exports':
                from .exports_press import IDENTITY,has_history,VIEW
                auto=km.cached('timing:exports:auto')
                raw=auto['rows']
                valid_auto=auto['state']=='ok' and bool(raw) and all(x.get('identity')==IDENTITY and x.get('origin')=='customs_press' and str(x.get('source','')).startswith(VIEW) for x in raw)
                manual_current=obj['state']=='ok' and bool(obj['rows']) and obj['rows'][-1]['date']>=str(month_before(asof,1))
                if valid_auto and (has_history(raw,asof) or not manual_current):
                    obj=auto;origin='customs_press'
            if obj['state']=='ok':
                raw=obj['rows'];identities={x.get('identity') for x in raw}
                expected_origin=origin
                if len(identities)==1 and None not in identities and all(x.get('origin')==expected_origin for x in raw):
                    try:
                        rows=[(date.fromisoformat(x['date']),x['value']) for x in raw]
                        if not all(number(v) and v>0 for _,v in rows) or any(b[0]<=a[0] for a,b in zip(rows,rows[1:])):rows=[]
                        else:identity=next(iter(identities))
                    except (TypeError,ValueError,KeyError):rows=[]
        latest=rows[-1][0] if rows else None
        good=bool(latest and 0<=(asof-latest).days<=max_age)
        if kind=='exports' and not demo and asof.day>10 and latest!=month_before(asof,1):good=False
        aux[kind]=rows if good else []
        status[kind]={'name':name,'unit':unit,'state':obj['state'],'fresh':good,'period':str(latest) if latest else None,'count':len(rows),'identity':identity,'message':obj['message'],'source':(obj['rows'][-1].get('source',url) if not demo and kind=='exports' and origin=='customs_press' and rows else url),'origin':'demo' if demo else origin}
    return aux,status
