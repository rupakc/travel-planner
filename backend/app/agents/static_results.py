"""
Static result generators for instant responses.

These produce pre-computed results from lookup tables, giving the user
immediate data (< 1 second) while AI agents run in the background to
provide enhanced, web-searched results.
"""

import copy
import functools

from ..core.places import (
    _REGION_CODES,
    _REGION_NAMES,
    _US_STATES,
    CITY_ALIASES,
    CODE_PREFIX_RE,
    COUNTRY_ALIASES,
    fold_place,
    saint_variants,
)
from ..db import places_db
from ..schemas.request import TravelSearchRequest
from ..services.rental_links import rental_search_url
from ..services.transport_legs import leg_points

# ── Visa static lookup ────────────────────────────────────────────────────────

_VISA_TABLE = {
    # (nationality_lower, destination_keyword) -> visa info
    ("american", "japan"): {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 0,
        "requirements": ["Valid US passport", "Return ticket"],
        "processing_time": "N/A (visa-free)",
        "notes": "Part of the Japan visa waiver program for US passport holders.",
        "official_url": "https://www.mofa.go.jp/j_info/visit/visa/index.html",
        "confidence": "high",
    },
    ("american", "france"): {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 0,
        "requirements": ["Valid US passport"],
        "processing_time": "N/A (visa-free)",
        "notes": "Schengen zone — 90 days in any 180-day period.",
        "official_url": "https://france-visas.gouv.fr",
        "confidence": "high",
    },
    ("american", "thailand"): {
        "visa_type": "visa-free",
        "max_stay_days": 60,
        "fee_usd": 0,
        "requirements": ["Valid US passport", "Return ticket"],
        "processing_time": "N/A (visa-free)",
        "notes": "60-day visa exemption for US citizens.",
        "official_url": "https://www.thaiembassy.com",
        "confidence": "high",
    },
    ("american", "australia"): {
        "visa_type": "e-visa",
        "max_stay_days": 90,
        "fee_usd": 20,
        "requirements": ["Valid US passport", "ETA application online"],
        "processing_time": "Instant to 24 hours",
        "notes": "Electronic Travel Authority (ETA) required.",
        "official_url": "https://www.eta.homeaffairs.gov.au",
        "confidence": "high",
    },
    ("american", "india"): {
        "visa_type": "e-visa",
        "max_stay_days": 60,
        "fee_usd": 25,
        "requirements": ["Valid US passport", "Passport photo", "Travel itinerary"],
        "processing_time": "3-5 business days",
        "notes": "Apply at indianvisaonline.gov.in",
        "official_url": "https://indianvisaonline.gov.in",
        "confidence": "high",
    },
    ("american", "china"): {
        "visa_type": "visa-required",
        "max_stay_days": 30,
        "fee_usd": 140,
        "requirements": [
            "Valid US passport",
            "Visa application",
            "Invitation letter or hotel booking",
            "Return ticket",
        ],
        "processing_time": "4-7 business days",
        "notes": "Apply at Chinese embassy or consulate.",
        "official_url": "https://www.visaforchina.cn",
        "confidence": "high",
    },
    ("american", "uae"): {
        "visa_type": "visa-on-arrival",
        "max_stay_days": 30,
        "fee_usd": 0,
        "requirements": ["Valid US passport"],
        "processing_time": "At airport",
        "notes": "Free visa on arrival for US citizens.",
        "official_url": "https://www.government.ae/en/information-and-services/visa-and-emirates-id",
        "confidence": "high",
    },
    ("american", "singapore"): {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 0,
        "requirements": ["Valid US passport", "Return ticket"],
        "processing_time": "N/A (visa-free)",
        "notes": "90-day visa-free entry.",
        "official_url": "https://www.ica.gov.sg",
        "confidence": "high",
    },
    ("american", "uk"): {
        "visa_type": "visa-free",
        "max_stay_days": 180,
        "fee_usd": 0,
        "requirements": ["Valid US passport"],
        "processing_time": "N/A (visa-free)",
        "notes": "Standard Visitor entry, up to 6 months.",
        "official_url": "https://www.gov.uk/check-uk-visa",
        "confidence": "high",
    },
    ("american", "italy"): {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 0,
        "requirements": ["Valid US passport"],
        "processing_time": "N/A (visa-free)",
        "notes": "Schengen zone — 90 days in any 180-day period.",
        "official_url": "https://vistoperitalia.esteri.it",
        "confidence": "high",
    },
    ("american", "germany"): {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 0,
        "requirements": ["Valid US passport"],
        "processing_time": "N/A (visa-free)",
        "notes": "Schengen zone — 90 days in any 180-day period.",
        "official_url": "https://www.auswaertiges-amt.de",
        "confidence": "high",
    },
    ("american", "spain"): {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 0,
        "requirements": ["Valid US passport"],
        "processing_time": "N/A (visa-free)",
        "notes": "Schengen zone — 90 days in any 180-day period.",
        "official_url": "https://www.exteriores.gob.es",
        "confidence": "high",
    },
    ("american", "mexico"): {
        "visa_type": "visa-free",
        "max_stay_days": 180,
        "fee_usd": 0,
        "requirements": ["Valid US passport"],
        "processing_time": "N/A (visa-free)",
        "notes": "Tourist card (FMM) issued on arrival.",
        "official_url": "https://www.inm.gob.mx",
        "confidence": "high",
    },
    ("indian", "thailand"): {
        "visa_type": "visa-on-arrival",
        "max_stay_days": 15,
        "fee_usd": 35,
        "requirements": [
            "Valid Indian passport",
            "USD 2000 cash proof",
            "Return ticket",
            "Passport photo",
        ],
        "processing_time": "At airport",
        "notes": "Visa on arrival for 15 days.",
        "official_url": "https://www.thaiembassy.com",
        "confidence": "high",
    },
    ("indian", "indonesia"): {
        "visa_type": "visa-free",
        "max_stay_days": 30,
        "fee_usd": 0,
        "requirements": ["Valid Indian passport"],
        "processing_time": "N/A (visa-free)",
        "notes": "30-day visa-free entry.",
        "official_url": "https://www.imigrasi.go.id",
        "confidence": "high",
    },
    ("indian", "malaysia"): {
        "visa_type": "visa-free",
        "max_stay_days": 30,
        "fee_usd": 0,
        "requirements": ["Valid Indian passport", "Return ticket"],
        "processing_time": "N/A (visa-free)",
        "notes": "30-day visa-free entry.",
        "official_url": "https://www.imi.gov.my",
        "confidence": "high",
    },
    ("indian", "uae"): {
        "visa_type": "visa-on-arrival",
        "max_stay_days": 30,
        "fee_usd": 0,
        "requirements": ["Valid Indian passport", "Eligible visa category"],
        "processing_time": "At airport",
        "notes": "Visa on arrival for eligible categories (US visa/Green Card holders).",
        "official_url": "https://www.government.ae",
        "confidence": "high",
    },
    ("indian", "japan"): {
        "visa_type": "e-visa",
        "max_stay_days": 90,
        "fee_usd": 20,
        "requirements": [
            "Valid Indian passport",
            "Bank statements",
            "Travel itinerary",
        ],
        "processing_time": "5-7 business days",
        "notes": "E-visa or standard visa required.",
        "official_url": "https://www.in.emb-japan.go.jp",
        "confidence": "high",
    },
    ("indian", "france"): {
        "visa_type": "visa-required",
        "max_stay_days": 90,
        "fee_usd": 80,
        "requirements": [
            "Valid Indian passport",
            "Schengen visa application",
            "Embassy appointment",
            "Bank statements",
            "Travel insurance",
        ],
        "processing_time": "15-20 business days",
        "notes": "Schengen visa required — apply at VFS Global.",
        "official_url": "https://france-visas.gouv.fr",
        "confidence": "high",
    },
    ("indian", "uk"): {
        "visa_type": "visa-required",
        "max_stay_days": 180,
        "fee_usd": 120,
        "requirements": [
            "Valid Indian passport",
            "Standard Visitor visa",
            "Bank statements",
            "Accommodation proof",
        ],
        "processing_time": "15-20 business days",
        "notes": "Apply online at gov.uk.",
        "official_url": "https://www.gov.uk/standard-visitor",
        "confidence": "high",
    },
    ("indian", "usa"): {
        "visa_type": "visa-required",
        "max_stay_days": 180,
        "fee_usd": 185,
        "requirements": [
            "Valid Indian passport",
            "B1/B2 visa",
            "DS-160 form",
            "Interview at embassy",
        ],
        "processing_time": "Varies (weeks to months)",
        "notes": "B1/B2 tourist visa with consular interview.",
        "official_url": "https://travel.state.gov",
        "confidence": "high",
    },
    ("indian", "nepal"): {
        "visa_type": "visa-free",
        "max_stay_days": 150,
        "fee_usd": 0,
        "requirements": ["Passport or voter ID"],
        "processing_time": "N/A (visa-free)",
        "notes": "No visa needed for Indian citizens.",
        "official_url": "https://www.immigration.gov.np",
        "confidence": "high",
    },
    ("indian", "maldives"): {
        "visa_type": "visa-on-arrival",
        "max_stay_days": 30,
        "fee_usd": 0,
        "requirements": ["Valid Indian passport", "Hotel booking", "Return ticket"],
        "processing_time": "At airport",
        "notes": "Free visa on arrival.",
        "official_url": "https://immigration.gov.mv",
        "confidence": "high",
    },
    ("indian", "singapore"): {
        "visa_type": "visa-required",
        "max_stay_days": 30,
        "fee_usd": 30,
        "requirements": ["Valid Indian passport", "E-visa application"],
        "processing_time": "3-5 business days",
        "notes": "E-visa via authorized agents.",
        "official_url": "https://www.ica.gov.sg",
        "confidence": "high",
    },
    ("british", "usa"): {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 21,
        "requirements": ["Valid UK passport", "ESTA authorization"],
        "processing_time": "Instant to 72 hours",
        "notes": "ESTA required before travel.",
        "official_url": "https://esta.cbp.dhs.gov",
        "confidence": "high",
    },
    ("british", "japan"): {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 0,
        "requirements": ["Valid UK passport"],
        "processing_time": "N/A (visa-free)",
        "notes": "90-day visa-free entry.",
        "official_url": "https://www.mofa.go.jp",
        "confidence": "high",
    },
    ("british", "australia"): {
        "visa_type": "e-visa",
        "max_stay_days": 90,
        "fee_usd": 20,
        "requirements": ["Valid UK passport", "ETA application"],
        "processing_time": "Instant to 24 hours",
        "notes": "ETA required.",
        "official_url": "https://www.eta.homeaffairs.gov.au",
        "confidence": "high",
    },
    ("british", "india"): {
        "visa_type": "e-visa",
        "max_stay_days": 60,
        "fee_usd": 25,
        "requirements": ["Valid UK passport", "E-visa application"],
        "processing_time": "3-5 business days",
        "notes": "Apply at indianvisaonline.gov.in.",
        "official_url": "https://indianvisaonline.gov.in",
        "confidence": "high",
    },
    ("british", "thailand"): {
        "visa_type": "visa-free",
        "max_stay_days": 60,
        "fee_usd": 0,
        "requirements": ["Valid UK passport"],
        "processing_time": "N/A (visa-free)",
        "notes": "60-day visa exemption.",
        "official_url": "https://www.thaiembassy.com",
        "confidence": "high",
    },
    ("canadian", "usa"): {
        "visa_type": "visa-free",
        "max_stay_days": 180,
        "fee_usd": 0,
        "requirements": ["Valid Canadian passport"],
        "processing_time": "N/A (visa-free)",
        "notes": "No ESTA needed for Canadians.",
        "official_url": "https://travel.state.gov",
        "confidence": "high",
    },
    ("canadian", "japan"): {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 0,
        "requirements": ["Valid Canadian passport"],
        "processing_time": "N/A (visa-free)",
        "notes": "90-day visa-free entry.",
        "official_url": "https://www.mofa.go.jp",
        "confidence": "high",
    },
    ("german", "usa"): {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 21,
        "requirements": ["Valid German passport", "ESTA authorization"],
        "processing_time": "Instant to 72 hours",
        "notes": "ESTA required.",
        "official_url": "https://esta.cbp.dhs.gov",
        "confidence": "high",
    },
    ("australian", "japan"): {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 0,
        "requirements": ["Valid Australian passport"],
        "processing_time": "N/A (visa-free)",
        "notes": "90-day visa-free entry.",
        "official_url": "https://www.mofa.go.jp",
        "confidence": "high",
    },
    ("australian", "usa"): {
        "visa_type": "visa-free",
        "max_stay_days": 90,
        "fee_usd": 21,
        "requirements": ["Valid Australian passport", "ESTA authorization"],
        "processing_time": "Instant to 72 hours",
        "notes": "ESTA required.",
        "official_url": "https://esta.cbp.dhs.gov",
        "confidence": "high",
    },
}


# ── Destination confidence scores ─────────────────────────────────────────────
# safety: /20, english_friendliness: /20, tourist_infrastructure: /20
# avg_daily_cost_usd: realistic mid-range daily spend in USD
_DESTINATION_SCORES: dict[str, dict] = {
    "japan": {
        "safety": 19,
        "english_friendliness": 8,
        "tourist_infrastructure": 20,
        "avg_daily_cost_usd": 120,
        "notes": {
            "safety": "One of the world's safest destinations; violent crime is extremely rare",
            "english_friendliness": "Limited English outside tourist zones — offline translation app essential",
            "tourist_infrastructure": "Excellent public transit, English signage at all major stations",
        },
    },
    "france": {
        "safety": 15,
        "english_friendliness": 12,
        "tourist_infrastructure": 18,
        "avg_daily_cost_usd": 150,
        "notes": {
            "safety": "Generally safe; petty theft common in Paris tourist areas — watch your bags",
            "english_friendliness": "English widely spoken in Paris and tourist areas; rural areas less so",
            "tourist_infrastructure": "Excellent rail, metro, and tourist infrastructure",
        },
    },
    "thailand": {
        "safety": 14,
        "english_friendliness": 13,
        "tourist_infrastructure": 16,
        "avg_daily_cost_usd": 60,
        "notes": {
            "safety": "Tourist areas generally safe; exercise caution in some nightlife areas",
            "english_friendliness": "Good English in tourist zones; very limited elsewhere",
            "tourist_infrastructure": "Well-developed tourist infrastructure in Bangkok, Chiang Mai, Phuket",
        },
    },
    "uk": {
        "safety": 16,
        "english_friendliness": 20,
        "tourist_infrastructure": 19,
        "avg_daily_cost_usd": 180,
        "notes": {
            "safety": "Generally safe; exercise normal city caution in London",
            "english_friendliness": "English is the native language",
            "tourist_infrastructure": "Excellent transport, tourist info, and infrastructure",
        },
    },
    "australia": {
        "safety": 18,
        "english_friendliness": 20,
        "tourist_infrastructure": 18,
        "avg_daily_cost_usd": 160,
        "notes": {
            "safety": "Very safe; be aware of natural hazards (sun, wildlife) in remote areas",
            "english_friendliness": "English is the native language",
            "tourist_infrastructure": "Excellent in cities; remote areas have limited facilities",
        },
    },
    "usa": {
        "safety": 14,
        "english_friendliness": 20,
        "tourist_infrastructure": 17,
        "avg_daily_cost_usd": 200,
        "notes": {
            "safety": "Varies significantly by city and neighborhood; research your specific destination",
            "english_friendliness": "English is the primary language",
            "tourist_infrastructure": "Good in major cities; limited public transport in many areas",
        },
    },
    "italy": {
        "safety": 15,
        "english_friendliness": 11,
        "tourist_infrastructure": 17,
        "avg_daily_cost_usd": 140,
        "notes": {
            "safety": "Generally safe; pickpocketing common in tourist areas — stay alert",
            "english_friendliness": "English spoken in tourist areas; limited in rural areas",
            "tourist_infrastructure": "Good in major cities; variable in rural areas",
        },
    },
    "germany": {
        "safety": 17,
        "english_friendliness": 16,
        "tourist_infrastructure": 19,
        "avg_daily_cost_usd": 130,
        "notes": {
            "safety": "Very safe; standard city precautions apply",
            "english_friendliness": "English widely spoken, especially among younger generations",
            "tourist_infrastructure": "Excellent public transport and tourist infrastructure",
        },
    },
    "spain": {
        "safety": 16,
        "english_friendliness": 12,
        "tourist_infrastructure": 17,
        "avg_daily_cost_usd": 110,
        "notes": {
            "safety": "Generally safe; pickpocketing in Barcelona tourist areas — be cautious",
            "english_friendliness": "English in coastal/tourist areas; limited in inland regions",
            "tourist_infrastructure": "Good in major cities; variable elsewhere",
        },
    },
    "uae": {
        "safety": 18,
        "english_friendliness": 18,
        "tourist_infrastructure": 19,
        "avg_daily_cost_usd": 170,
        "notes": {
            "safety": "Very safe; strict laws — respect local customs to avoid issues",
            "english_friendliness": "English widely spoken — it is the business language of Dubai",
            "tourist_infrastructure": "World-class tourist infrastructure in Dubai and Abu Dhabi",
        },
    },
    "singapore": {
        "safety": 19,
        "english_friendliness": 20,
        "tourist_infrastructure": 20,
        "avg_daily_cost_usd": 140,
        "notes": {
            "safety": "One of Asia's safest cities; very strict laws — be aware of regulations",
            "english_friendliness": "English is an official language and universally spoken",
            "tourist_infrastructure": "World-class MRT, tourist info, and infrastructure",
        },
    },
    "indonesia": {
        "safety": 13,
        "english_friendliness": 11,
        "tourist_infrastructure": 13,
        "avg_daily_cost_usd": 55,
        "notes": {
            "safety": "Tourist areas like Bali are generally safe; exercise caution outside resorts",
            "english_friendliness": "English in Bali tourist areas; very limited elsewhere",
            "tourist_infrastructure": "Good in Bali; limited on other islands",
        },
    },
    "india": {
        "safety": 12,
        "english_friendliness": 15,
        "tourist_infrastructure": 12,
        "avg_daily_cost_usd": 50,
        "notes": {
            "safety": "Exercise heightened caution; research specific areas; solo female travelers should be extra careful",
            "english_friendliness": "English widely spoken in cities and tourist areas",
            "tourist_infrastructure": "Variable — excellent in major tourist cities, very limited in rural areas",
        },
    },
    "china": {
        "safety": 16,
        "english_friendliness": 5,
        "tourist_infrastructure": 15,
        "avg_daily_cost_usd": 80,
        "notes": {
            "safety": "Very safe in terms of crime; be aware of political sensitivities",
            "english_friendliness": "Very limited English except in top hotels and major tourist sites — essential to download offline translator",
            "tourist_infrastructure": "Good in major cities; challenging language barrier for independent travelers",
        },
    },
    "malaysia": {
        "safety": 14,
        "english_friendliness": 16,
        "tourist_infrastructure": 15,
        "avg_daily_cost_usd": 65,
        "notes": {
            "safety": "Generally safe; exercise normal city precautions",
            "english_friendliness": "English widely spoken — colonial legacy",
            "tourist_infrastructure": "Good in KL and Penang; limited in rural areas",
        },
    },
    "mexico": {
        "safety": 10,
        "english_friendliness": 10,
        "tourist_infrastructure": 14,
        "avg_daily_cost_usd": 80,
        "notes": {
            "safety": "High variability — tourist areas like Cancun/CDMX are generally safe; some regions have elevated risk — research thoroughly",
            "english_friendliness": "Limited English outside tourist resorts and Mexico City",
            "tourist_infrastructure": "Good in major tourist areas; limited elsewhere",
        },
    },
    "portugal": {
        "safety": 18,
        "english_friendliness": 15,
        "tourist_infrastructure": 17,
        "avg_daily_cost_usd": 100,
        "notes": {
            "safety": "One of Europe's safest countries; standard city precautions apply",
            "english_friendliness": "Widely spoken, especially in Lisbon and Porto",
            "tourist_infrastructure": "Good and improving; some rural areas are limited",
        },
    },
    "greece": {
        "safety": 16,
        "english_friendliness": 14,
        "tourist_infrastructure": 16,
        "avg_daily_cost_usd": 110,
        "notes": {
            "safety": "Generally safe; pickpocketing in Athens tourist areas — be alert",
            "english_friendliness": "Good English in tourist areas and islands",
            "tourist_infrastructure": "Good in islands and major cities; limited in remote areas",
        },
    },
    "turkey": {
        "safety": 13,
        "english_friendliness": 11,
        "tourist_infrastructure": 15,
        "avg_daily_cost_usd": 70,
        "notes": {
            "safety": "Generally safe in tourist areas; check travel advisories for current conditions",
            "english_friendliness": "English in Istanbul tourist areas; limited elsewhere",
            "tourist_infrastructure": "Good in Istanbul and coastal resorts",
        },
    },
    "south korea": {
        "safety": 18,
        "english_friendliness": 10,
        "tourist_infrastructure": 18,
        "avg_daily_cost_usd": 100,
        "notes": {
            "safety": "Very safe; one of Asia's lowest crime rates",
            "english_friendliness": "Limited English outside tourist areas in Seoul",
            "tourist_infrastructure": "Excellent public transit and tourist infrastructure",
        },
    },
    "vietnam": {
        "safety": 13,
        "english_friendliness": 10,
        "tourist_infrastructure": 13,
        "avg_daily_cost_usd": 45,
        "notes": {
            "safety": "Generally safe; watch for scams targeting tourists in busy areas",
            "english_friendliness": "Limited but improving in Ho Chi Minh City and Hanoi tourist areas",
            "tourist_infrastructure": "Good in major tourist cities; limited elsewhere",
        },
    },
    "netherlands": {
        "safety": 17,
        "english_friendliness": 19,
        "tourist_infrastructure": 18,
        "avg_daily_cost_usd": 150,
        "notes": {
            "safety": "Very safe; bike theft is common — secure rental bikes properly",
            "english_friendliness": "Near-universal English — one of the highest proficiency rates in Europe",
            "tourist_infrastructure": "Excellent cycling, transit, and tourist infrastructure",
        },
    },
    "switzerland": {
        "safety": 19,
        "english_friendliness": 16,
        "tourist_infrastructure": 19,
        "avg_daily_cost_usd": 250,
        "notes": {
            "safety": "One of the world's safest countries",
            "english_friendliness": "English widely spoken; four official languages",
            "tourist_infrastructure": "World-class rail and tourist infrastructure",
        },
    },
    "new zealand": {
        "safety": 18,
        "english_friendliness": 20,
        "tourist_infrastructure": 17,
        "avg_daily_cost_usd": 150,
        "notes": {
            "safety": "Very safe; be aware of natural hazards in remote outdoor areas",
            "english_friendliness": "English is the primary language",
            "tourist_infrastructure": "Good in tourist areas; self-drive recommended for remote areas",
        },
    },
    "canada": {
        "safety": 17,
        "english_friendliness": 20,
        "tourist_infrastructure": 17,
        "avg_daily_cost_usd": 170,
        "notes": {
            "safety": "Very safe; standard city precautions apply",
            "english_friendliness": "English is the primary language (French in Quebec)",
            "tourist_infrastructure": "Good in cities; limited public transport outside major centres",
        },
    },
    "brazil": {
        "safety": 9,
        "english_friendliness": 7,
        "tourist_infrastructure": 12,
        "avg_daily_cost_usd": 70,
        "notes": {
            "safety": "Exercise heightened caution; avoid displaying valuables; research specific areas carefully",
            "english_friendliness": "Very limited English — Portuguese essential or have a phrasebook/app",
            "tourist_infrastructure": "Good in major tourist cities; challenging elsewhere",
        },
    },
    "argentina": {
        "safety": 12,
        "english_friendliness": 9,
        "tourist_infrastructure": 13,
        "avg_daily_cost_usd": 60,
        "notes": {
            "safety": "Exercise normal caution in Buenos Aires tourist areas; pickpocketing reported",
            "english_friendliness": "Limited English; Spanish strongly recommended",
            "tourist_infrastructure": "Good in Buenos Aires; limited in remote Patagonia",
        },
    },
    "south africa": {
        "safety": 9,
        "english_friendliness": 17,
        "tourist_infrastructure": 13,
        "avg_daily_cost_usd": 80,
        "notes": {
            "safety": "Exercise heightened caution; high crime rate in some areas — research thoroughly and avoid walking at night",
            "english_friendliness": "English is one of 11 official languages and widely spoken",
            "tourist_infrastructure": "Good in Cape Town and safari areas; limited public transport",
        },
    },
    "egypt": {
        "safety": 12,
        "english_friendliness": 10,
        "tourist_infrastructure": 13,
        "avg_daily_cost_usd": 60,
        "notes": {
            "safety": "Check current travel advisories; tourist areas generally safe with normal caution",
            "english_friendliness": "English in main tourist areas; limited elsewhere",
            "tourist_infrastructure": "Good in Luxor, Cairo, Hurghada; limited in remote areas",
        },
    },
    "morocco": {
        "safety": 13,
        "english_friendliness": 11,
        "tourist_infrastructure": 14,
        "avg_daily_cost_usd": 55,
        "notes": {
            "safety": "Generally safe; expect persistent hawking in medinas — firm but polite refusals work",
            "english_friendliness": "French more useful than English; English in major tourist areas",
            "tourist_infrastructure": "Good in Marrakech and Fes; basic in remote areas",
        },
    },
    "kenya": {
        "safety": 11,
        "english_friendliness": 16,
        "tourist_infrastructure": 12,
        "avg_daily_cost_usd": 100,
        "notes": {
            "safety": "Exercise caution; research specific areas; safari zones generally secure",
            "english_friendliness": "English is an official language and widely spoken",
            "tourist_infrastructure": "Good in Nairobi and safari parks; basic elsewhere",
        },
    },
    "peru": {
        "safety": 11,
        "english_friendliness": 8,
        "tourist_infrastructure": 13,
        "avg_daily_cost_usd": 55,
        "notes": {
            "safety": "Exercise caution in Lima; altitude sickness risk in Cusco/Machu Picchu — acclimatise carefully",
            "english_friendliness": "Limited English; Spanish helpful",
            "tourist_infrastructure": "Good for Machu Picchu circuit; limited elsewhere",
        },
    },
    "colombia": {
        "safety": 11,
        "english_friendliness": 8,
        "tourist_infrastructure": 13,
        "avg_daily_cost_usd": 50,
        "notes": {
            "safety": "Significant improvement in recent years; research specific areas; Medellín and Cartagena tourist areas generally safe",
            "english_friendliness": "Very limited English; Spanish strongly recommended",
            "tourist_infrastructure": "Good in Bogotá, Medellín, Cartagena; limited elsewhere",
        },
    },
    "iceland": {
        "safety": 20,
        "english_friendliness": 19,
        "tourist_infrastructure": 17,
        "avg_daily_cost_usd": 220,
        "notes": {
            "safety": "One of the world's safest countries; be aware of natural hazards (weather, volcanic activity)",
            "english_friendliness": "Near-universal English proficiency",
            "tourist_infrastructure": "Good ring road infrastructure; limited in highland interiors",
        },
    },
    "norway": {
        "safety": 19,
        "english_friendliness": 19,
        "tourist_infrastructure": 17,
        "avg_daily_cost_usd": 230,
        "notes": {
            "safety": "Extremely safe; be prepared for remote outdoor conditions",
            "english_friendliness": "Excellent English proficiency nationwide",
            "tourist_infrastructure": "Excellent in cities and fjord areas; challenging in remote north",
        },
    },
    "czechia": {
        "safety": 17,
        "english_friendliness": 14,
        "tourist_infrastructure": 17,
        "avg_daily_cost_usd": 90,
        "notes": {
            "safety": "Very safe; Prague is one of Europe's safer capitals",
            "english_friendliness": "Good English in Prague; limited in rural areas",
            "tourist_infrastructure": "Excellent in Prague; good elsewhere in Bohemia",
        },
    },
    "hungary": {
        "safety": 17,
        "english_friendliness": 12,
        "tourist_infrastructure": 16,
        "avg_daily_cost_usd": 85,
        "notes": {
            "safety": "Safe; Budapest is a very visitor-friendly city",
            "english_friendliness": "English in tourist areas of Budapest; limited outside",
            "tourist_infrastructure": "Good in Budapest; basic in rural areas",
        },
    },
    "poland": {
        "safety": 17,
        "english_friendliness": 14,
        "tourist_infrastructure": 16,
        "avg_daily_cost_usd": 80,
        "notes": {
            "safety": "Safe; standard precautions in busy city areas",
            "english_friendliness": "Good English among younger generation; limited with older residents",
            "tourist_infrastructure": "Good in Warsaw, Kraków; improving nationwide",
        },
    },
    "austria": {
        "safety": 18,
        "english_friendliness": 15,
        "tourist_infrastructure": 18,
        "avg_daily_cost_usd": 140,
        "notes": {
            "safety": "Very safe; standard precautions apply",
            "english_friendliness": "Good English in Vienna and tourist areas",
            "tourist_infrastructure": "Excellent rail and tourist infrastructure",
        },
    },
    "sweden": {
        "safety": 17,
        "english_friendliness": 19,
        "tourist_infrastructure": 18,
        "avg_daily_cost_usd": 180,
        "notes": {
            "safety": "Generally very safe; some areas of Stockholm require normal caution",
            "english_friendliness": "Near-universal English proficiency",
            "tourist_infrastructure": "Excellent in cities; good for outdoor/wilderness areas",
        },
    },
    "denmark": {
        "safety": 19,
        "english_friendliness": 19,
        "tourist_infrastructure": 18,
        "avg_daily_cost_usd": 190,
        "notes": {
            "safety": "Very safe; one of the world's lowest crime rates",
            "english_friendliness": "Excellent English proficiency",
            "tourist_infrastructure": "Excellent cycling, transit, and tourist infrastructure",
        },
    },
    "cambodia": {
        "safety": 12,
        "english_friendliness": 11,
        "tourist_infrastructure": 11,
        "avg_daily_cost_usd": 35,
        "notes": {
            "safety": "Exercise caution; watch for scams near temples; avoid unexploded ordnance risk in rural areas",
            "english_friendliness": "English in Siem Reap and Phnom Penh tourist areas",
            "tourist_infrastructure": "Good in Siem Reap; basic elsewhere",
        },
    },
    "myanmar": {
        "safety": 8,
        "english_friendliness": 8,
        "tourist_infrastructure": 8,
        "avg_daily_cost_usd": 40,
        "notes": {
            "safety": "Check current travel advisories — situation is fluid; some areas are restricted",
            "english_friendliness": "Limited English; mainly in Yangon and Bagan tourist areas",
            "tourist_infrastructure": "Limited; improving in key tourist areas",
        },
    },
    "philippines": {
        "safety": 12,
        "english_friendliness": 17,
        "tourist_infrastructure": 12,
        "avg_daily_cost_usd": 50,
        "notes": {
            "safety": "Varies by region; popular islands like Palawan are generally safe; check advisories",
            "english_friendliness": "English is an official language and widely spoken",
            "tourist_infrastructure": "Good in Manila and popular islands; limited in remote areas",
        },
    },
    "taiwan": {
        "safety": 18,
        "english_friendliness": 12,
        "tourist_infrastructure": 18,
        "avg_daily_cost_usd": 80,
        "notes": {
            "safety": "Very safe; one of Asia's safest destinations",
            "english_friendliness": "English in Taipei MRT/tourist areas; limited elsewhere",
            "tourist_infrastructure": "Excellent MRT and railway; good tourist infrastructure",
        },
    },
    "hong kong": {
        "safety": 16,
        "english_friendliness": 17,
        "tourist_infrastructure": 20,
        "avg_daily_cost_usd": 140,
        "notes": {
            "safety": "Generally safe; check current political situation for any advisories",
            "english_friendliness": "English is an official language and widely used",
            "tourist_infrastructure": "World-class MTR, airport, and tourist infrastructure",
        },
    },
    "croatia": {
        "safety": 17,
        "english_friendliness": 14,
        "tourist_infrastructure": 16,
        "avg_daily_cost_usd": 100,
        "notes": {
            "safety": "Safe; tourist areas on the coast are very visitor-friendly",
            "english_friendliness": "Good English in Dubrovnik and coastal areas",
            "tourist_infrastructure": "Good in Dalmatian coast; basic in inland areas",
        },
    },
    "nepal": {
        "safety": 14,
        "english_friendliness": 12,
        "tourist_infrastructure": 11,
        "avg_daily_cost_usd": 40,
        "notes": {
            "safety": "Generally safe in tourist areas; altitude sickness is a real risk for trekkers",
            "english_friendliness": "English in Kathmandu and trekking areas; limited elsewhere",
            "tourist_infrastructure": "Good in Kathmandu and Pokhara; very basic on trekking routes",
        },
    },
    "maldives": {
        "safety": 18,
        "english_friendliness": 16,
        "tourist_infrastructure": 17,
        "avg_daily_cost_usd": 250,
        "notes": {
            "safety": "Very safe resort environment; strict Islamic laws apply outside resort islands",
            "english_friendliness": "English widely spoken in resorts and Male",
            "tourist_infrastructure": "Excellent in resorts; limited outside resort islands",
        },
    },
}

