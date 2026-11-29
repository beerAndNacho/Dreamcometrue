from datetime import date,timedelta
from math import exp
import pytest
from app.entry_exit import hp_endpoint,hp_signal,evaluate,ratio_reference,monthly_close
from app.analysis import month_before
def test_hp_endpoint_and_no_future():
    assert hp_endpoint([100]*120)==pytest.approx(0,abs=1e-6)
    assert hp_endpoint([100*exp(.002*i) for i in range(120)])==pytest.approx(0,abs=1e-6)
    vals=[100]*119+[80]
    assert hp_endpoint(vals)<-3
    d=date(2026,11,28)
    rows=[(d-timedelta(days=121-i),v) for i,v in enumerate([100]*119+[80,84])]
    h=hp_signal(rows)
    assert h['previous']==hp_endpoint([v for _,v in rows[:-1]])
    assert h['value']==hp_endpoint([v for _,v in rows[1:]])
    assert hp_signal(rows[:-1]) is None
def test_ratio_no_missing_or_lookahead():
    d=date(2026,10,1);a={month_before(d,i):100 for i in range(37)};b={k:10 for k in a}
    a[d]=70
    x=ratio_reference('test',a,b,d,1,36,105,date(2026,11,28))
    assert x['state']=='낮은 수준' and x['gap_pct']==-30 and x['samples']==36
    b.pop(month_before(d,12))
    assert ratio_reference('test',a,b,d,1,36,105,date(2026,11,28))['gap_pct'] is None
    assert not monthly_close([(date(2026,11,27),100)],date(2026,11,28))
def test_missing_holds_and_rate_spread_not_direction():
    d=date(2026,11,28)
    rows=[(d-timedelta(days=21-i),3+i*.01) for i in range(21)]
    v=evaluate(d,{'kr10y':rows,'kr3y':[(k,x+.2) for k,x in rows]}, {})
    assert v['state']=='판단 보류' and not v['complete']
    r=next(x for x in v['checks'] if x['id']=='rates')
    assert r['state']=='금리 부담' and r['value']==-.2
    assert all(x['value'] is None for x in evaluate(d,{}, {},True)['checks'])
