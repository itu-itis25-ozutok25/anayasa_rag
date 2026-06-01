import os
import ollama
import chromadb
from chromadb.utils import embedding_functions

# ── 1. BAĞLANTI AYARLARI ──────────────────────────────────────────────────────

PROJE_DIZINI = os.path.dirname(os.path.abspath(__file__))
CHROMA_PATH = os.path.join(PROJE_DIZINI, "anayasa_chroma_db")

KOLEKSIYON_ADI = "anayasa_maddeleri"
EMBEDDING_MODELI = "intfloat/multilingual-e5-base"
OLLAMA_MODELI = "llama3.2:latest"

SONUC_SAYISI = 4

ESIK_YUKSEK = 0.70
ESIK_DUSUK  = 0.50


# ── 2. BAĞLANTILARI KUR ───────────────────────────────────────────────────────

print("Bağlantılar kuruluyor...")
e5_embedding_fonksiyonu = embedding_functions.SentenceTransformerEmbeddingFunction(
    model_name=EMBEDDING_MODELI
)

# ChromaDB bağlantısı
client = chromadb.PersistentClient(path=CHROMA_PATH)

# DÜZELTME 6: koleksiyon.count() çökmemesi için try/except eklendi
try:
    koleksiyon = client.get_collection(
        name=KOLEKSIYON_ADI,
        embedding_function=e5_embedding_fonksiyonu,
    )
    print(f"ChromaDB bağlandı. Koleksiyondaki madde sayısı: {koleksiyon.count()}")
except Exception as e:
    print(f"ChromaDB koleksiyonuna bağlanılamadı: {e}")
    print("   Lütfen önce veritabanını oluşturduğunuzdan emin olun.")
    exit(1)

print(f"Ollama modeli: {OLLAMA_MODELI}")
print("-" * 60)


# ── 3. SORGULAMA FONKSİYONU ───────────────────────────────────────────────────

def ilgili_maddeleri_getir(soru: str) -> tuple:
    """
    Kullanıcı sorusunu ChromaDB'de arar ve bulunan maddeleri döndürür.
    Döndürür:
        maddeler (list) : Bulunan ve eşiği geçen maddeler
        mod      (str)  : 'direkt' | 'temkinli' | 'bulunamadi'
    """
    sonuclar = koleksiyon.query(
        query_texts=[f"query: {soru}"],
        n_results=SONUC_SAYISI,
        include=["documents", "metadatas", "distances"],
    )

    yuksek = []
    orta   = []

    for i in range(len(sonuclar["documents"][0])):
        skor = round(1 - sonuclar["distances"][0][i], 4)
        madde = {
            "metin"   : sonuclar["documents"][0][i],
            "metadata": sonuclar["metadatas"][0][i],
            "skor"    : skor,
        }
        if skor >= ESIK_YUKSEK:
            yuksek.append(madde)
        elif skor >= ESIK_DUSUK:
            orta.append(madde)

    if yuksek:
        # DÜZELTME 4: yüksek skorlu maddeler varken orta skorlular eklenmiyecek
        return yuksek, "direkt"
    elif orta:
        return orta, "temkinli"
    else:
        return [], "bulunamadi"


def prompt_olustur(soru: str, maddeler: list, mod: str) -> str:
    """Verilen maddeler ve mod ile Llama'ya gönderilecek prompt'u oluşturur."""
    kaynak_metni = ""
    for i, madde in enumerate(maddeler, start=1):
        meta = madde["metadata"]
        madde_no = meta.get("madde_no", "Bilinmiyor")
        kaynak_metni += f"\n[Kaynak {i} — {madde_no}]\n{madde['metin']}\n"

    if mod == "temkinli":
        uyari = (
            "NOT: Bu kaynaklar soruyla tam olarak eşleşmiyor olabilir. "
            "Cevabına 'Tamamen alakalı olmasa da' ifadesiyle başla "
            "ve hangi açıdan ilgili olduğunu açıkla."
        )
    else:
        uyari = ""

    return f"""Aşağıdaki Türkiye Cumhuriyeti Anayasası kaynaklarına dayanarak soruyu yanıtla.
{uyari}

KAYNAKLAR:
{kaynak_metni}

SORU: {soru}"""


# DÜZELTME 1 & 3: rag_sorgula artık ilgili_maddeleri_getir'i kendisi çağırmıyor,
# dışarıdan maddeler ve mod parametre olarak alınıyor.
# Böylece çift sorgu ortadan kalktı ve "bulunamadi" mod kontrolü bu fonksiyondan kaldırıldı.
def rag_sorgula(soru: str, maddeler: list, mod: str) -> str:
    """
    Kullanıcı sorusunu ve bulunan maddeleri alır, prompt'u oluşturur ve Ollama ile yanıt üretir."""
    kullanici_mesaji = prompt_olustur(soru, maddeler, mod)

    yanit = ollama.chat(
        model=OLLAMA_MODELI,
        messages=[
            {
                "role": "system",
                "content": (
                    "Sen bir Türk anayasa hukuku asistanısın. "
                    "Yalnızca sana verilen kaynaklara dayanarak Türkçe cevap ver. "
                    "Kaynaklarda bulunmayan bilgileri kesinlikle kullanma. "
                    "Cevabının hangi maddeye dayandığını belirt."
                ),
            },
            {
                "role": "user",
                "content": kullanici_mesaji,
            },
        ],
    )

    return yanit["message"]["content"]


# ── 4. KULLANICI ARAYÜZÜ ──────────────────────────────────────────────────────

def kaynaklari_yazdir(maddeler: list, mod: str) -> None:
    """Bulunan maddeleri ve modu terminale yazar."""
    mod_etiketi = {
        "direkt"    : "Yüksek eşleşme",
        "temkinli"  : "Kısmi eşleşme",
        "bulunamadi": "Eşleşme yok",
    }.get(mod, "")

    print(f"\n📚 Bulunan Kaynaklar  [{mod_etiketi}]")
    for i, m in enumerate(maddeler, start=1):
        meta = m["metadata"]
        skor = m["skor"]
        gosterge = "🟢" if skor >= ESIK_YUKSEK else "🟡"
        print(
            f"  {gosterge} {i}. {meta.get('madde_no', '?')} "
            f"| Benzerlik: {skor:.2%} "
            f"| {meta.get('kisim', '')[:40]}"
        )
    print()


def main():
    print("\nTürk Anayasa Hukuku RAG Sistemi")
    print("    Çıkmak için 'q' veya 'çıkış' yazın.\n")

    while True:
        soru = input("Sorunuz: ").strip()

        if not soru:
            continue

        if soru.lower() in ("q", "çıkış", "cikis", "exit", "quit"):
            print("Görüşmek üzere!")
            break

        print("\n⏳ Aranıyor ve yanıt oluşturuluyor...\n")

        try:
            # Tek sorgulama noktası: maddeler ve mod burada belirleniyor
            maddeler, mod = ilgili_maddeleri_getir(soru)
            kaynaklari_yazdir(maddeler, mod)

            if mod == "bulunamadi":
                print("Cevap:\nBu soruyla ilgili Anayasa'da yeterince ilgili madde bulunamadı.")
            else:
                # DÜZELTME 1: rag_sorgula artık maddeler ve mod dışarıdan veriliyor
                cevap = rag_sorgula(soru, maddeler, mod)
                print(f"Cevap:\n{cevap}")

        except Exception as e:
            print(f"Hata: {e}")
            print("Ollama'nın çalıştığından emin ol: terminalde 'ollama serve' komutunu dene.")

        print("\n" + "─" * 60 + "\n")


if __name__ == "__main__":
    main()