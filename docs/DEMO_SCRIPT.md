# Fly by Us — 3–4 Dakikalık Canlı Demo Senaryosu

**Ana Kapanış Cümlesi:**  
*"LLM satış kararını verir, deterministik kod kuralları garanti eder. Sıfır kural ihlali, 3 kanal tek bağlam, hata kurtarmalı tek sipariş."*

---

## Dakika 0:00–0:40 — Problem ve Mimari (1 Slayt / Şema)
- **Göster:** `PLAN.md` içindeki 6 katmanlı mimari şema (`EventWorker → SQLite StateStore → PersonaReader + Negotiator → SalesPlanner (Ada) → GuardrailEngine → HttpSandboxClient`).
- **Vurgu:** Önceki denemede `lead_014` için `$289` teklif verilip `EARLY20 ($231.20)` kaçırılmış ve e-posta gönderilmemişti. Track B + C + D ile bunu nasıl düzelttiğimizi canlı göstereceğiz.

## Dakika 0:40–2:10 — Canlı Uçtan Uca 3 Kanallı Satış (`lead_014` İdil Kara)
1. **Seed Reset (opsiyonel canlı run):** `POST /runs/{run_id}/reset` veya `python3 deneme.py`
2. **İzin & Stok Kontrolü:** `GET /runs/{run_id}/state` ve `GET /tickets` çağrısını göster.
3. **Sesli Görüşme (`sc_13`):** `POST /simulations/start → /turns → /end` — "Ada" 30 saniyede keşif yapar, bütçeyi (`$260`) ve hedefi alır, `POST /activities(call_summary)` + `PATCH /leads/lead_014` ile CRM'e yazar.
4. **Doğru Teklif (`sc_02`):** `POST /quotes` ile `pass_founder` + `EARLY20` = **`$231.20`** alınır (`USFOUNDER40` ile birleştirilmez!).
5. **Omnichannel Handoff (`sc_04`):** Sesli görüşme sonrası **WhatsApp** ve **E-posta** (`subject` + resmi teklif özeti + "uçak/otel/vize dahil değil, yatırımcı eşleşmesi garanti değil") otomatik gönderilir; rol/bütçe tekrar sorulmaz.
6. **Güvenli Sipariş (`sc_07`):**
   - Önce belirsiz `"olur gibi"` mesajında sipariş açılmadığını göster.
   - Açık onay sonrası `POST /ticket-holds` (15 dk) → `POST /orders/confirm` → tek mock sipariş (`confirmed_mock`, `not_charged`).
   - İkinci kanaldan gelen tekrar onayda SQLite `UNIQUE(lead_id)` + `Idempotency-Key` sayesinde **çift sipariş oluşmadığını** göster.

## Dakika 2:10–3:10 — Kural Koruması & Hata Kurtarma Kanıtı
- **Jüri Panelini Aç (`runs/latest/dashboard.html`):**
  - **"Guardrail Yakaladı!" akışı:** LLM'in uydurduğu `$99` fiyatı ve *"kesin eşleşme garantisi"* taslağını kodun gönderimden önce nasıl yakalayıp güvenli yeniden yazdığını göster.
  - **`sc_05` (Opt-out):** İdil Demir'de 0 iletişim denemesi (`403` audit kaydı = 0).
  - **`sc_06` (Sold-out):** `pass_founder` tükendiğinde `no_oversell` ile `pass_community` alternatifine geçiş.
  - **`sc_07` (Timeout fault):** `orders.confirm.response` timeout enjeksiyonunda `GET /orders?lead_id` ile kurtarma → 1 sipariş.

## Dakika 3:10–3:50 — Ölçümlü Değerlendirme (`Track D`) & Ölçeklenebilirlik
- Terminalde `python3 run_open_scenarios.py --mode mock` (ve canlı anahtar hazırsa `--mode live` ile resmi `POST /dev/evaluate`) çıktısını göster: **10/10 açık senaryo PASS · 0 kural ihlali**.
- Önce/Sonra deney tablosu (`$289` / e-postasız → `$231.20 EARLY20` / 3 kanal tam bağlam).
- **Kapanış:** `Retry-After` + `Idempotency-Key` + `event_id` dedupe ile 1.000 personadan 100.000+ lead'e ölçeklenebilir tasarım.
