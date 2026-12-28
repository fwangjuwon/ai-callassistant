# AI 콜 상담사 PoC (배송조회)

가짜 데이터만 사용합니다. 조회 전용이며 데이터를 바꾸는 기능은 없습니다.

## 실행
    python -m venv .venv
    .venv/Scripts/python -m pip install -r requirements.txt
    .venv/Scripts/python -m uvicorn app.main:app --port 8100
    .venv/Scripts/python -m pytest -q

`GEMINI_API_KEY`가 없으면 규칙만으로 동작합니다. 있으면 규칙이 못 잡은 발화만 Gemini로 분류합니다(`.env.example` 참고).
고객에게 하는 말은 LLM이 만들지 않고 조회값으로 조립합니다.

## 음성 데모
서버를 띄우고 Chrome에서 http://localhost:8100 을 엽니다. 번호를 고르고 "통화 시작" 후 "말하기"를 누릅니다.
스피커 사용 시에는 "말 끊기" 버튼으로 끼어듭니다. 헤드셋이면 체크 후 말로 끼어들 수 있습니다.

## API (음성/UI 연동용)
- `POST /sessions` `{"caller_id": "010-0000-0001"}`
- `POST /sessions/{session_id}/messages` `{"text": "배송조회요"}`
- `WS /ws?caller_id=010-0000-0001` : 접속하면 인사가 오고, `{"text": "..."}`를 보내면 답이 옵니다.

응답: `{session_id, reply, state, done, handoff}`. `handoff`는 상담사 연결 시 `{reason, queued}` (고객 정보와 발화 원문은 응답에 싣지 않음).

브라우저 UI는 기본으로 `localhost`/`127.0.0.1`의 모든 포트에서 REST 호출이 됩니다. 다른 주소는 `CORS_ORIGIN_REGEX`로 지정합니다.

배송 중인 주문이 2건 이상이면 "○○ 말씀이세요?"로 하나씩 확인하고(지연 건 우선), 모두 아니면 상담사로 연결합니다. 1건이면 바로 안내합니다.

## mock 고객
| 번호 끝 | 이름 | 상황 |
|---|---|---|
| 0001 | 홍길동 | 배송중 1건 |
| 0002 | 김철수 | 배송중 2건 (하나는 예정일 없음) |
| 0003 | 이영희 | 지연 |
| 0004 | 박민수 | 배송완료 |
| 0005 | 최지우 | 주문 없음 |

번호 형식은 `010-0000-000N`입니다.

## 음성(TTS)
`GEMINI_API_KEY`가 있으면 Gemini 음성으로 읽습니다(`GEMINI_TTS_MODEL`, `GEMINI_TTS_VOICE`로 변경). 화면의 "Gemini 음성"을 끄거나 호출이 실패하면 브라우저 음성을 씁니다.
답변 문장이 Google로 전송되므로 가짜 데이터로만 사용하세요. 고정 문구만 서버 메모리에 캐시합니다.
