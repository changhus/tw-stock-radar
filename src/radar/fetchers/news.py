from __future__ import annotations
from urllib.parse import quote
import feedparser
import requests
from radar.schemas import NewsItem, SourceHealth, WatchlistItem


def _fetch_google_rss(query: str, hl: str, gl: str, ceid: str, timeout_sec: int) -> list[dict[str, str]]:
    url = f"https://news.google.com/rss/search?q={quote(query)}&hl={hl}&gl={gl}&ceid={ceid}"
    resp = requests.get(
        url,
        timeout=timeout_sec,
        headers={"User-Agent": "Mozilla/5.0 TWStockRadar/2.0"},
    )
    resp.raise_for_status()
    feed = feedparser.parse(resp.content)
    rows: list[dict[str, str]] = []
    for entry in feed.entries:
        title = str(getattr(entry, "title", "")).strip()
        published = str(getattr(entry, "published", ""))[:22].strip()
        if title:
            rows.append({"title": title, "published": published})
    return rows


def fetch_stock_news(
    item: WatchlistItem,
    max_tw: int = 6,
    max_intl: int = 3,
    timeout_sec: int = 12,
) -> tuple[list[NewsItem], SourceHealth]:
    items: list[NewsItem] = []
    seen_titles: set[str] = set()
    errors: list[str] = []

    try:
        tw_rows = _fetch_google_rss(
            query=f"{item.name} {item.code} 股票",
            hl="zh-TW",
            gl="TW",
            ceid="TW:zh-Hant",
            timeout_sec=timeout_sec,
        )
        tw_idx = 0
        for row in tw_rows:
            norm = row["title"].lower()
            if norm in seen_titles:
                continue
            seen_titles.add(norm)
            tw_idx += 1
            items.append(
                NewsItem(
                    news_id=f"NEWS_TW_{tw_idx:02d}",
                    source="台灣財經RSS",
                    published_at=row["published"],
                    title=row["title"],
                    is_official=False,
                )
            )
            if tw_idx >= max_tw:
                break
    except Exception as exc:
        errors.append(f"TW RSS: {exc}")

    if item.en_keywords and max_intl > 0:
        try:
            intl_rows = _fetch_google_rss(
                query=item.en_keywords,
                hl="en-US",
                gl="US",
                ceid="US:en",
                timeout_sec=timeout_sec,
            )
            intl_idx = 0
            for row in intl_rows:
                norm = row["title"].lower()
                if norm in seen_titles:
                    continue
                seen_titles.add(norm)
                intl_idx += 1
                items.append(
                    NewsItem(
                        news_id=f"NEWS_INTL_{intl_idx:02d}",
                        source="國際產業RSS",
                        published_at=row["published"],
                        title=row["title"],
                        is_official=False,
                    )
                )
                if intl_idx >= max_intl:
                    break
        except Exception as exc:
            errors.append(f"INTL RSS: {exc}")

    ok = len(errors) == 0 or len(items) > 0
    return items, SourceHealth(
        source_name=f"news:{item.code}",
        ok=ok,
        record_count=len(items),
        from_cache=False,
        error="; ".join(errors) if errors else None,
    )
