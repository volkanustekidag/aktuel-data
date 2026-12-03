from __future__ import annotations

import datetime as dt
import re
import urllib.error

from common import *  # noqa: F401,F403
from common import catalog, clean, fetch_json, fetch_text, parse_tr_dates, tr_lower, AYLAR, pdf_key, pdf_pages

# --------------------------------------------------------------------------- #
# ŞOK  —  https://kurumsal.sokmarket.com.tr/tr/firsatlar
# Broşürler PDF (~35 MB); sayfalar WebP'ye çevrilir (common.pdf_pages).
# --------------------------------------------------------------------------- #

SOK_BASE = "https://kurumsal.sokmarket.com.tr"
SOK_URL = f"{SOK_BASE}/tr/firsatlar"


def scrape_sok(today: dt.date, ctx: dict) -> list[dict]:
    h = fetch_text(SOK_URL)
    out = []
    cards = re.findall(
        r'<a href="(/uploads/pdf/[^"]+\.pdf)"[^>]*class="bc-aktual-card[^"]*">(.*?)</a>',
        h, re.S,
    )
    for pdf_path, body in cards:
        title_m = re.search(r'aktual-card-title[^>]*>(.*?)</h3>', body, re.S)
        date_m = re.search(r'aktual-card-date[^>]*>(.*?)</div>', body, re.S)
        cover_m = re.search(r'<img src="([^"]+)"', body)
        title = clean(re.sub(r"<[^>]+>", " ", title_m.group(1))) if title_m else "Fırsatlar"
        date_txt = clean(date_m.group(1)) if date_m else ""
        pdf_url = SOK_BASE + pdf_path
        key = pdf_key(pdf_path)  # eski sürümle aynı anahtar (önbellek korunur)
        vf, vt = parse_tr_dates(date_txt, today)
        out.append(catalog(
            "sok", key, title, date_txt,
            pdf_pages("sok", pdf_url, ctx, key=key),
            cover=SOK_BASE + cover_m.group(1) if cover_m else None,
            valid_from=vf, valid_to=vt,
            source=pdf_url,
        ))
    if not out:
        raise RuntimeError("ŞOK: hiç broşür bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "ŞOK"
scrape = scrape_sok
