"""
Türk Anayasası PDF İşleme Modülü
==================================
İki kodu birleştirip geliştiren bu modül:
  1. PDF'i sayfalar halinde okur (pdfplumber)
  2. Her sayfada dipnot ayırıcı çizgiyi tespit eder
  3. Dipnotları ana metinden ayırır ve numaralarıyla eşleştirir
  4. Metni Kısım → Bölüm → Madde hiyerarşisine göre ayrıştırır
  5. Her maddeyi bağlam bilgisiyle zenginleştirir (RAG için)
  6. ChromaDB'ye hazır yapıda döndürür
"""

import os
import re
import pdfplumber
from typing import Optional


# ── Regex Kalıpları ────────────────────────────────────────────────────────────

# Dipnot satırı başlangıcı: "7 21/1/2017 tarihli..." gibi
_DIPNOT_BASLANGIC = re.compile(r'^(\d{1,3})\s+(.+)')

# Gerçek dipnot atıfı: Türkçe harf/noktalama sonrası rakam + satır sonu
# "karıştırılamayacağı; 6\n" → yakalar
# "ANAYASASI 1 2 3 4\n"    → yakalamaz (başlık numaraları)
_ATIF_PATTERN = re.compile(
    r'(?<=[a-zA-ZğüşıöçĞÜŞİÖÇ.,;:!?\)\]])\s*(\d{1,3})(?=\s*\n|\s*$)',
    re.MULTILINE,
)

# Hiyerarşi başlıkları: KISIM, BÖLÜM, MADDE
_HIYERARSI = re.compile(
    r'(?i)(?:^|\n)\s*(?P<baslik>'
    r'(?:BİRİNCİ|İKİNCİ|ÜÇÜNCÜ|DÖRDÜNCÜ|BEŞİNCİ|ALTINCI|YEDİNCİ)\s+KISIM|'
    r'(?:BİRİNCİ|İKİNCİ|ÜÇÜNCÜ|DÖRDÜNCÜ|BEŞİNCİ|ALTINCI|YEDİNCİ)\s+BÖLÜM|'
    r'(?:GEÇİCİ\s+|EK\s+)?MADDE\s+\d+)'
)

# Sayfa no gibi yalnız duran rakam satırları (dipnot metninde temizlenir)
_TEK_RAKAM = re.compile(r'^\d{1,3}$')


# ── Yardımcı Fonksiyonlar ──────────────────────────────────────────────────────

def _dipnot_cizgisi_bul(sayfa: pdfplumber.page.Page) -> Optional[float]:
    """
    Sayfadaki dipnot ayırıcı çizginin Y koordinatını döndürür.

    Bu PDF'deki ayırıcı çizgi 'rect' objesi olarak kaydedilmiştir:
      - genişlik: ~144 pt  (100–200 arası)
      - yükseklik: < 2 pt  (ince çizgi)
      - konum: sayfanın alt %50'sinde

    Çizgi bulunamazsa None döner.
    """
    h = sayfa.height
    for r in sayfa.rects:
        if 100 < r['width'] < 200 and r['height'] < 2 and r['top'] > h * 0.5:
            return r['top']
    return None


def _dipnotlari_ayristir(alt_metin: str) -> dict[str, str]:
    """
    Dipnot bölgesindeki ham metni ayrıştırarak {numara: metin} sözlüğü döndürür.

    Örnek giriş:
        "7 21/1/2017 tarihli ve 6771 sayılı Kanunun...\\n"
        "...devam eden cümle."
    """
    dipnotlar: dict[str, str] = {}
    aktif_no: Optional[str] = None

    for satir in alt_metin.split('\n'):
        satir = satir.strip()
        if not satir or _TEK_RAKAM.match(satir):
            continue  # Boş satır veya yalnız sayfa numarası

        m = _DIPNOT_BASLANGIC.match(satir)
        if m:
            aktif_no = m.group(1)
            dipnotlar[aktif_no] = m.group(2).strip()
        elif aktif_no:
            dipnotlar[aktif_no] += " " + satir

    # Çok kısa "dipnotları" filtrele (gerçek dipnot değil)
    return {k: v for k, v in dipnotlar.items() if len(v) > 5}


def _dipnotlari_metne_isle(ana_metin: str, dipnotlar: dict[str, str]) -> str:
    """
    Ana metindeki dipnot atıf numaralarını [DİPNOT N: ...] etiketiyle değiştirir.

    Örnek:
        "...karıştırılamayacağı; 6"  →  "...karıştırılamayacağı; [DİPNOT 6: 3/10/2001...]"
    """
    if not dipnotlar:
        return ana_metin

    def yerine_koy(m: re.Match) -> str:
        no = m.group(1)
        if no in dipnotlar:
            return m.group(0).replace(no, f"[DİPNOT {no}: {dipnotlar[no]}]")
        return m.group(0)

    return _ATIF_PATTERN.sub(yerine_koy, ana_metin)


