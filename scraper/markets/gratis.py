"""Gratis  —  https://www.gratis.com/gratis-katalog

Sayfa düz Next.js HTML (AWS ELB, CDN/WAF yok); "Ürün Kataloğu" bir FlipHTML5
iframe'i: https://online.fliphtml5.com/gratiscom/<kod>/

FlipHTML5'in javascript/config.js dosyasında sayfa listesi (fliphtml5_pages)
şifreli ("v010001..." biçimi). Çözücü, FlipHTML5'in kendi deString.js
dosyasına gömülü bir WebAssembly modülü (DeString fonksiyonu). Python'da
WASM çalıştıracak paket kullanmadığımız için modülü `node` ile çalıştırıyoruz:
yalnızca .wasm dosyası, kendi verdiğimiz 4 boş import ile örneklenir; FlipHTML5'in
JavaScript kodu çalıştırılmaz. (GitHub Actions ubuntu imajlarında node hazır.)

Sayfa resimleri files/large/<md5>.webp (~1556x2200), küçükleri files/thumb/.
online.fliphtml5.com S3/CloudFront; referer istemez.
"""

from __future__ import annotations

import base64
import calendar
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import tempfile

from common import AYLAR, catalog, clean, fetch_text, parse_tr_dates, tr_lower



def month_range(text: str, today: dt.date) -> tuple[str | None, str | None]:
    """'aralık insert' / 'Aralık Katalog 2026' -> ayın ilk ve son günü."""
    vf, vt = parse_tr_dates(re.sub(r"20\d\d", "", text), today)
    if vf and vt:
        return vf, vt
    t = tr_lower(text)
    month = next((n for name, n in AYLAR.items() if name in t), None)
    if not month:
        return None, None
    y = re.search(r"(20\d\d)", t)
    year = int(y.group(1)) if y else min(
        (today.year - 1, today.year, today.year + 1),
        key=lambda yy: abs((dt.date(yy, month, 15) - today).days),
    )
    last = calendar.monthrange(year, month)[1]
    return dt.date(year, month, 1).isoformat(), dt.date(year, month, last).isoformat()


GRATIS_URL = "https://www.gratis.com/gratis-katalog"
FLIP_DESTRING_JS = "https://static.fliphtml5.com/resourceFiles/html5_templates/js/deString.js"

# WASM'ı sandbox'ta çalıştıran küçük node betiği. stdin: {"wasm": yol, "items": [..]}
_NODE_DESTRING = r"""
const fs = require('fs');
const inp = JSON.parse(fs.readFileSync(0, 'utf8'));
const mod = new WebAssembly.Module(fs.readFileSync(inp.wasm));
let mem;
const td = new TextDecoder();
const cstr = p => { const u = new Uint8Array(mem.buffer); let e = p; while (u[e]) e++; return td.decode(u.subarray(p, e)); };
const inst = new WebAssembly.Instance(mod, {
  env: {
    emscripten_run_script: p => {},
    emscripten_memcpy_big: (d, s, n) => new Uint8Array(mem.buffer).copyWithin(d, s, s + n),
    emscripten_resize_heap: n => { mem.grow(Math.ceil((n - mem.buffer.byteLength) / 65536)); return 1; },
  },
  wasi_snapshot_preview1: {
    fd_write: (fd, iov, cnt, pn) => {
      const v = new DataView(mem.buffer); let t = 0;
      for (let i = 0; i < cnt; i++) t += v.getUint32(iov + 8 * i + 4, true);
      v.setUint32(pn, t, true); return 0;
    },
  },
});
mem = inst.exports.memory;
const E = inst.exports;
if (E.emscripten_stack_init) E.emscripten_stack_init();
E.__wasm_call_ctors();
const out = inp.items.map(s => {
  const b = Buffer.from(s + '\0', 'utf8');
  const p = E.malloc(b.length);
  new Uint8Array(mem.buffer).set(b, p);
  const r = cstr(E.DeString(p));
  E.free(p);
  return r;
});
process.stdout.write(JSON.stringify(out));
"""


