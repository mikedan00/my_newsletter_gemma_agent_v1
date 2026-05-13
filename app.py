from __future__ import annotations

from datetime import datetime
import io
import urllib.parse

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from src.agent import (
    chat_with_agent,
    draft_newsletter_with_agent,
    generate_titles,
    get_memory,
    propose_concept,
    recommend_keywords,
    select_articles_with_agent,
    update_memory,
)
from src.config import (
    DEFAULT_EXCLUDE_KEYWORDS,
    DEFAULT_KEYWORDS,
    DEFAULT_MODEL,
    EXPORT_DIR,
    SOURCES_CSV,
    SUBSCRIBERS_CSV,
    get_secret,
)
from src.emailer import send_newsletter, smtp_configured, smtp_debug_info
from src.llm_client import hf_configured
from src.news_fetcher import fetch_feeds, filter_news, score_news
from src.newsletter import build_markdown, build_platform_guide, markdown_to_basic_html
from src.storage import dedupe_by_email, load_csv, normalize_yes_no, save_csv


load_dotenv()

st.set_page_config(
    page_title="나만의 뉴스 Gemma Agent",
    page_icon="🤖",
    layout="wide",
)

SOURCE_COLUMNS = ["name", "rss_url", "category", "enabled"]
SUBSCRIBER_COLUMNS = ["email", "name", "tags", "status"]


@st.cache_data(ttl=900, show_spinner=False)
def cached_fetch(sources: str, limit_per_source: int) -> pd.DataFrame:
    df = pd.read_json(io.StringIO(sources))
    return fetch_feeds(df, limit_per_source=limit_per_source)


def csv_download_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")


def init_state() -> None:
    if "sources_df" not in st.session_state:
        st.session_state.sources_df = load_csv(SOURCES_CSV, SOURCE_COLUMNS)
    if "subscribers_df" not in st.session_state:
        st.session_state.subscribers_df = load_csv(SUBSCRIBERS_CSV, SUBSCRIBER_COLUMNS)
    if "news_df" not in st.session_state:
        st.session_state.news_df = pd.DataFrame()
    if "selected_indices" not in st.session_state:
        st.session_state.selected_indices = []
    if "agent_goal" not in st.session_state:
        mem = get_memory()
        st.session_state.agent_goal = f"{mem.get('audience', '바쁜 독자')}를 위한 {', '.join(mem.get('topics', ['AI', '경제']))} 뉴스레터"
    if "draft_md" not in st.session_state:
        st.session_state.draft_md = ""
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []


def save_all() -> None:
    save_csv(st.session_state.sources_df, SOURCES_CSV)
    save_csv(dedupe_by_email(st.session_state.subscribers_df), SUBSCRIBERS_CSV)


def active_model() -> str:
    return st.session_state.get("model_id") or get_secret("HF_MODEL", DEFAULT_MODEL)


def selected_news_df() -> pd.DataFrame:
    news = st.session_state.news_df
    if news.empty:
        return pd.DataFrame()
    selected = [i for i in st.session_state.selected_indices if i in news.index]
    if not selected:
        return news.sort_values("score", ascending=False).head(8)
    return news.loc[selected].sort_values("score", ascending=False)


def render_header() -> None:
    st.title("🤖 나만의 뉴스 만들기 - Gemma 4 Agent")
    st.caption("뉴스 수집 → Gemma 4 에이전트 큐레이션 → 뉴스레터 초안 → 구독자/발송/외부 플랫폼 내보내기")


def render_sidebar() -> str:
    with st.sidebar:
        st.markdown("## 설정")
        model_id = st.text_input("Gemma/HF 모델 ID", value=get_secret("HF_MODEL", DEFAULT_MODEL), key="model_id")
        st.caption("예: google/gemma-4-26B-A4B-it 또는 google/gemma-4-31B-it. Provider suffix도 사용 가능할 수 있습니다.")
        if hf_configured():
            st.success("HF_TOKEN 설정됨")
        else:
            st.warning("HF_TOKEN 없음: Gemma 기능은 규칙 기반 fallback으로 동작합니다.")

        st.markdown("## 메뉴")
        page = st.radio(
            "이동",
            [
                "Agent 홈",
                "1. 콘셉트/키워드",
                "2. 뉴스 소스",
                "3. 뉴스 수집",
                "4. Gemma 기사 선별",
                "5. 뉴스레터 초안",
                "6. 구독자/발송",
                "7. 배포 가이드",
            ],
            label_visibility="collapsed",
        )
    return page