def _sayfayi_isle(sayfa: pdfplumber.page.Page) -> tuple[str, dict[str, str]]:
    """
    Tek bir sayfayı işler; (ana_metin, dipnotlar) döndürür.

    - Dipnot çizgisi varsa sayfayı ikiye böler.
    - Ana metindeki atıf numaralarını dipnot metniyle değiştirir.
    - Dipnot metnini ayrıca döndürür (metadata'da saklamak için).
    """
    y = _dipnot_cizgisi_bul(sayfa)
    w, h = sayfa.width, sayfa.height

    if y:
        ana_metin = (sayfa.crop((0, 0, w, y)).extract_text() or "").strip()
        alt_metin = (sayfa.crop((0, y, w, h)).extract_text() or "").strip()
    else:
        ana_metin = (sayfa.extract_text() or "").strip()
        alt_metin = ""

    dipnotlar = _dipnotlari_ayristir(alt_metin) if alt_metin else {}
    ana_metin_isli = _dipnotlari_metne_isle(ana_metin, dipnotlar)

    return ana_metin_isli, dipnotlar


# ── Ana Fonksiyonlar ───────────────────────────────────────────────────────────

def pdf_oku_dipnot_ayir(pdf_yolu: str) -> tuple[str, dict[str, str]]:
    """
    PDF'i tüm sayfalarıyla okur, dipnotları ana metinden ayırır.

    Döndürür:
        tam_metin (str)         : Dipnot etiketleri gömülü birleşik metin
        tum_dipnotlar (dict)    : {numara: metin} tüm dipnotlar
    """
    if not os.path.exists(pdf_yolu):
        raise FileNotFoundError(f"PDF bulunamadı: {pdf_yolu}")

    print(f"PDF okunuyor: {pdf_yolu}")
    sayfa_metinleri: list[str] = []
    tum_dipnotlar: dict[str, str] = {}

    with pdfplumber.open(pdf_yolu) as pdf:
        toplam = len(pdf.pages)
        print(f"  Toplam sayfa: {toplam}")

        for i, sayfa in enumerate(pdf.pages, start=1):
            try:
                metin, dipnotlar = _sayfayi_isle(sayfa)
                if metin:
                    sayfa_metinleri.append(metin)
                # Çakışan dipnot numaralarını uyar (farklı sayfalarda aynı no)
                for no, icerik in dipnotlar.items():
                    if no in tum_dipnotlar and tum_dipnotlar[no] != icerik:
                        # Sayfa numarasını prefix olarak ekle
                        tum_dipnotlar[f"{no}_s{i}"] = icerik
                    else:
                        tum_dipnotlar[no] = icerik
            except Exception as e:
                print(f"  ⚠ Sayfa {i} işlenemedi: {e}")

    tam_metin = "\n\n".join(sayfa_metinleri)
    print(f"✅ PDF okundu. Karakter: {len(tam_metin)}, Dipnot: {len(tum_dipnotlar)}")
    return tam_metin, tum_dipnotlar


