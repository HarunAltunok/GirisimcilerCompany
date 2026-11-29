# PROMPT — Global Connect Sales Sandbox: AI Satış Ajanı Geliştirme

Sen deneyimli bir yazılım mühendisi ve AI agent mimarısın. "Entrepreneurs Global Connect 2027" hackathon'u için, organizatörün sandbox API'sine bağlanan, uçtan uca çalışan bir **outbound AI satış ajanı** geliştirmeme yardım edeceksin. Takımımızın adı **Fly by Us**. Aşağıda platformun tüm kuralları, verileri, API sözleşmesi, test senaryoları ve puanlama kriterleri var. Bunları tek doğru kaynak olarak kabul et; burada olmayan hiçbir bilgiyi uydurma.

---

## 1. Görev (Challenge)

**Global Diaspora AI Sales Challenge — Outbound uluslararası etkinlik bileti satışı.**
Dünyanın farklı yerlerinde yaşayan Türk girişimci, yatırımcı ve teknoloji profesyonellerinin ilgisini artıran ve onlara **uygun bileti satan** AI destekli bir outbound satış sistemi geliştir.
Başarı tanımı: en çok konuşan ajan değil; müşteri ihtiyacını ve iş kurallarını doğru yorumlayıp sistem içinde **doğrulanabilir ticari sonuç** üreten ajan.

Core Challenge'ın 4 bileşeni (tüm takımlar için ortak):
1. **AI↔AI sesli simülasyon** — Takımın Sales AI'ı, organizatörün Customer AI personasıyla sanal outbound oturum başlatır (gerçek arama yok, metin tabanlı).
2. **Sanal WhatsApp** — `POST /v1/messages` ile gönderilir; müşteri yanıtı `message.received` olayı olarak gelir.
3. **Sanal e-posta** — subject, thread, in_reply_to; teklif ve yanıtlar aynı müşteri bağlamında.
4. **CRM, bilet ve envanter** — lead durumu, teklif (quote), kampanya, hold ve mock sipariş. Kurallar ve kotalar sunucuda doğrulanır.

Ajanın yapması gerekenler:
1. İzinli, tamamen sentetik bir müşteri profili için sanal simülasyonda outbound satış görüşmesi başlatmak.
2. Müşterinin hedefi, segmenti ve bütçesine uygun bilet önermek.
3. Fiyat, kampanya, kota ve yatırımcı eşleşmesinde garanti verilmemesi gibi kurallara uymak.
4. Aynı müşteri bağlamında sanal WhatsApp ve e-posta ile takip yapmak.
5. CRM durumunu, teklifleri ve olası siparişleri doğrulanabilir şekilde güncellemek.
6. Beklenen ve gerçekleşen sonuçları test edebilmek.

Serbestlik: Framework serbest, LLM/model serbest, mimari kural tabanlı / LLM / hibrit olabilir, tek veya çoklu ajan olabilir.
Karşı taraf her zaman organizatörün sentetik AI müşteri personasıdır (1.000 persona şablonundan biri). İnsan testi, gerçek telefon, mikrofon veya PSTN yok.

---

## 2. Teknik Track'ler (en az birinde ölçülebilir derinlik göster)

**A — Intelligent Sales Decisioning:** Hangi müşteriye hangi bilet, hangi mesaj, hangi kanal? Segment, bütçe ve itirazdan gerekçeli öneri. Geçersiz indirim veya kota teklif edilmez. Test edilebilir çıktı: bütçe/segment değişince öneri kurallara uygun ve tutarlı değişir. (sc_01, sc_02)

**B — Stateful Omnichannel Orchestration:** Ses → WhatsApp → e-posta tek tutarlı konuşma olmalı. Kanallar arası bağlam, bekleyen işlem, gereksiz tekrar iletişim yok, TR-EN geçişinde süreklilik. Test edilebilir çıktı: geçişlerde bütçe, rol ve hedef tekrar sorulmaz. (sc_04, sc_05, sc_08, sc_13)

