# Global Connect — Diaspora AI Sales Agent

> **"LLM satış kararını verir, kod kuralları garanti eder."**

İstanbul'daki Global Connect startup etkinliğine dünyadaki Türk girişimcileri (ABD %55, Avrupa/UK %35, Diğer %10) davet eden, **Sesli + WhatsApp + E-posta** kanallarında **tek müşteri bağlamıyla** çalışan, **sıfır kural ihlali** odaklı otonom AI satış agent'ı.

## Hızlı Başlangıç

Çekirdek agent, simülatör, puanlayıcı ve demo paneli **ek paket kurmadan** yalnızca Python 3.10+ standart kütüphanesiyle çalışır.

```bash
# 1) Uçtan uca 3 kanallı demo (lead_014 İdil Kara, EARLY20 $231.20) + guardrail stres testleri
#    + 10 açık senaryo + 25 personalı simülasyon + Jüri HTML paneli:
python3 deneme.py

# 2) Resmi 10 açık senaryo değerlendirme paketi (sc_01..sc_14, Track D önce/sonra raporu):
python3 run_open_scenarios.py --mode mock
# Canlı Sandbox API'de resmi /dev/evaluate puanlaması için (.env içinde SANDBOX_API_KEY ile):
python3 run_open_scenarios.py --mode live

# 3) Canlı Sandbox bilgi çekici (/policies, /tickets, /campaigns, /faq, /scenarios -> docs/live_knowledge.json):
python3 sync_knowledge.py

# 4) Birim ve guardrail testleri:
python3 -m unittest discover -s tests -v
```

Teslim dokümanları (Fly by Us):
- `docs/TECH_BRIEF.md` — Tek sayfalık teknik açıklama, Track B/C/D kanıtı ve bilinen kısıtlar
- `docs/DEMO_SCRIPT.md` — 3–4 dakikalık canlı demo akışı
- `docs/openapi.json` — Resmi Global Connect Sales Sandbox API v1.0.0 (OpenAPI 3.1.0) sözleşmesi

Çalıştırma sonrası oluşturulan dosyalar:
- `runs/latest/dashboard.html` — Jüri sunumu için canlı metrik ve "Guardrail Yakaladı" paneli
- `runs/latest/report.json` — Saatlik koşu ve A/B deney raporu
- `runs/latest/agent.db` — Doğrulanabilir SQLite Lead State, teklifler, siparişler ve karar logları

## Gerçek Sandbox API'sine Geçiş (Faz 0)

1. `.env.example` dosyasını `.env` olarak kopyalayın.
2. `SANDBOX_MODE=http`, `SANDBOX_BASE_URL` ve `SANDBOX_API_KEY` değerlerini girin.
3. İsteğe bağlı olarak `LLM_PROVIDER=openai` ve `OPENAI_API_KEY` girerek OpenAI modelini devreye alın.
4. Gerçek endpoint alan adları farklıysa yalnızca `agent/sandbox_client.py` içindeki `HttpSandboxClient` metodlarını güncelleyin; tüm iş mantığı, guardrails ve SQLite katmanı dokunulmadan çalışır.

## 1.000 Lead Canlı Koşu (2 bilgisayar)

Lead'ler `crc32(lead_id) % shards` ile bölünür; her lead'e tek bir süreç dokunur (çift temas / çift sipariş yok).
İki bilgisayarda **aynı `--shards` değeri**, **farklı `--shard-ids`** kullanılmalıdır.

```bash
python3 run_fleet.py --shards 6 --shard-ids 0 --dry-run        # yazma yok, hedefleri gösterir
python3 run_fleet.py --shards 6 --shard-ids 0 --max-leads 3    # duman testi
python3 run_fleet.py --shards 6 --shard-ids 0,1,2              # Bilgisayar A
python3 run_fleet.py --shards 6 --shard-ids 3,4,5              # Bilgisayar B
python3 run_fleet.py --report     # sunucudan birleşik gelir + policy_violation sayısı
touch .kill_switch                # ACİL DURDUR (her iki bilgisayarda)
```

- Çöken shard: aynı komut + `--resume` (yerel DB ve cursor'dan devam eder).
- Loglar: `runs/fleet/shard_N/fleet.log`, özet: `runs/fleet/shard_N/summary.json`.
- macOS'ta `CERTIFICATE_VERIFY_FAILED` alırsanız koşucu otomatik olarak `/etc/ssl/cert.pem` kullanır.

## Proje Yapısı

```text
ahmet/
├── deneme.py                 # Tek komutla uçtan uca demo, guardrail testleri ve simülasyon
├── PLAN.md                   # Strateji, mimari, önceliklendirme ve takip zamanlaması
├── CLAUDE.md                 # Altın kurallar ve geliştirme özeti
├── docs/SCENARIOS.md         # A–H senaryo kataloğu, persona boyutları, metrikler
├── agent/
│   ├── config.py             # .env yükleyici, ağ allowlist, kill switch
│   ├── models.py             # LeadState, Quote, PersonaProfile (7 gösterge), Event modelleri
│   ├── db.py                 # SQLite tek müşteri bağlamı, event dedupe, atomik tek sipariş
│   ├── guardrails.py         # Deterministik fiyat, garanti, izin, açık-evet, tek-sipariş, PII kapıları
│   ├── sandbox_client.py     # SandboxClient arayüzü + HttpSandboxClient + MockSandboxServer
│   ├── llm_client.py         # OpenAI HTTP istemcisi + offline deterministik satış motoru
│   ├── persona_reader.py     # Dealer's Life 7 gizli gösterge & 6 arketip okuyucu
│   ├── negotiator.py         # Marjinal gelir çoklu /quotes + 6 adımlı ödün merdiveni
│   ├── scheduler.py          # 1.000 lead önceliklendirme + saat dilimi / takip ritmi
│   ├── channels.py           # Sesli (ilk 30 sn), WhatsApp, E-posta biçimlendiriciler (TR/EN/DE)
│   ├── planner.py            # Durum makinesi, evet sınıflandırıcı, guardrail yeniden yazım döngüsü
│   ├── worker.py             # Olay güdümlü worker, kanal izolasyonu, karar logları
│   ├── simulator.py          # ABD/AB/Diğer dağılımlı sentetik persona & A–H senaryo simülatörü
│   ├── evaluator.py          # 2 katmanlı puanlayıcı + gelir/sepet/tahmin metrikleri + A/B raporu
│   └── dashboard.py          # Jüri sunumu için HTML + CLI özet paneli
└── tests/
    └── test_guardrails_and_flow.py
```
