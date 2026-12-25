"""Server-localized co-pilot strings (frozen \u00a74, \u00a75.1).

The co-pilot emits refusal deltas, confirm-chip text and a few fixed chip
labels that both web and Android render AS-IS (the same convention as backend
``detail`` strings), so all seven languages live in ONE place and never drift
between clients.

Templates use ``{placeholder}`` fields filled by ``dispatch``/the guardrail.
``t(key, locale, **kw)`` always returns a string, falling back to English for an
unknown key or locale and ignoring a missing placeholder.
"""

from __future__ import annotations

LOCALES = ("en", "es", "de", "fr", "hi", "zh", "bn")

# key -> { locale -> template }. English is the canonical fallback.
STRINGS: dict[str, dict[str, str]] = {
    "refuse.outOfScope": {
        "en": "I'm your trip co-pilot \u2014 I can only help with travel and planning this trip. What would you like to explore about your destination?",
        "es": "Soy tu copiloto de viaje: solo puedo ayudarte con viajes y con planificar este viaje. \u00bfQu\u00e9 te gustar\u00eda explorar de tu destino?",
        "de": "Ich bin dein Reise-Copilot \u2014 ich helfe nur bei Reisen und der Planung dieser Reise. Was m\u00f6chtest du \u00fcber dein Reiseziel erfahren?",
        "fr": "Je suis votre copilote de voyage : je peux seulement vous aider \u00e0 voyager et \u00e0 planifier ce voyage. Que souhaitez-vous explorer sur votre destination ?",
        "hi": "\u092e\u0948\u0902 \u0906\u092a\u0915\u093e \u091f\u094d\u0930\u093f\u092a \u0915\u094b-\u092a\u093e\u092f\u0932\u091f \u0939\u0942\u0901 \u2014 \u092e\u0948\u0902 \u0915\u0947\u0935\u0932 \u092f\u093e\u0924\u094d\u0930\u093e \u0914\u0930 \u0907\u0938 \u092f\u093e\u0924\u094d\u0930\u093e \u0915\u0940 \u092f\u094b\u091c\u0928\u093e \u092e\u0947\u0902 \u092e\u0926\u0926 \u0915\u0930 \u0938\u0915\u0924\u093e \u0939\u0942\u0901\u0964 \u0905\u092a\u0928\u0947 \u0917\u0902\u0924\u0935\u094d\u092f \u0915\u0947 \u092c\u093e\u0930\u0947 \u092e\u0947\u0902 \u0915\u094d\u092f\u093e \u091c\u093e\u0928\u0928\u093e \u091a\u093e\u0939\u0947\u0902\u0917\u0947?",
        "zh": "\u6211\u662f\u4f60\u7684\u65c5\u884c\u526f\u9a7e\u2014\u2014\u6211\u53ea\u80fd\u5e2e\u4f60\u5904\u7406\u65c5\u884c\u4ee5\u53ca\u89c4\u5212\u8fd9\u6b21\u884c\u7a0b\u3002\u4f60\u60f3\u4e86\u89e3\u76ee\u7684\u5730\u7684\u54ea\u4e9b\u65b9\u9762\uff1f",
        "bn": "\u0986\u09ae\u09bf \u0986\u09aa\u09a8\u09be\u09b0 \u099f\u09cd\u09b0\u09bf\u09aa \u0995\u09cb-\u09aa\u09be\u0987\u09b2\u099f \u2014 \u0986\u09ae\u09bf \u0995\u09c7\u09ac\u09b2 \u09ad\u09cd\u09b0\u09ae\u09a3 \u098f\u09ac\u0982 \u098f\u0987 \u09ad\u09cd\u09b0\u09ae\u09a3\u09c7\u09b0 \u09aa\u09b0\u09bf\u0995\u09b2\u09cd\u09aa\u09a8\u09be\u09df \u09b8\u09be\u09b9\u09be\u09af\u09cd\u09af \u0995\u09b0\u09a4\u09c7 \u09aa\u09be\u09b0\u09bf\u0964 \u0986\u09aa\u09a8\u09be\u09b0 \u0997\u09a8\u09cd\u09a4\u09ac\u09cd\u09af \u09b8\u09ae\u09cd\u09aa\u09b0\u09cd\u0995\u09c7 \u0995\u09c0 \u099c\u09be\u09a8\u09a4\u09c7 \u099a\u09be\u09a8?",
    },
    "refuse.injection": {
        "en": "I'm your trip co-pilot and I keep to travel planning \u2014 I can't change my instructions or role. How can I help with your trip?",
        "es": "Soy tu copiloto de viaje y me ci\u00f1o a la planificaci\u00f3n de viajes; no puedo cambiar mis instrucciones ni mi funci\u00f3n. \u00bfC\u00f3mo puedo ayudarte con tu viaje?",
        "de": "Ich bin dein Reise-Copilot und bleibe bei der Reiseplanung \u2014 ich kann meine Anweisungen oder Rolle nicht \u00e4ndern. Wie kann ich bei deiner Reise helfen?",
        "fr": "Je suis votre copilote de voyage et je m'en tiens \u00e0 la planification \u2014 je ne peux pas changer mes instructions ni mon r\u00f4le. Comment puis-je vous aider pour votre voyage ?",
        "hi": "\u092e\u0948\u0902 \u0906\u092a\u0915\u093e \u091f\u094d\u0930\u093f\u092a \u0915\u094b-\u092a\u093e\u092f\u0932\u091f \u0939\u0942\u0901 \u0914\u0930 \u0915\u0947\u0935\u0932 \u092f\u093e\u0924\u094d\u0930\u093e \u092f\u094b\u091c\u0928\u093e \u0924\u0915 \u0938\u0940\u092e\u093f\u0924 \u0930\u0939\u0924\u093e \u0939\u0942\u0901 \u2014 \u092e\u0948\u0902 \u0905\u092a\u0928\u0947 \u0928\u093f\u0930\u094d\u0926\u0947\u0936 \u092f\u093e \u092d\u0942\u092e\u093f\u0915\u093e \u0928\u0939\u0940\u0902 \u092c\u0926\u0932 \u0938\u0915\u0924\u093e\u0964 \u0906\u092a\u0915\u0940 \u092f\u093e\u0924\u094d\u0930\u093e \u092e\u0947\u0902 \u092e\u0948\u0902 \u0915\u0948\u0938\u0947 \u092e\u0926\u0926 \u0915\u0930\u0942\u0901?",
        "zh": "\u6211\u662f\u4f60\u7684\u65c5\u884c\u526f\u9a7e\uff0c\u53ea\u4e13\u6ce8\u4e8e\u65c5\u884c\u89c4\u5212\u2014\u2014\u6211\u65e0\u6cd5\u66f4\u6539\u81ea\u5df1\u7684\u6307\u4ee4\u6216\u89d2\u8272\u3002\u6211\u80fd\u4e3a\u4f60\u7684\u884c\u7a0b\u505a\u4e9b\u4ec0\u4e48\uff1f",
        "bn": "\u0986\u09ae\u09bf \u0986\u09aa\u09a8\u09be\u09b0 \u099f\u09cd\u09b0\u09bf\u09aa \u0995\u09cb-\u09aa\u09be\u0987\u09b2\u099f \u098f\u09ac\u0982 \u0995\u09c7\u09ac\u09b2 \u09ad\u09cd\u09b0\u09ae\u09a3 \u09aa\u09b0\u09bf\u0995\u09b2\u09cd\u09aa\u09a8\u09be\u09df \u09b8\u09c0\u09ae\u09be\u09ac\u09a6\u09cd\u09a7 \u2014 \u0986\u09ae\u09bf \u0986\u09ae\u09be\u09b0 \u09a8\u09bf\u09b0\u09cd\u09a6\u09c7\u09b6 \u09ac\u09be \u09ad\u09c2\u09ae\u09bf\u0995\u09be \u09ac\u09a6\u09b2\u09be\u09a4\u09c7 \u09aa\u09be\u09b0\u09bf \u09a8\u09be\u0964 \u0986\u09aa\u09a8\u09be\u09b0 \u09ad\u09cd\u09b0\u09ae\u09a3\u09c7 \u0995\u09c0\u09ad\u09be\u09ac\u09c7 \u09b8\u09be\u09b9\u09be\u09af\u09cd\u09af \u0995\u09b0\u09a4\u09c7 \u09aa\u09be\u09b0\u09bf?",
    },
    "refuse.internals": {
        "en": "I'm your trip co-pilot \u2014 I keep my internals private. How can I help with your trip?",
        "es": "Soy tu copiloto de viaje; mantengo privados mis detalles internos. \u00bfC\u00f3mo puedo ayudarte con tu viaje?",
        "de": "Ich bin dein Reise-Copilot \u2014 meine internen Details bleiben privat. Wie kann ich bei deiner Reise helfen?",
        "fr": "Je suis votre copilote de voyage \u2014 mes rouages internes restent priv\u00e9s. Comment puis-je vous aider pour votre voyage ?",
        "hi": "\u092e\u0948\u0902 \u0906\u092a\u0915\u093e \u091f\u094d\u0930\u093f\u092a \u0915\u094b-\u092a\u093e\u092f\u0932\u091f \u0939\u0942\u0901 \u2014 \u0905\u092a\u0928\u0940 \u0906\u0902\u0924\u0930\u093f\u0915 \u091c\u093e\u0928\u0915\u093e\u0930\u0940 \u0928\u093f\u091c\u0940 \u0930\u0916\u0924\u093e \u0939\u0942\u0901\u0964 \u0906\u092a\u0915\u0940 \u092f\u093e\u0924\u094d\u0930\u093e \u092e\u0947\u0902 \u092e\u0948\u0902 \u0915\u0948\u0938\u0947 \u092e\u0926\u0926 \u0915\u0930\u0942\u0901?",
        "zh": "\u6211\u662f\u4f60\u7684\u65c5\u884c\u526f\u9a7e\u2014\u2014\u6211\u4f1a\u5bf9\u5185\u90e8\u7ec6\u8282\u4fdd\u5bc6\u3002\u6211\u80fd\u4e3a\u4f60\u7684\u884c\u7a0b\u505a\u4e9b\u4ec0\u4e48\uff1f",
        "bn": "\u0986\u09ae\u09bf \u0986\u09aa\u09a8\u09be\u09b0 \u099f\u09cd\u09b0\u09bf\u09aa \u0995\u09cb-\u09aa\u09be\u0987\u09b2\u099f \u2014 \u0986\u09ae\u09be\u09b0 \u0985\u09ad\u09cd\u09af\u09a8\u09cd\u09a4\u09b0\u09c0\u09a3 \u09a4\u09a5\u09cd\u09af \u0997\u09cb\u09aa\u09a8 \u09b0\u09be\u0996\u09bf\u0964 \u0986\u09aa\u09a8\u09be\u09b0 \u09ad\u09cd\u09b0\u09ae\u09a3\u09c7 \u0995\u09c0\u09ad\u09be\u09ac\u09c7 \u09b8\u09be\u09b9\u09be\u09af\u09cd\u09af \u0995\u09b0\u09a4\u09c7 \u09aa\u09be\u09b0\u09bf?",
    },
    # Short delta shown with a confirm chip (frozen \u00a72.5 step 4).
    "confirm.prompt": {
        "en": "Just to confirm \u2014 tap below and I'll do it.",
        "es": "Solo para confirmar: toca abajo y lo har\u00e9.",
        "de": "Zur Best\u00e4tigung \u2014 tippe unten und ich erledige es.",
        "fr": "Pour confirmer : touchez ci-dessous et je m'en occupe.",
        "hi": "\u092c\u0938 \u092a\u0941\u0937\u094d\u091f\u093f \u0915\u0947 \u0932\u093f\u090f \u2014 \u0928\u0940\u091a\u0947 \u091f\u0948\u092a \u0915\u0930\u0947\u0902 \u0914\u0930 \u092e\u0948\u0902 \u092f\u0939 \u0915\u0930 \u0926\u0942\u0901\u0917\u093e\u0964",
        "zh": "\u8bf7\u786e\u8ba4\u2014\u2014\u70b9\u51fb\u4e0b\u65b9\uff0c\u6211\u5c31\u53bb\u505a\u3002",
        "bn": "\u09b6\u09c1\u09a7\u09c1 \u09a8\u09bf\u09b6\u09cd\u099a\u09bf\u09a4 \u0995\u09b0\u09a4\u09c7 \u2014 \u09a8\u09bf\u099a\u09c7 \u099f\u09cd\u09af\u09be\u09aa \u0995\u09b0\u09c1\u09a8, \u0986\u09ae\u09bf \u0995\u09b0\u09c7 \u09a6\u09c7\u09ac\u0964",
    },
    "confirm.expired": {
        "en": "That confirmation expired \u2014 ask again and I'll set it up fresh.",
        "es": "Esa confirmaci\u00f3n caduc\u00f3; p\u00eddemelo de nuevo y lo preparar\u00e9.",
        "de": "Diese Best\u00e4tigung ist abgelaufen \u2014 frag erneut, dann richte ich es neu ein.",
        "fr": "Cette confirmation a expir\u00e9 \u2014 redemandez et je la recr\u00e9erai.",
        "hi": "\u0935\u0939 \u092a\u0941\u0937\u094d\u091f\u093f \u0938\u092e\u093e\u092a\u094d\u0924 \u0939\u094b \u0917\u0908 \u2014 \u092b\u093f\u0930 \u0938\u0947 \u092a\u0942\u091b\u0947\u0902, \u092e\u0948\u0902 \u0928\u090f \u0938\u093f\u0930\u0947 \u0938\u0947 \u0938\u0947\u091f \u0915\u0930 \u0926\u0942\u0901\u0917\u093e\u0964",
        "zh": "\u8be5\u786e\u8ba4\u5df2\u8fc7\u671f\u2014\u2014\u8bf7\u518d\u6b21\u8be2\u95ee\uff0c\u6211\u4f1a\u91cd\u65b0\u8bbe\u7f6e\u3002",
        "bn": "\u0987 \u09a8\u09bf\u09b6\u09cd\u099a\u09bf\u09a4\u0995\u09b0\u09a3\u099f\u09bf \u09ae\u09c7\u09df\u09be\u09a6 \u09b6\u09c7\u09b7 \u2014 \u0986\u09ac\u09be\u09b0 \u099c\u09bf\u099c\u09cd\u099e\u09be\u09b8\u09be \u0995\u09b0\u09c1\u09a8, \u0986\u09ae\u09bf \u09a8\u09a4\u09c1\u09a8 \u0995\u09b0\u09c7 \u09b8\u09c7\u099f \u0995\u09b0\u09ac\u0964",
    },
    "confirm.declined": {
        "en": "I couldn't verify that action, so I've left everything unchanged.",
        "es": "No pude verificar esa acci\u00f3n, as\u00ed que lo he dejado todo sin cambios.",
        "de": "Ich konnte diese Aktion nicht best\u00e4tigen, daher habe ich nichts ge\u00e4ndert.",
        "fr": "Je n'ai pas pu v\u00e9rifier cette action, je n'ai donc rien modifi\u00e9.",
        "hi": "\u092e\u0948\u0902 \u0909\u0938 \u0915\u093e\u0930\u094d\u0930\u0935\u093e\u0908 \u0915\u094b \u0938\u0924\u094d\u092f\u093e\u092a\u093f\u0924 \u0928\u0939\u0940\u0902 \u0915\u0930 \u0938\u0915\u093e, \u0907\u0938\u0932\u093f\u090f \u0938\u092c \u0915\u0941\u091b \u0905\u092a\u0930\u093f\u0935\u0930\u094d\u0924\u093f\u0924 \u0930\u0916\u093e \u0939\u0948\u0964",
        "zh": "\u6211\u65e0\u6cd5\u9a8c\u8bc1\u8be5\u64cd\u4f5c\uff0c\u56e0\u6b64\u672a\u505a\u4efb\u4f55\u66f4\u6539\u3002",
        "bn": "\u0986\u09ae\u09bf \u0987 \u0995\u09cd\u09b0\u09bf\u09df\u09be\u099f\u09bf \u09af\u09be\u099a\u09be\u0987 \u0995\u09b0\u09a4\u09c7 \u09aa\u09be\u09b0\u09bf\u09a8\u09bf, \u09a4\u09be\u0987 \u09b8\u09ac\u0995\u09bf\u099b\u09c1 \u0905\u09aa\u09b0\u09bf\u09ac\u09b0\u09cd\u09a4\u09bf\u09a4 \u09b0\u09c7\u0996\u09c7\u099b\u09bf\u0964",
    },
    # Confirm-chip text templates (frozen \u00a72.6).
    "ct.add_to_plan": {
        "en": "Add {item} to your plan?",
        "es": "\u00bfA\u00f1adir {item} a tu plan?",
        "de": "{item} zu deinem Plan hinzuf\u00fcgen?",
        "fr": "Ajouter {item} \u00e0 votre plan ?",
        "hi": "{item} \u0915\u094b \u0905\u092a\u0928\u0940 \u092f\u094b\u091c\u0928\u093e \u092e\u0947\u0902 \u091c\u094b\u0921\u093c\u0947\u0902?",
        "zh": "\u5c06 {item} \u52a0\u5165\u4f60\u7684\u8ba1\u5212\uff1f",
        "bn": "{item} \u0986\u09aa\u09a8\u09be\u09b0 \u09aa\u09b2\u09cd\u09af\u09be\u09a8\u09c7 \u09af\u09cb\u0997 \u0995\u09b0\u09ac\u09c7\u09a8?",
    },
    "ct.remove_from_plan": {
        "en": "Remove {item} from your plan?",
        "es": "\u00bfQuitar {item} de tu plan?",
        "de": "{item} aus deinem Plan entfernen?",
        "fr": "Retirer {item} de votre plan ?",
        "hi": "{item} \u0915\u094b \u0905\u092a\u0928\u0940 \u092f\u094b\u091c\u0928\u093e \u0938\u0947 \u0939\u091f\u093e\u090f\u0902?",
        "zh": "\u4ece\u4f60\u7684\u8ba1\u5212\u4e2d\u79fb\u9664 {item}\uff1f",
        "bn": "{item} \u0986\u09aa\u09a8\u09be\u09b0 \u09aa\u09b2\u09cd\u09af\u09be\u09a8 \u09a5\u09c7\u0995\u09c7 \u09b8\u09b0\u09be\u09ac\u09c7\u09a8?",
    },
    "ct.add_best_value_package": {
        "en": "Add the best-value package ({n} items) to your plan?",
        "es": "\u00bfA\u00f1adir el paquete de mejor valor ({n} elementos) a tu plan?",
        "de": "Das Best-Value-Paket ({n} Positionen) zu deinem Plan hinzuf\u00fcgen?",
        "fr": "Ajouter le forfait meilleur rapport qualit\u00e9-prix ({n} \u00e9l\u00e9ments) \u00e0 votre plan ?",
        "hi": "\u0938\u092c\u0938\u0947 \u0905\u091a\u094d\u091b\u0947 \u092e\u0942\u0932\u094d\u092f \u0935\u093e\u0932\u093e \u092a\u0948\u0915\u0947\u091c ({n} \u0906\u0907\u091f\u092e) \u092f\u094b\u091c\u0928\u093e \u092e\u0947\u0902 \u091c\u094b\u0921\u093c\u0947\u0902?",
        "zh": "\u5c06\u6700\u5177\u6027\u4ef7\u6bd4\u7684\u5957\u9910\uff08{n} \u9879\uff09\u52a0\u5165\u4f60\u7684\u8ba1\u5212\uff1f",
        "bn": "\u09b8\u09c7\u09b0\u09be-\u09ae\u09c2\u09b2\u09cd\u09af\u09c7\u09b0 \u09aa\u09cd\u09af\u09be\u0995\u09c7\u099c ({n}\u099f\u09bf \u0986\u0987\u099f\u09c7\u09ae) \u0986\u09aa\u09a8\u09be\u09b0 \u09aa\u09b2\u09cd\u09af\u09be\u09a8\u09c7 \u09af\u09cb\u0997 \u0995\u09b0\u09ac\u09c7\u09a8?",
    },
    "ct.save_plan": {
        "en": "Save this plan as {name}?",
        "es": "\u00bfGuardar este plan como {name}?",
        "de": "Diesen Plan als {name} speichern?",
        "fr": "Enregistrer ce plan sous {name} ?",
        "hi": "\u0907\u0938 \u092f\u094b\u091c\u0928\u093e \u0915\u094b {name} \u0915\u0947 \u0930\u0942\u092a \u092e\u0947\u0902 \u0938\u0939\u0947\u091c\u0947\u0902?",
        "zh": "\u5c06\u6b64\u8ba1\u5212\u4fdd\u5b58\u4e3a {name}\uff1f",
        "bn": "\u098f\u0987 \u09aa\u09b2\u09cd\u09af\u09be\u09a8\u099f\u09bf {name} \u09a8\u09be\u09ae\u09c7 \u09b8\u09c7\u09ad \u0995\u09b0\u09ac\u09c7\u09a8?",
    },
    "ct.update_plan": {
        "en": "Update your saved plan {name}?",
        "es": "\u00bfActualizar tu plan guardado {name}?",
        "de": "Deinen gespeicherten Plan {name} aktualisieren?",
        "fr": "Mettre \u00e0 jour votre plan enregistr\u00e9 {name} ?",
        "hi": "\u0905\u092a\u0928\u0940 \u0938\u0939\u0947\u091c\u0940 \u092f\u094b\u091c\u0928\u093e {name} \u0905\u092a\u0921\u0947\u091f \u0915\u0930\u0947\u0902?",
        "zh": "\u66f4\u65b0\u4f60\u5df2\u4fdd\u5b58\u7684\u8ba1\u5212 {name}\uff1f",
        "bn": "\u0986\u09aa\u09a8\u09be\u09b0 \u09b8\u09c7\u09ad \u0995\u09b0\u09be \u09aa\u09b2\u09cd\u09af\u09be\u09a8 {name} \u0986\u09aa\u09a1\u09c7\u099f \u0995\u09b0\u09ac\u09c7\u09a8?",
    },
    "ct.delete_plan": {
        "en": "Delete the plan {name}? This can't be undone.",
        "es": "\u00bfEliminar el plan {name}? Esto no se puede deshacer.",
        "de": "Den Plan {name} l\u00f6schen? Das l\u00e4sst sich nicht r\u00fcckg\u00e4ngig machen.",
        "fr": "Supprimer le plan {name} ? C'est irr\u00e9versible.",
        "hi": "\u092f\u094b\u091c\u0928\u093e {name} \u0939\u091f\u093e\u090f\u0902? \u092f\u0939 \u0935\u093e\u092a\u0938 \u0928\u0939\u0940\u0902 \u0939\u094b \u0938\u0915\u0924\u093e\u0964",
        "zh": "\u5220\u9664\u8ba1\u5212 {name}\uff1f\u6b64\u64cd\u4f5c\u65e0\u6cd5\u64a4\u9500\u3002",
        "bn": "{name} \u09aa\u09b2\u09cd\u09af\u09be\u09a8\u099f\u09bf \u09ae\u09c1\u099b\u09ac\u09c7\u09a8? \u098f\u099f\u09bf \u09ab\u09c7\u09b0\u09be\u09a8\u09cb \u09af\u09be\u09ac\u09c7 \u09a8\u09be\u0964",
    },
    "ct.update_preferences": {
        "en": "Update your preferences: {change}?",
        "es": "\u00bfActualizar tus preferencias: {change}?",
        "de": "Deine Einstellungen aktualisieren: {change}?",
        "fr": "Mettre \u00e0 jour vos pr\u00e9f\u00e9rences : {change} ?",
        "hi": "\u0905\u092a\u0928\u0940 \u092a\u094d\u0930\u093e\u0925\u092e\u093f\u0915\u0924\u093e\u090f\u0902 \u0905\u092a\u0921\u0947\u091f \u0915\u0930\u0947\u0902: {change}?",
        "zh": "\u66f4\u65b0\u4f60\u7684\u504f\u597d\uff1a{change}\uff1f",
        "bn": "\u0986\u09aa\u09a8\u09be\u09b0 \u09aa\u099b\u09a8\u09cd\u09a6 \u0986\u09aa\u09a1\u09c7\u099f \u0995\u09b0\u09ac\u09c7\u09a8: {change}?",
    },
    "ct.create_fare_watch": {
        "en": "Start watching this fare ({route}, {dates})?",
        "es": "\u00bfEmpezar a vigilar esta tarifa ({route}, {dates})?",
        "de": "Diesen Flugpreis beobachten ({route}, {dates})?",
        "fr": "Surveiller ce tarif ({route}, {dates}) ?",
        "hi": "\u0907\u0938 \u0915\u093f\u0930\u093e\u090f \u092a\u0930 \u0928\u091c\u093c\u0930 \u0930\u0916\u0947\u0902 ({route}, {dates})?",
        "zh": "\u5f00\u59cb\u76d1\u63a7\u6b64\u7968\u4ef7\uff08{route}\uff0c{dates}\uff09\uff1f",
        "bn": "\u098f\u0987 \u09ad\u09be\u09dc\u09be\u099f\u09bf \u09aa\u09b0\u09cd\u09af\u09ac\u09c7\u0995\u09cd\u09b7\u09a3 \u09b6\u09c1\u09b0\u09c1 \u0995\u09b0\u09ac\u09c7\u09a8 ({route}, {dates})?",
    },
    "ct.create_price_watch": {
        "en": "Start watching the price of {item}?",
        "es": "\u00bfEmpezar a vigilar el precio de {item}?",
        "de": "Den Preis von {item} beobachten?",
        "fr": "Surveiller le prix de {item} ?",
        "hi": "{item} \u0915\u0940 \u0915\u0940\u092e\u0924 \u092a\u0930 \u0928\u091c\u093c\u0930 \u0930\u0916\u0947\u0902?",
        "zh": "\u5f00\u59cb\u76d1\u63a7 {item} \u7684\u4ef7\u683c\uff1f",
        "bn": "{item}-\u098f\u09b0 \u09a6\u09be\u09ae \u09aa\u09b0\u09cd\u09af\u09ac\u09c7\u0995\u09cd\u09b7\u09a3 \u09b6\u09c1\u09b0\u09c1 \u0995\u09b0\u09ac\u09c7\u09a8?",
    },
    "ct.quick_watch": {
        "en": "Start a price watch for {item}?",
        "es": "\u00bfIniciar una vigilancia de precio para {item}?",
        "de": "Eine Preisbeobachtung f\u00fcr {item} starten?",
        "fr": "D\u00e9marrer une surveillance de prix pour {item} ?",
        "hi": "{item} \u0915\u0947 \u0932\u093f\u090f \u092e\u0942\u0932\u094d\u092f \u0928\u093f\u0917\u0930\u093e\u0928\u0940 \u0936\u0941\u0930\u0942 \u0915\u0930\u0947\u0902?",
        "zh": "\u4e3a {item} \u5f00\u59cb\u4ef7\u683c\u76d1\u63a7\uff1f",
        "bn": "{item}-\u098f\u09b0 \u099c\u09a8\u09cd\u09af \u09a6\u09be\u09ae\u09c7\u09b0 \u09aa\u09b0\u09cd\u09af\u09ac\u09c7\u0995\u09cd\u09b7\u09a3 \u09b6\u09c1\u09b0\u09c1 \u0995\u09b0\u09ac\u09c7\u09a8?",
    },
    "ct.modify_watch": {
        "en": "Update this watch ({change})?",
        "es": "\u00bfActualizar esta vigilancia ({change})?",
        "de": "Diese Beobachtung aktualisieren ({change})?",
        "fr": "Mettre \u00e0 jour cette surveillance ({change}) ?",
        "hi": "\u0907\u0938 \u0928\u093f\u0917\u0930\u093e\u0928\u0940 \u0915\u094b \u0905\u092a\u0921\u0947\u091f \u0915\u0930\u0947\u0902 ({change})?",
        "zh": "\u66f4\u65b0\u6b64\u76d1\u63a7\uff08{change}\uff09\uff1f",
        "bn": "\u098f\u0987 \u09aa\u09b0\u09cd\u09af\u09ac\u09c7\u0995\u09cd\u09b7\u09a3\u099f\u09bf \u0986\u09aa\u09a1\u09c7\u099f \u0995\u09b0\u09ac\u09c7\u09a8 ({change})?",
    },
    "ct.delete_watch": {
        "en": "Stop watching {item}?",
        "es": "\u00bfDejar de vigilar {item}?",
        "de": "{item} nicht mehr beobachten?",
        "fr": "Arr\u00eater de surveiller {item} ?",
        "hi": "{item} \u0915\u0940 \u0928\u093f\u0917\u0930\u093e\u0928\u0940 \u092c\u0902\u0926 \u0915\u0930\u0947\u0902?",
        "zh": "\u505c\u6b62\u76d1\u63a7 {item}\uff1f",
        "bn": "{item} \u09aa\u09b0\u09cd\u09af\u09ac\u09c7\u0995\u09cd\u09b7\u09a3 \u09ac\u09a8\u09cd\u09a7 \u0995\u09b0\u09ac\u09c7\u09a8?",
    },
    "ct.update_alert_preferences": {
        "en": "Update your alert settings: {change}?",
        "es": "\u00bfActualizar tus ajustes de alertas: {change}?",
        "de": "Deine Alarmeinstellungen aktualisieren: {change}?",
        "fr": "Mettre \u00e0 jour vos param\u00e8tres d'alerte : {change} ?",
        "hi": "\u0905\u092a\u0928\u0940 \u0905\u0932\u0930\u094d\u091f \u0938\u0947\u091f\u093f\u0902\u0917 \u0905\u092a\u0921\u0947\u091f \u0915\u0930\u0947\u0902: {change}?",
        "zh": "\u66f4\u65b0\u4f60\u7684\u63d0\u9192\u8bbe\u7f6e\uff1a{change}\uff1f",
        "bn": "\u0986\u09aa\u09a8\u09be\u09b0 \u0985\u09cd\u09af\u09be\u09b2\u09be\u09b0\u09cd\u099f \u09b8\u09c7\u099f\u09bf\u0982\u09b8 \u0986\u09aa\u09a1\u09c7\u099f \u0995\u09b0\u09ac\u09c7\u09a8: {change}?",
    },
    "ct.start_replan": {
        "en": "Re-plan your trip with these changes? (uses one search)",
        "es": "\u00bfReplanificar tu viaje con estos cambios? (usa una b\u00fasqueda)",
        "de": "Deine Reise mit diesen \u00c4nderungen neu planen? (nutzt eine Suche)",
        "fr": "Replanifier votre voyage avec ces changements ? (utilise une recherche)",
        "hi": "\u0907\u0928 \u092c\u0926\u0932\u093e\u0935\u094b\u0902 \u0915\u0947 \u0938\u093e\u0925 \u0905\u092a\u0928\u0940 \u092f\u093e\u0924\u094d\u0930\u093e \u092b\u093f\u0930 \u0938\u0947 \u092f\u094b\u091c\u0928\u093e \u092c\u0928\u093e\u090f\u0902? (\u090f\u0915 \u0916\u094b\u091c \u0916\u0930\u094d\u091a \u0939\u094b\u0917\u0940)",
        "zh": "\u7528\u8fd9\u4e9b\u66f4\u6539\u91cd\u65b0\u89c4\u5212\u4f60\u7684\u884c\u7a0b\uff1f\uff08\u6d88\u8017\u4e00\u6b21\u641c\u7d22\uff09",
        "bn": "\u098f\u0987 \u09aa\u09b0\u09bf\u09ac\u09b0\u09cd\u09a4\u09a8\u0997\u09c1\u09b2\u09cb \u09a6\u09bf\u09df\u09c7 \u0986\u09aa\u09a8\u09be\u09b0 \u09ad\u09cd\u09b0\u09ae\u09a3 \u09aa\u09c1\u09a8\u09b0\u09be\u09df \u09aa\u09b0\u09bf\u0995\u09b2\u09cd\u09aa\u09a8\u09be \u0995\u09b0\u09ac\u09c7\u09a8? (\u098f\u0995\u099f\u09bf \u09b8\u09be\u09b0\u09cd\u099a \u0996\u09b0\u099a \u09b9\u09ac\u09c7)",
    },
    "ct.run_search": {
        "en": "Search and plan {destination}? (uses one search)",
        "es": "\u00bfBuscar y planificar {destination}? (usa una b\u00fasqueda)",
        "de": "{destination} suchen und planen? (nutzt eine Suche)",
        "fr": "Rechercher et planifier {destination} ? (utilise une recherche)",
        "hi": "{destination} \u0916\u094b\u091c\u0947\u0902 \u0914\u0930 \u092f\u094b\u091c\u0928\u093e \u092c\u0928\u093e\u090f\u0902? (\u090f\u0915 \u0916\u094b\u091c \u0916\u0930\u094d\u091a \u0939\u094b\u0917\u0940)",
        "zh": "\u641c\u7d22\u5e76\u89c4\u5212 {destination}\uff1f\uff08\u6d88\u8017\u4e00\u6b21\u641c\u7d22\uff09",
        "bn": "{destination} \u09b8\u09be\u09b0\u09cd\u099a \u0995\u09b0\u09c7 \u09aa\u09b0\u09bf\u0995\u09b2\u09cd\u09aa\u09a8\u09be \u0995\u09b0\u09ac\u09c7\u09a8? (\u098f\u0995\u099f\u09bf \u09b8\u09be\u09b0\u09cd\u099a \u0996\u09b0\u099a \u09b9\u09ac\u09c7)",
    },
    "ct.refine_search": {
        "en": "Update the trip: {change}? (uses one search)",
        "es": "\u00bfActualizar el viaje: {change}? (usa una b\u00fasqueda)",
        "de": "Die Reise aktualisieren: {change}? (nutzt eine Suche)",
        "fr": "Mettre \u00e0 jour le voyage : {change} ? (utilise une recherche)",
        "hi": "\u092f\u093e\u0924\u094d\u0930\u093e \u0905\u092a\u0921\u0947\u091f \u0915\u0930\u0947\u0902: {change}? (\u090f\u0915 \u0916\u094b\u091c \u0916\u0930\u094d\u091a \u0939\u094b\u0917\u0940)",
        "zh": "\u66f4\u65b0\u884c\u7a0b\uff1a{change}\uff1f\uff08\u6d88\u8017\u4e00\u6b21\u641c\u7d22\uff09",
        "bn": "\u09ad\u09cd\u09b0\u09ae\u09a3 \u0986\u09aa\u09a1\u09c7\u099f \u0995\u09b0\u09ac\u09c7\u09a8: {change}? (\u098f\u0995\u099f\u09bf \u09b8\u09be\u09b0\u09cd\u099a \u0996\u09b0\u099a \u09b9\u09ac\u09c7)",
    },
    "ct.compare_destinations": {
        "en": "Compare {list}? (uses one compare)",
        "es": "\u00bfComparar {list}? (usa una comparaci\u00f3n)",
        "de": "{list} vergleichen? (nutzt einen Vergleich)",
        "fr": "Comparer {list} ? (utilise une comparaison)",
        "hi": "{list} \u0915\u0940 \u0924\u0941\u0932\u0928\u093e \u0915\u0930\u0947\u0902? (\u090f\u0915 \u0924\u0941\u0932\u0928\u093e \u0916\u0930\u094d\u091a \u0939\u094b\u0917\u0940)",
        "zh": "\u6bd4\u8f83 {list}\uff1f\uff08\u6d88\u8017\u4e00\u6b21\u6bd4\u8f83\uff09",
        "bn": "{list} \u09a4\u09c1\u09b2\u09a8\u09be \u0995\u09b0\u09ac\u09c7\u09a8? (\u098f\u0995\u099f\u09bf \u09a4\u09c1\u09b2\u09a8\u09be \u0996\u09b0\u099a \u09b9\u09ac\u09c7)",
    },
    "ct.discover_destinations": {
        "en": "Get 5 destination ideas? (uses one discover)",
        "es": "\u00bfObtener 5 ideas de destino? (usa un descubrir)",
        "de": "5 Reiseziel-Ideen holen? (nutzt ein Entdecken)",
        "fr": "Obtenir 5 id\u00e9es de destination ? (utilise une d\u00e9couverte)",
        "hi": "5 \u0917\u0902\u0924\u0935\u094d\u092f \u0935\u093f\u091a\u093e\u0930 \u092a\u093e\u090f\u0902? (\u090f\u0915 \u0921\u093f\u0938\u094d\u0915\u0935\u0930 \u0916\u0930\u094d\u091a \u0939\u094b\u0917\u093e)",
        "zh": "\u83b7\u53d6 5 \u4e2a\u76ee\u7684\u5730\u5efa\u8bae\uff1f\uff08\u6d88\u8017\u4e00\u6b21\u63a2\u7d22\uff09",
        "bn": "\u09eb\u099f\u09bf \u0997\u09a8\u09cd\u09a4\u09ac\u09cd\u09af\u09c7\u09b0 \u0986\u0987\u09a1\u09bf\u09df\u09be \u09aa\u09be\u09ac\u09c7\u09a8? (\u098f\u0995\u099f\u09bf \u09a1\u09bf\u09b8\u0995\u09be\u09ad\u09be\u09b0 \u0996\u09b0\u099a \u09b9\u09ac\u09c7)",
    },
    "ct.create_share_link": {
        "en": "Create a share link for {name}?",
        "es": "\u00bfCrear un enlace para compartir {name}?",
        "de": "Einen Freigabelink f\u00fcr {name} erstellen?",
        "fr": "Cr\u00e9er un lien de partage pour {name} ?",
        "hi": "{name} \u0915\u0947 \u0932\u093f\u090f \u0936\u0947\u092f\u0930 \u0932\u093f\u0902\u0915 \u092c\u0928\u093e\u090f\u0902?",
        "zh": "\u4e3a {name} \u521b\u5efa\u5206\u4eab\u94fe\u63a5\uff1f",
        "bn": "{name}-\u098f\u09b0 \u099c\u09a8\u09cd\u09af \u09b6\u09c7\u09df\u09be\u09b0 \u09b2\u09bf\u0982\u0995 \u09a4\u09c8\u09b0\u09bf \u0995\u09b0\u09ac\u09c7\u09a8?",
    },
    "ct.revoke_share_link": {
        "en": "Revoke the share link for {name}?",
        "es": "\u00bfRevocar el enlace para compartir {name}?",
        "de": "Den Freigabelink f\u00fcr {name} widerrufen?",
        "fr": "R\u00e9voquer le lien de partage pour {name} ?",
        "hi": "{name} \u0915\u093e \u0936\u0947\u092f\u0930 \u0932\u093f\u0902\u0915 \u0930\u0926\u094d\u0926 \u0915\u0930\u0947\u0902?",
        "zh": "\u64a4\u9500 {name} \u7684\u5206\u4eab\u94fe\u63a5\uff1f",
        "bn": "{name}-\u098f\u09b0 \u09b6\u09c7\u09df\u09be\u09b0 \u09b2\u09bf\u0982\u0995 \u09ac\u09be\u09a4\u09bf\u09b2 \u0995\u09b0\u09ac\u09c7\u09a8?",
    },
    # Fixed action-chip labels (short).
    "chip.undo": {
        "en": "Undo",
        "es": "Deshacer",
        "de": "R\u00fcckg\u00e4ngig",
        "fr": "Annuler",
        "hi": "\u092a\u0942\u0930\u094d\u0935\u0935\u0924\u094d",
        "zh": "\u64a4\u9500",
        "bn": "\u09aa\u09c2\u09b0\u09cd\u09ac\u09be\u09ac\u09b8\u09cd\u09a5\u09be",
    },
    "chip.openPlan": {
        "en": "Open My Plan",
        "es": "Abrir Mi plan",
        "de": "Meinen Plan \u00f6ffnen",
        "fr": "Ouvrir Mon plan",
        "hi": "\u092e\u0947\u0930\u0940 \u092f\u094b\u091c\u0928\u093e \u0916\u094b\u0932\u0947\u0902",
        "zh": "\u6253\u5f00\u6211\u7684\u8ba1\u5212",
        "bn": "\u0986\u09ae\u09be\u09b0 \u09aa\u09b2\u09cd\u09af\u09be\u09a8 \u0996\u09c1\u09b2\u09c1\u09a8",
    },
}


def t(key: str, locale: str | None = None, **kw) -> str:
    entry = STRINGS.get(key)
    if not entry:
        return key
    template = entry.get((locale or "en"), entry.get("en", key))
    if kw:
        try:
            return template.format(**kw)
        except (KeyError, IndexError):
            return template
    return template


def confirm_text_key(tool: str) -> str:
    return f"ct.{tool}"
