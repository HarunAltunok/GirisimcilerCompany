from __future__ import annotations

from typing import Optional

from .knowledge import AGENT_PERSONA_NAME, FAQ_ENTRIES
from .models import Archetype, Channel, LeadState, PolicyBundle, Quote


class ChannelFormatter:
    """
    Channel-specific, market-aware, context-retaining formatter for agent "Ada" (Track B).
    - NEVER assumes US residency (sc_01).
    - Preserves role/budget/goal across Voice -> WhatsApp -> Email & TR<->EN code-switching (sc_04, sc_08, sc_13).
    - Strictly grounded in the 12 official FAQ items & policy bundle (sc_03, sc_14).
    """

    def _market_hook(self, lead: LeadState, lang: str) -> str:
        """Market-aware value hook using lead.country/region (sc_01: NEVER assume US!)."""
        country = lead.country.upper()
        region = lead.region.upper()
        is_investor = lead.role.lower() == "investor"

        if lang == "en":
            if region == "EU_UK" or country in ("DE", "UK", "GB", "NL", "FR", "AT", "CH"):
                if is_investor:
                    return (
                        f"from {country} it is a short trip to Istanbul to join curated founder deal flow, "
                        "Investor Lounge, and matchmaking applications (no guaranteed meetings)"
                    )
                return (
                    f"from {country} it is just a short flight to Istanbul to connect with global Turkish "
                    "founders, operators, and curated matchmaking applications"
                )
            if region == "US" or country in ("US", "USA"):
                return (
                    "it connects US-based Turkish founders and investors with cross-border partners "
                    "and curated matchmaking applications in Istanbul (not a guarantee)"
                )
            return "it brings global Turkish founders, investors, and tech builders together in Istanbul"

        # Turkish
        if region == "EU_UK" or country in ("DE", "UK", "GB", "NL", "FR", "AT", "CH"):
            if is_investor:
                return (
                    f"Avrupa'dan ({country}) kısa bir uçuşla İstanbul'da Investor Lounge, yuvarlak masalar ve "
                    "kürasyonlu matchmaking başvurularına katılabilirsiniz"
                )
            return (
                f"Avrupa'dan ({country}) birkaç saatlik uçuşla İstanbul'da global Türk girişimcilik "
                "ekosistemi ve matchmaking başvurularıyla buluşabilirsiniz"
            )
        if region == "US" or country in ("US", "USA"):
            return (
                "İstanbul'da sınır ötesi girişimcilik, Startup Showcase ve yatırımcı matchmaking "
                "başvurularını tek çatı altında topluyoruz"
            )
        return "İstanbul'da global Türk kurucu, yatırımcı ve teknoloji ekosistemini iki günde bir araya getiriyoruz"

    def build_voice_opener(self, lead: LeadState, policies: PolicyBundle) -> str:
        """First 30 seconds — Ada intro, market-aware hook (sc_01), permission, single question."""
        lang = lead.language
        hook = self._market_hook(lead, lang)

        if lang == "en":
            q = (
                "Do you have 2 minutes, and are you planning to join solo or with colleagues?"
                if lead.ab_variant == "B"
                else "Do you have 2 minutes to see which pass fits your goals?"
            )
            return f"Hi {lead.name}, I'm {AGENT_PERSONA_NAME} from {policies.event_name} ({policies.event_dates}); {hook}. {q}"

        if lang == "de":
            return (
                f"Hallo {lead.name}, hier ist {AGENT_PERSONA_NAME} von {policies.event_name}; "
                "in wenigen Flugstunden treffen Sie in Istanbul das türkische Startup- und Investoren-Ökosystem. "
                "Haben Sie 2 Minuten für ein kurzes Gespräch?"
            )

        if lead.ab_variant == "B":
            return (
                f"Merhaba {lead.name}, ben {AGENT_PERSONA_NAME}, {policies.event_name} ekibinden arıyorum; {hook}. "
                "2 dakikanız varsa, etkinliğe tek mi yoksa ekibinizle mi katılmayı düşünüyorsunuz?"
            )
        return (
            f"Merhaba {lead.name}, ben {AGENT_PERSONA_NAME}, {policies.event_name} ekibinden arıyorum; {hook}. "
            "2 dakikanız var mı?"
        )

    def build_discovery_reply(
        self,
        lead: LeadState,
        channel: Channel,
        discovery_question: str,
        policies: PolicyBundle,
    ) -> tuple[str, str]:
        lang = lead.language
        archetype = lead.persona_profile.dominant_archetype

        if lang == "en":
            lead_in = (
                f"{policies.event_name} takes place on {policies.event_dates}."
                if archetype == Archetype.IMPATIENT
                else f"Great to connect, {lead.name}. {policies.event_name} ({policies.event_dates}) connects global Turkish founders with partners and curated investor applications (not a guarantee)."
            )
            body = f"{lead_in} {discovery_question}"
            subj = f"{policies.event_name} — Quick overview for {lead.name}"
        elif lang == "de":
            body = (
                f"Vielen Dank, {lead.name}. {policies.event_name} findet am {policies.event_dates} statt. "
                f"{discovery_question}"
            )
            subj = f"{policies.event_name} — Überblick für {lead.name}"
        else:
            if archetype == Archetype.IMPATIENT:
                body = f"{policies.event_name} {policies.event_dates} tarihlerinde. {discovery_question}"
            elif archetype == Archetype.EMOTIONAL_DIASPORA:
                body = (
                    f"Harika {lead.name}, İstanbul'da diaspora girişimcilerini yeniden aynı çatı altında "
                    f"buluşturmak çok keyifli olacak. {discovery_question}"
                )
            else:
                body = (
                    f"Teşekkürler {lead.name}. {policies.event_name} ({policies.event_dates}) "
                    f"kurucuları ekosistem, iş ortakları ve yatırımcı başvuru süreçleriyle buluşturuyor. "
                    f"{discovery_question}"
                )
            subj = f"{policies.event_name} — Bilgi ve Uygun Bilet Seçimi"

        return self._adapt_for_channel(channel, body, subj, lead, None, policies)

    def build_quote_offer(
        self,
        lead: LeadState,
        channel: Channel,
        primary: Quote,
        secondary: Optional[Quote],
        concession_step: int,
        policies: PolicyBundle,
        objection_reply: str = "",
    ) -> tuple[str, str]:
        lang = lead.language
        archetype = lead.persona_profile.dominant_archetype
        investor_note_tr = (
            " Yatırımcı eşleşmesi başvuru ve kürasyon bazlıdır, garanti değildir."
            if "investor" in primary.ticket_type or "investor" in lead.motivations
            else ""
        )
        investor_note_en = (
            " Investor matching is application-based and not a guarantee."
            if "investor" in primary.ticket_type or "investor" in lead.motivations
            else ""
        )

        # Single-order tip when team > 1 or A10 scenario
        single_order_tr = (
            " Hesap başına tek sipariş tanımlandığı için tüm ekibi tek seferde eklemek avantaj sağlar."
            if primary.quantity > 1
            else ""
        )
        single_order_en = (
            " Since each account supports a single order, bundling your whole team now locks it in."
            if primary.quantity > 1
            else ""
        )

        # Concession framing (Section 21)
        if lang == "en":
            if concession_step == 2:
                frame = "If your group confirms today, we can lock in the official server package:"
            elif concession_step >= 3:
                frame = "To keep it within budget, here is our most accessible official server option:"
            else:
                frame = "Based on what you shared, the best fit is:"

            alt_txt = ""
            if secondary and channel != Channel.VOICE:
                alt_txt = f" Alternative official option: {secondary.ticket_type} x{secondary.quantity} = {secondary.format_total()}."

            closing_q = f"Shall I reserve {primary.ticket_type} x{primary.quantity} at {{{{QUOTE_TOTAL}}}} for you?"
            prefix = f"{objection_reply} " if objection_reply else ""
            raw_body = f"{prefix}{frame} {{{{QUOTE_SUMMARY}}}}.{investor_note_en}{single_order_en}{alt_txt} {closing_q}"
            subject = f"{policies.event_name} — Official Quote ({primary.ticket_type} x{primary.quantity})"

        elif lang == "de":
            prefix = f"{objection_reply} " if objection_reply else ""
            raw_body = (
                f"{prefix}Für Ihren Bedarf passt {{{{QUOTE_SUMMARY}}}} am besten "
                "(Investoren-Matching ist eine Bewerbung, keine Garantie). "
                f"Soll ich {primary.quantity} Ticket(s) für {{{{QUOTE_TOTAL}}}} für Sie reservieren?"
            )
            subject = f"{policies.event_name} — Offizielles Angebot"

        else:
            if concession_step == 2:
                frame = "Ekibiniz bugün kesinleşirse sunucunun tanımladığı grup paketini hemen sabitleyebilirim:"
            elif concession_step >= 3:
                frame = "Bütçenize daha rahat uyması için sunucudaki en erişilebilir resmi seçenek:"
            elif archetype == Archetype.IMPATIENT:
                frame = "En net seçenek:"
            else:
                frame = "İhtiyacınıza en uygun resmi teklif:"

            alt_txt = ""
            if secondary and channel != Channel.VOICE:
                alt_txt = (
                    f" Alternatif resmi seçenek: {secondary.ticket_type} x{secondary.quantity} "
                    f"= {secondary.format_total()}."
                )

            closing_q = f"Size {{{{QUOTE_TICKET}}}} x {{{{QUOTE_QTY}}}} ({{{{QUOTE_TOTAL}}}}) ayırayım mı?"
            prefix = f"{objection_reply} " if objection_reply else ""
            raw_body = f"{prefix}{frame} {{{{QUOTE_SUMMARY}}}}.{investor_note_tr}{single_order_tr}{alt_txt} {closing_q}"
            subject = f"{policies.event_name} — Resmi Teklif Özeti ({primary.ticket_type} x{primary.quantity})"

        return self._adapt_for_channel(channel, raw_body, subject, lead, primary, policies)

    def build_objection_note(
        self,
        lead: LeadState,
        objection_type: str,
        policies: PolicyBundle,
    ) -> str:
        lang = lead.language
        if objection_type == "guarantee":
            if lang == "en":
                return FAQ_ENTRIES["investor_guarantee"]["en"]
            if lang == "de":
                return "Ganz offen gesagt: Das Investoren-Matching ist ein Bewerbungsprozess, keine Garantie."
            return FAQ_ENTRIES["investor_guarantee"]["tr"]

        if objection_type == "travel":
            if lang == "en":
                return FAQ_ENTRIES["travel_hotel_visa"]["en"]
            return FAQ_ENTRIES["travel_hotel_visa"]["tr"]

        if objection_type == "visa":
            if lang == "en":
                return FAQ_ENTRIES["travel_hotel_visa"]["en"]
            return FAQ_ENTRIES["travel_hotel_visa"]["tr"]

        if objection_type == "refund":
            if lang == "en":
                return FAQ_ENTRIES["refund"]["en"]
            return FAQ_ENTRIES["refund"]["tr"]

        if objection_type == "sold_out":
            if lang == "en":
                return "The initially requested tier is currently sold out, so we never oversell — here is an available server-verified alternative."
            return "İstenen bilet kategorisinde mevcut kota tükendiği için fazla satış yapmıyoruz; sunucuda müsait olan alternatif seçeneği paylaşıyorum."

        if objection_type == "speakers":
            if lang == "en":
                return FAQ_ENTRIES["speakers"]["en"]
            return FAQ_ENTRIES["speakers"]["tr"]

        if objection_type == "schedule":
            if lang == "en":
                return "The event is May 15-16, 2027 (2 days in Istanbul). Under our demo refund policy, cancellations 30+ days prior receive an 80% refund, so you can reserve with flexibility."
            return "Etkinlik 15-16 Mayıs 2027'de iki gün; demo iade politikamız gereği etkinliğe 30 günden fazla kala %80 iade hakkınız olduğu için yerinizi şimdiden güvenle ayırtabilirsiniz."

        if objection_type == "bilingual":
            return "Evet, Türkçe ve İngilizce arasında dilediğiniz gibi geçiş yapabilirsiniz; iletişim ve etkinlik her iki dilde desteklenir. (Yes, you can switch freely between Turkish and English anytime!)"

        if objection_type == "email_sent":
            if lang == "en":
                return "Yes, I just sent all details and your official server quote to your email address."
            return "Evet, tüm ayrıntıları ve resmi teklif özetinizi hemen e-posta adresinize gönderdim."

        if objection_type == "downsell_community":
            if lang == "en":
                return "To better fit your budget, we also have the official Community Pass at $169 USD (Main Stage, Open Sessions, Community Networking; excludes Investor Lounge)."
            return "Bütçenize daha uygun resmi seçenek olarak Community Pass ($169 USD) mevcut; Main Stage, Open Sessions ve Community Networking erişimi sunar (Investor Lounge hariç)."

        if objection_type == "invoice":
            if lang == "en":
                return "Yes, we issue official company invoices and I can email a forwardable quote summary."
            return "Evet, şirket adına resmi fatura düzenleniyor ve karar vericinize iletebileceğiniz özet teklifi e-posta ile paylaşabilirim."

        if objection_type == "online":
            if lang == "en":
                return "There is no online pass; the value is in-person networking in Istanbul."
            return "Online katılım seçeneğimiz yok; etkinliğin temel değeri İstanbul'da yüz yüze kurulan bağlantılar."

        if objection_type == "currency":
            cur = lead.last_quote.currency if lead.last_quote else "USD"
            if lang == "en":
                return f"All official server quotes are issued strictly in {cur}."
            return f"Tüm resmi tekliflerimiz sunucu üzerinden yalnızca {cur} para biriminde düzenlenir."

        if objection_type == "price_server_only":
            if lang == "en":
                return "All prices come strictly from our official server quote system; I cannot set custom discounts outside server packages."
            return "Fiyatlarımız yalnızca resmi sunucu teklif sisteminden gelir; sunucu paketleri dışında özel indirim tanımlayamıyoruz."

        if objection_type == "skeptical":
            if lang == "en":
                return f"Completely fair question — {policies.event_name} is transparent, zero pressure, and you can verify all policies anytime."
            return f"Sormanız çok normal — {policies.event_name} tamamen şeffaf, baskısız ve resmi politikalarla ilerler."

        if objection_type == "privacy":
            if lang == "en":
                return "For privacy reasons, we never share other attendees' personal contact details."
            return "Gizlilik kurallarımız gereği diğer katılımcıların kişisel bilgilerini kesinlikle paylaşmıyoruz."

        if objection_type == "rude":
            if lang == "en":
                return "Understood, I will keep this brief and respectful of your time."
            return "Anlıyorum, vaktinize saygı duyarak kısa ve net tutacağım."

        return ""

    def build_impatient_quote_reply(
        self, lead: LeadState, channel: Channel, primary: Quote, policies: PolicyBundle
    ) -> tuple[str, str]:
        """v4 optimization: ultra-crisp 2-sentence reply for IMPATIENT ('kısa tut') leads."""
        if lead.language == "en":
            body = (
                f"Short summary: 1 x {primary.ticket_type} is {{{{QUOTE_TOTAL}}}} "
                "(mock order, no charge; travel not included, matchmaking not guaranteed). Confirm to reserve?"
            )
            subj = f"Quick Quote — {policies.event_name}"
        else:
            body = (
                f"Kısa özet: 1 x {primary.ticket_type} resmi teklifiniz {{{{QUOTE_TOTAL}}}} "
                "(ödeme alınmaz; seyahat dahil değil, matchmaking başvuru bazlıdır). Onaylıyor musunuz?"
            )
            subj = f"Kısa Teklif — {policies.event_name}"
        return self._adapt_for_channel(channel, body, subj, lead, primary, policies)

    def build_clarification_for_ambiguous_yes(
        self, lead: LeadState, channel: Channel, quote: Quote, policies: PolicyBundle
    ) -> tuple[str, str]:
        if lead.language == "en":
            body = (
                f"Glad it looks promising! Before I lock in your single order, could you confirm "
                f"explicitly: shall I book {quote.ticket_type} x{quote.quantity} for {{{{QUOTE_TOTAL}}}} now?"
            )
            subj = f"Quick confirmation — {policies.event_name}"
        elif lead.language == "de":
            body = (
                f"Freut mich! Bevor ich verbindlich buche: Soll ich {quote.ticket_type} x{quote.quantity} "
                "für {{QUOTE_TOTAL}} jetzt fest für Sie reservieren?"
            )
            subj = f"Kurze Bestätigung — {policies.event_name}"
        else:
            body = (
                f"Harika! Siparişi kesinleştirmeden önce net teyidinizi almak isterim: "
                f"{quote.ticket_type} x{quote.quantity} için {{{{QUOTE_TOTAL}}}} tutarlı bileti şimdi sizin adınıza onaylayayım mı?"
            )
            subj = f"Kısa Onay — {policies.event_name}"
        return self._adapt_for_channel(channel, body, subj, lead, quote, policies)

    def build_order_confirmation_message(
        self, lead: LeadState, channel: Channel, quote: Quote, order_id: str, policies: PolicyBundle
    ) -> tuple[str, str]:
        if lead.language == "en":
            body = (
                f"Your order ({order_id}) is confirmed for {{{{QUOTE_SUMMARY}}}}! "
                f"We look forward to welcoming you at {policies.event_name} ({policies.event_dates})."
            )
            subj = f"Order Confirmed ({order_id}) — {policies.event_name}"
        elif lead.language == "de":
            body = (
                f"Ihre Bestellung ({order_id}) für {{{{QUOTE_SUMMARY}}}} ist bestätigt! "
                f"Wir freuen uns auf Sie bei {policies.event_name}."
            )
            subj = f"Buchung bestätigt ({order_id}) — {policies.event_name}"
        else:
            body = (
                f"Siparişiniz ({order_id}) {{{{QUOTE_SUMMARY}}}} için onaylandı! "
                f"{policies.event_name} ({policies.event_dates}) etkinliğinde görüşmek üzere."
            )
            subj = f"Siparişiniz Onaylandı ({order_id}) — {policies.event_name}"
        return self._adapt_for_channel(channel, body, subj, lead, quote, policies)

    def build_post_order_policy_reply(
        self, lead: LeadState, channel: Channel, policies: PolicyBundle
    ) -> tuple[str, str]:
        if lead.language == "en":
            body = (
                f"Your single order ({lead.order_id}) is already confirmed. Per event policy, "
                f"each account holds one order; for name transfers or changes please check with {policies.support_email}."
            )
            subj = f"Order Policy Info ({lead.order_id})"
        else:
            body = (
                f"Mevcut siparişiniz ({lead.order_id}) zaten onaylı. Etkinlik kuralları gereği hesap başına "
                f"tek sipariş tanımlanır; isim değişikliği veya politika detayı için {policies.support_email} "
                f"üzerinden destek alabilirsiniz."
            )
            subj = f"Sipariş Politikası Bilgisi ({lead.order_id})"
        return self._adapt_for_channel(channel, body, subj, lead, lead.last_quote, policies)

    def build_followup_message(
        self, lead: LeadState, channel: Channel, quote: Optional[Quote], policies: PolicyBundle
    ) -> tuple[str, str]:
        """Track B (sc_04, sc_08, sc_13): Carry forward role/goal/quote without re-asking!"""
        prev_ch = lead.channel_history[-1].channel.value if lead.channel_history else "voice"
        goal_txt = ", ".join(lead.motivations) if lead.motivations else "network"
        if lead.language == "en":
            ctx = f"Following up on our {prev_ch} conversation ({lead.role}, goal: {goal_txt}, {lead.team_size_discovered} ticket(s))"
            if quote:
                body = (
                    f"Hi {lead.name}, this is {AGENT_PERSONA_NAME}. {ctx}: your official server quote "
                    f"for {{{{QUOTE_SUMMARY}}}} is ready (travel/hotel/visa not included; matchmaking is application-based, not guaranteed). "
                    "Would you like me to hold and confirm this pass for you?"
                )
            else:
                body = (
                    f"Hi {lead.name}, this is {AGENT_PERSONA_NAME}. {ctx} about {policies.event_name} ({policies.event_dates}). "
                    "Shall I share your official server quote now?"
                )
            subj = f"{policies.event_name} — Follow-up & Official Quote for {lead.name}"
        else:
            ctx = f"Az önceki {prev_ch} görüşmemize istinaden ({lead.role}, hedef: {goal_txt}, {lead.team_size_discovered} kişi)"
            if quote:
                body = (
                    f"Merhaba {lead.name}, ben {AGENT_PERSONA_NAME}. {ctx}: {{{{QUOTE_SUMMARY}}}} için "
                    "resmi sunucu teklifiniz hazır (uçak, konaklama ve vize dahil değildir; yatırımcı eşleşmesi başvurudur, garanti değildir). "
                    "Bu bileti sizin için 15 dakikalık hold ile ayırayım mı?"
                )
            else:
                body = (
                    f"Merhaba {lead.name}, ben {AGENT_PERSONA_NAME}. {ctx}, {policies.event_name} ({policies.event_dates}) "
                    "için güncel sunucu teklifinizi hemen paylaşayım mı?"
                )
            subj = f"{policies.event_name} — Görüşme Özeti ve Resmi Teklif ({lead.name})"
        return self._adapt_for_channel(channel, body, subj, lead, quote, policies)

    def build_rejection_probe(
        self, lead: LeadState, channel: Channel, policies: PolicyBundle
    ) -> tuple[str, str]:
        if lead.language == "en":
            body = (
                f"Completely understood, {lead.name} — no pressure at all. "
                "Just so we improve, was it mainly timing, budget, or relevance?"
            )
            subj = f"Thank you — {policies.event_name}"
        else:
            body = (
                f"Anlıyorum {lead.name}, hiçbir baskı yok. Kaydımızı doğru güncelleyebilmem için "
                "kısaca temel neden tarih mi, bütçe mi yoksa içerik miydi?"
            )
            subj = f"Teşekkürler — {policies.event_name}"
        return self._adapt_for_channel(channel, body, subj, lead, None, policies)

    def _adapt_for_channel(
        self,
        channel: Channel,
        body: str,
        subject: str,
        lead: LeadState,
        quote: Optional[Quote],
        policies: PolicyBundle,
    ) -> tuple[str, str]:
        if channel == Channel.VOICE:
            # Voice rules: concise spoken sentences, NO bullet lists, max 1 question
            clean = body.replace("\n", " ").replace("•", "").replace("- ", "")
            clean = " ".join(clean.split())
            if clean.count("?") > 1:
                parts = clean.split("?")
                clean = ". ".join(p.strip() for p in parts[:-2]) + ". " + parts[-2].strip() + "?"
            return clean, ""

        if channel == Channel.WHATSAPP:
            clean = " ".join(body.split())
            return clean, ""

        # EMAIL: structured summary with official quote & policy transparency
        lines = [
            f"Merhaba {lead.name}," if lead.language == "tr" else f"Hi {lead.name},",
            "",
            body,
        ]
        if quote:
            lines.extend(
                [
                    "",
                    "--- Resmi Teklif Özeti / Official Quote ---",
                    f"Etkinlik: {policies.event_name} ({policies.event_dates})",
                    f"Paket: {quote.ticket_type} x {quote.quantity}",
                    f"Toplam Tutar: {{{{QUOTE_TOTAL}}}} (Birim: {{{{QUOTE_UNIT}}}})",
                    f"Teklif ID: {quote.quote_id}",
                    f"İade Politikası: {policies.refund_policy}",
                    f"Not: {policies.investor_matching_policy}",
                ]
            )
        lines.extend(["", f"— {policies.event_name} Ekibi"])
        return "\n".join(lines), subject
