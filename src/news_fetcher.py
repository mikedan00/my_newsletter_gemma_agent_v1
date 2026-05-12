from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
import re
from typing import Iterable
from urllib.parse import urlparse

import feedparser
import pandas as pd


TAG_RE = re.compile(r"<[^>]+>")


def clean_text(value: object, max_len: int | None = None) -> str:
    text = unescape(str(value or ""))
    text = TAG_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if max_len and len(text) > max_len:
        return text[: max_len - 1].rstrip() + "…"
    return text


def parse_dt(entry: dict) -> str:
    for key in ("published", "updated", "created"):
        raw = entry.get(key)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone().strftime("%Y-%m-%d %H:%M")
            except Exception:
                return str(raw)[:16]
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def source_domain(url: str) -> str:
    try:
        return urlparse(url).netloc.replace("www.", "")
    except Exception:
        return ""


def fetch_one_feed(name: str, rss_url: str, category: str, limit: int = 30) -> list[dict]:
    parsed = feedparser.parse(rss_url)
    rows: list[dict] = []

    for entry in parsed.entries[:limit]:
        link = entry.get("link", "")
        title = clean_text(entry.get("title", ""), 180)
        summary = clean_text(entry.get("summary", entry.get("description", "")), 300)
        if not title or not link:
            continue

        rows.append(
            {
                "title": title,
                "summary": summary,
                "link": link,
                "source": name,
                "domain": source_domain(link),
                "category": category,
                "published": parse_dt(entry),
            }
        )
    return rows


def fetch_feeds(sources_df: pd.DataFrame, limit_per_source: int = 30) -> pd.DataFrame:
    rows: list[dict] = []
    if sources_df.empty:
        return pd.DataFrame(columns=["title", "summary", "link", "source", "domain", "category", "published"])

    for _, row in sources_df.iterrows():
        enabled = str(row.get("enabled", "yes")).strip().lower()
        if enabled not in {"yes", "y", "true", "1", "on"}:
            continue
        name = str(row.get("name", "")).strip() or "RSS"
        url = str(row.get("rss_url", "")).strip()
        category = str(row.get("category", "기타")).strip() or "기타"
        if not url:
            continue
        try:
            rows.extend(fetch_one_feed(name, url, category, limit_per_source))
        except Exception as exc:
            rows.append(
                {
                    "title": f"[수집 실패] {name}",
                    "summary": str(exc),
                    "link": url,
                    "source": name,
                    "domain": source_domain(url),
                    "category": category,
                    "published": datetime.now().strftime("%Y-%m-%d %H:%M"),
                }
            )

    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=["title", "summary", "link", "source", "domain", "category", "published"])

    df = df.drop_duplicates(subset=["link"], keep="first")
    return df.sort_values("published", ascending=False).reset_index(drop=True)


def split_keywords(text: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,;\n]", str(text or "")) if x.strip()]


def score_news(df: pd.DataFrame, include_keywords: str, exclude_keywords: str = "") -> pd.DataFrame:
    if df.empty:
        return df

    includes = split_keywords(include_keywords)
    excludes = split_keywords(exclude_keywords)

    def score_row(row: pd.Series) -> int:
        body = f"{row.get('title', '')} {row.get('summary', '')} {row.get('category', '')}".lower()
        score = 0
        for kw in includes:
            if kw.lower() in body:
                score += 10
        for kw in excludes:
            if kw.lower() in body:
                score -= 20
        if str(row.get("title", "")).startswith("[수집 실패]"):
            score -= 100
        return score

    out = df.copy()
    out["score"] = out.apply(score_row, axis=1)
    out["matched_keywords"] = out.apply(
        lambda row: ", ".join([kw for kw in includes if kw.lower() in f"{row.get('title', '')} {row.get('summary', '')}".lower()]),
        axis=1,
    )
    return out.sort_values(["score", "published"], ascending=[False, False]).reset_index(drop=True)


def filter_news(df: pd.DataFrame, min_score: int, categories: Iterable[str] | None = None) -> pd.DataFrame:
    if df.empty:
        return df
    out = df[df["score"] >= min_score].copy()
    if categories:
        cats = list(categories)
        if cats:
            out = out[out["category"].isin(cats)]
    return out.reset_index(drop=True)


def news_context_for_llm(df: pd.DataFrame, max_items: int = 20) -> str:
    if df.empty:
        return "수집된 뉴스가 없습니다."
    lines: list[str] = []
    for idx, row in df.head(max_items).iterrows():
        lines.append(
            f"[{idx}] score={row.get('score', '')} | category={row.get('category', '')} | source={row.get('source', '')} | published={row.get('published', '')}\n"
            f"title: {row.get('title', '')}\n"
            f"summary: {row.get('summary', '')}\n"
            f"link: {row.get('link', '')}"
        )
    return "\n\n".join(lines)
