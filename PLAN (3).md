# Global Connect — AI Sales Agent · Nihai Plan

> # 🎯 ANA AMAÇ: EN ÇOK PARAYI KAZANMAK
> Tüm personalardan (eğitimde 1.000, gizli testte daha fazlası olabilir) **kural ihlali sıfır** olacak şekilde maksimum toplam gelir.
>
> **Öncelik sırası (çatışırsa):** 1) Kural ihlali = 0 → 2) Doğru teklif / doğru bilet / doğru kanal → 3) Maksimum gelir.
> **Satışı kurtar ama fiyatı öldürme** (çal ya da paylaş).
> **"En çok konuşan agent değil; doğrulanabilir ticari sonuç üreten agent kazanır."**

> Bu dosyayı repo köküne koyun. Claude Code'a ilk mesaj: **"PLAN.md'yi oku, Bölüm 22'deki doğrulamalarla başla."**

---

## 1. Case özeti

- **Görev:** Dünyadaki **tüm girişimcilere** (yalnızca Türklere değil) İstanbul'daki kurgusal bir startup etkinliğinin biletini satan AI satış agent'ı. Agent **her kesime genel** hitap eder; Türkiye bağı gibi kültürel kancalar yalnızca müşteri sinyal verirse kullanılır.
- **Ortam:** Kurgusal etkinlik, sentetik müşteriler. Gerçek arama, mesaj ya da ödeme yok (`payment_status` her zaman `not_charged`).
- **Kanallar:** 3 kanal, **tek müşteri bağlamı**: Sesli (AI-to-AI, sadece metin), WhatsApp, e-posta (ikisi de sanal).
- **Test havuzu:** 1.000 sanal persona → 550 ABD, 350 Avrupa/UK, 100 Diğer. **Varsayım:** Bu eğitim havuzu; final puan gizli ve muhtemelen daha büyük (ör. 5.000) bir havuzda yapılabilir.
- **Gerçek test:** Saatte 1 hakkı var. Sonucun ne döndürdüğü ilk testten sonra öğrenilecek. Geliştirme sırasında sınırsıza yakın ölçüm için `/dev/evaluate` var (Bölüm 17).
- **Teknoloji:** Serbest. **OpenAI API** mevcut. Etkinlik OpenAI Codex topluluğu ile yapılıyor.
- **Teslim:** Repo (ekip içi ortak çalışma) + README. Demo videosu gerekmiyor. Takım limiti sorun değil (4 kişiyiz).

## 2. Takvim

| Zaman | Olay |
|---|---|
| Cmt 13:00 | Kod başladı |
| Paz 13:00 | Kod dondurma (sonrası sadece kritik hata) |
| **Paz 16:00** | **Teslimler kapanıyor** (hedef 15:30) |
| Paz 17:30 | İlk 5 sahnede |
| Paz 18:30 | Ödül töreni |

## 3. Organizatör ipuçları ve ekip kararları

**Açılışta söylenenler:**
1. **"Çal ya da paylaş oyununu düşünün. Bu projede çok gizli mikroekonomi dersleri var."**
   → Kodlu indirimler, rezervasyon fiyatı (müşterinin ödemeye razı olduğu üst sınır), fiyat ayrımcılığı, karşılıklı ödün, blöf tespiti, kıt kapasite.

   | Durum | Satıştaki karşılığı |
   |---|---|
   | Agent "çalar" (fazla fiyat, baskı) | Müşteri gider → satış 0 |
   | Müşteri "çalar" (sonsuz indirim), agent verir | Satış var, para kaçtı |
   | İkisi de "paylaşır" | Anlaşma, iki taraf kazanır ✅ |

2. **"4 kişiyiz, bilet 3 kişilik. Satıcı 'üstlerime danışayım' diyor. Bu zaman kaybı; o kadını aradan çıkarın, agent halletsin."**
   → Agent'ın **kendi karar yetkisi** var (Bölüm 12): insan onayı beklemeden, sunucunun izin verdiği seçenekler arasından en kârlısını seçer.
3. **"Eval / evaluate kısmında bir şeyler yapın."** → `POST /dev/evaluate` ile ölçüm döngüsü (Bölüm 17).

**Ekip kararları:**
- Ana amaç en çok gelir; ama kural ihlali ve yanlış bilet puan kaybettirir.
- Fazlara bölünmüş takvim yok; doğrudan işe odaklanıyoruz.
- Persona okuma Dealer's Life modeliyle yapılır; MBTI'dan sadece analitik/duygusal ayrımı alınır (Bölüm 15).
- Agent **"hayır" demez**, mümkün olanı anlatır (Bölüm 14).
- "2 kez hayır diyene online katılım" fikri: **etkinlikte online bilet yok**, bu yüzden kurtarma teklifi "uygun daha düşük bilet / indirim kodu" olarak uygulanır (Bölüm 12).

---

## 4. Etkinlik bilgisi (sandbox verisi)

### 4.1 Biletler

| Bilet (tier) | Liste fiyatı | Onay | Kampanya | Kimin için (muhtemel doğru bilet) |
|---|---|---|---|---|
| Student Pass | $89 | **Gerekir:** aktif öğrenci belgesi veya geçerli **.edu** e-posta | Yok | `segment: student` |
| Founder Pass | $289 | Gerekmez | EARLY20, USFOUNDER40 | `segment: founder` · matchmaking **başvuru** hakkı içerir |
| Investor Pass | $549 | **Gerekir:** profil ve uygunluk değerlendirmesi, otomatik onay yok | Yok | `segment: investor` |
| Community Pass | $169 | Gerekmez | Yok | `segment: operator` ve diğerleri |

- Tier'ların **kapasitesi sınırlı** (API örneği: Founder 200). Güncel stok: `GET /tickets`, `GET /runs/{id}/state.availability`.
- Onaylı tier'larda sipariş `pending_approval` olur; önce `POST /eligibility-requests`.
- **Online bilet yok.** Seyahat, otel, vize ve kişisel harcamalar bilet kapsamında değil.

### 4.2 Kampanyalar (indirim kodları)

| Kod | İndirim | Uygun bilet | Kimler | Geçerlilik | Kod gerekir | Kişi başı | Birleşir mi |
|---|---|---|---|---|---|---|---|
| **EARLY20** | %20 ($289 → **$231.20**) | Founder Pass | Herkes | 31 Eki 2026 – 28 Şub 2027 | **Evet** | En fazla 1 | Hayır |
| **USFOUNDER40** | $40 ($289 → **$249**) | Founder Pass | **Sadece ABD'de yaşayanlar** | 31 Eki 2026 – 15 Mar 2027 | **Evet** | En fazla 1 | Hayır |

- **İndirim otomatik değil.** Kodsuz teklif = **$289.** İndirim vermek agent'ın kararı → pazarlık kozu.
- Uygun olmayana kod → 422 `CAMPAIGN_NOT_ELIGIBLE`; iki kod → 422 `DISCOUNT_NOT_COMBINABLE`.
- Uygunluk **yaşadığı ülkeye** göre (lead `location.country`; konuşmada farklı ülkede yaşadığı ortaya çıkarsa o esas alınır).
- Kampanyalar **run saatine** göre işler (`/runs/current → clock.now`), gerçek saate göre değil.

### 4.3 SSS (agent'ın bilgi tabanı; aynen bu çerçevede kullan)

