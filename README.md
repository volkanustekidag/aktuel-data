# Aktüel broşür verisi

BİM, A101 ve ŞOK broşürlerini saat başı çeker. Uygulamanın okuduğu `catalogs.json`'ı
GitHub Pages'te yayınlar. **Sunucu yok, maliyet 0, secret yok.**

- Veri: `https://volkanustekidag.github.io/aktuel-data/catalogs.json`
- Önizleme: `https://volkanustekidag.github.io/aktuel-data/`

```
GitHub Actions (saat başı)  ──►  scraper/scrape.py  ──►  GitHub Pages
                                                         ├── catalogs.json   (~25 KB)
                                                         ├── new.json        (yeni gelenler, bildirim için)
                                                         ├── img/sok/...     (ŞOK PDF → WebP)
                                                         └── index.html      (önizleme)
Uygulama  ──►  catalogs.json'ı okur. BİM/A101 resimleri marketlerin kendi sunucularından,
               ŞOK resimleri GitHub Pages'ten gelir.
```

> Cloudflare'in ücretsiz adresleri (`pages.dev`, `workers.dev`, `r2.dev`) Türkiye'de erişime
> kapalı olduğu için GitHub Pages kullanılıyor.

## Kaynaklar

| Market | Nereden | Not |
|---|---|---|
| BİM  | `bim.com.tr/Categories/680/afisler.aspx` (düz HTML) | Aktüel / İndirim / Eve Teslim afişleri, resimler `cdn1.bim.com.tr` |
| A101 | `rio.a101.com.tr/.../poster/list` + `poster/get/{id}` (JSON) | www sitesi Cloudflare ile kapalı, JSON servisi açık. 1024 ve 2048 px resim |
| ŞOK  | `kurumsal.sokmarket.com.tr/tr/firsatlar` (düz HTML → PDF) | PDF ~35 MB. Sayfalar 1400 px (~190 KB) + 2200 px HD (~650 KB) WebP'ye çevrilir |

**A101 notu:** "Aldın Aldın · Bu Hafta" detayı GitHub'ın ABD sunucularına 403 dönüyor.
A101 aynı broşürü bir hafta önce "Gelecek Hafta" olarak yayınladığı için, o sayfalar
önceki çalıştırmadan alınır. İlk çalıştırma için `seed/catalogs.json` (Türkiye'den üretildi) kullanılır.

## Uygulamada A101 yedeği

GitHub'dan çekilemeyen A101 afişleri `catalogs.json`'da `"stale": true` ile işaretlenir
(sayfaları ya önceki haftadan gelir ya da boştur). Her A101 kataloğunda `detailApi` adresi var.
Uygulama şunu yapmalı:

- `stale: true` olan ya da `pages` boş olan A101 kataloğunu açarken `detailApi`'yi
  **telefondan** çağır (Türkiye'den erişim açık), dönen JSON'daki `pages[].image`
  alanlarını kullan (`_1024x1024` → `_2048x2048` ile HD).
- İstek başarısız olursa elindeki sayfaları göster.

## Dayanıklılık

- Bir market hata verirse o marketin **önceki katalogları ve resimleri korunur**. Uygulama boş kalmaz.
- Hata olduğunda iş kırmızıya döner ve **GitHub e-posta ile haber verir**. Kısmi sorunlar
  `catalogs.json` içindeki `status` ve `warnings` alanlarında görünür.
- Yayın sadece veri değiştiğinde yapılır.
- ŞOK PDF'leri sadece yeni PDF geldiğinde çevrilir (Actions önbelleği).

## Yerelde çalıştırma

```bash
python3 -m venv .venv && .venv/bin/pip install -r scraper/requirements.txt
.venv/bin/python scraper/scrape.py --out public --base-url http://localhost:8000
cp web/index.html public/ && (cd public && python3 -m http.server 8000)
```

## catalogs.json yapısı

```jsonc
{
  "version": 1,
  "generatedAt": "2026-12-03T16:50:00+00:00",
  "markets": [{ "id": "bim", "name": "BİM" }, ...],
  "status": { "bim": { "ok": true, "count": 15 }, ... },
  "warnings": [],
  "catalogs": [{
    "id": "a101-FXd2cv08vphACPVJ",       // sabit, bildirim ve favori için kullanılabilir
    "market": "a101",
    "kind": "aktuel",                    // aktuel | indirim | eve-teslim
    "name": "Aldın Aldın · Bu Hafta",
    "dateText": "26 Kasım",
    "validFrom": "2026-11-26",           // tek tarihse validTo null (o günden itibaren)
    "validTo": null,
    "cover": "https://...",
    "pages": [{ "url": "https://...", "hd": "https://..." }],  // hd: yakınlaştırınca
    "source": "https://..."
  }]
}
```
