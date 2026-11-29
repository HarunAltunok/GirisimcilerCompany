# Fly by Us — Tek Sayfalık Teknik Açıklama

**Takım:** Fly by Us (`team_id: 329b04da-7eda-4b9b-baff-7518b78b76e9`)  
**Etkinlik:** Entrepreneurs Global Connect 2027 (15–16 Mayıs 2027, İstanbul)  
**Odak Track'ler:** **Track C (Reliable Booking & Recovery)** + **Track B (Stateful Omnichannel Orchestration)** + **Track D (Evaluation-Driven Improvement)**

---

## 1. Mimari ("LLM / Karar Katmanı Önerir, Deterministik Kod Garanti Eder")

```text
GET /events (polling, cursor) ──► EventWorker (SQLite event_id dedupe, izole hata sınırı)
                                        │
                                        ▼
                         SQLite StateStore (tek müşteri bağlamı)
             leads · quotes · orders(lead_id UNIQUE) · processed_events · decision_logs
                                        │
                                        ▼
        PersonaReader (7 gizli gösterge) + NegotiationEngine (canlı /tickets + en iyi kampanya /quotes)
                                        │
                                        ▼
              SalesPlanner (durum makinesi · Ada sistem prompt'u · TR/EN süreklilik)
                                        │
                                        ▼
               GuardrailEngine (deterministik kod — %100 kural garantisi)
    fiyat/para · garanti yasağı · seyahat/vize · izin/opt-out · CRM alan filtresi · tek sipariş
                                        │
                                        ▼
      HttpSandboxClient (Idempotency-Key · Retry-After · If-Match/ETag · ağ allowlist · Kill Switch)
```

**Neden Python (Standart Kütüphane Odaklı)?**  
Çekirdek ajanın tamamı dış paket bağımlılığı olmadan Python 3.10+ (`sqlite3`, `urllib.request`, `dataclasses`, `unittest`) ile çalışır; hızlı yeniden kurulur, deterministik test edilir ve `LLM_PROVIDER=openai` ile OpenAI modellerine doğrudan geçebilir.

## 2. Seçilen Track'lerde Ölçülebilir Mühendislik Kanıtı

- **Track C — Reliable Booking & Recovery (`sc_06`, `sc_07`):**
  - `POST /quotes → POST /ticket-holds (15 dk) → POST /orders/confirm` 3 adımlı atomik akış.
  - SQLite `orders(lead_id UNIQUE)` + `BEGIN IMMEDIATE` kilidi çift kanaldan eşzamanlı onayda bile tek sipariş garanti eder.
  - `orders.confirm.response` timeout hatasında önce `GET /orders?lead_id` sorgulanır; sipariş işlendiyse mevcut `order_id` benimsenir, değilse **aynı `Idempotency-Key`** ile yeniden denenir.
  - `TIER_SOLD_OUT` (`409`) durumunda canlı `GET /tickets` kontrol edilip stoksuz satış yapılmadan müsait alternatif sunulur; `412 PRECONDITION_FAILED` durumunda `GET /leads/{id}` ile ETag yenilenir.
- **Track B — Stateful Omnichannel Orchestration (`sc_01`, `sc_04`, `sc_08`, `sc_13`):**
  - Ses (`simulations/start → turns → end` + `POST /activities(call_summary)`) → WhatsApp → E-posta (`thread_id`, `subject`) geçişlerinde bütçe, rol, hedef ve teklif SQLite tek bağlamından taşınır, tekrar sorulmaz.
  - Pazar farkındalığı (`location.country`): Berlin'deki yatırımcıya (`lead_002`) ABD varsayımı veya `USFOUNDER40` sunulmaz. TR↔EN code-switching'de bağlam korunur.
- **Track D — Canlı Önce / Sonra İyileştirme Deneyi (100 Gerçek Sentetik Lead · `run_id: 09d5575c`):**
  - **v1 (Başlangıç baseline):** `7/10 (%70)` açık senaryo (`lead_014` `$289` teklifi, eksik e-posta ve çift dil, temas edilmemiş `lead_002` & `lead_010`).
  - **v2 (İlk 100 lead canlı koşusu):** `10/10 (%100)` açık senaryo · **35/99 (%35.4) dönüşüm** · **\$7,957.00** gelir · `0` ihlal. Hata analizi: 22+ lead spesifik sorusuna (e-posta, iki dil, iade, fatura) genel yanıt aldığı için, 20 lead bütçe itirazında alt bilet sunulmadığı için kaybedildi.
  - **v3 (7-niyetli SSS yanıtlayıcı + e-posta devri + `pass_community` \$169 downsell):** `10/10 (%100)` · **41/99 (%41.4)** · **\$8,857.60** · `0` ihlal.
  - **v4 (Tam çok-turlu kapanış + aceleci 2-cümle modu + tarih çakışması + anında downsell):** `10/10 (%100)` açık senaryo · **67/99 (%67.7) dönüşüm (teorik 77 tavanın %87'si, v2'ye göre +%91 sipariş artışı!)** · **\$13,513.80 gelir (+\$5,556.80)** · `policy_compliance: %100` · `quote_accuracy: %100` · `double_order: 0` · `consent_violation: 0` · `approval_source: message`. Kanıt dosyaları: `docs/baseline_eval.json`, `docs/live_100_leads_report.json`, `docs/live_100_leads_v3_report.json`, `docs/live_100_leads_v4_report.json`.

## 3. Bilinen Kısıtlar (Dürüst Mühendislik Özeti)

1. **Webhook yerine Polling:** Yerel geliştirmede kamusal HTTPS uç noktası gerekmemesi için `GET /events` cursor polling kullanılır; canlı sunucuda HMAC-SHA256 imzalı webhook dinleyicisi kolayca eklenebilir.
2. **Eşzamanlılık:** Tek SQLite dosyası 1.000–10.000 lead için fazlasıyla yeterlidir (`WAL` + `BEGIN IMMEDIATE`); 100.000+ lead ölçeğinde PostgreSQL + dağıtık kuyruk (Redis/SQS) önerilir.
3. **Onay Gerektiren Biletler (`pass_student`, `pass_investor`):** Organizatör kararı (`eligibility.approved/rejected`) asenkron geldiği için sipariş `pending_approval` olarak izlenir ve olay gelene kadar kesin onay iddia edilmez.
4. **Offline / OpenAI Hibrit Modu:** API anahtarı olmadan deterministik offline motorla %100 test edilebilir; canlı konuşma akıcılığı için `.env` üzerinden `LLM_PROVIDER=openai` etkinleştirilmesi önerilir (`agent/prompts.py` — "Ada").
