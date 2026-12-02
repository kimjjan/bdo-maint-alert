import os, sys, json, importlib
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ["DRY_RUN"] = "1"
import bdo_alert as b

LIST_TMPL = '''<ul><li><a href="https://www.kr.playblackdesert.com/News/Notice/Detail?groupContentNo={no}&amp;countryType=ko-KR" style="cursor:pointer;" name="btnDetail" data-boardno="8653"> <p class="img_area"></p> <div class="desc_area"> <strong class="title"> <em class="thum_cate cate_noti">[공지]&nbsp;</em> <span class="line_clamp">{title}</span> <span class="icon_new"></span> <span class="desc">설명</span> <span class="date">2026.11.30</span> </strong> </div> </a></li>
<li><a href="https://www.kr.playblackdesert.com/News/Notice/Detail?groupContentNo=999&amp;countryType=ko-KR" name="btnDetail"><div class="desc_area"><strong class="title"><em class="thum_cate cate_update">[업데이트]&nbsp;</em> <span class="line_clamp">11월 26일(목) 임시 점검 업데이트 안내</span></strong></div></a></li>
<li><a href="https://www.kr.playblackdesert.com/News/Notice/Detail?groupContentNo=16541&amp;countryType=ko-KR" name="btnDetail"><div class="row"><div class="title_area"><span class="title line_clamp">[11월은 샤카투의 달] 데루스의 상점 COME BACK</span></div></div></a></li></ul>'''

DETAIL_TMPL = '''<html><head><title>[공지] {title} | 검은사막 한국</title><meta name="description" content="- 점검 일시 : 2026년 12월 2일(수) 05:00~09:00 10:00"></head><body>
<div class="contents_area editor_area js-childTagMaxWidthLimit">{done}
<h3><span style="color: #2880b9;"><strong>정기점검 안내</strong></span></h3>
<p><strong>- 점검 대상 : </strong>게임 서버 및 웹 통합 거래소</p>
<p><strong>- 점검 일시 : </strong>{when}</p>
<h3><span><strong>홈페이지 점검 안내</strong></span></h3>
<p><strong>- 점검 일시 : </strong>2026년 12월 2일(수) 05:00~07:00</p></div></body></html>'''

site = {}
def fake_fetch(url):
    if url == b.LIST_URL:
        if site.get("down"): raise OSError("maintenance")
        return LIST_TMPL.format(no=site["no"], title=site["title"])
    if site.get("down"): raise OSError("maintenance")
    return DETAIL_TMPL.format(title=site["title"], when=site["when"], done=site.get("done", ""))
b.fetch = fake_fetch

sent_msgs = []
b.send = lambda c: (sent_msgs.append(c), True)[1]

def run(now):
    st = b.load_state(); n = datetime.fromisoformat(now)
    b.update_from_site(st, n); b.decide(st, n); b.save_state(st)
    out = sent_msgs[:]; sent_msgs.clear(); return out

b.STATE_FILE = "/tmp/bdo_test_state.json"

def reset(): 
    if os.path.exists(b.STATE_FILE): os.remove(b.STATE_FILE)

# ---- 시나리오 1: 정기점검, 취소선으로 시간 변경, 이후 연장, 완료
reset()
site.update(no="16566", title="12월 2일(수) 서비스 정기점검 및 홈페이지 점검 안내",
            when='2026년 12월 2일(수) 05:00~<span style="text-decoration: line-through;">09:00</span> 10:00(5시간)', done="")
