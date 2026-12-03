"""BAUHAUS Türkiye  —  https://www.bauhaus.com.tr/dergilerimiz

"Dergilerimiz" sayfası (Cloudflare arkasında, Türkiye'den challenge yok) güncel
BAUHAUS dergisini (indirim broşürü) listeler: insert.bauhaus.com.tr/<yıl>/dergi<yıl><no>/
Bu adres bir iPaper flipbook'u. Viewer HTML'inde `window.staticSettings` JSON'u
var: sayfa listesi, sayfa metinleri (pageTexts; ilk sayfada "28.11.2026-01.01.2027"
geçerlilik tarihi) ve `aws` = {url, policy}. Sayfa resimleri
  <aws.url>Pages/<n>/Zoom.jpg?<policy>   (1143x1617)
cdn.ipaper.io'da; ancak policy imzalı bir token ve ~24 saatte süresi doluyor.
Bu yüzden resimleri indirip WebP olarak kendi sitemizden sunuyoruz
(img/bauhaus/<key>/, önbellekli; PDF marketleriyle aynı düzen).

Dergilerimiz sayfası açılmazsa (ör. ABD IP'sinden Cloudflare engeli) önceki
çalıştırmadaki dergi adresi ve bir sonraki sayı numarası denenir
(insert.bauhaus.com.tr Cloudflare arkasında değil; eski sayılar 404 veriyor).
"""

from __future__ import annotations


import datetime as dt
import io
import json
import os
import re
import shutil
import urllib.error

from common import catalog, clean, fetch, fetch_text, pdf_key

BAUHAUS_URL = "https://www.bauhaus.com.tr/dergilerimiz"
INSERT_RE = re.compile(r"https://insert\.bauhaus\.com\.tr/(20\d\d)/dergi(20\d\d)(\d+)/?")
IMG_WIDTH = 1143  # iPaper "Zoom" boyutu


def _settings(h: str) -> dict:
    m = re.search(r"window\.staticSettings\s*=\s*(\{.*)", h, re.S)
    if not m:
        raise RuntimeError("BAUHAUS: iPaper staticSettings bulunamadı (yapı değişmiş olabilir)")
    return json.JSONDecoder().raw_decode(m.group(1))[0]


def _dates(text: str) -> tuple[str | None, str | None, str]:
    """'28.11.2026-01.01.2027' -> ('2026-11-28', '2027-01-01', '28.11.2026 - 01.01.2027')"""
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(20\d\d)\s*[-–]\s*(\d{1,2})\.(\d{1,2})\.(20\d\d)", text)
    if not m:
        return None, None, ""
    d = [int(x) for x in m.groups()]
    try:
        a, b = dt.date(d[2], d[1], d[0]), dt.date(d[5], d[4], d[3])
    except ValueError:
        return None, None, ""
    return a.isoformat(), b.isoformat(), f"{a:%d.%m.%Y} - {b:%d.%m.%Y}"


def _rehost(key: str, urls: list[str], ctx: dict) -> list[dict]:
    """İmzalı (süresi dolan) iPaper resimlerini indirip WebP'ye çevirir;
    cache/bauhaus/<key>/ önbelleği, out/img/bauhaus/<key>/ kopyası."""
    from PIL import Image

    rel_dir = f"img/bauhaus/{key}"
    abs_dir = os.path.join(ctx["out"], rel_dir)
    cache_dir = os.path.join(ctx["cache"], "bauhaus", key)
    names = [f"{i:02d}.webp" for i in range(1, len(urls) + 1)]
    if not (os.path.isdir(cache_dir) and all(os.path.exists(os.path.join(cache_dir, n)) for n in names)):
        tmp_dir = cache_dir + ".tmp"
        shutil.rmtree(tmp_dir, ignore_errors=True)
        os.makedirs(tmp_dir)
        for n, u in zip(names, urls):
            img = Image.open(io.BytesIO(fetch(u, "image/*"))).convert("RGB")
            img.save(os.path.join(tmp_dir, n), "WEBP", quality=80, method=4)
        shutil.rmtree(cache_dir, ignore_errors=True)
        os.replace(tmp_dir, cache_dir)  # yarım kalan indirme önbelleğe girmesin

    os.makedirs(abs_dir, exist_ok=True)
    for n in names:
        dst = os.path.join(abs_dir, n)
        if not os.path.exists(dst):
            shutil.copyfile(os.path.join(cache_dir, n), dst)
    base = ctx["base_url"].rstrip("/") + "/" if ctx["base_url"] else ""
    return [{"url": f"{base}{rel_dir}/{n}"} for n in names]