# ── Emergency numbers static lookup ──────────────────────────────────────────
_EMERGENCY_NUMBERS: dict[str, dict] = {
    "japan": {
        "police": "110",
        "ambulance": "119",
        "fire": "119",
        "tourist_police": "03-3503-8484",
    },
    "france": {"police": "17", "ambulance": "15", "fire": "18", "tourist_police": "17"},
    "thailand": {
        "police": "191",
        "ambulance": "1669",
        "fire": "199",
        "tourist_police": "1155",
    },
    "uk": {"police": "999", "ambulance": "999", "fire": "999", "tourist_police": "101"},
    "australia": {
        "police": "000",
        "ambulance": "000",
        "fire": "000",
        "tourist_police": "131 444",
    },
    "usa": {
        "police": "911",
        "ambulance": "911",
        "fire": "911",
        "tourist_police": "911",
    },
    "italy": {
        "police": "113",
        "ambulance": "118",
        "fire": "115",
        "tourist_police": "06-46861",
    },
    "germany": {
        "police": "110",
        "ambulance": "112",
        "fire": "112",
        "tourist_police": "110",
    },
    "spain": {
        "police": "091",
        "ambulance": "112",
        "fire": "080",
        "tourist_police": "902 102 112",
    },
    "uae": {
        "police": "999",
        "ambulance": "998",
        "fire": "997",
        "tourist_police": "901",
    },
    "singapore": {
        "police": "999",
        "ambulance": "995",
        "fire": "995",
        "tourist_police": "1800-255-0000",
    },
    "indonesia": {
        "police": "110",
        "ambulance": "119",
        "fire": "113",
        "tourist_police": "024-8412 222",
    },
    "india": {
        "police": "100",
        "ambulance": "108",
        "fire": "101",
        "tourist_police": "1363",
    },
    "china": {
        "police": "110",
        "ambulance": "120",
        "fire": "119",
        "tourist_police": "110",
    },
    "malaysia": {
        "police": "999",
        "ambulance": "999",
        "fire": "994",
        "tourist_police": "03-2149 6593",
    },
    "mexico": {
        "police": "911",
        "ambulance": "911",
        "fire": "911",
        "tourist_police": "078",
    },
    "portugal": {
        "police": "112",
        "ambulance": "112",
        "fire": "112",
        "tourist_police": "21 342 1634",
    },
    "greece": {
        "police": "100",
        "ambulance": "166",
        "fire": "199",
        "tourist_police": "171",
    },
    "turkey": {
        "police": "155",
        "ambulance": "112",
        "fire": "110",
        "tourist_police": "157",
    },
    "south korea": {
        "police": "112",
        "ambulance": "119",
        "fire": "119",
        "tourist_police": "1330",
    },
    "vietnam": {
        "police": "113",
        "ambulance": "115",
        "fire": "114",
        "tourist_police": "1800 599 920",
    },
    "netherlands": {
        "police": "112",
        "ambulance": "112",
        "fire": "112",
        "tourist_police": "0900-8844",
    },
    "switzerland": {
        "police": "117",
        "ambulance": "144",
        "fire": "118",
        "tourist_police": "117",
    },
    "new zealand": {
        "police": "111",
        "ambulance": "111",
        "fire": "111",
        "tourist_police": "111",
    },
    "canada": {
        "police": "911",
        "ambulance": "911",
        "fire": "911",
        "tourist_police": "911",
    },
    "brazil": {
        "police": "190",
        "ambulance": "192",
        "fire": "193",
        "tourist_police": "190",
    },
    "argentina": {
        "police": "101",
        "ambulance": "107",
        "fire": "100",
        "tourist_police": "0800-999-5000",
    },
    "south africa": {
        "police": "10111",
        "ambulance": "10177",
        "fire": "10177",
        "tourist_police": "0861-400-800",
    },
    "egypt": {
        "police": "122",
        "ambulance": "123",
        "fire": "180",
        "tourist_police": "126",
    },
    "morocco": {
        "police": "19",
        "ambulance": "15",
        "fire": "15",
        "tourist_police": "0537-706-666",
    },
    "iceland": {
        "police": "112",
        "ambulance": "112",
        "fire": "112",
        "tourist_police": "444-1000",
    },
    "norway": {
        "police": "112",
        "ambulance": "113",
        "fire": "110",
        "tourist_police": "02800",
    },
    "sweden": {
        "police": "112",
        "ambulance": "112",
        "fire": "112",
        "tourist_police": "114 14",
    },
    "denmark": {
        "police": "112",
        "ambulance": "112",
        "fire": "112",
        "tourist_police": "114",
    },
    "cambodia": {
        "police": "117",
        "ambulance": "119",
        "fire": "118",
        "tourist_police": "012 969 990",
    },
    "philippines": {
        "police": "117",
        "ambulance": "911",
        "fire": "911",
        "tourist_police": "1-800-1888-5601",
    },
    "taiwan": {
        "police": "110",
        "ambulance": "119",
        "fire": "119",
        "tourist_police": "0800-024-111",
    },
    "croatia": {
        "police": "192",
        "ambulance": "194",
        "fire": "193",
        "tourist_police": "192",
    },
    "peru": {
        "police": "105",
        "ambulance": "106",
        "fire": "116",
        "tourist_police": "01-460-0849",
    },
    "colombia": {
        "police": "123",
        "ambulance": "123",
        "fire": "119",
        "tourist_police": "018000-510-900",
    },
}


# ── Place matching ─────────────────────────────────────────────────────────────

# City → table country key. The single source for every reference-table lookup.
_CITY_TO_COUNTRY: dict[str, str] = {
    "tokyo": "japan",
    "osaka": "japan",
    "kyoto": "japan",
    "paris": "france",
    "lyon": "france",
    "nice": "france",
    "bangkok": "thailand",
    "phuket": "thailand",
    "chiang mai": "thailand",
    "bali": "indonesia",
    "jakarta": "indonesia",
    "london": "uk",
    "manchester": "uk",
    "edinburgh": "uk",
    "new york": "usa",
    "nyc": "usa",
    "los angeles": "usa",
    "san francisco": "usa",
    "miami": "usa",
    "chicago": "usa",
    "las vegas": "usa",
    "boston": "usa",
    "seattle": "usa",
    "hawaii": "usa",
    "honolulu": "usa",
    "dubai": "uae",
    "abu dhabi": "uae",
    "sydney": "australia",
    "melbourne": "australia",
    "rome": "italy",
    "milan": "italy",
    "venice": "italy",
    "florence": "italy",
    "barcelona": "spain",
    "madrid": "spain",
    "berlin": "germany",
    "munich": "germany",
    "frankfurt": "germany",
    "amsterdam": "netherlands",
    "mumbai": "india",
    "delhi": "india",
    "goa": "india",
    "jaipur": "india",
    "kathmandu": "nepal",
    "male": "maldives",
    "kuala lumpur": "malaysia",
    "penang": "malaysia",
    "beijing": "china",
    "shanghai": "china",
    "mexico city": "mexico",
    "cancun": "mexico",
    "singapore": "singapore",
    "seoul": "south korea",
    "busan": "south korea",
    "lisbon": "portugal",
    "porto": "portugal",
    "athens": "greece",
    "santorini": "greece",
    "mykonos": "greece",
    "istanbul": "turkey",
    "ankara": "turkey",
    "hanoi": "vietnam",
    "ho chi minh": "vietnam",
    "da nang": "vietnam",
    "zurich": "switzerland",
    "geneva": "switzerland",
    "bern": "switzerland",
    "auckland": "new zealand",
    "queenstown": "new zealand",
    "toronto": "canada",
    "vancouver": "canada",
    "montreal": "canada",
    "rio de janeiro": "brazil",
    "sao paulo": "brazil",
    "buenos aires": "argentina",
    "cape town": "south africa",
    "johannesburg": "south africa",
    "cairo": "egypt",
    "luxor": "egypt",
    "hurghada": "egypt",
    "marrakech": "morocco",
    "casablanca": "morocco",
    "fes": "morocco",
    "nairobi": "kenya",
    "mombasa": "kenya",
    "lima": "peru",
    "cusco": "peru",
    "machu picchu": "peru",
    "bogota": "colombia",
    "medellin": "colombia",
    "cartagena": "colombia",
    "reykjavik": "iceland",
    "oslo": "norway",
    "bergen": "norway",
    "prague": "czechia",
    "budapest": "hungary",
    "warsaw": "poland",
    "krakow": "poland",
    "vienna": "austria",
    "stockholm": "sweden",
    "copenhagen": "denmark",
    "phnom penh": "cambodia",
    "siem reap": "cambodia",
    "manila": "philippines",
    "cebu": "philippines",
    "palawan": "philippines",
    "taipei": "taiwan",
    "hong kong": "hong kong",
    "dubrovnik": "croatia",
    "zagreb": "croatia",
    "split": "croatia",
    "new york city": "usa",
    "ho chi minh city": "vietnam",
    "antalya": "turkey",
    "colombo": "sri lanka",
    "moscow": "russia",
    "santiago": "chile",
    "tel aviv": "israel",
    "jerusalem": "israel",
    "amman": "jordan",
    "dublin": "ireland",
    "brussels": "belgium",
    "helsinki": "finland",
    # Common US metros and tourist cities, so "Denver, CO" or "Springfield, IL"
    # isn't read as Colombia or Israel
    "denver": "usa", "springfield": "usa", "wilmington": "usa",
    "san diego": "usa", "atlanta": "usa", "philadelphia": "usa",
    "phoenix": "usa", "houston": "usa", "dallas": "usa", "austin": "usa",
    "san antonio": "usa", "fort worth": "usa", "washington": "usa",
    "washington dc": "usa", "washington d.c.": "usa", "orlando": "usa", "tampa": "usa",
    "fort lauderdale": "usa", "key west": "usa", "new orleans": "usa",
    "nashville": "usa", "memphis": "usa", "charlotte": "usa",
    "raleigh": "usa", "detroit": "usa", "minneapolis": "usa",
    "st louis": "usa", "saint louis": "usa", "kansas city": "usa",
    "salt lake city": "usa", "portland": "usa", "sacramento": "usa",
    "oakland": "usa", "anchorage": "usa", "baltimore": "usa",
    "pittsburgh": "usa", "cleveland": "usa", "cincinnati": "usa",
    "columbus": "usa", "milwaukee": "usa",
    "albuquerque": "usa", "tucson": "usa", "el paso": "usa", "omaha": "usa",
    "louisville": "usa", "buffalo": "usa", "savannah": "usa",
    "charleston": "usa", "napa": "usa", "palm springs": "usa",
    "sedona": "usa", "aspen": "usa", "maui": "usa", "juneau": "usa",
    "miami beach": "usa", "scottsdale": "usa", "boise": "usa",
    "providence": "usa", "hartford": "usa", "jacksonville": "usa",
    "oklahoma city": "usa", "santa barbara": "usa",
    # Major Australian, Canadian and Brazilian cities, so "Perth, WA" or
    # "Belém, PA" resolve through their region codes (accents are folded)
    "perth": "australia", "adelaide": "australia", "brisbane": "australia",
    "darwin": "australia", "hobart": "australia", "cairns": "australia",
    "gold coast": "australia", "calgary": "canada", "ottawa": "canada",
    "quebec city": "canada", "halifax": "canada", "salvador": "brazil",
    "florianopolis": "brazil", "recife": "brazil", "brasilia": "brazil",
    "belem": "brazil", "manaus": "brazil", "fortaleza": "brazil",
    "maceio": "brazil",
}  # fmt: skip

# A stated "country" that is really a state or region: the city-map fallback
# applies only when the map agrees with the region's country ("Paris, Texas"
# is not Paris, France).
_REGION_COUNTRY: dict[str, str] = {
    **{name: "usa" for name in _US_STATES.values()},
    # Full US / Canadian / Australian / Brazilian state and province names
    **{
        name: {
            "US": "usa",
            "CA": "canada",
            "AU": "australia",
            "BR": "brazil",
            "IN": "india",
        }[cc]
        for name, (_, cc) in _REGION_NAMES.items()
    },
    "us": "usa",
    "d.c.": "usa",
    "d c": "usa",
    "kansai": "japan",
    "kanto": "japan",
    "catalonia": "spain",
    "andalusia": "spain",
    "tuscany": "italy",
    "lombardy": "italy",
    "veneto": "italy",
    "bavaria": "germany",
    "ile-de-france": "france",
    "provence": "france",
    "scotland": "uk",
    "ontario": "canada",
    "quebec": "canada",
    "british columbia": "canada",
    "new south wales": "australia",
    "victoria": "australia",
}


# ISO 3166-1 alpha-2 code → table country key, for every table country.
_ISO_COUNTRY: dict[str, str] = {
    "ae": "uae", "ar": "argentina", "at": "austria", "au": "australia",
    "be": "belgium", "br": "brazil", "ca": "canada", "ch": "switzerland",
    "cl": "chile", "cn": "china", "co": "colombia", "cz": "czechia",
    "de": "germany", "dk": "denmark", "eg": "egypt", "es": "spain",
    "fi": "finland", "fr": "france", "gb": "uk", "gr": "greece",
    "hk": "hong kong", "hr": "croatia", "hu": "hungary", "id": "indonesia",
    "ie": "ireland", "il": "israel", "in": "india", "is": "iceland",
    "it": "italy", "jo": "jordan", "jp": "japan", "ke": "kenya",
    "kh": "cambodia", "kr": "south korea", "lk": "sri lanka", "ma": "morocco",
    "mm": "myanmar", "mv": "maldives", "mx": "mexico", "my": "malaysia",
    "nl": "netherlands", "no": "norway", "np": "nepal", "nz": "new zealand",
    "pe": "peru", "ph": "philippines", "pl": "poland", "pt": "portugal",
    "ru": "russia", "se": "sweden", "sg": "singapore", "th": "thailand",
    "tr": "turkey", "tw": "taiwan", "us": "usa", "vn": "vietnam",
    "za": "south africa",
}  # fmt: skip


def _code_readings(code: str) -> set[str]:
    """Every table country a short code can name: its ISO country plus each
    country using it as a region code ("wa" → usa, australia)."""
    readings = {_ISO_COUNTRY[code]} if code in _ISO_COUNTRY else set()
    readings |= {_ISO_COUNTRY[c.lower()] for c in _REGION_CODES.get(code, ())}
    return readings


# Other names for a table country key, from the shared alias map ("england",
# "holland", "turkiye"). Lookups compare whole names only.
_COUNTRY_ALIASES: dict[str, str] = {
    name: _ISO_COUNTRY[iso.lower()]
    for name, iso in COUNTRY_ALIASES.items()
    if iso.lower() in _ISO_COUNTRY and _ISO_COUNTRY[iso.lower()] != name
}


def _clean_place(text: str) -> str:
    """Lowercase, strip accents, collapse whitespace, drop a leading "the"."""
    words = fold_place(text).split()
    if len(words) > 1 and words[0] == "the":
        words = words[1:]
    return " ".join(words)


def _country_key(name: str) -> str:
    return _COUNTRY_ALIASES.get(name, name)


@functools.cache
def _known_countries() -> frozenset[str]:
    """Every country key any reference table or the city map knows about."""
    tables = (
        _DESTINATION_SCORES,
        _EMERGENCY_NUMBERS,
        _LOCAL_SIMS,
        _DESTINATION_TIPS,
        _GETTING_AROUND_TABLE,
        _DEST_CURRENCY,
        _FOREX_TABLE,
    )
    keys = {_country_key(k) for t in tables for k in t}
    keys |= {dest for _, dest in _VISA_TABLE}
    keys |= set(_CITY_TO_COUNTRY.values()) | set(_COUNTRY_ALIASES.values())
    return frozenset(keys)


@functools.cache
def _folded_city_map() -> dict[str, str]:
    """``_CITY_TO_COUNTRY`` with accent-folded keys."""
    return {fold_place(city): country for city, country in _CITY_TO_COUNTRY.items()}


def _city_country(city: str | None) -> str | None:
    """The country key of a folded city name, directly, under another
    St / St. / Saint spelling ("st. louis") or through ``CITY_ALIASES``
    ("saigon" → Ho Chi Minh City → vietnam)."""
    if not city:
        return None
    cities = _folded_city_map()
    for name in sorted(saint_variants(city)):
        if name in cities:
            return cities[name]
        alias = CITY_ALIASES.get(name)
        if alias and fold_place(alias) in cities:
            return cities[fold_place(alias)]
    return None


# A place name is far shorter than this. The phrase count grows with the
# square of the word count, so both are bounded.
_MAX_PLACE_CHARS = 300
_MAX_SEGMENT_WORDS = 16


def _word_phrases(segment: str) -> list[str]:
    """Every run of whole words in a segment, longest first."""
    words = segment.split()[:_MAX_SEGMENT_WORDS]
    return [
        " ".join(words[i : i + n])
        for n in range(len(words), 0, -1)
        for i in range(len(words) - n + 1)
    ]


def normalise_place(destination: str) -> dict:
    """Split a destination string into normalised city / country / tokens.

    "BCN — Barcelona, Spain" → city "barcelona", country "spain";
    "Japan" → city None, country "japan"; "Tokyo" → city "tokyo",
    country None. Country names are returned as table keys ("United
    Kingdom" → "uk"). ``tokens`` holds every whole word and phrase.
    """
    destination = (destination or "")[:_MAX_PLACE_CHARS]
    text = CODE_PREFIX_RE.sub("", destination, count=1)
    segments = [seg for seg in (_clean_place(s) for s in text.split(",")) if seg]
    tokens = {phrase for seg in segments for phrase in _word_phrases(seg)}
    if not segments:
        return {"city": None, "country": None, "tokens": tokens}
    first = _country_key(segments[0])
    if first in _known_countries():
        return {"city": None, "country": first, "tokens": tokens}
    country = _country_key(segments[-1]) if len(segments) >= 2 else None
    return {"city": segments[0], "country": country, "tokens": tokens}


def _named_country(segment: str | None) -> str | None:
    """The ISO code of a stated segment that names exactly one country by a
    name the tables lack: a GeoNames native / other-language name
    ("deutschland", "espana", "nippon") or a qualifier alias ("ksa"). Never
    a code ("wa", "de") or a region name ("georgia", "victoria"), which keep
    their own readings."""
    if not segment or len(segment) <= 2 or segment in _REGION_NAMES:
        return None
    from ..db.places_db import stated_countries

    codes = stated_countries(segment)
    return next(iter(codes)) if len(codes) == 1 else None


def _place_country(destination: str) -> str | None:
    """The country key a destination names, or None.

    A stated known country wins. Otherwise the city's country from the city
    map (accent-folded, or through ``CITY_ALIASES``: "Saigon") — when nothing else is stated, or the stated part is a state/region
    of that same country ("Miami, FL", "Kyoto, Kansai"), or an ISO
    country or region code with a reading in that same country ("Berlin, DE",
    "Perth, WA"), or an ISO code that is not a US state code ("Cartagena,
    ES").
    An unknown city with a code takes its country only when the code has a
    single reading across ISO and region codes ("Trondheim, NO", "Austin,
    TX"; not "Smalltown, PA"). Otherwise a single
    "<city> <country>" phrase like "Tokyo Japan". Never substring matching.

    A city the map doesn't know first takes the country of the place it
    resolves to in the GeoNames data (``places_db.resolve_place``: "Zermatt"
    → switzerland, "Leipzig, DE" → germany), when the tables have that
    country; a known city's rulings ("Paris, TX" → None) never get there.
    """
    place = normalise_place(destination)
    country, city = place["country"], place["city"]
    if country in _known_countries():
        return country
    named = _named_country(country)
    if named:  # "Berlin, Deutschland", "Madrid, España": a country's other name
        return _ISO_COUNTRY.get(named.lower())
    mapped = _city_country(city)
    if mapped:
        if country is None:
            return mapped
        readings = _code_readings(country)
        if mapped in readings:  # "Perth, WA", "Berlin, DE", "Denver, CO"
            return mapped
        if country in _REGION_COUNTRY:
            return mapped if _REGION_COUNTRY[country] == mapped else None
        # "Cartagena, ES": an ISO code that can't be a US state names its
        # country (the known city outweighs a Brazilian/Canadian reading)
        if country in _ISO_COUNTRY and country not in _US_STATES:
            return _ISO_COUNTRY[country]
        return None
    if city:
        # A city the curated map doesn't know: its country from the place
        # data ("Zermatt", "Leipzig, DE"), when that country has table rows
        from ..db.places_db import resolve_place

        resolved = resolve_place(destination)
        if resolved:
            return _ISO_COUNTRY.get(resolved.country_code.lower())
    if city and country:
        # Unknown city: a full Canadian / Australian / Brazilian state or
        # province name ("Victoria, British Columbia"; US state names stay
        # out: "Tbilisi, Georgia") or a code with exactly one reading
        # ("Austin, TX", "Trondheim, NO"); "Smalltown, PA" could be the USA
        # or Brazil
        region = _REGION_NAMES.get(country)
        if region and region[1] != "US":
            return _ISO_COUNTRY[region[1].lower()]
        readings = _code_readings(country)
        return readings.pop() if len(readings) == 1 else None
    if city and country is None:
        for name in sorted(_known_countries() | _COUNTRY_ALIASES.keys()):
            prefix = city.removesuffix(" " + name)
            if prefix != city and _city_country(prefix):
                return _country_key(name)
    return None


def _match_table_key(destination: str, keys) -> str | None:
    """The key in ``keys`` naming the destination's country, or None."""
    country = _place_country(destination)
    if country is None:
        return None
    for key in keys:
        if _country_key(key) == country:
            return key
    return None


def _normalise_nationality(nationality: str) -> str:
    return " ".join((nationality or "").lower().split())


def find_visa_row(nationality: str, destination: str) -> dict | None:
    """The _VISA_TABLE row for this exact nationality and destination."""
    nat = _normalise_nationality(nationality)
    dest_key = _match_table_key(destination, {dest for _, dest in _VISA_TABLE})
    return _VISA_TABLE.get((nat, dest_key)) if dest_key else None


def _find_dest_key(destination: str) -> str | None:
    """Destination-scores / emergency-numbers key for a destination."""
    return _match_table_key(
        destination, list(_DESTINATION_SCORES) + list(_EMERGENCY_NUMBERS)
    )


def get_static_emergency_numbers(city: str) -> dict | None:
    """Reference emergency numbers for a city/country, or None if unknown."""
    dest_key = _find_dest_key(city)
    if not dest_key or dest_key not in _EMERGENCY_NUMBERS:
        return None
    return _EMERGENCY_NUMBERS[dest_key]


def _static_emergency_entry(city: str) -> dict | None:
    """One per-city emergency card entry, or None if the city is unknown."""
    numbers = get_static_emergency_numbers(city)
    if numbers is None:
        return None
    return {
        "city": city,
        "emergency_numbers": numbers,
        "embassy": None,
        "hospitals": [],
        "local_phrases": [],
        "local_laws": [],
        "home_country_note": None,
    }


def get_static_emergency_card(request: TravelSearchRequest) -> dict | None:
    """Return static emergency numbers for destination, or None if not found.

    Multi-city trips get a per-city ``cities`` array covering every stop we
    have data for; single-city trips keep the flat schema.
    """
    if request.is_multi_city:
        entries = [
            e
            for e in (_static_emergency_entry(c) for c in request.destinations)
            if e is not None
        ]
        if not entries:
            return None
        return {
            "cities": entries,
            "_static_only": True,  # frontend shows "Loading embassy details..."
        }

    dest_key = _find_dest_key(request.destination)
    if not dest_key or dest_key not in _EMERGENCY_NUMBERS:
        return None
    numbers = _EMERGENCY_NUMBERS[dest_key]
    return {
        "emergency_numbers": numbers,
        "embassy": None,
        "hospitals": [],
        "local_phrases": [],
        "local_laws": [],
        "home_country_note": None,
        "_static_only": True,  # flag so frontend knows to show "Loading embassy details..."
    }


def get_destination_daily_cost(request: TravelSearchRequest) -> float | None:
    """Typical daily spend (USD) for the destination, or None if not in our data."""
    dest_key = _find_dest_key(request.destination)
    if not dest_key or dest_key not in _DESTINATION_SCORES:
        return None
    cost = _DESTINATION_SCORES[dest_key].get("avg_daily_cost_usd")
    return float(cost) if cost else None


# ── Travel-Ease (confidence) scoring ──────────────────────────────────────────
# Weights sum to 1.0 and are chosen by travel-ease impact, NOT equally. Rationale
# is carried per-factor in `why` and summarised in `methodology` so the UI can
# explain the grade:
#   safety (0.30)                 — feeling safe dominates how relaxed a trip is
#   visa_ease (0.25)              — entry friction can delay, complicate or block a trip
#   cost_vs_budget (0.20)         — highly personal; an unaffordable trip isn't "easy"
#   tourist_infrastructure (0.15) — transit/signage ease daily logistics (moderator)
#   english_friendliness (0.10)   — a language gap is mitigable with apps (moderator)
_CONFIDENCE_WEIGHTS: dict[str, float] = {
    "visa_ease": 0.25,
    "safety": 0.30,
    "english_friendliness": 0.10,
    "cost_vs_budget": 0.20,
    "tourist_infrastructure": 0.15,
}

_CONFIDENCE_LABELS: dict[str, str] = {
    "visa_ease": "Visa Ease",
    "safety": "Safety",
    "english_friendliness": "English Friendliness",
    "cost_vs_budget": "Cost vs Budget",
    "tourist_infrastructure": "Infrastructure",
}

_CONFIDENCE_WHY: dict[str, str] = {
    "visa_ease": (
        "Entry requirements can delay, complicate, or outright block a trip, so "
        "visa friction carries a heavy weight (0.25)."
    ),
    "safety": (
        "Personal safety is the single biggest driver of how relaxed a trip "
        "feels, so it carries the most weight (0.30)."
    ),
    "english_friendliness": (
        "A language barrier is usually an inconvenience you can work around with "
        "translation apps and signage, so it carries the least weight (0.10)."
    ),
    "cost_vs_budget": (
        "Whether a destination fits your budget is highly personal and shapes how "
        "comfortable the trip feels, so it carries a substantial weight (0.20)."
    ),
    "tourist_infrastructure": (
        "Reliable transit and tourist services smooth daily logistics but rarely "
        "make or break a trip, so they moderate the score (0.15)."
    ),
}

