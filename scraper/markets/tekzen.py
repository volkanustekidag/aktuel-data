"""Tekzen  —  https://www.tekzen.com.tr/  (üst menüde "KATALOG")

Menüdeki KATALOG bağlantısı bir Ticimax "lookbook" sayfasına gidiyor
(ör. /lookbook/eylul-yeni-katalog). Adres (ve sayfa başlığı) eski kalabiliyor,
içerik ise güncelleniyor: Aralık 2026'da "Eylül" adresinde KASIM-ARALIK'26
kataloğu vardı. Sayfalar <ul id="ulLookBookTemplateData"> içindeki
static.ticimax.cloud/77628/uploads/slider/<n>-<id>.jpg resimleri (~1276x1790,
Cloudflare CDN, referer istemiyor). Yeni katalog yeni slider id'leri = yeni adresler.

Tarih HTML'de yazmıyor (yalnızca kapak resminde); ilk sayfanın Last-Modified
başlığını yayın tarihi olarak kullanıyoruz. Site ve CDN Cloudflare arkasında.
"""

from __future__ import annotations


import datetime as dt
import email.utils
import hashlib
import re
import urllib.request

from common import TIMEOUT, UA, catalog, clean, fetch_text

TEKZEN_BASE = "https://www.tekzen.com.tr"
# Ana sayfa açılmazsa denenecek, uzun süredir kullanılan lookbook adresi
TEKZEN_FALLBACK = f"{TEKZEN_BASE}/lookbook/eylul-yeni-katalog"

AYLAR_ADI = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
             "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def _last_modified(url: str) -> dt.date | None:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            lm = r.headers.get("Last-Modified")
        return email.utils.parsedate_to_datetime(lm).date() if lm else None
    except Exception:
        return None


def _lookbook_urls(ctx: dict) -> list[str]:
    try:
        h = fetch_text(TEKZEN_BASE + "/")
    except Exception as e:
        ctx["warnings"].append(f"Tekzen ana sayfası açılamadı ({e}), bilinen katalog adresi kullanıldı")
        return [TEKZEN_FALLBACK]
    urls = []
    for path in re.findall(r'href="(/lookbook/[^"#?]+)"', h):
        u = TEKZEN_BASE + re.sub(r"/+$", "", path)
        if u not in urls:
            urls.append(u)
    return urls or [TEKZEN_FALLBACK]


def scrape_tekzen(today: dt.date, ctx: dict) -> list[dict]:
    out = []
    for url in _lookbook_urls(ctx):
        h = fetch_text(url)
        i = h.find('id="ulLookBookTemplateData"')
        if i < 0:
            continue
        seg = h[i:h.find("</ul>", i)]
        imgs = []
        for src, alt in re.findall(r"<img[^>]*?src=['\"]([^'\"]+)['\"][^>]*?alt=['\"]([^'\"]*)['\"]", seg):
            src = src if src.startswith("http") else TEKZEN_BASE + src
            n = int(alt) if alt.strip().isdigit() else 10_000 + len(imgs)
            imgs.append((n, src))
        imgs = [u for _, u in sorted(imgs)]
        if not imgs:
            continue
        lm = _last_modified(imgs[0])
        title_m = re.search(r"<title>(.*?)</title>", h, re.S)
        title = clean(title_m.group(1)) if title_m else ""
        key = hashlib.sha1("|".join(imgs).encode()).hexdigest()[:12]
        date_text = f"{AYLAR_ADI[lm.month - 1]} {lm.year}" if lm else ""
        out.append(catalog(
            "tekzen", key, "Tekzen Kataloğu", date_text,
            [{"url": u} for u in imgs],
            kind="katalog",
            valid_from=lm.isoformat() if lm else None, valid_to=None,
            source=url,
        ))
        if title and not lm:
            out[-1]["dateText"] = title
    if not out:
        raise RuntimeError("Tekzen: katalog sayfası bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "Tekzen"
scrape = scrape_tekzen
CATEGORY = "ev"
