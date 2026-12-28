"""조회 전용 mock 도구. 전부 가짜 데이터이며 데이터를 바꾸는 함수는 없다."""
from datetime import date, timedelta


def _day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


CUSTOMERS = [
    {"customer_id": "C1", "name": "홍길동", "phone": "010-0000-0001"},
    {"customer_id": "C2", "name": "김철수", "phone": "010-0000-0002"},
    {"customer_id": "C3", "name": "이영희", "phone": "010-0000-0003"},
    {"customer_id": "C4", "name": "박민수", "phone": "010-0000-0004"},
    {"customer_id": "C5", "name": "최지우", "phone": "010-0000-0005"},  # 주문 없음
]

# expected_offset: 오늘 기준 예정일(일), None 이면 예정일 없음
_ORDERS = [
    ("O1", "C1", "발뮤다 토스터기", "한진택배", "1234-5678-9012", "배송중", 1),
    ("O2", "C2", "이불 세트", "CJ대한통운", "2222-3333-4444", "배송중", 1),
    ("O3", "C2", "무선청소기", "롯데택배", "5555-6666-7777", "배송중", None),
    ("O4", "C3", "압력밥솥", "한진택배", "8888-9999-0000", "배송중", -2),
    ("O5", "C4", "에어프라이어", "CJ대한통운", "1111-2222-3333", "배송완료", -1),
]


def _digits(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


def lookup_customers(caller_id: str) -> list[dict]:
    """발신번호는 후보를 찾는 데만 쓴다."""
    return [c for c in CUSTOMERS if _digits(c["phone"]) == _digits(caller_id)]


def list_orders(customer_id: str) -> list[dict]:
    return [
        {"order_id": o[0], "product_name": o[2], "status": o[5]}
        for o in _ORDERS if o[1] == customer_id
    ]


def get_delivery(customer_id: str, order_id: str) -> dict:
    """확인된 고객의 주문 안에서만 조회한다."""
    for oid, cid, product, carrier, tracking, status, offset in _ORDERS:
        if oid == order_id and cid == customer_id:
            return {
                "order_id": oid,
                "product_name": product,
                "carrier": carrier,
                "tracking_no": tracking,
                "status": status,
                "expected_date": None if offset is None else _day(offset),
            }
    raise LookupError("order not found for customer")


def escalate_to_agent(reason: str, customer_id: str | None, order_id: str | None, summary: str) -> dict:
    return {"ok": True, "queued": True}
