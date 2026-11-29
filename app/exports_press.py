"""No-key monthly daily-average exports from Customs press releases on korea.kr.

Only completed, whole-month provisional releases, with explicit working-day
adjusted values and agency/date checks. No calculation from calendar days.
A bounded public archive crawl and known article locators are fallbacks; a
changed page format is an error, not a zero or invented observation.
"""
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urlparse,parse_qs
import re,time
from .analysis import month_before
from . import providers as p

HOST='www.korea.kr'
LIST='https://'+HOST+'/briefing/pressReleaseList.do'
VIEW='https://'+HOST+'/briefing/pressReleaseView.do?newsId='
MOBILE_VIEW='https://m.korea.kr/briefing/pressReleaseView.do?newsId='
IDENTITY='KCS:whole-month:daily-average-exports:USD100M:press-v1'
# Verified government article locators, not hard-coded market observations.
SEEDS=('156787472','156783871','156776326')
TITLE=re.compile(r"(?:(20\d{2})|'(\d{2}))년(1[0-2]|[1-9])월(?:및연간)?(?:월간)?수출입현황(?:\[잠정치\]|\(잠정치\))")
DEC=r'(\d{1,3}(?:\.\d{1,4})?)'
VALUES=re.compile(r"조업일수\[(.*?)\]고려시일평균수출액\[\('(\d{2})\.(\d{1,2})\.\)"+DEC+r"(?:억달러)?,\('(\d{2})\.(\d{1,2})\.\)"+DEC+r"억달러\]")
WORK=re.compile(r"\('(\d{2})\)"+DEC+r"일")
def compact(s):
    return re.sub(r'\s+','',str(s or '').replace('’',"'").replace('‘',"'").replace('＇',"'"))
def title_month(s):
    s=compact(s).split('-보도자료')[0].split('-대통령실브리핑')[0]
    m=TITLE.fullmatch(s)
    if not m:return None
    return date(int(m[1]) if m[1] else 2000+int(m[2]),int(m[3]),1)

class Page(HTMLParser):
    def __init__(self,body):
        super().__init__(convert_charrefs=True)
        self.text=[];self.headings=[];self.links=[];self.capture=None;self.anchor=None;self.skip=0
        self.feed(body)
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in ('script','style','noscript'):self.skip+=1;return
        if self.skip:return
        if tag in ('title','h1','h2','h3','h4'):self.capture=(tag,[])
        if tag=='meta' and a.get('property')=='og:title':self.headings.append(a.get('content',''))
        if tag=='a':self.anchor=(a,[])
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript'):
            self.skip=max(0,self.skip-1);return
        if self.skip:return
        if self.capture and tag==self.capture[0]:
            self.headings.append(''.join(self.capture[1]));self.capture=None
        if tag=='a' and self.anchor:
            a,t=self.anchor;self.links.append((a,''.join(t)));self.anchor=None
    def handle_data(self,s):
        if self.skip:return
        self.text.append(s)
        if self.capture:self.capture[1].append(s)
        if self.anchor:self.anchor[1].append(s)
def article_id(attrs):
    raw=attrs.get('href','')
    u=urlparse(raw)
    if u.scheme in ('','https') and u.netloc in ('',HOST,'m.korea.kr','korea.kr') and u.path.endswith('/pressReleaseView.do'):
        ids=parse_qs(u.query).get('newsId',[])
        if len(ids)==1 and re.fullmatch(r'\d{9}',ids[0]):return ids[0]
    # Some public list pages use a view() JS link instead of an href.
    for v in (raw,attrs.get('onclick','')):
        if re.search(r'(?:view|detail)',v,re.I):
            ids=re.findall(r"['\"](\d{9})['\"]",v)
            if len(set(ids))==1:return ids[0]
    return None
def discover(body,asof):
    out={}
    for a,t in Page(body).links:
        month=title_month(t) or title_month(a.get('title',''))
        ident=article_id(a)
        if ident and month and month_before(asof,60)<=month<month_before(asof,0):
            out[ident]=month
    return out