assert run("2026-12-01T20:00:00+09:00") == []
m = run("2026-12-02T04:32:00+09:00"); print(m); assert len(m)==1 and m[0].startswith("⏰") and "30분 뒤" in m[0] and "12/2(수) 05:00 ~ 12/2(수) 10:00" in m[0]
assert run("2026-12-02T04:45:00+09:00") == []
site["down"] = True   # 점검 중 홈페이지 닫힘
m = run("2026-12-02T05:07:00+09:00"); print(m); assert len(m)==1 and "시작했어요" in m[0]
assert run("2026-12-02T05:20:00+09:00") == []
site["down"] = False
site["when"] = '2026년 12월 2일(수) 05:00~<span style="text-decoration: line-through;">10:00</span> 11:00(6시간)'
m = run("2026-12-02T08:10:00+09:00"); print(m); assert len(m)==1 and "시간 변경" in m[0] and "11:00" in m[0]
assert run("2026-12-02T08:20:00+09:00") == []
site["title"] = "[완료] 12월 2일(수) 서비스 정기점검 및 홈페이지 점검 안내"
site["done"] = "<p>2026년 12월 2일 수요일 10:40, 검은사막 서비스 정기 점검이 종료되었습니다.</p>"
m = run("2026-12-02T10:50:00+09:00"); print(m); assert len(m)==1 and m[0].startswith("@everyone ✅") and "끝났어요" in m[0] and "10:40" in m[0]
assert run("2026-12-02T11:00:00+09:00") == []

# ---- 시나리오 2: 임시점검 '약 2시간', 30분 전 이후에 공지가 올라온 경우
reset()
site.update(no="16553", title="11월 26일(목) 서버 임시점검 안내", when="2026년 11월 26일(목) 05:00 ~ 약 2시간 소요 예정", done="", down=False)
m = run("2026-11-26T04:50:00+09:00"); print(m); assert len(m)==1 and "임시점검" in m[0] and "07:00" in m[0]
m = run("2026-11-26T05:03:00+09:00"); print(m); assert len(m)==1 and "시작" in m[0]
site["title"] = "[완료] 11월 26일(목) 서버 임시점검 안내"
site["done"] = "<p>2026년 11월 26일 목요일 06:40, 검은사막 서비스 임시 점검이 종료되었습니다.</p>"
m = run("2026-11-26T06:50:00+09:00"); print(m); assert len(m)==1 and "06:40" in m[0]

# ---- 시나리오 3: 첫 실행 때 이미 끝난 공지 → 알림 없음
reset()
m = run("2026-11-30T12:00:00+09:00"); print(m); assert m == []
assert run("2026-11-30T12:10:00+09:00") == []

# ---- 시나리오 4: [완료] 없이 예정 종료 2시간 지나면 대체 알림, 실행이 크게 밀려 시작 알림 시각을 놓친 경우
reset()
site.update(no="17000", title="12월 9일(수) 서비스 정기점검 안내", when="2026년 12월 9일(수) 05:00~09:00", done="")
assert run("2026-12-08T22:00:00+09:00") == []
m = run("2026-12-09T07:00:00+09:00"); print(m); assert m == []   # 시작 후 90분 지남 → 늦은 알림 안 보냄
m = run("2026-12-09T11:05:00+09:00"); print(m); assert len(m)==1 and "지났어요" in m[0]

# 목록 파싱: [업데이트]와 일반 공지는 제외
items = b.parse_list(LIST_TMPL.format(no="1", title="홈페이지 점검 안내"))
assert items == [], items
items = b.parse_list(LIST_TMPL.format(no="1", title="[완료] 11월 27일(금) 통합 거래소 점검 안내"))
assert len(items)==1 and b.kind_of(items[0]["title"]) == "통합 거래소 점검"
# 조용한 시간 (기본 22시~8시)
from datetime import timezone, timedelta
K = timezone(timedelta(hours=9))
assert b.is_quiet(datetime(2026,12,2,22,0,tzinfo=K)) and b.is_quiet(datetime(2026,12,2,7,59,tzinfo=K))
assert not b.is_quiet(datetime(2026,12,2,8,0,tzinfo=K)) and not b.is_quiet(datetime(2026,12,2,21,59,tzinfo=K))
assert b.mention_text(datetime(2026,12,2,12,0,tzinfo=K)) == ("@everyone ", False)
b.MENTION = "123456789"; assert b.mention_text(datetime(2026,12,2,12,0,tzinfo=K))[0] == "<@&123456789> " and b.allowed_mentions() == {"parse": [], "roles": ["123456789"]}
b.MENTION = "none"; assert b.mention_text(datetime(2026,12,2,12,0,tzinfo=K))[0] == ""
b.MENTION = "@everyone"
print("ALL OK")
