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


SEARCH_PLACEHOLDER = re.compile(r"keyword|mot-cl|بحث|كلمة|recherche", re.I)


async def run_search(page, keyword: str):
    """Open the list page, type the keyword in the MAIN search box and return the
    locator of the result items (the list right next to that box)."""
    await page.goto(LIST_URL, wait_until="networkidle")
    box = page.get_by_placeholder(SEARCH_PLACEHOLDER).first
    if not await box.count():
        box = page.get_by_role("textbox", name=SEARCH_PLACEHOLDER).first
    await box.click()
    await box.fill("")
    await box.type(keyword, delay=40)      # real key events: the site filters as you type
    await box.press("Enter")
    await page.wait_for_timeout(3500)
    # Result items are the innermost <li> whose text contains one of the searched
    # words (>= 4 letters). Menu / carousel items never contain them.
    words = [w for w in keyword.split() if len(w) >= 4] or [keyword]
    pattern = re.compile("|".join(re.escape(w) for w in words))
    # role-based: matches <li> and <div role="listitem"> alike
    items = (page.get_by_role("listitem").filter(has_text=pattern)
             .filter(has_not=page.get_by_role("listitem")))
    if not await items.count():
        # fallback: any clickable element whose own text matches
        items = page.locator("[class*=card], [class*=item], a, button").filter(has_text=pattern) \
                    .filter(has_not=page.locator("[class*=card], [class*=item]"))
    return items


async def search_urls(page, keyword: str, limit: int, debug_dir: Path | None = None) -> list[str]:
    items = await run_search(page, keyword)
    if debug_dir:
        await page.screenshot(path=str(debug_dir / f"search_{abs(hash(keyword)) % 10000}.png"))
    titles = [t.strip() for t in await items.all_inner_texts()][:limit]
    print(f"   {await items.count()} candidate item(s) for '{keyword}'")
    if not titles and debug_dir:
        # diagnostic: save the HTML around the first matching text node
        words = [w for w in keyword.split() if len(w) >= 4] or [keyword]
        html = await page.evaluate(
            """(w) => { const el = [...document.querySelectorAll('body *')]
                 .filter(e => e.children.length === 0 && e.textContent.includes(w))
                 .find(e => e.tagName !== 'INPUT');
               if (!el) return 'NOT FOUND';
               let p = el; for (let i = 0; i < 5 && p.parentElement; i++) p = p.parentElement;
               return p.outerHTML.slice(0, 6000); }""", words[-1])
        (debug_dir / f"dom_{abs(hash(keyword)) % 10000}.html").write_text(html, encoding="utf-8")
        print(f"   saved DOM sample to {debug_dir}")
    urls = []
    for i, title in enumerate(titles):
        try:
            if i > 0:  # the search is lost after navigating back: redo it
                items = await run_search(page, keyword)
            await items.nth(i).click(timeout=8000)
            await page.wait_for_url(re.compile(r"/procedure/[0-9a-f-]{36}"), timeout=15000)
            url = page.url.split("?")[0]
            if url not in urls:
                urls.append(url)
            print(f"   + {title[:70]}")
        except Exception as exc:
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
        debug_dir = out / "debug"
        debug_dir.mkdir(exist_ok=True)

        already = set()
        raw_path = out / "raw_idarati.jsonl"
        if args.append and raw_path.exists():
            already = {json.loads(l)["url"] for l in raw_path.read_text(encoding="utf-8").splitlines() if l.strip()}
            print(f"Append mode: {len(already)} procedures already collected")
        urls: list[str] = list(dict.fromkeys(args.urls or []))
        if not args.urls:
            keywords = args.keywords or KEYWORDS
            keywords = keywords[:args.max_keywords] if args.max_keywords else keywords
            for kw in keywords:
                found = await search_urls(page, kw, args.per_keyword, debug_dir)
                print(f"{kw}: {len(found)} procedure(s)")
                urls.extend(u for u in found if u not in urls)
                await asyncio.sleep(args.delay)
        urls = [u for u in urls if u not in already]
        with open(out / "urls.txt", "a" if args.append else "w", encoding="utf-8") as uf:
            uf.write("\n".join(urls) + "\n")
        if not urls:
            print("No procedure found: existing procedures.jsonl left untouched. "
                  f"Look at the screenshots in {debug_dir} and send them.")
            await browser.close()
            return

        with open(raw_path, "a" if args.append else "w", encoding="utf-8") as raw_f:
            for n, url in enumerate(urls, 1):
                try:
                    raw = await extract(page, url)
                except Exception as exc:
                    print(f"FAILED {url}: {exc}")
                    continue
                raw_f.write(json.dumps(raw, ensure_ascii=False) + "\n")
                print(f"[{n}/{len(urls)}] {raw['title'][:70]} | sections={len(raw['sections'])}")
                await asyncio.sleep(args.delay)
        await browser.close()
    print("Raw data saved. Now run: python scripts/normalize_corpus.py")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/corpus")
    ap.add_argument("--per-keyword", type=int, default=3)
    ap.add_argument("--delay", type=float, default=1.5, help="seconds between requests")
    ap.add_argument("--urls", nargs="*", help="extract only these procedure URLs")
    ap.add_argument("--append", action="store_true", help="add to the existing raw file")
    ap.add_argument("--keywords", nargs="*", help="override the keyword list")
    ap.add_argument("--max-keywords", type=int, default=0, help="test on the first N keywords only")
    asyncio.run(main(ap.parse_args()))