_SUB_MAX = 20

_CONFIDENCE_METHODOLOGY: dict = {
    "summary": (
        "Travel Ease is a 0–100 score. Each factor is rated out of 20, divided by "
        "its max, multiplied by its weight; the weighted shares are summed and "
        "scaled to 100. Higher means an easier trip. For a multi-destination trip "
        "the overall score is the per-destination scores averaged together, "
        "weighted by nights when a nightly split is given, otherwise a simple mean."
    ),
    "formula": "total = round(100 * sum(sub.score / sub.max * sub.weight))",
    "weights": dict(_CONFIDENCE_WEIGHTS),
    "grades": {
        "green": "total >= 71",
        "amber": "41 <= total <= 70",
        "red": "total < 41",
    },
}


def _confidence_grade(total: float) -> str:
    return "green" if total >= 71 else "amber" if total >= 41 else "red"


def _weighted_total(scores: dict[str, float]) -> int:
    """0–100 weighted total from raw sub-scores, each out of ``_SUB_MAX``."""
    return round(
        100 * sum(scores[k] / _SUB_MAX * w for k, w in _CONFIDENCE_WEIGHTS.items())
    )


def _confidence_days(request: TravelSearchRequest) -> int:
    return max(
        1,
        (
            (request.return_date - request.departure_date).days
            if request.return_date
            else 7
        ),
    )


def _visa_sub(request: TravelSearchRequest, dest_key: str) -> dict:
    """visa_ease ``score``, personalised ``note`` and a deterministic ``tip``."""
    nat_key = _normalise_nationality(request.nationality)
    visa_info = _VISA_TABLE.get((nat_key, dest_key)) or {}
    visa_type = visa_info.get("visa_type", "unknown")
    score = {
        "visa-free": 20,
        "visa-on-arrival": 15,
        "e-visa": 12,
        "visa-required": 6,
    }.get(visa_type, 10)

    nat_label = (request.nationality or "").strip()
    if nat_label:
        article = "an" if nat_label[:1].lower() in "aeiou" else "a"
        prefix = f"As {article} {nat_label} traveler, "
    else:
        prefix = "For your nationality, "
    stay = visa_info.get("max_stay_days")

    if visa_type == "unknown":
        note = (
            "We couldn't verify entry rules for your nationality — check the "
            "destination's official embassy page before booking."
        )
        tip = None
    elif visa_type == "visa-free":
        note = prefix + (
            f"entry is visa-free for up to {stay} days."
            if stay
            else "entry is visa-free."
        )
        tip = None
    elif visa_type == "visa-on-arrival":
        note = prefix + (
            f"a visa is issued on arrival for up to {stay} days."
            if stay
            else "a visa is issued on arrival."
        )
        tip = (
            "Carry your passport, a return ticket and any arrival fee — the visa "
            "is issued at the airport."
        )
    elif visa_type == "e-visa":
        note = prefix + "an e-visa (applied for online) is required before travel."
        tip = "Apply for the e-visa online a few days before you fly so it is approved in time."
    else:  # visa-required
        note = prefix + "a visa must be arranged in advance before travel."
        tip = "Start the visa application well ahead — embassy processing can take a few weeks."
    return {"score": score, "note": note, "tip": tip}


def _cost_sub(request: TravelSearchRequest, dest_key: str, days: int) -> dict:
    """cost_vs_budget ``score``, personalised ``note`` and a deterministic ``tip``.

    The budget is for the whole party; the destination's typical all-in daily
    spend is per person. So the budget per person and day (total ÷ travellers
    ÷ trip days) is what is compared, and multi-city destinations are judged
    on the same per-day figure.
    """
    daily_cost = _DESTINATION_SCORES[dest_key]["avg_daily_cost_usd"]
    if request.budget_usd:
        per_person = request.budget_usd / max(1, request.num_travelers)
        cost_ratio = per_person / (days * daily_cost)
        score = max(0, min(20, int(cost_ratio * 10)))
        days_covered = int(per_person / daily_cost)
        # The daily figure is our own reference estimate, and the budget must
        # also pay for the flights, which this comparison leaves out: say both,
        # so "covers N days" is never read as "the trip fits the budget".
        note = (
            f"Our estimate of a typical all-in day here is about ${daily_cost} "
            "per person (not a quote). Before flights, your budget would pay for "
            f"about {days_covered} such day{'s' if days_covered != 1 else ''}"
            + (
                f" for {request.num_travelers} travellers."
                if request.num_travelers > 1
                else "."
            )
        )
        tip = (
            "By this estimate your budget does not stretch to every day of the "
            "trip, even before flights — consider fewer days, cheaper lodging, "
            "or a lower-cost destination."
            if days_covered < days
            else None
        )
    else:
        score = 12
        note = (
            f"Our estimate of a typical all-in day here is about ${daily_cost} "
            "per person (not a quote); add a budget for a personalised cost score."
        )
        tip = "Set a trip budget to see how far it goes here, by our estimate."
    return {"score": score, "note": note, "tip": tip}


def _score_destination(
    request: TravelSearchRequest, dest_display: str, dest_key: str, days: int
) -> dict:
    """Full per-destination Travel-Ease breakdown for one resolved destination."""
    d = _DESTINATION_SCORES[dest_key]
    visa = _visa_sub(request, dest_key)
    cost = _cost_sub(request, dest_key, days)

    eng_tip = (
        "Download an offline translation app before you go — English is limited here."
        if d["english_friendliness"] < 12
        else None
    )
    safety_tip = (
        "Check your government's latest travel advisory and keep valuables out of sight."
        if d["safety"] < 12
        else None
    )
    infra_tip = (
        "Plan intercity travel in advance — public transport can be limited "
        "outside the main hubs."
        if d["tourist_infrastructure"] < 13
        else None
    )

    facts = {
        "visa_ease": (visa["score"], visa["note"], visa["tip"]),
        "safety": (d["safety"], d["notes"]["safety"], safety_tip),
        "english_friendliness": (
            d["english_friendliness"],
            d["notes"]["english_friendliness"],
            eng_tip,
        ),
        "cost_vs_budget": (cost["score"], cost["note"], cost["tip"]),
        "tourist_infrastructure": (
            d["tourist_infrastructure"],
            d["notes"]["tourist_infrastructure"],
            infra_tip,
        ),
    }
    sub_scores = {
        key: {
            "score": facts[key][0],
            "max": _SUB_MAX,
            "weight": _CONFIDENCE_WEIGHTS[key],
            "label": _CONFIDENCE_LABELS[key],
            "note": facts[key][1],
            "tip": facts[key][2],
            "why": _CONFIDENCE_WHY[key],
        }
        for key in _CONFIDENCE_WEIGHTS
    }
    raw = {key: facts[key][0] for key in _CONFIDENCE_WEIGHTS}
    total = _weighted_total(raw)
    return {
        "destination": dest_display,
        "known": True,
        "total": total,
        "grade": _confidence_grade(total),
        "sub_scores": sub_scores,
    }


def _cumulative_scores(
    pairs: list[tuple[dict, float]], nights_weighted: bool
) -> tuple[dict, int]:
    """Cumulative (overall) sub_scores + 0–100 total across resolved destinations.

    ``pairs`` is a list of (per-destination result, weight). The total is the
    weight-mean of the per-destination totals (identical, before rounding, to
    the weighted total of these averaged sub-scores).
    """
    n = len(pairs)
    wsum = sum(w for _, w in pairs) or float(n)
    avg: dict[str, float] = {}
    note_suffix = " (nights-weighted)." if nights_weighted else "."
    sub_scores: dict[str, dict] = {}
    for key in _CONFIDENCE_WEIGHTS:
        avg[key] = sum(e["sub_scores"][key]["score"] * w for e, w in pairs) / wsum
        sub_scores[key] = {
            "score": round(avg[key]),
            "max": _SUB_MAX,
            "weight": _CONFIDENCE_WEIGHTS[key],
            "label": _CONFIDENCE_LABELS[key],
            "note": f"Combined across your {n} destinations" + note_suffix,
            "tip": None,
            "why": _CONFIDENCE_WHY[key],
        }
    return sub_scores, _weighted_total(avg)


def get_confidence_score(request: TravelSearchRequest) -> dict | None:
    """Travel-Ease score — explainable, personalised and multi-destination aware.

    Backward compatible: top-level ``total``, ``grade``, ``destination`` and
    ``sub_scores`` keep their meaning. For a single destination they describe
    that destination (unchanged behaviour); for a multi-city trip they describe
    the cumulative ``overall`` across resolved destinations so older clients show
    the combined score. New additive fields: per-sub ``weight``/``why``/``tip``,
    top-level ``methodology``, ``destinations`` (per-destination breakdown),
    ``overall`` and ``unknown_destinations``. Returns None only when NO
    destination resolves to our data.
    """
    days = _confidence_days(request)
    requested = (
        list(request.destinations) if request.is_multi_city else [request.destination]
    )

    stays = request.city_stays if request.is_multi_city else None
    nights_weighted = bool(
        request.is_multi_city and request.destination_nights and stays
    )

    scored: list[tuple[dict, float]] = []
    unknown: list[str] = []
    for i, dest in enumerate(requested):
        key = _find_dest_key(dest)
        if key and key in _DESTINATION_SCORES:
            entry = _score_destination(request, dest, key, days)
            weight = (
                float(stays[i]["nights"])
                if (nights_weighted and i < len(stays))
                else 1.0
            )
            scored.append((entry, weight))
        else:
            unknown.append(dest)

    if not scored:
        return None

    destinations = [entry for entry, _ in scored]

    if not request.is_multi_city:
        primary = destinations[0]
        return {
            "total": primary["total"],
            "grade": primary["grade"],
            "destination": primary["destination"],
            "sub_scores": primary["sub_scores"],
            "destinations": destinations,
            "overall": {"total": primary["total"], "grade": primary["grade"]},
            "methodology": dict(_CONFIDENCE_METHODOLOGY),
            "unknown_destinations": unknown,
        }

    overall_subs, overall_total = _cumulative_scores(scored, nights_weighted)
    overall_grade = _confidence_grade(overall_total)
    summary = (
        destinations[0]["destination"]
        if len(destinations) == 1
        else f"{len(destinations)} destinations"
    )
    return {
        "total": overall_total,
        "grade": overall_grade,
        "destination": summary,
        "sub_scores": overall_subs,
        "destinations": destinations,
        "overall": {"total": overall_total, "grade": overall_grade},
        "methodology": dict(_CONFIDENCE_METHODOLOGY),
        "unknown_destinations": unknown,
    }


def get_static_visa(request: TravelSearchRequest) -> dict | None:
    """Return instant visa info from lookup table, or None if not found."""
    info = find_visa_row(request.nationality, request.destination)
    return {"requirement": info} if info else None


# ── SIM static lookup ─────────────────────────────────────────────────────────

_GLOBAL_ESIMS = [
    {
        "provider": "Airalo",
        "plan_name": "Airalo eSIM – 1GB / 7 days",
        "data_gb": 1.0,
        "validity_days": 7,
        "price_usd": 4.50,
        "purchase_location": "online",
        "url": "https://www.airalo.com",
        "snippet": "1GB data valid 7 days. Instant QR activation.",
        "network_quality": {
            "speed": "4G LTE",
            "coverage_rating": "good",
            "coverage_description": "Uses local partner networks; 4G in most urban areas, may vary by destination.",
        },
    },
    {
        "provider": "Airalo",
        "plan_name": "Airalo eSIM – 5GB / 30 days",
        "data_gb": 5.0,
        "validity_days": 30,
        "price_usd": 13.00,
        "purchase_location": "online",
        "url": "https://www.airalo.com",
        "snippet": "5GB data valid 30 days. Instant QR activation.",
        "network_quality": {
            "speed": "4G LTE",
            "coverage_rating": "good",
            "coverage_description": "Uses local partner networks; 4G in most urban areas, may vary by destination.",
        },
    },
    {
        "provider": "Holafly",
        "plan_name": "Holafly Unlimited eSIM – 10 days",
        "data_gb": None,
        "validity_days": 10,
        "price_usd": 27.00,
        "purchase_location": "online",
        "url": "https://www.holafly.com",
        "snippet": "Unlimited data for 10 days. eSIM delivery.",
        "network_quality": {
            "speed": "4G LTE",
            "coverage_rating": "good",
            "coverage_description": "Partners with major local carriers; reliable 4G in cities, slower in rural areas.",
        },
    },
    {
        "provider": "Nomad",
        "plan_name": "Nomad Regional eSIM – 5GB / 30 days",
        "data_gb": 5.0,
        "validity_days": 30,
        "price_usd": 12.00,
        "purchase_location": "online",
        "url": "https://www.getnomad.app",
        "snippet": "5GB regional eSIM valid 30 days.",
        "network_quality": {
            "speed": "4G LTE",
            "coverage_rating": "good",
            "coverage_description": "Regional eSIM with 4G via local partners; coverage depends on destination.",
        },
    },
]

_LOCAL_SIMS = {
    "japan": [
        {
            "provider": "IIJmio",
            "plan_name": "IIJmio Tourist SIM – 3GB / 30 days",
            "data_gb": 3.0,
            "validity_days": 30,
            "price_usd": 18.0,
            "purchase_location": "airport",
            "url": "https://www.iijmio.jp/en",
            "snippet": "Available at Narita/Haneda airports.",
            "network_quality": {
                "speed": "4G LTE",
                "coverage_rating": "good",
                "coverage_description": "Runs on NTT Docomo network; solid 4G LTE across cities, slower in mountainous areas.",
            },
        },
        {
            "provider": "SoftBank",
            "plan_name": "SoftBank Tourist SIM – 7GB / 21 days",
            "data_gb": 7.0,
            "validity_days": 21,
            "price_usd": 32.0,
            "purchase_location": "airport",
            "url": "https://www.softbank.jp/en",
            "snippet": "Available at major airports.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "excellent",
                "coverage_description": "5G in Tokyo, Osaka, and major cities; excellent 4G LTE nationwide including rural areas.",
            },
        },
    ],
    "thailand": [
        {
            "provider": "AIS",
            "plan_name": "AIS Tourist SIM – 15GB / 15 days",
            "data_gb": 15.0,
            "validity_days": 15,
            "price_usd": 12.0,
            "purchase_location": "airport / 7-Eleven",
            "url": "https://www.ais.th",
            "snippet": "Available at airports and 7-Eleven.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "excellent",
                "coverage_description": "Thailand's largest network; 5G in Bangkok, excellent 4G across the country including islands.",
            },
        },
        {
            "provider": "True Move",
            "plan_name": "True Move Unlimited / 8 days",
            "data_gb": None,
            "validity_days": 8,
            "price_usd": 10.0,
            "purchase_location": "airport",
            "url": "https://www.truemoveh.truecorp.co.th",
            "snippet": "Unlimited data for 8 days.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "good",
                "coverage_description": "5G in central Bangkok; reliable 4G in tourist areas, coverage can thin on remote islands.",
            },
        },
        {
            "provider": "DTAC",
            "plan_name": "DTAC Happy – 8GB / 8 days",
            "data_gb": 8.0,
            "validity_days": 8,
            "price_usd": 8.0,
            "purchase_location": "7-Eleven",
            "url": "https://www.dtac.co.th",
            "snippet": "Budget-friendly tourist SIM.",
            "network_quality": {
                "speed": "4G LTE",
                "coverage_rating": "good",
                "coverage_description": "Good 4G in cities and tourist spots; slightly less coverage than AIS in rural Thailand.",
            },
        },
    ],
    "india": [
        {
            "provider": "Jio",
            "plan_name": "Jio Tourist SIM – 42GB / 28 days",
            "data_gb": 42.0,
            "validity_days": 28,
            "price_usd": 7.0,
            "purchase_location": "airport",
            "url": "https://www.jio.com",
            "snippet": "Best value data plan in India.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "excellent",
                "coverage_description": "5G in major metros; India's widest 4G coverage across cities, towns, and highways.",
            },
        },
        {
            "provider": "Airtel",
            "plan_name": "Airtel Tourist SIM – 56GB / 28 days",
            "data_gb": 56.0,
            "validity_days": 28,
            "price_usd": 10.0,
            "purchase_location": "airport",
            "url": "https://www.airtel.in",
            "snippet": "Wide coverage across India.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "excellent",
                "coverage_description": "5G in Delhi, Mumbai, and major cities; strong 4G nationwide with excellent indoor coverage.",
            },
        },
    ],
    "usa": [
        {
            "provider": "T-Mobile",
            "plan_name": "T-Mobile Unlimited / 30 days",
            "data_gb": None,
            "validity_days": 30,
            "price_usd": 40.0,
            "purchase_location": "store",
            "url": "https://www.t-mobile.com",
            "snippet": "Unlimited talk, text, and data.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "excellent",
                "coverage_description": "Extensive 5G and 4G LTE across urban and suburban US; weaker in very rural areas.",
            },
        },
        {
            "provider": "AT&T",
            "plan_name": "AT&T Prepaid – 10GB / 30 days",
            "data_gb": 10.0,
            "validity_days": 30,
            "price_usd": 30.0,
            "purchase_location": "store",
            "url": "https://www.att.com",
            "snippet": "Prepaid plan with nationwide coverage.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "excellent",
                "coverage_description": "Nationwide 5G and LTE; strong coverage in cities and rural areas alike.",
            },
        },
    ],
    "uk": [
        {
            "provider": "Three UK",
            "plan_name": "Three UK – 12GB / 30 days",
            "data_gb": 12.0,
            "validity_days": 30,
            "price_usd": 18.0,
            "purchase_location": "store",
            "url": "https://www.three.co.uk",
            "snippet": "Good coverage across the UK.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "good",
                "coverage_description": "5G in London and major cities; 4G covers most of the UK but weaker in Scottish Highlands.",
            },
        },
        {
            "provider": "Vodafone",
            "plan_name": "Vodafone PAYG – 20GB / 30 days",
            "data_gb": 20.0,
            "validity_days": 30,
            "price_usd": 20.0,
            "purchase_location": "store",
            "url": "https://www.vodafone.co.uk",
            "snippet": "Pay as you go SIM card.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "excellent",
                "coverage_description": "5G in 100+ UK cities; excellent 4G nationwide including rural areas.",
            },
        },
    ],
    "australia": [
        {
            "provider": "Telstra",
            "plan_name": "Telstra Tourist – 25GB / 28 days",
            "data_gb": 25.0,
            "validity_days": 28,
            "price_usd": 25.0,
            "purchase_location": "airport",
            "url": "https://www.telstra.com.au",
            "snippet": "Best coverage in Australia.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "excellent",
                "coverage_description": "Australia's widest network; 5G in major cities, 4G covers 98.8% of the population including outback highways.",
            },
        },
        {
            "provider": "Optus",
            "plan_name": "Optus Tourist – 30GB / 28 days",
            "data_gb": 30.0,
            "validity_days": 28,
            "price_usd": 22.0,
            "purchase_location": "airport",
            "url": "https://www.optus.com.au",
            "snippet": "Good value tourist SIM.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "good",
                "coverage_description": "5G in Sydney, Melbourne, and major cities; good 4G in urban areas, less rural coverage than Telstra.",
            },
        },
    ],
    "singapore": [
        {
            "provider": "Singtel",
            "plan_name": "Singtel hi!Tourist Unlimited / 7 days",
            "data_gb": None,
            "validity_days": 7,
            "price_usd": 12.0,
            "purchase_location": "Changi Airport",
            "url": "https://www.singtel.com",
            "snippet": "Unlimited data for 7 days.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "excellent",
                "coverage_description": "Nationwide 5G coverage across Singapore; fastest speeds in Southeast Asia.",
            },
        }
    ],
    "france": [
        {
            "provider": "Orange",
            "plan_name": "Orange Holiday – 50GB / 14 days",
            "data_gb": 50.0,
            "validity_days": 14,
            "price_usd": 55.0,
            "purchase_location": "airport",
            "url": "https://www.orange.fr",
            "snippet": "Works across the EU.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "excellent",
                "coverage_description": "France's top network; 5G in Paris and major cities, excellent 4G across the country and EU roaming.",
            },
        }
    ],
    "uae": [
        {
            "provider": "du",
            "plan_name": "du Tourist – 30GB / 30 days",
            "data_gb": 30.0,
            "validity_days": 30,
            "price_usd": 27.0,
            "purchase_location": "airport",
            "url": "https://www.du.ae",
            "snippet": "Tourist SIM available at Dubai airports.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "excellent",
                "coverage_description": "Blazing fast 5G in Dubai and Abu Dhabi; full 4G coverage across all Emirates.",
            },
        },
        {
            "provider": "Etisalat",
            "plan_name": "Etisalat Tourist – 30GB / 30 days",
            "data_gb": 30.0,
            "validity_days": 30,
            "price_usd": 27.0,
            "purchase_location": "airport",
            "url": "https://www.etisalat.ae",
            "snippet": "Tourist SIM at airports.",
            "network_quality": {
                "speed": "5G",
                "coverage_rating": "excellent",
                "coverage_description": "UAE's largest network; 5G across Dubai and Abu Dhabi with excellent indoor coverage.",
            },
        },
    ],
    "indonesia": [
        {
            "provider": "Telkomsel",
            "plan_name": "Telkomsel Tourist – 25GB / 30 days",
            "data_gb": 25.0,
            "validity_days": 30,
            "price_usd": 10.0,
            "purchase_location": "airport",
            "url": "https://www.telkomsel.com",
            "snippet": "Best coverage in Indonesia.",
            "network_quality": {
                "speed": "4G LTE",
                "coverage_rating": "good",
                "coverage_description": "Indonesia's widest network; 4G in Bali, Jakarta, and major cities, 3G in remote islands.",
            },
        }
    ],
}


# ── Portable WiFi / pocket routers (SIM v2) ──────────────────────────────────
# Portable-WiFi options for travellers. Prices are LABELLED ESTIMATES;
# ``booking_url`` is null here and only ever filled by real URL enrichment in
# the agent (never a model-invented link). ``locations`` are INFORMATIONAL
# place labels (where the option applies), not trust/verification markers.
# Global cloud-SIM routers work in many countries and apply everywhere.
_GLOBAL_PORTABLE_WIFI = [
    {
        "name": "GlocalMe (cloud-SIM router)",
        "type": "purchase",
        "provider_location": "Online (GlocalMe store / Amazon); ships worldwide",
        "price_info": "≈$120–160 device, data from ≈$5–9/day (estimate)",
        "coverage": "140+ countries, multi-network 4G",
        "device": "Pocket router, up to 5–10 devices, ~12h battery",
        "booking_url": None,
        "tips": "Buy the device once, then top up pay-as-you-go data per trip — no local SIM swap needed.",
        "locations": ["Worldwide (140+ countries)"],
        "sources": [
            {
                "title": "GlocalMe — portable WiFi hotspots & cloud-SIM data",
                "url": "https://www.glocalme.com/",
                "publisher": "GlocalMe",
                "as_of": "2026",
            }
        ],
    },
    {
        "name": "Solis (Skyroam) hotspot",
        "type": "rental",
        "provider_location": "Online rental or purchase; kiosks in some airport hubs",
        "price_info": "≈$9/day unlimited daypass; device ≈$150 (estimate)",
        "coverage": "130+ countries, 4G LTE",
        "device": "Pocket router, up to 10 devices, ~16h battery",
        "booking_url": None,
        "tips": "Daypasses are pay-per-use — good for short trips or a group sharing one device.",
        "locations": ["Worldwide (130+ countries)"],
        "sources": [
            {
                "title": "Solis — global WiFi hotspot & data plans",
                "url": "https://soliswifi.co/",
                "publisher": "Solis",
                "as_of": "2026",
            }
        ],
    },
]

# Country-specific pocket-WiFi markets with well-known, real providers.
_LOCAL_PORTABLE_WIFI = {
    "japan": [
        {
            "name": "NINJA WiFi",
            "type": "rental",
            "provider_location": "Narita, Haneda, Kansai & other airport counters; online pre-order",
            "price_info": "≈¥900–1,300/day (estimate)",
            "coverage": "Nationwide 4G LTE / 5G",
            "device": "Pocket router, up to ~10 devices, ~8h battery",
            "booking_url": None,
            "tips": "Reserve online, collect at the airport counter on arrival, return in a post box on departure.",
            "locations": ["Japan"],
            "sources": [
                {
                    "title": "NINJA WiFi — pocket WiFi rental for Japan",
                    "url": "https://ninjawifi.com/en/",
                    "publisher": "NINJA WiFi",
                    "as_of": "2026",
                }
            ],
        },
        {
            "name": "Japan Wireless",
            "type": "rental",
            "provider_location": "Delivered to your hotel or airport; online pre-order",
            "price_info": "≈¥800–1,200/day (estimate)",
            "coverage": "Nationwide 4G LTE",
            "device": "Pocket router, up to ~10 devices, ~10h battery",
            "booking_url": None,
            "tips": "Order ahead for hotel delivery; a prepaid return envelope is included.",
            "locations": ["Japan"],
            "sources": [
                {
                    "title": "Japan Wireless — pocket WiFi & SIM rental",
                    "url": "https://www.japan-wireless.com/",
                    "publisher": "Japan Wireless",
                    "as_of": "2026",
                }
            ],
        },
    ],
}

# Starlink availability is a CHECKABLE FACT — Starlink publishes country
# coverage. Always carry an as-of year (coverage changes). ``available`` is
# null only when genuinely uncertain — we never guess a definite yes/no.
# Source: Starlink official availability map (captured 2026).
_STARLINK_AS_OF = "2026"

# The authoritative source for the availability claim (any tri-state): Starlink's
# own coverage/availability map. A real, clean URL — never fabricated.
_STARLINK_SOURCES = [
    {
        "title": "Starlink availability map",
        "url": "https://www.starlink.com/map",
        "publisher": "Starlink",
        "as_of": _STARLINK_AS_OF,
    }
]

_STARLINK = {
    "japan": {
        "available": True,
        "service": "Roam",
        "locations": ["Japan"],
        "notes": "Starlink Roam works across Japan. Needs a dish + active subscription — best for remote or rural stays where cellular is weak, not a substitute for a local SIM or pocket WiFi in cities.",
    },
    "usa": {
        "available": True,
        "service": "Roam",
        "locations": ["United States"],
        "notes": "Starlink Roam works nationwide, including remote areas. Needs a dish + active subscription — aimed at RVs, boats and rural stays rather than city travel, where a local SIM is simpler.",
    },
    "uk": {
        "available": True,
        "service": "Roam",
        "locations": ["United Kingdom"],
        "notes": "Starlink Roam is available across the UK. Needs a dish + active subscription — most useful for remote countryside stays; a local SIM covers towns and cities.",
    },
    "france": {
        "available": True,
        "service": "Roam",
        "locations": ["France"],
        "notes": "Starlink Roam is available in France. Needs a dish + active subscription — best for rural or off-grid stays, not a substitute for a local SIM in cities.",
    },
    "australia": {
        "available": True,
        "service": "Roam",
        "locations": ["Australia"],
        "notes": "Starlink Roam covers Australia, including the outback. Needs a dish + active subscription — ideal for remote road trips; cities are well served by local SIMs.",
    },
    "singapore": {
        "available": True,
        "service": "Roam",
        "locations": ["Singapore"],
        "notes": "Starlink is available in Singapore. Given the city-state's dense cellular coverage, a local SIM or eSIM is the practical choice for travellers; Starlink suits fixed or specialised use.",
    },
    "indonesia": {
        "available": True,
        "service": "Roam",
        "locations": ["Indonesia"],
        "notes": "Starlink is available in Indonesia, including Bali and remote islands. Needs a dish + active subscription — valuable where terrestrial networks are weak; a local SIM covers most tourist areas.",
    },
    "uae": {
        "available": True,
        "service": "Roam",
        "locations": ["United Arab Emirates"],
        "notes": "Starlink launched in the UAE in 2026 under a national licence. Aimed mainly at fixed residential and business use; for travellers a local SIM or eSIM is the simpler option in cities.",
    },
    "india": {
        "available": False,
        "service": "Roam",
        "locations": [],
        "notes": "Starlink is not yet available for consumer use in India — pending regulatory approval as of 2026. Use a local SIM, eSIM or pocket WiFi.",
    },
    "thailand": {
        "available": False,
        "service": "Roam",
        "locations": [],
        "notes": "Starlink is not yet available for consumer use in Thailand — pending regulatory approval as of 2026. Use a local SIM, eSIM or pocket WiFi.",
    },
}

# When the destination country is unknown or Starlink coverage cannot be
# confirmed, we state uncertainty rather than guess (available: null).
_STARLINK_DEFAULT = {
    "available": None,
    "service": "Roam",
    "locations": [],
    "notes": "Starlink coverage for this destination could not be confirmed. Check Starlink's official availability map before relying on it — a local SIM, eSIM or pocket WiFi is the dependable option for travellers.",
}


def _static_portable_wifi(destination: str) -> dict:
    """Portable-WiFi block: country-specific options (if any) + global ones."""
    items: list[dict] = []
    key = _match_table_key(destination, _LOCAL_PORTABLE_WIFI)
    if key:
        items.extend(dict(it) for it in _LOCAL_PORTABLE_WIFI[key])
    items.extend(dict(it) for it in _GLOBAL_PORTABLE_WIFI)
    for it in items:
        it["locations"] = list(it["locations"])
        # Deep-copy sources so provenance filtering never mutates the module seed.
        it["sources"] = [dict(src) for src in it.get("sources", [])]
    return {
        "available": bool(items),
        "items": items,
        "notes": (
            "Portable WiFi (pocket routers) share one connection across several "
            "devices — handy for families and groups. Prices are estimates; book "
            "only through the provider's own site."
        ),
    }


