"""Hard content gate for the walking-tour ``about_ai`` text.

The ``walking_tour_about`` prompt forbids the model from inventing anything a
traveller could check — a time, a schedule, a rating, a free/tip claim, a
language or a place — that is not already in the tour's record. This module
enforces those rules on the output, independently of the prompt, so a
WORD-FORM invented fact (no digits, so the numeric guard misses it) can never
reach the screen. When the output names any banned fact whose wording is not
present in the record, the whole ``about_ai`` is rejected and the provider's
own text is shown instead (always a safe fallback). "When in doubt, reject."

Matching is accent-insensitive and case-insensitive, on word boundaries for
alphabetic scripts (Latin, Devanagari, Bengali) and on substrings for scripts
without spaces (Han, Kana). The term lists carry the English forms (always
applied, since the model may drop English words into any language) plus the
forms of the locale the model was asked in.
"""

from __future__ import annotations

import re
import unicodedata

# Scripts with no reliable word boundaries: match these terms as substrings.
_NO_WORD_BOUNDARY = re.compile(r"[\u3000-\u9fff\uf900-\ufaff\uff00-\uffef]")


# Hyphens of several kinds are folded to spaces so "number-one", "most-visited"
# and "ten-thirty" match the spaced forms.
_HYPHENS = str.maketrans(
    {
        "-": " ",
        "\u2010": " ",
        "\u2011": " ",
        "\u2012": " ",
        "\u2013": " ",
        "\u2014": " ",
        "\u2212": " ",
    }
)


def fold(text: str) -> str:
    """Lowercase, strip diacritics, fold hyphens, collapse whitespace."""
    nfkd = unicodedata.normalize("NFKD", str(text).casefold().translate(_HYPHENS))
    stripped = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", stripped)


def _mentions(folded_haystack: str, term: str) -> bool:
    """Whether ``term`` occurs in the already-folded ``folded_haystack``."""
    needle = fold(term)
    if not needle.strip():
        return False
    if _NO_WORD_BOUNDARY.search(term):
        return needle in folded_haystack
    return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", folded_haystack) is not None


# ── Banned terms, by category. English is always applied; the matching locale's
#    forms are added on top (so a Spanish answer is guarded in Spanish). A term
#    is only a violation when it is NOT also present in the tour's record. ──────

# Clock-time wording (a schedule the record never stated).
_TIME = {
    "en": [
        "o'clock",
        "oclock",
        "a.m.",
        "p.m.",
        "noon",
        "midday",
        "midnight",
        "in the morning",
        "in the afternoon",
        "in the evening",
        "at dawn",
        "at dusk",
        "starts at",
        "begins at",
        "opens at",
        "departs at",
        "leaves at",
        "runs from",
    ],
    "es": [
        "en punto",
        "de la mañana",
        "de la tarde",
        "de la noche",
        "mediodía",
        "medianoche",
        "al amanecer",
        "al atardecer",
        "empieza a las",
        "comienza a las",
        "abre a las",
        "sale a las",
    ],
    "de": [
        "uhr",
        "vormittags",
        "nachmittags",
        "abends",
        "mittags",
        "mitternacht",
        "morgens",
        "beginnt um",
        "startet um",
        "öffnet um",
    ],
    "fr": [
        "du matin",
        "de l'après-midi",
        "de l'apres-midi",
        "du soir",
        "midi",
        "minuit",
        "à l'aube",
        "commence à",
        "débute à",
        "ouvre à",
        "part à",
    ],
    "hi": ["बजे", "सुबह", "दोपहर", "शाम", "सवेरे", "मध्यरात्रि", "दोपहर में"],
    "zh": [
        "点钟",
        "上午",
        "下午",
        "早上",
        "晚上",
        "中午",
        "午夜",
        "开始于",
        "出发时间",
    ],
    "bn": ["টায়", "সকাল", "দুপুর", "বিকাল", "সন্ধ্যা", "মধ্যরাত"],
}