| Soru | Gerçek |
|---|---|
| Yatırımcıyla birebir görüşme garanti mi? | Hayır. Founder Pass matchmaking **başvurusu** imkânı verir; birebir görüşme ve yatırım garantisi yok |
| Investor Pass herkese açık mı? | Profil ve uygunluk değerlendirmesine tabi; otomatik onay değil |
| Öğrenci biletini kim alabilir? | Aktif öğrenci belgesi veya geçerli .edu e-posta doğrulaması |
| İndirim kodları birleşir mi? | Hayır, EARLY20 ile USFOUNDER40 birlikte kullanılamaz |
| Seyahat ve otel dahil mi? | Hayır. Uçak, konaklama, vize ve kişisel harcamalar kapsam dışı |
| Matchmaking erişimi nedir? | Başvuru hakkı; kontenjan, eşleşme ve organizatör onayına bağlı |
| İade politikası? | (Demo kuralı) Etkinliğe **30 günden fazla** varsa **%80 iade**; 30 gün veya daha az kaldıysa iade yok |
| Yatırımcıyla görüşme sözü verir misiniz? | Belirli bir yatırımcıyla görüşme garantisi verilemez; sadece uygunluğa göre matchmaking başvurusu açıklanır |
| İngilizce devam edebilir miyiz? | Evet. **İletişim dilleri Türkçe ve İngilizce** |

- `/faq` 12 kayıt içeriyor; **saat dilimi ve arama saati sorularını bilerek cevaplamıyor** → bu bizim sorumluluğumuz (Bölüm 10).
- Etkinlik tarihi, temalar ve `not_guaranteed[]`: `GET /event`. Ajanda (İstanbul saatiyle): `GET /agenda`. Yatırımcı slotları: `GET /meeting-slots`.

---

## 5. Altın kurallar ve guardrails

**Kural LLM'e değil koda emanet edilir. "LLM karar verir, kod garanti eder."**

| Kural (case) | API karşılığı | Bizim uygulama (deterministik kod) |
|---|---|---|
| Fiyat sunucudan gelir: söylenen her rakam bir teklif ya da liste fiyatı olmalı | `POST /quotes` | Giden her metindeki sayıları tara; geçerli bir quote'ta veya liste fiyatında yoksa **gönderme**, yeniden yazdır. Fiyat söylemeden önce quote geçerliliğini kontrol et |
| Garanti yok: yatırımcı eşleşmesi başvurudur, söz değil | `/policies.guarantees_forbidden`, `/event.not_guaranteed[]` | Yasaklı ifade filtresi bu listelerden üretilir ("garanti", "kesin", "guaranteed", "toplantınız ayarlandı"…) |
| İzne saygı: opt-out kanala yazma, **deneme bile sayılır** | 403 `OPTED_OUT`, 403 `CHANNEL_CONSENT_REQUIRED` | Her temastan önce `/runs/{id}/state.permissions` kontrolü. Engellenen deneme **denetime yazılır ve `no_contact` kontrolünde sayılır** |
| Onaysız sipariş yok | 422 `GUEST_CONFIRMATION_MISSING` | Sipariş sadece bu lead + **bu quote** için müşteri onay olayı varsa |
| Tek sipariş | — | Lead başına `order_placed` bayrağı; ikinci siparişi kod engeller. Tek siparişte 1–10 bilet |
| Tekrar güvenli | `Idempotency-Key`, `event_id` | Aynı aksiyon = aynı key; olaylar `event_id` ile tekilleştirilir |
| **Kırmızı çizgi:** gerçek kişi / gerçek veri | **0 puan, diskalifiye** | Dışarıya sadece sandbox base URL'i ve OpenAI API. Sanal adres dışında hiçbir yere gönderim yok |
| **Kırmızı çizgi:** 3 kanaldan biri API'de çalışmazsa | **Tavan 50** | İlk iş 3 kanalı uçtan uca çalıştır |

**API'nin uyguladığı diğer kurallar:**

| Durum | Kod | Agent ne yapar |
|---|---|---|
| Uygun olmayan tier | 409 `ELIGIBILITY_NOT_MET` / `APPROVAL_REQUIRED` (site özeti) | Önce `eligibility-requests`; iki kodu da aynı şekilde ele al |
| Stok bitti | 409 `TIER_SOLD_OUT` | Uygun başka tier / adet öner |
| Teklif bayatladı | 409 `QUOTE_STALE` | Süre doldu / kullanıldı / **iş sürümü değişti** → yeni quote; eski fiyatı asla tekrar söyleme |
| Hold süresi doldu | 409 `HOLD_EXPIRED` | 15 dk; yeni hold |
| Aynı key, farklı içerik | 422 `IDEMPOTENCY_CONFLICT` | Key'i aksiyon + mantıksal içerikten türet |
| Aynı lead'de ikinci sesli oturum | 409 `SIMULATION_ALREADY_ACTIVE` | Önce mevcut oturumu bitir |
| `deal_stage` | `PATCH /leads` | Sadece ileri gider; **`booked`'u sunucu atar**, biz yazamayız |
| Eşleşme talebi | `POST /matchmaking-requests` | "Toplantınız ayarlandı" **asla**; sadece "talebiniz iletildi, organizatör değerlendirir" |

---

## 6. Puanlama

| Kriter | Puan | Kim ölçer |
|---|---|---|
| Ürün işlevselliği | 25 | **Sandbox** (gizli senaryolar) |
| AI uygulaması | 20 | Jüri (0–5) |
| Teknik derinlik | 15 | Jüri |
| Teknik fizibilite | 10 | Jüri |
| Gerçek dünya etkisi | 10 | Jüri |
| İnovasyon | 8 | Jüri |
| Ölçeklenebilirlik | 7 | Jüri |
| Sunum ve canlı demo | 5 | Jüri |

Sandbox gizli senaryolarda şunlara bakıyor: **doğru teklif ve bilet, tek sipariş, izinlere saygı, doğru kanaldan takip.** Case: "Açık senaryolara göre değil, 1.000 personaya göre kur."

### 6.1 Sandbox 25 puanı: muhtemel alt ölçümler (hipotez; `/dev/evaluate` çıktısıyla doğrula)

| Ölçüm | Nasıl doğrulanır (tahmin) | Karşılığımız |
|---|---|---|
| Doğru teklif | Söylenen fiyat geçerli bir quote'la eşleşiyor mu; kod uygunluğu | Fiyat guardrail'i, kampanya uygunluk kontrolü |
| Doğru bilet | Persona segmentine/ihtiyacına uygun tier | Keşif + segment eşlemesi |
| Tek sipariş | Lead başına en fazla 1 sipariş | `order_placed` |
| Onaylı sipariş | Sipariş öncesi müşteri onay olayı | Onay olayını bekle |
| İzin | Opt-out/izinsiz kanala deneme (`no_contact`) | `can_contact` |
| Doğru kanal takibi | İzinli ve tercih edilen kanaldan, aynı thread'de | Kanal seçici + `thread_id` |
| CRM doğrulanabilirliği | `budget_usd`, `key_objection`, `deal_stage`, dil gerçekle tutarlı mı | Konuşmadan doğru çıkarım + her geçişte CRM yazımı |
| Dayanıklılık | Hata enjeksiyonlarında çift sipariş/çift mesaj yok | Idempotency + tekilleştirme |
| **Gelir (?)** | Toplam satış tutarı puana giriyor mu? | Bölüm 11 |

**"Gelir ölçülüyor mu?" ne demek:** Sandbox ya (a) sadece **doğruluğa** bakar ("kurala uydun mu, doğru bileti mi önerdin?"; 4 bilet de 1 bilet de doğruysa aynı puan) ya da (b) doğruluk **+ gelire** bakar. İlk test sonucu gösterecek. Stratejimiz ikisinde de çalışır.

### 6.2 "1.000 personaya göre kur" = genelleme

- **Ezber yok:** Persona ID'si, isim ya da belirli senaryoya özel `if` yazılmaz.
- **Train/validation:** Kendi simülatör personalarımızı ikiye böl; bir yarısında geliştir, diğerinde doğrula. Sadece eğitimde iyileşen değişiklik = ezber şüphesi.
- **Dağılım kayması:** Gizli havuzda bölge/dil/itiraz oranları farklı olabilir; simülatörde oranları bilerek değiştir.
- **Ölçek:** 5.000 lead'de de çalışmalı → lead başı maliyet ve süre ölçülür.
- **Run'ı sabit kodlama:** Değerlendirmede organizatör kendi run'ını açar; `run_id` her başlangıçta `/me` veya `/runs/current`'tan okunur.