def page_home() -> None:
    st.subheader("Agent 홈")

    mem = get_memory()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("RSS 소스", len(st.session_state.sources_df))
    c2.metric("수집 뉴스", len(st.session_state.news_df))
    c3.metric("선택 기사", len(st.session_state.selected_indices))
    c4.metric("구독자", len(st.session_state.subscribers_df))

    st.markdown("### 현재 에이전트 기억")
    st.json(mem)

    st.markdown("### 빠른 시작")
    st.info(
        "① 콘셉트/키워드에서 뉴스레터 방향을 정하고 ② 뉴스 수집 ③ Gemma 기사 선별 ④ 뉴스레터 초안 생성 순서로 진행하세요."
    )

    st.markdown("### Gemma Agent에게 물어보기")
    user_msg = st.text_area("예: AI 반도체 투자 관심자를 위한 뉴스레터로 바꿔줘 / 오늘 뉴스 중 핵심 5개만 골라줘", height=100)
    if st.button("에이전트에게 질문", type="primary"):
        if user_msg.strip():
            with st.spinner("Gemma Agent가 답변을 생성 중입니다..."):
                answer = chat_with_agent(user_msg, st.session_state.news_df, selected_news_df(), model=active_model())
            st.session_state.chat_history.append(("user", user_msg))
            st.session_state.chat_history.append(("assistant", answer))

    for role, msg in st.session_state.chat_history[-8:]:
        with st.chat_message(role):
            st.markdown(msg)


def page_concept_keywords() -> None:
    st.subheader("1. 콘셉트/키워드")

    mem = get_memory()
    c1, c2 = st.columns(2)
    with c1:
        audience = st.text_input("대상 독자", value=mem.get("audience", "바쁜 직장인과 투자 관심자"))
        tone = st.text_input("문체/톤", value=mem.get("tone", "짧고 명확한 브리핑"))
    with c2:
        topics = st.text_input("관심 주제", value=", ".join(mem.get("topics", ["AI", "경제", "증시"])))
        platform = st.selectbox("주 운영 플랫폼", ["STIBEE", "Mailchimp", "Beehiiv", "브런치", "자체 운영"], index=["STIBEE", "Mailchimp", "Beehiiv", "브런치", "자체 운영"].index(mem.get("platform", "STIBEE")) if mem.get("platform", "STIBEE") in ["STIBEE", "Mailchimp", "Beehiiv", "브런치", "자체 운영"] else 0)

    goal = st.text_area(
        "뉴스레터 목표",
        value=st.session_state.agent_goal,
        height=110,
    )

    if st.button("운영 선호 저장"):
        update_memory(audience=audience, tone=tone, topics=[x.strip() for x in topics.split(",") if x.strip()], platform=platform)
        st.session_state.agent_goal = goal
        st.success("저장했습니다.")

    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("Gemma가 콘셉트 제안", type="primary", use_container_width=True):
            with st.spinner("콘셉트 제안 생성 중..."):
                result = propose_concept(goal, model=active_model())
            st.markdown(result)

    with col_b:
        if st.button("Gemma가 키워드/RSS 검색어 추천", use_container_width=True):
            with st.spinner("키워드 추천 생성 중..."):
                rec = recommend_keywords(goal, model=active_model())
            st.json(rec)
            include = ", ".join(rec.get("include_keywords", []))
            exclude = ", ".join(rec.get("exclude_keywords", []))
            st.session_state.suggested_include_keywords = include
            st.session_state.suggested_exclude_keywords = exclude
            st.success("추천 키워드를 뉴스 수집 화면에서 사용할 수 있습니다.")

            rss_rows = []
            for q in rec.get("rss_search_queries", []):
                encoded = urllib.parse.quote(q)
                rss_rows.append(
                    {
                        "name": f"Gemma: {q[:30]}",
                        "rss_url": f"https://news.google.com/rss/search?q={encoded}&hl=ko&gl=KR&ceid=KR:ko",
                        "category": q[:20],
                        "enabled": "yes",
                    }
                )
            if rss_rows:
                if st.button("추천 RSS 검색어를 소스에 추가"):
                    new_df = pd.concat([st.session_state.sources_df, pd.DataFrame(rss_rows)], ignore_index=True)
                    st.session_state.sources_df = new_df.drop_duplicates(subset=["rss_url"], keep="last")
                    save_all()
                    st.success("추천 RSS 소스를 추가했습니다.")