# Weekday / recurrence wording (an operating schedule).
_SCHEDULE = {
    "en": [
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "daily",
        "every day",
        "everyday",
        "weekend",
        "weekends",
        "weekday",
        "weekdays",
        "each day",
    ],
    "es": [
        "lunes",
        "martes",
        "miércoles",
        "jueves",
        "viernes",
        "sábado",
        "domingo",
        "diario",
        "diariamente",
        "todos los días",
        "fin de semana",
        "fines de semana",
        "entre semana",
    ],
    "de": [
        "montag",
        "dienstag",
        "mittwoch",
        "donnerstag",
        "freitag",
        "samstag",
        "sonntag",
        "täglich",
        "jeden tag",
        "wochenende",
        "wochentag",
    ],
    "fr": [
        "lundi",
        "mardi",
        "mercredi",
        "jeudi",
        "vendredi",
        "samedi",
        "dimanche",
        "tous les jours",
        "quotidien",
        "chaque jour",
        "week-end",
        "weekend",
        "en semaine",
    ],
    "hi": [
        "सोमवार",
        "मंगलवार",
        "बुधवार",
        "गुरुवार",
        "शुक्रवार",
        "शनिवार",
        "रविवार",
        "रोज़",
        "रोज",
        "प्रतिदिन",
        "हर दिन",
        "सप्ताहांत",
    ],
    "zh": [
        "周一",
        "周二",
        "周三",
        "周四",
        "周五",
        "周六",
        "周日",
        "星期一",
        "星期二",
        "星期三",
        "星期四",
        "星期五",
        "星期六",
        "星期日",
        "星期天",
        "每天",
        "每日",
        "周末",
        "工作日",
    ],
    "bn": [
        "সোমবার",
        "মঙ্গলবার",
        "বুধবার",
        "বৃহস্পতিবার",
        "শুক্রবার",
        "শনিবার",
        "রবিবার",
        "প্রতিদিন",
        "প্রতিটি দিন",
        "সপ্তাহান্ত",
    ],
}

# Rating / superlative / popularity (a quality claim we cannot verify).
_RATING = {
    "en": [
        "rated",
        "rating",
        "ratings",
        "best",
        "top-rated",
        "top rated",
        "award",
        "award-winning",
        "famous",
        "renowned",
        "acclaimed",
        "celebrated",
        "popular",
        "most popular",
        "highly",
        "five-star",
        "5-star",
        "five star",
        "must-see",
        "must see",
        "world-class",
        "best-loved",
        "best loved",
        "well-loved",
        "beloved",
        "number one",
        "#1",
    ],
    "es": [
        "valorado",
        "valoración",
        "mejor",
        "mejores",
        "premiado",
        "galardonado",
        "famoso",
        "famosa",
        "renombrado",
        "aclamado",
        "célebre",
        "popular",
        "cinco estrellas",
        "imprescindible",
        "más valorado",
        "muy valorado",
    ],
    "de": [
        "bewertet",
        "bewertung",
        "beste",
        "besten",
        "bester",
        "preisgekrönt",
        "berühmt",
        "renommiert",
        "gefeiert",
        "beliebt",
        "beliebteste",
        "fünf sterne",
        "weltbekannt",
        "sehenswürdig",
    ],
    "fr": [
        "noté",
        "note",
        "meilleur",
        "meilleure",
        "meilleurs",
        "primé",
        "célèbre",
        "renommé",
        "acclamé",
        "populaire",
        "cinq étoiles",
        "incontournable",
        "le plus populaire",
        "très bien noté",
    ],
    "hi": [
        "लोकप्रिय",
        "प्रसिद्ध",
        "मशहूर",
        "बेहतरीन",
        "सर्वश्रेष्ठ",
        "सबसे अच्छा",
        "पुरस्कार",
        "रेटिंग",
        "विख्यात",
    ],
    "zh": [
        "评分",
        "评价",
        "最佳",
        "著名",
        "闻名",
        "热门",
        "受欢迎",
        "最受欢迎",
        "获奖",
        "五星",
        "必看",
        "必游",
        "世界级",
        "知名",
    ],
    "bn": [
        "জনপ্রিয়",
        "বিখ্যাত",
        "সেরা",
        "সর্বশ্রেষ্ঠ",
        "পুরস্কার",
        "প্রশংসিত",
        "রেটিং",
        "বিশ্বখ্যাত",
    ],
}

