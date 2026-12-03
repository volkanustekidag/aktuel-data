"""Flormar  —  https://www.flormar.com.tr/kampanyalar/

Flormar broşür/katalog yayınlamıyor. Kampanyalar sayfasındaki kampanya
kartlarını (afiş + başlık + koşul metni) tek bir "Kampanyalar" kataloğu
olarak veriyoruz (kind="kampanya").

Sayfa Akinon (Next.js SSR) + Cloudflare; Türkiye'den düz istekle 200.
Her kart: <a href=link><picture><source srcset=DİKEY media=portrait>
<img src=YATAY></picture>... <h2>başlık</h2><div>koşullar</div></a>
Koşul metninde tarih "01.12.2026 10:00 - 09.12.2026 10:00" biçiminde.
Resimler afb801-flormar.akinoncloudcdn.com (Cloudflare CDN, referer istemez).
"""

from __future__ import annotations

import sys


import datetime as dt
import hashlib
import re

from common import AYLAR, catalog, clean, fetch_text, tr_lower

FLORMAR_URL = "https://www.flormar.com.tr/kampanyalar/"
FLORMAR_BASE = "https://www.flormar.com.tr"
# Süresiz üyelik/sadakat tanıtımları (indirim kampanyası değil)
FLORMAR_SKIP = ("flormar-extra", "/account/", "/users/")
_AY_RE = "|".join(AYLAR)


def flormar_dates(text: str, today: dt.date) -> tuple[str | None, str | None]:
    t = tr_lower(clean(text))
    m = re.search(r"(\d{1,2})[./](\d{1,2})[./](20\d\d)[^0-9]{0,20}?(?:\d{1,2}:\d{2})?\s*"
                  r"[-–—]\s*(\d{1,2})[./](\d{1,2})[./](20\d\d)", t)
    if m:
        d1, m1, y1, d2, m2, y2 = map(int, m.groups())
        try:
            return dt.date(y1, m1, d1).isoformat(), dt.date(y2, m2, d2).isoformat()
        except ValueError:
            pass
    m = re.search(r"(\d{1,2})\s*(%s)?\s*(20\d\d)?\s*[-–—]\s*(\d{1,2})\s*(%s)\s*(20\d\d)?"
                  % (_AY_RE, _AY_RE), t)
    if m:
        d1, mo1, y1, d2, mo2, y2 = m.groups()
        mon2 = AYLAR[mo2]
        mon1 = AYLAR[mo1] if mo1 else mon2
        year2 = int(y2) if y2 else min(
            (today.year - 1, today.year, today.year + 1),
            key=lambda y: abs((dt.date(y, mon2, 15) - today).days))
        try:
            end = dt.date(year2, mon2, int(d2))
            start = dt.date(int(y1) if y1 else year2, mon1, int(d1))
        except ValueError:
            return None, None
        if start > end and not y1:
            start = start.replace(year=start.year - 1)
        return start.isoformat(), end.isoformat()
    m = re.search(r"son\s*gün\s*(\d{1,2})\s*(%s)|(\d{1,2})\s*(%s)\s*(?:20\d\d\s*)?(?:tarihine kadar|son gün)"
                  % (_AY_RE, _AY_RE), t)
    if m:
        d, mo = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        mon = AYLAR[mo]
        year = min((today.year - 1, today.year, today.year + 1),
                   key=lambda y: abs((dt.date(y, mon, 15) - today).days))
        try:
            return None, dt.date(year, mon, int(d)).isoformat()
        except ValueError:
            pass
    return None, None


def scrape_flormar(today: dt.date, ctx: dict) -> list[dict]:
    h = fetch_text(FLORMAR_URL)
    # Sadece kampanya listesi bölümü (header/footer menülerindeki linkler hariç)
    start = h.find(">Kampanyalar<")
    body = h[start:] if start >= 0 else h
    end = body.find("<footer")
    body = body[:end] if end > 0 else body
    pages, seen = [], set()
    for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>\s*<pz-image-placeholder(.*?)</a>', body, re.S):
        link, card = m.group(1), m.group(2)
        if any(s in link for s in FLORMAR_SKIP):
            continue
        portrait = re.search(r'<source[^>]+srcset="([^"\s]+)[^"]*"[^>]*portrait', card)
        img = re.search(r'<img[^>]+src="([^"]+)"', card)
        if not (img or portrait):
            continue
        url_wide = img.group(1) if img else None
        url_tall = portrait.group(1) if portrait else None
        key = url_tall or url_wide
        if key in seen:
            continue
        seen.add(key)
        title_m = re.search(r"<h2[^>]*>(.*?)</h2>", card, re.S)
        title = clean(re.sub(r"<[^>]+>", " ", title_m.group(1))) if title_m else ""
        if not title:
            continue  # kampanya kartı değil (uygulama/ETBİS rozetleri vb.)
        desc_m = re.search(r"</h2>\s*<div[^>]*>(.*?)</div>", card, re.S)
        desc = clean(re.sub(r"<[^>]+>", " ", desc_m.group(1))) if desc_m else ""
        vf, vt = flormar_dates(desc, today)
        if vt and vt < today.isoformat():
            continue  # süresi geçmiş
        if vf and vf > today.isoformat():
            pass  # yakında başlayacak; yine de göster
        date_txt = None
        if vf and vt:
            date_txt = f"{dt.date.fromisoformat(vf):%d.%m.%Y} - {dt.date.fromisoformat(vt):%d.%m.%Y}"
        elif vt:
            date_txt = f"Son gün {dt.date.fromisoformat(vt):%d.%m.%Y}"
        pages.append({
            "url": url_tall or url_wide,
            "wide": url_wide,
            "title": title,
            "text": desc or None,
            "dateText": date_txt,
            "validFrom": vf,
            "validTo": vt,
            "link": link if link.startswith("http") else FLORMAR_BASE + link,
        })
    if not pages:
        raise RuntimeError("Flormar: kampanya kartı bulunamadı (sayfa yapısı değişmiş olabilir)")

    cid = hashlib.sha1("|".join(p["url"] for p in pages).encode()).hexdigest()[:12]
    starts = sorted(p["validFrom"] for p in pages if p["validFrom"])
    ends = sorted(p["validTo"] for p in pages if p["validTo"])
    return [catalog(
        "flormar", cid, "Flormar Kampanyalar", "Güncel kampanyalar", pages,
        kind="kampanya", valid_from=starts[0] if starts else None,
        valid_to=ends[-1] if ends else None, source=FLORMAR_URL,
    )]


NAME = "Flormar"
scrape = scrape_flormar
CATEGORY = "kozmetik"
