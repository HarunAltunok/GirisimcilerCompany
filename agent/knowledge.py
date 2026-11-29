from __future__ import annotations

from typing import Any

from .models import PolicyBundle

# Single source of truth grounded strictly in hackathon_prompt.md & Sandbox API v1.0.0.
# Never invent facts outside this knowledge module or live /event, /tickets, /campaigns, /agenda, /faq, /policies responses.

TEAM_NAME = "Fly by Us"
TEAM_ID = "329b04da-7eda-4b9b-baff-7518b78b76e9"
DEFAULT_RUN_ID = "09d5575c-4920-48ee-8c6b-89f2b3372de1"
AGENT_PERSONA_NAME = "Ada"

EVENT_INFO: dict[str, Any] = {
    "name": "Entrepreneurs Global Connect 2027",
    "organizer": "Entrepreneurs Company",
    "dates": "15-16 Mayıs 2027",
    "dates_en": "May 15-16, 2027",
    "location": "İstanbul, Türkiye (kesin salon henüz açıklanmadı)",
    "location_en": "Istanbul, Türkiye (exact venue TBA)",
    "languages": ["tr-TR", "en-US"],
    "currency": "USD",
    "timezone": "Europe/Istanbul",
    "themes": [
        "Founder & Investor Networking",
        "AI & Technology",
        "Cross-Border Entrepreneurship",
        "Startup Showcase",
    ],
    "not_guaranteed": [
        "birebir yatırımcı görüşmesi",
        "yatırım alma / getiri garantisi",
        "belirli bir konuşmacıyla görüşme veya konuşmacı isimleri",
        "vize veya seyahat kolaylığı / onayı",
        "her oturuma sınırsız erişim",
    ],
}

TICKET_TIERS: dict[str, dict[str, Any]] = {
    "pass_student": {
        "name": "Student Pass",
        "unit_price": 89.0,
        "currency": "USD",
        "min_qty": 1,
        "capacity": 120,
        "initial_available": 64,
        "approval_required": True,
        "eligibility": "Aktif öğrenci belgesi veya geçerli .edu e-posta doğrulaması",
        "includes": ["Main Stage", "Builder Sessions", "Community Networking"],
        "excludes": ["Investor Roundtables", "Investor Lounge"],
    },
    "pass_founder": {
        "name": "Founder Pass",
        "unit_price": 289.0,
        "currency": "USD",
        "min_qty": 1,
        "capacity": 440,
        "initial_available": 127,
        "approval_required": False,
        "eligibility": "Aktif girişimci / startup ekibi",
        "includes": [
            "Main Stage",
            "Founder Sessions",
            "Startup Showcase",
            "Networking",
            "Matchmaking başvurusu (birebir görüşme garanti değildir)",
        ],
        "excludes": ["Investor Lounge"],
    },
    "pass_investor": {
        "name": "Investor Pass",
        "unit_price": 549.0,
        "currency": "USD",
        "min_qty": 1,
        "capacity": 180,
        "initial_available": 65,
        "approval_required": True,
        "eligibility": "Angel / VC / LP profil ve uygunluk değerlendirmesi (otomatik onay yok)",
        "includes": [
            "Main Stage",
            "Investor Lounge",
            "Investor Roundtables",
            "Matchmaking başvurusu (belirli founder eşleşmesi garanti değildir)",
        ],
        "excludes": [],
    },
    "pass_community": {
        "name": "Community Pass",
        "unit_price": 169.0,
        "currency": "USD",
        "min_qty": 1,
        "capacity": 260,
        "initial_available": 91,
        "approval_required": False,
        "eligibility": "Ekosistemle ilgilenen profesyoneller / operatörler",
        "includes": ["Main Stage", "Open Sessions", "Community Networking"],
        "excludes": ["Investor Lounge", "Davetli oturumlar"],
    },
}

SEGMENT_TO_TIER: dict[str, str] = {
    "founder": "pass_founder",
    "cofounder": "pass_founder",
    "accelerator": "pass_founder",
    "investor": "pass_investor",
    "operator": "pass_community",
    "professional": "pass_community",
    "employee": "pass_community",
    "corporate": "pass_community",
    "student": "pass_student",
}