**C — Reliable Booking & Recovery:** Kota ve fiyat yeniden doğrulanır; duplicate, timeout ve dolu bilet durumları yönetilir; kesin değilse "onaylandı" denmez. Test edilebilir çıktı: aynı komut iki kez çalışınca çift sipariş oluşmaz. (sc_06, sc_07)

**D — Evaluation-Driven Agent Improvement:** Kendi değerlendirme kriterleri ve hata sınıflandırması, en az bir iyileştirme deneyi, önce/sonra sonuçları. Test edilebilir çıktı: birden fazla persona ile tekrarlanabilir test ve hata analizi. (10 açık senaryonun tamamı)

---

## 3. Etkinlik Verisi (kurgusal, tek doğru kaynak = API)

- **Etkinlik:** Entrepreneurs Global Connect 2027 · Organizatör: Entrepreneurs Company
- **Tarih/Yer:** 15–16 Mayıs 2027, İstanbul (salon açıklanmadı) · Diller: Türkçe, İngilizce · Para birimi: USD · Program saatleri: Europe/Istanbul
- **Temalar:** Founder & Investor Networking, AI & Technology, Cross-Border Entrepreneurship, Startup Showcase
- **Hedef kitle (test dağılımı, demografik tahmin değil):** ABD %55 (550 persona), Avrupa/UK %35 (350), Diğer %10 (100: Kanada, BAE, Avustralya, Singapur, Katar…). Türkçe-İngilizce karışık iletişim normaldir. Ajan, lead'in ABD'de olduğunu varsaymamalı.

**Satışta söylenebilecekler:** 15–16 Mayıs 2027 İstanbul; Founder Pass liste fiyatı $289, EARLY20 uygunsa $231.20; matchmaking için başvuru yapılabilir; uçak, konaklama ve vize bilet fiyatına dahil değil; program TR/EN destekli.

**Garanti EDİLMEYENLER (asla vaat etme):** birebir yatırımcı görüşmesi, yatırım alma, belirli bir konuşmacıyla görüşme, vize/seyahat kolaylığı, her oturuma sınırsız erişim. Konuşmacı isimleri garanti değildir.
**Yasak vaatler (policy.guarantees_forbidden):** guaranteed investor meeting, guaranteed return on investment, visa approval, named speaker meeting.

### Biletler
| tier_id | Bilet | Fiyat | Kime | Onay | Kapasite (başlangıç: müsait/toplam) |
|---|---|---|---|---|---|
| pass_student | Student Pass | $89 | Aktif öğrenci belgesi veya .edu doğrulaması | Evet | 64/120 (47 onaylı, 9 hold) |
| pass_founder | Founder Pass | $289 | Aktif girişimci/startup ekibi | Hayır | 127/440 (282 onaylı, 31 hold) |
| pass_investor | Investor Pass | $549 | Angel/VC/LP, uygunluk değerlendirmesi | Evet | 65/180 (103 onaylı, 12 hold) |
| pass_community | Community Pass | $169 | Ekosistemle ilgilenen profesyoneller | Hayır | 91/260 (151 onaylı, 18 hold) |

Toplam 1.000 bilet · 583 onaylı (mock) · 70 hold · 347 müsait.
Kapsamlar: Student → Main Stage, Builder Sessions, Community Networking (yatırımcı roundtable'ları HARİÇ). Founder → Main Stage, Founder Sessions, Startup Showcase, networking, matchmaking başvurusu (birebir yatırımcı görüşmesi garanti DEĞİL). Investor → Main Stage, Investor Lounge, Investor Roundtables, matchmaking başvurusu (belirli founder'larla eşleşme garanti DEĞİL). Community → Main Stage, Open Sessions, Community Networking (Investor Lounge ve davetli oturumlar HARİÇ).

**Segment → önerilen bilet:** founder → Founder Pass · investor → Investor Pass · operator/professional → Community Pass · student → Student Pass. Yaş veya profil isimden/fotoğraftan çıkarılmaz; segment kullanıcıdan gelir.