def _static_starlink(destination: str) -> dict:
    """Starlink availability block, always carrying an as-of year."""
    key = _match_table_key(destination, _STARLINK)
    base = _STARLINK[key] if key else _STARLINK_DEFAULT
    return {
        "available": base["available"],
        "service": base["service"],
        "locations": list(base["locations"]),
        "notes": base["notes"],
        "as_of": _STARLINK_AS_OF,
        "sources": [dict(src) for src in _STARLINK_SOURCES],
    }


def get_static_sim(request: TravelSearchRequest) -> dict:
    """Return instant SIM plans from lookup. Always returns global eSIMs + local if known.

    Additive SIM v2 blocks (``portable_wifi``, ``starlink``) ride alongside the
    existing ``plans`` list. Older clients ignore them; the schema never changes
    ``plans``.
    """
    plans = []

    # Find local SIMs
    key = _match_table_key(request.destination, _LOCAL_SIMS)
    if key:
        plans.extend(_LOCAL_SIMS[key])

    # Always add global eSIMs
    plans.extend(_GLOBAL_ESIMS)
    plans.sort(key=lambda p: p["price_usd"])
    return {
        "plans": plans,
        "portable_wifi": _static_portable_wifi(request.destination),
        "starlink": _static_starlink(request.destination),
    }


# ── Tips static lookup ────────────────────────────────────────────────────────

_UNIVERSAL_TIPS = [
    {
        "title": "Keep copies of passport and insurance separately",
        "body": "Store digital copies in cloud storage and carry a physical copy separate from originals. In case of theft, this speeds up embassy assistance.",
        "category": "safety",
        "severity": "warning",
        "source_url": "https://travel.state.gov/content/travel/en/international-travel/before-you-go.html",
    },
    {
        "title": "Notify your bank before travelling",
        "body": "Contact your bank and credit card company about your travel dates and destinations to prevent fraud blocks on your cards abroad.",
        "category": "money",
        "severity": "warning",
        "source_url": "https://www.consumerfinance.gov/about-us/blog/using-credit-or-debit-card-internationally/",
    },
    {
        "title": "Buy comprehensive travel insurance",
        "body": "Ensure coverage for medical emergencies, trip cancellation, lost luggage, and emergency evacuation. Hospital bills abroad can be devastating without insurance.",
        "category": "health",
        "severity": "warning",
        "source_url": "https://www.who.int/news-room/questions-and-answers/item/travel-advice",
    },
    {
        "title": "Use official taxi apps to avoid overcharging",
        "body": "Use Uber, Bolt, Grab, or local equivalents instead of unlicensed taxis. This ensures metered fares, GPS tracking, and a payment record.",
        "category": "transport",
        "severity": "info",
        "source_url": "https://www.lonelyplanet.com/articles/safe-taxi-tips",
    },
    {
        "title": "Register your trip with your embassy",
        "body": "Most countries offer traveler enrollment programs (e.g., US STEP program) that send emergency alerts and help locate you in a crisis.",
        "category": "safety",
        "severity": "info",
        "source_url": "https://step.state.gov/",
    },
    {
        "title": "Use ATMs inside banks, not on the street",
        "body": "Street-side ATMs are common targets for card skimming devices. Use ATMs inside bank branches or shopping malls for better security.",
        "category": "money",
        "severity": "warning",
        "source_url": "https://www.europol.europa.eu/crime-areas-and-statistics/crime-areas/forgery-of-money-and-means-of-payment/payment-card-fraud",
    },
    {
        "title": "Download offline maps before arriving",
        "body": "Download Google Maps or Maps.me offline maps for your destination. This works without data and saves you from getting lost if your SIM isn't set up yet.",
        "category": "transport",
        "severity": "info",
        "source_url": "https://support.google.com/maps/answer/6291838",
    },
    {
        "title": "Learn basic local phrases",
        "body": "Knowing 'Hello', 'Thank you', 'Sorry', and 'How much?' in the local language goes a long way. Locals appreciate the effort and you'll get better service.",
        "category": "culture",
        "severity": "info",
        "source_url": "https://www.lonelyplanet.com/articles/essential-travel-phrases",
    },
    {
        "title": "Carry a basic medical kit",
        "body": "Pack paracetamol, anti-diarrhoea tablets, antihistamine, plasters, and any personal medications. Pharmacies abroad may not stock your brand or require a local prescription.",
        "category": "health",
        "severity": "info",
        "source_url": "https://wwwnc.cdc.gov/travel/page/pack-smart",
    },
    {
        "title": "Research common local scams before arrival",
        "body": "Every destination has well-documented tourist scams. A 10-minute search before your trip can save you from costly and frustrating situations.",
        "category": "scam",
        "severity": "warning",
        "source_url": "https://www.lonelyplanet.com/articles/common-travel-scams",
    },
]

_DESTINATION_TIPS = {
    "japan": [
        {
            "title": "No tipping — it's considered rude",
            "body": "Tipping is not part of Japanese culture and can cause confusion or offense. Service charges are included in prices. Simply say 'gochisousama' (thank you for the meal) instead.",
            "category": "culture",
            "severity": "info",
            "source_url": "https://www.japan-guide.com/e/e2023.html",
        },
        {
            "title": "Carry cash — many places are cash-only",
            "body": "Despite Japan's tech reputation, many restaurants, temples, and small shops only accept cash. Withdraw yen from 7-Eleven ATMs (most reliable for foreign cards).",
            "category": "money",
            "severity": "warning",
            "source_url": "https://www.japan-guide.com/e/e2208.html",
        },
        {
            "title": "Get a Suica or Pasmo IC card",
            "body": "These rechargeable transit cards work on all trains, buses, and even convenience stores. Buy at any JR station or airport. Saves time vs buying individual tickets.",
            "category": "transport",
            "severity": "info",
            "source_url": "https://www.japan-guide.com/e/e2359_003.html",
        },
        {
            "title": "Remove shoes indoors",
            "body": "Always remove shoes when entering homes, ryokans, temples, and some restaurants. Look for shoe racks or a raised floor at the entrance.",
            "category": "culture",
            "severity": "info",
            "source_url": "https://www.japan-guide.com/e/e2001.html",
        },
        {
            "title": "Stay silent on public transport",
            "body": "Talking on phones or speaking loudly on trains and buses is considered very rude. Put your phone on silent mode (manner mode).",
            "category": "culture",
            "severity": "info",
            "source_url": "https://www.japan-guide.com/e/e2014.html",
        },
    ],
    "thailand": [
        {
            "title": "Never criticise the Royal Family",
            "body": "Thailand has strict lèse-majesté laws — any criticism of the monarchy is a criminal offence punishable by 3-15 years imprisonment. This applies to foreigners too.",
            "category": "legal",
            "severity": "danger",
            "source_url": "https://www.gov.uk/foreign-travel-advice/thailand/local-laws-and-customs",
        },
        {
            "title": "Beware the tuk-tuk gem shop scam",
            "body": "Tuk-tuk drivers may offer very cheap rides but divert you to gem shops or tailors where they earn commission. The gems are worthless. Use Grab app or metered taxis.",
            "category": "tourist_trap",
            "severity": "warning",
            "source_url": "https://www.renown-travel.com/thailand/scams.html",
        },
        {
            "title": "Drink bottled water only",
            "body": "Tap water is not safe to drink in Thailand. Buy sealed bottled water and check the seal is intact. Ice in tourist restaurants is usually fine (made from purified water).",
            "category": "health",
            "severity": "warning",
            "source_url": "https://wwwnc.cdc.gov/travel/destinations/traveler/none/thailand",
        },
        {
            "title": "Dress modestly at temples",
            "body": "Cover shoulders and knees at Thai temples. Many provide sarongs to borrow, but bringing your own is faster. Remove shoes before entering temple buildings.",
            "category": "culture",
            "severity": "warning",
            "source_url": "https://www.tourismthailand.org/Articles/plan-your-trip-temple-etiquette",
        },
    ],
    "india": [
        {
            "title": "Tap water is NOT safe to drink",
            "body": "Never drink tap water in India. Use sealed bottled water for drinking and brushing teeth. Avoid ice in street-side stalls.",
            "category": "health",
            "severity": "danger",
            "source_url": "https://wwwnc.cdc.gov/travel/destinations/traveler/none/india",
        },
        {
            "title": "Beware of fake travel agents at train stations",
            "body": "Touts near major stations claim 'the booking office is closed' and redirect you to private agencies charging 5-10x the price. Book trains on the official IRCTC app.",
            "category": "tourist_trap",
            "severity": "warning",
            "source_url": "https://www.lonelyplanet.com/articles/scams-india",
        },
        {
            "title": "Bargain at markets — first price is tourist price",
            "body": "In bazaars and street markets, the quoted price for tourists is typically 3-5x the local price. Negotiate politely and aim for 40-60% of the asking price.",
            "category": "money",
            "severity": "info",
            "source_url": "https://www.lonelyplanet.com/india/narratives/practical-information/money/bargaining",
        },
        {
            "title": "Get Hepatitis A and Typhoid vaccinations",
            "body": "The CDC recommends Hepatitis A, Typhoid, and routine vaccinations before visiting India. Consult your doctor 4-6 weeks before travel.",
            "category": "health",
            "severity": "warning",
            "source_url": "https://wwwnc.cdc.gov/travel/destinations/traveler/none/india",
        },
    ],
    "france": [
        {
            "title": "Gold ring scam near the Eiffel Tower",
            "body": "Someone 'finds' a gold ring and offers it to you, then demands money. It's a worthless brass ring. Simply say 'non merci' and walk away.",
            "category": "tourist_trap",
            "severity": "warning",
            "source_url": "https://www.paris.fr/en/pages/staying-safe-in-paris-7601",
        },
        {
            "title": "Petition scam at major landmarks",
            "body": "Groups approach with petitions for 'deaf children' or similar causes. While you sign, accomplices pickpocket you. Never stop for clipboard-wielding strangers.",
            "category": "scam",
            "severity": "warning",
            "source_url": "https://www.paris.fr/en/pages/staying-safe-in-paris-7601",
        },
        {
            "title": "Say 'Bonjour' when entering any shop",
            "body": "Not greeting staff when entering a shop or restaurant is considered very rude in France. A simple 'Bonjour' makes a huge difference in how you're treated.",
            "category": "culture",
            "severity": "info",
            "source_url": "https://www.france.fr/en/useful-info/etiquette-french-style",
        },
        {
            "title": "Pickpockets are rampant at the Louvre and metro",
            "body": "Keep valuables in front pockets or a cross-body bag. Be especially vigilant on metro lines 1, 4, and RER B (airport line). Groups of children may surround you as a distraction.",
            "category": "safety",
            "severity": "warning",
            "source_url": "https://www.prefecturedepolice.interieur.gouv.fr/en",
        },
    ],
    "uk": [
        {
            "title": "Use Oyster or contactless for London transport",
            "body": "Single tickets are much more expensive. Get an Oyster card or use any contactless bank card — daily and weekly caps mean you never overpay.",
            "category": "transport",
            "severity": "info",
            "source_url": "https://tfl.gov.uk/fares/how-to-pay-and-where-to-buy-tickets-and-oyster/pay-as-you-go/contactless-and-mobile-pay-as-you-go",
        },
        {
            "title": "Budget at least £80-150 per day in London",
            "body": "London is one of the world's most expensive cities. Budget meals are £10-15, attractions £15-30, and hotels £100+ per night even for budget options.",
            "category": "money",
            "severity": "info",
            "source_url": "https://www.visitlondon.com/traveller-information/essential-information/money",
        },
    ],
    "uae": [
        {
            "title": "Dress modestly in public areas",
            "body": "While Dubai is liberal by Gulf standards, modest dress is expected in malls, souks, and public areas. Swimwear is only acceptable at beaches and pools.",
            "category": "culture",
            "severity": "warning",
            "source_url": "https://www.visitdubai.com/en/articles/dubai-dress-code",
        },
        {
            "title": "No public displays of affection",
            "body": "PDA (kissing, hugging) in public is illegal in the UAE and can result in fines or arrest. Hold hands discreetly at most.",
            "category": "legal",
            "severity": "danger",
            "source_url": "https://www.gov.uk/foreign-travel-advice/united-arab-emirates/local-laws-and-customs",
        },
        {
            "title": "Extreme heat June-August",
            "body": "Summer temperatures regularly exceed 45°C (113°F). If visiting in summer, plan outdoor activities for early morning or evening. Stay hydrated and use SPF 50+.",
            "category": "health",
            "severity": "warning",
            "source_url": "https://www.visitdubai.com/en/articles/dubai-weather",
        },
    ],
}


def get_static_tips(request: TravelSearchRequest) -> dict:
    """Return instant tips from lookup. Always returns universal tips + destination-specific."""
    tips = []

    key = _match_table_key(request.destination, _DESTINATION_TIPS)
    if key:
        tips.extend(_DESTINATION_TIPS[key])

    tips.extend(_UNIVERSAL_TIPS)
    # Sort: danger, warning, info
    severity_order = {"danger": 0, "warning": 1, "info": 2}
    tips.sort(key=lambda t: severity_order.get(t["severity"], 2))
    return {"tips": tips}


# ── Getting Around static lookup ─────────────────────────────────────────────

_UNIVERSAL_TRANSPORT_TIPS = [
    {
        "name": "Rideshare Apps",
        "type": "rideshare",
        "scope": "intra_city",
        "description": "Use Uber, Bolt, Lyft, Grab, or local equivalents for safe, metered rides with GPS tracking and digital receipts.",
        "coverage": "Available in most major cities worldwide",
        "price_info": "Varies by city; typically cheaper than traditional taxis",
        "operating_hours": "24/7 in most cities",
        "tips": "Compare prices across apps before booking. Surge pricing applies during peak hours and bad weather. Always verify the license plate and driver name before getting in.",
        "booking_url": "https://www.uber.com",
        "tourist_pass": None,
    },
    {
        "name": "Walking Tours & Exploration on Foot",
        "type": "walking",
        "scope": "intra_city",
        "description": "Many city centres and tourist districts are best explored on foot. Free walking tours are available in most major destinations.",
        "coverage": "City centres and tourist areas",
        "price_info": "Free (tip-based walking tours typically $10-20 per person)",
        "operating_hours": "Daylight hours recommended; well-lit areas at night",
        "tips": "Download offline maps before arriving. Wear comfortable shoes. Stay aware of your surroundings, especially at night. Many cities have excellent pedestrian zones.",
        "booking_url": "https://www.freetour.com",
        "tourist_pass": None,
    },
    {
        "name": "Airport Transfer Services",
        "type": "taxi",
        "scope": "intra_city",
        "description": "Pre-book airport transfers for hassle-free arrival. Avoids language barriers and scam taxis at the airport.",
        "coverage": "Airport to city centre / hotel",
        "price_info": "Fixed fare, typically $20-80 depending on city and distance",
        "operating_hours": "24/7",
        "tips": "Book online before arrival for the best rates. Many hotels offer free or discounted airport shuttles — ask when booking your room.",
        "booking_url": "https://www.welcomepickups.com",
        "tourist_pass": None,
    },
    {
        "name": "Car Rental (International)",
        "type": "car_rental",
        "scope": "inter_city",
        "description": "Rent a car for flexibility on inter-city travel and rural exploration. International companies available at most airports.",
        "coverage": "Nationwide, best for areas with limited public transport",
        "price_info": "$30-80/day depending on vehicle and country; fuel extra",
        "operating_hours": "Pick-up/drop-off at rental office hours (airport desks often 24/7)",
        "tips": "Check if your home driving licence is valid or if you need an International Driving Permit (IDP). Book online in advance for better rates. Inspect the car thoroughly before driving off and photograph any existing damage.",
        "booking_url": "https://www.rentalcars.com",
        "tourist_pass": None,
    },
]

