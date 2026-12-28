import pytest
from fastapi.testclient import TestClient

from app import agent, tools, tts
from app.intent import classify_rules
from app.main import app


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


def talk(phone, *lines):
    session = agent.Session(phone)
    replies = [agent.reply(session, line) for line in lines]
    return session, replies


def phone(n):
    return f"010-0000-000{n}"


def test_single_order():
    session, replies = talk(phone(1), "배송조회요", "홍길동입니다")
    assert "발뮤다 토스터기" in replies[-1] and "1234-5678-9012" in replies[-1]
    assert session.state == "FOLLOWUP"
    assert "1234-5678-9012" in agent.reply(session, "운송장 번호 다시 알려줘")
    agent.reply(session, "없어요")
    assert session.state == "CLOSED"


def test_pick_order_without_expected_date():
    _, replies = talk(phone(2), "언제 와요?", "김철수", "청소기요")
    assert "이불 세트" in replies[1] and "확인되지 않습니다" in replies[2]


def test_completed_order():
    _, replies = talk(phone(4), "택배 어디쯤이에요?", "박민수")
    assert "완료" in replies[-1]


@pytest.mark.parametrize("number,lines,reason", [
    (9, ["배송조회"], "unknown_caller"),
    (1, ["배송조회", "김아무개", "이순신"], "identity_failed"),
    (1, ["배송조회", "아니에요"], "identity_failed"),
    (3, ["배송조회", "이영희"], "delayed"),
    (1, ["분실했어요"], "delivery_problem"),
    (4, ["배송조회", "박민수", "배송완료라는데 못 받았어요"], "delivery_problem"),
    (1, ["반품하고 싶어요"], "out_of_scope"),
    (1, ["취소해 주세요"], "out_of_scope"),
    (1, ["배송조회", "홍길동", "주소가 어디로 돼 있어요?"], "out_of_scope"),
    (1, ["상담사 연결해 주세요"], "customer_request"),
    (1, ["음", "저기"], "not_understood"),
    (5, ["배송조회", "최지우"], "no_orders"),
    (1, ["배송조회", "홍길동", "O2 주문 배송은요?"], "order_not_allowed"),
])
def test_escalation(number, lines, reason):
    session, _ = talk(phone(number), *lines)
    assert session.state == "ESCALATED" and session.escalation["reason"] == reason


def test_nothing_disclosed_before_identification():
    _, replies = talk(phone(1), "배송조회")
    assert "홍길동" not in replies[0] and "토스터" not in replies[0]


def test_other_customers_order_is_refused():
    with pytest.raises(LookupError):
        tools.get_delivery("C1", "O2")


def test_tool_error_escalates(monkeypatch):
    def boom(_):
        raise TimeoutError
    monkeypatch.setattr(tools, "list_orders", boom)
    session, _ = talk(phone(1), "배송조회", "홍길동")
    assert session.escalation["reason"] == "system_error"


def test_escalation_failure_is_not_reported_as_queued(monkeypatch):
    monkeypatch.setattr(tools, "escalate_to_agent", lambda *a: {"ok": False, "queued": False})
    session, replies = talk(phone(1), "상담사")
    assert "접수했" not in replies[-1] and session.escalation["queued"] is False


def test_rest_and_websocket():
    client = TestClient(app)
    started = client.post("/sessions", json={"caller_id": phone(1)}).json()
    url = f"/sessions/{started['session_id']}/messages"
    assert client.post(url, json={"text": "배송조회"}).json()["state"] == "IDENTIFY"
    with client.websocket_connect(f"/ws?caller_id={phone(1)}") as ws:
        ws.receive_json()
        ws.send_json({"text": "상담사"})
        assert ws.receive_json()["handoff"]["reason"] == "customer_request"


def test_name_is_not_sent_to_llm(monkeypatch):
    seen = []
    monkeypatch.setattr(agent, "classify", lambda text: seen.append(text) or "delivery")
    talk(phone(1), "배송조회", "홍길동")
    assert seen == ["배송조회"]


def test_response_handoff_has_no_customer_data():
    client = TestClient(app)
    sid = client.post("/sessions", json={"caller_id": phone(1)}).json()["session_id"]
    for text in ("배송조회", "홍길동", "상담사"):
        body = client.post(f"/sessions/{sid}/messages", json={"text": text}).json()
    assert body["handoff"] == {"reason": "customer_request", "queued": True}


