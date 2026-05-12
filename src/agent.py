from __future__ import annotations

from datetime import datetime
import json
import re
from typing import Any

import pandas as pd

from .config import AGENT_MEMORY_JSON
from .llm_client import ask_gemma, fallback_message
from .news_fetcher import news_context_for_llm, split_keywords
from .newsletter import build_markdown
from .storage import load_json, save_json


SYSTEM_PROMPT = """당신은 한국어 뉴스레터 제작 에이전트입니다.
목표는 사용자가 쉽고 빠르게 '나만의 뉴스'를 만들도록 돕는 것입니다.

운영 원칙:
- 기사 전문을 복제하지 말고 제목, 짧은 요약, 출처, 원문 링크 중심으로 큐레이션합니다.
- 사실 확인이 필요한 부분은 원문 링크 확인을 권장합니다.
- 과장된 투자 조언, 확정적 주가 예측, 클릭베이트 문구를 피합니다.
- 사용자의 독자층, 발행 목적, 톤에 맞게 제안합니다.
- 결과는 바로 복사해서 쓸 수 있는 한국어로 작성합니다.
"""


def get_memory() -> dict:
    return load_json(
        AGENT_MEMORY_JSON,
        default={
            "audience": "바쁜 직장인과 투자 관심자",
            "tone": "짧고 명확한 브리핑",
            "topics": ["AI", "경제", "증시"],
            "platform": "STIBEE",
            "last_updated": "",
        },
    )


