"""Kim Market — https://www.kimmarket.com/kurumsal/kim-insert.html ("Güncel İnsört")

Düz HTML (IIS, iso-8859-9). Liste sayfasında her insört bir kart:
  <a href="insert-detay-<slug>-<id>.html"><img src="../dosyalar/site_resim/insert/<n>.jpg" alt="1-4 Aralık I Ege">
Detay sayfası bir pdf.js flipbook; PDF adresi <div class="... flip-book-container" src="...pdf">.
Bölgesel insörtler var ("... I Ege", "... I Marmara"); her biri ayrı katalog.
PDF'ler common.pdf_pages ile WebP'ye çevrilir.
"""

from __future__ import annotations

import datetime as dt
import re
import sys
import urllib.parse

from common import catalog, clean, fetch, parse_tr_dates, pdf_key, pdf_pages

KIM_URL = "https://www.kimmarket.com/kurumsal/kim-insert.html"


def _html(url: str) -> str:
    b = fetch(url, "text/html,application/xhtml+xml")
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("iso-8859-9", "replace")


def scrape_kim(today: dt.date, ctx: dict) -> list[dict]:
    h = _html(KIM_URL)
    cards = re.findall(
        r'<a href="(insert-detay-[^"]+\.html)"[^>]*>\s*<img src="([^"]+)" alt="([^"]*)"', h)
    out, seen = [], set()
    for href, img, alt in cards:
        if href in seen:
            continue
        seen.add(href)
        detail_url = urllib.parse.urljoin(KIM_URL, href)
        title = clean(alt)
        # "1-4 Aralık I Ege" -> tarih "1-4 Aralık", bölge "Ege" ("I" ayraç olarak kullanılıyor)
        parts = [clean(p) for p in re.split(r"\s+[I|ı]\s+", title, maxsplit=1)]
        date_text = parts[0]
        region = parts[1] if len(parts) > 1 else ""
        vf, vt = parse_tr_dates(date_text, today)
        if vt and dt.date.fromisoformat(vt) < today:
            continue
        d = _html(detail_url)
        m = re.search(r'flip-book-container"[^>]*\ssrc="([^"]+\.pdf)"', d) or \
            re.search(r'["\']([^"\']+\.pdf)["\']', d)
        if not m:
            ctx["warnings"].append(f"Kim: {title} için PDF bulunamadı")
            continue
        pdf_url = urllib.parse.urljoin(detail_url, m.group(1))
        key = pdf_key(urllib.parse.urlparse(pdf_url).path)
        name = f"İnsört – {region}" if region else "İnsört"
        out.append(catalog(
            "kim", key, name, date_text,
            pdf_pages("kim", pdf_url, ctx, key=key),
            cover=urllib.parse.urljoin(KIM_URL, img),
            valid_from=vf, valid_to=vt,
            source=detail_url,
        ))
    if not out:
        raise RuntimeError("Kim Market: hiç insört bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "Kim Market"
scrape = scrape_kim
CATEGORY = "market"