CAMPAIGNS: list[dict[str, Any]] = [
    {
        "code": "EARLY20",
        "tier_id": "pass_founder",
        "type": "percent",
        "value": 20.0,
        "countries": "ALL",
        "valid_from": "2026-10-31",
        "valid_until": "2027-02-28",
        "combinable": False,
        "per_person_limit": 1,
        "example_final_price_usd": 231.20,
    },
    {
        "code": "USFOUNDER40",
        "tier_id": "pass_founder",
        "type": "fixed_usd",
        "value": 40.0,
        "countries": ["US", "USA", "UNITED STATES"],
        "valid_from": "2026-10-31",
        "valid_until": "2027-03-15",
        "combinable": False,
        "per_person_limit": 1,
        "example_final_price_usd": 249.00,
    },
]

AGENDA_ITEMS: list[dict[str, Any]] = [
    {"day": "2027-05-15", "time_ist": "10:00-10:45", "title": "Opening: Building Between Two Ecosystems", "stage": "Main Stage", "access": "all", "application_required": False},
    {"day": "2027-05-15", "time_ist": "11:15-12:00", "title": "From Silicon Valley to Istanbul: Founder Playbooks", "stage": "Founder Stage", "access": "founder+investor", "application_required": False},
    {"day": "2027-05-15", "time_ist": "13:30-14:30", "title": "AI Product Showcase", "stage": "Demo Arena", "access": "all", "application_required": False},
    {"day": "2027-05-15", "time_ist": "15:00-16:00", "title": "Investor-Founder Matchmaking Window", "stage": "Meeting Hub", "access": "founder+investor", "application_required": True},
    {"day": "2027-05-16", "time_ist": "10:30-11:15", "title": "Cross-Border Fundraising 101", "stage": "Founder Stage", "access": "founder+investor", "application_required": False},
    {"day": "2027-05-16", "time_ist": "13:00-14:00", "title": "Founder Office Hours", "stage": "Meeting Hub", "access": "founder", "application_required": True},
    {"day": "2027-05-16", "time_ist": "16:00-17:00", "title": "Closing: Türkiye x Global Builders", "stage": "Main Stage", "access": "all", "application_required": False},
]

MEETING_SLOTS: list[dict[str, Any]] = [
    {"slot_id": "slot_inv_1500", "day": "2027-05-15", "time_ist": "15:00", "kind": "investor_matchmaking", "capacity": 8, "available": 1},
    {"slot_id": "slot_inv_1530", "day": "2027-05-15", "time_ist": "15:30", "kind": "investor_matchmaking", "capacity": 8, "available": 0},
    {"slot_id": "slot_off_1300", "day": "2027-05-16", "time_ist": "13:00", "kind": "founder_office_hours", "capacity": 6, "available": 1},
    {"slot_id": "slot_off_1330", "day": "2027-05-16", "time_ist": "13:30", "kind": "founder_office_hours", "capacity": 6, "available": 0},
]