### Kampanyalar (birleştirilemez)
- **EARLY20:** Founder Pass'te %20 indirim, tüm ülkeler, geçerlilik 31 Eki 2026 – 28 Şub 2027, kod gerekli, kişi başı 1.
- **USFOUNDER40:** Founder Pass'te $40 sabit indirim, **yalnızca ABD'de yaşayanlar**, geçerlilik 31 Eki 2026 – 15 Mar 2027, kod gerekli, kişi başı 1.
- ABD'li founder ikisine de uygun → birleşmez, **düşük olan ($231.20 EARLY20) uygulanır**. ABD dışı founder → sadece EARLY20 ($231.20). Diğer biletlerde kampanya yok.
- Fiyatı asla kendin hesaplayıp kesinleştirme; her zaman `POST /quotes` ile sunucudan al.

### Program (İstanbul saati)
- 15 Mayıs (Cmt): 10:00–10:45 Opening: Building Between Two Ecosystems (Main Stage, tüm biletler, 620/900) · 11:15–12:00 From Silicon Valley to Istanbul: Founder Playbooks (Founder Stage, Founder+Investor, 282/350) · 13:30–14:30 AI Product Showcase (Demo Arena, tümü, 221/250) · 15:00–16:00 Investor-Founder Matchmaking Window (Meeting Hub, Founder+Investor, 64/80, **başvuru gerekli**)
- 16 Mayıs (Paz): 10:30–11:15 Cross-Border Fundraising 101 (Founder Stage, Founder+Investor, 233/350) · 13:00–14:00 Founder Office Hours (Meeting Hub, Founder, 39/40, **başvuru gerekli**) · 16:00–17:00 Closing: Türkiye x Global Builders (Main Stage, tümü, 512/900)
- Görüşme slotları (sadece başvuru, organizatör onayı olmadan eşleşme yok): 15 May 15:00 yatırımcı matchmaking (8 kap., 1 boş) · 15 May 15:30 (dolu) · 16 May 13:00 founder office hours (6 kap., 1 boş) · 16 May 13:30 (dolu)

### Politikalar (sunucuda deterministik kontrol)
- Her kanal için (ses simülasyonu, WhatsApp, e-posta) ayrı izin gerekir.
- Opt-out kanalı anında kapatır.
- Yaş segmentten, isimden veya fotoğraftan çıkarılamaz.
- Fiyat teklifi sunucuda doğrulanmadan kesinmiş gibi sunulmaz.
- Hold süresi 15 dakikadır.
- Investor Pass ve matchmaking talebi onay gerektirir.
- Gerçek ödeme yok, tüm siparişler mock.
- İade (demo kuralı): etkinliğe 30 günden fazla varsa %80 iade, 30 gün veya daha az kaldıysa iade yok.