# Explicit free / tip-based claim (a price claim the record never made).
_FREE = {
    "en": [
        "free",
        "tip",
        "tips",
        "tip-based",
        "tip based",
        "pay what you wish",
        "pay-what-you-wish",
        "pay what you want",
        "no charge",
        "gratis",
        "donation",
        "complimentary",
        "at no cost",
    ],
    "es": ["gratis", "gratuito", "gratuita", "propina", "donación", "sin coste"],
    "de": ["kostenlos", "gratis", "trinkgeld", "spende", "umsonst"],
    "fr": ["gratuit", "gratuite", "pourboire", "au chapeau", "don", "sans frais"],
    "hi": ["मुफ़्त", "मुफ्त", "निःशुल्क", "टिप", "दान"],
    "zh": ["免费", "免費", "小费", "小費", "打赏", "捐赠", "无偿"],
    "bn": ["বিনামূল্যে", "ফ্রি", "টিপ", "বকশিশ", "দান"],
}

# Language names (the tour's languages the record never stated). English names
# are always applied; a few localised forms cover the common cases.
_LANGUAGES = {
    "en": [
        "english",
        "spanish",
        "castilian",
        "french",
        "german",
        "italian",
        "portuguese",
        "dutch",
        "catalan",
        "basque",
        "galician",
        "chinese",
        "mandarin",
        "cantonese",
        "japanese",
        "korean",
        "arabic",
        "russian",
        "polish",
        "turkish",
        "greek",
        "hebrew",
        "hindi",
        "bengali",
        "thai",
        "vietnamese",
        "czech",
        "hungarian",
        "swedish",
        "norwegian",
        "danish",
        "finnish",
        "romanian",
        "croatian",
    ],
    "es": [
        "inglés",
        "español",
        "castellano",
        "francés",
        "alemán",
        "italiano",
        "portugués",
        "neerlandés",
        "catalán",
        "chino",
        "japonés",
        "árabe",
        "ruso",
    ],
    "de": [
        "englisch",
        "spanisch",
        "französisch",
        "deutsch",
        "italienisch",
        "portugiesisch",
        "niederländisch",
        "chinesisch",
        "japanisch",
        "arabisch",
        "russisch",
    ],
    "fr": [
        "anglais",
        "espagnol",
        "français",
        "allemand",
        "italien",
        "portugais",
        "néerlandais",
        "catalan",
        "chinois",
        "japonais",
        "arabe",
        "russe",
    ],
    "hi": ["अंग्रेज़ी", "अंग्रेजी", "स्पेनिश", "फ़्रेंच", "फ्रेंच", "जर्मन", "इतालवी", "चीनी", "हिंदी"],
    "zh": [
        "英语",
        "英語",
        "西班牙语",
        "法语",
        "德语",
        "意大利语",
        "葡萄牙语",
        "中文",
        "汉语",
        "日语",
        "阿拉伯语",
    ],
    "bn": ["ইংরেজি", "স্প্যানিশ", "ফরাসি", "জার্মান", "ইতালীয়", "চীনা", "আরবি"],
}

# Guide-identity wording (an invented named guide).
_GUIDE = {
    "en": [
        "your guide",
        "our guide",
        "guide named",
        "guide called",
        "led by a guide named",
        "led by",
        "guided by",
        "with your guide",
        "with our guide",
        "with a local guide",
        "your local guide",
        "led by a local",
    ],
    "es": ["tu guía", "su guía", "guía llamado", "guía llamada"],
    "de": ["dein guide", "ihr guide", "guide namens"],
    "fr": ["votre guide", "guide nommé", "guide appelé"],
    "hi": ["आपका गाइड", "गाइड नाम"],
    "zh": ["您的导游", "你的导游", "名叫"],
    "bn": ["আপনার গাইড", "গাইড নামে"],
}