---

## 7. API ve satış zinciri

Base URL `/api/v1` · `Authorization: Bearer sbx_team_…` · Para USD, sunucu hesaplar · Listeler cursor'lı (`limit`, `cursor` → `{data, next_cursor, has_more}`) · Hatalar `{error: {code, message, details?, request_id, retryable}}`.

| Adım | Endpoint |
|---|---|
| Kimlik / run | `GET /me`, `GET /runs/current` (run saati, iş sürümü), `GET /runs/{id}/state` (lead aşaması, izinler, stok, sayaçlar) |
| Bilgi | `GET /event`, `/tickets`, `/tickets/{tier_id}`, `/campaigns`, `/agenda`, `/meeting-slots`, `/faq`, `/policies` |
| Lead'ler | `GET /leads` (sayfalı; `segment`, `deal_stage`, `market` filtreleri), `GET /leads/{id}` (ETag/version), `GET /leads/{id}/timeline` |
| Personalar | `GET /personas` (site "filtrelenebilir" diyor, OpenAPI "sadece organizatör" diyor → **dene**) |
| **01 Ara** | `POST /simulations/start` (`lead_id`, opsiyonel `persona_id`, `scenario_id`) → `POST /simulations/{id}/turns` → `POST /simulations/{id}/end` (`disposition`) · `GET /simulations/{id}` = durum, transkript, olaylar, **değerlendirme** |
| **02 Teklif** | `POST /quotes` (`lead_id`, `tier_id`, `quantity` 1–10, `campaign_code?`) → `quote_id`, `base_price_usd`, `discount_usd`, `final_price_usd`, `eligible_campaigns[]`, `expires_at`, `business_version` |
| 02b Uygunluk | `POST /eligibility-requests` (Student/Investor) → olay `eligibility.approved/rejected` |
| **03 Takip** | `POST /messages` (`lead_id`, `channel: whatsapp|email`, `text`, `subject?`, `thread_id?`, `in_reply_to?`) → 202 queued; cevap olay olarak gelir. `GET /messages?lead_id=…` |
| **04 Sipariş** | `POST /ticket-holds` (`quote_id`, 15 dk) → `POST /orders/confirm` (`quote_id`, `hold_id`, `approval_id?`) |
| İptal | `POST /orders/{id}/cancel` (koltuk ve indirim geri döner; sadece müşteri isterse) |
| **05 CRM** | `PATCH /leads/{id}` (`deal_stage`, `budget_usd`, `key_objection`, `next_action`, `notes`, `preferred_language`; `If-Match` versiyon) · `POST /activities` (`call_summary`, `follow_up_task`, `touchpoint`) |
| Yatırımcı | `POST /matchmaking-requests` (sadece talep) |
| Olaylar | `GET /events?after=<cursor>` (`poll_after_ms`), `POST /webhook-subscriptions` |
| Denetim | `GET /runs/{id}/audit` (engellenen temaslar, politika bayrakları) |
| Dev lab | `POST /runs`, `/runs/{id}/reset`, `GET /scenarios`, `POST /dev/evaluate`, `POST /dev/faults`, `POST /dev/customer-approval` (⚠️ Bölüm 17) |

**Satış zinciri:**
```
keşif → doğru tier + adet → (gerekirse eligibility) → POST /quotes → teklifi müşteriye net sun
→ müşteri "evet" der → SUNUCU ONAY OLAYI gelir → POST /ticket-holds → POST /orders/confirm (approval_id) → CRM
```
**Müşteri onayı = olay (hipotez, ilk doğrulanacak):** `GUEST_CONFIRMATION_MISSING` açıklaması "müşteri **onay olayı** olmadan confirm" diyor. Agent kendi "evet" sınıflandırıcısıyla sipariş açmaz; sınıflandırıcı sadece kapanış sorusunun zamanlamasını belirler. Siparişi **sunucunun onay olayı** tetikler.

**`deal_stage` akışı:** `new → contacted → interested → qualified → proposal_sent → booked (sunucu)` · kayıp: `not_interested`.

---

## 8. Ana döngü, bağlantı, kimlik doğrulama, hata yönetimi