_GETTING_AROUND_TABLE = {
    "japan": [
        {
            "name": "Tokyo Metro & Toei Subway",
            "type": "metro",
            "scope": "intra_city",
            "description": "Extensive subway network covering all of Tokyo with 13 lines and 286 stations. Clean, punctual, and efficient.",
            "coverage": "All major Tokyo districts — Shinjuku, Shibuya, Ginza, Asakusa, Roppongi, Ueno, Akihabara",
            "price_info": "¥170-320 per ride ($1.10-2.10); day pass ¥600 ($4)",
            "operating_hours": "05:00-00:30 daily",
            "tips": "Get a Suica or Pasmo IC card at any station — it works on all trains, buses, and even convenience stores. Avoid rush hour (07:30-09:30). Women-only cars available on some lines during peak hours.",
            "booking_url": "https://www.tokyometro.jp/en/",
            "tourist_pass": "Tokyo Subway Ticket: 24h ¥800 / 48h ¥1,200 / 72h ¥1,500",
        },
        {
            "name": "JR Lines (Yamanote, Chuo, etc.)",
            "type": "train",
            "scope": "intra_city",
            "description": "JR East operates key urban rail lines including the iconic Yamanote loop line connecting major hubs.",
            "coverage": "Yamanote loop (Shibuya, Shinjuku, Ikebukuro, Ueno, Tokyo, Shinagawa); Chuo line to western suburbs",
            "price_info": "¥150-500 per ride ($1-3.30); covered by Japan Rail Pass",
            "operating_hours": "04:30-01:00 daily",
            "tips": "The Yamanote line is your best friend for getting between major stations. Works with Suica/Pasmo. Platform signs show next train in English.",
            "booking_url": "https://www.jreast.co.jp/e/",
            "tourist_pass": "Japan Rail Pass: 7-day ¥50,000 ($333) for nationwide JR trains including Shinkansen",
        },
        {
            "name": "Shinkansen (Bullet Train)",
            "type": "train",
            "scope": "inter_city",
            "description": "High-speed rail connecting major cities at up to 320 km/h. Tokyo to Osaka in 2h15m, Tokyo to Kyoto in 2h10m.",
            "coverage": "Tokyo, Osaka, Kyoto, Hiroshima, Nagoya, Sendai, Kanazawa, Hakodate, and more",
            "price_info": "Tokyo-Kyoto: ¥13,320 ($89); Tokyo-Osaka: ¥13,870 ($92). Covered by Japan Rail Pass.",
            "operating_hours": "06:00-23:30 daily; departures every 5-15 minutes on Tokaido line",
            "tips": "Reserve seats online via SmartEX app or at JR ticket offices. Japan Rail Pass pays for itself after 1 round-trip to Kyoto. Green car (first class) is worth the upgrade for long journeys.",
            "booking_url": "https://smart-ex.jp/en/",
            "tourist_pass": "Japan Rail Pass: 7-day ¥50,000 / 14-day ¥80,000 / 21-day ¥100,000",
        },
        {
            "name": "Tokyo City Buses",
            "type": "bus",
            "scope": "intra_city",
            "description": "Toei bus network covers areas not well-served by subway. Flat fare and IC card compatible.",
            "coverage": "Residential areas, waterfront, and connections between subway gaps",
            "price_info": "¥210 flat fare ($1.40); free with Toei one-day pass",
            "operating_hours": "05:30-23:00 daily",
            "tips": "Enter from the front door and tap your IC card. Bus displays and announcements are in English on major routes. Useful for reaching Odaiba and waterfront areas.",
            "booking_url": "https://www.kotsu.metro.tokyo.jp/eng/",
            "tourist_pass": "Toei One-Day Pass: ¥500 (bus + Toei subway)",
        },
        {
            "name": "Taxis & Japan Taxi App",
            "type": "taxi",
            "scope": "intra_city",
            "description": "Metered taxis are safe, clean, and honest but expensive. Auto-opening doors are standard.",
            "coverage": "Everywhere in Tokyo and all major cities",
            "price_info": "Base fare ¥500 ($3.30); typical ride ¥1,000-3,000 ($7-20). 20% surcharge after 22:00.",
            "operating_hours": "24/7",
            "tips": "Use the Japan Taxi or GO app to book. Doors open and close automatically — don't touch them. Most drivers don't speak English, so have your destination written in Japanese or show the map on your phone.",
            "booking_url": "https://japantaxi.jp/",
            "tourist_pass": None,
        },
        {
            "name": "Highway Buses",
            "type": "long_distance_bus",
            "scope": "inter_city",
            "description": "Affordable overnight and daytime buses connecting major cities. A budget alternative to Shinkansen.",
            "coverage": "Tokyo-Osaka, Tokyo-Kyoto, Tokyo-Nagoya, and regional routes",
            "price_info": "Tokyo-Osaka: ¥3,000-6,000 ($20-40); overnight buses save a night's hotel",
            "operating_hours": "Daytime and overnight departures",
            "tips": "Book via Willer Express or Japan Bus Lines. Overnight buses have reclining seats, curtains, and USB charging. Arrive at departure point 15 minutes early.",
            "booking_url": "https://willerexpress.com/en/",
            "tourist_pass": None,
        },
    ],
    "thailand": [
        {
            "name": "BTS Skytrain",
            "type": "metro",
            "scope": "intra_city",
            "description": "Elevated rail system covering central Bangkok with 2 lines. Air-conditioned and fast. Connects shopping districts and major attractions.",
            "coverage": "Sukhumvit line (Mo Chit to Bearing) and Silom line (National Stadium to Bang Wa). Key stops: Siam, Asok, Chit Lom, Saphan Taksin.",
            "price_info": "฿16-62 per ride ($0.45-1.75); day pass ฿140 ($4)",
            "operating_hours": "05:15-00:00 daily",
            "tips": "Buy a Rabbit card for stored-value travel (no queuing for tokens). Siam station is the interchange hub. Avoid rush hour (07:30-09:00, 17:00-19:00). Extremely crowded on weekday evenings.",
            "booking_url": "https://www.bts.co.th/eng/",
            "tourist_pass": "One-Day Pass: ฿140 ($4) unlimited rides",
        },
        {
            "name": "MRT (Mass Rapid Transit)",
            "type": "metro",
            "scope": "intra_city",
            "description": "Underground metro complementing the BTS. Blue line is a loop; Purple line serves northern suburbs.",
            "coverage": "Blue line: Hua Lamphong, Sukhumvit, Chatuchak, Chinatown, Sanam Chai. Purple line: Tao Poon to Khlong Bang Phai.",
            "price_info": "฿17-42 per ride ($0.50-1.20)",
            "operating_hours": "06:00-00:00 daily",
            "tips": "Use a stored-value MRT card (different from BTS Rabbit card). Sanam Chai station is closest to the Grand Palace area. Air-conditioned refuge from the heat.",
            "booking_url": "https://www.mrta.co.th/en/",
            "tourist_pass": None,
        },
        {
            "name": "Grab (Southeast Asia Rideshare)",
            "type": "rideshare",
            "scope": "intra_city",
            "description": "The dominant rideshare app in Southeast Asia. Offers cars, bikes, and tuk-tuks with upfront pricing.",
            "coverage": "All of Bangkok and major Thai cities (Chiang Mai, Phuket, Pattaya)",
            "price_info": "GrabCar: ฿80-300 ($2.30-8.50) for typical rides. GrabBike: ฿25-80 ($0.70-2.30).",
            "operating_hours": "24/7",
            "tips": "Always use Grab instead of hailing random tuk-tuks to avoid inflated tourist prices. GrabBike is fastest for short trips in traffic. Set pickup pin precisely — Bangkok traffic makes wrong pickups costly.",
            "booking_url": "https://www.grab.com/th/en/",
            "tourist_pass": None,
        },
        {
            "name": "Chao Phraya Express Boat",
            "type": "water_transport",
            "scope": "intra_city",
            "description": "River boats along the Chao Phraya River connecting key tourist areas. The orange flag boat is the tourist-friendly option.",
            "coverage": "Nonthaburi to Wat Rajsingkorn — stops at Grand Palace, Wat Arun, Khao San Road area, Chinatown, Asiatique",
            "price_info": "฿16 flat fare ($0.45) on orange flag; tourist boat ฿60 ($1.70) with commentary",
            "operating_hours": "06:00-19:30 (orange flag); tourist boat 09:00-18:00",
            "tips": "The cheapest and most scenic way to reach the Grand Palace and Wat Arun. Buy tickets on the pier. Blue flag tourist boats have English commentary but cost more. Combine with canal boats for a fuller experience.",
            "booking_url": "https://www.chaophrayaexpressboat.com/en/",
            "tourist_pass": None,
        },
        {
            "name": "Metered Taxis",
            "type": "taxi",
            "scope": "intra_city",
            "description": "Abundant and cheap metered taxis in Bangkok. Colourful fleet is easy to spot. Always insist on the meter.",
            "coverage": "All of Bangkok and surrounding areas",
            "price_info": "฿35 base fare ($1); typical ride ฿60-200 ($1.70-5.70). Airport to city: ฿250-400 ($7-11) + tolls.",
            "operating_hours": "24/7",
            "tips": "ALWAYS insist on the meter ('meter dai mai?'). If the driver refuses, take the next one. Expressway tolls are paid by the passenger (฿25-75 per toll). Have small bills ready — drivers often claim no change.",
            "booking_url": None,
            "tourist_pass": None,
        },
        {
            "name": "Songthaew & Tuk-Tuk",
            "type": "tourist_transport",
            "scope": "intra_city",
            "description": "Iconic Thai transport. Songthaews (red trucks) are shared taxis; tuk-tuks are three-wheeled open-air vehicles.",
            "coverage": "Tourist areas in Bangkok, Chiang Mai, Phuket, and beach towns",
            "price_info": "Tuk-tuk: ฿100-300 ($2.85-8.50) negotiable. Songthaew: ฿20-40 ($0.55-1.15) shared.",
            "operating_hours": "Daytime, roughly 07:00-22:00",
            "tips": "Tuk-tuks are an experience but not cheap transport — agree on a price BEFORE getting in. Never accept a tuk-tuk driver's suggestion to visit a gem shop or tailor (it's a scam). Songthaews are much cheaper for shared routes.",
            "booking_url": None,
            "tourist_pass": None,
        },
    ],
    "france": [
        {
            "name": "Paris Métro",
            "type": "metro",
            "scope": "intra_city",
            "description": "One of the world's densest metro systems with 16 lines and 308 stations. A station within 500m of almost anywhere in central Paris.",
            "coverage": "All of central Paris and inner suburbs. Key stations: Châtelet-Les Halles, Gare du Nord, Charles de Gaulle-Étoile, Bastille, Montparnasse.",
            "price_info": "Single ticket (t+): €2.15 ($2.30); carnet of 10: €16.90 ($18.20)",
            "operating_hours": "05:30-01:15 (02:15 Fri-Sat)",
            "tips": "Buy a Navigo Easy card and load t+ tickets for contactless tap entry. Keep your ticket until you exit — inspectors check often and fines are €50+. Line 1 and 14 are driverless and very frequent.",
            "booking_url": "https://www.ratp.fr/en",
            "tourist_pass": "Paris Visite Pass: 1-day €13.95 / 2-day €22.65 / 3-day €30.90 / 5-day €43.30 (zones 1-3)",
        },
        {
            "name": "RER (Regional Express)",
            "type": "train",
            "scope": "intra_city",
            "description": "Regional express trains crossing Paris and connecting to suburbs, airports, and Versailles.",
            "coverage": "RER A (east-west through La Défense), RER B (CDG Airport, Gare du Nord), RER C (Versailles), RER D and E.",
            "price_info": "Within Paris: same as Métro (€2.15). To CDG Airport: €11.45. To Versailles: €4.05.",
            "operating_hours": "05:00-01:00 daily",
            "tips": "RER B is the cheapest way from CDG airport to central Paris (35 min). Hold onto your ticket — you need it to exit RER stations. During strikes, RER services are the most disrupted.",
            "booking_url": "https://www.ratp.fr/en",
            "tourist_pass": "Paris Visite zones 1-5 includes airport transfers",
        },
        {
            "name": "TGV (High-Speed Train)",
            "type": "train",
            "scope": "inter_city",
            "description": "France's high-speed rail network reaching 320 km/h. Paris to Lyon in 2h, Paris to Marseille in 3h, Paris to Bordeaux in 2h.",
            "coverage": "Paris to Lyon, Marseille, Nice, Bordeaux, Strasbourg, Lille, Nantes, and more. Also Eurostar to London.",
            "price_info": "Paris-Lyon from €19; Paris-Nice from €29; Paris-Marseille from €25 (Ouigo budget TGV). Book early for lowest fares.",
            "operating_hours": "Departures from 06:00 to 22:00; varies by route",
            "tips": "Book on SNCF Connect app or Trainline for the best prices — fares increase closer to departure. Ouigo is the budget TGV brand with tickets from €10 but departs from suburban stations. Validate paper tickets before boarding.",
            "booking_url": "https://www.sncf-connect.com/en-en/",
            "tourist_pass": "Eurail France Pass: 3 days from €194",
        },
        {
            "name": "Paris City Buses",
            "type": "bus",
            "scope": "intra_city",
            "description": "Extensive bus network covering areas poorly served by the Métro, with good scenic routes.",
            "coverage": "All of Paris and suburbs. Bus 69 is a popular scenic route (Eiffel Tower to Père Lachaise).",
            "price_info": "Same t+ ticket as Métro: €2.15",
            "operating_hours": "06:30-00:30; Noctilien night buses 00:30-05:30",
            "tips": "Bus 69 passes the Eiffel Tower, Musée d'Orsay, Louvre, and Bastille — a budget sightseeing ride. Noctilien night buses are useful after the Métro closes. Tap your Navigo card on the reader when boarding.",
            "booking_url": "https://www.ratp.fr/en",
            "tourist_pass": None,
        },
        {
            "name": "Vélib' (Bike Share)",
            "type": "bike",
            "scope": "intra_city",
            "description": "Paris public bike-sharing system with 20,000 bikes and 1,400 stations. Mechanical and electric bikes available.",
            "coverage": "Central Paris and inner suburbs. Stations every 300m in central areas.",
            "price_info": "Day pass: €5 (first 30 min free each ride); single ride €3. Electric bikes +€1 surcharge.",
            "operating_hours": "24/7 (stations always accessible)",
            "tips": "Download the Vélib' app to find stations and check bike availability. The first 30 minutes are included with a day pass — dock and re-dock for free rides. Paris has extensive bike lanes, especially along the Seine.",
            "booking_url": "https://www.velib-metropole.fr/en",
            "tourist_pass": None,
        },
        {
            "name": "Taxis & Uber",
            "type": "taxi",
            "scope": "intra_city",
            "description": "Licensed Paris taxis (white roof light) and Uber/Bolt are both widely available.",
            "coverage": "All of Paris and Île-de-France region",
            "price_info": "Base fare €2.60 + €1.12/km (day). CDG to central Paris: €55 flat rate (Right Bank) / €62 (Left Bank). Uber typically 10-20% cheaper.",
            "operating_hours": "24/7",
            "tips": "Use the official Taxi G7 app or Uber. Paris taxi fares to/from airports are fixed by law — never negotiate. The roof light is green when available, orange when occupied.",
            "booking_url": "https://www.g7.fr/en/",
            "tourist_pass": None,
        },
    ],
    "india": [
        {
            "name": "Delhi Metro / City Metro Systems",
            "type": "metro",
            "scope": "intra_city",
            "description": "Modern, air-conditioned metro systems in Delhi, Mumbai, Bangalore, Kolkata, Chennai, Hyderabad, and other major cities.",
            "coverage": "Delhi Metro: 12 lines, 250+ stations. Mumbai Metro expanding rapidly. Bangalore Namma Metro: 2 lines.",
            "price_info": "₹10-60 per ride ($0.12-0.72). Delhi Airport Express: ₹60 ($0.72).",
            "operating_hours": "06:00-23:00 daily (Delhi); varies by city",
            "tips": "Get a smart card (Delhi: Tourist Card ₹250 for 3 days unlimited travel). Ladies-only coaches at the front of each train. Security screening at every station entrance — arrive a few minutes early.",
            "booking_url": "https://www.delhimetrorail.com/",
            "tourist_pass": "Delhi Tourist Card: 1-day ₹200 / 3-day ₹500 unlimited travel",
        },
        {
            "name": "Auto-Rickshaws",
            "type": "tourist_transport",
            "scope": "intra_city",
            "description": "Iconic three-wheeled vehicles found in every Indian city. The quintessential local transport for short to medium distances.",
            "coverage": "All Indian cities and towns",
            "price_info": "₹30-200 ($0.36-2.40) per ride. Metered in Mumbai; negotiated elsewhere.",
            "operating_hours": "05:00-23:00 typically; some run 24/7",
            "tips": "In Delhi, use Uber/Ola auto for fair metered pricing. In Mumbai, autos use meters — insist on it. In other cities, agree on the fare BEFORE getting in. Night charges (1.5x) apply after 23:00 in metered cities.",
            "booking_url": "https://www.olacabs.com/",
            "tourist_pass": None,
        },
        {
            "name": "Ola & Uber India",
            "type": "rideshare",
            "scope": "intra_city",
            "description": "Both apps are widely available across all major Indian cities. Offer cars, autos, and bike rides with upfront pricing.",
            "coverage": "All major cities: Delhi, Mumbai, Bangalore, Hyderabad, Chennai, Kolkata, Jaipur, Goa, and 100+ cities",
            "price_info": "Mini: ₹100-300 ($1.20-3.60) for short trips. Prime: ₹200-500 ($2.40-6.00). Auto: ₹50-150 ($0.60-1.80).",
            "operating_hours": "24/7",
            "tips": "Ola often has better availability in smaller cities. Always check the OTP feature for safety. Surge pricing during rain, rush hour, and festivals can be 2-3x normal.",
            "booking_url": "https://www.olacabs.com/",
            "tourist_pass": None,
        },
        {
            "name": "Indian Railways",
            "type": "train",
            "scope": "inter_city",
            "description": "One of the world's largest rail networks. Connects every corner of India. Classes range from budget sleeper to luxury AC first class.",
            "coverage": "Pan-India: Delhi-Mumbai (16h), Delhi-Jaipur (4.5h), Mumbai-Goa (8h Tejas), Delhi-Agra (2h Gatimaan Express)",
            "price_info": "Sleeper: ₹300-700 ($3.60-8.40). AC 3-Tier: ₹700-1,500 ($8.40-18). AC 1st: ₹2,000-5,000 ($24-60).",
            "operating_hours": "Trains run 24/7; booking opens 120 days in advance",
            "tips": "Book via the official IRCTC website or app — not third-party agents at stations. Tatkal booking opens at 10:00 AM (AC) and 11:00 AM (Sleeper) for next-day travel. Bring your own padlock for sleeper compartments. Vande Bharat Express trains are the newest and fastest.",
            "booking_url": "https://www.irctc.co.in/",
            "tourist_pass": "Indrail Pass: available for tourists, multiple day options",
        },
        {
            "name": "Domestic Flights",
            "type": "domestic_flight",
            "scope": "inter_city",
            "description": "India's competitive airline market offers very cheap domestic flights. IndiGo, SpiceJet, Air India, Akasa Air.",
            "coverage": "All major and many tier-2 cities. Delhi-Mumbai (2h), Delhi-Goa (2.5h), Mumbai-Bangalore (1.5h)",
            "price_info": "₹2,000-8,000 ($24-96) one-way for most routes; book 2-4 weeks ahead for best prices",
            "operating_hours": "Flights from 05:00 to 23:00 daily",
            "tips": "IndiGo has the most routes and frequency. Book on airline websites directly for the best prices. Carry-on limits are strictly enforced (7kg). Web check-in is mandatory on most airlines.",
            "booking_url": "https://www.goindigo.in/",
            "tourist_pass": None,
        },
        {
            "name": "Local Buses",
            "type": "bus",
            "scope": "intra_city",
            "description": "Extremely cheap city buses run by state transport corporations. Can be crowded but cover routes not served by metro.",
            "coverage": "All cities and towns. DTC (Delhi), BEST (Mumbai), BMTC (Bangalore).",
            "price_info": "₹5-30 ($0.06-0.36) per ride",
            "operating_hours": "05:00-23:00 daily",
            "tips": "AC buses (marked in blue/green) are more comfortable and cost ₹15-50. Google Maps shows bus routes in major cities. Keep small change ready as conductors may not have change for large notes.",
            "booking_url": None,
            "tourist_pass": None,
        },
    ],
    "uk": [
        {
            "name": "London Underground (Tube)",
            "type": "metro",
            "scope": "intra_city",
            "description": "The world's oldest underground railway with 11 lines serving 272 stations across Greater London.",
            "coverage": "All central London zones 1-2 and extending to zones 6-9. Heathrow Airport on Piccadilly line.",
            "price_info": "Zone 1 single: £2.80 Oyster/contactless (£6.70 cash). Heathrow to Zone 1: £5.50 Oyster.",
            "operating_hours": "05:00-00:30 (Night Tube on select lines Fri-Sat: 24h)",
            "tips": "Use contactless bank card or Oyster — NEVER buy paper singles (2-3x the price). Daily cap: £8.10 (zones 1-2). Stand on the right on escalators. The Piccadilly line to Heathrow is far cheaper than the Heathrow Express.",
            "booking_url": "https://tfl.gov.uk/",
            "tourist_pass": "Visitor Oyster Card: preloaded from £10; 1-Day Travelcard from £15.20",
        },
        {
            "name": "London Buses (Double-Decker)",
            "type": "bus",
            "scope": "intra_city",
            "description": "Iconic red double-decker buses covering every corner of London. Cashless — Oyster or contactless only.",
            "coverage": "Entire Greater London; over 700 routes",
            "price_info": "Flat fare: £1.75 per journey (free transfer within 1 hour). Daily cap: £5.25.",
            "operating_hours": "24/7 (night buses replace Tube routes after midnight)",
            "tips": "Route 11 and 15 pass many landmarks — cheap sightseeing alternative. Tap in when boarding (no need to tap out). The Hopper fare gives unlimited bus transfers within one hour for £1.75.",
            "booking_url": "https://tfl.gov.uk/modes/buses/",
            "tourist_pass": None,
        },
        {
            "name": "National Rail & Trainline",
            "type": "train",
            "scope": "inter_city",
            "description": "Extensive rail network connecting London to all major UK cities. Multiple operators, one ticketing system.",
            "coverage": "London-Edinburgh (4.5h), London-Manchester (2h), London-Bath (1.5h), London-Oxford (1h), London-Cambridge (50min)",
            "price_info": "London-Edinburgh: from £30 (advance). London-Bath: from £15. Prices double for on-the-day tickets.",
            "operating_hours": "05:00-00:00 approximately; varies by route",
            "tips": "Book on Trainline app for cheapest advance fares — they sell out fast. Railcard (£30/year) gives 1/3 off all fares. Always book an advance single rather than a return — two singles are often cheaper.",
            "booking_url": "https://www.thetrainline.com/",
            "tourist_pass": "BritRail Pass: 3 consecutive days from £130 (tourists only, buy before arriving)",
        },
        {
            "name": "Black Cabs & Uber",
            "type": "taxi",
            "scope": "intra_city",
            "description": "Licensed black cabs are metered and can be hailed on the street. Uber and Bolt also widely available.",
            "coverage": "All of London and major UK cities",
            "price_info": "Black cab minimum fare: £3.80; typical ride £10-25. Uber typically 20-30% cheaper than black cabs.",
            "operating_hours": "24/7",
            "tips": "Black cabs are the only taxis you can legally hail on the street in London. All drivers pass 'The Knowledge' test and know every street. Uber is cheaper but can surge during events and rain. Bolt is often cheapest.",
            "booking_url": "https://www.uber.com/gb/en/",
            "tourist_pass": None,
        },
        {
            "name": "Santander Cycles (Boris Bikes)",
            "type": "bike",
            "scope": "intra_city",
            "description": "London's public bike-share scheme with 12,000 bikes at 800+ docking stations across central London.",
            "coverage": "Central London zones 1-2, extending to Olympic Park and Canary Wharf",
            "price_info": "£1.65 per ride (up to 30 min); day access £1.65 + ride fees. E-bike: £3.30 per ride.",
            "operating_hours": "24/7",
            "tips": "Download the Santander Cycles app to find available bikes. Dock and re-dock within 30 minutes to avoid extra charges. London now has extensive cycle lanes, especially along Embankment and through Hyde Park.",
            "booking_url": "https://tfl.gov.uk/modes/cycling/santander-cycles",
            "tourist_pass": None,
        },
        {
            "name": "Eurostar",
            "type": "train",
            "scope": "inter_city",
            "description": "High-speed train from London St Pancras to Paris (2h15m), Brussels (2h), and Amsterdam (3h45m) via the Channel Tunnel.",
            "coverage": "London to Paris, Brussels, Amsterdam, Lille, Rotterdam",
            "price_info": "London-Paris from £39; London-Brussels from £35; London-Amsterdam from £40. Book 3-6 months ahead for best fares.",
            "operating_hours": "First train ~06:00, last ~21:00; varies by route",
            "tips": "Check in 30 minutes before departure (it's like an airport with passport control). Book on eurostar.com for the cheapest fares. Seat selection is free at booking — choose a window seat for views of the Kent/French countryside.",
            "booking_url": "https://www.eurostar.com/",
            "tourist_pass": None,
        },
    ],
    "uae": [
        {
            "name": "Dubai Metro",
            "type": "metro",
            "scope": "intra_city",
            "description": "Fully automated, driverless metro with Red and Green lines. Modern, air-conditioned, and connects major landmarks.",
            "coverage": "Red line: Jebel Ali to Rashidiya (Dubai Marina, Mall of the Emirates, Burj Khalifa/Dubai Mall, Airport). Green line: Creek to Etisalat.",
            "price_info": "AED 3-8.50 ($0.80-2.30) per ride with Nol card; day pass AED 22 ($6)",
            "operating_hours": "Sat-Wed 05:00-00:00, Thu 05:00-01:00, Fri 10:00-01:00",
            "tips": "Get a Nol Silver card (AED 25 including AED 19 credit) at any station. Gold Class carriages are at the front — worth it for the panoramic view. Women and children only cabin available. Eating, drinking, and chewing gum are prohibited and fined.",
            "booking_url": "https://www.rta.ae/wps/portal/rta/ae/public-transport/dubai-metro",
            "tourist_pass": "Nol Day Pass: AED 22 ($6) unlimited travel on metro, bus, tram",
        },
        {
            "name": "Dubai Tram",
            "type": "tram",
            "scope": "intra_city",
            "description": "Modern tramway connecting Dubai Marina, JBR, and Palm Jumeirah monorail.",
            "coverage": "Dubai Marina, JBR, Al Sufouh, connects to metro at DMCC and Sobha Realty stations, and to Palm Jumeirah monorail",
            "price_info": "AED 3-5 ($0.80-1.35) per ride with Nol card",
            "operating_hours": "06:00-01:00 Sat-Thu, 09:00-01:00 Fri",
            "tips": "Same Nol card as Metro. The tram connects to the Palm Jumeirah Monorail at Palm Jumeirah station — seamless transfer to Atlantis area.",
            "booking_url": "https://www.rta.ae/",
            "tourist_pass": None,
        },
        {
            "name": "Dubai Taxi (RTA)",
            "type": "taxi",
            "scope": "intra_city",
            "description": "Government-regulated cream-coloured taxis with meters. Very common and affordable by Gulf standards.",
            "coverage": "All of Dubai; airport taxi rank available 24/7",
            "price_info": "Base fare AED 12 ($3.25) daytime, AED 13.50 nighttime. Airport surcharge AED 25. Typical ride AED 25-60 ($7-16).",
            "operating_hours": "24/7",
            "tips": "Use the Careem or Uber apps for upfront pricing. Pink-roofed taxis are driven by women (for women passengers). All taxis take card, but carry cash for smaller fares. Dubai to Abu Dhabi by taxi: ~AED 250 ($68).",
            "booking_url": "https://www.careem.com/",
            "tourist_pass": None,
        },
        {
            "name": "Abra (Traditional Water Taxi)",
            "type": "water_transport",
            "scope": "intra_city",
            "description": "Traditional wooden boats crossing Dubai Creek between Deira and Bur Dubai. A charming and cheap experience.",
            "coverage": "Dubai Creek: Deira Old Souk to Bur Dubai Textile Souk",
            "price_info": "AED 1 ($0.27) per crossing",
            "operating_hours": "05:00-00:00 daily",
            "tips": "One of the cheapest and most authentic Dubai experiences. The crossing takes 5 minutes. Combine with visits to the Gold Souk (Deira side) and Textile Souk (Bur Dubai side).",
            "booking_url": None,
            "tourist_pass": None,
        },
        {
            "name": "Inter-City Buses to Abu Dhabi",
            "type": "long_distance_bus",
            "scope": "inter_city",
            "description": "Comfortable air-conditioned buses between Dubai and Abu Dhabi operated by RTA. Frequent departures.",
            "coverage": "Dubai (Al Ghubaiba, Ibn Battuta) to Abu Dhabi Central Bus Station",
            "price_info": "AED 25 ($6.80) one-way; journey time approximately 2 hours",
            "operating_hours": "24/7; buses every 15-30 minutes",
            "tips": "Pay with Nol card. Departs from Ibn Battuta Metro station (convenient connection). Much cheaper than taxi and comfortable with free Wi-Fi on newer buses.",
            "booking_url": "https://www.rta.ae/",
            "tourist_pass": None,
        },
    ],
    "usa": [
        {
            "name": "New York City Subway (MTA)",
            "type": "metro",
            "scope": "intra_city",
            "description": "24/7 subway system with 472 stations — the backbone of NYC transport. Covers Manhattan, Brooklyn, Queens, and The Bronx.",
            "coverage": "All of Manhattan, most of Brooklyn and Queens, parts of The Bronx. JFK via AirTrain connection.",
            "price_info": "$2.90 per ride (OMNY contactless or MetroCard); weekly unlimited $34",
            "operating_hours": "24/7 (service reduced 01:00-05:00)",
            "tips": "Use OMNY (tap your contactless bank card) — auto-caps at $34/week. Express trains skip stops and are faster for long distances. Avoid empty cars (there's usually a reason). Google Maps gives real-time subway directions.",
            "booking_url": "https://new.mta.info/",
            "tourist_pass": "7-Day Unlimited MetroCard: $34 (subway + local bus)",
        },
        {
            "name": "Chicago L Train (CTA)",
            "type": "metro",
            "scope": "intra_city",
            "description": "Elevated and subway train system serving Chicago with 8 colour-coded lines. Connects to O'Hare and Midway airports.",
            "coverage": "Loop (downtown), North Side, South Side, O'Hare Airport (Blue Line), Midway Airport (Orange Line)",
            "price_info": "$2.50 per ride with Ventra card; O'Hare Blue Line: $5",
            "operating_hours": "24/7 on Blue and Red lines; others ~04:00-01:00",
            "tips": "O'Hare to downtown on the Blue Line is the cheapest airport transfer in the US ($5, 45 min). Get a Ventra card or use contactless pay. The Loop is where all lines converge — great for sightseeing.",
            "booking_url": "https://www.transitchicago.com/",
            "tourist_pass": "CTA 1-Day Pass: $5; 3-Day: $15; 7-Day: $20",
        },
        {
            "name": "Uber & Lyft",
            "type": "rideshare",
            "scope": "intra_city",
            "description": "Both rideshare apps operate in all major US cities. Offer standard, XL, shared, and luxury options.",
            "coverage": "All major US cities and suburbs",
            "price_info": "Typical ride: $8-25 in most cities. Airport rides: $20-60 depending on city and distance.",
            "operating_hours": "24/7",
            "tips": "Lyft is often slightly cheaper than Uber. Check both apps before booking. Shared rides (UberX Share / Lyft Shared) can save 30-50%. Surge pricing common during rush hour, events, and rain.",
            "booking_url": "https://www.uber.com/",
            "tourist_pass": None,
        },
        {
            "name": "Amtrak (National Rail)",
            "type": "train",
            "scope": "inter_city",
            "description": "National passenger rail connecting major cities. Acela is the high-speed service in the Northeast Corridor.",
            "coverage": "Northeast Corridor (Boston-NYC-DC), Chicago hub, Coast Starlight (LA-Seattle), California Zephyr (Chicago-SF)",
            "price_info": "NYC-DC: from $30 (coach), $90 (Acela). NYC-Boston: from $29. Book 2-4 weeks ahead.",
            "operating_hours": "Varies by route; NE Corridor: 05:00-22:00",
            "tips": "Acela business class includes Wi-Fi, power outlets, and legroom — worth the upgrade for the Northeast Corridor. Book on Amtrak app for best fares. USA Rail Pass: 10 rides in 30 days for $499.",
            "booking_url": "https://www.amtrak.com/",
            "tourist_pass": "USA Rail Pass: 10 segments in 30 days for $499",
        },
        {
            "name": "Greyhound & FlixBus",
            "type": "long_distance_bus",
            "scope": "inter_city",
            "description": "Budget inter-city buses connecting hundreds of US cities. FlixBus is newer with modern coaches.",
            "coverage": "Nationwide. Popular: NYC-DC (4h), NYC-Boston (4h), LA-SF (6h), LA-Las Vegas (5h)",
            "price_info": "NYC-DC: from $15; NYC-Boston: from $12; LA-Las Vegas: from $20. Book early for lowest fares.",
            "operating_hours": "Departures throughout the day; overnight options available",
            "tips": "FlixBus is generally newer and more comfortable than Greyhound. Both offer Wi-Fi and power outlets. Book online for cheaper fares than walk-up. Megabus is another budget option on East Coast routes.",
            "booking_url": "https://www.flixbus.com/",
            "tourist_pass": None,
        },
        {
            "name": "Domestic Flights",
            "type": "domestic_flight",
            "scope": "inter_city",
            "description": "Extensive domestic flight network. Budget carriers Southwest, Spirit, Frontier offer cheap fares.",
            "coverage": "All major and regional airports. NYC-LA (5.5h), NYC-Miami (3h), NYC-Chicago (2.5h), SF-LA (1.5h)",
            "price_info": "Budget: $50-150 one-way (book 3-6 weeks ahead). Full-service: $100-300. Southwest includes 2 free checked bags.",
            "operating_hours": "Flights from 05:00 to 23:00; varies by airport",
            "tips": "Southwest Airlines includes 2 free checked bags — rare in the US. Use Google Flights to compare prices across all airlines. TSA PreCheck ($78 for 5 years) saves huge time at security. Arrive 2 hours before domestic flights.",
            "booking_url": "https://www.google.com/travel/flights",
            "tourist_pass": None,
        },
    ],
    "singapore": [
        {
            "name": "MRT (Mass Rapid Transit)",
            "type": "metro",
            "scope": "intra_city",
            "description": "Clean, efficient, and extensive metro system connecting the entire island. 6 lines with 130+ stations.",
            "coverage": "Changi Airport (East-West line), Marina Bay, Orchard Road, Chinatown, Little India, Sentosa (via HarbourFront)",
            "price_info": "SGD 1-3 ($0.75-2.25) per ride with EZ-Link card; Singapore Tourist Pass SGD 22/day",
            "operating_hours": "05:30-00:00 daily",
            "tips": "Get an EZ-Link or SimplyGo card at any MRT station. The Singapore Tourist Pass (SGD 22/day) gives unlimited travel on MRT and buses. No eating, drinking, or durian fruit on trains — fines are SGD 500.",
            "booking_url": "https://www.smrt.com.sg/",
            "tourist_pass": "Singapore Tourist Pass: 1-day SGD 22 / 2-day SGD 29 / 3-day SGD 34 (unlimited MRT + bus)",
        },
        {
            "name": "Public Buses (SBS Transit & SMRT)",
            "type": "bus",
            "scope": "intra_city",
            "description": "Comprehensive bus network reaching every corner of Singapore, including areas not served by MRT.",
            "coverage": "Island-wide. Useful for East Coast, Jurong, residential estates, and areas between MRT stations.",
            "price_info": "SGD 1-2.50 ($0.75-1.85) per ride; same EZ-Link card as MRT",
            "operating_hours": "05:30-00:00 daily",
            "tips": "Tap on when boarding AND tap off when alighting (distance-based fare). Air-conditioned and very reliable. Google Maps shows real-time bus arrivals. Bus 36 runs along Orchard Road.",
            "booking_url": "https://www.sbstransit.com.sg/",
            "tourist_pass": None,
        },
        {
            "name": "Grab Singapore",
            "type": "rideshare",
            "scope": "intra_city",
            "description": "The dominant rideshare app in Singapore. Offers JustGrab, GrabCar, and GrabShare options.",
            "coverage": "Entire island of Singapore",
            "price_info": "Typical ride: SGD 8-20 ($6-15). Airport to city: SGD 20-35 ($15-26).",
            "operating_hours": "24/7",
            "tips": "GrabShare saves money if you don't mind sharing. Midnight surcharge (00:00-06:00) adds 50%. Singapore is small enough that most rides are under SGD 20.",
            "booking_url": "https://www.grab.com/sg/",
            "tourist_pass": None,
        },
        {
            "name": "Taxis (ComfortDelGro, SMRT)",
            "type": "taxi",
            "scope": "intra_city",
            "description": "Metered taxis are plentiful, safe, and regulated. Multiple surcharges apply at peak times and locations.",
            "coverage": "All of Singapore",
            "price_info": "Base fare SGD 4-4.80 ($3-3.60); typical ride SGD 10-25 ($7.50-18.75). Peak surcharges: 25-50%.",
            "operating_hours": "24/7",
            "tips": "Use the ComfortDelGro app to book. Peak-hour (06:00-09:30, 18:00-00:00), CBD, and airport surcharges add up. Credit card payment adds 10% — carry cash for shorter rides.",
            "booking_url": "https://www.cdgtaxi.com.sg/",
            "tourist_pass": None,
        },
        {
            "name": "Sentosa Express & Cable Car",
            "type": "tourist_transport",
            "scope": "intra_city",
            "description": "Monorail and cable car connecting mainland Singapore to Sentosa Island (Universal Studios, beaches, S.E.A. Aquarium).",
            "coverage": "HarbourFront to Sentosa Island (Beach Station, Imbiah, Waterfront)",
            "price_info": "Sentosa Express: SGD 4 ($3). Cable car: SGD 35 ($26) round trip with Sentosa views.",
            "operating_hours": "Sentosa Express: 07:00-00:00. Cable car: 08:45-22:00.",
            "tips": "Walking across the Sentosa Boardwalk is free and takes 10 minutes. The cable car offers stunning views but is pricey — worth it once for the experience. Sentosa admission fee of SGD 4 applies regardless of transport.",
            "booking_url": "https://www.sentosa.com.sg/",
            "tourist_pass": None,
        },
    ],
    "australia": [
        {
            "name": "Sydney Trains & Opal Card",
            "type": "train",
            "scope": "intra_city",
            "description": "Sydney's suburban rail network connecting the CBD to beaches, suburbs, and Blue Mountains. 8 lines.",
            "coverage": "Central to Bondi Junction, Circular Quay, airport, Parramatta, Blue Mountains (Katoomba). Connects to light rail and ferries.",
            "price_info": "AUD 3.20-7.36 ($2.10-4.85) per ride with Opal. Airport stations add AUD 16.50 surcharge.",
            "operating_hours": "04:00-01:00 daily; limited night services Fri-Sat",
            "tips": "Use Opal card or contactless bank card — auto-caps at AUD 50/week. Sunday cap is AUD 8.05 for unlimited travel. The airport station surcharge is steep — consider taking the bus (route 400) to Mascot station to avoid it.",
            "booking_url": "https://transportnsw.info/",
            "tourist_pass": "Opal card daily cap AUD 17.80; weekly cap AUD 50",
        },
        {
            "name": "Melbourne Trams",
            "type": "tram",
            "scope": "intra_city",
            "description": "The world's largest tram network. Free tram zone in the CBD. 24 routes covering inner Melbourne.",
            "coverage": "CBD (free zone), St Kilda, Fitzroy, Brunswick, South Melbourne, Docklands. Route 35 (City Circle) is a free heritage tram.",
            "price_info": "Free in CBD Free Tram Zone. Outside: AUD 5.30 ($3.50) 2-hour fare with Myki card.",
            "operating_hours": "05:00-00:00 (01:00 Fri-Sat with Night Network)",
            "tips": "The Free Tram Zone covers the entire CBD — no Myki needed within the zone. Route 35 City Circle is a free heritage tram loop past major landmarks. Get a Myki card at 7-Eleven or train stations for travel outside the free zone.",
            "booking_url": "https://www.ptv.vic.gov.au/",
            "tourist_pass": "Myki Explorer: AUD 16 (includes 1-day travel + discounts at attractions)",
        },
        {
            "name": "Sydney Ferries",
            "type": "ferry",
            "scope": "intra_city",
            "description": "Ferry services across Sydney Harbour and Parramatta River. The most scenic commute in Australia.",
            "coverage": "Circular Quay to Manly (30 min), Taronga Zoo, Watsons Bay, Parramatta, Barangaroo, Cockatoo Island",
            "price_info": "AUD 6.43-9.67 ($4.25-6.40) per ride with Opal. Manly Ferry is the most popular.",
            "operating_hours": "06:00-00:00 daily; Manly ferry every 30 minutes",
            "tips": "The Circular Quay to Manly ferry is a must-do — cheaper than a harbour cruise with the same views. Sit on the left side for Opera House and Harbour Bridge views on the outbound trip. Same Opal card as trains and buses.",
            "booking_url": "https://transportnsw.info/",
            "tourist_pass": None,
        },
        {
            "name": "Uber & DiDi Australia",
            "type": "rideshare",
            "scope": "intra_city",
            "description": "Uber and DiDi are both widely available across all major Australian cities.",
            "coverage": "Sydney, Melbourne, Brisbane, Perth, Adelaide, Gold Coast, Cairns",
            "price_info": "Typical ride: AUD 15-40 ($10-26). Airport rides: AUD 40-80 ($26-53).",
            "operating_hours": "24/7",
            "tips": "DiDi is often cheaper than Uber in Australia. Compare both apps. Rideshare pickup at airports has designated areas — follow the signs. Surge pricing common on Friday/Saturday nights.",
            "booking_url": "https://www.uber.com/au/en/",
            "tourist_pass": None,
        },
        {
            "name": "Greyhound Australia",
            "type": "long_distance_bus",
            "scope": "inter_city",
            "description": "Australia's only nationwide coach network. Useful for budget travel between cities and along the coast.",
            "coverage": "East Coast: Sydney-Melbourne (12h), Sydney-Brisbane (16h), Brisbane-Cairns (29h). Also Adelaide-Melbourne (10h).",
            "price_info": "Sydney-Melbourne: from AUD 55 ($36). Sydney-Byron Bay: from AUD 65 ($43). Hop-on hop-off passes available.",
            "operating_hours": "Departures throughout the day; overnight options on long routes",
            "tips": "The Whimit Pass (AUD 499 for 90 days unlimited travel) is excellent for backpackers. Book online for cheapest fares. Buses have Wi-Fi, USB charging, and reclining seats. Long routes include meal stops.",
            "booking_url": "https://www.greyhound.com.au/",
            "tourist_pass": "Whimit Pass: AUD 499 for 90 days unlimited travel",
        },
        {
            "name": "Domestic Flights (Qantas, Jetstar, Virgin)",
            "type": "domestic_flight",
            "scope": "inter_city",
            "description": "Essential for covering Australia's vast distances. Sydney to Perth is 4.5 hours by air.",
            "coverage": "All capital cities plus regional towns. Sydney-Melbourne (1.5h), Sydney-Perth (4.5h), Melbourne-Brisbane (2.5h), Sydney-Cairns (3h)",
            "price_info": "Sydney-Melbourne: from AUD 69 ($45) on Jetstar. Sydney-Perth: from AUD 179 ($118). Book 4-8 weeks ahead.",
            "operating_hours": "Flights from 06:00 to 22:00 daily",
            "tips": "Jetstar and Bonza are budget carriers — carry-on only fares are cheapest. Qantas and Virgin Australia include more in the fare. Use Google Flights for price comparison. Domestic flights are essential — driving Sydney to Perth takes 40+ hours.",
            "booking_url": "https://www.jetstar.com/au/en/",
            "tourist_pass": None,
        },
    ],
    "italy": [
        {
            "name": "Rome Metro (Metropolitana)",
            "type": "metro",
            "scope": "intra_city",
            "description": "Rome's metro has 3 lines (A, B, C). Limited compared to other European capitals but covers key tourist areas.",
            "coverage": "Line A: Vatican (Ottaviano), Spanish Steps (Spagna), Termini. Line B: Colosseum, Termini, EUR. Line C: eastern suburbs.",
            "price_info": "Single ticket (BIT): €1.50 ($1.60); valid 100 minutes including 1 metro ride + unlimited buses",
            "operating_hours": "05:30-23:30 (01:30 Fri-Sat)",
            "tips": "Line A connects the Vatican and Spanish Steps. Line B stops right at the Colosseum (Colosseo station). Buy tickets at tabacchi shops or machines — not on the bus. Validate your ticket or risk a €55 fine.",
            "booking_url": "https://www.atac.roma.it/",
            "tourist_pass": "Roma 48h: €12.50 / 72h: €18 / CIS 7-day: €24 (metro + bus)",
        },
        {
            "name": "Trenitalia & Italo (High-Speed)",
            "type": "train",
            "scope": "inter_city",
            "description": "Frecciarossa (300 km/h) and Italo trains connect Italy's major cities at high speed. Rome to Florence in 1.5h.",
            "coverage": "Rome-Florence (1.5h), Rome-Milan (3h), Rome-Naples (1h10m), Rome-Venice (3.5h), Milan-Venice (2.5h)",
            "price_info": "Rome-Florence: from €19.90. Rome-Naples: from €9.90. Rome-Milan: from €29.90. Book early for Super Economy fares.",
            "operating_hours": "Departures from 06:00 to 22:00; every 15-30 min on busy routes",
            "tips": "Italo is often cheaper than Trenitalia for the same route — compare both. Book on the Trenitalia or Italo app 2-4 weeks ahead for the cheapest fares. Validate regional train tickets at the yellow machines before boarding.",
            "booking_url": "https://www.trenitalia.com/en.html",
            "tourist_pass": "Eurail Italy Pass: 3 days from €134",
        },
        {
            "name": "Vaporetto (Venice Water Bus)",
            "type": "water_transport",
            "scope": "intra_city",
            "description": "Venice's public water buses — the only 'public transport' in a city with no roads. ACTV operates all routes.",
            "coverage": "Grand Canal, Murano, Burano, Lido, Torcello, and all Venice districts",
            "price_info": "Single ride: €9.50 ($10.20) — very expensive. Tourist pass essential.",
            "operating_hours": "05:00-23:30 (reduced night service)",
            "tips": "NEVER buy single tickets at €9.50 — get a tourist pass instead. Line 1 goes slowly down the Grand Canal (best sightseeing route). Line 2 is the express. Traghetto gondola ferries cross the Grand Canal for €2 at several points.",
            "booking_url": "https://actv.avmspa.it/en",
            "tourist_pass": "ACTV Tourist Pass: 1-day €25 / 2-day €35 / 3-day €45 / 7-day €65 (unlimited vaporetto)",
        },
        {
            "name": "Florence City Buses (ATAF)",
            "type": "bus",
            "scope": "intra_city",
            "description": "Compact Florence is walkable, but buses are useful for reaching Piazzale Michelangelo and Fiesole.",
            "coverage": "Florence city centre, Piazzale Michelangelo (bus 12/13), Fiesole (bus 7), Outlet Mall (bus)",
            "price_info": "Single ticket: €1.50 ($1.60) valid 90 minutes; 24h pass: €5",
            "operating_hours": "05:30-00:30 daily",
            "tips": "Florence's historic centre is small — walking is usually faster than buses. Bus 12 to Piazzale Michelangelo gives the best sunset viewpoint in Florence. Buy tickets at tabacchi shops before boarding.",
            "booking_url": "https://www.ataf.net/",
            "tourist_pass": None,
        },
        {
            "name": "Taxis & FreeNow",
            "type": "taxi",
            "scope": "intra_city",
            "description": "Licensed white taxis available at ranks and by phone/app. FreeNow (formerly MyTaxi) app works in major Italian cities.",
            "coverage": "Rome, Milan, Florence, Naples, Venice (water taxis)",
            "price_info": "Rome base fare: €3-6.50 depending on day/time. Typical ride: €10-20. Fixed airport fares: Rome Fiumicino to centre €50.",
            "operating_hours": "24/7; surcharges apply at night and on Sundays",
            "tips": "Fixed fares apply from Fiumicino airport to central Rome (€50) and Naples airport to centre (€19-23). Always use official taxis from designated ranks — unlicensed drivers overcharge. Venice water taxis are extremely expensive (€100+).",
            "booking_url": "https://www.freenow.com/",
            "tourist_pass": None,
        },
    ],
    "spain": [
        {
            "name": "Madrid Metro",
            "type": "metro",
            "scope": "intra_city",
            "description": "One of Europe's largest metro systems with 13 lines and 302 stations. Clean, modern, and affordable.",
            "coverage": "All of central Madrid, airport (lines 8), Nuevos Ministerios, Sol, Gran Vía, Atocha, Chamartín",
            "price_info": "Single ride: €1.50-2.00 ($1.60-2.15); 10-trip ticket: €12.20. Airport supplement: €3.",
            "operating_hours": "06:00-01:30 daily",
            "tips": "Buy a Multi card and load 10-trip tickets for the best value. Airport supplement applies on Line 8. Sol and Gran Vía stations are the central hubs. Free Wi-Fi at many stations.",
            "booking_url": "https://www.metromadrid.es/en",
            "tourist_pass": "Madrid Tourist Travel Pass: Zone A 1-day €8.40 / 3-day €18.40 / 5-day €26.80 / 7-day €35.40",
        },
        {
            "name": "Barcelona Metro (TMB)",
            "type": "metro",
            "scope": "intra_city",
            "description": "Efficient metro with 12 lines covering all of Barcelona. Connects airport, beaches, Sagrada Família, and Gothic Quarter.",
            "coverage": "L9 Sud to airport, L3 (Sagrada Família, Diagonal), L4 (Barceloneta beach), L1 (Arc de Triomf, Fira)",
            "price_info": "Single ride: €2.40 ($2.60); T-Casual 10-trip: €11.35; Hola BCN tourist pass from €16.40/day",
            "operating_hours": "Mon-Thu 05:00-00:00, Fri 05:00-02:00, Sat 24h, Sun 05:00-00:00",
            "tips": "T-Casual (10 trips for €11.35) is the best value for regular travel. Hola BCN pass includes airport metro. Pickpockets are common on L3 and L1 — keep valuables secure. The airport metro (L9 Sud) costs €5.15 without a tourist pass.",
            "booking_url": "https://www.tmb.cat/en/",
            "tourist_pass": "Hola BCN: 2-day €16.40 / 3-day €23.80 / 4-day €31 / 5-day €38.20 (unlimited metro, bus, tram, airport metro)",
        },
        {
            "name": "AVE & Renfe (High-Speed Rail)",
            "type": "train",
            "scope": "inter_city",
            "description": "Spain's AVE high-speed trains reach 310 km/h. Madrid to Barcelona in 2.5h, Madrid to Seville in 2.5h.",
            "coverage": "Madrid-Barcelona (2.5h), Madrid-Seville (2.5h), Madrid-Valencia (1.5h), Madrid-Málaga (2.5h), Barcelona-Valencia (3h)",
            "price_info": "Madrid-Barcelona: from €18 (Avlo budget). Madrid-Seville: from €22. Book 2-3 months ahead for Promo fares.",
            "operating_hours": "Departures from 06:00 to 22:00 on major routes",
            "tips": "Avlo is Renfe's budget high-speed brand with tickets from €7 — book early as they sell out fast. The Renfe app is essential for booking. Spain's rail network is Madrid-centric — many routes require a connection through Madrid.",
            "booking_url": "https://www.renfe.com/es/en",
            "tourist_pass": "Eurail Spain Pass: 3 days from €194",
        },
        {
            "name": "City Buses (EMT Madrid / TMB Barcelona)",
            "type": "bus",
            "scope": "intra_city",
            "description": "Extensive urban bus networks in both Madrid and Barcelona complementing the metro systems.",
            "coverage": "Both cities: comprehensive routes including areas not served by metro",
            "price_info": "Same ticket as metro in both cities. Madrid: €1.50. Barcelona: €2.40 single / T-Casual.",
            "operating_hours": "06:00-23:30; night buses (Búhos/NitBus) 23:30-06:00",
            "tips": "Night buses (Búhos in Madrid, NitBus in Barcelona) are essential when the metro closes. Madrid's Circular bus line loops the main sights. Same travel cards work on buses and metro.",
            "booking_url": "https://www.emtmadrid.es/",
            "tourist_pass": None,
        },
        {
            "name": "Taxis & Cabify",
            "type": "taxi",
            "scope": "intra_city",
            "description": "White taxis with coloured stripes (varies by city). Cabify is the popular rideshare alternative to Uber in Spain.",
            "coverage": "All major Spanish cities",
            "price_info": "Madrid base fare: €2.50 + €1.10/km. Barcelona: €2.30 + €1.18/km. Airport to centre: €30-40 (fixed fare in Madrid).",
            "operating_hours": "24/7",
            "tips": "Cabify is often cheaper and more reliable than Uber in Spain. Madrid airport has fixed taxi fares to city centre (€33). In Barcelona, green light on taxi roof means available. Tip is not expected but rounding up is appreciated.",
            "booking_url": "https://cabify.com/en",
            "tourist_pass": None,
        },
        {
            "name": "Electric Scooters (Tier, Lime, Bolt)",
            "type": "scooter",
            "scope": "intra_city",
            "description": "E-scooter rentals available across Madrid and Barcelona via multiple apps. Quick way to cover medium distances.",
            "coverage": "City centres of Madrid, Barcelona, Valencia, Seville, Málaga",
            "price_info": "Unlock: €0.50-1.00 + €0.15-0.25/minute. Typical 15-min ride: €3-5.",
            "operating_hours": "24/7 (some cities restrict night use)",
            "tips": "Helmets recommended but not always required. Ride in bike lanes, not on sidewalks (fines apply). Compare prices across Tier, Lime, and Bolt apps. Be careful on cobblestone streets in old quarters.",
            "booking_url": "https://www.tier.app/",
            "tourist_pass": None,
        },
    ],
    "germany": [
        {
            "name": "Berlin U-Bahn & S-Bahn",
            "type": "metro",
            "scope": "intra_city",
            "description": "Comprehensive urban rail with U-Bahn (underground) and S-Bahn (suburban rail). 10 U-Bahn and 15 S-Bahn lines.",
            "coverage": "All of central Berlin. U-Bahn: Alexanderplatz, Kurfürstendamm, Potsdamer Platz. S-Bahn: ring line, airports.",
            "price_info": "AB zone single: €3.50 ($3.75). Day ticket: €9.50. ABC zone (incl. airport): €4.40 single.",
            "operating_hours": "04:00-01:00 (24h Fri-Sat on most lines)",
            "tips": "Buy the AB zone day ticket (€9.50) unless going to Schönefeld airport (need ABC). No barriers — but plain-clothes inspectors check tickets and fines are €60. The Ring-Bahn (S41/S42) circles the whole city.",
            "booking_url": "https://www.bvg.de/en",
            "tourist_pass": "Berlin WelcomeCard: 48h €25 / 72h €33 / 5-day €43 (AB zones + museum discounts)",
        },
        {
            "name": "Deutschland-Ticket (€49 Ticket)",
            "type": "train",
            "scope": "inter_city",
            "description": "Monthly subscription for unlimited local and regional transport across ALL of Germany. The best deal in European public transport.",
            "coverage": "All local buses, trams, U-Bahn, S-Bahn, and regional trains (RE/RB) nationwide. NOT valid on ICE/IC long-distance trains.",
            "price_info": "€49/month ($53) — covers all local and regional transport across Germany",
            "operating_hours": "24/7 (services vary by route)",
            "tips": "Subscribe via the BVG, MVV, or Deutsche Bahn app. Incredible value if staying more than a few days — ride any regional train between cities for free. Berlin to Dresden by regional train takes 2h and is covered. Cancel monthly.",
            "booking_url": "https://www.bahn.de/angebot/regio/deutschland-ticket",
            "tourist_pass": "Deutschland-Ticket: €49/month for all local/regional transport nationwide",
        },
        {
            "name": "ICE (High-Speed Train)",
            "type": "train",
            "scope": "inter_city",
            "description": "Deutsche Bahn's flagship high-speed trains reaching 300 km/h. Connect all major German cities.",
            "coverage": "Berlin-Munich (4h), Berlin-Hamburg (1.5h), Frankfurt-Munich (3h), Frankfurt-Cologne (1h), Berlin-Frankfurt (4h)",
            "price_info": "Sparpreis (saver) from €17.90. Berlin-Munich from €17.90, Frankfurt-Berlin from €17.90. Book early for best prices.",
            "operating_hours": "Departures from 05:00 to 23:00; every 30-60 min on major routes",
            "tips": "Book Super Sparpreis fares on bahn.de 3-6 months ahead — prices increase dramatically closer to departure. BahnCard 25 (€62/year) gives 25% off all fares. Seat reservations (€4.50) are recommended but not required.",
            "booking_url": "https://www.bahn.de/en",
            "tourist_pass": "Eurail Germany Pass: 3 days from €194; German Rail Pass for tourists from €254",
        },
        {
            "name": "Trams (Straßenbahn)",
            "type": "tram",
            "scope": "intra_city",
            "description": "Tram networks in Berlin (eastern districts), Munich, Frankfurt, Dresden, Leipzig, and most German cities.",
            "coverage": "Berlin: Prenzlauer Berg, Friedrichshain, Mitte (eastern areas). Munich: city centre and suburbs.",
            "price_info": "Same ticket as U-Bahn/S-Bahn in each city (e.g., Berlin AB: €3.50 single)",
            "operating_hours": "04:30-01:00 daily; night trams in Berlin",
            "tips": "Same tickets work on trams, buses, U-Bahn, and S-Bahn within each city. Berlin's tram network primarily covers the eastern half of the city. Munich trams are a scenic way to see the city centre.",
            "booking_url": "https://www.bvg.de/en",
            "tourist_pass": None,
        },
        {
            "name": "FlixBus Germany",
            "type": "long_distance_bus",
            "scope": "inter_city",
            "description": "FlixBus originated in Germany and offers extensive inter-city routes at budget prices.",
            "coverage": "Berlin-Munich (7h), Berlin-Hamburg (3h), Munich-Frankfurt (6h), and hundreds more routes",
            "price_info": "From €4.99 for short routes; Berlin-Munich from €14.99. Book early for cheapest fares.",
            "operating_hours": "Departures throughout the day; overnight options on long routes",
            "tips": "FlixBus is the budget alternative to ICE trains — much cheaper but slower. All buses have Wi-Fi, power outlets, and toilets. Book on the FlixBus app for exclusive app-only discounts.",
            "booking_url": "https://www.flixbus.de/",
            "tourist_pass": None,
        },
        {
            "name": "Call-a-Bike & E-Scooters",
            "type": "bike",
            "scope": "intra_city",
            "description": "Deutsche Bahn's bike-share system and multiple e-scooter operators (Tier, Lime, Bolt) in all major German cities.",
            "coverage": "Berlin, Munich, Hamburg, Frankfurt, Cologne, and most major cities",
            "price_info": "Call-a-Bike: €1/15 min, max €15/day. E-scooters: €0.50 unlock + €0.15-0.20/min.",
            "operating_hours": "24/7",
            "tips": "German cities are very bike-friendly with extensive cycle lanes. Berlin is especially flat and ideal for cycling. E-scooters must use bike lanes, not sidewalks. Helmets are recommended but not legally required for bikes.",
            "booking_url": "https://www.callabike.de/en",
            "tourist_pass": None,
        },
    ],
    "indonesia": [
        {
            "name": "Grab Bali & Indonesia",
            "type": "rideshare",
            "scope": "intra_city",
            "description": "Grab is the most reliable transport option in Bali and across Indonesian cities. Cars and motorbikes available.",
            "coverage": "Bali (Seminyak, Kuta, Ubud, Canggu, Sanur), Jakarta, Yogyakarta, Surabaya",
            "price_info": "GrabCar in Bali: IDR 30,000-80,000 ($1.90-5.10). GrabBike: IDR 10,000-30,000 ($0.65-1.90). Airport pickup may be restricted.",
            "operating_hours": "24/7",
            "tips": "In Bali, Grab is not allowed to pick up at some areas due to local taxi driver protests — walk to the nearest main road. GrabBike is the fastest way through Bali's traffic. Always confirm the price before the ride.",
            "booking_url": "https://www.grab.com/id/en/",
            "tourist_pass": None,
        },
        {
            "name": "Scooter Rental (Bali)",
            "type": "scooter",
            "scope": "intra_city",
            "description": "The most popular way to get around Bali. Rent a motorbike/scooter from your hotel or local rental shops.",
            "coverage": "All of Bali — essential for reaching rice terraces, temples, beaches, and areas with limited car access",
            "price_info": "IDR 70,000-100,000/day ($4.50-6.40). Monthly: IDR 1,000,000-1,500,000 ($64-96).",
            "operating_hours": "24/7 (self-drive)",
            "tips": "International Driving Permit (IDP) is technically required but rarely checked. Wear a helmet (mandatory and fined). Drive on the LEFT side. Bali roads are narrow and traffic is chaotic — only rent if you're an experienced rider. Gas stations sell fuel in recycled vodka bottles at roadside stalls.",
            "booking_url": None,
            "tourist_pass": None,
        },
        {
            "name": "TransJakarta (BRT)",
            "type": "bus",
            "scope": "intra_city",
            "description": "Jakarta's bus rapid transit system with dedicated lanes. The cheapest way to navigate Jakarta's notorious traffic.",
            "coverage": "13 corridors across Jakarta. Key stops: Kota (old town), Monas (National Monument), Bundaran HI, Blok M.",
            "price_info": "IDR 3,500 flat fare ($0.22) — one of the cheapest transit systems in the world",
            "operating_hours": "05:00-22:00 daily",
            "tips": "Dedicated bus lanes mean TransJakarta often beats cars stuck in Jakarta's legendary gridlock. Buy a Jakcard for tap-and-go entry. Air-conditioned and increasingly modern fleet. Women-only sections available.",
            "booking_url": "https://www.transjakarta.co.id/",
            "tourist_pass": None,
        },
        {
            "name": "Jakarta MRT",
            "type": "metro",
            "scope": "intra_city",
            "description": "Modern metro opened in 2019. Currently one north-south line with extensions under construction.",
            "coverage": "Lebak Bulus to Bundaran HI (via Blok M, Senayan, Istora). Extension to Kota under construction.",
            "price_info": "IDR 3,000-14,000 ($0.19-0.90) per ride",
            "operating_hours": "05:00-00:00 daily",
            "tips": "Clean, modern, and air-conditioned. The fastest way to travel the north-south corridor. Bundaran HI station is in the heart of Jakarta's business district. Integrates with TransJakarta feeder buses.",
            "booking_url": "https://www.jakartamrt.co.id/en",
            "tourist_pass": None,
        },
        {
            "name": "Private Driver (Bali)",
            "type": "car_rental",
            "scope": "intra_city",
            "description": "Hiring a private driver for the day is affordable and the most comfortable way to explore Bali's attractions.",
            "coverage": "Entire Bali island — temples, rice terraces, beaches, waterfalls, Ubud, Uluwatu",
            "price_info": "IDR 500,000-700,000/day ($32-45) for 8-10 hours including car and driver. Fuel extra on long trips.",
            "operating_hours": "Flexible — typically 08:00-18:00 but negotiable",
            "tips": "Ask your hotel for a recommended driver. Agree on the itinerary and price before the day. Tip IDR 50,000-100,000 ($3-6) at the end of the day. The driver doubles as an informal guide and can recommend local restaurants.",
            "booking_url": None,
            "tourist_pass": None,
        },
        {
            "name": "Domestic Flights (Lion Air, Garuda, AirAsia)",
            "type": "domestic_flight",
            "scope": "inter_city",
            "description": "Essential for island-hopping in Indonesia. Budget carriers make flights very affordable.",
            "coverage": "Bali-Jakarta (1.5h), Jakarta-Yogyakarta (1h), Bali-Lombok (30min), Bali-Flores/Komodo (1.5h)",
            "price_info": "Bali-Jakarta: from IDR 500,000 ($32). Bali-Lombok: from IDR 300,000 ($19). Book 2-4 weeks ahead.",
            "operating_hours": "Flights from 05:00 to 22:00",
            "tips": "Lion Air and AirAsia are the budget options; Garuda Indonesia is full-service. Indonesia has 17,000 islands — flying is often the only practical option. Book on Traveloka app for the best local prices and bundle deals.",
            "booking_url": "https://www.traveloka.com/en-id/",
            "tourist_pass": None,
        },
    ],
}


