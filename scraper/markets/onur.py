"""Onur Market aktüel broşürleri (insertler).

Kaynak: https://kurumsal.onurmarket.com/tr/kampanyalar/insertlerimiz
(www.onurmarket.com buraya 301 ile yönlendiriyor). Düz HTML, IIS, Cloudflare yok.
Yapı: ana sayfa -> ?region=<bölge> -> ?region=..&campaign=<kampanya>.
Kampanya sayfasında güncel insert "item a" bloğunda (PDF + kapak + tarih),
"Geçmiş İnsert" bölümü (old-series) atlanıyor. Çoğu kampanya boş.
PDF'ler (~4-5 MB) ŞOK'taki gibi WebP'ye çevriliyor.
Aynı broşür bölgeye göre ayrı PDF (fiyatlar farklı olabilir), o yüzden
her bölge ayrı katalog; ad "Çok Al Az Öde · İstanbul" biçiminde.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil

from common import *  # noqa: F401,F403
from common import AYLAR, catalog, clean, fetch, fetch_text, parse_tr_dates, render_pdf

ONUR_BASE = "https://kurumsal.onurmarket.com/"
ONUR_URL = f"{ONUR_BASE}tr/kampanyalar/insertlerimiz"


def pdf_pages_cached(market: str, key: str, pdf_url: str, ctx: dict) -> tuple[list[dict], dict]:
    """PDF'yi bir kez WebP'ye çevirip önbellekte tutar (ŞOK mantığı) ve
    ctx['out']/img/<market>/<key>/ altına kopyalar.
    Döner: (sayfalar, meta) — meta: {'text': ilk sayfaların metni, 'digest': içerik özeti}."""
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

    if "digest" not in meta:  # içerik özeti: aynı broşür farklı dosya adıyla gelebiliyor
        hsh = hashlib.sha1()
        for sd, _ in meta["names"]:
            with open(os.path.join(cache_dir, sd), "rb") as f:
                hsh.update(f.read())
        meta["digest"] = hsh.hexdigest()

    os.makedirs(abs_dir, exist_ok=True)
    for sd, hd in meta["names"]:
        for n in (sd, hd):
            dst = os.path.join(abs_dir, n)
            if not os.path.exists(dst):
                shutil.copyfile(os.path.join(cache_dir, n), dst)

    base = ctx["base_url"].rstrip("/") + "/" if ctx["base_url"] else ""
    pages = [{"url": f"{base}{rel_dir}/{sd}", "hd": f"{base}{rel_dir}/{hd}"} for sd, hd in meta["names"]]
    return pages, meta


def parse_dates(text: str, today: dt.date) -> tuple[str | None, str | None]:
    """parse_tr_dates, yıl yazılıyken yılın içinde geçen günleri atlıyor
    ('1-14 Aralık 2026' iyi ama '2-8 Aralık 2026' -> 2 düşüyor). Yılı çıkarıp çağırıyoruz."""
    return parse_tr_dates(re.sub(r"\b20\d\d\b", " ", text), today)


def onur_name(title: str, region: str) -> str:
    # "Çok Al Az Öde 1 - 14 Aralık" -> "Çok Al Az Öde"; "Gurme 1 - 14 Aralık" -> "Gurme"
    t = re.sub(
        r"\s*\d{1,2}(\s*(" + "|".join(AYLAR) + r"))?\s*[-–]\s*\d{1,2}\s*(" + "|".join(AYLAR) + r")?\s*(20\d\d)?\s*$",
        "", title, flags=re.I,
    ).strip() or title
    return t if t.casefold() == region.casefold() else f"{t} · {region}"


def scrape_onur(today: dt.date, ctx: dict) -> list[dict]:
    main = fetch_text(ONUR_URL)
    regions = list(dict.fromkeys(re.findall(r"insertlerimiz\?region=([a-z0-9-]+)\"", main)))
    if not regions:
        raise RuntimeError("Onur: bölge listesi bulunamadı (sayfa yapısı değişmiş olabilir)")

    campaigns = []  # (region, campaign)
    for r in regions:
        h = fetch_text(f"{ONUR_URL}?region={r}")
        for c in re.findall(rf"region={re.escape(r)}&(?:amp;)?campaign=([a-z0-9-]+)", h):
            if (r, c) not in campaigns:
                campaigns.append((r, c))

    out, seen, by_digest = [], set(), {}
    for r, c in campaigns:
        source = f"{ONUR_URL}?region={r}&campaign={c}"
        h = fetch_text(source)
        h = h.split('class="old-series"', 1)[0]  # geçmiş insertler
        for item in re.findall(r'<div class="item a">(.*?)<div class="buttons">', h, re.S):
            pdf_m = re.search(r'href="(download/[^"]+\.pdf)"', item, re.I)
            if not pdf_m or pdf_m.group(1) in seen:
                continue
            pdf_path = pdf_m.group(1)
            seen.add(pdf_path)
            txt = {k: clean(re.sub(r"<[^>]+>", " ", v))
                   for k, v in re.findall(r'<span class="txt ([a-d])">(.*?)</span>', item, re.S)}
            region = txt.get("b") or r.title()
            date_txt = txt.get("c", "")
            title = txt.get("d") or "İnsert"
            vf, vt = parse_dates(date_txt, today)
            if vt and vt < today.isoformat():
                continue
            img_m = re.search(r'src="(pics/inserts/[^"]+)"', item)
            num = re.match(r"download/(\d+)_", pdf_path)
            key = num.group(1) if num else hashlib.sha1(pdf_path.encode()).hexdigest()[:12]
            pdf_url = ONUR_BASE + pdf_path
            pages, meta = pdf_pages_cached("onur", key, pdf_url, ctx)
            twin = by_digest.get(meta["digest"])
            if twin:  # İstanbul ve Trakya çoğu zaman birebir aynı PDF'yi alıyor
                twin["regions"].append(region)
                twin["cat"]["name"] = onur_name(title, ", ".join(twin["regions"]))
                continue
            out.append(catalog(
                "onur", key, onur_name(title, region), date_txt, pages,
                cover=ONUR_BASE + img_m.group(1) if img_m else None,
                valid_from=vf, valid_to=vt,
                source=pdf_url,
            ))
            by_digest[meta["digest"]] = {"cat": out[-1], "regions": [region]}
    if not out:
        raise RuntimeError("Onur: hiç güncel insert bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "Onur Market"
scrape = scrape_onur