def fliphtml5_destring(items: list[str], ctx: dict) -> list[str]:
    node = shutil.which("node")
    if not node:
        raise RuntimeError("FlipHTML5 çözücü için 'node' gerekli (PATH'te yok)")
    js = fetch_text(FLIP_DESTRING_JS)
    m = re.search(r"data:application/octet-stream;base64,([A-Za-z0-9+/=]+)", js)
    if not m:
        raise RuntimeError("FlipHTML5 deString.js içinde WASM bulunamadı (yapı değişmiş)")
    with tempfile.TemporaryDirectory() as tmp:
        wasm = os.path.join(tmp, "destring.wasm")
        script = os.path.join(tmp, "destring.js")
        with open(wasm, "wb") as f:
            f.write(base64.b64decode(m.group(1)))
        with open(script, "w") as f:
            f.write(_NODE_DESTRING)
        r = subprocess.run(
            [node, script], input=json.dumps({"wasm": wasm, "items": items}),
            capture_output=True, text=True, timeout=120, cwd=tmp,
        )
    if r.returncode != 0:
        raise RuntimeError(f"FlipHTML5 çözücü hata verdi: {r.stderr[-300:]}")
    return json.loads(r.stdout)


def _first_json(s: str):
    """Çözülen metnin sonunda imza/çöp olabiliyor; ilk JSON değerini al."""
    return json.JSONDecoder().raw_decode(s.strip())[0]


def fliphtml5_book(book_url: str, ctx: dict) -> dict:
    """online.fliphtml5.com/<hesap>/<kod>/ -> {pages:[{url, thumb}], cover, created, count}"""
    book_url = book_url.rstrip("/") + "/"
    cfg_js = fetch_text(book_url + "javascript/config.js").strip()
    cfg = json.loads(re.sub(r"^var\s+htmlConfig\s*=\s*", "", cfg_js).rstrip(";"))
    raw_pages = cfg.get("fliphtml5_pages")
    raw_book = cfg.get("bookConfig")
    enc = [x for x in (raw_pages, raw_book) if isinstance(x, str)]
    dec = iter(fliphtml5_destring(enc, ctx)) if enc else iter(())
    pages = _first_json(next(dec)) if isinstance(raw_pages, str) else raw_pages
    book = _first_json(next(dec)) if isinstance(raw_book, str) else (raw_book or {})

    large = (book.get("largePath") or "files/large/").strip("./")
    thumb = (book.get("thumbPath") or "files/thumb/").strip("./")
    out = []
    for p in pages or []:
        names = p.get("n") or p.get("l") or []
        name = names[0] if isinstance(names, list) and names else names
        if not name:
            continue
        name = re.sub(r"^\./", "", name)
        url = name if name.startswith("http") else (
            book_url + (name if "/" in name else f"{large}/{name}"))
        t = re.sub(r"^\./", "", p.get("t") or "")
        out.append({
            "url": url,
            "thumb": (book_url + (t if "/" in t else f"{thumb}/{t}")) if t else None,
        })
    created = book.get("CreatedTime")
    return {
        "pages": out,
        "cover": book_url + "files/shot.jpg",
        "created": dt.datetime.fromtimestamp(int(created), dt.timezone.utc).date().isoformat()
                   if created else None,
        "count": book.get("totalPageCount"),
    }


def scrape_gratis(today: dt.date, ctx: dict) -> list[dict]:
    h = fetch_text(GRATIS_URL)
    books = []
    for u in re.findall(r'https://online\.fliphtml5\.com/[\w-]+/[\w-]+/?', h):
        u = u.rstrip("/") + "/"
        if u not in books:
            books.append(u)
    out = []
    for book_url in books:
        b = fliphtml5_book(book_url, ctx)
        if not b["pages"]:
            continue
        # Başlık config.js'de değil, viewer sayfasının <title>'ında ("aralık insert")
        tm = re.search(r"<title>([^<]*)</title>", fetch_text(book_url))
        title = clean(tm.group(1)) if tm else ""
        vf, vt = month_range(title, today)
        if not vf and b["created"]:
            vf = b["created"]
        key = "-".join(book_url.rstrip("/").split("/")[-2:])
        date_text = title or "Ürün Kataloğu"
        if vf and vt and vf[:7] == vt[:7]:  # "aralık insert" -> "Aralık 2026"
            ay = next(k for k, v in AYLAR.items() if v == int(vf[5:7]))
            date_text = f"{ay.capitalize()} {vf[:4]}"
        out.append(catalog(
            "gratis", key, "Gratis Ürün Kataloğu", date_text, b["pages"],
            kind="katalog", cover=b["cover"], valid_from=vf, valid_to=vt, source=book_url,
        ))
    if not out:
        raise RuntimeError("Gratis: katalog bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "Gratis"
scrape = scrape_gratis
CATEGORY = "kozmetik"