def _magazine_links(ctx: dict) -> list[tuple[str, str]]:
    """[(dergi adresi, başlık)]"""
    try:
        h = fetch_text(BAUHAUS_URL)
    except Exception as e:
        ctx["warnings"].append(f"BAUHAUS dergi sayfası açılamadı ({e}); bilinen/sonraki sayı denendi")
        return _guess_links(ctx)
    links = []
    for block in re.split(r'class="\s*magazines-image-container', h)[1:]:
        u = INSERT_RE.search(block)
        if not u:
            continue
        t = re.search(r'class="magazine-title">(.*?)</div>', block, re.S)
        url = u.group(0).rstrip("/") + "/"
        if url not in [x for x, _ in links]:
            links.append((url, clean(t.group(1)) if t else ""))
    if not links:  # düzen değiştiyse en azından adresleri topla
        for m in INSERT_RE.finditer(h):
            url = m.group(0).rstrip("/") + "/"
            if url not in [x for x, _ in links]:
                links.append((url, ""))
    return links or _guess_links(ctx)


def _guess_links(ctx: dict) -> list[tuple[str, str]]:
    known = [c.get("source") for c in ctx.get("prev", []) if c.get("market") == "bauhaus"]
    cands = []
    for src in known:
        m = INSERT_RE.match(src or "")
        if not m:
            continue
        year, no = int(m.group(2)), int(m.group(3))
        nxt = [f"https://insert.bauhaus.com.tr/{year}/dergi{year}{no + 1:02d}/",
               f"https://insert.bauhaus.com.tr/{year + 1}/dergi{year + 1}01/"]
        for u in nxt + [m.group(0).rstrip("/") + "/"]:
            if u not in cands:
                cands.append(u)
    found = []
    for u in cands:
        try:
            fetch(u, "text/html")
        except urllib.error.HTTPError:
            continue
        found.append((u, ""))
        break  # sıralama: önce yeni sayılar
    return found


def scrape_bauhaus(today: dt.date, ctx: dict) -> list[dict]:
    out = []
    for url, title in _magazine_links(ctx):
        h = fetch_text(url)
        s = _settings(h)
        aws = s.get("aws") or {}
        pages_no = s.get("pages") or []
        if not aws.get("url") or not pages_no:
            continue
        policy = aws.get("policy") or ""
        urls = [f"{aws['url']}Pages/{n}/Zoom.jpg" + (f"?{policy}" if policy else "") for n in pages_no]
        texts = " ".join((s.get("pageTexts") or [])[:2])
        vf, vt, date_text = _dates(texts)
        if vt and vt < today.isoformat():
            continue
        key = f"p{s.get('paperId') or pdf_key(aws['url'])}"
        name = title or clean(s.get("pageTitle") or "") or "BAUHAUS Dergi"
        name = re.sub(r"^Dergi(20\d\d)(\d+)$", r"BAUHAUS \1-\2 Dergi", name)
        out.append(catalog(
            "bauhaus", key, name, date_text, _rehost(key, urls, ctx),
            valid_from=vf, valid_to=vt, source=url,
        ))
    if not out:
        raise RuntimeError("BAUHAUS: güncel dergi bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "Bauhaus"
scrape = scrape_bauhaus
CATEGORY = "ev"
