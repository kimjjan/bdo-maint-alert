"""검은사막(한국) 점검 공지 → 디스코드 알림 봇 (밤 시간에는 맨션 없이 조용히).

GitHub Actions에서 10분마다 실행된다.
1) 공식 홈페이지 공지 목록에서 '점검' 공지를 찾아 점검 시작·종료 시각을 읽고 state.json에 저장
2) 저장된 시각을 기준으로 '30분 전 / 시작 / 시간 변경 / 종료' 알림을 한 번씩만 보낸다
   (점검 중에는 홈페이지도 닫히므로, 알림은 미리 저장해 둔 시각으로 판단한다)
"""
import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
BASE = "https://www.kr.playblackdesert.com"
LIST_URL = BASE + "/ko-KR/News/Notice"
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
WEEKDAYS = "월화수목금토일"

def _env_int(name, default):
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


# ---- 설정 (GitHub 저장소 Settings → Variables 에서 바꿀 수 있음)
PRE_MINUTES = _env_int("PRE_MINUTES", 30)        # 몇 분 전에 미리 알릴지
MENTION = os.environ.get("MENTION", "").strip() or "@everyone"   # @everyone / @here / 역할ID / none
QUIET_START = _env_int("QUIET_START", 22)        # 이 시각부터 (KST, 시)
QUIET_END = _env_int("QUIET_END", 8)             # 이 시각 전까지는 맨션 없이 조용히 보냄
START_GRACE = timedelta(minutes=90)   # 실행이 늦어져도 이 시간 안이면 '시작' 알림을 보냄
END_FALLBACK = timedelta(hours=2)     # 예정 종료 후 이만큼 지나도 [완료]가 없으면 '종료 예정 시각 지남' 알림
KEEP_DAYS = 14


# ---------------------------------------------------------------- 가져오기
def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", "replace")