def page_sources() -> None:
    st.subheader("2. 뉴스 소스")

    edited = st.data_editor(
        st.session_state.sources_df,
        num_rows="dynamic",
        use_container_width=True,
        column_config={
            "name": st.column_config.TextColumn("소스명"),
            "rss_url": st.column_config.TextColumn("RSS URL"),
            "category": st.column_config.TextColumn("카테고리"),
            "enabled": st.column_config.SelectboxColumn("활성", options=["yes", "no"]),
        },
    )

    if st.button("소스 저장", type="primary"):
        edited["enabled"] = edited["enabled"].apply(normalize_yes_no)
        st.session_state.sources_df = edited[SOURCE_COLUMNS]
        save_all()
        st.success("소스가 저장되었습니다.")

    st.download_button(
        "소스 CSV 다운로드",
        data=csv_download_bytes(st.session_state.sources_df),
        file_name="sources.csv",
        mime="text/csv",
    )


def page_collect() -> None:
    st.subheader("3. 뉴스 수집")

    c1, c2, c3 = st.columns([1, 1, 2])
    with c1:
        limit_per_source = st.slider("소스별 수집 개수", 5, 100, 30, 5)
    with c2:
        min_score = st.slider("최소 점수", -50, 50, 0)
    with c3:
        include_default = st.session_state.get("suggested_include_keywords", DEFAULT_KEYWORDS)
        exclude_default = st.session_state.get("suggested_exclude_keywords", DEFAULT_EXCLUDE_KEYWORDS)

    include_keywords = st.text_area("관심 키워드", value=include_default, height=80)
    exclude_keywords = st.text_area("제외 키워드", value=exclude_default, height=70)

    sources_json = st.session_state.sources_df.to_json(force_ascii=False)

    if st.button("뉴스 수집 시작", type="primary"):
        with st.spinner("RSS 뉴스를 수집하는 중입니다..."):
            cached_fetch.clear()
            raw = cached_fetch(sources_json, limit_per_source)
            scored = score_news(raw, include_keywords, exclude_keywords)
            st.session_state.news_df = scored
            st.session_state.selected_indices = []
        st.success(f"{len(st.session_state.news_df)}개 뉴스를 수집했습니다.")

    news = st.session_state.news_df
    if news.empty:
        st.warning("아직 수집된 뉴스가 없습니다.")
        return

    categories = sorted(news["category"].dropna().unique().tolist())
    selected_categories = st.multiselect("카테고리 필터", categories, default=categories)
    filtered = filter_news(news, min_score=min_score, categories=selected_categories)

    st.write(f"필터링 결과: **{len(filtered)}개**")
    st.dataframe(
        filtered[["score", "category", "title", "summary", "source", "published", "matched_keywords", "link"]],
        use_container_width=True,
        hide_index=False,
    )

    st.download_button(
        "수집 뉴스 CSV 다운로드",
        data=csv_download_bytes(filtered),
        file_name=f"curated_news_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
        mime="text/csv",
    )


def page_select() -> None:
    st.subheader("4. Gemma 기사 선별")

    news = st.session_state.news_df
    if news.empty:
        st.warning("먼저 뉴스 수집을 실행하세요.")
        return

    st.text_area("선별 목표", key="agent_goal", height=100)
    max_select = st.slider("선택 기사 수", 3, 15, 7)

    col1, col2 = st.columns(2)
    with col1:
        if st.button("Gemma가 기사 선별", type="primary", use_container_width=True):
            with st.spinner("Gemma가 기사 목록을 읽고 선별 중입니다..."):
                result = select_articles_with_agent(news, st.session_state.agent_goal, max_select=max_select, model=active_model())
            st.session_state.selection_result = result
            st.session_state.selected_indices = result.get("selected_indices", [])
            st.success(f"{len(st.session_state.selected_indices)}개 기사를 선택했습니다.")

    with col2:
        if st.button("점수 상위 기사 자동 선택", use_container_width=True):
            st.session_state.selected_indices = news.sort_values("score", ascending=False).head(max_select).index.tolist()
            st.success(f"{len(st.session_state.selected_indices)}개 기사를 선택했습니다.")

    if "selection_result" in st.session_state:
        st.markdown("### Gemma 선별 이유")
        st.json(st.session_state.selection_result)

    selected = selected_news_df()
    st.markdown("### 선택된 기사")
    st.dataframe(
        selected[["score", "category", "title", "summary", "source", "published", "matched_keywords", "link"]],
        use_container_width=True,
        hide_index=False,
    )

    st.markdown("### 수동 선택/수정")
    selected_manual = st.multiselect(
        "뉴스 index 선택",
        options=news.index.tolist(),
        default=st.session_state.selected_indices,
        format_func=lambda i: f"[{i}] {news.loc[i, 'title'][:80]}",
    )
    if st.button("수동 선택 반영"):
        st.session_state.selected_indices = selected_manual
        st.success("반영했습니다.")


