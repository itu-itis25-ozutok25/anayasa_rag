import os
import json
import chromadb
from chromadb.utils import embedding_functions

def json_verisini_oku(json_yolu):
    """Diskteki hazırlanan JSON dosyasını okur."""
    if not os.path.exists(json_yolu):
        raise FileNotFoundError(f"JSON dosyası bulunamadı: {json_yolu}. Lütfen önce PDF işleme kodunu çalıştırın.")
        
    with open(json_yolu, "w" if not os.path.exists(json_yolu) else "r", encoding="utf-8") as f:
        return json.load(f)

def chromadb_vektorlestir_ve_yukle(maddeler, db_dizini="./anayasa_chroma_db"):
    """
    JSON'dan gelen maddeleri Türkçe destekli E5 modeliyle vektörleştirir
    ve ChromaDB'ye kaydeder.
    """
    print(f"\n1. Vektör Veritabanı başlatılıyor... (Kayıt yeri: {db_dizini})")
    # Verilerin diske kalıcı olarak yazılması için PersistentClient kullanıyoruz
    client = chromadb.PersistentClient(path=db_dizini)
    
    print("2. Türkçe destekli Embedding Modeli yükleniyor (intfloat/multilingual-e5-base)...")
    # Bu model Türkçe hukuki metinlerin anlamsal ilişkilerini çok iyi yakalar.
    # İlk çalıştırmada modeli internetten indireceği için biraz bekletebilir (yaklaşık 1GB).
    e5_embedding_fonksiyonu = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="intfloat/multilingual-e5-base"
    )
    
    print("3. Koleksiyon (Tablo) oluşturuluyor...")
    # 'cosine' (kosinüs benzerliği) hukuk gibi kesin eşleşme ve anlamsal yakınlık arayan RAG projeleri için en ideal mesafe metriğidir.
    koleksiyon = client.get_or_create_collection(
        name="anayasa_maddeleri",
        embedding_function=e5_embedding_fonksiyonu,
        metadata={"hnsw:space": "cosine"}
    )
    
    # Verileri ChromaDB'nin toplu kabul ettiği listelere dönüştürelim
    documents = []
    metadatas = []
    ids = []
    gorulen_idler = set()

    print(f"4. {len(maddeler)} adet hukuki birim hazırlanıyor...")
    
    # Döngünün başına 'idx, ' ekledik ve 'maddeler'i 'enumerate()' içine aldık:
    for idx, madde in enumerate(maddeler):
        # ÖNEMLİ: Multilingual-E5 modeli, dökümanların başına 'passage: ' eklenmesini şart koşar.
        documents.append(f"passage: {madde['text']}")
        
        # Metadata içindeki 'dipnotlar' sözlüğü ChromaDB için düzleştirilmelidir (flatten).
        meta_kopyasi = madde['metadata'].copy()
        meta_kopyasi['dipnotlar'] = json.dumps(meta_kopyasi['dipnotlar'], ensure_ascii=False)
        metadatas.append(meta_kopyasi)
        
        orjinal_id = madde['id']
        gecerli_id = orjinal_id
        
        # Artık idx tanımlı olduğu için burası kusursuz çalışacak:
        if gecerli_id in gorulen_idler:
            gecerli_id = f"{orjinal_id}_muko_{idx}" # Örn: ID_MADDE_4_muko_185
            
        gorulen_idler.add(gecerli_id)
        
        # DÜZELTME: Veritabanına ham ID'yi değil, ürettiğimiz benzersiz 'gecerli_id'yi ekliyoruz:
        ids.append(gecerli_id)
    
    # 5. Veritabanına Toplu Yükleme (Upsert: Varsa Güncelle, Yoksa Ekle)
    print("5. Vektörleştirme ve DB'ye yazma işlemi başladı (Bu aşamada model çalışıyor)...")
    koleksiyon.upsert(
        documents=documents,
        metadatas=metadatas,
        ids=ids
    )
    
    print("Başarılı! Tüm Anayasa maddeleri ve entegre dipnotları vektör veritabanına aktarıldı.")
    return koleksiyon

def test_sorgusu_yap(koleksiyon, soru, limit=2):
    """Veritabanının çalışıp çalışmadığını test etmek için hızlı bir arama yapar."""
    # ÖNEMLİ: Multilingual-E5 modelinde soruların başına 'query: ' eklenmelidir.
    formatli_soru = f"query: {soru}"
    
    sonuclar = koleksiyon.query(
        query_texts=[formatli_soru],
        n_results=limit
    )
    
    print(f"\nTEST SORGUSU: '{soru}'")
    for i in range(len(sonuclar['documents'][0])):
        print(f"\n📍 Skor (Mesafe): {sonuclar['distances'][0][i]:.4f}")
        print(f"ID: {sonuclar['ids'][0][i]}")
        print(f"İçerik: {sonuclar['documents'][0][i][:250]}...")

# ── Çalıştırma Bloğu ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    # Proje yapınıza göre JSON dosyanızın yerini belirleyin
    PROJE_DIZINI = os.path.dirname(os.path.abspath(__file__))
    JSON_YOLU = os.path.join(PROJE_DIZINI, "anayasa_maddeler.json") # Eğer üst klasördeyse ayarlayın
    
    try:
        # 1. JSON verisini yükle
        maddeler = json_verisini_oku(JSON_YOLU)
        
        # 2. Vektörleştir ve DB'ye göm
        koleksiyon = chromadb_vektorlestir_ve_yukle(maddeler)
        
        # 3. Test et (Dipnotlu bir maddeyi tetikleyecek soru soralım)
        test_sorgusu_yap(koleksiyon, "Düşünceyi açıklama hürriyeti hangi durumlarda ve ne zaman sınırlanabilir?")
        
    except Exception as e:
        print(f"Bir hata oluştu: {e}")