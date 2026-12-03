"""Bizim Toptan aktüel broşürleri.

Kaynak: https://www.bizimtoptan.com.tr/pages/katalog  (Cloudflare arkasında)
Sayfadaki "Haftalık İnsert / Bizim Gross Haftalık / HORECA" kutuları
bizimtoptan.aflip.in üzerindeki Heyzine flipbook'larına gidiyor. Flipbook
sayfasında `heyzine.load('<PDF adresi>', ...)` ile düz bir PDF yükleniyor
(cdnm.heyzine.com, CloudFront, referer istemiyor). PDF'leri ŞOK'taki gibi
WebP'ye çeviriyoruz. Tarih HTML'de yok; PDF metninden okunuyor
("2-8 ARALIK 2026 TARİHLERİ ARASINDA").

aflip.in ve heyzine Cloudflare arkasında değil. Katalog sayfası engellenirse
(ör. GitHub'ın ABD sunucularından) bilinen flipbook adresleri kullanılıyor.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil

from common import *  # noqa: F401,F403
from common import AYLAR, catalog, clean, fetch, fetch_text, parse_tr_dates, render_pdf, tr_lower

BIZIM_URL = "https://www.bizimtoptan.com.tr/pages/katalog"
# Katalog sayfası açılmazsa kullanılacak, uzun süredir aynı kalan flipbook adresleri
BIZIM_FALLBACK = [
    "https://bizimtoptan.aflip.in/hemenalkacirma.html",
    "https://bizimtoptan.aflip.in/bizim_gross_haftalik.html",
    "https://bizimtoptan.aflip.in/horeca_katalog.html",
]


def pdf_pages_cached(market: str, key: str, pdf_url: str, ctx: dict) -> tuple[list[dict], str]:
    """PDF'yi bir kez WebP'ye çevirip önbellekte tutar (ŞOK mantığı) ve
    ctx['out']/img/<market>/<key>/ altına kopyalar.
    Döner: (sayfalar, ilk sayfaların metni — tarih bulmak için)."""
    rel_dir = f"img/{market}/{key}"
    abs_dir = os.path.join(ctx["out"], rel_dir)
    cache_dir = os.path.join(ctx["cache"], market, key)
    meta_path = os.path.join(cache_dir, "meta.json")
    if os.path.exists(meta_path):
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
    else:
        import fitz  # PyMuPDF

        pdf = fetch(pdf_url, "application/pdf")
        tmp_dir = cache_dir + ".tmp"
        shutil.rmtree(tmp_dir, ignore_errors=True)
        names = render_pdf(pdf, tmp_dir)
        with fitz.open(stream=pdf, filetype="pdf") as doc:
            text = " ".join(doc[i].get_text() for i in range(min(3, doc.page_count)))
        meta = {"names": names, "text": clean(text)[:5000]}
        with open(os.path.join(tmp_dir, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)
        shutil.rmtree(cache_dir, ignore_errors=True)
        os.replace(tmp_dir, cache_dir)  # yarım kalan çeviri önbelleğe girmesin

    os.makedirs(abs_dir, exist_ok=True)
    for sd, hd in meta["names"]:
        for n in (sd, hd):
            dst = os.path.join(abs_dir, n)
            if not os.path.exists(dst):
                shutil.copyfile(os.path.join(cache_dir, n), dst)

    base = ctx["base_url"].rstrip("/") + "/" if ctx["base_url"] else ""
    pages = [{"url": f"{base}{rel_dir}/{sd}", "hd": f"{base}{rel_dir}/{hd}"} for sd, hd in meta["names"]]
    return pages, meta["text"]


AY_RE = "|".join(AYLAR)
DATE_RANGE_RE = re.compile(
    rf"\d{{1,2}}\s*(?:{AY_RE})?\s*[-–]\s*\d{{1,2}}\s*(?:{AY_RE})(?:\s*20\d\d)?"
)


def date_from_text(text: str) -> str:
    """PDF metnindeki ilk '2-8 Aralık 2026' / '28 Kasım - 4 Aralık' ifadesi."""
    m = DATE_RANGE_RE.search(tr_lower(text))
    if not m:
        return ""
    return re.sub(r"\s+", " ", m.group(0)).title()


def parse_dates(text: str, today: dt.date) -> tuple[str | None, str | None]:
    """parse_tr_dates, yıl yazılıyken yılın içinde geçen günleri atlıyor
    ('2-8 Aralık 2026' -> 2 düşüyor). Yılı çıkarıp çağırıyoruz; en yakın yıl seçiliyor."""
    return parse_tr_dates(re.sub(r"\b20\d\d\b", " ", text), today)


def bizim_flipbook_links() -> tuple[list[str], str | None]:
    try:
        h = fetch_text(BIZIM_URL)
    except Exception as e:  # Cloudflare 403/503 vb.
        return BIZIM_FALLBACK, f"Bizim Toptan katalog sayfası açılamadı ({e}), bilinen flipbook adresleri kullanıldı"
    links = []
    for u in re.findall(r'href="?(https://(?:bizimtoptan\.aflip\.in|heyzine\.com/flip-book)/[^"\s>]+\.html)', h):
        if u not in links:
            links.append(u)
    if not links:
        return BIZIM_FALLBACK, "Bizim Toptan katalog sayfasında flipbook bulunamadı, bilinen adresler kullanıldı"
    return links, None


def scrape_bizim(today: dt.date, ctx: dict) -> list[dict]:
    links, warn = bizim_flipbook_links()
    if warn:
        ctx["warnings"].append(warn)
    out, seen = [], set()
    for link in links:
        h = fetch_text(link)
        pdf_m = re.search(r"heyzine\.load\('([^']+\.pdf)'", h) or \
            re.search(r'id="btnDownPdf"\s+href="([^"]+\.pdf)"', h)
        if not pdf_m:
            continue
        pdf_url = pdf_m.group(1)
        if pdf_url in seen:  # aynı flipbook'a iki farklı adresten gidilebiliyor
            continue
        seen.add(pdf_url)
        cfg_m = re.search(r"var flipbookcfg=(\{.*?\});\s*\n", h, re.S)
        cfg = json.loads(cfg_m.group(1)) if cfg_m else {}
        title = clean((cfg.get("design") or {}).get("title")) or clean(
            (re.search(r"<title>([^<]*)", h) or [None, ""])[1])
        name = title or "Bizim Toptan"

        # PDF adı "<sha1>-<sürüm>.pdf"; yeni yükleme yeni ad demek
        key = hashlib.sha1(pdf_url.encode()).hexdigest()[:12]
        pages, text = pdf_pages_cached("bizim", key, pdf_url, ctx)
        date_txt = date_from_text(text)
        vf, vt = parse_dates(date_txt, today) if date_txt else (None, None)
        if vt and vt < today.isoformat():
            continue  # süresi geçmiş broşür hâlâ sitede duruyorsa
        thumb = cfg.get("thumbnail")
        out.append(catalog(
            "bizim", key, name, date_txt, pages,
            cover=f"https://cdnm.heyzine.com/files/uploaded/{thumb}" if thumb else None,
            valid_from=vf, valid_to=vt,
            source=link,
        ))
    if not out:
        raise RuntimeError("Bizim Toptan: hiç broşür bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "Bizim Toptan"
scrape = scrape_bizim
CATEGORY = "toptan"
