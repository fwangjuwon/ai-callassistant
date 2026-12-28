"""배송조회 대화 상태 머신. 안내 문장은 도구가 돌려준 값으로만 만든다."""
import logging
import re
from dataclasses import dataclass, field
from datetime import date

from app import tools
from app.intent import classify, classify_rules

log = logging.getLogger(__name__)


@dataclass
class Session:
    caller_id: str
    state: str = "GREETING"  # GREETING IDENTIFY ORDER_PICK FOLLOWUP ESCALATED CLOSED
    customer_id: str | None = None
    order_id: str | None = None
    misses: int = 0
    escalation: dict | None = None
    last_reply: str = ""
    history: list[str] = field(default_factory=list)

    @property
    def done(self) -> bool:
        return self.state in ("ESCALATED", "CLOSED")


def greet() -> str:
    return "안녕하세요, AI 상담사입니다. 배송 조회를 도와드릴까요?"


def reply(session: Session, text: str) -> str:
    if session.done:
        return "통화가 종료된 상태입니다."
    session.history.append(text)
    try:
        return _handle(session, text.strip())
    except Exception:
        log.exception("도구 처리 실패")
        return _escalate(session, "system_error", "죄송합니다, 조회 중 문제가 생겼어요. ")


def _handle(session: Session, text: str) -> str:
    # 성함 확인 단계의 발화는 외부 모델에 보내지 않는다
    if session.state == "IDENTIFY":
        intent = classify_rules(text)
    else:
        intent = classify(_mask_names(session.caller_id, text))
    if intent == "agent":
        return _escalate(session, "customer_request")
    if intent == "out_of_scope":
        return _escalate(session, "out_of_scope", "해당 업무는 상담사가 도와드려야 해요. ")
    if intent == "problem":
        return _escalate(session, "delivery_problem", "불편을 드려 죄송합니다. ")

    if session.state == "GREETING":
        if intent in ("delivery", "tracking", "yes"):
            session.state, session.misses = "IDENTIFY", 0
            if not tools.lookup_customers(session.caller_id):
                return _escalate(session, "unknown_caller", "등록된 고객 정보를 찾지 못했어요. ")
            return "네, 배송 조회 도와드릴게요. 본인 확인을 위해 주문하신 분 성함을 말씀해 주세요."
        if intent in ("no", "end"):
            return _escalate(session, "out_of_scope")
        return _miss(session, "배송 조회를 원하시면 '배송 조회'라고 말씀해 주세요.")

    if session.state == "IDENTIFY":
        if intent in ("no", "end"):
            return _escalate(session, "identity_failed")
        spoken = re.sub(r"\s", "", text)
        for customer in tools.lookup_customers(session.caller_id):
            if re.fullmatch(rf"(저는|제이름은)?{customer['name']}(입니다|이에요|예요|이요|요)?[.!]?", spoken):
                session.customer_id, session.misses = customer["customer_id"], 0
                return _start_orders(session)
        return _miss(session, "확인이 되지 않았어요. 성함을 한 번 더 말씀해 주세요.", "identity_failed")

    orders = tools.list_orders(session.customer_id)
    asked = {number.upper() for number in re.findall(r"(?<![A-Za-z0-9])[Oo]\d+", text)}
    if asked - {o["order_id"] for o in orders}:
        return _escalate(session, "order_not_allowed", "확인된 고객님의 주문이 아니어서 조회할 수 없어요. ")
    if session.state == "ORDER_PICK":
        spoken = re.sub(r"\s", "", text)
        picked = [o for o in orders
                  if _mentions(spoken, o["product_name"])]
        if len(picked) == 1:
            session.misses = 0
            return _inform(session, picked[0]["order_id"])
        return _miss(session, f"{_names(orders)} 중 어느 상품인지 상품명으로 말씀해 주세요.")

    # FOLLOWUP
    if intent in ("end", "no"):
        session.state = "CLOSED"
        return "이용해 주셔서 감사합니다. 좋은 하루 보내세요."
    if intent == "tracking":
        info = tools.get_delivery(session.customer_id, session.order_id)
        return f"{info['carrier']} 운송장 번호는 {info['tracking_no']}입니다. 더 궁금한 점 있으세요?"
    if intent == "delivery":
        session.misses = 0
        return _start_orders(session)
    if intent == "yes":
        return "네, 말씀해 주세요."
    return _miss(session, "배송에 대해 더 궁금한 점 있으세요?")


def _mentions(spoken: str, product_name: str) -> bool:
    """상품명 단어나 그 끝 3글자 이상(무선청소기 → 청소기)이 발화에 있으면 참."""
    return any(word in spoken or any(word[i:] in spoken for i in range(1, len(word) - 2))
               for word in product_name.split())


def _mask_names(caller_id: str, text: str) -> str:
    """이 번호로 등록된 이름은 외부 모델에 보내기 전에 가린다."""
    for customer in tools.lookup_customers(caller_id):
        text = re.sub(r"\s*".join(customer["name"]), "OOO", text)
    return text


def _names(orders: list[dict]) -> str:
    return ", ".join(o["product_name"] for o in orders)


def _start_orders(session: Session) -> str:
    orders = tools.list_orders(session.customer_id)
    if not orders:
        return _escalate(session, "no_orders", "최근 주문 내역이 없어요. ")
    shipping = [o for o in orders if o["status"] != "배송완료"] or orders
    if len(shipping) == 1:
        return _inform(session, shipping[0]["order_id"])
    session.state = "ORDER_PICK"
    return f"최근 주문하신 상품이 {_names(shipping)} {len(shipping)}건인데, 어느 상품일까요?"


def _inform(session: Session, order_id: str) -> str:
    info = tools.get_delivery(session.customer_id, order_id)
    session.order_id = order_id
    product, status, expected = info["product_name"], info["status"], info["expected_date"]
    if status != "배송완료" and expected and date.fromisoformat(expected) < date.today():
        return _escalate(session, "delayed", f"{product}은 예정일이 지났는데 아직 {status} 상태예요. ")
    session.state = "FOLLOWUP"
    if status == "배송완료":
        detail = "배송이 완료된 것으로 확인됩니다."
    elif expected:
        day = date.fromisoformat(expected)
        detail = f"현재 {status}이고, 도착 예정일은 {day.month}월 {day.day}일입니다."
    else:
        detail = f"현재 {status}이고, 도착 예정일은 확인되지 않습니다."
    return (f"{product}, {detail} {info['carrier']}, 운송장 번호 {info['tracking_no']}입니다. "
            "더 궁금한 점 있으세요?")


def _miss(session: Session, prompt: str, reason: str = "not_understood") -> str:
    session.misses += 1
    if session.misses >= 2:
        return _escalate(session, reason)
    return prompt


def _escalate(session: Session, reason: str, prefix: str = "") -> str:
    session.state = "ESCALATED"
    summary = " / ".join(session.history[-3:])
    try:
        queued = tools.escalate_to_agent(reason, session.customer_id, session.order_id, summary)["queued"]
    except Exception:
        log.exception("상담사 연결 실패")
        queued = False
    session.escalation = {"reason": reason, "customer_id": session.customer_id,
                          "order_id": session.order_id, "summary": summary, "queued": queued}
    if queued:
        return prefix + "상담사께 연결을 접수했어요. 잠시만 기다려 주세요."
    return prefix + "지금은 상담사 연결 접수가 되지 않았어요. 고객센터로 다시 전화해 주세요."
