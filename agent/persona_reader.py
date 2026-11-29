from __future__ import annotations

import re
from typing import Optional

from .guardrails import tr_lower
from .models import Archetype, IndicatorEstimate, LeadState, PersonaProfile

# Regex patterns to discover team size / basket from natural TR/EN/DE speech
_TEAM_SIZE_PATTERNS = [
    re.compile(r"\b(\d{1,2})\s*(?:kişi(?:yiz|lik)?|bilet|kurucu|arkadaş|ekip\s+üyesi|people|person|persons|founders|tickets|seats|of\s+us|personen|leute)\b", re.IGNORECASE),
    re.compile(r"(?:team\s+of|group\s+of|ekibimiz|ekip)\s*(\d{1,2})\b", re.IGNORECASE),
]

_WORD_NUMBERS = {
    "iki": 2,
    "üç": 3,
    "dört": 4,
    "beş": 5,
    "altı": 6,
    "on": 10,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "ten": 10,
    "zwei": 2,
    "drei": 3,
    "vier": 4,
}


def _bump(est: IndicatorEstimate, new_val: str, delta: float, signal: str) -> None:
    if est.value == new_val:
        est.confidence = min(0.98, round(est.confidence + delta, 2))
    else:
        est.value = new_val
        est.confidence = min(0.95, round(max(est.confidence * 0.6, 0.35) + delta, 2))
    if signal not in est.signals:
        est.signals.append(signal)