# Rental Cars + Airport Transfers (additive, curated) keyed by the same country
# keys as _GETTING_AROUND_TABLE. Driving facts are country-level; airport
# transfers describe the main international gateway for the city the table
# describes (the AI agent replaces this with precise per-destination data in
# Phase 1; this is the instant Phase-0 placeholder and the retained fallback).
# Every price/duration is a labelled estimate ("≈", "from ≈", "typical");
# booking_url is null throughout (real links are added only by enrichment).
_GETTING_AROUND_EXTRAS = {
    "japan": {
        "rental_cars": {
            "available": True,
            "items": [
                {
                    "name": "Toyota Rent a Car",
                    "location": "Airport branches (NRT/HND) and city offices near major stations",
                    "price_info": "from ≈¥7,000/day (~$47, compact, typical)",
                    "requirements": "Home licence + an official Japanese translation (JAF) or a Geneva-Convention IDP; passport; min age 18; credit card",
                    "booking_url": None,
                    "tips": "A non-ETC toll card adds up fast — ask for an ETC card at pickup. English navigation can be set at the desk.",
                },
                {
                    "name": "Nippon Rent-A-Car",
                    "location": "Narita & Haneda airport desks; branches citywide",
                    "price_info": "from ≈¥6,500/day (~$43, typical)",
                    "requirements": "IDP (Geneva Convention) or Japanese translation of home licence; min age 18",
                    "booking_url": None,
                    "tips": "Reserve an ETC card and an English GPS online in advance.",
                },
                {
                    "name": "Times Car Rental",
                    "location": "Airport and city branches",
                    "price_info": "from ≈¥5,500/day (~$37, typical)",
                    "requirements": "Valid IDP/translation + home licence; min age 18",
                    "booking_url": None,
                    "tips": "Often the cheapest for short city hires; cars are newer and smaller.",
                },
            ],
            "notes": "Drives on the LEFT. Expressway tolls are high and cashless via an ETC card (rent one with the car). Fuel is 'regular' (unleaded) or 'hi-oku' (premium); diesel is 'keiyu'. City parking is scarce and metered — a car is rarely worth it in Tokyo itself but great for rural regions. US citizens need an official Japanese translation of their licence, not an IDP.",
        },
        "airport_transfers": [
            {
                "airport": "NRT",
                "airport_name": "Tokyo Narita International",
                "options": [
                    {
                        "mode": "train",
                        "name": "Narita Express (N'EX)",
                        "duration": "≈60–90 min to Tokyo/Shinjuku",
                        "price_info": "≈¥3,070 ($20, typical)",
                        "frequency": "every 30–60 min",
                        "hours": "≈07:40–21:45",
                        "how_to": "Follow 'JR Lines / Narita Express' signs to the B1 station; reserved seats, covered by the Japan Rail Pass.",
                        "booking_url": None,
                        "sources": [
                            {
                                "title": "Narita Express (N'EX) — timetable & fares",
                                "url": "https://www.jreast.co.jp/multi/en/nex/",
                                "publisher": "JR East",
                                "as_of": "2026",
                            }
                        ],
                        "contact": {
                            "website": "https://www.jreast.co.jp/multi/en/nex/",
                            "phone": None,
                            "email": None,
                        },
                    },
                    {
                        "mode": "train",
                        "name": "Keisei Skyliner",
                        "duration": "≈41 min to Ueno",
                        "price_info": "≈¥2,580 ($17, typical)",
                        "frequency": "every 20–40 min",
                        "hours": "≈07:20–23:00",
                        "how_to": "Follow 'Keisei Line' signs; fastest to northeast/central Tokyo; buy at the Skyliner counter or machine.",
                        "booking_url": None,
                        "sources": [
                            {
                                "title": "Keisei Skyliner — access & tickets",
                                "url": "https://www.keisei.co.jp/keisei/tetudou/skyliner/us/",
                                "publisher": "Keisei Electric Railway",
                                "as_of": "2026",
                            }
                        ],
                        "contact": {
                            "website": "https://www.keisei.co.jp/keisei/tetudou/skyliner/us/",
                            "phone": None,
                            "email": None,
                        },
                    },
                    {
                        "mode": "bus",
                        "name": "Airport Limousine Bus",
                        "duration": "≈85–120 min (traffic-dependent)",
                        "price_info": "≈¥3,200 ($21, typical)",
                        "frequency": "every 20–40 min",
                        "hours": "≈06:00–23:00",
                        "how_to": "Buy at the Limousine Bus counter in Arrivals; direct to major hotels — best with heavy luggage.",
                        "booking_url": None,
                    },
                ],
                "notes": "All of these run city → Narita in reverse; for the airbound trip allow 60–90 min plus check-in. Fixed-fare airport taxis exist but cost ¥20,000+.",
            }
        ],
    },
    "thailand": {
        "rental_cars": {
            "available": True,
            "items": [
                {
                    "name": "Avis",
                    "location": "Suvarnabhumi (BKK) & Don Muang (DMK) airport desks; city branches",
                    "price_info": "from ≈฿1,200/day (~$34, typical)",
                    "requirements": "Home licence + IDP; passport; min age 21; credit card deposit",
                    "booking_url": None,
                    "tips": "Traffic in Bangkok is heavy — a car suits beach regions (Phuket, Hua Hin) more than the city.",
                },
                {
                    "name": "Budget",
                    "location": "Airport desks and major cities",
                    "price_info": "from ≈฿1,100/day (~$31, typical)",
                    "requirements": "IDP + home licence; min age 21",
                    "booking_url": None,
                    "tips": "Check the excess/insurance — buy the extra coverage for peace of mind.",
                },
                {
                    "name": "Thai Rent A Car",
                    "location": "Airport and city branches nationwide",
                    "price_info": "from ≈฿900/day (~$25, typical)",
                    "requirements": "IDP + home licence; min age 21–23",
                    "booking_url": None,
                    "tips": "Well-reviewed local chain, often cheaper than global brands.",
                },
            ],
            "notes": "Drives on the LEFT. A few expressways in Bangkok have tolls (cash). Fuel ('benzin' 95/E20, diesel) is cheap. Driving standards and traffic are challenging — many visitors prefer Grab or a hired car with driver. An IDP is legally required.",
        },
        "airport_transfers": [
            {
                "airport": "BKK",
                "airport_name": "Bangkok Suvarnabhumi",
                "options": [
                    {
                        "mode": "train",
                        "name": "Airport Rail Link (ARL)",
                        "duration": "≈26 min to Phaya Thai",
                        "price_info": "≈฿35 ($1, typical)",
                        "frequency": "every 10–15 min",
                        "hours": "≈05:30–24:00",
                        "how_to": "Go to level B1; connects to BTS at Phaya Thai and MRT at Makkasan — the fastest way past traffic.",
                        "booking_url": None,
                    },
                    {
                        "mode": "taxi",
                        "name": "Public metered taxi",
                        "duration": "≈40–70 min (traffic-dependent)",
                        "price_info": "≈฿300–450 ($9–13) incl. ฿50 airport surcharge + tolls",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Take a ticket at the public taxi rank on level 1 (not the touts inside); insist on the meter.",
                        "booking_url": None,
                    },
                    {
                        "mode": "rideshare",
                        "name": "Grab",
                        "duration": "≈40–70 min",
                        "price_info": "≈฿350–600 ($10–17, upfront)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Book in the Grab app; meet your driver at the designated pickup on level 2.",
                        "booking_url": None,
                    },
                ],
                "notes": "All options run city → airport in reverse; allow 60–90 min in Bangkok traffic plus check-in. The ARL is far more reliable than road at rush hour.",
            }
        ],
    },
    "france": {
        "rental_cars": {
            "available": True,
            "items": [
                {
                    "name": "Europcar",
                    "location": "CDG & ORY airport desks; city stations (Gare du Nord, etc.)",
                    "price_info": "from ≈€45/day (typical, compact)",
                    "requirements": "Home licence (EU/EEA fine); IDP for non-Latin-script licences; min age 21 (young-driver fee under 25); credit card",
                    "booking_url": None,
                    "tips": "A car is a liability in central Paris — pick it up when leaving the city, not on arrival.",
                },
                {
                    "name": "Hertz",
                    "location": "Airport and central rail-station branches",
                    "price_info": "from ≈€48/day (typical)",
                    "requirements": "Licence held 1+ year; min age 21; credit card deposit",
                    "booking_url": None,
                    "tips": "Diesel vs petrol matters — confirm the fuel type at pickup.",
                },
                {
                    "name": "Sixt",
                    "location": "CDG/ORY and city branches",
                    "price_info": "from ≈€42/day (typical)",
                    "requirements": "Home licence + IDP where required; min age 21",
                    "booking_url": None,
                    "tips": "Often competitive on larger/automatic cars; book online for the best rate.",
                },
            ],
            "notes": "Drives on the RIGHT. Motorways (autoroutes) are tolled (péage) — pay by card or use a télépéage tag. Low-emission 'Crit'Air' stickers are required in Paris and other city zones. Fuel is 'sans plomb' (petrol 95/98) and 'gazole' (diesel). Central parking is scarce and expensive.",
        },
        "airport_transfers": [
            {
                "airport": "CDG",
                "airport_name": "Paris Charles de Gaulle",
                "options": [
                    {
                        "mode": "train",
                        "name": "RER B",
                        "duration": "≈35 min to Gare du Nord/Châtelet",
                        "price_info": "≈€11.80 (typical)",
                        "frequency": "every 10–15 min",
                        "hours": "≈05:00–23:50",
                        "how_to": "Follow 'Paris by train / RER B' signs; buy at the RATP/SNCF machine or counter before the platform.",
                        "booking_url": None,
                    },
                    {
                        "mode": "bus",
                        "name": "Roissybus",
                        "duration": "≈60–75 min to Opéra",
                        "price_info": "≈€16.60 (typical)",
                        "frequency": "every 15–30 min",
                        "hours": "≈05:15–00:30",
                        "how_to": "Follow 'Paris by bus' signs to the Roissybus stop; pay contactless or at the machine; good with luggage.",
                        "booking_url": None,
                    },
                    {
                        "mode": "taxi",
                        "name": "Official flat-rate taxi",
                        "duration": "≈45–70 min (traffic-dependent)",
                        "price_info": "€56 to the Right Bank, €65 to the Left Bank (fixed)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Use the official taxi rank only; the fare to central Paris is a regulated flat rate — refuse metered/‘deal’ offers from touts.",
                        "booking_url": None,
                    },
                ],
                "notes": "All options run city → CDG in reverse; the flat-rate taxi price applies only FROM the airport (the reverse trip is metered). Allow extra time on the RER B at peak.",
            }
        ],
    },
    "uk": {
        "rental_cars": {
            "available": True,
            "items": [
                {
                    "name": "Enterprise",
                    "location": "Heathrow (LHR) & Gatwick desks; branches across London",
                    "price_info": "from ≈£40/day (typical, compact)",
                    "requirements": "Home licence (English-language licences recognised); IDP for others; min age 21 (young-driver surcharge under 25)",
                    "booking_url": None,
                    "tips": "A car is unnecessary and costly inside London — hire one only for trips out of the city.",
                },
                {
                    "name": "Hertz",
                    "location": "Airport desks and central London",
                    "price_info": "from ≈£45/day (typical)",
                    "requirements": "Licence held 1+ year; min age 23 for some classes",
                    "booking_url": None,
                    "tips": "Factor in the £15/day Congestion Charge if driving into central London.",
                },
                {
                    "name": "Europcar",
                    "location": "LHR/LGW and city branches",
                    "price_info": "from ≈£38/day (typical)",
                    "requirements": "Home licence; min age 21",
                    "booking_url": None,
                    "tips": "Most UK cars are manual — request automatic in advance (limited and pricier).",
                },
            ],
            "notes": "Drives on the LEFT; cars are mostly manual. Motorways are free, but central London has a £15/day Congestion Charge and ULEZ emissions charges. Fuel is petrol or diesel sold by the litre. Visitors can drive on a valid home licence short-term.",
        },
        "airport_transfers": [
            {
                "airport": "LHR",
                "airport_name": "London Heathrow",
                "options": [
                    {
                        "mode": "train",
                        "name": "Heathrow Express",
                        "duration": "≈15 min to Paddington",
                        "price_info": "from ≈£25 (cheaper booked ahead, typical)",
                        "frequency": "every 15 min",
                        "hours": "≈05:00–23:50",
                        "how_to": "Follow 'Heathrow Express' signs from any terminal; buy in the app in advance for the lowest fare.",
                        "booking_url": None,
                    },
                    {
                        "mode": "train",
                        "name": "Elizabeth Line",
                        "duration": "≈30–45 min to central London",
                        "price_info": "≈£12 (typical, contactless)",
                        "frequency": "every 10–15 min",
                        "hours": "≈05:10–23:40",
                        "how_to": "Tap in with a contactless card or Oyster; stops at Paddington, Bond St, Liverpool St — great value.",
                        "booking_url": None,
                    },
                    {
                        "mode": "metro",
                        "name": "Piccadilly line (Underground)",
                        "duration": "≈50–60 min to central London",
                        "price_info": "≈£5.60 (typical, contactless off-peak)",
                        "frequency": "every 5–10 min",
                        "hours": "≈05:10–23:45 (24h Fri/Sat)",
                        "how_to": "Follow the Underground signs; tap in/out with contactless — the cheapest route into town.",
                        "booking_url": None,
                    },
                ],
                "notes": "All options run city → Heathrow in reverse; the same contactless tap applies both ways. Allow for airport check-in; the Tube is slowest but cheapest.",
            }
        ],
    },
    "usa": {
        "rental_cars": {
            "available": True,
            "items": [
                {
                    "name": "Enterprise",
                    "location": "Airport rental centres and city branches nationwide",
                    "price_info": "from ≈$45/day (typical, economy)",
                    "requirements": "Home licence (IDP recommended for non-English); min age 25 (under-25 surcharge, often from 21); credit card",
                    "booking_url": None,
                    "tips": "Decline the rental company's insurance if your own policy or credit card covers US rentals.",
                },
                {
                    "name": "Hertz",
                    "location": "Airport desks and downtown locations",
                    "price_info": "from ≈$48/day (typical)",
                    "requirements": "Min age 20–25; credit card deposit",
                    "booking_url": None,
                    "tips": "Prepaid fuel is rarely worth it — return the tank full yourself.",
                },
                {
                    "name": "Alamo",
                    "location": "Major airport rental centres",
                    "price_info": "from ≈$42/day (typical)",
                    "requirements": "Home licence; min age 21",
                    "booking_url": None,
                    "tips": "Good for leisure trips; skip a car entirely in dense cities like New York.",
                },
            ],
            "notes": "Drives on the RIGHT. Interstates are mostly free; some bridges, tunnels and express lanes use electronic tolls (rent a toll transponder or expect a mailed bill). Fuel ('gas', regular/premium) is sold per gallon. In New York City a car is a burden — use transit; cars make sense for wider US road trips.",
        },
        "airport_transfers": [
            {
                "airport": "JFK",
                "airport_name": "New York John F. Kennedy",
                "options": [
                    {
                        "mode": "train",
                        "name": "AirTrain + Subway (E/A line)",
                        "duration": "≈50–75 min to Manhattan",
                        "price_info": "≈$8.50 AirTrain + $2.90 subway (typical)",
                        "frequency": "every 5–15 min",
                        "hours": "24/7",
                        "how_to": "Take the AirTrain to Jamaica or Howard Beach, then the subway (pay with OMNY contactless) — the cheapest route.",
                        "booking_url": None,
                    },
                    {
                        "mode": "train",
                        "name": "AirTrain + LIRR",
                        "duration": "≈35–50 min to Penn Station",
                        "price_info": "≈$8.50 + $7–11 LIRR (typical)",
                        "frequency": "every 10–20 min",
                        "hours": "24/7 (LIRR less frequent overnight)",
                        "how_to": "AirTrain to Jamaica, then the Long Island Rail Road to Penn Station — fastest to Midtown.",
                        "booking_url": None,
                    },
                    {
                        "mode": "taxi",
                        "name": "Yellow cab (flat fare)",
                        "duration": "≈45–75 min (traffic-dependent)",
                        "price_info": "$70 flat to Manhattan + tolls & tip (typical ~$90)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Use the official taxi line outside baggage claim; the Manhattan fare is a fixed $70 plus tolls, surcharges and tip.",
                        "booking_url": None,
                    },
                ],
                "notes": "All options run city → JFK in reverse; the $70 taxi flat fare applies only from JFK to Manhattan (the reverse is metered). A rush-hour peak surcharge applies to cabs.",
            }
        ],
    },
    "singapore": {
        "rental_cars": {
            "available": False,
            "items": [],
            "notes": "Renting a car is rarely worth it: Singapore's public transport is world-class and car costs are among the highest on earth (a certificate of entitlement, ERP road-charging and expensive parking). Drives on the LEFT; an IDP is required if you do rent. Use the MRT, buses and Grab instead.",
        },
        "airport_transfers": [
            {
                "airport": "SIN",
                "airport_name": "Singapore Changi",
                "options": [
                    {
                        "mode": "metro",
                        "name": "MRT (East-West line)",
                        "duration": "≈45–60 min to the city centre",
                        "price_info": "≈S$2 (typical, contactless)",
                        "frequency": "every 5–12 min",
                        "hours": "≈05:30–23:18",
                        "how_to": "Follow 'Train to City' signs from Terminals 2/3; change at Tanah Merah; tap in with a contactless card — by far the cheapest.",
                        "booking_url": None,
                    },
                    {
                        "mode": "taxi",
                        "name": "Metered taxi",
                        "duration": "≈20–30 min to the city",
                        "price_info": "≈S$20–40 incl. airport surcharge (typical)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Join the taxi queue at Arrivals; a late-night and airport surcharge applies on top of the meter.",
                        "booking_url": None,
                    },
                    {
                        "mode": "rideshare",
                        "name": "Grab",
                        "duration": "≈20–30 min",
                        "price_info": "≈S$20–35 (upfront, typical)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Book in the Grab app and meet your driver at the designated pickup level.",
                        "booking_url": None,
                    },
                ],
                "notes": "All options run city → Changi in reverse; the MRT stops around midnight, so plan a taxi/Grab for very early or late flights.",
            }
        ],
    },
    "uae": {
        "rental_cars": {
            "available": True,
            "items": [
                {
                    "name": "Hertz",
                    "location": "DXB airport desks (all terminals) and city branches",
                    "price_info": "from ≈AED 120/day (~$33, typical)",
                    "requirements": "Home licence + IDP (tourists); passport & visa; min age 21–25; credit card",
                    "booking_url": None,
                    "tips": "Salik road tolls are billed automatically — ask how the rental handles them. Fuel is very cheap.",
                },
                {
                    "name": "Avis",
                    "location": "Airport and city branches",
                    "price_info": "from ≈AED 110/day (~$30, typical)",
                    "requirements": "IDP + home licence; min age 21",
                    "booking_url": None,
                    "tips": "Roads are excellent and wide — easy driving, but watch for high speeds.",
                },
                {
                    "name": "Thrifty",
                    "location": "DXB and Dubai city offices",
                    "price_info": "from ≈AED 95/day (~$26, typical)",
                    "requirements": "Home licence + IDP; min age 21",
                    "booking_url": None,
                    "tips": "Among the cheaper options; book online in advance.",
                },
            ],
            "notes": "Drives on the RIGHT. Tolls ('Salik') are charged electronically at gantries — the cost is passed on by the rental firm. Fuel is inexpensive. Roads are modern but speeds are high and fines for speeding/parking are steep. Tourists can drive on a home licence plus IDP.",
        },
        "airport_transfers": [
            {
                "airport": "DXB",
                "airport_name": "Dubai International",
                "options": [
                    {
                        "mode": "metro",
                        "name": "Dubai Metro (Red Line)",
                        "duration": "≈20–35 min to Downtown/Marina",
                        "price_info": "≈AED 3–8.50 (typical, Nol card)",
                        "frequency": "every 7–10 min",
                        "hours": "≈05:00–24:00 (later Thu/Fri)",
                        "how_to": "Terminals 1 & 3 connect directly to the Metro; buy a Nol card at the station — clean, fast and cheap.",
                        "booking_url": None,
                    },
                    {
                        "mode": "taxi",
                        "name": "RTA taxi",
                        "duration": "≈15–30 min to Downtown",
                        "price_info": "≈AED 50–80 incl. airport surcharge (typical)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Use the official RTA taxi rank at Arrivals; an AED 20–25 airport starting fee applies.",
                        "booking_url": None,
                    },
                    {
                        "mode": "rideshare",
                        "name": "Careem / Uber",
                        "duration": "≈15–30 min",
                        "price_info": "≈AED 55–90 (upfront, typical)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Book in the Careem or Uber app; follow signs to the ride-hailing pickup area.",
                        "booking_url": None,
                    },
                ],
                "notes": "All options run city → DXB in reverse; the Metro does not run in the early-morning hours, so take a taxi/Careem for dawn flights.",
            }
        ],
    },
    "italy": {
        "rental_cars": {
            "available": True,
            "items": [
                {
                    "name": "Avis",
                    "location": "Fiumicino (FCO) & Ciampino airport desks; city branches",
                    "price_info": "from ≈€40/day (typical, compact)",
                    "requirements": "Home licence (EU fine); IDP for non-EU/non-Latin licences (legally required); min age 21; credit card",
                    "booking_url": None,
                    "tips": "Never drive into a ZTL (limited-traffic zone) in historic centres — cameras issue automatic fines.",
                },
                {
                    "name": "Europcar",
                    "location": "Airport and station branches",
                    "price_info": "from ≈€38/day (typical)",
                    "requirements": "IDP + home licence for non-EU; min age 21",
                    "booking_url": None,
                    "tips": "Most cars are manual — book automatic early. Pick up outside the city.",
                },
                {
                    "name": "Sixt",
                    "location": "FCO/CIA and major cities",
                    "price_info": "from ≈€36/day (typical)",
                    "requirements": "Home licence + IDP where required; min age 21",
                    "booking_url": None,
                    "tips": "Competitive rates; confirm the fuel policy at pickup.",
                },
            ],
            "notes": "Drives on the RIGHT. Motorways (autostrade) are tolled — take a ticket and pay by card at the exit, or use Telepass lanes. Historic centres are ZTL zones closed to non-residents (camera-enforced fines). Fuel is 'benzina' (petrol) or 'gasolio' (diesel). A car suits Tuscany and the countryside, not city centres.",
        },
        "airport_transfers": [
            {
                "airport": "FCO",
                "airport_name": "Rome Fiumicino",
                "options": [
                    {
                        "mode": "train",
                        "name": "Leonardo Express",
                        "duration": "≈32 min to Roma Termini",
                        "price_info": "≈€14 (typical)",
                        "frequency": "every 15–30 min",
                        "hours": "≈05:35–23:35",
                        "how_to": "Follow the train signs to the station above the terminal; non-stop to Termini — validate your ticket before boarding.",
                        "booking_url": None,
                    },
                    {
                        "mode": "train",
                        "name": "FL1 regional train",
                        "duration": "≈45–60 min (Trastevere, Ostiense, Tiburtina)",
                        "price_info": "≈€8 (typical)",
                        "frequency": "every 15 min",
                        "hours": "≈05:40–22:00",
                        "how_to": "Same station; the FL1 is cheaper but stops short of Termini — useful if your hotel is near its stops.",
                        "booking_url": None,
                    },
                    {
                        "mode": "taxi",
                        "name": "Official flat-rate taxi",
                        "duration": "≈45–60 min (traffic-dependent)",
                        "price_info": "€50 flat within the Aurelian walls (fixed)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Use the official white taxi rank; the fare to the historic centre is a regulated flat €50 — confirm it before you set off.",
                        "booking_url": None,
                    },
                ],
                "notes": "All options run city → FCO in reverse; the €50 flat taxi fare applies both ways to/from the walled centre. Allow for check-in on the airbound leg.",
            }
        ],
    },
    "spain": {
        "rental_cars": {
            "available": True,
            "items": [
                {
                    "name": "Europcar",
                    "location": "Madrid-Barajas (MAD) & city branches",
                    "price_info": "from ≈€35/day (typical, compact)",
                    "requirements": "Home licence (EU fine); IDP for non-EU/non-Latin licences; min age 21; credit card",
                    "booking_url": None,
                    "tips": "A car is unnecessary in central Madrid (great metro) — hire for day trips to Toledo, Segovia etc.",
                },
                {
                    "name": "Hertz",
                    "location": "Airport and city centre",
                    "price_info": "from ≈€38/day (typical)",
                    "requirements": "Licence held 1+ year; min age 21",
                    "booking_url": None,
                    "tips": "Madrid has a 'Madrid 360' low-emission zone — ask if your car is permitted.",
                },
                {
                    "name": "Record Go",
                    "location": "Airport branches (value local chain)",
                    "price_info": "from ≈€28/day (typical)",
                    "requirements": "Home licence + IDP where required; min age 21",
                    "booking_url": None,
                    "tips": "Cheaper but read the fuel/deposit terms carefully.",
                },
            ],
            "notes": "Drives on the RIGHT. Some motorways (AP-roads) are tolled, many (A-roads) are free. Central Madrid is a low-emission zone (Madrid 360) with camera-enforced restrictions. Fuel is 'gasolina' (petrol) or 'gasóleo/diésel'. Street parking uses blue (paid) and green (resident) zones.",
        },
        "airport_transfers": [
            {
                "airport": "MAD",
                "airport_name": "Madrid-Barajas Adolfo Suárez",
                "options": [
                    {
                        "mode": "metro",
                        "name": "Metro Line 8",
                        "duration": "≈15–30 min to Nuevos Ministerios",
                        "price_info": "≈€4.50–5 incl. €3 airport supplement (typical)",
                        "frequency": "every 5–10 min",
                        "hours": "≈06:05–01:30",
                        "how_to": "Follow the Metro signs; Line 8 links all terminals to the centre — change for other lines at Nuevos Ministerios.",
                        "booking_url": None,
                    },
                    {
                        "mode": "bus",
                        "name": "Exprés Aeropuerto (bus 203)",
                        "duration": "≈40 min to Atocha",
                        "price_info": "≈€5 (typical)",
                        "frequency": "every 15–35 min",
                        "hours": "24/7",
                        "how_to": "Catch the yellow Airport Express outside Arrivals; runs to Atocha by day, Cibeles overnight — pay the driver.",
                        "booking_url": None,
                    },
                    {
                        "mode": "taxi",
                        "name": "Official flat-rate taxi",
                        "duration": "≈20–35 min to the centre",
                        "price_info": "€30 flat within the M-30 ring (fixed)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Use the official taxi rank; the fare to central Madrid is a regulated flat €30.",
                        "booking_url": None,
                    },
                ],
                "notes": "All options run city → MAD in reverse; the €30 flat taxi fare applies both ways to/from the city centre. The 24h bus is handy for late flights when the Metro is closed.",
            }
        ],
    },
    "germany": {
        "rental_cars": {
            "available": True,
            "items": [
                {
                    "name": "Sixt",
                    "location": "Frankfurt (FRA) & city branches (German-founded chain)",
                    "price_info": "from ≈€40/day (typical, compact)",
                    "requirements": "Home licence (EU fine); IDP for non-EU/non-Latin licences; min age 21; credit card",
                    "booking_url": None,
                    "tips": "The Autobahn has no general car toll and some stretches have no speed limit — stay in the right lane unless overtaking.",
                },
                {
                    "name": "Europcar",
                    "location": "Airport and rail-station branches",
                    "price_info": "from ≈€38/day (typical)",
                    "requirements": "Licence held 1+ year; min age 21",
                    "booking_url": None,
                    "tips": "Many cities have low-emission 'Umweltzone' zones requiring a green sticker (usually already on rentals).",
                },
                {
                    "name": "Hertz",
                    "location": "FRA and city centre",
                    "price_info": "from ≈€42/day (typical)",
                    "requirements": "Home licence + IDP where required; min age 21",
                    "booking_url": None,
                    "tips": "Most cars are manual — request automatic early.",
                },
            ],
            "notes": "Drives on the RIGHT. There is no car toll on the Autobahn (trucks pay); some stretches have no speed limit. Cities enforce low-emission 'Umweltzonen' (a green Plakette sticker — rentals carry one). Fuel is 'Benzin' (petrol) or 'Diesel'. Excellent rail means a car is optional for city stays.",
        },
        "airport_transfers": [
            {
                "airport": "FRA",
                "airport_name": "Frankfurt Airport",
                "options": [
                    {
                        "mode": "train",
                        "name": "S-Bahn (S8/S9)",
                        "duration": "≈15 min to Frankfurt Hauptbahnhof",
                        "price_info": "≈€5.80 (typical)",
                        "frequency": "every 15 min",
                        "hours": "≈04:30–01:00",
                        "how_to": "Go to the Regionalbahnhof (regional station) below Terminal 1; buy from the RMV machine — fastest to the centre.",
                        "booking_url": None,
                    },
                    {
                        "mode": "train",
                        "name": "ICE / regional long-distance train",
                        "duration": "varies (direct to other German cities)",
                        "price_info": "varies by destination (book ahead)",
                        "frequency": "frequent",
                        "hours": "≈05:00–23:00",
                        "how_to": "Use the Fernbahnhof (long-distance station) at Terminal 1 for ICE trains straight to Cologne, Stuttgart and beyond.",
                        "booking_url": None,
                    },
                    {
                        "mode": "taxi",
                        "name": "Taxi",
                        "duration": "≈20–30 min to the centre",
                        "price_info": "≈€30–35 (metered, typical)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Use the taxi rank outside the terminals; metered, no flat fare.",
                        "booking_url": None,
                    },
                ],
                "notes": "All options run city → FRA in reverse; the airport's long-distance station makes the train ideal for onward German cities, not just Frankfurt.",
            }
        ],
    },
    "india": {
        "rental_cars": {
            "available": True,
            "items": [
                {
                    "name": "Zoomcar",
                    "location": "Self-drive pickup points in major cities (app-based)",
                    "price_info": "from ≈₹1,500/day (~$18, typical)",
                    "requirements": "Home licence + IDP; passport; min age 21–25; security deposit",
                    "booking_url": None,
                    "tips": "Self-drive is uncommon — many visitors hire a car WITH a driver, which is affordable and far less stressful in Indian traffic.",
                },
                {
                    "name": "Avis India",
                    "location": "Airport desks and city offices; chauffeur-driven available",
                    "price_info": "from ≈₹2,500/day with driver (~$30, typical)",
                    "requirements": "IDP + home licence for self-drive; passport",
                    "booking_url": None,
                    "tips": "A car with driver is the norm for tourists — negotiate a day rate including fuel and the driver's allowance.",
                },
                {
                    "name": "Savaari / Ola Rentals",
                    "location": "App-based car-with-driver hire nationwide",
                    "price_info": "from ≈₹2,000/day with driver (~$24, typical)",
                    "requirements": "None for chauffeur hire",
                    "booking_url": None,
                    "tips": "Book an outstation package for day trips (e.g. Delhi–Agra).",
                },
            ],
            "notes": "Drives on the LEFT. Traffic is dense, lane discipline is loose and horns are constant — self-driving is not recommended for most visitors; hire a car with a driver instead. Some expressways (e.g. Delhi–Agra) have tolls (FASTag). Fuel is 'petrol' or 'diesel'. An IDP is required to self-drive.",
        },
        "airport_transfers": [
            {
                "airport": "DEL",
                "airport_name": "Delhi Indira Gandhi International",
                "options": [
                    {
                        "mode": "metro",
                        "name": "Airport Express (Orange Line)",
                        "duration": "≈20 min to New Delhi station",
                        "price_info": "≈₹60 (~$0.70, typical)",
                        "frequency": "every 10–15 min",
                        "hours": "≈04:45–23:30",
                        "how_to": "Follow 'Metro' signs from Terminal 3; connects to New Delhi station and the wider metro — fast and cheap.",
                        "booking_url": None,
                    },
                    {
                        "mode": "taxi",
                        "name": "Prepaid taxi (DTC/police booth)",
                        "duration": "≈40–60 min to the centre",
                        "price_info": "≈₹400–600 (~$5–7, typical)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Pay at the official prepaid taxi counter inside Arrivals and keep the receipt — avoid touts offering rides.",
                        "booking_url": None,
                    },
                    {
                        "mode": "rideshare",
                        "name": "Ola / Uber",
                        "duration": "≈40–60 min",
                        "price_info": "≈₹400–700 (~$5–8, upfront)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Book in the app and go to the designated app-cab pickup zone outside the terminal.",
                        "booking_url": None,
                    },
                ],
                "notes": "All options run city → DEL in reverse; the Airport Express metro is the most reliable way past Delhi's road traffic.",
            }
        ],
    },
    "australia": {
        "rental_cars": {
            "available": True,
            "items": [
                {
                    "name": "Avis",
                    "location": "Sydney (SYD) & city branches",
                    "price_info": "from ≈A$55/day (~$36, typical)",
                    "requirements": "Home licence in English (or a certified translation/IDP); min age 21 (young-driver fee under 25); credit card",
                    "booking_url": None,
                    "tips": "Great for coastal road trips; Sydney itself has solid transit, so hire when leaving the city.",
                },
                {
                    "name": "Hertz",
                    "location": "Airport and downtown",
                    "price_info": "from ≈A$58/day (typical)",
                    "requirements": "Licence held 1+ year; min age 21",
                    "booking_url": None,
                    "tips": "Sydney motorways use cashless e-tolls — ask how the rental bills them.",
                },
                {
                    "name": "Budget",
                    "location": "SYD and city branches",
                    "price_info": "from ≈A$50/day (typical)",
                    "requirements": "Home licence + IDP where not in English; min age 21",
                    "booking_url": None,
                    "tips": "Watch for wildlife at dawn/dusk on rural roads.",
                },
            ],
            "notes": "Drives on the LEFT. Sydney's motorways are cashless electronic tolls — the rental firm passes on the charge or you buy a visitor e-tag pass. Fuel ('petrol' unleaded/premium, diesel) is sold per litre. Distances are vast; plan fuel and rest stops on country roads.",
        },
        "airport_transfers": [
            {
                "airport": "SYD",
                "airport_name": "Sydney Kingsford Smith",
                "options": [
                    {
                        "mode": "train",
                        "name": "Airport Link train",
                        "duration": "≈13 min to Central",
                        "price_info": "≈A$20 incl. station access fee (typical, Opal)",
                        "frequency": "every 10 min",
                        "hours": "≈05:00–00:00",
                        "how_to": "Stations are under both terminals; tap on/off with an Opal card or contactless — fastest to the CBD.",
                        "booking_url": None,
                    },
                    {
                        "mode": "taxi",
                        "name": "Taxi",
                        "duration": "≈20–30 min to the CBD",
                        "price_info": "≈A$50–60 incl. airport toll (typical)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Use the taxi rank outside each terminal; metered plus an airport access fee.",
                        "booking_url": None,
                    },
                    {
                        "mode": "rideshare",
                        "name": "Uber / Ola",
                        "duration": "≈20–30 min",
                        "price_info": "≈A$35–55 (upfront, typical)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Book in the app and follow the signs to the designated rideshare pickup zone.",
                        "booking_url": None,
                    },
                ],
                "notes": "All options run city → SYD in reverse; the Airport Link's station access fee is charged each way. The train easily beats road at peak.",
            }
        ],
    },
    "indonesia": {
        "rental_cars": {
            "available": True,
            "items": [
                {
                    "name": "Bali Car Rental (with driver)",
                    "location": "Hotel pickup / Denpasar (DPS); app & agency hire",
                    "price_info": "from ≈IDR 600,000/day with driver (~$38, typical)",
                    "requirements": "None for chauffeur hire; IDP + home licence for self-drive",
                    "booking_url": None,
                    "tips": "Hiring a car with a driver for the day is the easiest and safest way to tour Bali.",
                },
                {
                    "name": "Avis Indonesia",
                    "location": "Airport desks in Bali/Jakarta; self-drive and chauffeur",
                    "price_info": "from ≈IDR 450,000/day self-drive (~$28, typical)",
                    "requirements": "IDP + home licence; passport; min age 21",
                    "booking_url": None,
                    "tips": "Traffic and scooters make self-driving stressful — consider a driver.",
                },
                {
                    "name": "Scooter rental (local shops)",
                    "location": "Everywhere in tourist areas",
                    "price_info": "from ≈IDR 70,000/day (~$4.50, typical)",
                    "requirements": "IDP with the A/motorcycle category; helmet required by law",
                    "booking_url": None,
                    "tips": "Police check for a valid IDP motorcycle endorsement; ride only if experienced.",
                },
            ],
            "notes": "Drives on the LEFT. There is no passenger rail on Bali; roads are busy with scooters and signage is limited. An IDP is legally required (with the motorcycle category for scooters). Fuel ('bensin', Pertalite/Pertamax) is cheap. A car with a driver is the norm for visitors.",
        },
        "airport_transfers": [
            {
                "airport": "DPS",
                "airport_name": "Bali Ngurah Rai International",
                "options": [
                    {
                        "mode": "taxi",
                        "name": "Official airport taxi (coupon)",
                        "duration": "≈20–60 min (area-dependent)",
                        "price_info": "≈IDR 150,000–300,000 ($10–19, fixed by zone)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Buy a fixed-price coupon at the official taxi counter in Arrivals — the fare is set by destination zone.",
                        "booking_url": None,
                    },
                    {
                        "mode": "rideshare",
                        "name": "Grab / Gojek",
                        "duration": "≈20–60 min",
                        "price_info": "≈IDR 80,000–200,000 ($5–13, upfront)",
                        "frequency": "on demand",
                        "hours": "24/7",
                        "how_to": "Book in the app; app pickups are restricted at the airport — follow signs to the designated meeting point just outside.",
                        "booking_url": None,
                    },
                    {
                        "mode": "shuttle",
                        "name": "Hotel transfer",
                        "duration": "varies by resort",
                        "price_info": "often free or ≈IDR 150,000+ (typical)",
                        "frequency": "by arrangement",
                        "hours": "by arrangement",
                        "how_to": "Arrange with your hotel before arrival — the simplest option with luggage after a long flight.",
                        "booking_url": None,
                    },
                ],
                "notes": "All options run resort → airport in reverse; there is no train. Traffic to Ubud or the north can take well over an hour — allow generous time for departures.",
            }
        ],
    },
}


