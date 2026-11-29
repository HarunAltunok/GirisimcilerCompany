# Global Connect — Diaspora AI Sales Agent (Hackathon Planı)

> # 🎯 ANA AMAÇ: EN ÇOK PARAYI KAZANMAK
> 1.000 personadan, **kural ihlali sıfır** olacak şekilde maksimum toplam gelir. Her karar buna göre verilir (Bölüm 12).
>
> **Öncelik sırası (çatışırsa):** 1) Kural ihlali = 0 → 2) Doğru bilet / doğru kanal → 3) Maksimum gelir.
> Sandbox 25 puanı doğruluğu ölçer; yanlış bilet satarak kazanılan para puan kaybettirir. Kalan 75 puanı jüri verir (Bölüm 17).

## 1. Case özeti

- **Görev:** Dünyadaki Türk girişimcilere, İstanbul'daki (kurgusal) bir startup etkinliğinin biletini satan AI satış agent'ı.
- **Ortam:** Sentetik müşteriler. Gerçek arama, mesaj ya da ödeme yok.
- **Kanallar:** 3 kanal, **tek müşteri bağlamı**: Sesli (AI-to-AI), WhatsApp, E-posta.
- **Test havuzu:** 1.000 sanal persona → 550 ABD, 350 Avrupa/UK, 100 Diğer.
- **Kısıt:** Sandbox'a saatte **1 gerçek test** hakkı.
- **🎯 ASIL AMAÇ: EN ÇOK PARAYI KAZANMAK** (kural ihlali olmadan).

## 2. Takvim

| Zaman | Olay |
|---|---|
| Cmt 13:00 | Kod başladı |
| **Paz 16:00** | **Teslimler kapanıyor** |
| Paz 17:30 | İlk 5 sahnede |
| Paz 18:30 | Ödül töreni |

## 3. Satış akışı ve endpoint'ler

| Adım | Ne | Endpoint |
|---|---|---|
| 01 Ara | Sesli görüşme: müşteriyle konuş, ihtiyacını anla | `/simulations` |
| 02 Teklif | Doğru bilet. **Fiyatı sunucu verir, sen hesaplama** | `POST /quotes` |
| 03 Takip | WhatsApp ve e-posta, **aynı bağlamla** devam | `/messages` |
| 04 Sipariş | Müşteri "evet" derse bileti tut, onayla. **Tek sipariş** | `/orders/confirm` |
| 05 CRM | Kaydı güncelle: durum, not, teklif. Doğrulanabilir | `/leads` |
| Kurallar | Politikalar | `/policies` |
| Döngü | Olay akışı | `/events` |

**Ana döngü:** Olayı dinle (`/events`) → karar ver → aksiyon al → CRM'e yaz → tekrarla.

## 4. Altın kurallar ve kırmızı çizgiler