# Meeting / gathering-point wording. Only banned when the record states NO
# meeting point (otherwise the model is allowed to restate the real one).
_MEETING = {
    "en": [
        "meeting point",
        "meet at",
        "meet outside",
        "meet in front",
        "meet by",
        "meet near",
        "gather at",
        "gathers at",
        "gathers by",
        "gather by",
        "gathers outside",
        "gathers in front",
        "assemble at",
        "assembles at",
        "departs from",
        "starts outside",
        "starts in front",
        "starts by",
        "begins outside",
        "begins in front",
        "set off from",
        "sets off from",
        "in front of the",
        "by the fountain",
        "by the statue",
    ],
    "es": [
        "punto de encuentro",
        "nos reunimos",
        "se reúne",
        "quedamos en",
        "frente a",
        "junto a la fuente",
        "sale de",
    ],
    "de": [
        "treffpunkt",
        "wir treffen uns",
        "trifft sich",
        "vor dem",
        "am brunnen",
        "startet vor",
    ],
    "fr": [
        "point de rencontre",
        "rendez-vous",
        "nous nous retrouvons",
        "devant le",
        "devant la",
        "près de la fontaine",
        "part de",
    ],
    "hi": ["मिलन स्थल", "मिलते हैं", "के सामने", "फव्वारे के पास"],
    "zh": ["集合地点", "集合点", "集合于", "在…前", "喷泉旁"],
    "bn": ["মিলনস্থল", "জড়ো হই", "সামনে", "ফোয়ারার কাছে"],
}

_CATEGORIES = (_TIME, _SCHEDULE, _RATING, _FREE, _LANGUAGES, _GUIDE)

# Second-pass English hardening (B1–B5, M-A, M-B). Kept here as explicit
# augmentations so the forms above stay readable; all are matched the same way
# (hyphens folded to spaces, so "most-visited" / "number-one" match too).
_TIME["en"] += [
    # "half past" / "quarter past" / "quarter to" are matched by _WORD_CLOCK_RE
    # (they need a following hour), so a landmark like "Gothic Quarter to life"
    # is not mistaken for a time.
    "first thing",
    "mid morning",
    "mid afternoon",
    "each morning",
    "every morning",
    "each afternoon",
    "every afternoon",
    "each evening",
    "every evening",
    "at night",
    "after dark",
    "before dawn",
    "at sunrise",
    "at sunset",
    "sets off at",
    "sets off each",
    "departs each",
    "runs every",
    "runs until",
]
_SCHEDULE["en"] += [
    "weekly",
    "biweekly",
    "bi weekly",
    "fortnightly",
    "monthly",
    "twice weekly",
    "twice a week",
    "three times a week",
    "mon",
    "tue",
    "tues",
    "wed",
    "weds",
    "thu",
    "thur",
    "thurs",
    "fri",
]
_RATING["en"] += [
    "iconic",
    "legendary",
    "unmissable",
    "favourite",
    "favorite",
    "most visited",
    "most famous",
    "top pick",
    "number one",
]
_FREE["en"] += [
    "donations",
    "on the house",
    "no cost",
    "free of charge",
]
_MEETING["en"] += [
    "meeting spot",
    "starting point is",
    "meet up",
    "gather in",
    "assemble in",
    "convene",
    "rendezvous",
]
_LANGUAGES["en"] += [
    "flemish",
    "ukrainian",
    "slovak",
    "slovenian",
    "serbian",
    "bulgarian",
    "persian",
    "farsi",
    "indonesian",
    "malay",
    "tagalog",
    "filipino",
    "welsh",
    "irish",
    "gaelic",
    "icelandic",
    "estonian",
    "latvian",
    "lithuanian",
]


# ── Geography: a known-place gate. Each entry is one place with its surface
#    forms across scripts. The record's own place(s) are recognised by any of
#    their forms appearing in the record, and are always allowed; any OTHER
#    known place that appears in the model's text is a violation (e.g. "Madrid"
#    in a Barcelona record). A place the list does not know is ignored (the
#    model is told not to add places; this only catches the plainly wrong). ───