def parse_release(body,ident,asof):
    if not re.fullmatch(r'\d{9}',ident):raise ValueError('article id')
    page=Page(body)
    months={m for t in page.headings if (m:=title_month(t))}
    if len(months)!=1:raise ValueError('whole-month provisional title required')
    month=months.pop()
    text=compact(''.join(page.text))
    release_dates=set()
    for m in re.finditer(r'(20\d{2})[.\-/](\d{1,2})[.\-/](\d{1,2})관세청',text):
        try:d=date(*map(int,m.groups()))
        except ValueError:continue
        if month_before(month,-1)<=d<=asof and (d-month_before(month,-1)).days<=10:release_dates.add(d)
    if len(release_dates)!=1 or month>=month_before(asof,0):raise ValueError('agency/publication date')
    published=release_dates.pop()
    matches=set(m.groups() for m in VALUES.finditer(text))
    if len(matches)!=1:raise ValueError('explicit average export values required')
    work,old_year,old_month,old,new_year,new_month,new=matches.pop()
    old_date=month_before(month,12)
    if (int(old_year),int(old_month),int(new_year),int(new_month))!=(old_date.year%100,old_date.month,month.year%100,month.month):raise ValueError('period mismatch')
    wd=WORK.findall(work)
    if len(wd)!=2 or [int(y) for y,v in wd]!=[old_date.year%100,month.year%100] or any(not 15<=float(v)<=31 or float(v)*2!=int(float(v)*2) for y,v in wd):raise ValueError('whole-month working days')
    rows=[]
    for d,v,w in ((old_date,old,wd[0][1]),(month,new,wd[1][1])):
        value=float(v)
        if not 0<value<=10000:raise ValueError('value range')
        rows.append({'date':str(d),'value':value,'working_days':float(w),'identity':IDENTITY,'origin':'customs_press','source':VIEW+ident,'published':str(published),'release_month':str(month),'basis':'prior_year_comparison' if d==old_date else 'provisional'})
    return rows
def has_history(rows,asof,n=37):
    periods={r['date'] for r in rows}
    return all(str(month_before(asof,i)) in periods for i in range(1,n+1))
def fetch_public(client,url,deadline,params=None):
    remaining=deadline-time.monotonic()
    if remaining<=0:raise p.DataError('공개자료 수집 시간 제한')
    # Optional public sources must not hold up the main collection with retries.
    # Use the mobile text page for press releases.
    r=client.get(url,params=params,timeout=min(8.0,remaining))
    if r.status_code!=200 or len(r.content)>4_000_000:
        raise p.DataError('공개자료 응답 오류')
    return r.text
def collect_exports(client,asof,full=False):
    from . import kr_market as km
    key='timing:exports:auto'
    previous=km.cached(key)
    old=[r for r in previous['rows'] if r.get('identity')==IDENTITY and r.get('origin')=='customs_press']
    if previous['state']=='ok' and has_history(old,asof):return
    by={r['date']:r for r in old}
    candidates={i:None for i in SEEDS}
    known={r.get('source') for r in old}
    # Search only a bounded number of public pages. Do not assume a query filter
    # is honored. A short/duplicate page stops scanning, missing months stay missing.
    seen=set();failed=0;parsed=0;deadline=time.monotonic()+(45 if full else 20)
    for idx in range(1,13 if full else 6):
        try:
            res=fetch_public(client,LIST,deadline,{'repCode':'B00003','pageIndex':idx,'srchWord':'수출입'})
            page=Page(res)
            signature=tuple(sorted(set(v for a,t in page.links if (v:=article_id(a)))))
            if not signature or signature in seen:break
            seen.add(signature);candidates.update(discover(res,asof))
        except Exception:failed+=1;break
        time.sleep(.3)
    # Latest verified seeds first, then discovered whole-month articles.
    ordered=list(SEEDS)+[i for i,d in sorted(candidates.items(),key=lambda v:v[1] or date.min,reverse=True) if i not in SEEDS]
    for ident in ordered[:30 if full else 12]:
        if time.monotonic()>=deadline:break
        month=candidates[ident]
        if VIEW+ident in known:continue
        try:
            result=parse_release(fetch_public(client,MOBILE_VIEW+ident,deadline),ident,asof)
            if month and result[-1]['date']!=str(month):raise ValueError('list title mismatch')
            for row in result:
                prev=by.get(row['date'])
                # Prefer the more recently published official observation; never
                # replace a newer vintage with an older archive comparison.
                if not prev or row['published']>prev.get('published','') or (row['published']==prev.get('published') and row['basis']=='provisional'):
                    by[row['date']]=row
            parsed+=1
        except Exception:failed+=1
        time.sleep(.3)
    if parsed:
        km.store(key,[by[d] for d in sorted(by)][-400:],merge=False)
    elif not old or (str(month_before(asof,1)) not in by and asof.day>10):
        km.store(key,error='관세청 월간 보도자료 신규 관측 미확인 · 기존 자료 보존')
    # If a previously captured month is still current, retain it even if the
    # optional historical backfill did not find additional records.
