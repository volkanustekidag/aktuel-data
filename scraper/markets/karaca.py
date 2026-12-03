"""Karaca  —  https://www.karaca.com/katalog

"Kataloglarımız" sayfası düz HTML (Cloudflare + CloudFront arkasında, Türkiye'den
challenge yok). Her kutu cdn.karaca.com'daki bir PDF'e gidiyor; kapak resmi de
aynı yerde. Liste yeniden eskiye sıralı ama eski kampanya katalogları
(Anneler Günü vb.) da sayfada kalıyor. Tarih HTML'de yok; PDF'in
Last-Modified başlığını (HEAD) yükleme tarihi sayıp son KARACA_MAX_AGE günde
yüklenenleri alıyoruz. PDF'ler 5-45 MB; sayfalar WebP'ye çevrilip önbelleklenir.
"""

from __future__ import annotations


import datetime as dt
import email.utils
import re
import urllib.request

from common import TIMEOUT, UA, catalog, clean, fetch_text, pdf_key, pdf_pages

KARACA_URL = "https://www.karaca.com/katalog"
KARACA_MAX_AGE = 120   # gün: bundan eski yüklenen PDF'ler artık güncel sayılmaz
KARACA_MAX = 4         # en fazla bu kadar katalog


def _last_modified(url: str) -> dt.date | None:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            lm = r.headers.get("Last-Modified")
    except Exception:
        return None
    if not lm:
        return None
    try:
        return email.utils.parsedate_to_datetime(lm).date()
    except (TypeError, ValueError):
        return None


AYLAR_ADI = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
             "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def _date_text(name: str, lm: dt.date | None) -> str:
    """'Karaca Sofra Sonbahar-Kış 2026-2027' -> 'Sonbahar-Kış 2026-2027';
    sezon yazmıyorsa yükleme ayı: 'Eylül 2026'."""
    m = re.search(r"((?:İlkbahar|Sonbahar|Yaz|Kış)[\w/\- ]*?20\d\d(?:\s*-\s*20\d\d)?)", name)
    if m:
        return m.group(1).strip()
    return f"{AYLAR_ADI[lm.month - 1]} {lm.year}" if lm else ""


def scrape_karaca(today: dt.date, ctx: dict) -> list[dict]:
    h = fetch_text(KARACA_URL)
    items = re.findall(
        r'<a href="(https://cdn\.karaca\.com/[^"]+\.pdf)"[^>]*class="brandWrap"[^>]*>(.*?)</a>',
        h, re.S,
    )
    if not items:
        raise RuntimeError("Karaca: katalog listesi bulunamadı (sayfa yapısı değişmiş olabilir)")

    entries = []
    for pdf_url, body in items:
        name_m = re.search(r'class="brandName">(.*?)</span>', body, re.S)
        img_m = re.search(r'<img src="([^"]+)"', body)
        name = clean(re.sub(r"<[^>]+>", " ", name_m.group(1))) if name_m else "Karaca Kataloğu"
        entries.append((pdf_url, name, img_m.group(1) if img_m else None))

    out = []
    for i, (pdf_url, name, cover) in enumerate(entries):
        if len(out) >= KARACA_MAX:
            break
        lm = _last_modified(pdf_url)
        if lm and (today - lm).days > KARACA_MAX_AGE:
            continue
        if not lm and i >= 2:  # tarihi bilinmeyenlerden yalnızca listenin başındakiler
            continue
        key = pdf_key(pdf_url + (lm.isoformat() if lm else ""))  # aynı adla yeni yükleme -> yeni anahtar
        out.append(catalog(
            "karaca", key, name, _date_text(name, lm),
            pdf_pages("karaca", pdf_url, ctx, key=key),
            kind="katalog", cover=cover,
            valid_from=lm.isoformat() if lm else None, valid_to=None,
            source=pdf_url,
        ))
    if not out:  # hepsi eskiyse en üstteki (en yeni) kataloğu göster
        pdf_url, name, cover = entries[0]
        key = pdf_key(pdf_url)
        out.append(catalog(
            "karaca", key, name, _date_text(name, None), pdf_pages("karaca", pdf_url, ctx, key=key),
            kind="katalog", cover=cover, source=pdf_url,
        ))
    return out


NAME = "Karaca"
scrape = scrape_karaca
CATEGORY = "ev"
