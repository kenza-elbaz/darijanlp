"""Collect procedure sheets from idarati.ma (official portal, law 55.19).

The portal is a client-side rendered web app with no public API, so we drive a
headless browser (Playwright). The script is deliberately polite: one page at a
time, a delay between requests, a few dozen procedures only, for academic and
non-commercial use, with the source URL kept on every record.

Run in Google Colab (your local machine works too):
    !pip install -q playwright && playwright install --with-deps chromium
    !python scripts/collect_idarati.py --out data/corpus --per-keyword 4

Outputs:
    data/corpus/raw_idarati.jsonl   raw sections exactly as displayed (heading -> text)
    data/corpus/procedures.jsonl    normalised records used by the app
    data/corpus/network_log.txt     JSON endpoints seen (helps if the site changes)
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import re
from pathlib import Path

from playwright.async_api import async_playwright

BASE = "https://www.idarati.ma"
LIST_URL = f"{BASE}/idarati-procedures/procedures"

# Search keywords (Arabic: the official language of the sheets) covering the
# procedures citizens ask about most. Edit freely.
KEYWORDS = [
    "البطاقة الوطنية للتعريف", "جواز السفر", "رسم الولادة", "السجل العدلي",
    "شهادة الإقامة", "رخصة السياقة", "عقد الزواج", "الدفتر العائلي",
    "تصحيح الإمضاء", "مطابقة نسخ الوثائق", "شهادة الحياة", "شهادة العزوبة",
    "تسجيل المولود", "شهادة الوفاة", "البطاقة الرمادية", "رخصة البناء",
    "الضمان الاجتماعي", "التأمين الإجباري عن المرض", "اللوائح الانتخابية", "شهادة الجنسية",
]

FIELD_HEADINGS = {
    "documents": ["required documents", "pièces", "documents", "الوثائق"],
    "receiving_office": ["receiving", "dépôt", "réception", "إيداع", "تلقي"],
    "issuing_office": ["issuing", "délivr", "تسليم", "المسلمة", "إصدار"],
    "delay": ["time taken", "délai", "آجال", "أجل", "مدة"],
    "cost": ["cost", "coût", "frais", "التكلفة", "الكلفة", "تكلفة"],
    "legal_refs": ["legal", "juridique", "النصوص", "قانوني"],
}

EXTRACT_JS = r"""
() => {
  const txt = (el) => (el ? el.innerText.trim() : "");
  const h1 = document.querySelector("h1");
  const purpose = h1 && h1.parentElement ? txt(h1.parentElement.querySelector("p")) : "";
  const sections = [];
  document.querySelectorAll("h2").forEach((h) => {
    const box = h.parentElement;
    if (!box) return;
    const items = [...box.querySelectorAll("li")].map((li) => li.innerText.trim()).filter(Boolean);
    let body = items.length ? items : [txt(box).replace(txt(h), "").trim()];
    sections.push({ heading: txt(h), values: body.filter(Boolean) });
  });
  // the administration name is displayed just above the documents block
  const admin = [...document.querySelectorAll("p")].map((p) => p.innerText.trim())
      .find((t) => /وزارة|المديرية|الوكالة|المكتب|الصندوق|جماعة/.test(t) && t.length < 150) || "";
  return { title: txt(h1), purpose, administration: admin, sections };
}
"""


def map_fields(raw: dict) -> dict:
    out = {k: [] for k in FIELD_HEADINGS}
    for sec in raw["sections"]:
        head = sec["heading"].lower()
        for field, keys in FIELD_HEADINGS.items():
            if any(k in head for k in keys):
                out[field].extend(sec["values"])
                break
    return out


async def extract(page, url: str) -> dict:
    await page.goto(url, wait_until="networkidle")
    await page.wait_for_selector("h1", timeout=20000)
    await page.wait_for_timeout(1200)
    raw = await page.evaluate(EXTRACT_JS)
    raw["url"] = url
    return raw


async def search_urls(page, keyword: str, limit: int) -> list[str]:
    await page.goto(LIST_URL, wait_until="networkidle")
    box = page.get_by_role("textbox").first
    await box.fill(keyword)
    await box.press("Enter")
    await page.wait_for_timeout(2500)
    urls = []
    items = page.locator("main li[class], li").filter(has_text=re.compile(r"\S"))
    count = min(await items.count(), 60)
    seen_titles = set()
    for i in range(count):
        if len(urls) >= limit:
            break
        item = items.nth(i)
        title = (await item.inner_text()).strip()
        if not title or title in seen_titles or keyword.split()[0] not in title:
            continue
        seen_titles.add(title)
        try:
            await item.click(timeout=5000)
            await page.wait_for_url(re.compile(r"/procedure/[0-9a-f-]{36}"), timeout=10000)
            urls.append(page.url.split("?")[0])
            await page.go_back(wait_until="networkidle")
            await page.wait_for_timeout(1500)
            # the search may be reset after going back: refill it
            box = page.get_by_role("textbox").first
            if (await box.input_value()) != keyword:
                await box.fill(keyword)
                await box.press("Enter")
                await page.wait_for_timeout(2500)
            items = page.locator("main li[class], li").filter(has_text=re.compile(r"\S"))
        except Exception as exc:  # item was not a procedure link
            print(f"   skip '{title[:40]}': {type(exc).__name__}")
    return urls


async def main(args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    net_log = open(out / "network_log.txt", "w", encoding="utf-8")
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page(locale="ar-MA")
        page.on("response", lambda r: net_log.write(f"{r.status} {r.url}\n")
                if "json" in (r.headers.get("content-type") or "") else None)

        urls: list[str] = list(dict.fromkeys(args.urls or []))
        if not args.urls:
            for kw in KEYWORDS:
                found = await search_urls(page, kw, args.per_keyword)
                print(f"{kw}: {len(found)} procedure(s)")
                urls.extend(u for u in found if u not in urls)
                await asyncio.sleep(args.delay)

        raw_f = open(out / "raw_idarati.jsonl", "w", encoding="utf-8")
        proc_f = open(out / "procedures.jsonl", "w", encoding="utf-8")
        for n, url in enumerate(urls, 1):
            try:
                raw = await extract(page, url)
            except Exception as exc:
                print(f"FAILED {url}: {exc}")
                continue
            raw_f.write(json.dumps(raw, ensure_ascii=False) + "\n")
            f = map_fields(raw)
            rec = {
                "id": f"IDR-{n:03d}", "title": raw["title"], "url": url,
                "purpose": raw["purpose"], "administration": raw["administration"], "theme": "",
                "documents": f["documents"], "receiving_office": f["receiving_office"],
                "issuing_office": f["issuing_office"], "delay": " ".join(f["delay"]),
                "cost": " ".join(f["cost"]), "legal_refs": f["legal_refs"], "collected_at": today,
            }
            proc_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"[{n}/{len(urls)}] {raw['title'][:70]} | docs={len(f['documents'])}")
            await asyncio.sleep(args.delay)
        await browser.close()
    print(f"Done: {out / 'procedures.jsonl'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/corpus")
    ap.add_argument("--per-keyword", type=int, default=3)
    ap.add_argument("--delay", type=float, default=1.5, help="seconds between requests")
    ap.add_argument("--urls", nargs="*", help="extract only these procedure URLs")
    asyncio.run(main(ap.parse_args()))
