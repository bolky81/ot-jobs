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

REGION_RULES = [
    ("서울", r"(서울|강남|서초|송파|강동|마포|용산|종로|중구|은평|노원|도봉|강북|성북|동대문|광진|성동|영등포|구로|금천|관악|동작|양천|강서)"),
    ("경기", r"(경기|수원|성남|분당|고양|일산|용인|부천|안산|안양|남양주|화성|동탄|평택|의정부|파주|운정|김포|광명|하남|미사|군포|오산|이천|양주|구리|안성|포천|여주|연천|가평)"),
    ("인천", r"(인천|송도|청라|부평|남동|연수|계양|미추홀)"),
    ("강원", r"(강원|춘천|원주|강릉|속초|동해|삼척|홍천|횡성|평창|정선)"),
    ("대전", r"(대전|서구|유성|대덕)"),
    ("세종", r"(세종)"),
    ("충북", r"(충북|청주|충주|제천)"),
    ("충남", r"(충남|천안|아산|서산|당진|보령|논산)"),
    ("대구", r"(대구|수성|달서)"),
    ("울산", r"(울산)"),
    ("부산", r"(부산|해운대|부산진|동래|사하)"),
    ("경북", r"(경북|포항|구미|경주|안동|경산)"),
    ("경남", r"(경남|창원|김해|양산|진주|거제)"),
    ("광주", r"(광주|광산)"),
    ("전북", r"(전북|전주|익산|군산)"),
    ("전남", r"(전남|여수|순천|목포)"),
    ("제주", r"(제주|서귀포)"),
]

OT_KEYWORDS = ("작업치료", "감통", "감각통합", "OT", "발달치료")


def make_id(source: str, url: str, key: str) -> str:
    raw = f"{source}|{url}|{key}".strip()
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]


def guess_region(text: str) -> str:
    for region, pattern in REGION_RULES:
        if re.search(pattern, text):
            return region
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

    # 1차: 테이블/리스트/카드 행 단위 파싱
    containers = soup.select("table tbody tr, ul li, .board-list > div, .list-item")
    for el in containers:
        text = " ".join(el.get_text(" ", strip=True).split())
        if len(text) < 12:
            continue
        if "작업치료" not in text and "OT" not in text and "채용" not in text and "모집" not in text:
            continue
        if "주간 BEST" in text or "임금 제시 공고" in text:
            continue

        link = el.select_one("a[href]")
        href = urljoin(url, link.get("href", "")) if link else url
        if href in seen and href != url:
            continue

        title = " ".join(link.get_text(" ", strip=True).split()) if link else text[:70]
        if len(title) < 4:
            continue

        key = f"{title}|{text[:60]}"
        item_id = make_id("thankyouot", href, key)
        if item_id in seen:
            continue
        seen.add(item_id)

        items.append({
            "id": item_id,
            "source": "땡큐오티",
            "title": title,
            "region": guess_region(text),
            "summary": text[:180],
            "url": href,
        })

    # 2차 fallback: 컨테이너가 안 잡히면 링크 기준으로라도 수집
    if not items:
        for a in soup.select("a[href]"):
            title = " ".join(a.get_text(" ", strip=True).split())
            href = urljoin(url, a.get("href", "").strip())
            if "작업치료" not in title or len(title) < 6:
                continue
            item_id = make_id("thankyouot", href, title)
            if item_id in seen:
                continue
            seen.add(item_id)
            row_text = " ".join(a.parent.get_text(" ", strip=True).split()) if a.parent else title
            items.append({
                "id": item_id,
                "source": "땡큐오티",
                "title": title,
                "region": guess_region(row_text),
                "summary": row_text[:180],
                "url": href,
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
        status = cols[1] if len(cols) > 1 else ""
        org = cols[2] if len(cols) > 2 else ""
        title = cols[3] if len(cols) > 3 else row_text[:80]
        period = cols[4] if len(cols) > 4 else ""

        items.append({
            "id": make_id("isorimall", href, f"{org}|{title}|{period}"),
            "source": "아이소리몰",
            "title": f"[{status}] {org} - {title}".strip(" -"),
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
