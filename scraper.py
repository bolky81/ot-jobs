import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
}

REGIONS = [
    "서울", "인천", "경기", "강원", "대전", "세종",
    "충북", "충남", "대구", "울산", "부산", "경북",
    "경남", "광주", "전북", "전남", "제주",
]

OT_KEYWORDS = ("작업치료", "감통", "감각통합", "OT", "발달치료")


def make_id(source: str, url: str, key: str) -> str:
    raw = f"{source}|{url}|{key}".strip()
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]


def guess_region(text: str) -> str:
    for r in REGIONS:
        if re.search(rf"(^|[\s,·/\[]){r}([\s,·/\]시도]|$)", text):
            return r
    return "기타"


def is_ot_related(text: str) -> bool:
    return any(k.lower() in text.lower() for k in OT_KEYWORDS)


def fetch_html(url: str, timeout: int = 15) -> str | None:
    try:
        res = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        res.raise_for_status()
        res.encoding = res.apparent_encoding or "utf-8"
        return res.text
    except Exception as exc:
        print(f"[WARN] fetch failed ({url}): {exc}")
        return None


def parse_thankyouot() -> list[dict]:
    url = "https://www.thankyouot.com/board1"
    html = fetch_html(url)
    if not html:
        return []

    soup = BeautifulSoup(html, "html.parser")
    items = []
    seen = set()

    for a in soup.select("a[href]"):
        href = a.get("href", "").strip()
        title = " ".join(a.get_text(" ", strip=True).split())
        if not title or len(title) < 6:
            continue
        if not re.search(r"/(board1|view|article|post|job)", href) and "작업치료" not in title:
            continue

        full_url = urljoin(url, href)
        if full_url in seen or full_url.rstrip("/") == url:
            continue
        seen.add(full_url)

        row_text = " ".join(a.parent.get_text(" ", strip=True).split()) if a.parent else title
        items.append({
            "id": make_id("thankyouot", full_url, title),
            "source": "땡큐오티",
            "title": title,
            "region": guess_region(row_text),
            "summary": row_text[:180],
            "url": full_url,
        })

    return items[:40]


def parse_isorimall() -> list[dict]:
    url = "https://www.isorimall.com/job-community/list"
    html = fetch_html(url)
    if not html:
        return []

    soup = BeautifulSoup(html, "html.parser")
    items = []

    for tr in soup.select("table tbody tr"):
        cols = [" ".join(td.get_text(" ", strip=True).split()) for td in tr.select("td")]
        if len(cols) < 4:
            continue
        row_text = " ".join(cols)
        if not is_ot_related(row_text):
            continue

        link = tr.select_one("a[href]")
        href = urljoin(url, link.get("href", "")) if link else url
        org = cols[1] if len(cols) > 1 else ""
        title = cols[2] if len(cols) > 2 else row_text[:80]
        period = cols[3] if len(cols) > 3 else ""

        items.append({
            "id": make_id("isorimall", href, f"{org}|{title}|{period}"),
            "source": "아이소리몰",
            "title": f"[{org}] {title}".strip(),
            "region": guess_region(row_text),
            "summary": f"모집기간: {period} · {row_text[:140]}",
            "url": href,
        })

    return items[:40]


def main() -> None:
    out_path = Path("data/jobs.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    existing = {}
    if out_path.exists():
        try:
            prev = json.loads(out_path.read_text(encoding="utf-8"))
            for item in prev.get("jobs", []):
                existing[item["id"]] = item
        except Exception:
            pass

    now_iso = datetime.now(timezone.utc).isoformat()
    collected = parse_thankyouot() + parse_isorimall()

    sources_status = {
        "thankyouot": sum(1 for x in collected if x["source"] == "땡큐오티"),
        "isorimall": sum(1 for x in collected if x["source"] == "아이소리몰"),
    }

    for item in collected:
        item["seen_at"] = now_iso
        existing[item["id"]] = item

    jobs = list(existing.values())[-300:]
    payload = {
        "updated_at": now_iso,
        "sources_status": sources_status,
        "count": len(jobs),
        "jobs": jobs,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(jobs)} jobs | status={sources_status}")


if __name__ == "__main__":
    main()