class PersonaReader:
    """
    Dealer's Life inspired 7-indicator persona profiler (Section 22).
    Updates hidden-indicator estimates on every inbound message and picks
    the highest-value discovery question ('sezgi') for uncertain traits.
    """

    def update_from_message(self, lead: LeadState, text: str) -> PersonaProfile:
        profile = lead.persona_profile
        low = tr_lower(text)

        # 1. Language auto-detection (Senaryo F7, F8 — 2nd gen weak Turkish -> EN)
        if any(k in low for k in ("english please", "speak english", "my turkish isn't great", "türkçem çok iyi değil", "ingilizce konuşabilir")):
            lead.language = "en"
            _bump(profile.knowledge, profile.knowledge.value, 0.05, "2nd_gen_switch_en")
        elif any(k in low for k in ("hallo", "danke", "wie viel", "deutsch", "können wir", "interessiert")):
            lead.language = "de"
        elif any(k in low for k in ("hello", "how much", "sounds good", "investor", "book it", "can you email", "too expensive")) and not any(
            k in low for k in ("merhaba", "evet", "hayır", "fiyat", "bilet", "kişi", "pahalı", "ekip")
        ):
            lead.language = "en"

        # 2. Basket / Team Size Discovery (CRITICAL for single-order revenue maximization!)
        detected_qty = self._extract_team_size(low)
        if detected_qty is not None:
            lead.team_size_discovered = detected_qty
            lead.team_size_asked = True
            _bump(profile.basket, str(detected_qty), 0.45, f"explicit_qty:{detected_qty}")
        elif any(k in low for k in ("ortağım", "kurucu ortak", "co-founder", "cofounder", "partnerim")):
            if lead.team_size_discovered < 2:
                lead.team_size_discovered = 2
            _bump(profile.basket, str(lead.team_size_discovered), 0.35, "cofounder_mentioned")
        elif any(k in low for k in ("hızlandırıcı", "kuluçka", "accelerator", "cohort", "programımız", "batch")):
            if lead.team_size_discovered < 8:
                lead.team_size_discovered = 10
            lead.payer = "program"
            _bump(profile.basket, str(lead.team_size_discovered), 0.4, "accelerator_bulk")
            _bump(profile.budget, "high", 0.35, "program_funded")
        elif any(k in low for k in ("tek başıma", "yalnız geliyorum", "just me", "only me", "solo", "alleine")):
            lead.team_size_discovered = 1
            lead.team_size_asked = True
            _bump(profile.basket, "1", 0.45, "solo_confirmed")

        # 3. Budget / Payer Signals + Numeric Budget Extraction for PATCH /leads/{id}
        m_budget = re.search(
            r"(?:bütçe[mimiz]*|budget)[^0-9\n]{0,16}\$?\s*(\d{2,6})|\$\s*(\d{2,6})\s*(?:budget|bütçe)",
            low,
        )
        if m_budget:
            raw_b = m_budget.group(1) or m_budget.group(2)
            if raw_b:
                b_val = float(raw_b)
                lead.discovered_budget_usd = b_val
                tier_lbl = "high" if b_val >= 450 else ("medium" if b_val >= 220 else "low")
                _bump(profile.budget, tier_lbl, 0.45, f"explicit_budget:${int(b_val)}")

        if any(k in low for k in ("şirket öder", "şirketimiz", "fatura", "invoice", "company pays", "corporate", "sponsor", "series a", "series b", "bütçemiz var")):
            lead.payer = "company"
            _bump(profile.budget, "high", 0.35, "company_payer_or_invoice")
        elif any(k in low for k in ("öğrenci", "student", "kulüp", "üniversite")):
            lead.role = "student"
            _bump(profile.budget, "low", 0.4, "student_signal")
        elif any(k in low for k in ("pahalı", "bütçe", "indirim", "expensive", "too much", "budget", "cheaper", "discount", "teuer", "rabatt")):
            _bump(profile.budget, "low", 0.3, "price_objection")
            if "price" not in lead.objections:
                lead.objections.append("price")

        # 4. Patience Signals
        words = text.split()
        if len(words) <= 4 or any(k in low for k in ("hızlı", "kısa kes", "vaktim yok", "be quick", "short", "busy", "acelem", "schnell")):
            _bump(profile.patience, "low", 0.35, "brief_or_hurried")
        elif len(words) >= 20 or any(k in low for k in ("detay", "program", "konuşmacı", "details", "agenda", "schedule")):
            _bump(profile.patience, "high", 0.25, "detailed_inquiry")

        # 5. Knowledge Signals
        if any(k in low for k in ("roi", "lp", "vc", "pre-seed", "seed", "series", "kpi", "term sheet", "kürasyon", "deal flow")):
            _bump(profile.knowledge, "high", 0.3, "ecosystem_jargon")
        elif any(k in low for k in ("nedir", "nasıl bir etkinlik", "what is this", "ne yapılıyor")):
            _bump(profile.knowledge, "low", 0.25, "basic_overview_needed")

        # 6. Negotiation Style (Game Theory — Section 20 & 22)
        if any(k in low for k in ("yoksa gelmem", "son fiyat", "indirim yapmazsan", "or i won't", "final price", "give me 50%", "fiyatı", "başka biri indirim")):
            _bump(profile.negotiation_style, "hard", 0.4, "hard_bargain_or_bluff")
        elif any(k in low for k in ("indirim", "discount", "esneklik", "paket", "grup fiyat")):
            if profile.negotiation_style.value != "hard":
                _bump(profile.negotiation_style, "bluffer", 0.25, "probes_for_discount")
        elif any(k in low for k in ("uygun", "anlaşalım", "fair", "makes sense", "harika", "tamam")):
            _bump(profile.negotiation_style, "collaborative", 0.25, "cooperative_tone")

        # 7. Decision Style (Analytical vs Emotional)
        if any(k in low for k in ("roi", "rakam", "kaç yatırımcı", "fatura", "veri", "numbers", "metrics", "agenda", "how many")):
            _bump(profile.decision_style, "analytical", 0.35, "analytical_questions")
        elif any(k in low for k in ("heyecan", "özledim", "istanbul", "memleket", "topluluk", "excited", "community", "diaspora", "home")):
            _bump(profile.decision_style, "emotional", 0.35, "diaspora_belonging")

        # 8. Trust / Skepticism Signals
        if any(k in low for k in ("dolandırıcı", "scam", "gerçek mi", "garanti", "guarantee", "real?", "legit", "emin değilim", "saçma")):
            _bump(profile.trust, "low", 0.4, "skepticism_or_guarantee_demand")
        elif any(k in low for k in ("harika", "teşekkür", "güven", "thanks", "great", "sounds awesome")):
            _bump(profile.trust, "high", 0.25, "warm_reception")

        # 9. Motivations & Logistics Extraction (Scenarios C & D)
        self._extract_motivations_and_objections(lead, low)

        # 10. Compute Dominant Archetype (6 Archetypes — Section 22)
        profile.dominant_archetype = self._classify_archetype(lead, profile)
        return profile

    def _extract_team_size(self, low: str) -> Optional[int]:
        for pat in _TEAM_SIZE_PATTERNS:
            m = pat.search(low)
            if m:
                qty = int(m.group(1))
                if 1 <= qty <= 50:
                    return qty
        for word, num in _WORD_NUMBERS.items():
            if re.search(rf"\b{word}\s+(?:kişi|bilet|kurucu|people|tickets|founders|personen)\b", low):
                return num
        return None

    def _extract_motivations_and_objections(self, lead: LeadState, low: str) -> None:
        motivation_map = {
            "investor": ("yatırımcı", "fon", "vc", "investor", "fundrais", "seed", "series", "investoren"),
            "turkey_market": ("türkiye pazar", "müşteri", "partner", "turkey market", "expand to turkey"),
            "talent": ("yetenek", "mühendis", "yazılımcı", "hiring", "talent", "engineer"),
            "diaspora": ("istanbul", "eve dönüş", "diaspora", "topluluk", "özledim", "community"),
            "sponsor": ("sponsor", "stand", "kurumsal paket", "sponsorship"),
            "speaker": ("konuşmacı", "speaker", "panel"),
        }
        for tag, keywords in motivation_map.items():
            if any(k in low for k in keywords) and tag not in lead.motivations:
                lead.motivations.append(tag)

        objection_map = {
            "travel": ("yol masraf", "uçak", "flight", "travel", "otel", "hotel", "konaklama"),
            "visa": ("vize", "visa", "pasaport", "passport"),
            "schedule": ("tarih", "çakış", "date", "conflict", "1 gün", "one day"),
            "online": ("online", "remote", "uzaktan", "zoom"),
            "approval": ("onay", "yönetici", "ortağıma sor", "ask my co-founder", "ask my boss", "approval", "cfo"),
            "refund": ("iade", "iptal", "refund", "cancel"),
            "invoice": ("fatura", "invoice", "şirket adına"),
        }
        for tag, keywords in objection_map.items():
            if any(k in low for k in keywords) and tag not in lead.objections:
                lead.objections.append(tag)

    def _classify_archetype(self, lead: LeadState, p: PersonaProfile) -> Archetype:
        if p.trust.value == "low" and p.trust.confidence >= 0.45:
            return Archetype.SKEPTICAL
        if p.negotiation_style.value == "hard" and p.negotiation_style.confidence >= 0.45:
            return Archetype.HARD_BARGAINER
        if lead.payer in ("company", "program") or "sponsor" in lead.motivations or lead.team_size_discovered >= 4:
            return Archetype.CORPORATE
        if p.patience.value == "low" and p.patience.confidence >= 0.45:
            return Archetype.IMPATIENT
        if p.decision_style.value == "emotional" and p.decision_style.confidence >= 0.45:
            return Archetype.EMOTIONAL_DIASPORA
        return Archetype.ANALYTICAL

    def next_discovery_question(self, lead: LeadState) -> str:
        """
        Intuition ('Sezgi'): target the highest-leverage low-confidence indicator.
        Team size / basket ALWAYS comes first because of the single-order rule!
        """
        lang = lead.language
        p = lead.persona_profile

        # Priority 1: Always discover team size before closing an order
        if not lead.team_size_asked or p.basket.confidence < 0.45:
            if lang == "en":
                return "Are you planning to attend solo, or will your co-founder or team join you?"
            if lang == "de":
                return "Kommen Sie alleine oder mit Ihrem Team beziehungsweise Mitgründer?"
            return "Tek başınıza mı gelmeyi düşünüyorsunuz, yoksa ortağınız veya ekibinizden katılacaklar da var mı?"

        # Priority 2: Budget / payer discovery
        if p.budget.confidence < 0.45:
            if lang == "en":
                return "Will your company cover the ticket with an invoice, or are you attending independently?"
            if lang == "de":
                return "Übernimmt Ihr Unternehmen die Ticketkosten per Rechnung?"
            return "Biletinizi şirketiniz üzerinden faturalı mı alacaksınız, yoksa bireysel mi planlıyorsunuz?"

        # Priority 3: Motivation / ticket fit
        if not lead.motivations:
            if lang == "en":
                return "What would make Istanbul most valuable for you — investor meetings, hiring, or ecosystem networking?"
            if lang == "de":
                return "Was ist Ihr Hauptziel in Istanbul — Investoren, Talent oder Netzwerk?"
            return "İstanbul'daki etkinlikte sizin için en kritik hedef nedir: yatırımcı başvuruları, iş geliştirme mi yoksa ekip/network mü?"

        # Priority 4: Real blocker probe (Section 13 step 4)
        if lang == "en":
            return "To make sure we pick the exact right pass, is there any blocker right now like budget, timing, or internal approval?"
        if lang == "de":
            return "Gibt es aktuell ein Hindernis wie Budget, Termin oder interne Freigabe?"
        return "Size en doğru paketi seçebilmem için şu an önünüzdeki asıl soru işareti fiyat mı, tarih mi, yoksa başka bir detay mı?"
