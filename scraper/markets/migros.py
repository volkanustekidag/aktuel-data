"""Migros — Migroskop Dijital.

https://migroskop.migros.com.tr/migroskop sunucuda hazırlanmış bir flipbook:
her sayfa <div class="page"> ve içinde Azure CDN'deki (migroskop-assets.migros.com.tr)
sayfa resimleri. Aynı flipbook içinde birden çok "dergi" var; her biri bir
data-page-name="kapak" sayfasıyla başlıyor. Şu an:
  * Seç-Al bölümü: ürün kareleri ve fiyatlar HTML ile çiziliyor (resim değil)
    -> resim olarak gösterilemez, ATLANIYOR.
  * Basılı Migroskop (912_KAPAK, 912_G_2 ...): tamamı tam sayfa resim -> alınıyor.
Tarih ve sayı numarası flipbook'ta yok; money.com.tr/migroskop-dijital
sayfasındaki "Güncel Migroskop Dijital" kutusundan alınıyor.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import sys
import urllib.parse

from common import *  # noqa: F401,F403
from common import catalog, clean, fetch_text, parse_tr_dates

MIGROS_FLIP_URL = "https://migroskop.migros.com.tr/migroskop"
MIGROS_MONEY_URL = "https://www.money.com.tr/migroskop-dijital"

# Bu sınıflardan biri olan sayfada fiyat/ürün bilgisi HTML'de, resimde değil
MIGROS_HTML_PARTS = ("product", "product-price", "product-detail", "price-content")


def migros_issue_info() -> tuple[str | None, str]:
    """money.com.tr'den (sayı, tarih metni): ('912', '3 - 21 Aralık 2026')."""
    h = fetch_text(MIGROS_MONEY_URL)
    m = re.search(r"Güncel Migroskop Dijital</span>\s*<br>\s*([^<]+)</h4>", h)
    date_text = clean(m.group(1)) if m else ""
    m = re.search(r"Sayı:\s*<b>(\d+)</b>", h)
    return (m.group(1) if m else None), date_text


def migros_url(u: str) -> str:
    # Klasör adlarında boşluk var: ".../IS GELISTIRME 2026.../Ad/..jpg"
    return urllib.parse.quote(clean(u), safe=":/?&=%")


def migros_sections(h: str) -> list[list[str]]:
    """Flipbook'u 'kapak' sayfalarından bölümlere ayırır; her bölüm sayfa HTML listesi."""
    i = h.find('id="sayfa"')
    if i < 0:
        raise RuntimeError("Migros: flipbook bulunamadı (sayfa yapısı değişmiş olabilir)")
    sections: list[list[str]] = []
    for p in re.split(r'<div class="page"', h[i:])[1:]:
        if 'data-page-name="kapak"' in p or not sections:
            sections.append([])
        sections[-1].append(p)
    return sections


def scrape_migros(today: dt.date, ctx: dict) -> list[dict]:
    try:
        issue, date_text = migros_issue_info()
    except Exception as e:  # tarih olmadan da katalog gösterilebilir
        issue, date_text = None, ""
        ctx.setdefault("warnings", []).append(f"Migros: tarih alınamadı ({e})")

    h = fetch_text(MIGROS_FLIP_URL)
    out = []
    for sec in migros_sections(h):
        # Resim dışı (HTML) içerik olan bölümü atla: fiyatlar resimde olmaz
        if any(re.search(rf'<div class="{c}"', p) for p in sec for c in MIGROS_HTML_PARTS):
            continue
        pages = []
        for p in sec:
            for u in re.findall(r'<img[^>]*?\s(?:data-src|src)="(https://migroskop-assets[^"]+)"', p):
                pages.append({"url": migros_url(u)})
        if len(pages) < 4:  # tek tük reklam sayfası, dergi değil
            continue
        folder = urllib.parse.unquote(pages[0]["url"]).split("/migrosdigitalinsert/")[-1].split("/")[0]
        m = re.match(r"(\d{3,4})", folder)
        sec_issue = m.group(1) if m else issue
        # money.com.tr ile flipbook farklı sayıdaysa tarih yanlış olur, yazma
        dtext = date_text if (not sec_issue or sec_issue == issue) else ""
        vf, vt = parse_tr_dates(dtext, today) if dtext else (None, None)
        if re.search(r"SEC.?AL", folder, re.I):
            name = "Migroskop · Seç-Al"
        else:
            name = "Migroskop"
        slug = re.sub(r"[^a-z0-9]+", "-", folder.lower()).strip("-")
        cid = f"{sec_issue}-{slug}" if sec_issue else hashlib.sha1(folder.encode()).hexdigest()[:12]
        out.append(catalog(
            "migros", cid, f"{name} {sec_issue}" if sec_issue else name, dtext, pages,
            valid_from=vf, valid_to=vt,
            source=MIGROS_FLIP_URL,
        ))
    if not out:
        raise RuntimeError("Migros: resim tabanlı Migroskop bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "Migros"
scrape = scrape_migros
