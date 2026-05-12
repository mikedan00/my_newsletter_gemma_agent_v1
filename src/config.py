from __future__ import annotations

from pathlib import Path
import os

APP_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = APP_DIR / "data"
SOURCES_CSV = DATA_DIR / "sources.csv"
SUBSCRIBERS_CSV = DATA_DIR / "subscribers.csv"
EXPORT_DIR = DATA_DIR / "exports"
AGENT_MEMORY_JSON = DATA_DIR / "agent_memory.json"

DATA_DIR.mkdir(exist_ok=True)
EXPORT_DIR.mkdir(exist_ok=True)

DEFAULT_KEYWORDS = "AI, 인공지능, 반도체, 삼성전자, 하이닉스, 증시, 금리, 환율, 부동산, 테마주"
DEFAULT_EXCLUDE_KEYWORDS = "광고, 홍보자료, 선정성, 낚시성, 루머"
DEFAULT_MODEL = "google/gemma-4-26B-A4B-it"
HF_ROUTER_URL = "https://router.huggingface.co/v1/chat/completions"


def get_secret(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value:
        return value

    try:
        import streamlit as st
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass

    return default