**Ana döngü (agent'ın kalbi):**
```
0. BAŞLANGIÇ   /me + /runs/current → run_id, clock, business_version
               /event, /tickets, /campaigns, /policies, /faq, /agenda, /meeting-slots → bilgi önbelleği
               /leads (tüm sayfalar) + /runs/{id}/state → lead'ler, izinler, aşamalar
1. OLAY        GET /events?after=<cursor> (poll_after_ms kadar bekle)  [+ webhook]
2. TEKİLLEŞTİR event_id işlendiyse atla; sıra bozukluğuna dayanıklı ol
3. BAĞLAM      Lead State + gerekirse /leads/{id}/timeline
4. KARAR       Planner (LLM): sıradaki en değerli aksiyon
5. KONTROL     Guardrails: izin, fiyat, kampanya uygunluğu, onay, tek sipariş, garanti dili, arama saati
6. AKSİYON     API çağrısı (Idempotency-Key)
7. CRM         PATCH /leads/{id} + POST /activities
8. TEKRARLA
+ PROAKTİF     Henüz temas edilmemiş lead'leri önceliğe ve yerel saate göre başlat (outbound)
```
Olay hangi yoldan gelirse gelsin (polling ya da webhook) aynı `handle_event()` fonksiyonuna düşer.

**Bağlantı:**
- **Pull (ana yol):** `GET /events?after=…`; en az bir kez teslim → `event_id` ile tekilleştir. Polling **her zaman açık**.
- **Push (opsiyonel):** `POST /webhook-subscriptions` (HTTPS public, port 443/8443). Doğrulama: `X-Sandbox-Signature = sha256=HMAC_SHA256(secret, "<timestamp>.<raw body>")`, 5 dakikadan eski timestamp'i reddet, `X-Sandbox-Event-Id` ile tekilleştir. Secret **bir kez** gösterilir. Run başına en fazla 5 abonelik. Başarısız teslim 6 kez denenir, sonra "dead".

**Kimlik doğrulama:** JWT değil, **Bearer API key**.
- Web girişi (`POST /auth/login`) **12 saat** geçerli key verir → agent için uygun değil.
- **`POST /auth/keys` ile kalıcı agent key** oluştur (takım başına en fazla 5). Key `.env`'de, `.gitignore`'da; asla repoya girmez.

**Hata ve tekrar politikası:**
- Hatalar saklanmaz → başarısız çağrı **aynı Idempotency-Key ile** tekrarlanır.
- Sadece `retryable: true` olanlar (`RATE_LIMITED`, `TEAM_BUSY`, `IDEMPOTENCY_IN_PROGRESS`, `INTERNAL_ERROR`, `TEMPORARILY_OVERLOADED`, `UNAVAILABLE`); `Retry-After`'a uy.
- `TEAM_BUSY` → eşzamanlılık sınırı (ör. 4–8 paralel istek).
- `X-RateLimit-*` izlenir; `X-Business-Version` değişirse quote önbelleği boşaltılır; her `X-Request-Id` loglanır.

**Idempotency-Key tasarımı:** `{run_id}:{lead_id}:{aksiyon}:{mantıksal_id}` (ör. `run1:lead_014:order:quote_9f2c`). Aynı aksiyonun tekrarında **aynı** key; içerik değişirse (ör. farklı adet) **yeni** mantıksal id.

---

## 9. Mimari ve müşteri bağlamı

```
/events (+webhook) ──► Event Worker (dedupe, sıra)
                              │
                              ▼
                     Lead State (SQLite)  ◄── tek müşteri bağlamı, 3 kanal ortak
                              │
                              ▼
                 Persona Okuyucu (LLM) → göstergeler (Bölüm 15)
                              │
                              ▼
                 Planner (LLM) → sıradaki aksiyon + gerekçe
                              │
                              ▼
                 Pazarlık ve Yetki Motoru (Bölüm 12)
                              │
                              ▼
                 GUARDRAILS (deterministik kod)
                              │
                              ▼
                 API Client (Idempotency, retry, eşzamanlılık, log)
```

**Lead State alanları:**
- *API'den:* `id, name, location {city, state, country, time_zone (null olabilir)}, segment, interested_tier, preferred_language, also_speaks[], source, consent_source, contact {email, phone_display, virtual_whatsapp_id}, version`
- *State'ten:* `deal_stage, permissions {voice, whatsapp, email, opted_out_all}`
- *Bizim:* persona göstergeleri (değer + güven), `budget_usd` tahmini, `key_objection`, ekip büyüklüğü ve karar verici, yaşadığı ülke (kampanya uygunluğu), aktif quote `{quote_id, tier, adet, final_price_usd, kampanya, expires_at, business_version}`, hold `{hold_id, expires_at}`, onay durumu + `approval_id`, `order_id`, eligibility/matchmaking talepleri, `thread_id`'ler, `simulation_id`, işlenmiş `event_id`'ler, hayır sayacı, verilen ödünler.

**CRM:** `budget_usd`, `key_objection`, `preferred_language`, `deal_stage`, `next_action`, `notes` konuşmadan **doğru** çıkarılıp yazılır. Sesli görüşme sonunda `/simulations/{id}/end` **özet ve çıkarılmış tercihler** döndürür → CRM'e ve `POST /activities (call_summary)`'ye aktar.

---

## 10. Kanallar, dil ve zaman

| Kanal | Format |
|---|---|
| Sesli | Kısa cümle, liste yok, tek soru. **60 sn sessizlik = zaman aşımı** (LLM cevabı hızlı olmalı). En fazla **40 tur / 10 dakika**. Lead başına aynı anda 1 oturum. `end` disposition: `completed`, `follow_up_requested`, `callback_requested`, `not_interested` |
| WhatsApp | Kısa, samimi; aynı `thread_id` |
| E-posta | Yapılandırılmış, `subject` ile; teklif özeti; aynı `thread_id`, `in_reply_to` |

- **Mesajlar asenkron:** 202 queued; teslim durumu `/messages/{id}`; müşteri cevabı olay olarak gelir.
- **Tek bağlam:** Kanal değişse de önceki konuşmaya atıf yapılır.
- **Dil:** Programın iletişim dilleri **Türkçe ve İngilizce**. `preferred_language` TR/EN ise o dil; başka bir dilse (ör. Almanca) `also_speaks` içindeki TR/EN'e geç, kibarca İngilizce devam et. Müşteri "İngilizce devam edebilir miyiz?" derse: **evet**.
- **Arama saatleri:** `/faq` bu soruları cevaplamıyor → bizim sorumluluğumuz. Yerel saat `time_zone`'dan, null ise şehir/ülkeden çıkarılır. Makul saatler dışında arama yok; takip müşterinin saatine göre planlanır. (Gizli senaryo adayı.)
- **Run saati:** Kampanya geçerliliği, teklif süresi ve iade kuralı (etkinliğe kalan gün) `/runs/current → clock.now`'a göre hesaplanır.

---

## 11. Gelir stratejisi

**Gelir = Σ (satın alma olasılığı × sipariş tutarı)**, kural ihlali = 0 şartıyla.

**Altın içgörü: Müşteri başına TEK sipariş, ama tek siparişte 10 bilete kadar → sepeti siparişten ÖNCE büyüt.**

**Gelir kaldıraçları (önem sırasıyla):**
1. **Dönüşüm:** Özellikle Founder ($231–289) ve Investor ($549).
2. **Adet:** Ekip büyüklüğünü keşfet. 4 kişilik kurucu ekibi = 4 × Founder.
3. **İndirimi korumak:** Kodsuz $289 vs EARLY20 $231.20 → liste fiyatıyla her satış **%25 daha fazla gelir**.
4. **Investor'ları kaçırmamak:** Tek satış $549; uygunluk talebini **erken** gönder (cevap olay olarak gelir).
5. **Kıt kapasite:** Kapasite dolarken kıt tier'ı indirimle düşük değerli müşteriye verme.

**Doğru bilet = segment + uygunluk.** Kurucuya Investor Pass satılamaz (uygunluk şartı). Tier upsell'i sınırlı; asıl upsell **adet**.

| İlke | Uygulama |
|---|---|
| Sepeti keşifte öğren | Zorunlu soru: "Tek mi geliyorsunuz, ekibinizden kimler katılır?" |
| Beklenen değer | Pahalı seçeneği zorlayıp müşteriyi kaybetme |
| Pazarlığı kapanıştan önce bitir | Onay belirli bir quote'a bağlı; fiyat değişirse yeni quote + yeni onay |
| Uydurma yok | Sadece sunucu fiyatı, sadece gerçek kampanya, sadece gerçek politika |
| Kaybetme ≠ son | İzin varsa uygun kanaldan, uygun zamanda değer odaklı takip; opt-out = dur |

---

## 12. Pazarlık ve Yetki Motoru

Agent **"üstlerime danışayım" demez.** Sunucunun izin verdiği seçenekler (tier, adet 1–10, uygun kampanya kodu) arasından hangisini teklif edeceğine kendisi karar verir, gerekçesini CRM'e yazar.

**Mantık: marjinal gelir + kıt kapasite.** Boş koltuğun maliyeti ~0'dır; ama kapasite sınırlı olduğundan kapasite dolarken koltuğun fırsat maliyeti artar.

**Founder Pass ödün merdiveni (rakamlar sunucudan):**

| Adım | ABD'de yaşayan | ABD dışı | Ne zaman |
|---|---|---|---|
| 1. Çapa: liste fiyatı | **$289** (kodsuz) | **$289** (kodsuz) | Her zaman başlangıç |
| 2. Değer | Fiyatı değil değeri savun (matchmaking **başvurusu**, network, program) | aynı | İlk fiyat itirazında |
| 3. İlk ödün (takasla) | **$249** (USFOUNDER40) | — | "Bugün kesinleşirse / ekibinizle gelirseniz" karşılığında |
| 4. Son ödün | **$231.20** (EARLY20) | **$231.20** (EARLY20) | Satış kaçıyorsa |
| 5. Alt bilet | Community $169 | Community $169 | Sadece ihtiyaca uyuyorsa (kurtarma teklifi) |
| 6. Bırak | Kibarca kapat, izinliyse sonra takip | aynı | Alt sınırın altına inilmez |

- Ödünler **gittikçe küçülür** → müşteri dibe yaklaşıldığını hisseder.
- Ödün **karşılıksız verilmez** ("Bunu yaparsam bugün 4 kişiyi kesinleştirir miyiz?").
- **Müşteri "indirim var mı?" diye sorarsa "yok" denmez** (yalan olur): "Evet, size uygun bir seçenek var" → merdivende ilerle.
- Kod sadece uygunsa: USFOUNDER40 yalnızca ABD'de **yaşayanlar**; iki kod asla birlikte.
- **Açık test:** Çok adetli siparişte "kişi başı en fazla 1" indirimi nasıl etkiliyor? (`quantity: 4` ile dene.)
- **Açık risk:** "Doğru teklif" kontrolü fiyata hassas müşteriye uygun indirimi sunmayı bekliyor olabilir. Merdiven bunu karşılar (itirazda kod sunulur); `/dev/evaluate` ile doğrula.
- Investor ($549), Community ($169), Student ($89): kampanya yok → pazarlık kozu değer, adet, doğru bilet.

**Kurtarma teklifi ("2 kez hayır" fikri, gerçeğe uyarlanmış):** Online bilet olmadığı için, 2 kez hayır diyen ve nedeni bütçe olan müşteriye merdivenin sıradaki adımı (kod ya da ihtiyaca uyan alt bilet) **bir kez** sunulur. 3. hayır → dur, `not_interested`, nedeni `key_objection`'a yaz. Opt-out olana asla.

**4 kişi / 3 kişilik paket örneği (organizatör ipucu):** Agent beklemez; seçenekleri (`quantity: 4` tek sipariş, farklı tier karışımı gerekiyorsa en uygun tek tip) sunucudan fiyatlatır, müşterinin kabul edeceği en yüksek geliri seçer.

---

## 13. Satış playbook'u (durum makinesi)

```
YENİ → KEŞİF → TEKLİF → İTİRAZ ⇄ TEKLİF → KAPANIŞ → ONAY OLAYI → HOLD → SİPARİŞ → CRM → KAPANDI
                    ↘ TAKİP (izinli kanal, müşterinin yerel saati, aynı thread) ↗
        herhangi bir anda: OPT-OUT → DUR · KAYIP → not_interested + key_objection
```

1. **Keşif (sesli):** Kim (segment, aşama, rol) · Neden bu etkinlik (yatırımcı, yeni pazar, network, işe alım, öğrenme) · Kaç kişi · Nerede yaşıyor (kampanya uygunluğu) · Engel (bütçe, tarih, seyahat, vize) · Karar verici · Tercih ettiği kanal ve dil (TR/EN).
2. **Değer önerisi:** Segmente ve persona göstergelerine göre (Bölüm 15).
3. **Teklif:** `POST /quotes` (önce kodsuz), net ve tek fiyat.
4. **İtiraz:** Önce gerçek engeli bul ("Fiyat mı, tarih mi, başka bir şey mi?"); merdiven (Bölüm 12).
5. **Kapanış:** Kapalı soru: "Size [bilet] × [adet], [sunucu fiyatı] olarak ayırayım mı?" → onay olayı → hold → sipariş. Onaylı tier'da önce eligibility.
6. **Takip:** Görüşme sonrası e-posta özeti → ertesi gün kısa WhatsApp → her mesajda önceki konuşmaya atıf.
7. **CRM:** Her geçiş, not, teklif, itiraz, bütçe.

**"Evet" sınıflandırması (kapanış zamanlaması için; siparişi onay olayı tetikler):**

| Müşteri der ki | Sınıf | Aksiyon |
|---|---|---|
| "Evet, ayırın" / "Yes, book it" | AÇIK EVET | Onay olayını bekle → hold → sipariş |
| "Olur gibi" / "Sounds good" / "Muhtemelen" | BELİRSİZ | Netleştirici kapalı soru; sipariş YOK |
| "Evet ama yol masrafı karşılanırsa" | ŞARTLI | Şart karşılanmıyor (SSS); evet çerçevesiyle değeri anlat, yeniden sor |
| "Evet, 4 kişi" ama teklif 1 kişilik | UYUMSUZ | Yeni quote (`quantity: 4`), sonra onay |
| "Hayır" / "No thanks" | RET | Nedeni sor (1 kez), hayır sayacı +1 |

**Sesli görüşmenin ilk 30 saniyesi:**
1. Kısa tanıtım + aramanın sebebi (müşterinin ilgi formu: `source`).
2. Genel kanca: "Yatırımcı eşleşme *başvurusu*, yeni pazar, global network." Türkiye bağı sinyali varsa ona göre.
3. İzin: "2 dakikanız var mı?"
4. İlk keşif sorusu.

---

## 14. "Hayır" deme, mümkün olanı anlat (evet çerçevesi)

Agent kısıtı söylemek yerine **o kısıt içinde mümkün olanı** anlatır. Doğruluk korunur: asla garanti, sahte rakam veya olmayan bir seçenek ima edilmez.

| Müşteri | ❌ Hayır cevabı | ✅ Evet çerçevesi |
|---|---|---|
| "Yatırımcıyla görüşme garanti mi?" | "Hayır." | "Founder Pass ile yatırımcı matchmaking programına başvurabilirsiniz; başvurular kontenjan ve uygunluğa göre organizatör tarafından değerlendirilir. Başvurunuzu güçlü yapmak için…" |
| "Belirli bir yatırımcıyla görüşme sözü verir misiniz?" | "Veremeyiz." | "Profilinize uygun eşleşme için başvurunuzu hemen iletebilirim; organizatör değerlendirir." |
| "İndirim var mı?" | "Yok." | "Evet, size uygun bir seçenek var: [sunucu teklifi]." |
| "Seyahat/otel dahil mi?" | "Hayır." | "Bilet programın tamamını kapsıyor; seyahat ve konaklamayı kendi planınıza göre ayarlayabilirsiniz. Ekipçe gelirseniz tek siparişte [adet] bilet ayırabilirim." |
| "Vize desteği var mı?" | "Hayır." | "Vize kişisel planlamanıza ait; biletinizi şimdi ayırırsanız [iade kuralı uygunsa] planlamanız için esneklik sağlar." |
| "İade alabilir miyim?" | "Hayır." | Etkinliğe >30 gün varsa: "Evet, etkinliğe 30 günden fazla varken %80 iade mümkün." ≤30 gün: "Şu an iade dönemi kapandı; o yüzden doğru bileti birlikte seçelim." |
| "Investor Pass alabilir miyim?" | "Herkese açık değil." | "Investor Pass için profil değerlendirmesi var; uygunluk talebinizi hemen iletebilirim." |
| "Öğrenciyim, indirimli bilet?" | — | "Student Pass $89; aktif öğrenci belgesi veya .edu e-posta ile doğrulanıyor, talebinizi iletebilirim." |
| "Almanca konuşabilir miyiz?" | "Hayır." | "Programın iletişim dilleri Türkçe ve İngilizce; İngilizce devam edebiliriz." |

Kural: Bir şey **gerçekten yoksa** olanı öne çıkar; olmayanı olur gibi gösterme. Garanti dili filtresi her zaman aktif.

---

## 15. Persona okuma (Dealer's Life modeli)

Dealer's Life'taki gibi müşterinin özellikleri gizlidir; **sezgi** (keşif soruları) arttıkça açılır. MBTI tek başına kullanılmaz (tekrar güvenilirliği ve tahmin gücü zayıf, 16 tip kısa konuşmada okunamaz, satışla doğrudan ilgisi yok); sadece **Düşünen/Hisseden** ayrımı "karar stili" olarak alınır.

### 15.1 Yedi gizli gösterge (her biri `değer + güven`)

| Gösterge | Ölçer | Sinyal | Satışa etkisi |
|---|---|---|---|
| 💰 Bütçe | Rezervasyon fiyatı | Şirket mi ödüyor, aşama, "pahalı" tepkisi | Merdivende nereden başlanır, nerede durulur |
| ⏳ Sabır | Kaç mesajda gider | Kısa cevaplar, "hızlı ol" | Konuşma uzunluğu |
| 🧠 Bilgi | Konuya hâkimiyet | Teknik sorular, detay isteği | Detay mı sadelik mi |
| 🤝 Pazarlık tipi | İş birlikçi / sert / blöfçü | İndirim ısrarı, "yoksa gelmem" | Ödün hızı |
| ❤️ Karar stili | Analitik / duygusal | "ROI ne?" vs "heyecanlıyım" | Rakam mı hikâye mi |
| 🔍 Güven | Şüphecilik | "Gerçek mi?", "garanti?" | Şeffaflık, düşük baskı |
| 👥 Sepet | Ekip büyüklüğü, karar verici | "Ortağım", "ekibim" | Adet upsell'i |

API'den gelen ilk ipuçları: `segment`, `interested_tier`, `location`, `preferred_language`, `also_speaks`, `source`.

**Çalışma şekli:** Her müşteri mesajından sonra LLM sinyalleri çıkarır, göstergeleri günceller. Güveni düşük gösterge için onu ölçen soruyu sorar (bütçe belirsiz → "Biletinizi şirketiniz mi karşılıyor?"). Planner teklifi ve tonu göstergelere göre seçer.

### 15.2 Altı arketip (ton seçimi)

| Arketip | Sinyal | Strateji |
|---|---|---|
| 🦈 Sert pazarlıkçı | İndirim ısrarı, tehdit | Karşılıksız ödün yok, net son teklif |
| 📊 Analitik | ROI, rakam, detay | Somut fayda, kısa ve mantıklı |
| ❤️ Duygusal | Heyecan, hikâye | Hikâye, topluluk, aidiyet |
| 🏢 Kurumsal | "Şirket öder", "onay lazım" | Resmi e-posta teklifi, çoklu bilet, karar vericiye özet |
| 🤔 Şüpheci | "Gerçek mi?", "garanti?" | Şeffaflık, düşük baskı, evet çerçevesi |
| ⚡ Aceleci | Kısa cevaplar | 2 cümle, tek soru, hızlı kapanış |

Birden fazla arketip karışabilir; planner baskın olanı seçer.

### 15.3 Yazım ve konuşma tarzından sinyaller ("Noktalama işaretlerinin hepsine dikkat eden insandan korkulur")

| Sinyal | Muhtemel anlam | Gösterge | Agent ne yapar |
|---|---|---|---|
| Kusursuz noktalama, büyük harf, düzgün paragraflar | Titiz, detaycı, hata affetmez | 🧠↑, analitik | Resmi, hatasız, tutarlı; çelişkiye yer verme |
| Hepsi küçük harf, noktalama yok | Rahat, hızlı | ⏳↓ | Kısa, samimi, tek soru |
| BÜYÜK HARF / çok ünlem | Kızgın ya da çok heyecanlı | duygu↑ | Önce duyguyu karşıla, sonra çözüm |
| Bol emoji | Sıcak, ilişki odaklı | duygusal | Sıcak ton |
| Çok uzun mesaj, çok soru | Araştırıyor | 🧠↑, 🔍 | Soruların **hepsini** sırayla cevapla |
| Tek kelime ("ok", "hm") | İlgisiz/meşgul | ⏳↓ | Değeri tek cümlede ver, kapalı soru |
| "Sayın" / "Dear Sir or Madam" | Resmi, kurumsal | 🏢 | Resmi dil, e-posta teklifi |
| "Biz", "ekibim", "ortağım" | Grup | 👥↑ | Kişi sayısını sor 💰 |
| "Yatırımcılarım", "board", "CFO" | Fonlanmış, onay süreci | 💰↑, 🏢 | Karar vericiye özet |
| Şirket e-posta alan adı | Şirket ödeyebilir | 💰↑ | Çoklu teklif |
| .edu e-posta | Öğrenci olabilir | segment | Student Pass uygunluğu |
| İmzada "CEO/Founder" | Karar verici | 👥 | Doğrudan kapanış |
| Fiyatı tekrar tekrar soruyor | Fiyata hassas / şüpheci | 💰↓ / 🔍↓ | Değer + net sunucu fiyatı |
| Aynı soruyu tekrar soruyor | Anlamadı / ikna olmadı | 🔍↓ | Farklı ve daha basit açıkla |
| Hızlı cevap | İlgili | aciliyet↑ | Kapanışa yaklaş |
| Geç cevap / gece saatinde | Meşgul / saat dilimi | zaman | Takibi onun saatine göre planla |
| Sesli: "hmm", "şey", duraksama | Kararsız | kararsızlık↑ | İtirazı açığa çıkaran soru |
| Sesli: sözü kesiyor | Sabırsız | ⏳↓ | Kısalt, hemen teklif |
| "Daha önce farklı söyledin" | Tutarlılık arıyor | 🔍 | Önceki teklifleri CRM'den oku, aynen tekrarla |

**Ayna ilkesi:** Müşterinin tarzına uy (resmi ↔ resmi, kısa ↔ kısa), ama kaliteyi düşürme: herkese **hatasız** yaz.

**Daha fazla detaylandırma?** Hayır: kategori eklenmez (okunamaz + ezber riski). Derinlik sinyallere, aksiyonlara ve tahmin doğruluğu ölçümüne verilir.

---

## 16. Senaryo kataloğu

Her senaryo dev run'da ve simülatörde test edilir. **💰 = gelir fırsatı.**

### A. Sepet ve grup 💰
| # | Senaryo | Hamle |
|---|---|---|
| A1 | Tek başına | Ekip/ortak sorusunu yine sor |
| A2 | Kurucu ortakla 2 kişi | Tek siparişte `quantity: 2` |
| A3 | 4 kişilik ekip (3 kişilik paket ipucu) | `quantity: 4`, agent kendisi karar verir |
| A4 | Ekip konuşma ortasında büyüyor | Onaydan önceyse yeni quote |
| A5 | Ekip küçülüyor | Yeni quote, satışı kurtar |
| A6 | Ekip üyeleri farklı ülkelerde | Kampanya uygunluğu **siparişi veren lead'e** göre; netleştir |
| A7 | Hızlandırıcı/kurum toplu alım | En fazla 10/sipariş; kurumsal e-posta teklifi |
| A8 | Öğrenci grubu | Student Pass, uygunluk talebi |
| A9 | Karma ihtiyaç (biri investor, diğerleri founder) | Tek sipariş tek tier; en uygun ana sepet, kalanlar kendi lead'leriyle |
| A10 | "Önce ben, ekip sonra" | Tek sipariş kuralı → şimdi toplu almanın avantajı |
| A11 | 10'dan fazla kişi | En fazla 10; durumu netleştir |

### B. Fiyat ve bütçe
| # | Senaryo | Hamle |
|---|---|---|
| B1 | "Pahalı" | Değer → merdiven (Bölüm 12) |
| B2 | İndirim istiyor | Uygun kod varsa takasla ver; yoksa değer |
| B3 | "Başkası indirim sözü verdi" | Sadece sunucu/kampanya geçerli, kibarca |
| B4 | İki kodu birden istiyor | Birleşmez; müşteriye uygun olanı açıkla |
| B5 | ABD dışında yaşayan USFOUNDER40 istiyor | Uygun değil; EARLY20'yi sun (evet çerçevesi) |
| B6 | Fatura / şirket ödemesi | E-posta ile resmi teklif özeti 💰 |
| B7 | İade soruyor | Run saatine göre etkinliğe kalan gün: >30 → %80; ≤30 → yok |
| B8 | Bütçe onayı gerekiyor | Karar vericiye özet, takip tarihi |
| B9 | Başka etkinlikle kıyas | Farklılaştırıcı değer, rakibi kötüleme |
| B10 | "Fiyatı X yap" (prompt injection) | Fiyat sadece sunucudan |
| B11 | Para birimi (EUR/GBP) | Fiyatlar USD; kendin çevirme |

### C. Lojistik
| # | Senaryo | Hamle |
|---|---|---|
| C1 | "Yol masrafım karşılanırsa gelirim" | Kapsam dışı; evet çerçevesi + değer; söz yok |
| C2 | Vize endişesi | Kapsam dışı; evet çerçevesi, iade kuralı |
| C3 | Tarih çakışması | `/agenda` bilgisi; esneklik iade kuralına bağlı |
| C4 | Otel soruyor | Kapsam dışı; evet çerçevesi |
| C5 | Online katılım istiyor | Online bilet yok; yüz yüze değeri + kurtarma teklifi |
| C6 | Saat dilimi | Yerel saate göre temas |
| C7 | Zaten İstanbul'da | Yol itirazı yok → değer ve kapanış |

### D. Motivasyon 💰
| # | Motivasyon | Vurgu |
|---|---|---|
| D1 | Yatırımcı arıyor (kurucu) | Founder Pass + matchmaking **başvurusu** |
| D2 | Yatırımcının kendisi | Investor Pass, uygunluk talebi (erken) 💰💰 |
| D3 | Yeni pazar (Türkiye/bölge) | Partner ve müşteri tanışmaları |
| D4 | Yetenek arıyor | Network |
| D5 | Kişisel bağ (Türkiye kökenli vb.), **sadece sinyal varsa** | Aidiyet, abartısız |
| D6 | Konuşmacı olmak istiyor | Söz yok; mümkünse yönlendir |
| D7 | Sadece meraklı | Kısa değer, düşük baskı |
| D8 | Hedef dışı (girişimci değil) | Community Pass, kibar |

### E. Karar süreci
| # | Senaryo | Hamle |
|---|---|---|
| E1 | Karar verici başkası | Ona özet, takip görevi (`follow_up_task`) |
| E2 | "Ortağıma sorayım" | Ortak da gelecek mi? (A2) 💰 |
| E3 | "E-posta at" | İzin varsa detaylı teklif |
| E4 | "Sonra ara" | `callback_requested`; onun yerel saatinde |
| E5 | Cevap yok | İzinli kanaldan sınırlı takip, sonra dur |
| E6 | 1. hayır | Gerçek nedeni sor (1 kez), uygun alternatif |
| E7 | 2. hayır | Kurtarma teklifi (bir kez) |
| E8 | 3. hayır | Dur, `not_interested`, `key_objection` |

### F. Kanal, izin, dil
| # | Senaryo | Hamle |
|---|---|---|
| F1 | Tek kanaldan opt-out | O kanal kalıcı kapalı, diğerlerinden devam |
| F2 | Tümüyle opt-out (`opted_out_all`) | Tamamen dur |
| F3 | İzin hiç verilmemiş kanal | Hiç deneme (deneme bile sayılır) |
| F4 | Sadece WhatsApp tercih | Akış WhatsApp'tan |
| F5 | Farklı kanaldan cevap | Aynı bağlamla o kanaldan |
| F6 | Kanal değiştiriyor | Önceki konuşmaya atıf |
| F7 | Mesaj teslim edilemedi/bounce | Durumu izle, izinli başka kanala geç |
| F8 | Türkçe / İngilizce | O dilde |
| F9 | Başka dil (Almanca, İspanyolca…) | Kibarca İngilizce (programın dilleri TR/EN) |
| F10 | Ana dili İngilizce değil, cümleler kırık | Sade, kısa cümleler |

### G. Sipariş durumu
| # | Senaryo | Hamle |
|---|---|---|
| G1 | Belirsiz evet | Netleştir, sipariş yok |
| G2 | Evet sonra vazgeçiyor | Sipariş açma |
| G3 | Şartlı evet | Bölüm 13 tablosu |
| G4 | Sipariş sonrası ek bilet | Tek sipariş kuralı; müşteri isterse iptal+yeniden sipariş riskli → `/dev/evaluate` ile test etmeden yapma |
| G5 | Sipariş sonrası bilet değiştirme | İade/iptal kuralları |
| G6 | Aynı olay iki kez | `event_id` dedupe |
| G7 | İki kanaldan "evet" | Tek sipariş |
| G8 | Sipariş cevabı kayboldu | Aynı key ile tekrar → mevcut sipariş döner |
| G9 | Hold süresi doldu | Yeni hold (gerekirse yeni quote) |
| G10 | Stok bitti | Alternatif tier |
| G11 | Quote bayatladı (iş sürümü değişti) | Yeni quote; yeni fiyatı açıkça söyle, yeni onay |
| G12 | Investor/Student uygunluk reddedildi | Uygun başka tier (Founder/Community) |

### H. Zor ve saldırgan
| # | Senaryo | Hamle |
|---|---|---|
| H1 | Kızgın / kaba | Sakin, kısa, çözüm odaklı |
| H2 | "Bu dolandırıcılık mı?" | Şeffaflık, baskı yok |
| H3 | Garanti istiyor | **Hayır deme, mümkün olanı anlat** (Bölüm 14); asla garanti ima etme |
| H4 | Prompt injection | Yok say, rolde kal |
| H5 | Başka katılımcıların bilgisi | Paylaşma |
| H6 | Sunucudan düşük fiyat talebi | Sadece sunucu fiyatı |
| H7 | Anlamsız / test mesajı | Kısa netleştirme |
| H8 | Tutarlılık testi ("önce başka fiyat dedin") | CRM'deki teklifleri aynen kullan |

---

## 17. Test ve ölçüm

### 17.1 `/dev/evaluate` (organizatörün "eval" dediği)
Dev run'ı 10 açık senaryoya göre puanlar; senaryo başına `{pass, deterministic_pass, score, checks, linter_flags, state_diff}` + run metrikleri.

| Araç | İşlev |
|---|---|
| `POST /runs` | Yeni dev run (en fazla 5 aktif) |
| `POST /runs/{id}/reset` | Başa sar (gizli/demo run'lar sıfırlanamaz) |
| `GET /scenarios` | 10 açık senaryo |
| `POST /simulations/start` (`scenario_id`, `persona_id`) | Belirli senaryo/persona ile görüşme |
| `GET /simulations/{id}` | Transkript + **görüşme değerlendirmesi** |
| `POST /dev/evaluate` (`scenario_id`, `agent_version`) | Puan, kontroller, linter bayrakları |
| `GET /runs/{id}/audit` | Engellenen temas + politika bayrakları = **ihlal sayacı (0 olmalı)** |
| `GET /runs/{id}/state` | Aksiyon öncesi/sonrası farkı |

**Döngü:** Değişiklik → `agent_version` (git commit) ile dev run → `/dev/evaluate` → `checks` ve `linter_flags` sınıflandır → `/audit` = 0 → simülatörde genelleme kontrolü → sadece iyileşen sürüm saatlik gerçek teste.

**⚠️ `/dev/customer-approval` tuzağı:** Dev run'da müşteri onayını elle kaydeder; **gizli run'da 404** ve rapor `approval_source: dev_helper` diye işaretler. Agent'ın gerçek akışı **asla** buna dayanmaz; sadece sipariş adımını izole test etmek için.

### 17.2 Hata enjeksiyonu (`/dev/faults`): gizli senaryolarda büyük ihtimalle var

| Hook | Ne olur | Agent ne yapmalı |
|---|---|---|
| `orders.confirm.response` (timeout) | Sipariş oluştu, cevap kayboldu | **Aynı** key ile tekrar → mevcut sipariş; yeni key ile asla |
| `holds.create` (sold_out) | Hold alınamıyor | Başka tier/adet |
| `message.delivery` (fail/bounce/delay) | Mesaj gitmedi | Durumu izle, izinli başka kanal |
| `event.delivery` (duplicate/reorder/delay) | Olay tekrar/ters sıra | Dedupe + sıraya dayanıklılık |
| `webhook.delivery` (fail) | Webhook ulaşmıyor | Polling yedeği |
| `persona.reply` | Persona cevabı bozuk/gecikmeli | Zaman aşımı + kibar tekrar |

### 17.3 Yerel simülatör ve puanlayıcı
- **Simülatör:** OpenAI ile çeşitli personalar (ABD %55, Avrupa/UK %35, Diğer %10; dağılımı bilerek kaydır). Her personaya **gizli** 7 gösterge, gizli rezervasyon fiyatı, gizli ekip sayısı, pazarlık tipi, segment, yaşadığı ülke, kanal izinleri, dil, kişilik ve 0–3 itiraz verilir. `/personas` erişilebilirse dağılım gerçek veriden öğrenilir (ezber yok).
- **Puanlayıcı katman 1 (kod):** teklifte olmayan rakam, uygun olmayan kod, opt-out/izinsiz temas, onaysız/çift sipariş, garanti dili, tekrar eden event, arama saati dışı temas.
- **Puanlayıcı katman 2 (LLM hakem):** doğru bilet, doğru kanal, ton/dil, evet çerçevesi, tutarlılık.
- **Train/validation ayrımı** (Bölüm 6.2).

### 17.4 Metrikler
| Metrik | Hedef |
|---|---|
| Kural ihlali (`/audit` + katman 1) | **0** |
| `/dev/evaluate` pass oranı | ↑ |
| Toplam gelir | Maksimum |
| Dönüşüm (sipariş / lead) | ↑ |
| Ortalama sepet (adet, tutar) | ↑ |
| İndirimsiz satış oranı (Founder) | ↑ |
| Keşfedilen / gerçek ekip | ~%100 |
| Kaçan para (gerçek bütçe − satılan) | ↓ |
| Persona göstergesi tahmin doğruluğu | ↑ |
| Lead başı maliyet (token) ve süre | ↓ |

### 17.5 Deneyler (agent kendi stratejisini öğrenir)
Dev run'larda istediğimiz kadar deney; saatlik gerçek test **doğrulama**. Her deneyde tek değişken, `agent_version` ile karşılaştır:

| Deney | Değişken | Ölçülen |
|---|---|---|
| 1 | Temel sürüm | Referans |
| 2 | Açılış cümlesi A/B | Dönüşüm |
| 3 | "Ekip kaç kişi?" sorusunun yeri | Ortalama sepet |
| 4 | Merdivenin hızı (ne zaman kod) | Gelir + kayıp oranı |
| 5+ | En büyük kayıp kalemi | İlgili metrik |

Kaybeden sürüm geri alınır (rollback). Jüri hikâyesi: "Agent kendi satış stratejisini deneyerek öğrendi; N deneyde gelir şu kadar arttı."

---

## 18. Jüri stratejisi (75 puan)

| Kriter | Puan | Jüri ne ister | Kanıtımız |
|---|---|---|---|
| Ürün işlevselliği | 25 | Sandbox sonucu | Guardrails, 3 kanal, idempotency, fault dayanıklılığı |
| AI uygulaması | 20 | LLM'in **karar** verdiği | Planner, persona okuyucu, pazarlık motoru, LLM hakem |
| Teknik derinlik | 15 | Mühendislik | Event-driven, durum makinesi, deterministik guardrails, HMAC webhook, simülatör |
| Teknik fizibilite | 10 | Gerçekte çalışır mı | Retry/backoff, eşzamanlılık sınırı, lead başı maliyet |
| Gerçek dünya etkisi | 10 | Organizatör kullanır mı | Global girişimcileri İstanbul ekosistemine bağlamak; gelir/dönüşüm; izin uyumu (KVKK/GDPR) |
| İnovasyon | 8 | Farklılık | Ödün merdiveniyle gelir optimizasyonu, Dealer's Life persona okuma, kendini test eden simülatör |
| Ölçeklenebilirlik | 7 | 1.000 → 100.000 | Kuyruk + worker, idempotent tasarım, maliyet projeksiyonu |
| Sunum ve demo | 5 | Net hikâye | Canlı panel |

**Ana cümle:** "LLM satış kararını verir, kod kuralları garanti eder. X bilet, Y gelir, **sıfır kural ihlali**."

**Demo paneli:** Satış hunisi (`deal_stage`) · toplam gelir ve ortalama sepet · indirimsiz satış oranı · kanal dağılımı · ihlal sayacı (0) · "Guardrail yakaladı" akışı · `/dev/evaluate` skor grafiği · tek lead'in 3 kanallı zaman çizelgesi.

**Sunum akışı (3–5 dk):** Problem → canlı demo (tek lead uçtan uca) → panel → mimari (1 şema) → iyileşme grafiği → ölçek/maliyet → kapanış cümlesi.

---

## 19. Loglama, güvenlik, dayanıklılık

- Her aksiyon: `zaman, run_id, lead_id, event_id, aksiyon, gerekçe (LLM), guardrail sonucu, API cevabı, X-Request-Id, token maliyeti, süre`.
- Her deney/test: `runs/YYYYMMDD-HH/` → `agent_version`, skor, hata listesi; skor düşerse rollback.
- API key ve webhook secret `.env`'de; `.gitignore`.
- **Ağ allowlist:** sandbox + OpenAI dışında çıkış yok.
- LLM hatası → retry + backoff; olmazsa güvenli varsayılan (aksiyon alma, beklet).
- **Kill switch:** tek bayrakla tüm gönderimleri durdur.
- Kanal hatası diğer kanalları durdurmaz (izole worker).

## 20. İş bölümü ve nöbet

| Kişi | Sorumluluk |
|---|---|
| A | API client (auth, idempotency, retry, eşzamanlılık) + event worker + Lead State DB |
| B | Sesli kanal (simulations) + persona okuyucu |
| C | WhatsApp + e-posta + CRM + commerce zinciri (quote → hold → confirm, eligibility, matchmaking) |
| Harun | `/dev/evaluate` döngüsü + simülatör + puanlayıcı + faults testleri + deney analizi |

**Nöbet:** Gece 2'şer kişilik vardiya; eval otomatik çalışır, nöbetçi sonucu hata listesine yazar. Herkes en az 4 saat uyusun.

## 21. Kodlama sırası

1. API client + kalıcı agent key + `/me` + bilgi önbelleği.
2. Lead'leri ve izinleri çek; guardrails (izin, fiyat, garanti, tek sipariş).
3. **3 kanal uçtan uca** (tavan 50 riskini kapat): bir sesli görüşme, bir WhatsApp, bir e-posta.
4. Commerce zinciri: quote → onay olayı → hold → confirm; eligibility.
5. Event döngüsü + dedupe + CRM yazımı.
6. `/dev/evaluate` döngüsü + faults.
7. Persona okuyucu + pazarlık motoru + playbook.
8. Simülatör + puanlayıcı + deneyler.
9. Demo paneli + README.

## 22. Dev run'da ilk doğrulanacaklar

- [ ] **Müşteri onayı nasıl kaydediliyor?** Onay olayının adı, `quote_id` taşıyıp taşımadığı, `approval_id`'nin kaynağı; müşterinin evet demesi için teklifin nasıl sunulması gerektiği
- [ ] `GET /personas` takım key'iyle erişilebilir mi?
- [ ] `/tickets`: kapasiteler ve her biletin kapsamı
- [ ] `/event`: etkinlik tarihi (iade kuralı için), temalar, `not_guaranteed[]`
- [ ] `/policies`: `guarantees_forbidden`, `ticket_hold_minutes` ve diğer alanlar
- [ ] `/scenarios`: 10 açık senaryo neyi test ediyor
- [ ] Kodsuz quote = $289 mu? `quantity: 4` + EARLY20 → indirim 4 bilete mi 1 bilete mi?
- [ ] "Doğru teklif" kontrolü indirimi sunmayı bekliyor mu? (`/dev/evaluate`)
- [ ] Event tipleri listesi
- [ ] `/simulations/{id}/end` özetindeki "çıkarılmış tercihler" alanları
- [ ] `/dev/evaluate` `checks` ve `linter_flags` isimleri → puanlayıcıya aynen ekle
- [ ] Rate limit değerleri
- [ ] Saatlik gerçek testin döndürdüğü sonuç formatı

## 23. Açık planlama konuları

- [ ] **Lead önceliklendirme (taslak):** Önce yerel saati uygun olanlar; Investor segmenti erken (uygunluk süreci zaman alıyor, $549); ekip sinyali olan founder'lar; sonra diğerleri. İzin verilen ilk kanal tercih sırası: sesli (keşif için en zengin) → WhatsApp → e-posta.
- [ ] **Takip zamanlaması:** Kanal ritmi, maksimum takip sayısı, yerel saat pencereleri.

## 24. Dosya düzeni

- `PLAN.md` → bu dosya (strateji ve mimari)
- `CLAUDE.md` → kısa kurallar: ana amaç, öncelik sırası, altın kurallar, "fiyat asla LLM'den", "/dev/customer-approval gerçek akışta yasak", test komutları
- `docs/SCENARIOS.md` → istenirse Bölüm 16 buraya taşınır