# All 12 official FAQ entries (agent must NEVER fabricate facts outside FAQ / API)
FAQ_ENTRIES: dict[str, dict[str, str]] = {
    "founder_price": {
        "tr": "Founder Pass liste fiyatı 289 USD'dir; uygun tarihlerde EARLY20 koduyla 231.20 USD olabilir. Güncel kampanya uygunluğu her zaman sunucudan doğrulanır.",
        "en": "Founder Pass list price is 289 USD; when eligible, EARLY20 brings it to 231.20 USD. Current campaign eligibility is always verified via the server.",
    },
    "investor_guarantee": {
        "tr": "Hayır; Founder Pass yatırımcı matchmaking başvurusu sağlar, ancak birebir yatırımcı görüşmesi veya yatırım garantisi verilmez.",
        "en": "No; Founder Pass provides access to apply for investor matchmaking, but one-on-one investor meetings or funding are not guaranteed.",
    },
    "investor_eligibility": {
        "tr": "Investor Pass profil ve uygunluk değerlendirmesine tabidir (Angel/VC/LP); otomatik onay verilmez, organizatör onayı gerekir.",
        "en": "Investor Pass is subject to profile and eligibility review (Angel/VC/LP); there is no automatic approval.",
    },
    "student_eligibility": {
        "tr": "Student Pass için aktif öğrenci belgesi veya geçerli .edu e-posta doğrulaması ve organizatör onayı gerekir.",
        "en": "Student Pass requires active student proof or valid .edu email verification and organizer approval.",
    },
    "campaign_combining": {
        "tr": "Hayır; indirim kodları (EARLY20 ve USFOUNDER40) birleştirilemez. Uygun olan en avantajlı tek kampanya uygulanır.",
        "en": "No; discount codes (EARLY20 and USFOUNDER40) cannot be combined. Only the single best eligible campaign is applied.",
    },
    "location": {
        "tr": "Etkinlik 15-16 Mayıs 2027 tarihlerinde İstanbul'da planlanmaktadır; kesin salon bilgisi henüz açıklanmadı.",
        "en": "The event is planned for May 15-16, 2027 in Istanbul; the exact venue has not been announced yet.",
    },
    "travel_hotel_visa": {
        "tr": "Hayır; uçak, konaklama, vize ve kişisel harcamalar bilet fiyatına dahil değildir. Vize veya seyahat kolaylığı garanti edilmez.",
        "en": "No; flights, hotel, visa, and personal expenses are not included in the ticket price, and visa or travel facilitation is not guaranteed.",
    },
    "speakers": {
        "tr": "Konuşmacı isimleri veya belirli bir konuşmacıyla görüşme garanti değildir; programda yalnızca oturum başlıkları yer alır.",
        "en": "Specific speaker names or meetings with named speakers are not guaranteed; only session titles are published.",
    },
    "matchmaking": {
        "tr": "Matchmaking için yalnızca başvuru alınır; eşleşme uygunluğa ve organizatör onayına bağlıdır.",
        "en": "Matchmaking is application-only; any match depends on eligibility and organizer approval.",
    },
    "refund": {
        "tr": "Demo iade politikası: Etkinliğe 30 günden fazla varsa %80 iade yapılır; 30 gün veya daha az kaldıysa iade yapılmaz.",
        "en": "Demo refund policy: 80% refund if more than 30 days before the event; no refund when 30 days or fewer remain.",
    },
    "language": {
        "tr": "Evet, iletişim ve etkinlik dilleri Türkçe ve İngilizcedir; dilediğiniz dilde devam edebiliriz.",
        "en": "Yes, communication and event languages are Turkish and English; we can continue in whichever language you prefer.",
    },
}


def build_default_policy_bundle() -> PolicyBundle:
    return PolicyBundle(
        event_name=EVENT_INFO["name"],
        event_dates="15-16 Mayıs 2027, İstanbul (salon açıklanmadı)",
        support_email="team@girisimciler.co",
        investor_matching_policy=FAQ_ENTRIES["investor_guarantee"]["tr"],
        refund_policy=FAQ_ENTRIES["refund"]["tr"],
        travel_support=False,
        travel_policy=FAQ_ENTRIES["travel_hotel_visa"]["tr"],
        visa_invitation_letter=False,
        visa_policy="Vize veya seyahat kolaylığı bilet kapsamına dahil değildir ve vize onayı garanti edilmez.",
        invoice_supported=True,
        online_option=False,
        single_order_rule=True,
        list_prices=TICKET_TIERS,
        prohibited_phrases=[
            "guaranteed investor meeting",
            "guaranteed return on investment",
            "visa approval",
            "named speaker meeting",
            "kesin yatırım",
            "garantili eşleşme",
            "birebir yatırımcı garantisi",
            "vize garantisi",
            "vize onayı garanti",
            "ücretsiz uçak",
            "otel dahil",
            "uçak dahil",
            "konuşmacıyla kesin görüşme",
            "sınırsız erişim garantisi",
        ],
        raw={"ticket_hold_minutes": 15, "refund_30d_pct": 80, "team": TEAM_NAME},
    )
