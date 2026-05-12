from __future__ import annotations

import json
import requests
from dataclasses import dataclass

from .config import DEFAULT_MODEL, HF_ROUTER_URL, get_secret


@dataclass
class LLMResult:
    ok: bool
    content: str
    error: str = ""
    model: str = ""


def hf_configured() -> bool:
    return bool(get_secret("HF_TOKEN"))


def call_hf_chat(
    messages: list[dict],
    model: str | None = None,
    temperature: float = 0.4,
    max_tokens: int = 1200,
    timeout: int = 60,
) -> LLMResult:
    token = get_secret("HF_TOKEN")
    model = model or get_secret("HF_MODEL", DEFAULT_MODEL)

    if not token:
        return LLMResult(ok=False, content="", error="HF_TOKEN이 없습니다.", model=model)

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    try:
        resp = requests.post(HF_ROUTER_URL, headers=headers, data=json.dumps(payload), timeout=timeout)
    except Exception as exc:
        return LLMResult(ok=False, content="", error=f"HF 호출 실패: {exc}", model=model)

    if resp.status_code >= 400:
        try:
            detail = resp.json()
        except Exception:
            detail = resp.text[:1000]
        return LLMResult(ok=False, content="", error=f"HTTP {resp.status_code}: {detail}", model=model)

    try:
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        return LLMResult(ok=True, content=str(content).strip(), model=model)
    except Exception as exc:
        return LLMResult(ok=False, content="", error=f"응답 파싱 실패: {exc} / raw={resp.text[:1000]}", model=model)


def ask_gemma(
    system_prompt: str,
    user_prompt: str,
    model: str | None = None,
    temperature: float = 0.35,
    max_tokens: int = 1200,
) -> LLMResult:
    return call_hf_chat(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
    )


def fallback_message(task: str) -> str:
    if task == "persona":
        return """### 추천 뉴스레터 콘셉트
- 대상 독자: 바쁜 직장인/투자 관심자
- 톤: 짧고 실용적인 브리핑
- 섹션: 오늘의 핵심 3개, 놓치면 안 되는 이슈, 내일 체크포인트
- 발행 빈도: 주 3회 또는 평일 오전"""
    if task == "keywords":
        return "AI, 인공지능, 반도체, 삼성전자, 하이닉스, 증시, 금리, 환율, 부동산, 정책, 테마주"
    if task == "title":
        return """1. 오늘 꼭 봐야 할 AI·증시 핵심 뉴스
2. 출근 전 5분 뉴스 브리핑
3. 시장을 움직이는 오늘의 키워드
4. 놓치면 아쉬운 경제·기술 뉴스
5. 내일을 준비하는 뉴스 큐레이션"""
    return "HF_TOKEN이 없거나 모델 호출에 실패했습니다. 기본 규칙 기반 결과를 사용하세요."