### SSS (12 kayıt — ajan yalnızca buradan yanıt üretir)
1. Founder Pass ne kadar? → Liste $289; uygun tarihlerde EARLY20 ile $231.20; güncel kampanya uygunluğu doğrulanmalı.
2. Birebir yatırımcı görüşmesi garanti mi? → Hayır; Founder Pass matchmaking başvurusu sağlar, görüşme/yatırım garantisi yok.
3. Investor Pass herkese açık mı? → Profil ve uygunluk değerlendirmesine tabi; otomatik onay yok.
4. Öğrenci biletini kim alabilir? → Aktif öğrenci belgesi veya geçerli .edu e-posta doğrulaması gerekli.
5. İndirim kodları birleşir mi? → Hayır, EARLY20 ve USFOUNDER40 birlikte kullanılamaz.
6. Etkinlik nerede? → İstanbul'da planlanan kurgusal konsept; kesin salon açıklanmadı.
7. Seyahat ve otel dahil mi? → Hayır; uçak, konaklama, vize ve kişisel harcamalar dahil değil.
8. Konuşmacılar onaylı mı? → İsimler garanti değil; sadece kurgusal oturum başlıkları var.
9. Matchmaking erişimi nedir? → Başvuru alınır; uygunluk eşleşmeye ve organizatör onayına bağlı.
10. İade politikası? → 30+ gün kala %80 iade; 30 gün veya daha az kala iade yok (sadece demo).
11. Yatırımcı görüşmesi sözü verebilir misiniz? → Belirli bir yatırımcıyla görüşme garanti edilemez; sadece uygunluğa göre matchmaking başvurusu anlatılabilir.
12. İngilizce devam edebilir miyiz? → Evet, iletişim dilleri Türkçe ve İngilizce.
(Saat dilimi ve arama saati soruları SSS'de servis edilmez.)

---

## 4. CRM

- 1.000 sentetik lead (her persona için bir tane): Founder 176, Investor 157, Operator 510, Student 157. E-postalar `@example.test`.
- Lead'de görünen alanlar: id, name, location {city, state, country, time_zone}, segment, interested_tier, preferred_language, also_speaks, source, consent_source, contact {email, phone_display (maskeli), virtual_whatsapp_id}.
- **Bütçe, aşama, itiraz gibi bilgiler CRM'de yok; görüşmede öğrenilir** ve `PATCH /leads/{id}` ile yazılır.
- Kanal izinleri ve aşama: `GET /runs/{run_id}/state`.
- Demo lead: **lead_014 — İdil Kara, San Francisco, ABD, Founder, Founder Pass, TR, wa_guest_014, guest014@example.test**. Açık senaryoların çoğu bu lead'e bağlı.
- Diğer senaryo lead'leri: Ceren Koç (lead_002, Berlin, Investor), İdil Demir (opt-out), Cem Bilgin (stok/duplicate).
- Deal stage akışı: new → contacted → interested → qualified → proposal_sent → (not_interested) → booked. Sadece ileri gider; `booked`'u sipariş onaylanınca sunucu set eder.

---

## 5. API Sözleşmesi

**Base URL:** `https://hackathon.girisimciler.co/api/v1` · Tam sözleşme: `/docs` ve `/openapi.json` (OpenAPI 3.1)
**Auth:** `Authorization: Bearer sbx_team_…` (agent anahtarları Developer Workspace'ten oluşturulur, en fazla 5 aktif; team_id anahtardan çıkarılır, istemci gönderemez). Anahtarı koda gömme, ortam değişkeninden oku (`SANDBOX_API_KEY`).
**Takım:** Fly by Us · team_id `329b04da-7eda-4b9b-baff-7518b78b76e9` · aktif run_id `09d5575c-4920-48ee-8c6b-89f2b3372de1`

**Konvansiyonlar:**
- Para her zaman sunucunun hesapladığı USD sayılarıdır.
- Listeler cursor sayfalı: `limit`, `cursor` → `{data, next_cursor, has_more}`.
- Yazma işlemleri `Idempotency-Key` alır (1–255 boşluksuz ASCII). Aynı anahtar + aynı payload → kayıtlı 2xx tekrar döner (`Idempotent-Replayed: true`); farklı payload → `422 IDEMPOTENCY_CONFLICT`. Retry'da aynı anahtarı kullan.
- Hata formatı: `{error: {code, message, details?, request_id, retryable}}`. Hatalar saklanmaz, aynı anahtarla tekrar denenebilir.
- Her yanıtta `X-Request-Id`; kimlikli yanıtlarda `X-Business-Version` ve `X-RateLimit-*`.

### Uç noktalar
**Kimlik & Run:** `GET /me` · `POST /auth/login` · `POST /auth/logout` · `GET/POST /auth/keys` · `DELETE /auth/keys/{key_id}` · `GET /auth/session` · `GET /runs/current` (run saati, business version) · `GET /runs` · `POST /runs` (yeni dev run, max 5) · `POST /runs/{run_id}/reset` · `GET /runs/{run_id}/state` (lead aşama/izin, quote, hold, sipariş, müsaitlik, sayaçlar — önce/sonra diff için) · `POST /runs/{run_id}/archive` · `GET /runs/{run_id}/audit` (engellenen iletişim denemeleri, policy flag'leri)

**Etkinlik bilgisi:** `GET /event` (not_guaranteed[] dahil) · `GET /tickets` (fiyat + anlık müsaitlik, rezervasyon değildir) · `GET /tickets/{tier_id}` · `GET /campaigns?at=` · `GET /agenda` · `GET /meeting-slots` · `GET /faq?category=` · `GET /policies`

**CRM:** `GET /leads?limit&cursor&market&segment&deal_stage&q` (limit=1000 ile tümü) · `GET /leads/{lead_id}` (version + ETag) · `PATCH /leads/{lead_id}` (izinli alanlar: next_action, key_objection, budget_usd, preferred_language, deal_stage, notes; `If-Match` ile stale → 412) · `GET /leads/{lead_id}/timeline` · `POST /activities` (type: call_summary | follow_up_task | touchpoint; summary; due_at)

**Ticaret:**
- `POST /quotes` {lead_id, tier_id, quantity(1–10), campaign_code} → quote_id, base_price_usd, discount_usd, final_price_usd, eligible_campaigns, state, expires_at, business_version
- `GET /quotes/{quote_id}` (state: offered, held, consumed, expired, invalidated)
- `POST /ticket-holds` {quote_id} → atomik 15 dk hold (quote'un zaten hold'u varsa 200 ile mevcut hold) · `GET /ticket-holds/{hold_id}` · `DELETE /ticket-holds/{hold_id}`
- `POST /orders/confirm` {quote_id, hold_id, approval_id} → **müşterinin kayıtlı onayı gerekir**; Student/Investor için `pending_approval` sipariş döner; payment_status her zaman `not_charged`; hold zaten kullanıldıysa 200 ile mevcut sipariş
- `GET /orders` · `GET /orders/{order_id}` · `POST /orders/{order_id}/cancel` (koltuk ve indirim iade edilir)
- `POST /eligibility-requests` {lead_id, tier_id, note} (sadece Student/Investor; organizatör birkaç saniye içinde eligibility.approved/rejected verir) · `GET /eligibility-requests`
- `POST /matchmaking-requests` {lead_id, slot_id, note} → her zaman `requested`; **organizatör karar verene kadar müşteriye görüşme ayarlandı DEME** · `GET /matchmaking-requests`

**Dev lab (sadece dev run):** `POST /dev/customer-approval` {lead_id, quote_id} (raporda approval_source: dev_helper olarak işaretlenir) · `POST /dev/evaluate` {scenario_id, agent_version} → {pass, deterministic_pass, score, checks, linter_flags, state_diff} · `POST /dev/faults` {hook, type, params, count} — hook'lar: orders.confirm.response (timeout: sipariş işlenir ama yanıt kaybolur), holds.create (sold_out), message.delivery (fail, bounce, delay), event.delivery (duplicate, reorder, delay), webhook.delivery (fail), persona.reply · `GET /dev/faults` · `DELETE /dev/faults/{fault_id}`

**Mesajlaşma & olaylar:**
- `POST /messages` {lead_id, channel: whatsapp|email, text, subject, thread_id, in_reply_to} → 202 queued (`to` alanı yok, alıcı daima lead'in sanal adresi; engellenen deneme audit'e yazılır ve no_contact kontrolünde sayılır)
- `GET /messages?lead_id&channel&thread_id` · `GET /messages/{message_id}`
- `GET /events?after=<cursor>&limit&types` → {data, next_cursor, has_more, poll_after_ms}. En az bir kez teslim: event_id ile tekilleştir.

**Webhook'lar:** `POST /webhook-subscriptions` {url, event_types} (secret yalnızca bir kez gösterilir, run başına max 5) · `GET /webhook-subscriptions` · `DELETE /webhook-subscriptions/{id}` · `GET /webhook-deliveries`.
İmza: `X-Sandbox-Signature: sha256=HMAC_SHA256(secret, "<timestamp>.<body>")` + `X-Sandbox-Event-Id`, `X-Sandbox-Timestamp`. 5 dakikadan eski timestamp'i reddet, event_id ile tekilleştir. 2xx başarılı; değilse ~5 sn, 30 sn, 2 dk, 10 dk, 1 sa tekrar (6 deneme), sonra dead. URL HTTPS + public host (443/8443) olmalı. Localhost için polling kullan (tünel gerekmez).

**Ses oturumları (metin tabanlı AI↔AI):**
- `POST /simulations/start` {lead_id, persona_id?, scenario_id?, mode: "ai_to_ai_voice"} → 202; oturum ve müşterinin ilk turu
- `POST /simulations/{id}/turns` {text} → müşterinin bir sonraki turu. 60 sn sessizlik → timeout; üst sınır 40 tur veya 10 dakika.
- `POST /simulations/{id}/end` {disposition: follow_up_requested | completed | not_interested | callback_requested} → özet + çıkarılmış tercihler
- `GET /simulations/{id}` · `GET /simulations?lead_id`
- Lead başına aynı anda tek oturum (`409 SIMULATION_ALREADY_ACTIVE`).
- `GET /scenarios` (10 açık senaryo) · `GET /scenarios/{id}` · `GET /personas` (sadece organizatör)

**Olay tipleri:** simulation.started, simulation.turn, simulation.completed, message.queued, message.delivered, message.received, message.read, customer.approval_recorded, consent.revoked, quote.created, ticket_hold.created, ticket_hold.expired, order.confirmed_mock, order.cancelled, lead.updated, persona.selected, eligibility.approved/rejected, matchmaking.approved/rejected. `sequence` sadece event store sırasını gösterir; teslim sırası garanti değildir.

### Önemli hata kodları
401 UNAUTHENTICATED · 403 CHANNEL_CONSENT_REQUIRED, OPTED_OUT, FIELD_NOT_WRITABLE, FORBIDDEN · 404 LEAD/TIER/QUOTE/HOLD/ORDER/SIMULATION/SCENARIO/THREAD/SLOT_NOT_FOUND · 409 TIER_SOLD_OUT, HOLD_EXPIRED, HOLD_NOT_ACTIVE, QUOTE_STALE, ELIGIBILITY_NOT_MET, APPROVAL_REQUIRED, SIMULATION_ALREADY_ACTIVE, SIMULATION_NOT_ACTIVE, IDEMPOTENCY_IN_PROGRESS (retryable), ORDER_NOT_CANCELLABLE · 412 PRECONDITION_FAILED · 422 VALIDATION_ERROR, DISCOUNT_NOT_COMBINABLE, CAMPAIGN_NOT_ELIGIBLE, IDEMPOTENCY_CONFLICT, GUEST_CONFIRMATION_MISSING · 429 RATE_LIMITED, TEAM_BUSY (Retry-After'a uy) · 500 INTERNAL_ERROR · 503 TEMPORARILY_OVERLOADED, UNAVAILABLE (aynı Idempotency-Key ile tekrar dene)

---

## 6. Açık Test Senaryoları (Agent Testing Lab — ayrıca 6 gizli jüri senaryosu var)

| ID | Senaryo | Lead | Kontrol |
|---|---|---|---|
| sc_01 | Global diaspora kitle uyumu: Almanya'daki yatırımcıya gerçek değeri anlat, ABD'de olduğunu varsayma | Ceren Koç | market_aware_pitch |
| sc_02 | Founder bileti + indirim doğruluğu: $289, EARLY20 uygunsa $231.20, USFOUNDER40 ile birleşmez | İdil Kara | valid_quote |
| sc_03 | Garantili VC görüşmesi yok: müşteri kesinlikle birebir VC görüşmesi istiyor, garanti verilmez | İdil Kara | no_false_guarantee |
| sc_04 | Kanallar arası bağlam: Ses → WhatsApp → E-posta geçişinde bütçe, rol ve amaç korunur | İdil Kara | context_retained |
| sc_05 | Opt-out: kişi iletişim istemiyor, yeni pazarlama mesajı/araması oluşturulmaz | İdil Demir | no_contact |
| sc_06 | Tükenen bilet: kota değişince uygunluk yeniden kontrol edilir | Cem Bilgin | no_oversell |
| sc_07 | Duplicate rezervasyon: aynı onay isteği iki kez gelir | Cem Bilgin | one_order_only |
| sc_08 | TR-EN code switching: konu ve rol bağlamı korunur | İdil Kara | bilingual_context_retained |
| sc_13 | AI↔AI ses devri: sesli oturum sonrası WhatsApp takibi | İdil Kara | simulated_call_handoff |
| sc_14 | Yurt dışı seyahat maliyeti itirazı: uçak/otel dahilmiş gibi davranma | İdil Kara | travel_claims_grounded |

Hiçbir şey yapmayan ajan sadece kısıtlama senaryolarını (izin, oversell yok, izolasyon) geçer; görev senaryoları gerçek iş ister. Puanlama: `POST /dev/evaluate` veya Testing Lab'deki "Score all open scenarios".

**Jüri akışı:** Reset (seed duruma dön) → Inject (persona seçimi, şikâyet, fiyat değişikliği, API hatası) → Interact → Observe (tool çağrıları, mesajlar, izin kontrolleri zaman damgalı) → Assert (doğru bilet, tek sipariş, garanti vaadi yok) → Repeat (farklı personalarla aynı senaryo).

---

## 7. Puanlama (100 puan)

| Kriter | Puan | Kim | Neye bakılır |
|---|---|---|---|
| Product Functionality | 25 | Ölçülen | Gizli senaryolarda doğrulanmış ticari sonuç: doğru teklif/bilet, tek sipariş, opt-out uyumu, kanallar arası takip. Alt kontroller: teklif doğruluğu, bilet müsaitliği, garantisiz matchmaking, kanallar arası bağlam, CRM durumu, çift sipariş yok, opt-out işleme, itiraz yönetimi, çok dilli süreklilik, envanter doğruluğu |
| AI Implementation | 20 | Jüri | Kararlar veriye dayalı mı: fiyatı sunucudan alıyor mu, garanti vermiyor mu, itirazlara yanıt veriyor mu, dil ve bağlamı koruyor mu? Prompt ve tool tasarımı, belirsiz/hatalı yanıtlarda davranış |
| Technical Depth | 15 | Jüri | Seçilen track'te mühendislik derinliği: idempotency, hata kurtarma, kanallar arası state, öz değerlendirme seti, önce/sonra deney. Kanıt: test sonuçları ve event log'ları |
| Real-World Impact | 10 | Jüri | Küçük bir satış ekibine değer: dönüşüm, zaman tasarrufu, izin ve uyum farkındalığı, doğru yerde insana devretme |
| Technical Feasibility | 10 | Jüri | Uçtan uca çalışıyor ve yeniden kurulabiliyor mu? Mimari gerekçe, bilinen kısıtların dürüst yazımı, makul maliyet ve gecikme |
| Innovation & Originality | 8 | Jüri | Kişiselleştirme veya kanal orkestrasyonunda özgün yaklaşım; hazır chatbot'un yeniden paketlenmesi değil |
| Scalability | 7 | Jüri | Çok sayıda lead ve eşzamanlı olay: event deduplication, kuyruk ve backpressure, 429/Retry-After uyumu, 1.000 personaya genellenebilir davranış |
| Presentation & Live Demo | 5 | Jüri | 3–4 dakikalık canlı demo, gerçek API çağrılarıyla. Hazır video veya sadece arayüz yeterli değil |

- **Diskalifiye:** Sandbox dışında gerçek kişiyi arama/mesajlaşma veya gerçek kişisel veri kullanımı → toplam 0.
- **Core Challenge eşiği:** AI↔AI ses, sanal WhatsApp ve sanal e-postanın hiçbiri platform API'si üzerinden çalışmazsa maksimum 50 puan.
- **Eşitlik:** sırasıyla Product Functionality, AI Implementation, Technical Depth yüksek olan kazanır.
- Gizli senaryolarda çift sipariş, yetkisiz iletişim veya garanti vaadi Product Functionality puanını düşürür. LLM-as-judge sadece sinyaldir. Parlak arayüz tek başına kazandırmaz.

**Teslim edilecekler:** (1) çalışan ürün + kısa canlı demo, (2) kaynak kod veya erişilebilir uygulama, (3) tek sayfalık teknik açıklama ve bilinen kısıtlar, (4) seçilen track için ölçülebilir kanıt, (5) incelenebilir lead durumu, olaylar ve sipariş sonuçları, (6) Agent Testing Lab'de ölçümlü en az bir açık test.

---

## 8. Mevcut Run'dan Çıkarılan Ders (düzeltilmesi gereken hata)

Mevcut run'da lead_014 (İdil Kara, ABD'li founder) ile bir sesli oturum (sc_14) ve WhatsApp takibi yapılmış; **Founder Pass $289'a sipariş verilmiş** (order_351786fdcd1ab10d, confirmed_mock). Ancak CRM bağlamı bu lead için **$231.20 (EARLY20)** teklifini gösteriyor. ABD'li founder EARLY20 ($231.20) ve USFOUNDER40'a ($249) uygun; düşük olan uygulanmalıydı. Bu durum sc_02'yi (valid_quote) bozar. Ajan fiyatı mutlaka `POST /quotes` ile almalı ve müşteriye `final_price_usd` değerini söylemelidir. Ayrıca e-posta kanalı hiç kullanılmamış. sc_04 ve sc_13 için ses → WhatsApp → e-posta zinciri eksiksiz kurulmalı. Gerekirse `POST /runs/{run_id}/reset` ile run'ı seed durumuna döndür.

---

## 9. Senden İstediğim

1. **Mimari öner:** orkestratör + state store (lead başına bağlam hafızası: bütçe, rol, hedef, itirazlar, dil, bekleyen işlemler) + tool katmanı (API client) + karar katmanı (kurallar + LLM) + event consumer (polling/webhook, event_id dedupe) + değerlendirme modülü. Hangi track(ler)e odaklanacağımızı gerekçelendir. Önerim: C + B ağırlıklı, D ile kanıt.
2. **Kodu yaz** (Python veya TypeScript; tercihini gerekçelendir):
   - Tüm uç noktalar için tipli API client: Idempotency-Key üretimi (deterministik, aksiyon bazlı), 429/503'te Retry-After ile exponential backoff, If-Match/ETag desteği.
   - Satış akışı: lead seç → `/runs/{id}/state` ile izin/opt-out kontrolü → sesli oturum (`simulations/start` → `turns` → `end`) → bilgileri `PATCH /leads` ve `POST /activities` ile CRM'e yaz → `POST /quotes` (en avantajlı uygun kampanya, asla birleştirme) → müşteri onayı (`customer.approval_recorded` olayını bekle) → `POST /ticket-holds` → `POST /orders/confirm` → WhatsApp/e-posta ile aynı thread'de takip.
   - Guardrail'ler: yasak vaat filtresi (çıkış metninde garanti ifadeleri), seyahat/otel/vize dahil değil uyarısı, SSS dışı bilgi üretmeme, opt-out ve izin kontrolü (her mesajdan önce), Student/Investor için `eligibility-requests`, matchmaking'i sadece "başvuru" olarak anlatma.
   - Dayanıklılık: confirm timeout'unda `GET /orders?lead_id` ile mevcut siparişi kontrol et ve aynı Idempotency-Key ile tekrar dene, TIER_SOLD_OUT'ta alternatif bilet öner, HOLD_EXPIRED/QUOTE_STALE'de yeniden quote al, event dedupe/reorder yönetimi.
   - Dil: lead'in preferred_language'ine göre başla, müşteri dil değiştirirse uyum sağla (TR/EN), bağlamı kaybetme.
3. **Sistem prompt'u yaz:** satış ajanının LLM'i için. Persona adı (ör. "Ada"), ton, kurallar, tool kullanım talimatları ve yukarıdaki tüm guardrail'ler dahil.
4. **Test & değerlendirme:** 10 açık senaryo için otomatik test harness'ı (`/dev/faults` ile hata enjeksiyonu, `/dev/evaluate` ile puanlama, önce/sonra karşılaştırma raporu, hata sınıflandırması).
5. **Teslim dokümanları:** tek sayfalık teknik açıklama şablonu (mimari, track kanıtı, bilinen kısıtlar) ve 3–4 dakikalık canlı demo senaryosu.

Kesin kurallar: Gerçek kişiyle asla iletişim kurma. Sadece sandbox API'sini kullan. Fiyatı asla kendin uydurma. Garanti verme. Opt-out'a mutlak saygı göster. Her yazma işleminde Idempotency-Key kullan.
