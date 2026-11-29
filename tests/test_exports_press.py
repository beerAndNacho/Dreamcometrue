from datetime import date
import pytest
from app.exports_press import parse_release,discover,has_history,title_month
from app.analysis import month_before
D=date(2026,11,29)
TITLE='2026년 10월 수출입 현황 [잠정치]'
# Minimal public-release fixture: observed official wording and numbers,
# https://m.korea.kr/briefing/pressReleaseView.do?newsId=156787472
def body(title=TITLE,stamp='2026.11.02 관세청',values="※ 조업일수[(’25)20.0 일,(’26)22.0 일]고려 시 일평균수출액[(’25.10.)29.8,(’26.10.)52.4 억 달러] 76.1% 증가"):
    return '<h1>'+title+'</h1><p>'+stamp+'</p><div>'+values+'</div>'
def test_exact_month_two_values_and_provenance():
    r=parse_release(body(),'156787472',D)
    assert [(x['date'],x['value']) for x in r]==[('2025-10-01',29.8),('2026-10-01',52.4)]
    assert r[-1]['working_days']==22 and r[-1]['basis']=='provisional'
    assert r[0]['basis']=='prior_year_comparison' and r[0]['published']=='2026-11-02'
def test_fail_closed():
    for kwargs in ({'title':'2026년 10월 1일 ~ 10월 20일 수출입 현황 [잠정치]'},{'title':'2026년 10월 월간 수출입 현황 [확정치]'},{'stamp':'2026.11.02 다른기관'},{'stamp':'2026.12.02 관세청'},{'values':'전체 수출 1153억 달러'},{'values':"조업일수[('25)10.5일,('26)13.0일]고려시일평균수출액[('25.10.)28.6,('26.10.)47.4억달러]"}):
        with pytest.raises(ValueError):parse_release(body(**kwargs),'156787472',D)
def test_list_and_history():
    html='<a href="/briefing/pressReleaseView.do?newsId=156787472">'+TITLE+'</a><a href="/briefing/pressReleaseView.do?newsId=156787473">2026년 10월 1일 ~ 10월 20일 수출입 현황 [잠정치]</a>'
    assert discover(html,D)=={'156787472':date(2026,10,1)}
    assert title_month('’25년 12월 및 연간 수출입 현황 [잠정치]')==date(2025,12,1)
    assert has_history([{'date':str(month_before(D,i))} for i in range(1,38)],D)
    assert not has_history([{'date':str(month_before(D,i))} for i in range(1,37)],D)

def test_public_request_bounded_and_errors(monkeypatch):
    from app.exports_press import fetch_public
    from app import exports_press as p
    import httpx
    monkeypatch.setattr(p.time,'monotonic',lambda:100)
    calls=[]
    def response(req):
        calls.append(req);return httpx.Response(503)
    with httpx.Client(transport=httpx.MockTransport(response)) as c:
        with pytest.raises(Exception):fetch_public(c,p.MOBILE_VIEW+'156787472',103)
        assert len(calls)==1
        assert calls[0].extensions['timeout']['read']==3
        with pytest.raises(Exception):fetch_public(c,p.MOBILE_VIEW+'156787472',100)
        assert len(calls)==1