def page_draft() -> None:
    st.subheader("5. 뉴스레터 초안")

    selected = selected_news_df()
    if selected.empty:
        st.warning("먼저 뉴스를 수집하고 기사를 선택하세요.")
        return

    platform = get_memory().get("platform", "STIBEE")
    platform = st.selectbox("출력 플랫폼", ["STIBEE", "Mailchimp", "Beehiiv", "브런치", "자체 운영"], index=["STIBEE", "Mailchimp", "Beehiiv", "브런치", "자체 운영"].index(platform) if platform in ["STIBEE", "Mailchimp", "Beehiiv", "브런치", "자체 운영"] else 0)
    st.info(build_platform_guide(platform))

    col1, col2 = st.columns(2)
    with col1:
        if st.button("Gemma가 뉴스레터 초안 생성", type="primary", use_container_width=True):
            with st.spinner("Gemma가 뉴스레터 초안을 작성 중입니다..."):
                st.session_state.draft_md = draft_newsletter_with_agent(selected, st.session_state.agent_goal, platform, model=active_model())
    with col2:
        if st.button("Gemma가 제목 후보 생성", use_container_width=True):
            with st.spinner("제목 후보 생성 중..."):
                st.session_state.title_suggestions = generate_titles(selected, st.session_state.agent_goal, model=active_model())

    if "title_suggestions" in st.session_state:
        st.markdown("### 제목 후보")
        st.markdown(st.session_state.title_suggestions)

    if not st.session_state.draft_md:
        st.session_state.draft_md = build_markdown(
            title=f"오늘의 핵심 뉴스 {datetime.now().strftime('%Y-%m-%d')}",
            intro="오늘 관심 있게 볼 만한 뉴스를 핵심만 정리했습니다. 각 항목의 원문 링크에서 전체 내용을 확인하세요.",
            selected_df=selected,
            footer="이 뉴스레터는 원문 링크 중심의 큐레이션입니다.",
            max_items=min(10, len(selected)),
        )

    edited_md = st.text_area("뉴스레터 원고 Markdown", value=st.session_state.draft_md, height=520)
    st.session_state.draft_md = edited_md
    html = markdown_to_basic_html(edited_md)

    tab1, tab2, tab3 = st.tabs(["Markdown", "HTML", "미리보기"])
    with tab1:
        st.download_button(
            "Markdown 다운로드",
            data=edited_md.encode("utf-8"),
            file_name=f"gemma_newsletter_{datetime.now().strftime('%Y%m%d')}.md",
            mime="text/markdown",
        )
    with tab2:
        st.code(html, language="html")
        st.download_button(
            "HTML 다운로드",
            data=html.encode("utf-8"),
            file_name=f"gemma_newsletter_{datetime.now().strftime('%Y%m%d')}.html",
            mime="text/html",
        )
    with tab3:
        st.components.v1.html(html, height=700, scrolling=True)

    if st.button("data/exports에 저장"):
        EXPORT_DIR.mkdir(exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        (EXPORT_DIR / f"gemma_newsletter_{ts}.md").write_text(edited_md, encoding="utf-8")
        (EXPORT_DIR / f"gemma_newsletter_{ts}.html").write_text(html, encoding="utf-8")
        st.success(f"저장 완료: data/exports/gemma_newsletter_{ts}.md / .html")


def page_subscribers_send() -> None:
    st.subheader("6. 구독자/발송")

    tab_sub, tab_send = st.tabs(["구독자 관리", "SMTP 발송"])

    with tab_sub:
        edited = st.data_editor(
            st.session_state.subscribers_df,
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "email": st.column_config.TextColumn("이메일"),
                "name": st.column_config.TextColumn("이름"),
                "tags": st.column_config.TextColumn("태그"),
                "status": st.column_config.SelectboxColumn("상태", options=["active", "paused", "unsubscribed"]),
            },
        )
        if st.button("구독자 저장", type="primary"):
            st.session_state.subscribers_df = dedupe_by_email(edited[SUBSCRIBER_COLUMNS])
            save_all()
            st.success("저장했습니다.")

        st.download_button(
            "구독자 CSV 다운로드",
            data=csv_download_bytes(dedupe_by_email(edited[SUBSCRIBER_COLUMNS])),
            file_name="subscribers.csv",
            mime="text/csv",
        )

    with tab_send:
        st.warning("대량 발송은 STIBEE/Mailchimp/Beehiiv를 권장합니다. SMTP는 테스트 또는 소규모 발송용입니다.")
        if not smtp_configured():
            st.info("SMTP 설정이 없습니다. .env 또는 Streamlit Secrets를 확인하세요.")
        else:
            with st.expander("SMTP 설정 상태 확인"):
                st.json(smtp_debug_info())
                st.caption("비밀번호 값은 표시하지 않고, 설정 여부와 길이만 표시합니다. Gmail 앱 비밀번호는 보통 공백 제외 16자리입니다.")

        subject = st.text_input("메일 제목", value=f"오늘의 핵심 뉴스 {datetime.now().strftime('%Y-%m-%d')}")
        html = markdown_to_basic_html(st.session_state.get("draft_md", ""))
        active = st.session_state.subscribers_df[st.session_state.subscribers_df["status"].astype(str).str.lower() == "active"] if not st.session_state.subscribers_df.empty else pd.DataFrame(columns=SUBSCRIBER_COLUMNS)

        mode = st.radio("발송 대상", ["테스트 이메일 1명", "active 구독자 전체"], horizontal=True)
        if mode == "테스트 이메일 1명":
            test_email = st.text_input("테스트 이메일")
            recipients = [test_email] if test_email else []
        else:
            recipients = active["email"].dropna().astype(str).tolist()
            st.caption(f"active 구독자 {len(recipients)}명 대상")

        st.components.v1.html(html, height=500, scrolling=True)
        confirm = st.checkbox("발송 내용을 확인했습니다.")
        if st.button("SMTP로 발송", type="primary", disabled=not confirm):
            if not recipients:
                st.error("발송 대상이 없습니다.")
                return
            with st.spinner("SMTP 발송을 시도하는 중입니다..."):
                sent, errors = send_newsletter(recipients, subject, html, text_body=subject)
            if sent:
                st.success(f"{sent}건 발송했습니다.")
            if errors:
                st.error("발송 실패 또는 일부 실패")
                for err in errors:
                    st.warning(err)