# (canonical, [surface forms incl. en/es/fr/de/pt spellings and zh/hi/bn]).
_PLACES: tuple[tuple[str, ...], ...] = (
    # Cities (ambiguous everyday-word names like Nice, Split, Bath are omitted
    # on purpose so ordinary prose is never flagged).
    ("barcelona", "barcelona", "巴塞罗那", "बार्सिलोना", "বার্সেলোনা"),
    ("madrid", "madrid", "马德里", "मैड्रिड", "মাদ্রিদ"),
    ("seville", "seville", "sevilla", "塞维利亚"),
    ("valencia", "valencia", "瓦伦西亚"),
    ("granada", "granada"),
    ("lisbon", "lisbon", "lisboa", "lisbonne", "lissabon", "里斯本", "লিসবন"),
    ("porto", "porto", "oporto"),
    ("paris", "paris", "parís", "巴黎", "पेरिस", "প্যারিস"),
    ("london", "london", "londres", "londra", "伦敦", "लंदन", "লন্ডন"),
    ("rome", "rome", "roma", "rom", "罗马", "रोम", "রোম"),
    ("venice", "venice", "venezia", "venise", "venedig", "venecia", "威尼斯"),
    ("florence", "florence", "firenze", "florenz", "florencia", "佛罗伦萨"),
    ("milan", "milan", "milano", "mailand", "milán", "米兰"),
    ("naples", "naples", "napoli", "neapel", "nápoles"),
    ("berlin", "berlin", "berlín", "柏林", "बर्लिन", "বার্লিন"),
    ("munich", "munich", "münchen", "munchen", "monaco di baviera", "慕尼黑"),
    ("amsterdam", "amsterdam", "阿姆斯特丹", "আমস্টারডাম"),
    ("vienna", "vienna", "wien", "viena", "维也纳"),
    ("prague", "prague", "praha", "prag", "praga", "布拉格"),
    ("budapest", "budapest", "布达佩斯"),
    ("athens", "athens", "atenas", "athen", "athènes", "雅典"),
    ("istanbul", "istanbul", "estambul", "伊斯坦布尔", "ইস্তাম্বুল"),
    ("dublin", "dublin", "dublín", "都柏林"),
    ("edinburgh", "edinburgh", "edimburgo", "爱丁堡"),
    ("brussels", "brussels", "bruxelles", "brüssel", "bruselas", "布鲁塞尔"),
    ("copenhagen", "copenhagen", "københavn", "copenhague", "kopenhagen"),
    ("stockholm", "stockholm", "estocolmo", "斯德哥尔摩"),
    ("warsaw", "warsaw", "warszawa", "varsovia", "varsovie", "华沙"),
    ("krakow", "krakow", "kraków", "cracovia", "克拉科夫"),
    ("moscow", "moscow", "moscú", "moscou", "moskau", "莫斯科"),
    ("new york", "new york", "nueva york", "纽约", "নিউ ইয়র্ক"),
    ("tokyo", "tokyo", "tokio", "東京", "东京", "टोक्यो", "টোকিও"),
    ("kyoto", "kyoto", "kioto", "京都"),
    ("osaka", "osaka", "大阪"),
    ("beijing", "beijing", "pekín", "pékin", "北京", "বেইজিং"),
    ("shanghai", "shanghai", "shanghái", "上海"),
    ("bangkok", "bangkok", "曼谷", "ব্যাংকক"),
    ("singapore", "singapore", "singapur", "singapour", "新加坡"),
    ("dubai", "dubai", "dubái", "迪拜", "দুবাই"),
    ("delhi", "delhi", "delhi", "德里", "দিল্লি"),
    ("mumbai", "mumbai", "孟买", "মুম্বাই"),
    ("sydney", "sydney", "sídney", "悉尼", "সিডনি"),
    ("cairo", "cairo", "el cairo", "le caire", "kairo", "开罗"),
    ("marrakech", "marrakech", "marrakesh"),
    ("mexico city", "mexico city", "ciudad de méxico"),
    ("rio de janeiro", "rio de janeiro", "río de janeiro"),
    ("buenos aires", "buenos aires"),
    ("san francisco", "san francisco"),
    ("los angeles", "los angeles", "los ángeles"),
    ("chicago", "chicago", "芝加哥"),
    ("toronto", "toronto", "多伦多"),
    ("montreal", "montreal", "montréal"),
    # Countries.
    ("spain", "spain", "españa", "espagne", "spanien", "西班牙", "স্পেন"),
    ("portugal", "portugal", "葡萄牙", "পর্তুগাল"),
    ("france", "france", "francia", "frankreich", "frança", "法国", "ফ্রান্স"),
    ("italy", "italy", "italia", "italie", "italien", "意大利", "ইতালি"),
    ("germany", "germany", "alemania", "allemagne", "deutschland", "德国"),
    ("netherlands", "netherlands", "países bajos", "holanda", "holland"),
    ("belgium", "belgium", "bélgica", "belgique", "belgien"),
    ("austria", "austria", "autriche", "österreich", "奥地利"),
    ("switzerland", "switzerland", "suiza", "suisse", "schweiz", "瑞士"),
    ("greece", "greece", "grecia", "grèce", "griechenland", "希腊"),
    ("czechia", "czechia", "czech republic", "república checa", "tschechien"),
    ("hungary", "hungary", "hungría", "hongrie", "ungarn"),
    ("poland", "poland", "polonia", "pologne", "polen", "波兰"),
    ("turkey", "turkey", "turquía", "turquie", "türkei", "土耳其"),
    ("ireland", "ireland", "irlanda", "irlande", "irland"),
    ("england", "england", "inglaterra", "angleterre"),
    ("scotland", "scotland", "escocia", "écosse", "schottland"),
    ("japan", "japan", "japón", "japon", "日本", "জাপান"),
    ("china", "china", "chine", "中国", "চীন"),
    ("india", "india", "inde", "indien", "印度", "ভারত"),
    ("thailand", "thailand", "tailandia", "thaïlande", "泰国"),
    ("egypt", "egypt", "egipto", "égypte", "ägypten", "埃及"),
    ("morocco", "morocco", "marruecos", "maroc", "marokko"),
    ("mexico", "mexico", "méxico", "mexique", "墨西哥"),
    ("brazil", "brazil", "brasil", "brésil", "brasilien", "巴西"),
    ("argentina", "argentina", "argentine", "阿根廷"),
    ("united states", "united states", "estados unidos", "états-unis", "usa"),
    ("canada", "canada", "canadá", "加拿大"),
    ("australia", "australia", "australie", "australien", "澳大利亚"),
)


