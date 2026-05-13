# 나만의 뉴스 만들기 Gemma 4 Agent

`moanews.co.kr` 같은 뉴스 모아보기 구조를 참고하되, 단순 수집이 아니라 **Google Gemma 4 기반 에이전트가 사용자를 도와 뉴스레터를 만드는 Streamlit 앱**입니다.

## 핵심 개념

사용자가 매번 직접 키워드, 기사, 제목, 요약, 발송문구를 고르는 대신 Gemma 4 에이전트가 아래 작업을 도와줍니다.

- 어떤 독자에게 어떤 뉴스레터를 만들지 질문
- 관심 키워드/제외 키워드 추천
- RSS 뉴스 수집 결과에서 기사 선별
- 기사별 핵심 포인트 요약
- 뉴스레터 제목 A/B 테스트 후보 생성
- 도입문, 본문, CTA, 푸터 작성
- STIBEE, Mailchimp, Beehiiv, 브런치용 원고 변환
- 구독자 태그/세그먼트 추천

## 폴더 구조

```text
my_newsletter_gemma_agent/
├─ app.py
├─ requirements.txt
├─ README.md
├─ .env.example
├─ .gitignore
├─ run_windows.bat
├─ run_powershell.ps1
├─ data/
│  ├─ sources.csv
│  └─ subscribers.csv
├─ src/
│  ├─ agent.py
│  ├─ llm_client.py
│  ├─ news_fetcher.py
│  ├─ newsletter.py
│  ├─ emailer.py
│  ├─ storage.py
│  └─ config.py
└─ .streamlit/
   └─ secrets.toml.example
```

## VS Code 로컬 실행

```powershell
cd my_newsletter_gemma_agent
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
notepad .env
streamlit run app.py
```

macOS/Linux:

```bash
cd my_newsletter_gemma_agent
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
streamlit run app.py
```

## Streamlit Cloud 배포

1. GitHub에 이 폴더를 업로드합니다.
2. Streamlit Cloud에서 새 앱을 만들고 `app.py`를 지정합니다.
3. `Settings > Secrets`에 아래 값을 넣습니다.

```toml
HF_TOKEN = "hf_your_token_here"
HF_MODEL = "google/gemma-4-26B-A4B-it"
```

SMTP 발송도 쓸 경우:

```toml
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = "587"
SMTP_USER = "your_email@gmail.com"
SMTP_PASSWORD = "your_app_password"
SMTP_FROM_NAME = "My News Agent"
```

## HF_TOKEN 주의사항

- Hugging Face 계정에서 토큰을 발급해야 합니다.
- Inference Providers 사용 권한이 필요할 수 있습니다.
- Gemma 모델은 모델 페이지에서 라이선스/사용 조건 동의가 필요할 수 있습니다.
- Provider에 따라 모델 지원 여부가 달라질 수 있으므로, 앱에서 모델 ID를 바꿔 테스트할 수 있게 했습니다.

## 추천 운영 구조

### 초기 MVP
- 이 앱: 뉴스 수집, 큐레이션, 초안 생성
- STIBEE/Mailchimp/Beehiiv: 실제 대량 발송, 구독폼, 통계

### 자체 운영
- 이 앱: 구독자 CSV + SMTP 발송
- 적합: 내부 테스트, 소규모 뉴스레터
- 주의: 대량 발송 평판, 수신거부, 반송 처리를 직접 관리해야 함

## 저작권/운영 주의

- 언론사 기사 전문을 무단 복제하지 마세요.
- 제목, 짧은 요약, 출처, 원문 링크 중심의 큐레이션을 권장합니다.
- RSS 제공 조건과 각 사이트의 이용약관을 확인하세요.


## Gmail SMTP 인증 오류 해결

`SMTPAuthenticationError`가 발생하면 대부분 아래 원인입니다.

1. Gmail 일반 로그인 비밀번호를 `SMTP_PASSWORD`에 넣은 경우
2. Google 계정 2단계 인증이 꺼져 있어 앱 비밀번호를 만들 수 없는 경우
3. 앱 비밀번호를 복사할 때 공백/오타가 들어간 경우
4. `SMTP_USER`와 앱 비밀번호를 발급한 Gmail 계정이 다른 경우
5. Google Workspace 계정에서 관리자가 SMTP/앱 비밀번호 사용을 막은 경우

Gmail 권장 설정:

```toml
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = "587"
SMTP_USER = "your_email@gmail.com"
SMTP_PASSWORD = "16자리_앱_비밀번호"
SMTP_FROM_NAME = "My News Agent"
```

앱 비밀번호는 Google 계정 > 보안 > 2단계 인증 > 앱 비밀번호에서 생성합니다.
Gmail 일반 로그인 비밀번호를 넣으면 인증 실패가 날 수 있습니다.