def get_static_getting_around(request: TravelSearchRequest) -> dict:
    """Return instant transport options from lookup. Always returns universal options + destination-specific.

    Multi-city trips get the lookup for every stop (tagged with its city so
    the UI can attribute and order the options), not just the final city.

    Rental Cars and Airport Transfers (``rental_cars`` / ``airport_transfers``,
    additive keys, see docs) are attached from the curated extras for every
    matched destination: ``rental_cars`` from the first match that has it (it
    is country-level), ``airport_transfers`` collected across all matched
    cities (one entry per airport). Both are omitted when nothing is seeded.
    """
    cities = request.destinations or [request.destination]
    options = []
    rental_cars: dict | None = None
    airport_transfers: list = []
    seen_airports: set[str] = set()

    for city in cities:
        key = _match_table_key(city or "", _GETTING_AROUND_TABLE)
        if key:
            for opt in _GETTING_AROUND_TABLE[key]:
                tagged = dict(opt)
                if len(cities) > 1:
                    tagged.setdefault("city", city.split(",")[0].strip())
                options.append(tagged)
        extra_key = _match_table_key(city or "", _GETTING_AROUND_EXTRAS)
        if extra_key:
            extra = _GETTING_AROUND_EXTRAS[extra_key]
            if rental_cars is None and extra.get("rental_cars"):
                rental_cars = copy.deepcopy(extra["rental_cars"])
            for entry in extra.get("airport_transfers", []):
                code = entry.get("airport")
                if code and code in seen_airports:
                    continue
                if code:
                    seen_airports.add(code)
                airport_transfers.append(copy.deepcopy(entry))

    # Always add universal transport tips
    options.extend(_UNIVERSAL_TRANSPORT_TIPS)
    result: dict = {"options": options}
    if rental_cars is not None:
        # Every rental-car card must carry a working "More Info" link. The
        # curated table leaves booking_url null (never a hand-written provider
        # URL); fill each with a deterministic search link so the retained
        # static data (shown when the AI agent fails) is never link-less.
        for item in rental_cars.get("items") or []:
            if isinstance(item, dict):
                item["booking_url"] = rental_search_url(
                    (item.get("name") or "").strip(), request.destination
                )
        result["rental_cars"] = rental_cars
    if airport_transfers:
        result["airport_transfers"] = airport_transfers
    return result