def _localised(category: dict, locale: str | None) -> list[str]:
    """A category's English terms (always) plus the terms of ``locale``."""
    loc = (locale or "en").split("-")[0].lower()
    terms = list(category["en"])
    if loc != "en" and loc in category:
        terms += category[loc]
    return terms


def _place_forms(entry: tuple[str, ...]) -> list[str]:
    return list(entry[1:])


# Word-number and phrased clock times (B1), e.g. "ten o'clock", "half past
# nine", "ten thirty", "nine am". Run against the folded text (hyphens already
# spaces). Bare number words are NOT banned — only when paired with a clock unit.
_NUMBER_WORD = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
_WORD_CLOCK_RE = re.compile(
    rf"\b{_NUMBER_WORD}\s+(?:o'?clock|thirty|fifteen|forty five|am|pm)\b"
    rf"|\b(?:half|quarter)\s+(?:past|to)\s+"
    rf"(?:{_NUMBER_WORD}|the hour|noon|midday|midnight)\b"
)

# Connectors that may sit inside a proper-noun phrase (articles / genitives).
# "and"/"&"/commas are NOT connectors — they separate two names.
_CONNECTORS = frozenset(
    "of the de la del le les du des van von da do dos al el e".split()
)
_UPPER_RE = re.compile(r"[A-Z\u00c0-\u00dd\u0100-\u017f]")
_SENTENCE_SPLIT_RE = re.compile(r"[.!?؟。！？\n]+")
_STRIP = "\"'“”‘’«»(),;:.!?¿¡"


def _is_capitalized(token: str) -> bool:
    """A word whose first cased letter is uppercase (so "Barcelona's" counts)."""
    t = token.lstrip(_STRIP)
    return bool(t) and bool(_UPPER_RE.match(t[0]))


# Words that follow "guide" but are not a guide's name.
_GUIDE_STOP = frozenset(
    "your our the a an local city tour walking history expert friendly "
    "knowledgeable my his her their this that who will to and of in on native "
    "professional licensed official certified".split()
)