def page_deploy() -> None:
    st.subheader("7. 배포 가이드")

    st.markdown(
        """
### VS Code 로컬 실행

```powershell
cd my_newsletter_gemma_agent
python -m venv venv
venv\\Scripts\\activate
pip install -r requirements.txt
copy .env.example .env
notepad .env
streamlit run app.py
```

### GitHub 업로드

```powershell
git init
git add .
git commit -m "Initial commit: Gemma newsletter agent"
git branch -M main
git remote add origin https://github.com/사용자명/저장소명.git
git push -u origin main
```

### Streamlit Cloud Secrets

```toml
HF_TOKEN = "hf_your_token_here"
HF_MODEL = "google/gemma-4-26B-A4B-it"
```

### 모델 오류가 날 때

- HF_TOKEN이 맞는지 확인
- Gemma 모델 페이지에서 라이선스/사용 조건 동의 확인
- Inference Providers 사용 가능 여부 확인
- 모델 ID를 `google/gemma-4-31B-it`, `google/gemma-4-E2B-it`, provider suffix 포함 모델 등으로 변경해서 테스트
- Streamlit Cloud에서는 로컬 모델 다운로드 방식보다 HF API 호출 방식이 안정적
        """
    )


def main() -> None:
    init_state()
    render_header()
    page = render_sidebar()

    if page == "Agent 홈":
        page_home()
    elif page == "1. 콘셉트/키워드":
        page_concept_keywords()
    elif page == "2. 뉴스 소스":
        page_sources()
    elif page == "3. 뉴스 수집":
        page_collect()
    elif page == "4. Gemma 기사 선별":
        page_select()
    elif page == "5. 뉴스레터 초안":
        page_draft()
    elif page == "6. 구독자/발송":
        page_subscribers_send()
    elif page == "7. 배포 가이드":
        page_deploy()


if __name__ == "__main__":
    main()
