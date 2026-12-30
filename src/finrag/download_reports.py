# -*- coding: utf-8 -*-
"""Download the twelve 2024 annual reports from CNINFO (巨潮资讯).

Usage:  python -m finrag.download_reports
The script only uses the Python standard library.  It queries the same public
announcement API that backs https://www.cninfo.com.cn/, verifies that the
selected announcement is a full Chinese annual report, and never re-downloads
a file whose SHA-256 already matches the manifest.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
PDF_DIR = DATA / "reports" / "pdf"
MANIFEST = DATA / "reports" / "annual_reports_2024.json"
BASE = "https://www.cninfo.com.cn"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

# The selection deliberately spans leaders, national second-tier brands and
# regional distillers.  All are A-share listed baijiu companies with a
# standalone 2024 annual report disclosed on CNINFO.
COMPANIES = [
    {"company": "贵州茅台", "code": "600519", "orgId": "gssh0600519", "column": "sse"},
    {"company": "五粮液", "code": "000858", "orgId": "gssz0000858", "column": "szse"},
    {"company": "泸州老窖", "code": "000568", "orgId": "gssz0000568", "column": "szse"},
    {"company": "山西汾酒", "code": "600809", "orgId": "gssh0600809", "column": "sse"},
    {"company": "洋河股份", "code": "002304", "orgId": "9900008689", "column": "szse"},
    {"company": "古井贡酒", "code": "000596", "orgId": "gssz0000596", "column": "szse"},
    {"company": "今世缘", "code": "603369", "orgId": "9900023168", "column": "sse"},
    {"company": "迎驾贡酒", "code": "603198", "orgId": "9900023736", "column": "sse"},
    {"company": "口子窖", "code": "603589", "orgId": "9900023518", "column": "sse"},
    {"company": "舍得酒业", "code": "600702", "orgId": "gssh0600702", "column": "sse"},
    {"company": "水井坊", "code": "600779", "orgId": "gssh0600779", "column": "sse"},
    {"company": "老白干酒", "code": "600559", "orgId": "gssh0600559", "column": "sse"},
]


def _post_form(url: str, data: dict, timeout: int = 30) -> dict:
    headers = {
        "User-Agent": UA,
        "Referer": BASE + "/",
        "Accept": "*/*",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest",
    }
    request = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _beijing_date(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone(timedelta(hours=8))).date().isoformat()


def find_report(company: dict) -> dict:
    payload = {
        "pageNum": "1", "pageSize": "30", "column": company["column"],
        "tabName": "fulltext", "plate": "", "stock": f'{company["code"]},{company["orgId"]}',
        "searchkey": "", "secDate": "", "tdate": "", "type": "",
        "category": "category_ndbg_szsh", "trade": "",
        "seDate": "2025-01-01~2025-12-31", "sortName": "", "sortType": "", "isHLtitle": "true",
    }
    data = _post_form(BASE + "/new/hisAnnouncement/query", payload)
    candidates = []
    for item in data.get("announcements") or []:
        title = item.get("announcementTitle", "")
        if "2024年年度报告" not in title:
            continue
        # Exclude summaries, English versions, corrections, inquiries, etc.
        if re.search(r"摘要|英文|更正|补充|问询|回复|审计|说明|摘录|取消|已取消|第.?.?次|公告", title):
            continue
        candidates.append(item)
    if not candidates:
        raise RuntimeError(f"No standalone 2024 annual report found for {company['company']}")
    # Prefer an exact title ending, then the original non-corrected item.
    candidates.sort(key=lambda x: (not x["announcementTitle"].endswith("2024年年度报告"), x.get("announcementTime", 0)))
    item = candidates[0]
    return {
        **company,
        "exchange": "上交所" if company["code"].startswith("6") else "深交所",
        "title": item["announcementTitle"],
        "period": "2024年年度报告",
        "announcement_id": str(item["announcementId"]),
        "announced_at": _beijing_date(item["announcementTime"]),
        "url": "https://static.cninfo.com.cn/" + item["adjunctUrl"],
        "disclosure_page": f'{BASE}/new/disclosure/listNotice?stockCode={company["code"]}&orgId={company["orgId"]}',
        "source": "巨潮资讯网（CNINFO）",
        "filename": f'{company["code"]}_{company["company"]}_2024_annual.pdf',
    }


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def download(url: str, dest: Path, expected_sha: str | None = None, attempts: int = 4) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and expected_sha and _sha256(dest) == expected_sha:
        print(f"  cached {dest.name}")
        return
    tmp = dest.with_suffix(dest.suffix + ".part")
    headers = {"User-Agent": UA, "Referer": BASE + "/"}
    for attempt in range(1, attempts + 1):
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=90) as response, tmp.open("wb") as out:
                total = 0
                while True:
                    block = response.read(262144)
                    if not block:
                        break
                    out.write(block)
                    total += len(block)
            if tmp.stat().st_size < 100_000:
                raise RuntimeError(f"downloaded file suspiciously small ({tmp.stat().st_size} bytes)")
            if not tmp.read_bytes().startswith(b"%PDF"):
                raise RuntimeError("downloaded content does not start with %PDF")
            tmp.replace(dest)
            print(f"  downloaded {dest.name}: {total/1024:.0f} KB")
            return
        except Exception as exc:  # noqa: BLE001 - retried and re-raised below
            print(f"  attempt {attempt} failed for {dest.name}: {exc}")
            if attempt == attempts:
                raise
            time.sleep(2 * attempt)


def main(refresh_metadata: bool = True) -> list[dict]:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    old = {}
    if MANIFEST.exists():
        old = {x["code"]: x for x in json.loads(MANIFEST.read_text(encoding="utf-8"))}
    rows = []
    for company in COMPANIES:
        code = company["code"]
        print(f"[{code}] {company['company']} — querying CNINFO")
        info = find_report(company)
        dest = PDF_DIR / info["filename"]
        prev_sha = old.get(code, {}).get("sha256")
        download(info["url"], dest, prev_sha)
        info["size_bytes"] = dest.stat().st_size
        info["sha256"] = _sha256(dest)
        info["page_count"] = old.get(code, {}).get("page_count")
        rows.append(info)
        time.sleep(0.5)
    MANIFEST.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(rows)} reports to {MANIFEST}")
    return rows


if __name__ == "__main__":
    main()
