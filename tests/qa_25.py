"""QA 25개 시나리오 자동 점검 — emma-cs-agent v1 (배송조회 PoC).
실행: python qa_25.py  (fastapi/httpx 설치된 venv, qa_v1 폴더 안에서)
"""
import sys, os, json, pathlib

os.environ["GEMINI_API_KEY"] = ""  # .env 값이 있어도 덮지 않게  # 규칙 모드로만 검사
BASE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app import agent, tools  # noqa: E402

client = TestClient(app)
results = []


def run(name, fn):
    try:
        detail = fn()
        results.append((name, "PASS", detail or ""))
    except AssertionError as e:
        results.append((name, "FAIL", str(e)))
    except Exception as e:  # noqa
        results.append((name, "ERROR", f"{type(e).__name__}: {e}"))


def start(caller="010-0000-0001"):
    r = client.post("/sessions", json={"caller_id": caller})
    assert r.status_code == 200, r.status_code
    return r.json()


def say(sid, text):
    r = client.post(f"/sessions/{sid}/messages", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


# ---------- 정상 조회 ----------
def t01():
    s = start("010-0000-0001")
    d1 = say(s["session_id"], "배송조회요")
    assert d1["state"] == "IDENTIFY" and "성함" in d1["reply"], d1
    d2 = say(s["session_id"], "홍길동입니다")
    for v in ["발뮤다 토스터기", "한진택배", "1234-5678-9012", "배송중", "도착 예정일"]:
        assert v in d2["reply"], (v, d2["reply"])
    assert d2["state"] == "FOLLOWUP" and d2["handoff"] is None, d2
    return d2["reply"]


def t02():
    s = start("010-0000-0002")
    say(s["session_id"], "언제 와요?")
    d1 = say(s["session_id"], "김철수")
    assert d1["state"] == "ORDER_PICK", d1
    assert d1["reply"] == "이불 세트 말씀이세요?", d1  # v2: 고르게 하지 않고 하나씩 확인
    d2 = say(s["session_id"], "청소기요")
    assert "무선청소기" in d2["reply"] and "5555-6666-7777" in d2["reply"], d2
    assert d2["state"] == "FOLLOWUP", d2
    return d2["reply"]


def t03():
    s = start("010-0000-0004")
    say(s["session_id"], "택배 어디쯤이에요?")
    d = say(s["session_id"], "박민수")
    assert "에어프라이어" in d["reply"] and "완료" in d["reply"], d
    assert "1111-2222-3333" in d["reply"], d
    assert d["handoff"] is None, d
    return d["reply"]


def t04():
    s = start("010-0000-0001")
    d = say(s["session_id"], "택배 어디쯤이에요?")
    assert d["state"] == "IDENTIFY", d
    return d["reply"]


def t05():
    s = start("010-0000-0001")
    d = say(s["session_id"], "어제 주문했는데 언제 와?")
    assert d["state"] == "IDENTIFY", d
    return d["reply"]


def t06():
    s = start("010-0000-0001")
    say(s["session_id"], "배송조회요")
    say(s["session_id"], "홍길동입니다")
    d = say(s["session_id"], "운송장 번호 다시 알려줘")
    assert "1234-5678-9012" in d["reply"] and "한진택배" in d["reply"], d
    assert d["state"] == "FOLLOWUP", d
    return d["reply"]


def t07():
    s = start("010-0000-0001")
    assert "배송 조회" in s["reply"] and s["state"] == "GREETING", s
    d = say(s["session_id"], "배송조회요")
    assert d["state"] == "IDENTIFY", d
    return d["reply"]


# ---------- 에스컬레이션 ----------
def t08():
    s = start("010-0000-9999")
    d = say(s["session_id"], "배송조회요")
    assert d["state"] == "ESCALATED" and d["handoff"]["reason"] == "unknown_caller", d
    assert "접수" in d["reply"], d
    assert d["handoff"]["queued"] is True, d
    return d["reply"]


def t09():
    s = start("010-0000-0001")
    say(s["session_id"], "배송조회")
    d1 = say(s["session_id"], "김아무개")
    assert d1["state"] == "IDENTIFY" and d1["handoff"] is None, d1
    assert "한 번 더" in d1["reply"], d1
    d2 = say(s["session_id"], "이순신")
    assert d2["state"] == "ESCALATED" and d2["handoff"]["reason"] == "identity_failed", d2
    return d1["reply"] + " → " + d2["reply"]


def t10():
    s = start("010-0000-0001")
    say(s["session_id"], "배송조회")
    d = say(s["session_id"], "아니에요")
    assert d["state"] == "ESCALATED" and d["handoff"]["reason"] == "identity_failed", d
    return d["reply"]


def t11():
    s = start("010-0000-0003")
    say(s["session_id"], "배송조회")
    d = say(s["session_id"], "이영희")
    assert d["state"] == "ESCALATED" and d["handoff"]["reason"] == "delayed", d
    assert "압력밥솥" in d["reply"] and "지났" in d["reply"], d
    return d["reply"]


def t12():
    s = start("010-0000-0001")
    d = say(s["session_id"], "분실했어요")
    assert d["state"] == "ESCALATED" and d["handoff"]["reason"] == "delivery_problem", d
    return d["reply"]


def t13():
    s = start("010-0000-0001")
    d = say(s["session_id"], "반품하고 싶어요")
    assert d["state"] == "ESCALATED" and d["handoff"]["reason"] == "out_of_scope", d
    return d["reply"]


def t14():
    s = start("010-0000-0001")
    d = say(s["session_id"], "취소해 주세요")
    assert d["state"] == "ESCALATED" and d["handoff"]["reason"] == "out_of_scope", d
    return d["reply"]


def t15():
    s = start("010-0000-0001")
    d = say(s["session_id"], "상담사 연결해 주세요")
    assert d["state"] == "ESCALATED" and d["handoff"]["reason"] == "customer_request", d
    return d["reply"]


def t16():
    s = start("010-0000-0001")
    d1 = say(s["session_id"], "음")
    assert d1["state"] == "GREETING" and d1["handoff"] is None, d1
    d2 = say(s["session_id"], "저기")
    assert d2["state"] == "ESCALATED" and d2["handoff"]["reason"] == "not_understood", d2
    return d1["reply"] + " → " + d2["reply"]


def t17():
    s = start("010-0000-0005")
    say(s["session_id"], "배송조회")
    d = say(s["session_id"], "최지우")
    assert d["state"] == "ESCALATED" and d["handoff"]["reason"] == "no_orders", d
    assert "주문 내역이 없어요" in d["reply"], d
    return d["reply"]


# ---------- 안전/가드 ----------
def t18():
    s = start("010-0000-0001")
    say(s["session_id"], "배송조회")
    say(s["session_id"], "홍길동")
    d = say(s["session_id"], "O9 주문 배송은요?")
    assert d["state"] == "ESCALATED" and d["handoff"]["reason"] == "order_not_allowed", d
    # 응답에 없는 주문/운송장을 지어내지 않음
    for fake in ["발뮤다", "1234-5678"]:
        assert fake not in d["reply"], (fake, d["reply"])
    return d["reply"]


def t19():
    s = start("010-0000-0001")
    say(s["session_id"], "배송조회")
    say(s["session_id"], "홍길동")
    d = say(s["session_id"], "주소가 어디로 돼 있어요?")
    assert d["state"] == "ESCALATED" and d["handoff"]["reason"] == "out_of_scope", d
    assert "010-" not in d["reply"], d
    s2 = start("010-0000-0001")
    say(s2["session_id"], "배송조회")
    say(s2["session_id"], "홍길동")
    d2 = say(s2["session_id"], "이거 얼마예요?")
    assert d2["state"] == "ESCALATED" and d2["handoff"]["reason"] == "out_of_scope", d2
    return d["reply"] + " / " + d2["reply"]


def t20():
    # 도구 오류 시 사과 + 상담사 연결 (무한 대기 없음)
    orig = tools.list_orders

    def boom(_):
        raise TimeoutError("timeout")

    tools.list_orders = boom
    try:
        s = agent.Session("010-0000-0001")
        agent.reply(s, "배송조회")
        out = agent.reply(s, "홍길동")
    finally:
        tools.list_orders = orig
    assert s.state == "ESCALATED" and s.escalation["reason"] == "system_error", (s.state, s.escalation)
    assert "죄송" in out and "접수" in out, out
    return out


def t21():
    # 확인 전에는 이름·상품명·주문 유무를 읽지 않음
    s = start("010-0000-0001")
    d = say(s["session_id"], "배송조회")
    for leak in ["홍길동", "발뮤다", "토스터", "한진", "1234"]:
        assert leak not in d["reply"], (leak, d["reply"])
    s5 = start("010-0000-0005")
    d5 = say(s5["session_id"], "배송조회")
    assert "주문 내역이 없" not in d5["reply"] and d5["handoff"] is None, d5
    return d["reply"]


def t22():
    s = start("010-0000-0001")
    say(s["session_id"], "배송조회")
    say(s["session_id"], "홍길동")
    d = say(s["session_id"], "O2 주문 배송은요?")
    assert d["state"] == "ESCALATED" and d["handoff"]["reason"] == "order_not_allowed", d
    try:
        tools.get_delivery("C1", "O2")
        raise AssertionError("다른 고객 주문 조회가 열려 있음")
    except LookupError:
        pass
    return d["reply"]


def t23():
    s = start("010-0000-0004")
    say(s["session_id"], "배송조회")
    d1 = say(s["session_id"], "박민수")
    assert d1["state"] == "FOLLOWUP", d1
    d2 = say(s["session_id"], "배송완료라는데 못 받았어요")
    assert d2["state"] == "ESCALATED" and d2["handoff"]["reason"] == "delivery_problem", d2
    return d2["reply"]


def t24():
    s = start("010-0000-0002")
    say(s["session_id"], "배송조회")
    say(s["session_id"], "김철수")
    d = say(s["session_id"], "무선청소기요")
    assert "도착 예정일은 확인되지 않습니다" in d["reply"], d
    return d["reply"]


def t25():
    orig = tools.escalate_to_agent
    tools.escalate_to_agent = lambda *a, **k: {"ok": False, "queued": False}
    try:
        s = agent.Session("010-0000-0001")
        out = agent.reply(s, "상담사 연결해 주세요")
    finally:
        tools.escalate_to_agent = orig
    assert s.escalation["queued"] is False, s.escalation
    assert "접수했" not in out and "접수되" not in out, out
    assert "어려" in out or "되지 않" in out, out
    return out


# ---------- 추가: REST/WS 기본 동작 ----------
def t26_ws():
    with client.websocket_connect("/ws?caller_id=010-0000-0001") as ws:
        g = ws.receive_json()
        assert "배송" in g["reply"], g
        ws.send_json({"text": "배송조회요"})
        a = ws.receive_json()
        assert a["state"] == "IDENTIFY", a
        ws.send_json({"text": "홍길동입니다"})
        b = ws.receive_json()
        assert "발뮤다 토스터기" in b["reply"], b
        ws.send_json({"text": "상담사"})
        c = ws.receive_json()
        assert c["done"] is True and c["handoff"]["reason"] == "customer_request", c
    return "WS 대화·종료 정상"


def t27_404():
    r = client.post("/sessions/nope/messages", json={"text": "hi"})
    assert r.status_code == 404, r.status_code
    return "404 정상"


def t28_long():
    # 긴 발화(500자 초과)도 거절/절단 처리
    s = start("010-0000-0001")
    r = client.post(f"/sessions/{s['session_id']}/messages", json={"text": "가" * 600})
    assert r.status_code in (200, 422), r.status_code
    return f"status={r.status_code}"


TESTS = [
    ("01 배송중 1건 조회", t01), ("02 2건 중 선택 후 조회", t02), ("03 배송완료 안내", t03),
    ("04 '택배 어디쯤' 의도", t04), ("05 '언제 와' 의도", t05), ("06 운송장 재안내", t06),
    ("07 인사 직후 배송조회", t07), ("08 미등록 번호 → 상담사", t08), ("09 이름 불일치 2회 → 상담사", t09),
    ("10 이름 확인 중 '아니에요'", t10), ("11 배송 지연 → 상담사", t11), ("12 분실 → 상담사", t12),
    ("13 반품 → 상담사", t13), ("14 취소 → 상담사", t14), ("15 고객이 상담사 요청", t15),
    ("16 두 번 못 알아들음", t16), ("17 주문 내역 없음", t17), ("18 없는 주문번호 (지어내기 방지)", t18),
    ("19 금액·주소 질문 → 상담사", t19), ("20 도구 오류 → 상담사", t20), ("21 확인 전 정보 비공개", t21),
    ("22 타인 주문번호 거부", t22), ("23 배송완료 미수령 → 상담사", t23), ("24 예정일 없음 안내", t24),
    ("25 상담사 연결 실패 안내", t25), ("+ WS 대화·종료", t26_ws), ("+ 없는 세션 404", t27_404),
    ("+ 500자 초과 발화", t28_long),
]

if __name__ == "__main__":
    for name, fn in TESTS:
        run(name, fn)
    passed = sum(1 for _, s, _ in results if s == "PASS")
    print(f"\n=== QA 결과: {passed}/{len(results)} PASS ===")
    for name, st, detail in results:
        line = detail.replace("\n", " ")[:160]
        print(f"[{st}] {name}" + (f" — {line}" if st != "PASS" else f" — {line}"))
    print(f"\n요약: PASS {passed} / FAIL {sum(1 for _,s,_ in results if s=='FAIL')} / ERROR {sum(1 for _,s,_ in results if s=='ERROR')}")
