"""Gemini TTS. 24kHz 16bit mono PCM 조각을 흘려보낸다."""
import base64
import json
import os
import threading
from collections.abc import Iterator

import httpx

# 고객 정보가 없는 고정 문구만 메모리에 캐시한다
FIXED = {
    "greet": "안녕하세요, AI 상담사입니다. 배송 조회를 도와드릴까요?",
    "name": "네, 배송 조회 도와드릴게요. 본인 확인을 위해 주문하신 분 성함을 말씀해 주세요.",
    "ack": "네.",
    "idle": "듣고 있어요. 말씀해 주세요.",
}
_CACHE: dict[str, bytes] = {}


def enabled() -> bool:
    return bool(os.getenv("GEMINI_API_KEY"))


def _request(text: str) -> Iterator[bytes]:
    model = os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts")
    body = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {
                "voiceName": os.getenv("GEMINI_TTS_VOICE", "Kore")}}},
        },
    }
    with httpx.stream(
        "POST",
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse",
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json=body, timeout=15,
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith("data:"):
                continue
            for candidate in json.loads(line[5:]).get("candidates", []):
                for part in candidate.get("content", {}).get("parts", []):
                    if "inlineData" in part:
                        yield base64.b64decode(part["inlineData"]["data"])


def stream(text: str) -> Iterator[bytes]:
    if text in _CACHE:
        yield _CACHE[text]
        return
    chunks = []
    for chunk in _request(text):
        chunks.append(chunk)
        yield chunk
    if text in FIXED.values() and chunks:
        _CACHE[text] = b"".join(chunks)


def prewarm() -> None:
    def run() -> None:
        for text in FIXED.values():
            try:
                for _ in stream(text):
                    pass
            except (httpx.HTTPError, ValueError):
                return

    if enabled():
        threading.Thread(target=run, daemon=True).start()