def _named_guide(about: str, folded_record: str) -> str | None:
    """A capitalized name immediately after "guide" (e.g. "guide Maria") that is
    not in the record — an invented guide (B2)."""
    tokens = about.split()
    for k, tok in enumerate(tokens[:-1]):
        if fold(tok.strip(_STRIP)) != "guide":
            continue
        nxt = tokens[k + 1]
        if not _is_capitalized(nxt):
            continue
        name = fold(nxt.strip(_STRIP))
        if len(name) >= 2 and name not in _GUIDE_STOP and name not in folded_record:
            return name
    return None


def _proper_noun_violation(
    about: str, folded_record: str, home_forms: list[str]
) -> str | None:
    """B6/B7 structural gate: a multi-word Capitalized proper-noun phrase (a
    candidate place or landmark) that is neither present in the record nor the
    record's own city. Conservative by design — some over-block is accepted —
    and only for cased scripts (Latin, etc.); CJK/Indic have no case, so this
    gate does not apply there.
    """
    for sentence in _SENTENCE_SPLIT_RE.split(about):
        tokens = sentence.split()
        if len(tokens) < 2:
            continue
        # Drop the sentence-initial word (capitalized by grammar, not because
        # it is a proper noun) to avoid flagging "Explore the ...".
        tokens = tokens[1:]
        i = 0
        while i < len(tokens):
            if not _is_capitalized(tokens[i]):
                i += 1
                continue
            run: list[str] = []
            caps = 0
            j = i
            while j < len(tokens):
                tok = tokens[j]
                if _is_capitalized(tok):
                    run.append(tok)
                    caps += 1
                elif fold(tok.strip(_STRIP)) in _CONNECTORS:
                    run.append(tok)
                else:
                    break
                j += 1
            while run and fold(run[-1].strip(_STRIP)) in _CONNECTORS:
                run.pop()
            if caps >= 2 and len(run) >= 2:
                phrase = fold(" ".join(run).strip(_STRIP))
                if (
                    phrase
                    and phrase not in folded_record
                    and not any(h and h in phrase for h in home_forms)
                ):
                    return phrase
            i = max(j, i + 1)
    return None


def check(
    about: str,
    record_text: str,
    locale: str | None = None,
    allow_meeting: bool = False,
) -> str | None:
    """The reason the text must be rejected, or None when it is safe to show.

    ``record_text`` is everything the record holds (the facts the model was
    allowed to use). A banned term or a known place is a violation only when it
    is NOT also present in the record — a time, language or place that IS in the
    record is allowed through.
    """
    folded_about = fold(about)
    folded_record = fold(record_text)

    categories = list(_CATEGORIES)
    if not allow_meeting:
        categories.append(_MEETING)
    for category in categories:
        for term in _localised(category, locale):
            if _mentions(folded_about, term) and not _mentions(folded_record, term):
                return f"invented fact: {term.strip()!r}"

    # B1: word-number / phrased clock times (unless the same wording is in the
    # record). Digit times are caught by the caller's numeric guard.
    for m in _WORD_CLOCK_RE.finditer(folded_about):
        if m.group(0) not in folded_record:
            return f"invented time: {m.group(0)!r}"

    # B2: a named guide — "guide" next to a capitalized token not in the record.
    guide_name = _named_guide(about, folded_record)
    if guide_name:
        return f"invented guide: {guide_name!r}"

    # Geography: which known places are the record's own (allowed), and which
    # other known place the model named (rejected).
    home = [
        entry
        for entry in _PLACES
        if any(_mentions(folded_record, f) for f in _place_forms(entry))
    ]
    home_set = {entry[0] for entry in home}
    for entry in _PLACES:
        if entry[0] in home_set:
            continue
        for form in _place_forms(entry):
            if _mentions(folded_about, form):
                return f"wrong place: {entry[0]!r}"

    # B6/B7: any OTHER multi-word proper-noun phrase (candidate stop/landmark).
    home_forms = [fold(f) for entry in home for f in _place_forms(entry)]
    phrase = _proper_noun_violation(about, folded_record, home_forms)
    if phrase:
        return f"invented place/landmark: {phrase!r}"
    return None
