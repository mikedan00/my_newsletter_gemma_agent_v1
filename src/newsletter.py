from __future__ import annotations

from datetime import datetime
from html import escape

import pandas as pd


def build_markdown(
    title: str,
    intro: str,
    selected_df: pd.DataFrame,
    footer: str,
    max_items: int = 10,
) -> str:
    today = datetime.now().strftime("%Y-%m-%d")
    lines: list[str] = [f"# {title}", "", f"발행일: {today}", ""]
    if intro.strip():
        lines.extend([intro.strip(), ""])

    if selected_df.empty:
        lines.append("오늘 선택된 뉴스가 없습니다.")
    else:
        for i, (_, row) in enumerate(selected_df.head(max_items).iterrows(), start=1):
            lines.append(f"## {i}. {row.get('title', '')}")
            meta = " · ".join(
                [
                    str(row.get("category", "")),
                    str(row.get("source", "")),
                    str(row.get("published", "")),
                ]
            ).strip(" · ")
            if meta:
                lines.append(f"_{meta}_")
            summary = str(row.get("summary", "")).strip()
            if summary:
                lines.append("")
                lines.append(summary)
            link = str(row.get("link", "")).strip()
            if link:
                lines.append("")
                lines.append(f"[원문 보기]({link})")
            matched = str(row.get("matched_keywords", "")).strip()
            if matched:
                lines.append("")
                lines.append(f"관심 키워드: `{matched}`")
            lines.append("")

    if footer.strip():
        lines.extend(["---", footer.strip()])

    return "\n".join(lines).strip() + "\n"


def markdown_to_basic_html(md: str) -> str:
    html_lines: list[str] = [
        "<!doctype html>",
        "<html><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        "<style>",
        "body{font-family:Arial,'Apple SD Gothic Neo','Noto Sans KR',sans-serif;line-height:1.65;color:#222;max-width:760px;margin:0 auto;padding:24px;background:#fff;}",
        "h1{font-size:28px;margin:0 0 16px;} h2{font-size:20px;margin-top:28px;} h3{font-size:17px;margin-top:20px;}",
        "a{color:#1769e0;text-decoration:none;} .meta{color:#666;font-size:13px;} .footer{color:#777;font-size:13px;border-top:1px solid #eee;margin-top:28px;padding-top:16px;}",
        "li{margin-bottom:6px;}",
        "</style></head><body>",
    ]

    footer_open = False
    for raw in md.splitlines():
        line = raw.rstrip()
        if line.startswith("# "):
            html_lines.append(f"<h1>{escape(line[2:].strip())}</h1>")
        elif line.startswith("## "):
            html_lines.append(f"<h2>{escape(line[3:].strip())}</h2>")
        elif line.startswith("### "):
            html_lines.append(f"<h3>{escape(line[4:].strip())}</h3>")
        elif line.startswith("---"):
            if not footer_open:
                html_lines.append("<div class='footer'>")
                footer_open = True
        elif line.startswith("_") and line.endswith("_") and len(line) > 2:
            html_lines.append(f"<p class='meta'>{escape(line.strip('_'))}</p>")
        elif line.startswith("[원문 보기](") and line.endswith(")"):
            url = line.replace("[원문 보기](", "")[:-1]
            html_lines.append(f"<p><a href='{escape(url)}' target='_blank' rel='noopener'>원문 보기 →</a></p>")
        elif line.startswith("- "):
            html_lines.append(f"<p>• {escape(line[2:].strip())}</p>")
        elif line.strip():
            safe = escape(line).replace("`", "")
            safe = auto_link(safe)
            html_lines.append(f"<p>{safe}</p>")
        else:
            html_lines.append("")

    if footer_open:
        html_lines.append("</div>")
    html_lines.append("</body></html>")
    return "\n".join(html_lines)


def auto_link(text: str) -> str:
    parts = text.split()
    out = []
    for p in parts:
        if p.startswith("http://") or p.startswith("https://"):
            out.append(f"<a href='{p}' target='_blank' rel='noopener'>{p}</a>")
        else:
            out.append(p)
    return " ".join(out)


def build_platform_guide(platform: str) -> str:
    platform = platform.lower()
    if "stibee" in platform or "스티비" in platform:
        return "STIBEE 운영: HTML 원고와 구독자 CSV를 내려받아 스티비 주소록/캠페인 작성 화면에 업로드하세요."
    if "mailchimp" in platform or "메일침프" in platform:
        return "Mailchimp 운영: CSV 구독자 파일을 Audience에 가져오고, HTML 원고를 Email Builder에 붙여 넣으세요."
    if "beehiiv" in platform:
        return "Beehiiv 운영: 수익화/추천 프로그램/커뮤니티를 중시한다면 Beehiiv에서 발행하고, 이 앱은 수집·큐레이션 엔진으로 사용하세요."
    if "브런치" in platform:
        return "브런치 운영: 완성된 Markdown을 브런치 글 초안으로 다듬고, 브런치 구독자에게 발행하세요."
    return "자체 운영: 앱에서 구독자 CSV를 관리하고 SMTP로 발송할 수 있습니다. 대량 발송은 전문 플랫폼 사용을 권장합니다."