def test_yes_in_followup_is_not_a_miss():
    session, replies = talk(phone(1), "배송조회", "홍길동", "네", "네")
    assert session.state == "FOLLOWUP" and replies[-1] == "네, 말씀해 주세요."


def test_cors_allows_local_ui_only():
    client = TestClient(app)
    for origin, allowed in (("http://localhost:5173", True), ("https://example.com", False)):
        response = client.options("/sessions", headers={
            "Origin": origin, "Access-Control-Request-Method": "POST"})
        assert (response.headers.get("access-control-allow-origin") == origin) is allowed


def test_registered_name_is_masked_before_llm(monkeypatch):
    seen = []
    monkeypatch.setattr(agent, "classify", lambda text: seen.append(text) or "delivery")
    talk(phone(1), "홍 길동인데요")
    assert seen == ["OOO인데요"]


def test_demo_page_is_served():
    assert "통화 시작" in TestClient(app).get("/").text


def test_audio_reads_only_session_reply_and_fixed_phrases(monkeypatch):
    spoken = []
    monkeypatch.setattr(tts, "enabled", lambda: True)
    monkeypatch.setattr(tts, "stream", lambda text: iter([spoken.append(text) or b"\\x00\\x00"]))
    client = TestClient(app)
    sid = client.post("/sessions", json={"caller_id": phone(1)}).json()["session_id"]
    assert client.get(f"/sessions/{sid}/audio").content == b"\\x00\\x00"
    assert client.get("/audio/ack").status_code == 200
    assert client.get("/audio/anything").status_code == 404
    assert spoken == [agent.greet(), "네."]


def test_fixed_greeting_matches_agent():
    assert tts.FIXED["greet"] == agent.greet()


def test_two_orders_are_confirmed_one_by_one():
    session, replies = talk(phone(2), "배송조회", "김철수", "아니요", "네")
    assert replies[1] == "이불 세트 말씀이세요?"
    assert replies[2] == "그럼 무선청소기 말씀이세요?"
    assert "5555-6666-7777" in replies[3] and session.state == "FOLLOWUP"


@pytest.mark.parametrize("answer,tracking", [
    ("네", "2222-3333-4444"),
    ("아니, 무선청소기요", "5555-6666-7777"),
    ("이불 말고 청소기요", "5555-6666-7777"),
])
def test_direct_answers(answer, tracking):
    _, replies = talk(phone(2), "배송조회", "김철수", answer)
    assert tracking in replies[-1]


def test_all_candidates_rejected():
    session, _ = talk(phone(2), "배송조회", "김철수", "아니요", "아니요")
    assert session.escalation["reason"] == "order_not_confirmed"


def test_single_order_is_not_asked():
    _, replies = talk(phone(4), "배송조회", "박민수")
    assert "말씀이세요" not in replies[-1] and "1111-2222-3333" in replies[-1]


def test_other_product_in_followup():
    _, replies = talk(phone(2), "배송조회", "김철수", "네", "청소기는요?")
    assert "5555-6666-7777" in replies[-1]


def test_rejecting_current_product_by_name():
    _, replies = talk(phone(2), "배송조회", "김철수", "이불 말고요")
    assert replies[-1] == "그럼 무선청소기 말씀이세요?"


def test_rejecting_current_product_by_short_name():
    session, replies = talk(phone(2), "배송조회", "김철수", "아니요", "청소기 아니에요")
    assert session.escalation["reason"] == "order_not_confirmed"


@pytest.mark.parametrize("answer", ["어어~~", "응~~", "어", "그래", "맞아", "ㅇㅇ", "그거야", "네네", "어어~ 응~", "아 맞아", "그건데"])
def test_casual_yes(answer):
    session, replies = talk(phone(2), "배송조회", "김철수", answer)
    assert "2222-3333-4444" in replies[-1] and session.state == "FOLLOWUP"


@pytest.mark.parametrize("answer", ["아니", "아냐~", "어 아니", "아닌데", "그거 말고", "어... 아니", "아니야", "그게 아니", "됐어"])
def test_casual_no(answer):
    _, replies = talk(phone(2), "배송조회", "김철수", answer)
    assert replies[-1] == "그럼 무선청소기 말씀이세요?"


def test_casual_flow():
    session, replies = talk(phone(2), "어", "나 김철수야", "응", "아니 없어")
    assert session.state == "CLOSED"


def test_sentence_starting_like_yes_is_not_yes():
    assert classify_rules("어제 주문한 거") == "other"
    assert classify_rules("그거 언제 와") == "delivery"