# ── Forex static lookup ──────────────────────────────────────────────────────

_NATIONALITY_TO_CURRENCY = {
    "american": ("USD", "US Dollar", "$"),
    "british": ("GBP", "British Pound", "£"),
    "canadian": ("CAD", "Canadian Dollar", "C$"),
    "australian": ("AUD", "Australian Dollar", "A$"),
    "indian": ("INR", "Indian Rupee", "₹"),
    "german": ("EUR", "Euro", "€"),
    "french": ("EUR", "Euro", "€"),
    "italian": ("EUR", "Euro", "€"),
    "spanish": ("EUR", "Euro", "€"),
    "dutch": ("EUR", "Euro", "€"),
    "japanese": ("JPY", "Japanese Yen", "¥"),
    "chinese": ("CNY", "Chinese Yuan", "¥"),
    "korean": ("KRW", "South Korean Won", "₩"),
    "south korean": ("KRW", "South Korean Won", "₩"),
    "singaporean": ("SGD", "Singapore Dollar", "S$"),
    "emirati": ("AED", "UAE Dirham", "د.إ"),
    "thai": ("THB", "Thai Baht", "฿"),
    "malaysian": ("MYR", "Malaysian Ringgit", "RM"),
    "indonesian": ("IDR", "Indonesian Rupiah", "Rp"),
    "brazilian": ("BRL", "Brazilian Real", "R$"),
    "mexican": ("MXN", "Mexican Peso", "$"),
    "turkish": ("TRY", "Turkish Lira", "₺"),
    "swiss": ("CHF", "Swiss Franc", "CHF"),
    "south african": ("ZAR", "South African Rand", "R"),
    "filipino": ("PHP", "Philippine Peso", "₱"),
    "vietnamese": ("VND", "Vietnamese Dong", "₫"),
    "pakistani": ("PKR", "Pakistani Rupee", "₨"),
    "nepali": ("NPR", "Nepalese Rupee", "₨"),
    "egyptian": ("EGP", "Egyptian Pound", "E£"),
    "israeli": ("ILS", "Israeli Shekel", "₪"),
    "polish": ("PLN", "Polish Zloty", "zł"),
    "czech": ("CZK", "Czech Koruna", "Kč"),
    "hungarian": ("HUF", "Hungarian Forint", "Ft"),
    "swedish": ("SEK", "Swedish Krona", "kr"),
    "norwegian": ("NOK", "Norwegian Krone", "kr"),
    "danish": ("DKK", "Danish Krone", "kr"),
    "new zealander": ("NZD", "New Zealand Dollar", "NZ$"),
}

_DEST_CURRENCY = {
    "japan": {"name": "Japanese Yen", "code": "JPY", "symbol": "¥"},
    "thailand": {"name": "Thai Baht", "code": "THB", "symbol": "฿"},
    "india": {"name": "Indian Rupee", "code": "INR", "symbol": "₹"},
    "usa": {"name": "US Dollar", "code": "USD", "symbol": "$"},
    "uk": {"name": "British Pound", "code": "GBP", "symbol": "£"},
    "australia": {"name": "Australian Dollar", "code": "AUD", "symbol": "A$"},
    "singapore": {"name": "Singapore Dollar", "code": "SGD", "symbol": "S$"},
    "france": {"name": "Euro", "code": "EUR", "symbol": "€"},
    "germany": {"name": "Euro", "code": "EUR", "symbol": "€"},
    "italy": {"name": "Euro", "code": "EUR", "symbol": "€"},
    "spain": {"name": "Euro", "code": "EUR", "symbol": "€"},
    "netherlands": {"name": "Euro", "code": "EUR", "symbol": "€"},
    "greece": {"name": "Euro", "code": "EUR", "symbol": "€"},
    "portugal": {"name": "Euro", "code": "EUR", "symbol": "€"},
    "austria": {"name": "Euro", "code": "EUR", "symbol": "€"},
    "ireland": {"name": "Euro", "code": "EUR", "symbol": "€"},
    "belgium": {"name": "Euro", "code": "EUR", "symbol": "€"},
    "finland": {"name": "Euro", "code": "EUR", "symbol": "€"},
    "croatia": {"name": "Euro", "code": "EUR", "symbol": "€"},
    "uae": {"name": "UAE Dirham", "code": "AED", "symbol": "د.إ"},
    "indonesia": {"name": "Indonesian Rupiah", "code": "IDR", "symbol": "Rp"},
    "malaysia": {"name": "Malaysian Ringgit", "code": "MYR", "symbol": "RM"},
    "china": {"name": "Chinese Yuan", "code": "CNY", "symbol": "¥"},
    "south korea": {"name": "South Korean Won", "code": "KRW", "symbol": "₩"},
    "mexico": {"name": "Mexican Peso", "code": "MXN", "symbol": "$"},
    "brazil": {"name": "Brazilian Real", "code": "BRL", "symbol": "R$"},
    "turkey": {"name": "Turkish Lira", "code": "TRY", "symbol": "₺"},
    "switzerland": {"name": "Swiss Franc", "code": "CHF", "symbol": "CHF"},
    "canada": {"name": "Canadian Dollar", "code": "CAD", "symbol": "C$"},
    "new zealand": {"name": "New Zealand Dollar", "code": "NZD", "symbol": "NZ$"},
    "egypt": {"name": "Egyptian Pound", "code": "EGP", "symbol": "E£"},
    "south africa": {"name": "South African Rand", "code": "ZAR", "symbol": "R"},
    "philippines": {"name": "Philippine Peso", "code": "PHP", "symbol": "₱"},
    "vietnam": {"name": "Vietnamese Dong", "code": "VND", "symbol": "₫"},
    "nepal": {"name": "Nepalese Rupee", "code": "NPR", "symbol": "₨"},
    "maldives": {"name": "Maldivian Rufiyaa", "code": "MVR", "symbol": "Rf"},
    "sri lanka": {"name": "Sri Lankan Rupee", "code": "LKR", "symbol": "₨"},
    "czech republic": {"name": "Czech Koruna", "code": "CZK", "symbol": "Kč"},
    "hungary": {"name": "Hungarian Forint", "code": "HUF", "symbol": "Ft"},
    "poland": {"name": "Polish Zloty", "code": "PLN", "symbol": "zł"},
    "sweden": {"name": "Swedish Krona", "code": "SEK", "symbol": "kr"},
    "norway": {"name": "Norwegian Krone", "code": "NOK", "symbol": "kr"},
    "denmark": {"name": "Danish Krone", "code": "DKK", "symbol": "kr"},
    "russia": {"name": "Russian Ruble", "code": "RUB", "symbol": "₽"},
    "argentina": {"name": "Argentine Peso", "code": "ARS", "symbol": "$"},
    "colombia": {"name": "Colombian Peso", "code": "COP", "symbol": "$"},
    "peru": {"name": "Peruvian Sol", "code": "PEN", "symbol": "S/."},
    "chile": {"name": "Chilean Peso", "code": "CLP", "symbol": "$"},
    "kenya": {"name": "Kenyan Shilling", "code": "KES", "symbol": "KSh"},
    "morocco": {"name": "Moroccan Dirham", "code": "MAD", "symbol": "MAD"},
    "israel": {"name": "Israeli Shekel", "code": "ILS", "symbol": "₪"},
    "jordan": {"name": "Jordanian Dinar", "code": "JOD", "symbol": "JD"},
}

_FOREX_TABLE = {
    "japan": {
        "card_acceptance": {
            "visa_mastercard": "Widely accepted in cities, less so in rural areas and small shops",
            "amex": "Limited to major hotels and department stores",
            "contactless": "Increasingly common at convenience stores and chains",
            "digital_wallets": "Suica/Pasmo IC cards for transit and convenience stores; Apple Pay supported",
            "surcharges": "Some small businesses add 3-5% card surcharge",
        },
        "cash_advice": {
            "cash_dependency": "high",
            "recommendation": "Japan is still heavily cash-based. Always carry ¥10,000-20,000 in cash.",
            "denominations": "¥1,000, ¥5,000, ¥10,000 notes most useful. ¥100 and ¥500 coins for vending machines.",
            "bring_usd_eur": "ATMs offer better rates than bringing cash to exchange.",
        },
        "atm_info": {
            "availability": "7-Eleven and Japan Post ATMs accept foreign cards reliably",
            "networks": "Plus, Cirrus, Visa, Mastercard at 7-Eleven ATMs",
            "withdrawal_limit": "¥100,000 per transaction",
            "fees": "Seven Bank: no local fee. Japan Post: ¥75-110. Your bank may add 1-3%.",
            "best_option": "7-Eleven ATMs (Seven Bank) are the gold standard for foreign travelers",
        },
        "tipping": {
            "expected": False,
            "description": "Tipping is not customary and can be considered rude. Service charges are included.",
        },
        "exchange_locations": [
            {
                "type": "atm",
                "name": "7-Eleven ATMs (Seven Bank)",
                "description": "In every 7-Eleven. Accept most international cards. Available 24/7.",
                "rating": "excellent",
                "fees": "No local fee; your bank may charge 1-3%",
                "tip": "Best option for most travelers.",
            },
            {
                "type": "bank",
                "name": "Japan Post Bank",
                "description": "Post offices nationwide have ATMs accepting foreign cards.",
                "rating": "good",
                "fees": "¥75-110 per withdrawal",
                "tip": "Good backup option, especially in rural areas.",
            },
            {
                "type": "exchange_bureau",
                "name": "Travelex / Airport Exchange",
                "description": "Available at Narita and Haneda airports.",
                "rating": "fair",
                "fees": "Higher spread than ATMs, typically 3-5% worse",
                "tip": "Only exchange small amounts for immediate needs on arrival.",
            },
        ],
        "money_tips": [
            {
                "title": "Always decline Dynamic Currency Conversion (DCC)",
                "body": "If asked to pay in your home currency at a card terminal, always choose JPY. DCC rates are typically 3-7% worse.",
            },
            {
                "title": "Tax-free shopping available",
                "body": "Spend ¥5,000+ at tax-free shops to get the 10% consumption tax refunded. Bring your passport.",
            },
        ],
    },
    "thailand": {
        "card_acceptance": {
            "visa_mastercard": "Accepted at hotels, malls, and larger restaurants. Street food and markets are cash-only.",
            "amex": "Limited to major hotels and upscale establishments",
            "contactless": "Growing in malls and convenience stores",
            "digital_wallets": "Grab Pay used for rides. PromptPay (local) at many shops.",
            "surcharges": "Some places add 2-3% for cards",
        },
        "cash_advice": {
            "cash_dependency": "high",
            "recommendation": "Cash is king for street food, markets, tuk-tuks, and small shops. Carry ฿3,000-5,000.",
            "denominations": "฿100, ฿500, ฿1,000 notes. Keep small bills for street vendors.",
            "bring_usd_eur": "USD and EUR easily exchanged at SuperRich or banks at good rates.",
        },
        "atm_info": {
            "availability": "ATMs everywhere. Bangkok Bank, Kasikorn, and SCB are reliable.",
            "networks": "Plus, Cirrus, Visa, Mastercard widely supported",
            "withdrawal_limit": "฿20,000-30,000 per transaction",
            "fees": "฿220 (~$6) flat fee per foreign withdrawal. Your bank may add more.",
            "best_option": "SuperRich exchange or ATMs inside bank branches",
        },
        "tipping": {
            "expected": True,
            "description": "Not mandatory but appreciated. 20-50 baht for good service, round up taxi fares.",
        },
        "exchange_locations": [
            {
                "type": "exchange_bureau",
                "name": "SuperRich (Green/Orange)",
                "description": "Best exchange rates in Bangkok. Multiple branches.",
                "rating": "excellent",
                "fees": "Near-interbank rates, no commission",
                "tip": "Green SuperRich often has slightly better rates than Orange.",
            },
            {
                "type": "atm",
                "name": "Bank ATMs (Bangkok Bank, Kasikorn)",
                "description": "Available at malls, stations, and on streets.",
                "rating": "good",
                "fees": "฿220 flat fee for foreign cards + your bank's fee",
                "tip": "Withdraw larger amounts to minimize per-transaction fees.",
            },
            {
                "type": "airport",
                "name": "Suvarnabhumi Airport Exchange",
                "description": "Multiple counters in arrivals.",
                "rating": "fair",
                "fees": "Rates 3-5% worse than city exchanges",
                "tip": "Exchange only enough for taxi/transit. Get better rates in the city.",
            },
        ],
        "money_tips": [
            {
                "title": "Use SuperRich for the best rates",
                "body": "SuperRich exchange counters in Bangkok offer near-interbank rates. There are Green and Orange branches — both are excellent.",
            },
            {
                "title": "ATM fees add up fast",
                "body": "Every ATM withdrawal costs ฿220 ($6) plus your bank's fee. Withdraw larger amounts less frequently to save.",
            },
        ],
    },
    "india": {
        "card_acceptance": {
            "visa_mastercard": "Accepted at hotels, malls, and restaurants in cities. Rural areas cash-only.",
            "amex": "Very limited outside premium hotels",
            "contactless": "Growing in metros; UPI QR codes are far more common",
            "digital_wallets": "UPI (PhonePe, Google Pay, Paytm) is ubiquitous. Tourists can now use UPI International.",
            "surcharges": "Some merchants add 1-2% for card payments",
        },
        "cash_advice": {
            "cash_dependency": "medium",
            "recommendation": "UPI is transforming India to cashless, but carry ₹3,000-5,000 for auto-rickshaws and street vendors.",
            "denominations": "₹100, ₹200, ₹500 notes most useful. ₹2,000 notes are being phased out.",
            "bring_usd_eur": "Exchange at licensed money changers (Thomas Cook, BookMyForex) for best rates.",
        },
        "atm_info": {
            "availability": "ATMs abundant in cities (SBI, HDFC, ICICI). Less common in rural areas.",
            "networks": "Visa, Mastercard, Plus, Cirrus",
            "withdrawal_limit": "₹10,000-20,000 per transaction",
            "fees": "₹200-250 per foreign withdrawal + your bank's fee",
            "best_option": "HDFC or ICICI ATMs in malls or bank branches",
        },
        "tipping": {
            "expected": True,
            "description": "10% at restaurants if no service charge. ₹50-100 for hotel staff, ₹20-50 for rickshaw drivers.",
        },
        "exchange_locations": [
            {
                "type": "exchange_bureau",
                "name": "Thomas Cook / BookMyForex",
                "description": "Licensed money changers with competitive rates.",
                "rating": "excellent",
                "fees": "Small commission, much better than airport rates",
                "tip": "BookMyForex lets you lock rates online and pick up cash at partner locations.",
            },
            {
                "type": "atm",
                "name": "HDFC / ICICI Bank ATMs",
                "description": "Major bank ATMs in malls and city centres.",
                "rating": "good",
                "fees": "₹200-250 per withdrawal for foreign cards",
                "tip": "Withdraw at ATMs inside bank branches for safety.",
            },
        ],
        "money_tips": [
            {
                "title": "Try UPI International",
                "body": "India's UPI payment system now supports international visitors via apps like BHIM. Scan QR codes to pay — used everywhere from restaurants to rickshaws.",
            },
            {
                "title": "Bargain at markets",
                "body": "First-quoted prices at bazaars are typically 3-5x the fair price. Negotiate politely and aim for 40-60% off.",
            },
        ],
    },
    "france": {
        "card_acceptance": {
            "visa_mastercard": "Accepted virtually everywhere including small shops and cafés",
            "amex": "Accepted at larger establishments, rejected at many smaller ones",
            "contactless": "Universal — even bakeries and market stalls accept contactless up to €50",
            "digital_wallets": "Apple Pay, Google Pay widely accepted",
            "surcharges": "No surcharges (prohibited by EU law)",
        },
        "cash_advice": {
            "cash_dependency": "low",
            "recommendation": "France is highly card-friendly. Small amount of cash (€50-100) useful for markets and small tips.",
            "denominations": "€5, €10, €20 notes most useful. €50 accepted everywhere.",
            "bring_usd_eur": "If from a non-EUR country, withdraw from ATMs for best rates.",
        },
        "atm_info": {
            "availability": "ATMs at every bank branch, train stations, and airports",
            "networks": "Visa, Mastercard, Cirrus, Plus universally accepted",
            "withdrawal_limit": "€300-500 per transaction",
            "fees": "No local fee at most bank ATMs. Your bank may charge 1-3%.",
            "best_option": "ATMs at major banks (BNP Paribas, Société Générale, Crédit Agricole)",
        },
        "tipping": {
            "expected": False,
            "description": "Service charge (service compris) is included in all restaurant bills. Rounding up or leaving €1-2 for good service is appreciated but not expected.",
        },
        "exchange_locations": [
            {
                "type": "atm",
                "name": "Bank ATMs (BNP Paribas, Société Générale)",
                "description": "Best rates for foreign cards. Available everywhere.",
                "rating": "excellent",
                "fees": "No local fee at most banks",
                "tip": "Use ATMs at bank branches, not standalone ones in tourist areas.",
            },
            {
                "type": "exchange_bureau",
                "name": "Bureau de Change (Travelex, Moneycorp)",
                "description": "Exchange offices on major streets. Convenient but rates are worse.",
                "rating": "fair",
                "fees": "3-7% worse than ATM rates, plus possible commission",
                "tip": "Avoid Champs-Élysées and tourist-area exchanges — worst rates.",
            },
        ],
        "money_tips": [
            {
                "title": "Service is always included",
                "body": "French law requires service compris — the tip is in the bill. No need to calculate a tip percentage.",
            },
            {
                "title": "Contactless is king",
                "body": "Tap-to-pay works almost everywhere in France, even at small bakeries and market stalls. Bring a contactless card.",
            },
        ],
    },
    "uk": {
        "card_acceptance": {
            "visa_mastercard": "Accepted virtually everywhere",
            "amex": "Widely accepted at larger shops and restaurants, less so at small independents",
            "contactless": "Universal — £100 contactless limit",
            "digital_wallets": "Apple Pay, Google Pay accepted almost everywhere",
            "surcharges": "No surcharges (prohibited by UK law)",
        },
        "cash_advice": {
            "cash_dependency": "low",
            "recommendation": "The UK is nearly cashless. Some market stalls and small pubs may prefer cash, but cards work almost everywhere.",
            "denominations": "£5, £10, £20 notes. Scottish and Northern Irish notes are legal but some English shops refuse them.",
            "bring_usd_eur": "Use ATMs for best rates. No need to bring physical currency.",
        },
        "atm_info": {
            "availability": "ATMs everywhere. Look for 'free cash withdrawals' signs.",
            "networks": "Visa, Mastercard, Plus, Cirrus all accepted",
            "withdrawal_limit": "£300-500 per transaction",
            "fees": "Most High Street bank ATMs are free. Avoid ones that charge (they display a fee warning).",
            "best_option": "Free ATMs at Barclays, HSBC, Lloyds, NatWest branches",
        },
        "tipping": {
            "expected": True,
            "description": "10-15% at restaurants (check if service charge is included). Round up taxi fares. £1-2 at pubs for table service.",
        },
        "exchange_locations": [
            {
                "type": "atm",
                "name": "High Street Bank ATMs",
                "description": "Free ATMs at Barclays, HSBC, Lloyds, NatWest.",
                "rating": "excellent",
                "fees": "Free for foreign Visa/Mastercard debit cards (your bank may charge)",
                "tip": "Always choose 'free cash withdrawal' ATMs. Avoid ones in convenience shops.",
            },
        ],
        "money_tips": [
            {
                "title": "Contactless everywhere",
                "body": "The UK is one of the most contactless-friendly countries. Tap your card or phone for payments up to £100.",
            },
            {
                "title": "Check for included service charge",
                "body": "Many London restaurants add 12.5% service charge automatically. Check the bill before adding a tip.",
            },
        ],
    },
    "uae": {
        "card_acceptance": {
            "visa_mastercard": "Accepted everywhere in Dubai and Abu Dhabi",
            "amex": "Widely accepted at malls, hotels, and restaurants",
            "contactless": "Universal in Dubai — very card-friendly city",
            "digital_wallets": "Apple Pay, Samsung Pay widely accepted",
            "surcharges": "No surcharges common",
        },
        "cash_advice": {
            "cash_dependency": "low",
            "recommendation": "Dubai is very card-friendly. Keep AED 200-500 cash for souks, small shops, and tips.",
            "denominations": "AED 50, 100, 200, 500 notes. AED 1 coins for tips.",
            "bring_usd_eur": "USD widely accepted in Dubai. Exchange at malls for good rates.",
        },
        "atm_info": {
            "availability": "ATMs in every mall, hotel, and street corner",
            "networks": "All major networks accepted",
            "withdrawal_limit": "AED 2,000-5,000 per transaction",
            "fees": "Most charge AED 10-15 for foreign cards",
            "best_option": "ATMs inside malls or bank branches",
        },
        "tipping": {
            "expected": True,
            "description": "10-15% at restaurants. AED 5-10 for valet, hotel porters. Taxi drivers: round up.",
        },
        "exchange_locations": [
            {
                "type": "exchange_bureau",
                "name": "Al Ansari Exchange / UAE Exchange",
                "description": "Licensed exchange houses with competitive rates throughout Dubai.",
                "rating": "excellent",
                "fees": "No commission, competitive rates",
                "tip": "Better rates than banks or airport counters. Found in every mall.",
            },
        ],
        "money_tips": [
            {
                "title": "USD is widely accepted",
                "body": "Many Dubai businesses accept US dollars directly, though you'll get a slightly worse exchange rate than using AED.",
            },
            {
                "title": "Souks are cash territory",
                "body": "The Gold Souk and Spice Souk in Deira operate on cash. Bargaining is expected — start at 50% of quoted price.",
            },
        ],
    },
}

_UNIVERSAL_MONEY_TIPS = [
    {
        "title": "Always decline Dynamic Currency Conversion (DCC)",
        "body": "When paying by card abroad, if asked to pay in your home currency, always choose the local currency. DCC rates are typically 3-7% worse than your bank's rate.",
    },
    {
        "title": "Use ATMs inside bank branches",
        "body": "Street-side ATMs are common targets for card skimming. ATMs inside bank branches or shopping malls are safer.",
    },
    {
        "title": "Notify your bank before travelling",
        "body": "Tell your bank your travel dates and destinations to prevent fraud alerts blocking your cards abroad.",
    },
    {
        "title": "Carry a backup payment method",
        "body": "Bring at least 2 cards from different networks (Visa + Mastercard). If one is blocked or lost, you have a backup.",
    },
]


def _resolve_dest_currency(destination: str) -> dict | None:
    key = _match_table_key(destination, _DEST_CURRENCY)
    return _DEST_CURRENCY[key] if key else None


def _get_nat_currency(nationality: str) -> tuple[str, str, str] | None:
    return _NATIONALITY_TO_CURRENCY.get(_normalise_nationality(nationality))


def get_static_forex(request: TravelSearchRequest) -> dict | None:
    """Return instant forex info from lookup tables."""
    local_currency = _resolve_dest_currency(request.destination)
    if not local_currency:
        return None

    # Find destination-specific forex data
    forex_key = _match_table_key(request.destination, _FOREX_TABLE)
    forex_data = _FOREX_TABLE[forex_key] if forex_key else None

    # Build response
    result = {"local_currency": local_currency}

    # Exchange rates placeholder — will say "searching..." since static can't have live rates
    result["exchange_rates"] = [
        {
            "from_currency": "USD",
            "to_currency": local_currency["code"],
            "rate": None,
            "description": f"USD → {local_currency['code']}",
            "trend": "Live rate loading...",
        },
        {
            "from_currency": "EUR",
            "to_currency": local_currency["code"],
            "rate": None,
            "description": f"EUR → {local_currency['code']}",
            "trend": "Live rate loading...",
        },
    ]

    # Add home currency rate placeholder
    home = _get_nat_currency(request.nationality)
    if home and home[0] not in ("USD", "EUR") and home[0] != local_currency["code"]:
        result["exchange_rates"].append(
            {
                "from_currency": home[0],
                "to_currency": local_currency["code"],
                "rate": None,
                "description": f"{home[0]} → {local_currency['code']}",
                "trend": "Live rate loading...",
            }
        )

    if forex_data:
        result["card_acceptance"] = forex_data.get("card_acceptance")
        result["cash_advice"] = forex_data.get("cash_advice")
        result["atm_info"] = forex_data.get("atm_info")
        result["tipping"] = forex_data.get("tipping")
        result["exchange_locations"] = forex_data.get("exchange_locations", [])
        result["money_tips"] = forex_data.get("money_tips", []) + _UNIVERSAL_MONEY_TIPS
    else:
        result["money_tips"] = _UNIVERSAL_MONEY_TIPS

    result["source_urls"] = []
    return result


# ── Transport (Phase-0 static seed) ───────────────────────────────────────────

_TRANSPORT_MODE_KIND = {"train": "rail", "bus": "bus"}  # car/driving needs none


def _nearest_access(place_text: str, kind: str) -> list:
    """Nearest stations of ``kind`` to a place, or [] — never raises, no network."""
    try:
        place = places_db.resolve_place(place_text)
        if not place or place.lat is None or place.lng is None:
            return []
        return places_db.nearest_stations(place.lat, place.lng, kind=kind, limit=2)
    except Exception:  # noqa: BLE001 — the static seed must never break the stream
        return []


def get_static_transport(request: TravelSearchRequest) -> dict:
    """Phase-0 "how to get there" seed: nearest access points per ground mode
    per leg, from the committed station layer. Pure (local place data only,
    no network, never raises). Options are left empty — the AI/live pass fills
    them. ``source: 'static'`` so the frontend shows an honest skeleton at once.
    """
    modes = [m for m in (request.transport_modes or []) if m != "flight"]
    legs_out = []
    for frm, to in leg_points(request):
        access: dict = {}
        for mode in modes:
            kind = _TRANSPORT_MODE_KIND.get(mode)
            if not kind:
                continue  # car/driving: no station access point
            access[mode] = {
                "from": _nearest_access(frm, kind),
                "to": _nearest_access(to, kind),
            }
        legs_out.append({"from": frm, "to": to, "options": [], "access_points": access})
    return {"modes": modes, "legs": legs_out, "notes": "", "source": "static"}