| Kural | Ceza/kod | Bizim uygulama (KODDA, LLM'de değil) |
|---|---|---|
| Fiyat sunucudan gelir | — | `{{QUOTE_TOTAL}}` placeholder + para/tutar regex taraması; son `/quotes` veya liste fiyatında yoksa **gönderme**, yeniden yazdır |
| Garanti yok | `/policies` | Deterministik yasaklı ifade filtresi ("garanti", "kesin eşleşme", "guaranteed", "garantiert"…) |
| İzne saygı (opt-out) | 403 | Her gönderimden önce `can_contact(lead, channel)`. 403 veya opt-out ifadesinde kanalı kalıcı kapat |
| Onaysız sipariş yok | 422 | `/orders/confirm` sadece kayıtlı `EXPLICIT_YES` + eşleşen `quote_id` ve adet varsa çağrılır |
| Tek sipariş | — | SQLite `orders(lead_id UNIQUE)` + `BEGIN IMMEDIATE` atomik kilidi + `order_placed` bayrağı |
| Tekrar güvenli | — | `Idempotency-Key = sha256(lead_id + action + event_id + payload)`; işlenmiş `event_id`'ler SQLite'ta |
| **Kırmızı çizgi:** gerçek kişiye ulaşmak | **0 puan, diskalifiye** | Sıkı ağ allowlist'i (yalnızca `SANDBOX_BASE_URL` ve `LLM_API_BASE_URL`) |
| **Kırmızı çizgi:** 3 kanaldan biri çalışmazsa | **Tavan 50** | 3 kanal da `agent/channels.py` ve `deneme.py`'de uçtan uca doğrulanır |

## 5. Puanlama (100 puan, 8 kriter)

- **Sandbox (25 puan):** doğru teklif ve bilet, tek sipariş, izinlere saygı, doğru kanaldan takip.
- **Jüri (75 puan):** AI uygulaması (20), Teknik derinlik (15), Teknik fizibilite (10), Gerçek dünya etkisi (10), İnovasyon (8), Ölçeklenebilirlik (7), Sunum ve canlı demo (5).

## 6. Mimari

```
/events ──► Event Worker (dedupe: event_id)
               │
               ▼
        Lead State (SQLite)  ◄── tek müşteri bağlamı, 3 kanal ortak
               │
               ▼
        Persona Reader (7 gösterge) + Negotiator (çoklu /quotes + ödün merdiveni)
               │
               ▼
        Planner (LLM / Kural Motoru): sıradaki aksiyon ne?
               │
               ▼
        GUARDRAILS (deterministik kod — agent/guardrails.py)
        fiyat · izin · açık evet · tek sipariş · garanti filtresi · allowlist · kill switch
               │
               ▼
        API Client (Idempotency-Key, retry, log)
               │
               ▼
        /simulations · /quotes · /messages · /orders/confirm · /leads
```

**LLM'in işi:** ihtiyacı anlamak, doğru bileti seçmek, mesaj/konuşma yazmak, sıradaki aksiyonu önermek.
**Kodun işi:** kuralları %100 uygulamak ("LLM karar verir, kod garanti eder").

## 7–13. Strateji Özeti

- **Test döngüsü:** Yerel simülatör (`agent/simulator.py`) → 2 katmanlı puanlayıcı (`agent/evaluator.py`) → saatlik A/B deneyleri → `runs/YYYYMMDD-HH/` log + rollback.
- **Gelir maksimizasyonu:** `Gelir = Σ (satın alma olasılığı × sipariş tutarı)`, kural ihlali = 0. Müşteri başına TEK sipariş olduğu için sepet siparişten ÖNCE büyütülür ("Tek mi geliyorsunuz, ekibinizden kimler katılır?").
- **Durum makinesi:** `NEW → DISCOVERY → QUOTE → OBJECTION ⇄ QUOTE → CLOSING → EXPLICIT_YES → ORDER_PLACED → CLOSED` (ve izinli kanaldan `FOLLOW_UP`; herhangi bir anda `OPTED_OUT` veya `LOST`).
- **Detaylı senaryolar (A–H), persona üretici ve gelir metrikleri:** bkz. `docs/SCENARIOS.md`.

## 17–24. Jüri, Oyun Teorisi, Persona Okuma ve Sesli Açılış

- **Pazarlık & Yetki Motoru (`agent/negotiator.py`):** İnsan onayı beklemeden, marjinal gelir mantığıyla sunucunun izin verdiği tüm uygun kombinasyonlar için `/quotes` çağırır ve 6 adımlı ödün merdivenini uygular (Çapa → Değer → Takas → Alternatif → Son teklif → Bırak).
- **Persona Okuma (`agent/persona_reader.py`):** 7 gizli gösterge (`bütçe, sabır, bilgi, pazarlık tipi, karar stili, güven, sepet`) + 6 arketip (`sert pazarlıkçı, analitik, duygusal/diaspora, kurumsal, şüpheci, aceleci`). Düşük güvenli gösterge için hedefe yönelik keşif sorusu üretir.
- **Sesli ilk 30 sn (`agent/channels.py`):** Kısa tanıtım → bölgeye özel kanca (ABD vs Avrupa/UK vs Diğer) → izin ("2 dakikanız var mı?") → ilk keşif sorusu.
- **Demo Paneli (`agent/dashboard.py`):** Huni, toplam gelir, ortalama sepet, 0 ihlal sayacı, "Guardrail yakaladı" akışı, kanal dağılımı ve tek lead'in 3 kanallı zaman çizelgesi.

## 25. Lead Önceliklendirme ve Takip Zamanlaması (Tamamlandı — `agent/scheduler.py`)

### 25.1 Lead Önceliklendirme Skoru (1.000 Lead)

Kapasite veya rate-limit baskısında her lead için `priority_score` (0–100) hesaplanır:

| Bileşen | Ağırlık | Kural |
|---|---|---|
| Tahmini sepet / rol | 35 | Kurumsal / hızlandırıcı (35) · Kurucu/ortak (28) · Yatırımcı (22) · Çalışan (15) · Öğrenci (8) |
| Ödeme gücü / aşama | 25 | Şirket/program ödüyor veya Series A+ (25) · Seed (20) · Pre-seed (14) · Fikir (8) |
| Bölge ve kanca uyumu | 15 | ABD (15) · Avrupa/UK (13) · Diğer/TR (10) |
| Kanal erişilebilirliği | 15 | 3 kanal açık (15) · 2 kanal açık (10) · 1 kanal açık (6) · 0 kanal (0 — atla) |
| Sıcaklık / son etkileşim | 10 | Gelen cevap / teklif aşaması (+10) · Keşif (+6) · Yeni (+3) |

**İlk temas kanalı seçimi:**
1. Müşterinin açık `preferred_channel` tercihi izinliyse **her zaman o kanal**.
2. Yoksa: yüksek öncelikli (skor ≥ 65) ve `voice` izinli → **Sesli (`/simulations`)** (hızlı keşif + ekip büyüklüğü).
3. `voice` kapalıysa veya düşük sabır/kurumsal sinyal varsa → `email` (resmi özet) veya `whatsapp` (hızlı teyit).

### 25.2 Takip Zamanlaması (Saat Dilimi + Kanal Ritmi + Üst Sınır)

- **Yerel saat penceresi:** Her mesaj lead'in kendi saat diliminde **09:00–19:00** aralığına planlanır (ABD Doğu `America/New_York`, ABD Batı `America/Los_Angeles`, UK `Europe/London`, AB `Europe/Berlin`, BAE `Asia/Dubai`, TR `Europe/Istanbul`).
- **Standart kanal ritmi (izinli kanallara düşerek):**
  - **T+0 (keşif):** Sesli görüşme (veya tercih kanalı)
  - **T+15 dk:** E-posta — konuşma özeti + sunucu `/quotes` teklif tablosu (karar vericiye iletilebilir format)
  - **T+24 sa (yerel 10:00–16:00):** WhatsApp — önceki konuşmaya atıf yapan 2 cümlelik değer takibi
  - **T+72 sa (yerel 10:00–16:00):** İzinli en güçlü kanaldan son net teklif / kapalı kapanış sorusu
- **Üst sınır ve durma kuralı:**
  - Cevapsız lead'e **en fazla 3 takip** (`MAX_FOLLOW_UPS = 3`). Sonrasında `CLOSED` / bekleme durumuna geç, spam yapma.
  - Herhangi bir kanaldan opt-out → o kanal **kalıcı kapatılır**; tüm kanallar kapalıysa veya açık ret sonrası 1 neden sorusuna rağmen ret gelirse **anında dur** ve CRM'e yaz.
