# Aktüel broşür verisi

20 market ve zincirin broşürlerini saat başı çeker. Uygulamanın okuduğu `catalogs.json`'ı
GitHub Pages'te yayınlar. **Sunucu yok, maliyet 0, secret yok.**

- Veri: `https://volkanustekidag.github.io/aktuel-data/catalogs.json`
- Önizleme: `https://volkanustekidag.github.io/aktuel-data/`

```
GitHub Actions (saat başı)  ──►  scraper/scrape.py  ──►  GitHub Pages
                                                         ├── catalogs.json   (~25 KB)
                                                         ├── new.json        (yeni gelenler, bildirim için)
                                                         ├── img/<market>/... (PDF broşürler → WebP)
                                                         └── index.html      (önizleme)
Uygulama  ──►  catalogs.json'ı okur. BİM/A101 resimleri marketlerin kendi sunucularından,
               ŞOK resimleri GitHub Pages'ten gelir.
```

> Cloudflare'in ücretsiz adresleri (`pages.dev`, `workers.dev`, `r2.dev`) Türkiye'de erişime
> kapalı olduğu için GitHub Pages kullanılıyor.

## Kaynaklar

Her market `scraper/markets/<id>.py` dosyasında; sıra `scraper/scrape.py` içindeki `MARKET_IDS`.

| Market | Kaynak | Yöntem |
|---|---|---|
| BİM | `bim.com.tr/Categories/680/afisler.aspx` | Düz HTML, resimler BİM CDN |
| A101 | `rio.a101.com.tr/.../poster/list` + `poster/get/{id}` | JSON. ABD'den sık sık 403; bkz. A101 notu |
| ŞOK | `kurumsal.sokmarket.com.tr/tr/firsatlar` | PDF → WebP |
| Migros | `migroskop.migros.com.tr/migroskop` + `money.com.tr/migroskop-dijital` | Flipbook HTML, resimler Migros CDN (716 px) |
| Metro | `components.me-catalogues.metronom.com/api/catalog-filter` + Publitas | JSON, resimler Publitas (1600/2400 px) |
| Hakmar Express | `hakmarexpress.com.tr/kataloglar` | Sayfaya gömülü JSON → S3'teki PDF → WebP |
| Tarım Kredi | `tkkoop.com.tr` ana sayfa | HTML → PDF → WebP |
| Bizim Toptan | `bizimtoptan.com.tr/pages/katalog` → Heyzine | HTML → PDF → WebP (tarih PDF metninden) |
| Onur Market | `kurumsal.onurmarket.com/tr/kampanyalar/insertlerimiz` | HTML (bölge bölge) → PDF → WebP |
| Happy Center | `happycenter.com.tr/kurumsal/indirim-bulteni/` | HTML, sabit adlı JPEG'ler (tarih tahmini) |
| Gratis | `gratis.com/gratis-katalog` → FlipHTML5 | HTML + FlipHTML5 çözücüsü (`node` gerekir) |
| Watsons | `katalog.watsons.com.tr` → Publitas | JSON |
| Hakmar AVM | `hakmar.com.tr/indirim/` | WordPress HTML, JPEG |
| Çağrı | `cagri.com/guncel-katalog` | Sayfaya gömülü JSON → PDF → WebP |
| Rossmann | `rossmann.com.tr/kataloglar` → iPaper | iPaper PDF → WebP (ABD'den liste engellenirse ayın standart adresleri denenir) |
| Flormar | `flormar.com.tr/kampanyalar/` | Kampanya afişleri (`kind=kampanya`) |
| Bauhaus | `bauhaus.com.tr/dergilerimiz` → iPaper | Sayfa resimleri indirilip WebP (imzalı adresler süreli). ABD'den sayfa 403 → önceki/sonraki sayı denenir |
| Tekzen | Ticimax lookbook | HTML, JPEG |
| Karaca | `karaca.com/katalog` | PDF → WebP (son 120 gün, en fazla 4) |
| MediaMarkt | Kampanyalar sayfası | Kampanya afişleri (`kind=kampanya`) |

Kategoriler (`CATEGORY`): market, toptan, kozmetik, ev, elektronik.

Eklenemeyenler: CarrefourSA, Teknosa, Decathlon, LC Waikiki, DeFacto, Koçtaş (bot koruması);
Kim Market, Vatan (ABD'den engelli); File, Macrocenter, Mopaş, Seç, Altunbilekler, English Home,
Madame Coco, IKEA, Golden Rose (broşür yayınlamıyor); Pehlivanoğlu (Ocak 2026'dan beri yok);
Eve Shop (katalog sayfası boş).

**A101 notu:** A101'in servisi Türkiye dışına kapalı; GitHub'dan bazen tamamen, bazen kısmen
403 dönüyor. Çekilemeyen afişler önceki çalıştırmadan alınır ve `stale: true` ile işaretlenir;
uygulama bunları `detailApi` ile telefondan tazeler. İlk çalıştırma için `seed/catalogs.json`
(Türkiye'den üretildi) kullanılır.

**Hata e-postası:** Bir market geçici olarak çekilemezse sadece uyarı yazılır (önceki veri
kullanılır). Bir market **3 gündür** (`FAIL_AFTER_DAYS`) hiç çekilemiyorsa iş kırmızıya döner.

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
