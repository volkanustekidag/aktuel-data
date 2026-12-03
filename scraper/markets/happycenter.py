"""Happy Center indirim bülteni.

Kaynak: https://www.happycenter.com.tr/kurumsal/indirim-bulteni/  (IIS, Cloudflare yok)
Sayfa düz HTML; Swiper içinde sabit adlı JPEG'ler:
crm.happycenter.tr/admin/images/uploads/happy.jpg, happy2.jpg ... happy5.jpg
Her hafta aynı adların üzerine yazılıyor ve sayfada tarih YOK (tarih yalnızca
resmin içinde: "02-08 Aralık 2026", Çarşamba başlayıp Salı biten haftalık bülten).

Bu yüzden:
  * Her resim için HEAD ile Last-Modified/ETag alınıyor; resim adresine
    ?v=<etag> ekleniyor ki uygulama eski haftanın resmini önbellekten göstermesin
    (IIS sorgu dizesini yok sayıyor, aynı dosyayı veriyor).
  * Geçerlilik, yükleme tarihine en yakın Çarşamba'dan başlayan 7 gün olarak
    TAHMİN ediliyor (1 Aralık Salı yüklendi -> 2-8 Aralık).
"""

from __future__ import annotations

import datetime as dt
import email.utils
import re
import urllib.request

from common import *  # noqa: F401,F403
from common import AYLAR, TIMEOUT, UA, catalog, fetch_text

HAPPY_URL = "https://www.happycenter.com.tr/kurumsal/indirim-bulteni/"
HAPPY_START_WEEKDAY = 2  # Çarşamba
AY_ADLARI = {v: k.title() for k, v in AYLAR.items()}
TR = dt.timezone(dt.timedelta(hours=3))


def head(url: str) -> dict:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return {k.lower(): v for k, v in r.headers.items()}


def happy_week(uploaded: dt.date) -> tuple[dt.date, dt.date]:
    """Yükleme gününe en yakın Çarşamba (-3..+3 gün) ile başlayan hafta."""
    diff = (HAPPY_START_WEEKDAY - uploaded.weekday()) % 7
    if diff > 3:
        diff -= 7
    start = uploaded + dt.timedelta(days=diff)
    return start, start + dt.timedelta(days=6)


def tr_range(start: dt.date, end: dt.date) -> str:
    if start.month == end.month:
        return f"{start.day:02d}-{end.day:02d} {AY_ADLARI[end.month]} {end.year}"
    return f"{start.day:02d} {AY_ADLARI[start.month]} - {end.day:02d} {AY_ADLARI[end.month]} {end.year}"


def scrape_happycenter(today: dt.date, ctx: dict) -> list[dict]:
    h = fetch_text(HAPPY_URL)
    urls = []
    for u in re.findall(r'swiper-zoom-container">\s*<img src="([^"]+)"', h):
        if u not in urls:
            urls.append(u)
    if not urls:
        raise RuntimeError("Happy Center: bültende resim bulunamadı (sayfa yapısı değişmiş olabilir)")

    pages, uploaded = [], []
    for u in urls:
        hdr = head(u)
        etag = (hdr.get("etag") or "").strip('"')
        lm = hdr.get("last-modified")
        if lm:
            uploaded.append(email.utils.parsedate_to_datetime(lm).astimezone(TR).date())
        pages.append({"url": f"{u}?v={etag}" if etag else u})

    if uploaded:
        # Yüklemeler aynı gün yapılıyor; en yenisi esas
        start, end = happy_week(max(uploaded))
        date_txt = tr_range(start, end)
        vf, vt = start.isoformat(), end.isoformat()
        if end < today:
            ctx["warnings"].append(f"Happy Center bülteni güncellenmemiş görünüyor (tahmini bitiş {vt})")
    else:
        start, date_txt, vf, vt = today, "", None, None

    return [catalog(
        "happycenter", start.strftime("%Y%m%d"), "İndirim Bülteni", date_txt, pages,
        valid_from=vf, valid_to=vt,
        source=HAPPY_URL,
    )]


NAME = "Happy Center"
scrape = scrape_happycenter