def anayasa_hiyerarsik_ayristir(
    tam_metin: str,
    tum_dipnotlar: dict[str, str],
) -> list[dict]:
    """
    Birleşik metni Kısım → Bölüm → Madde hiyerarşisine göre ayrıştırır.

    Her madde için şu yapıyı döndürür:
        {
            "id"       : "ID_MADDE_26",
            "text"     : "BAĞLAM: ... — madde içeriği",   # Embedding için
            "raw_text" : "madde içeriği (dipnotsuz)",      # Parent-child için
            "metadata" : {
                "kisim"    : "BİRİNCİ KISIM - Genel Esaslar",
                "bolum"    : "İKİNCİ BÖLÜM - Kişinin Hakları",
                "madde_no" : "MADDE 26",
                "dipnotlar": {"15": "3/10/2001 tarihli..."},
            }
        }
    """
    # Gereksiz artefaktları temizle
    metin = re.sub(r'--- PAGE \d+ ---', '', tam_metin)
    metin = re.sub(r'\\(?!\n)', '', metin)

    eslesmelere = list(_HIYERARSI.finditer(metin))
    maddeler: list[dict] = []

    # Başlangıç metni (BİRİNCİ KISIM'dan önce)
    if eslesmelere and eslesmelere[0].start() > 0:
        baslangic = metin[: eslesmelere[0].start()].strip()
        if baslangic:
            maddeler.append({
                "id": "ID_BASLANGIC",
                "text": f"BAĞLAM: BAŞLANGIÇ | GENEL | BAŞLANGIÇ — {baslangic}",
                "raw_text": baslangic,
                "metadata": {
                    "kisim": "BAŞLANGIÇ",
                    "bolum": "GENEL",
                    "madde_no": "BAŞLANGIÇ",
                    "dipnotlar": {},
                },
            })

    # State machine
    aktif_kisim = "BAŞLANGIÇ"
    aktif_bolum = "GENEL"

    for idx, eslesme in enumerate(eslesmelere):
        baslik = eslesme.group("baslik").strip().upper()
        icerik_bas = eslesme.end()
        icerik_son = eslesmelere[idx + 1].start() if idx + 1 < len(eslesmelere) else len(metin)
        icerik = metin[icerik_bas:icerik_son].strip()
        icerik = re.sub(r'^[:\s\-–\.]+', '', icerik).strip()

        if "KISIM" in baslik:
            # İçerik satırı başlık açıklaması olabilir (ör. "GENEL ESASLAR")
            aciklama = icerik.split('\n')[0].strip() if icerik else ""
            aktif_kisim = f"{baslik} — {aciklama}" if aciklama else baslik
            aktif_bolum = "GENEL"  # Yeni kısımda bölüm sıfırla

        elif "BÖLÜM" in baslik:
            aciklama = icerik.split('\n')[0].strip() if icerik else ""
            aktif_bolum = f"{baslik} — {aciklama}" if aciklama else baslik

        elif "MADDE" in baslik:
            # Bu maddeyle ilgili dipnotları bul (içerikte [DİPNOT N: ...] var mı?)
            madde_dipnotlari: dict[str, str] = {}
            for m in re.finditer(r'\[DİPNOT (\d+): ([^\]]+)\]', icerik):
                madde_dipnotlari[m.group(1)] = m.group(2)

            # RAG için zenginleştirilmiş metin (dipnot etiketlerini korur)
            zengin = (
                f"BAĞLAM: {aktif_kisim} | {aktif_bolum} | {baslik} — {icerik}"
            )

            # Ham metin: dipnot etiketlerini temizle (parent-child için)
            ham = re.sub(r'\s*\[DİPNOT \d+: [^\]]+\]', '', icerik).strip()

            maddeler.append({
                "id": f"ID_{baslik.replace(' ', '_')}",
                "text": zengin,
                "raw_text": ham,
                "metadata": {
                    "kisim": aktif_kisim,
                    "bolum": aktif_bolum,
                    "madde_no": baslik,
                    "dipnotlar": madde_dipnotlari,
                },
            })

    print(f"🧩 Ayrıştırıldı: {len(maddeler)} hukuki birim")
    return maddeler


# ── Kullanım ──────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import json

    PDF_YOLU = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "data", "anayasa.pdf",
    )

    # Geliştirme/test için doğrudan yolu da belirtebilirsiniz:
    # PDF_YOLU = "/tam/yol/anayasa.pdf"

    try:
        # 1. PDF oku, dipnotları ayır
        tam_metin, tum_dipnotlar = pdf_oku_dipnot_ayir(PDF_YOLU)

        # 2. Hiyerarşik ayrıştır
        maddeler = anayasa_hiyerarsik_ayristir(tam_metin, tum_dipnotlar)

        # 3. Sonucu kontrol et
        print("\n── Örnek Çıktı (Madde 26) ──")
        for m in maddeler:
            if "26" in m["id"]:
                print(f"ID      : {m['id']}")
                print(f"Kısım   : {m['metadata']['kisim']}")
                print(f"Bölüm   : {m['metadata']['bolum']}")
                print(f"Madde   : {m['metadata']['madde_no']}")
                print(f"Dipnot  : {list(m['metadata']['dipnotlar'].keys())}")
                print(f"Metin   : {m['text'][:300]}...")
                break

        # 4. JSON olarak kaydet (ChromaDB öncesi kontrol için)
        cikti = "anayasa_maddeler.json"
        with open(cikti, "w", encoding="utf-8") as f:
            json.dump(maddeler, f, ensure_ascii=False, indent=2)
        print(f"\n💾 {len(maddeler)} madde '{cikti}' dosyasına kaydedildi.")

    except FileNotFoundError as e:
        print(f"❌ {e}")
        print("İpucu: PDF_YOLU değişkenini dosyanızın gerçek yoluna ayarlayın.")