def strip_tags(s):
    s = re.sub(r"<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).replace("\xa0", " ")


def remove_struck(s):
    """취소선 처리된 글자(바뀌기 전 시각)를 지운다."""
    s = re.sub(r"<span[^>]*line-through[^>]*>.*?</span>", "", s, flags=re.I | re.S)
    s = re.sub(r"<(del|s|strike)\b[^>]*>.*?</\1>", "", s, flags=re.I | re.S)
    return s


def parse_list(page):
    """공지 목록에서 점검 공지(카테고리 [공지])만 고른다."""
    items = []
    for m in re.finditer(r'<a[^>]+href="([^"]*groupContentNo=(\d+)[^"]*)"[^>]*>(.*?)</a>', page, re.S):
        href, no, inner = html.unescape(m.group(1)), m.group(2), m.group(3)
        cate = re.search(r'class="thum_cate[^"]*"[^>]*>(.*?)</em>', inner, re.S)
        title = re.search(r'class="line_clamp"[^>]*>(.*?)</span>', inner, re.S)
        if not title:
            continue
        cate_t = strip_tags(cate.group(1)).strip() if cate else ""
        title_t = " ".join(strip_tags(title.group(1)).split())
        if "공지" not in cate_t or "점검" not in title_t:
            continue
        if "홈페이지" in title_t and not re.search(r"서비스|서버|거래소|게임", title_t):
            continue  # 홈페이지만 점검하는 공지는 제외
        items.append({"no": no, "url": href if href.startswith("http") else BASE + href, "title": title_t})
    # 같은 번호 중복 제거
    seen, out = set(), []
    for it in items:
        if it["no"] not in seen:
            seen.add(it["no"])
            out.append(it)
    return out


def parse_detail(page, now):
    """상세 공지에서 (시작, 종료, 완료여부, 완료시각)을 읽는다. 첫 번째 '점검 일시'가 게임 서버 점검이다."""
    body_at = page.find('class="contents_area')
    body = page[body_at:] if body_at >= 0 else page
    text = strip_tags(remove_struck(body))
    title_m = re.search(r"<title>(.*?)</title>", page, re.S)
    title = html.unescape(title_m.group(1)).strip() if title_m else ""

    start = end = None
    line_m = re.search(r"점검\s*일시\s*:?\s*([^\n]+)", text)
    if line_m:
        line = line_m.group(1)
        d = re.search(r"(?:(\d{4})\s*년\s*)?(\d{1,2})\s*월\s*(\d{1,2})\s*일", line)
        if d:
            year = int(d.group(1)) if d.group(1) else now.year
            month, day = int(d.group(2)), int(d.group(3))
            rest = line[d.end():]
            times = list(re.finditer(r"(익일\s*)?(\d{1,2})\s*:\s*(\d{2})", rest))
            if times:
                base = datetime(year, month, day, tzinfo=KST)
                t0 = times[0]
                start = base + timedelta(hours=int(t0.group(2)), minutes=int(t0.group(3)))
                if len(times) >= 2:
                    t1 = times[1]
                    end = base + timedelta(hours=int(t1.group(2)), minutes=int(t1.group(3)))
                    if t1.group(1) or end <= start:
                        end += timedelta(days=1)
                else:
                    h = re.search(r"약\s*(\d+(?:\.\d+)?)\s*시간", rest)
                    if h:
                        end = start + timedelta(hours=float(h.group(1)))
                    mnt = re.search(r"약\s*(\d+)\s*분", rest)
                    if not h and mnt:
                        end = start + timedelta(minutes=int(mnt.group(1)))

    done_m = re.search(r"([^\n]*?)점검이?\s*(?:모두\s*)?(?:종료|완료)되었습니다", text)
    completed = "[완료]" in title or bool(done_m)
    done_at = None
    if done_m:
        tm = re.findall(r"(\d{1,2})\s*:\s*(\d{2})", done_m.group(1))
        if tm and start:
            hh, mm = map(int, tm[-1])
            done_at = start.replace(hour=hh, minute=mm)
            if done_at < start:
                done_at += timedelta(days=1)
    return {"title": title, "start": start, "end": end, "completed": completed, "done_at": done_at}


# ---------------------------------------------------------------- 상태
def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")


def iso(dt):
    return dt.isoformat() if dt else None


def dt(s):
    return datetime.fromisoformat(s) if s else None


def fmt(d):
    return f"{d.month}/{d.day}({WEEKDAYS[d.weekday()]}) {d:%H:%M}" if d else "미정"


def kind_of(title):
    for key, name in (("정기", "정기점검"), ("임시", "임시점검"), ("긴급", "긴급점검"), ("거래소", "통합 거래소 점검")):
        if key in title:
            return name
    return "점검"


# ---------------------------------------------------------------- 디스코드
def is_quiet(now):
    h = now.astimezone(KST).hour
    if QUIET_START == QUIET_END:
        return False
    if QUIET_START < QUIET_END:
        return QUIET_START <= h < QUIET_END
    return h >= QUIET_START or h < QUIET_END


def mention_text(now):
    """(메시지 앞에 붙일 맨션 글자, 조용한 시간 여부)"""
    if MENTION.lower() == "none" or is_quiet(now):
        return "", True
    if MENTION.isdigit():                 # 역할 ID만 적은 경우
        return f"<@&{MENTION}> ", False
    return MENTION + " ", False


def allowed_mentions():
    m = MENTION.lower()
    if m in ("@everyone", "@here"):
        return {"parse": ["everyone"]}
    if MENTION.isdigit():
        return {"parse": [], "roles": [MENTION]}
    return {"parse": []}



def send(content):
    url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if os.environ.get("DRY_RUN") or not url:
        print("[보내지 않음/DRY_RUN]", content)
        return True
    body = json.dumps({"content": content, "allowed_mentions": allowed_mentions()}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            print("디스코드 전송", r.status, content.splitlines()[0])
        return True
    except Exception as e:  # 실패하면 다음 실행 때 다시 시도
        print("디스코드 전송 실패:", e, file=sys.stderr)
        return False


# ---------------------------------------------------------------- 판단
def update_from_site(state, now):
    try:
        items = parse_list(fetch(LIST_URL))
    except Exception as e:
        print("공지 목록을 못 읽음(점검 중일 수 있음):", e, file=sys.stderr)
        return
    for it in items[:6]:
        try:
            info = parse_detail(fetch(it["url"]), now)
        except Exception as e:
            print("상세 공지를 못 읽음:", it["url"], e, file=sys.stderr)
            continue
        if not info["start"]:
            print("시각을 찾지 못함:", it["title"])
            continue
        rec = state.get(it["no"])
        if rec is None:
            rec = {"sent": {}}
            last = info["end"] or info["start"]
            # 처음 본 공지가 이미 끝난 것이면 조용히 기록만 (첫 실행 때 옛날 공지로 알림 폭탄 방지)
            if info["completed"] or now > last + timedelta(hours=1):
                rec["sent"] = {"pre": True, "start": True, "end": True}
            state[it["no"]] = rec
        rec.update({
            "title": it["title"], "url": it["url"], "kind": kind_of(it["title"]),
            "start": iso(info["start"]), "new_end": iso(info["end"]),
            "completed": info["completed"] or rec.get("completed", False),
            "done_at": iso(info["done_at"]) or rec.get("done_at"),
            "seen": iso(now),
        })
        rec.setdefault("end", iso(info["end"]))


def decide(state, now):
    M = mention_text(now)[0]
    for no, rec in sorted(state.items()):
        sent = rec["sent"]
        start, end = dt(rec.get("start")), dt(rec.get("end"))
        new_end = dt(rec.get("new_end"))
        kind, link = rec.get("kind", "점검"), rec.get("url", "")
        if not start:
            continue

        # 종료 시각 변경(연장·단축) 알림
        if new_end and end and new_end != end:
            informed = sent.get("pre") or sent.get("start")
            if not informed or rec.get("completed") or now >= max(new_end, end):
                rec["end"] = iso(new_end)  # 아직 안내 전이거나 이미 끝났으면 조용히 갱신
                end = new_end
            elif send(f"{M}⚠️ 검은사막 {kind} 시간 변경\n종료 예정 {fmt(end)} → **{fmt(new_end)}**\n{link}"):
                rec["end"] = iso(new_end)
                end = new_end
        elif new_end and not end:
            rec["end"] = iso(new_end)
            end = new_end

        if not sent.get("pre") and start - timedelta(minutes=PRE_MINUTES) <= now < start:
            if send(f"{M}⏰ {PRE_MINUTES}분 뒤 검은사막 {kind} 시작!\n🕔 {fmt(start)} ~ {fmt(end)}\n{link}"):
                sent["pre"] = True
        if not sent.get("start") and start <= now < start + START_GRACE and not rec.get("completed"):
            sent["pre"] = True
            if send(f"{M}🔧 지금 검은사막 {kind} 시작했어요\n종료 예정: {fmt(end)}\n{link}"):
                sent["start"] = True
        if now >= start + START_GRACE:
            sent.setdefault("start", True)
            sent.setdefault("pre", True)

        if not sent.get("end"):
            if rec.get("completed"):
                at = dt(rec.get("done_at"))
                when = f" ({fmt(at)} 종료)" if at else ""
                if send(f"{M}✅ 검은사막 {kind} 끝났어요! 이제 접속할 수 있어요{when}\n{link}"):
                    sent["end"] = True
            elif end and now >= end + END_FALLBACK:
                if send(f"{M}🕐 검은사막 {kind} 종료 예정 시각({fmt(end)})이 지났어요\n(공지에 아직 [완료] 표시는 없어요)\n{link}"):
                    sent["end"] = True

    # 오래된 기록 정리
    for no in [n for n, r in state.items() if dt(r.get("start")) and now - dt(r["start"]) > timedelta(days=KEEP_DAYS)]:
        del state[no]


def main():
    now = datetime.now(KST)
    if os.environ.get("NOW"):  # 테스트용
        now = datetime.fromisoformat(os.environ["NOW"])
    if os.environ.get("SEND_TEST") == "true":
        send(f"{mention_text(datetime.now(KST))[0]}🧪 검은사막 점검 알림봇 테스트 메시지예요. 이 메시지가 보이면 설정 완료!")
    state = load_state()
    if not os.environ.get("SKIP_FETCH"):
        update_from_site(state, now)
    decide(state, now)
    save_state(state)


if __name__ == "__main__":
    main()
