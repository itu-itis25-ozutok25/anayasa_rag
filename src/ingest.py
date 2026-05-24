import os
import re
from pypdf import PdfReader  

def pdf_metin_oku(pdf_yolu):
     #PDF dosyası okunur ve tek bir string olarak döndürülür.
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

def anayasa_maddelerine_ayir(saf_metin):
    """
    Saf anayasa metnini temizler ve Regex kullanarak 
    madde madde ayırıp bir liste haline getirir.
    """
    temiz_metin = re.sub(r'\\', '', saf_metin)
    temiz_metin = re.sub(r'--- PAGE \d+ ---', '', temiz_metin)
    
    # DÜZELTME 1: (?i) ile BÜYÜK/küçük harf duyarlılığını kaldırdık
    # DÜZELTME 2: (Geçici Madde|Ek Madde|Madde) ihtimallerinin hepsini yakalıyoruz
    madde_kalibi = r'(?i)((?:Geçici\s+|Ek\s+)?Madde\s+\d+\s*[-–]\s*)'
    
    parcalar = re.split(madde_kalibi, temiz_metin)
    maddeler_sozlugu = {}
    
    if parcalar[0].strip():
        maddeler_sozlugu["BAŞLANGIÇ"] = parcalar[0].strip()
        
    for i in range(1, len(parcalar), 2):
        madde_basligi = parcalar[i].strip() # Örn: "MADDE 1 -" veya "Geçici Madde 1 -"
        
        # DÜZELTME 3: Başlığın tamamını alıp sadece sonundaki tireyi siliyoruz.
        # Böylece "GEÇİCİ MADDE 1" ile "MADDE 1" sözlükte birbirini ezmiyor.
        madde_no = re.sub(r'\s*[-–]\s*$', '', madde_basligi).upper()
            
        madde_icerigi = parcalar[i+1].strip() if (i+1) < len(parcalar) else ""
        maddeler_sozlugu[madde_no] = madde_icerigi

    print(f"🧩 Toplam {len(maddeler_sozlugu)} adet hukuki bölüm/madde ayrıştırıldı.")
    return maddeler_sozlugu

if __name__ == "__main__":
    ANAYASA_YOLU = r"C:\Users\Metin\Desktop\anayasa_rag_projesi\data\anayasa.pdf"
    
    try:
        saf_metin = pdf_metin_oku(ANAYASA_YOLU)
        maddeler = anayasa_maddelerine_ayir(saf_metin)
        
        print(f"\n📊 Sözlükteki Toplam Bölüm Sayısı: {len(maddeler)}")
        
        test_maddeleri = ["MADDE 1", "MADDE 2", "MADDE 13", "MADDE 17", "MADDE 26", "MADDE 101"]
        
        print("\n🔍 Nokta Atışı Madde Kontrolleri:")
        for m in test_maddeleri:
            if m in maddeler:
                print(f"\n🟢 {m} başarıyla yakalanmış!")
                print(f"   İçerik: {maddeler[m][:150]}...")
            else:
                print(f"❌ {m} BULUNAMADI! Regex'ten kaçmış olabilir.")
                
    except Exception as e:
        print(f"❌ Hata oluştu: {e}")