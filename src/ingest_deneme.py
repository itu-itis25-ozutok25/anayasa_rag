import os
import re
from pypdf import PdfReader  

def pdf_metin_oku(pdf_yolu):
    """PDF dosyası okunur ve tek bir string olarak döndürülür."""
    if not os.path.exists(pdf_yolu):
        raise FileNotFoundError(f"PDF bulunamadı: {pdf_yolu}")
        
    print("PDF okunuyor...")
    reader = PdfReader(pdf_yolu)
    tam_metin = ""
    for sayfa in reader.pages:
        metin = sayfa.extract_text()
        if metin:
            tam_metin += metin + "\n"
    print(f"✅ PDF başarıyla okundu. Toplam karakter sayısı: {len(tam_metin)}")
    return tam_metin

def anayasa_hiyerarsik_ayristir(saf_metin):
    """
    Metni Kısım, Bölüm ve Madde hiyerarşisine göre tarar.
    Hem Vektör zenginleştirmesi yapar hem de ChromaDB için metadata üretir.
    """
    temiz_metin = re.sub(r'\\', '', saf_metin)
    temiz_metin = re.sub(r'--- PAGE \d+ ---', '', temiz_metin)
    
    # Kısım, Bölüm ve Madde başlıklarını yakalayan gelişmiş Regex kalıbı
    kalip = r'(?i)(?:^|\n)\s*(?P<baslik>(?:BİRİNCİ|İKİNCİ|ÜÇÜNCÜ|DÖRDÜNCÜ|BEŞİNCİ|ALTINCI|YEDİNCİ)\s+KISIM|(?:BİRİNCİ|İKİNCİ|ÜÇÜNCÜ|DÖRDÜNCÜ|BEŞİNCİ|ALTINCI|YEDİNCİ)\s+BÖLÜM|(?:GEÇİCİ\s+|EK\s+)?MADDE\s+\d+)'
    
    matches = list(re.finditer(kalip, temiz_metin))
    maddeler_listesi = []
    
    # State Machine Değişkenleri (Durum Hafızası)
    aktif_kisim = "BAŞLANGIÇ"
    aktif_bolum = "GENEL"
    
    # Eğer ilk maddeden önce bir "Başlangıç" metni varsa yakala
    if matches and matches[0].start() > 0:
        baslangic_icerik = temiz_metin[:matches[0].start()].strip()
        if baslangic_icerik:
            maddeler_listesi.append({
                "id": "MADDE_BASLANGIC",
                "text": f"BAĞLAM: BAŞLANGIÇ - GENEL. TÜRKİYE CUMHURİYETİ ANAYASASI BAŞLANGIÇ METNİ — {baslangic_icerik}",
                "raw_text": baslangic_icerik,
                "metadata": {"kisim": "BAŞLANGIÇ", "bolum": "GENEL", "madde_no": "BAŞLANGIÇ"}
            })

    # Tüm eşleşmeleri sırayla dönerek içeriklerini dilimle
    for i, match in enumerate(matches):
        baslik_turu = match.group("baslik").strip().upper()
        start_pos = match.end()
        end_pos = matches[i+1].start() if i + 1 < len(matches) else len(temiz_metin)
        
        icerik = temiz_metin[start_pos:end_pos].strip()
        # Başındaki gereksiz tire, nokta veya boşlukları temizle
        icerik = re.sub(r'^[:\s\-–\.]+', '', icerik).strip()
        
        # 🟢 DURUM GÜNCELLEME (STATE UPDATE) - GÜNCELLENEN KISIM BURASI 🟢
        if "KISIM" in baslik_turu:
            # İçeriği (örn: Genel Esaslar) başlığın yanına yapıştırıyoruz
            aktif_kisim = f"{baslik_turu} - {icerik}" if icerik else baslik_turu
            aktif_bolum = "GENEL" # Yeni kısma geçildiğinde bölümü sıfırla
            
        elif "BÖLÜM" in baslik_turu:
            # İçeriği bölüm başlığının yanına yapıştırıyoruz
            aktif_bolum = f"{baslik_turu} - {icerik}" if icerik else baslik_turu
            
        elif "MADDE" in baslik_turu:
            madde_adi = baslik_turu
            
            # YÖNTEM 1: Bağlam Zenginleştirme (Yapay zeka için metne enjekte)
            zengin_metin = f"BAĞLAM: {aktif_kisim} | {aktif_bolum} | {madde_adi} — {icerik}"
            
            # YÖNTEM 2 & 3: Yapısal veri paketini hazırlıyoruz (Metadata için)
            maddeler_listesi.append({
                "id": f"ID_{madde_adi.replace(' ', '_')}",
                "text": zengin_metin,       # Embedding modeline ve LLM'e gidecek metin
                "raw_text": icerik,          # Parent-Child yapısı için ham madde metni
                "metadata": {
                    "kisim": aktif_kisim,
                    "bolum": aktif_bolum,
                    "madde_no": madde_adi
                }
            })
            
    print(f"🧩 Başarılı: {len(maddeler_listesi)} adet hukuki birim hiyerarşik olarak ayrıştırıldı ve zenginleştirildi.")
    return maddeler_listesi

if __name__ == "__main__":
    kodun_bulundugu_yer = os.path.abspath(__file__)
    
    kodun_klasoru = os.path.dirname(kodun_bulundugu_yer)
    
    proje_ana_klasoru = os.path.dirname(kodun_klasoru)
    
    ANAYASA_YOLU = os.path.join(proje_ana_klasoru, "data", "anayasa.pdf")
    
    try:
        saf_metin = pdf_metin_oku(ANAYASA_YOLU)
        zengin_maddeler = anayasa_hiyerarsik_ayristir(saf_metin)
        
        # Test amaçlı ilk gerçek maddeyi yazdıralım
        if len(zengin_maddeler) > 1:
            print("\n🔍 Gelişmiş Yapı Test Kontrolü (Örnek Eleman):")
            ornek = zengin_maddeler[1]
            print(f"ID: {ornek['id']}")
            print(f"Metadata: {ornek['metadata']}")
            print(f"Zenginleştirilmiş Metin (tamamı):\n{ornek['text']}")
            print("-" * 60)
    except Exception as e:
        print(f"❌ Hata oluştu: {e}")