def update_memory(**kwargs: Any) -> dict:
    mem = get_memory()
    for k, v in kwargs.items():
        if v is not None and v != "":
            mem[k] = v
    mem["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    save_json(mem, AGENT_MEMORY_JSON)
    return mem


def memory_text(memory: dict | None = None) -> str:
    m = memory or get_memory()
    return json.dumps(m, ensure_ascii=False, indent=2)


def propose_concept(user_goal: str, model: str | None = None) -> str:
    if not user_goal.strip():
        user_goal = "개인 맞춤형 뉴스레터를 만들고 싶다."

    prompt = f"""
사용자 목표:
{user_goal}

현재 저장된 운영 선호:
{memory_text()}

아래 형식으로 뉴스레터 콘셉트를 제안하세요.

### 1. 추천 콘셉트
### 2. 대상 독자
### 3. 핵심 카테고리
### 4. 발행 빈도
### 5. 문체/톤
### 6. 차별화 포인트
### 7. 첫 발행 주제 5개
"""
    res = ask_gemma(SYSTEM_PROMPT, prompt, model=model, temperature=0.45, max_tokens=1400)
    return res.content if res.ok else fallback_message("persona") + f"\n\n오류: {res.error}"


def recommend_keywords(user_goal: str, model: str | None = None) -> dict:
    prompt = f"""
뉴스레터 목표:
{user_goal}

저장된 운영 선호:
{memory_text()}

뉴스 수집용 키워드를 추천하세요.
반드시 아래 JSON 형식만 출력하세요.

{{
  "include_keywords": ["키워드1", "키워드2"],
  "exclude_keywords": ["제외1", "제외2"],
  "rss_search_queries": ["구글뉴스 RSS 검색어1", "검색어2"],
  "sections": ["섹션명1", "섹션명2"]
}}
"""
    res = ask_gemma(SYSTEM_PROMPT, prompt, model=model, temperature=0.3, max_tokens=1000)
    if not res.ok:
        return {
            "include_keywords": split_keywords(fallback_message("keywords")),
            "exclude_keywords": ["광고", "홍보자료", "루머", "선정성"],
            "rss_search_queries": ["AI OR 인공지능", "증시 OR 주식", "반도체 OR 삼성전자 OR 하이닉스"],
            "sections": ["핵심 뉴스", "시장 영향", "내일 체크포인트"],
            "error": res.error,
        }
    return parse_json_like(res.content, fallback={
        "include_keywords": split_keywords(fallback_message("keywords")),
        "exclude_keywords": ["광고", "홍보자료", "루머", "선정성"],
        "rss_search_queries": [],
        "sections": [],
        "raw": res.content,
    })


def select_articles_with_agent(
    news_df: pd.DataFrame,
    user_goal: str,
    max_select: int = 7,
    model: str | None = None,
) -> dict:
    context = news_context_for_llm(news_df, max_items=35)
    prompt = f"""
뉴스레터 목표:
{user_goal}

저장된 운영 선호:
{memory_text()}

수집된 뉴스 목록:
{context}

작업:
- 뉴스레터에 넣을 기사 {max_select}개 이하를 고르세요.
- 이유를 짧게 설명하세요.
- 중복 이슈는 하나만 고르세요.
- 투자/주가 관련 뉴스는 확정적 표현을 피하세요.
- 반드시 아래 JSON 형식만 출력하세요.

{{
  "selected_indices": [0, 3, 5],
  "selection_reason": "선정 기준 설명",
  "section_plan": [
    {{"section": "핵심 이슈", "indices": [0, 3], "angle": "어떤 관점으로 묶을지"}}
  ],
  "risk_notes": ["주의할 점"]
}}
"""
    res = ask_gemma(SYSTEM_PROMPT, prompt, model=model, temperature=0.25, max_tokens=1400)
    if not res.ok:
        fallback_indices = news_df.sort_values("score", ascending=False).head(max_select).index.tolist() if not news_df.empty else []
        return {
            "selected_indices": fallback_indices,
            "selection_reason": "Gemma 호출 실패로 점수 상위 기사 기준으로 자동 선택했습니다.",
            "section_plan": [],
            "risk_notes": [res.error],
        }

    parsed = parse_json_like(res.content, fallback={"raw": res.content})
    if "selected_indices" not in parsed:
        parsed["selected_indices"] = news_df.sort_values("score", ascending=False).head(max_select).index.tolist() if not news_df.empty else []
        parsed["selection_reason"] = parsed.get("raw", "JSON 파싱 실패로 점수 상위 기사 기준으로 자동 선택했습니다.")
    parsed["selected_indices"] = normalize_indices(parsed.get("selected_indices", []), news_df.index.tolist(), max_select)
    return parsed


def draft_newsletter_with_agent(
    selected_df: pd.DataFrame,
    user_goal: str,
    platform: str,
    model: str | None = None,
) -> str:
    context = news_context_for_llm(selected_df, max_items=15)
    prompt = f"""
뉴스레터 목표:
{user_goal}

발행 플랫폼:
{platform}

저장된 운영 선호:
{memory_text()}

선택된 기사:
{context}

아래 구조로 뉴스레터 원고를 작성하세요.
전문 복제가 아니라 짧은 큐레이션 문장으로 작성하세요.
각 기사에는 반드시 '원문 링크 확인'을 유도하는 문장을 넣으세요.

# 제목
도입문 3~5문장

## 오늘의 핵심 요약
- bullet 3~5개

## 주요 뉴스
각 기사별:
### 기사 제목을 새로 다듬은 소제목
- 왜 중요한가
- 독자가 봐야 할 포인트
- 원문 링크: URL

## 내일 체크포인트
- 3개

## 마무리 CTA
"""
    res = ask_gemma(SYSTEM_PROMPT, prompt, model=model, temperature=0.4, max_tokens=2200)
    if res.ok:
        return res.content

    return build_markdown(
        title=f"오늘의 핵심 뉴스 {datetime.now().strftime('%Y-%m-%d')}",
        intro="Gemma 호출에 실패하여 규칙 기반 뉴스레터 초안을 생성했습니다.",
        selected_df=selected_df,
        footer="각 항목의 원문 링크에서 전체 내용을 확인하세요.",
        max_items=min(10, len(selected_df)),
    ) + f"\n\nGemma 오류: {res.error}"


def generate_titles(
    selected_df: pd.DataFrame,
    user_goal: str,
    model: str | None = None,
) -> str:
    context = news_context_for_llm(selected_df, max_items=10)
    prompt = f"""
뉴스레터 목표:
{user_goal}

선택된 기사:
{context}

클릭베이트를 피하면서 뉴스레터 제목 후보 12개를 만드세요.
형식:
### 제목 후보
1. ...
각 제목 옆에 적합한 독자/상황을 짧게 표시하세요.
"""
    res = ask_gemma(SYSTEM_PROMPT, prompt, model=model, temperature=0.55, max_tokens=900)
    return res.content if res.ok else fallback_message("title") + f"\n\n오류: {res.error}"


def chat_with_agent(
    user_message: str,
    news_df: pd.DataFrame,
    selected_df: pd.DataFrame,
    model: str | None = None,
) -> str:
    prompt = f"""
사용자 메시지:
{user_message}

저장된 운영 선호:
{memory_text()}

현재 수집 뉴스 일부:
{news_context_for_llm(news_df, max_items=12)}

현재 선택 뉴스:
{news_context_for_llm(selected_df, max_items=8)}

사용자의 질문에 답하세요.
필요하면 다음 단계 버튼 사용을 안내하세요:
- 콘셉트 추천
- 키워드 추천
- Gemma 기사 선별
- 뉴스레터 초안 생성
- 제목 후보 생성
"""
    res = ask_gemma(SYSTEM_PROMPT, prompt, model=model, temperature=0.45, max_tokens=1400)
    if res.ok:
        return res.content
    return f"Gemma 호출에 실패했습니다.\n\n오류: {res.error}\n\n기본 안내: 먼저 콘셉트를 정하고, 키워드 추천 → 뉴스 수집 → Gemma 기사 선별 → 뉴스레터 초안 생성 순서로 진행하세요."


def parse_json_like(text: str, fallback: dict) -> dict:
    s = text.strip()
    s = re.sub(r"^```json\s*", "", s)
    s = re.sub(r"^```\s*", "", s)
    s = re.sub(r"\s*```$", "", s)

    candidates = [s]
    match = re.search(r"\{.*\}", s, flags=re.DOTALL)
    if match:
        candidates.append(match.group(0))

    for c in candidates:
        try:
            return json.loads(c)
        except Exception:
            continue
    return fallback


def normalize_indices(values: list, valid_indices: list, max_select: int) -> list[int]:
    valid = set(int(x) for x in valid_indices)
    out: list[int] = []
    for v in values:
        try:
            i = int(v)
        except Exception:
            continue
        if i in valid and i not in out:
            out.append(i)
        if len(out) >= max_select:
            break
    return out
