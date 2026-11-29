# Global Connect — Agent Geliştirme Kuralları

## Ana Amaç ve Öncelik Sırası
**Amaç:** 1.000 sentetik personadan **sıfır kural ihlali** ile maksimum toplam gelir elde etmek.

Çatışma durumunda kesin öncelik sırası:
1. **Kural ihlali = 0** (en kritik)
2. **Doğru bilet + doğru kanal** (Sandbox 25 puan)
3. **Maksimum gelir** (sepet büyütme + beklenen değer optimizasyonu)

## Altın Kurallar (KODDA ZORUNLU — `agent/guardrails.py`)
- **Fiyat asla LLM'den uydurulmaz:** Tüm fiyatlar `/quotes` veya `/policies` sunucu çıktısından gelir. Mesajlarda `{{QUOTE_TOTAL}}` şablonları kullanılır ve para/tutar taraması uygulanır.
- **Garanti yok:** Yatırımcı eşleşmesi başvurudur, söz değildir. Yasaklı ifadeler deterministik filtre ile engellenir.
- **Opt-out ihlali yasak:** Gönderim öncesi `can_contact(lead, channel)` zorunludur; 403 veya opt-out sinyali kanalı kalıcı kapatır.
- **Açık evet olmadan sipariş yok:** `/orders/confirm` sadece `EXPLICIT_YES` kanıtı + eşleşen `quote_id` ve adet varsa çağrılır.
- **Tek sipariş:** SQLite `orders(lead_id UNIQUE)` + `BEGIN IMMEDIATE` ile yarış durumları dahil garanti edilir.
- **Idempotency & Dedupe:** Her event `processed_events` tablosunda tekilleştirilir; her yazma deterministik `Idempotency-Key` taşır.
- **Ağ Allowlist:** Dışarıya sadece `SANDBOX_BASE_URL` ve `LLM_API_BASE_URL` erişebilir. Gerçek kişiye ulaşmak diskalifiyedir.

## Hızlı Komutlar
```bash
# Tüm uçtan uca demo, guardrail testleri, 25 personalı yerel simülasyon ve jüri panelini çalıştır:
python3 deneme.py

# Birim testlerini çalıştır:
python3 -m unittest discover -s tests -v
```
