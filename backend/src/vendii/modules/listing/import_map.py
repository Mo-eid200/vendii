"""Turning another site's words into VENDII fields.

Two layers, both checked against the category's real form before anything is kept:
  1. `map_specs` — a dictionary of the labels and values classifieds use in Albanian, English, Italian,
     Arabic, German, French and the ex-Yugoslav languages ("Kilometrazha: 180 000 - 189 999" → mileage
     180000 km; "Karburanti: Nafte" → diesel). Fast, free, deterministic.
  2. `ai_map` — the OpenQCore model reads the whole ad and fills what the dictionary could not, only with
     option values the form allows, and only when it can quote the ad for it (no quote, no value).

Everything here is pure except `ai_map`, which calls `llm.chat_json` and never raises.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import Any

from vendii.modules.ai.query_parser import fold

# --- labels ------------------------------------------------------------------------------------------------
# canonical key -> label words (folded, compared whole or as a prefix of the label)
LABELS: dict[str, tuple[str, ...]] = {
    "make": ("prodhuesi", "marka", "make", "brand", "marca", "marque", "hersteller", "proizvodjac", "proizvođač",
             "производител", "الماركة", "الشركة المصنعة", "manufacturer"),
    "model": ("modeli", "model", "modello", "modele", "modell", "модел", "الموديل", "الطراز"),
    "year": ("viti i prodhimit", "viti", "year", "anno", "annee", "baujahr", "godiste", "godina proizvodnje",
             "година", "سنة الصنع", "السنة", "registration year", "first registration", "immatricolazione",
             "erstzulassung", "model year"),
    "mileage_km": ("kilometrazha", "kilometrazhi", "km", "mileage", "chilometraggio", "kilometraggio", "km percorsi", "kilometrage",
                   "kilometerstand", "kilometraza", "kilometraža", "километража", "عدد الكيلومترات", "المسافة المقطوعة",
                   "odometer"),
    "fuel_type": ("karburanti", "lenda djegese", "fuel", "fuel type", "carburante", "alimentazione", "carburant",
                  "kraftstoff", "gorivo", "гориво", "نوع الوقود", "الوقود"),
    "transmission": ("transmetuesi", "kambio", "kutia e shpejtesive", "transmission", "gearbox", "cambio",
                     "boite de vitesses", "getriebe", "menjac", "menjač", "мењач", "менувач", "ناقل الحركة", "الجير"),
    "body_type": ("karroceria", "lloji i karrocerise", "tipi i automjetit", "body type", "body", "carrozzeria",
                  "carrosserie", "karosserie", "karoserija", "каросерија", "نوع الهيكل", "شكل السيارة"),
    "engine_cc": ("motori", "kubatura", "fuqia e motorit cc", "engine size", "engine", "cilindrata", "cylindree",
                  "hubraum", "kubikaza", "кубикажа", "سعة المحرك", "المحرك", "displacement"),
    "power_kw": ("fuqia", "fuqia kw", "kuaj fuqi", "power", "horsepower", "potenza", "puissance", "leistung",
                 "snaga", "сила", "моќност", "القوة", "قوة المحرك"),
    "color": ("ngjyra", "colour", "color", "colore", "couleur", "farbe", "boja", "боја", "اللون"),
    "doors": ("dyer", "numri i dyerve", "doors", "porte", "portes", "turen", "broj vrata", "врати", "الأبواب"),
    "customs_cleared": ("zhdoganuar", "i zhdoganuar", "dogana", "customs cleared", "sdoganato", "مخلص جمركيا"),
    "plates": ("targa", "targat", "plates", "registration", "tablice", "таблици"),
    "vin": ("numri i shasise", "shasia", "vin", "telaio", "numero di telaio", "fahrgestellnummer", "رقم الشاصي"),
    "first_owner": ("pronari i pare", "first owner", "primo proprietario", "erstbesitz", "المالك الأول"),
    "battery_kwh": ("kapaciteti i baterise", "bateria", "battery", "batteria", "batterie", "سعة البطارية"),
    "range_km": ("autonomia", "range", "reichweite", "المدى"),
    # real estate
    "area_m2": ("siperfaqja", "siperfaqe", "siperfaqja neto", "siperfaqja bruto", "m2", "area", "living area", "size",
                "superficie", "surface", "wohnflache", "povrsina", "površina", "квадратура", "површина", "المساحة",
                "floor area", "metri quadri", "mq"),
    "land_area_m2": ("siperfaqja e tokes", "siperfaqe toke", "truall", "land area", "plot", "plot size", "terreno",
                     "superficie terreno", "grundstuck", "plac", "مساحة الأرض"),
    "rooms": ("numri i dhomave", "dhoma", "rooms", "number of rooms", "locali", "vani", "pieces", "zimmer",
              "broj soba", "собе", "соби", "عدد الغرف", "الغرف"),
    "bedrooms": ("dhoma gjumi", "dhomat e gjumit", "bedrooms", "camere", "camere da letto", "chambres",
                 "schlafzimmer", "spavace sobe", "غرف النوم"),
    "layout": ("tipologjia", "tipologji", "konfigurimi", "struktura", "layout", "tipologia", "структура"),
    "bathrooms": ("banjo", "tualete", "tualet", "nyje sanitare", "bathrooms", "bagni", "salles de bain",
                  "badezimmer", "kupatila", "купатила", "الحمامات", "دورات المياه"),
    "floor": ("kati", "floor", "piano", "etage", "stockwerk", "sprat", "кат", "спрат", "الطابق"),
    "total_floors": ("numri i kateve", "kate gjithsej", "kate", "total floors", "floors in building", "piani totali",
                     "piani edificio", "nombre d'etages", "spratnost", "عدد الطوابق"),
    "year_built": ("viti i ndertimit", "year built", "built in", "anno di costruzione", "annee de construction",
                   "baujahr gebaude", "godina izgradnje", "سنة البناء"),
    "furnishing": ("mobilimi", "mobiluar", "e mobiluar", "furnishing", "furnished", "arredamento", "arredato",
                   "meuble", "mobliert", "namesten", "опремен", "التأثيث", "مفروش"),
    "heating": ("ngrohja", "ngrohje", "heating", "riscaldamento", "chauffage", "heizung", "grejanje", "греење",
                "التدفئة"),
    "condition": ("gjendja", "gjendje", "condition", "stato", "condizioni", "etat", "zustand", "stanje", "состојба",
                  "الحالة"),
    "energy_class": ("klasa energjetike", "energy class", "classe energetica", "classe energie", "energieklasse",
                     "فئة الطاقة"),
    "has_elevator": ("ashensor", "ashensori", "elevator", "lift", "ascensore", "ascenseur", "aufzug", "lift", "лифт",
                     "مصعد"),
    "has_parking": ("parkim", "parkimi", "garazh", "parking", "garage", "posto auto", "box auto", "stationnement",
                    "stellplatz", "паркинг", "موقف سيارات"),
    "has_balcony": ("ballkon", "ballkoni", "terrace", "terase", "balcony", "balcone", "terrazzo", "balcon",
                    "balkon", "тераса", "شرفة", "بلكونة"),
    "ownership_doc": ("dokumentacioni", "certifikata e pronesise", "hipoteka", "ownership", "title deed",
                      "documentazione", "وثيقة الملكية"),
    "max_guests": ("mysafire", "persona", "guests", "ospiti", "voyageurs", "gaste", "الضيوف"),
    # the deal and the place
    "transaction_type": ("lloji i njoftimit", "tipi i njoftimit", "lloji i ofertes", "oferta", "ad type", "offer type",
                         "listing type", "contratto", "tipo di contratto", "tipologia annuncio", "type d'annonce",
                         "angebotsart", "tip oglasa", "тип на оглас", "نوع الإعلان", "نوع العرض"),
    "address": ("adresa/rruga", "adresa", "rruga", "vendndodhja", "lokacioni", "zona", "lagja", "address", "street",
                "location", "area name", "neighbourhood", "neighborhood", "indirizzo", "zona", "quartiere", "adresse",
                "lage", "lokacija", "адреса", "локација", "العنوان", "المنطقة", "الحي"),
    "city": ("komuna", "qyteti", "bashkia", "city", "town", "citta", "comune", "ville", "stadt", "grad", "општина",
             "град", "المدينة"),
    "seller_type": ("njoftim nga", "shitesi", "seller", "advertiser", "inserzionista", "annonceur", "anbieter",
                    "oglasivac", "огласувач", "المعلن"),
}
# the labels that mean nothing for a listing (posting date, views, ad number)
IGNORED_LABELS = ("publikuar", "data", "shikime", "views", "id", "kodi", "ref", "reference", "posted", "pubblicato",
                  "date", "datum", "objavljeno", "објавено", "تاريخ النشر", "المشاهدات")

_LABEL_INDEX: list[tuple[str, str]] = sorted(((fold(w), k) for k, ws in LABELS.items() for w in ws),
                                             key=lambda x: -len(x[0]))


def canonical_label(label: str) -> str | None:
    lab = fold(label).strip(" :.-*•")
    lab = re.sub(r"\s*\((?:m2|m²|km|cc|kw|hp|€|eur)\)\s*$", "", lab)
    if not lab or any(lab == fold(x) for x in IGNORED_LABELS):
        return None
    for word, key in _LABEL_INDEX:
        if lab == word:
            return key
    for word, key in _LABEL_INDEX:  # "Kilometrazha (km)", "Viti i prodhimit / regjistrimit"
        if len(word) >= 4 and (lab.startswith(word + " ") or lab.startswith(word + "/")):
            return key
    return None


# --- values ------------------------------------------------------------------------------------------------
VALUES: dict[str, dict[str, tuple[str, ...]]] = {
    "fuel_type": {
        "plugin_hybrid": ("plug-in", "plugin", "phev", "hibrid plug", "ibrida plug"),
        "hybrid": ("hibrid", "hybrid", "ibrida", "ibrido", "hybride", "хибрид", "هجين", "هايبرد"),
        "lpg": ("gaz", "lpg", "gpl", "metan", "cng", "benzin/gaz", "benzine/gaz", "benzine + gaz", "плин", "غاز"),
        "diesel": ("nafte", "naftë", "diesel", "dizel", "gasolio", "gazole", "дизел", "ديزل", "سولار"),
        "petrol": ("benzin", "benzine", "benzinë", "petrol", "gasoline", "benzina", "essence", "бензин", "بنزين"),
        "electric": ("elektrik", "elektrike", "electric", "elettrica", "elettrico", "electrique", "elektro",
                     "struja", "електричен", "كهربائي", "كهرباء", "ev"),
    },
    "transmission": {
        "automatic": ("automatik", "automatike", "automatic", "auto", "automatico", "automatica", "automatique",
                      "automatik getriebe", "automatski", "автоматски", "اوتوماتيك", "أوتوماتيك", "dsg", "tiptronic",
                      "s tronic", "cvt", "gjysme automatik", "semi-automatic", "sekuencial"),
        "manual": ("manual", "manuale", "mekanik", "mekanike", "manuel", "schaltgetriebe", "manuelni", "manuelni",
                   "рачен", "мануелен", "يدوي", "عادي"),
    },
    "color": {
        "black": ("e zeze", "zeze", "i zi", "zi", "black", "nero", "noir", "schwarz", "crna", "црна", "اسود", "أسود"),
        "white": ("e bardhe", "bardhe", "i bardhe", "white", "bianco", "blanc", "weiss", "bela", "бела", "ابيض", "أبيض"),
        "silver": ("argjendi", "argjend", "silver", "argento", "argent", "silber", "srebrna", "сребрена", "فضي"),
        "grey": ("gri", "hiri", "grey", "gray", "grigio", "gris", "grau", "siva", "сива", "رمادي"),
        "blue": ("blu", "e kalter", "kalter", "blue", "azzurro", "blu scuro", "bleu", "blau", "plava", "сина", "ازرق",
                 "أزرق"),
        "red": ("e kuqe", "kuqe", "red", "rosso", "rouge", "rot", "crvena", "црвена", "احمر", "أحمر"),
    },
    "body_type": {
        "suv": ("suv", "xhip", "fuoristrada", "4x4", "crossover", "jeep", "terenac", "دفع رباعي"),
        "wagon": ("karavan", "station wagon", "estate", "sw", "familiare", "break", "kombi", "touring", "avant",
                  "ستيشن"),
        "hatchback": ("hatchback", "hecek", "berlina 2 volumi", "compact", "kompakt", "هاتشباك"),
        "sedan": ("sedan", "berline", "berlina", "limousine", "limuzina", "سيدان"),
        "coupe": ("kupe", "coupe", "coupé", "كوبيه"),
        "convertible": ("kabriolet", "cabrio", "cabriolet", "convertible", "decapottabile", "مكشوفة"),
        "van": ("furgon", "van", "minivan", "monovolume", "kombibus", "فان"),
        "pickup": ("pickup", "pick-up", "pick up", "بيك اب", "بيك أب"),
    },
    "condition": {
        "new": ("i ri", "e re", "new", "nuovo", "nuova", "neuf", "neu", "novo", "ново", "جديد", "ndertim i ri",
                "ndertese e re"),
        "renovated": ("i rinovuar", "e rinovuar", "rinovuar", "renovated", "ristrutturato", "renove", "renoviert",
                      "renovirano", "مجدد", "مرمم"),
        "good": ("ne gjendje te mire", "gjendje e mire", "i perdorur - ne gjendje te mire", "good", "buono", "bon etat",
                 "gut", "dobro", "جيد"),
        "needs_renovation": ("kerkon rinovim", "per rinovim", "needs renovation", "da ristrutturare", "a renover",
                             "renovierungsbedurftig", "يحتاج تجديد"),
        "under_construction": ("ne ndertim", "under construction", "in costruzione", "en construction", "قيد الإنشاء"),
    },
    "furnishing": {
        "semi_furnished": ("gjysme i mobiluar", "gjysme e mobiluar", "pjeserisht", "semi", "semi-furnished",
                           "parzialmente arredato", "semi-meuble", "teilmobliert", "نصف مفروش"),
        "unfurnished": ("i pamobiluar", "e pamobiluar", "pa mobilje", "bosh", "unfurnished", "non arredato",
                        "vuoto", "non meuble", "unmobliert", "prazan", "غير مفروش"),
        "fully_furnished": ("i mobiluar", "e mobiluar", "mobiluar", "furnished", "fully furnished", "arredato",
                            "meuble", "mobliert", "namesten", "مفروش", "po", "yes", "si"),
    },
    "heating": {
        "underfloor": ("nen dysheme", "ne dysheme", "underfloor", "a pavimento", "fussbodenheizung", "أرضية"),
        "heat_pump": ("pompe nxehtesie", "pompe termike", "heat pump", "pompa di calore", "pompe a chaleur",
                      "warmepumpe", "مضخة حرارية"),
        "central": ("qendrore", "central", "centralizzato", "centralizzata", "collectif", "zentral", "centralno",
                    "مركزية"),
        "autonomous": ("autonome", "kaldaje", "kalldaje", "boiler", "autonomo", "autonoma", "individuel", "gas",
                       "مستقلة"),
        "air_conditioning": ("kondicioner", "kondicionere", "inverter", "air conditioning", "ac", "a/c",
                             "climatizzatore", "climatisation", "klima", "تكييف"),
        "none": ("pa ngrohje", "jo", "none", "nessuno", "aucun", "keine", "بدون"),
    },
    "transaction_type": {
        "wanted": ("kerkohet", "blihet", "kerkoj", "wanted", "cerco", "cercasi", "recherche", "gesucht", "kupujem",
                   "се бара", "مطلوب"),
        "rent_short": ("me qera ditore", "qera ditore", "ditore", "short term", "vacation rental", "affitto breve",
                       "location saisonniere", "kratkorocni", "إيجار يومي"),
        "rent_long": ("jepet me qera", "jepet me qira", "me qera", "me qira", "qera", "qira", "for rent", "rent",
                      "to let", "affitto", "affittasi", "in affitto", "location", "a louer", "miete", "zu vermieten",
                      "izdajem", "izdavanje", "се издава", "للإيجار", "ايجار", "إيجار"),
        "sale": ("shitet", "shitje", "ne shitje", "for sale", "sale", "vendita", "vendesi", "in vendita", "vente",
                 "a vendre", "verkauf", "zu verkaufen", "prodajem", "prodaja", "се продава", "للبيع", "بيع"),
    },
    "seller_type": {
        "business": ("kompani", "agjenci", "agjent", "dyqan", "company", "agency", "dealer", "agenzia", "azienda",
                     "professionnel", "handler", "agencija", "firma", "компанија", "شركة", "وكالة"),
        "private": ("person fizik", "privat", "individ", "private", "privato", "particulier", "privatperson",
                    "fizicko lice", "физичко лице", "فرد", "مالك"),
    },
}
_TRUE = {"po", "yes", "si", "sì", "oui", "ja", "da", "да", "نعم", "true", "1", "✓", "✔", "x", "ka", "available",
         "disponibile", "inclus", "included", "e perfshire"}
_FALSE = {"jo", "no", "non", "nein", "ne", "не", "لا", "false", "0", "nuk ka", "none", "pa"}


def _value_key(key: str, raw: str) -> str | None:
    v = " " + fold(raw).replace("-", " ").replace("/", " / ") + " "
    v = re.sub(r"\s+", " ", v)
    for out, words in VALUES.get(key, {}).items():
        for w in sorted(words, key=len, reverse=True):
            fw = " " + re.sub(r"\s+", " ", fold(w).replace("-", " ")) + " "
            if fw in v:
                return out
    return None


def _int(raw: str) -> int | None:
    m = re.search(r"-?\d[\d\s.,']*", raw)
    if not m:
        return None
    t = re.sub(r"[\s']", "", m.group(0)).rstrip(".,")
    if re.fullmatch(r"-?\d{1,3}([.,]\d{3})+", t):
        t = re.sub(r"[.,]", "", t)
    try:
        return int(float(t.replace(",", ".")))
    except ValueError:
        return None


def _float(raw: str) -> float | None:
    m = re.search(r"\d[\d\s.,']*", raw)
    if not m:
        return None
    t = re.sub(r"[\s']", "", m.group(0)).rstrip(".,")
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", t):
        t = re.sub(r"[.,]", "", t)
    try:
        return float(t.replace(",", "."))
    except ValueError:
        return None


def _bool(raw: str) -> bool | None:
    v = fold(raw).strip(" .!")
    if v in _FALSE or v.startswith(("pa ", "jo ", "no ", "without", "senza", "sans", "ohne", "bez ")):
        return False
    if v in _TRUE or v:
        return True   # a feature listed with any value ("Ashensor: 2", "Parkim: garazh") is present
    return None


def normalize(key: str, raw: str, *, sector: str | None = None) -> dict[str, Any]:
    """One source value → VENDII attribute(s). Returns {} when it can't be read."""
    raw = raw.strip()
    f = fold(raw)
    out: dict[str, Any] = {}
    if key == "year":
        if m := re.search(r"\b(19[5-9]\d|20[0-4]\d)\b", raw):
            out["year_built" if sector == "real_estate" else "year"] = int(m.group(1))
    elif key == "year_built":
        if m := re.search(r"\b(1[89]\d\d|20[0-4]\d)\b", raw):
            out["year_built"] = int(m.group(1))
    elif key == "mileage_km":
        read = [_int(x) for x in re.split(r"\s+[-–—]\s+|\s+deri\s+|\s+to\s+|\s+a\s+", raw)]
        nums = [n for n in read if n is not None]
        if nums:   # a range ("180 000 - 189 999") is read as its lower end
            km = min(nums)
            if re.search(r"\bmi(les?)?\b|\bmiglia\b", f):
                km = round(km * 1.609)
            out["mileage_km"] = km
    elif key in {"area_m2", "land_area_m2", "battery_kwh", "range_km"}:
        if (n := _float(raw)) is not None and n > 0:
            out[key] = n
    elif key == "engine_cc":
        rest = raw
        if m := re.search(r"(\d{2,4})\s*(?:hp|ps|cv|kf|kuaj|bhp)\b", f):
            out["power_kw"] = round(int(m.group(1)) * 0.7355)
            rest = re.sub(r"(\d{2,4})\s*(?:hp|ps|cv|kf|kuaj|bhp)\b", " ", f)
        if m := re.search(r"\b(\d{1,2}[.,\s]?\d{3})\s*(?:cc|cm3|cm³|ccm)\b", rest, re.I):
            out["engine_cc"] = int(re.sub(r"\D", "", m.group(1)))
        elif m := re.search(r"\b(\d[.,]\d)\b", rest):
            out["engine_cc"] = round(float(m.group(1).replace(",", ".")) * 1000)
        elif m := re.search(r"\b(\d{3,5})\b", rest):
            out["engine_cc"] = int(m.group(1))
    elif key == "power_kw":
        if m := re.search(r"(\d{2,4})\s*kw\b", f):
            out["power_kw"] = int(m.group(1))
        elif m := re.search(r"(\d{2,4})\s*(?:hp|ps|cv|kf|kuaj|bhp|ks)?\b", f):
            n = int(m.group(1))
            out["power_kw"] = round(n * 0.7355) if re.search(r"hp|ps|cv|kf|kuaj|bhp|ks", f) or n > 250 else n
    elif key in {"doors", "bathrooms", "max_guests", "total_floors"}:
        counts = [int(x) for x in re.findall(r"\d{1,3}", raw)]
        if counts:
            out[key] = max(counts) if key == "doors" else counts[0]
    elif key in {"rooms", "bedrooms", "layout"}:
        if m := re.search(r"\b(\d)\s*\+\s*1\b", raw):      # "2+1" = 2 bedrooms and a living room
            out["bedrooms"] = int(m.group(1))
        elif key == "bedrooms" and (n := _int(raw)) is not None:
            out["bedrooms"] = n
        elif key == "rooms" and (n := _float(raw)) is not None:
            out["rooms"] = n
        elif re.search(r"\b(garsonier\w*|studio|monolocale)\b", f):
            out["bedrooms"] = 0
    elif key == "floor":
        if re.search(r"\b(perdhe|perdhese|ground|piano terra|pianterreno|rez de chaussee|erdgeschoss|prizemlje|"
                     r"приземје|الأرضي)\b", f):
            out["floor"] = 0
        elif m := re.search(r"(-?\d{1,3})\s*/\s*(\d{1,3})", raw):     # "3/7"
            out["floor"], out["total_floors"] = int(m.group(1)), int(m.group(2))
        elif m := re.search(r"-?\d{1,3}", raw):
            out["floor"] = int(m.group(0))
    elif key in {"has_elevator", "has_parking", "has_balcony", "customs_cleared", "first_owner"}:
        b = _bool(raw)
        if b is not None:
            out[key] = b
    elif key == "plates":   # registered on local plates: duty already paid
        if re.search(r"\b(shqiptare|shqiptar|albanian|al|kosovare|rks|domace|домашни)\b", f):
            out["customs_cleared"] = True
        elif re.search(r"\b(e huaj|te huaja|foreign|straniere|strane)\b", f):
            out["customs_cleared"] = False
    elif key == "vin":
        if m := re.search(r"\b[A-HJ-NPR-Z0-9]{17}\b", raw.upper()):
            out["vin"] = m.group(0)
    elif key == "energy_class":
        if m := re.search(r"\b([a-g])\+*\b", f):
            out["energy_class"] = m.group(1)
    elif key in {"make", "model"}:
        out[key] = raw
    elif key in VALUES:
        if (v := _value_key(key, raw)) is not None:
            out[key] = v
        elif key in {"condition", "color", "body_type", "heating", "furnishing", "fuel_type", "transmission"}:
            out[key] = raw   # left for the form's own option labels (and the model) to place
    elif key in {"address", "city"}:
        out[key] = raw
    return out


@dataclass
class Mapped:
    attributes: dict[str, Any] = field(default_factory=dict)
    evidence: dict[str, dict[str, str]] = field(default_factory=dict)   # key -> {"label", "value"} on the page
    transaction_type: str | None = None
    address: list[str] = field(default_factory=list)
    seller_type: str | None = None
    used: set[int] = field(default_factory=set)          # indexes of specs that filled something


def map_specs(specs: list[dict[str, str]], *, sector: str | None = None) -> Mapped:
    out = Mapped()
    for i, s in enumerate(specs):
        key = canonical_label(s.get("label", ""))
        if key is None:
            continue
        if key == "transaction_type":
            out.transaction_type = out.transaction_type or _value_key("transaction_type", s["value"])
            out.used.add(i)
            continue
        if key == "seller_type":
            out.seller_type = _value_key("seller_type", s["value"])
            out.used.add(i)
            continue
        vals = normalize(key, s["value"], sector=sector)
        if key in {"address", "city"}:
            out.address.append(s["value"])
            out.used.add(i)
            continue
        for k, v in vals.items():
            if k not in out.attributes:
                out.attributes[k] = v
                out.evidence[k] = {"label": s["label"], "value": s["value"]}
                out.used.add(i)
    if "bedrooms" not in out.attributes and isinstance(out.attributes.get("rooms"), (int, float)):
        # Albanian "number of rooms" counts the living room too ("2+1" → 3 rooms)
        rooms = out.attributes["rooms"]
        out.attributes["bedrooms"] = max(int(rooms) - 1, 0) if rooms >= 2 else int(rooms)
        out.evidence["bedrooms"] = out.evidence.get("rooms", {})
    return out


# --- category ----------------------------------------------------------------------------------------------
# (keywords, category path), most specific first; checked against the live catalog before use
CATEGORY_WORDS: list[tuple[tuple[str, ...], str]] = [
    (("makina elektrike", "electric car", "auto elettrica", "voiture electrique", "elektroauto", "سيارة كهربائية"),
     "vehicles.electric_vehicles.electric_cars"),
    (("motorra", "motor ", "motocikleta", "motoçikleta", "motorcycle", "motorbike", "moto", "motocicletta", "moped",
      "skuter", "scooter", "motocikli", "мотори", "دراجة نارية", "دراجات نارية"), "vehicles.motorcycles"),
    (("kamion", "furgon", "autobus", "minibus", "truck", "lorry", "van", "camion", "furgone", "lkw", "kombi",
      "kamioni", "камион", "شاحنة", "فان"), "vehicles.commercial_vehicles"),
    (("makina", "makine", "automjete", "vetura", "veture", "automobil", "cars", "car", "auto", "automobili",
      "voiture", "pkw", "automobili", "аутомобили", "возила", "سيارات", "سيارة"), "vehicles.cars"),
    (("garsoniere", "garsonjere", "studio", "monolocale", "studio apartment", "استوديو"), "real_estate.residential.studios"),
    (("vila", "villa", "vile", "ville", "فيلا", "فلل"), "real_estate.residential.villas"),
    (("shtepi private", "shtepi", "shtëpi", "house", "houses", "casa indipendente", "casa", "maison", "haus",
      "kuca", "kuće", "куќа", "بيت", "منزل"), "real_estate.residential.houses"),
    (("ndarje qeraje", "cimer", "dhome me qera", "room", "stanza", "chambre", "zimmer", "soba", "غرفة"),
     "real_estate.residential.rooms"),
    (("zyre", "zyra", "office", "ufficio", "bureau", "buro", "kancelarija", "مكتب"), "real_estate.commercial.offices"),
    (("magazine", "depo", "warehouse", "capannone", "magazzino", "entrepot", "lager", "magacin", "مستودع"),
     "real_estate.commercial.warehouses"),
    (("dyqan", "lokal", "ambiente biznesi", "ambient biznesi", "njesi komerciale", "shop", "store", "negozio",
      "locale commerciale", "boutique", "laden", "poslovni prostor", "محل"), "real_estate.commercial.shops"),
    (("toke", "tokë", "truall", "land", "plot", "terreno", "terrain", "grundstuck", "plac", "zemljiste", "أرض"),
     "real_estate.land"),
    (("apartamente", "apartament", "apartment", "flat", "appartamento", "appartement", "wohnung", "stan", "стан",
      "شقة", "شقق"), "real_estate.residential.apartments"),
]


def category_candidates(*texts: str | None) -> list[str]:
    """Category paths in order of confidence: the breadcrumb wins over the title, the title over the text."""
    found: list[str] = []
    for t in texts:
        if not t:
            continue
        hay = " " + re.sub(r"[^\w\s]", " ", fold(t)) + " "
        for words, path in CATEGORY_WORDS:
            if path in found:
                continue
            if any((" " + fold(w).strip() + " ") in hay for w in words):
                found.append(path)
    return found


# --- AI mapping --------------------------------------------------------------------------------------------

AI_SYSTEM = """You fill in a marketplace listing form from an ad that the seller published on another website.
Rules:
- Use only facts written in the ad. Never guess, never invent, never use general knowledge about a model.
- Fill only the form fields listed under "form" and only those listed under "missing".
- For a field with "options", answer with one of the option values exactly (the "value", not the label).
- Numbers: plain numbers in the field's unit (mileage in km, area in m2, power in kW, engine in cc).
- For every value, give in "evidence" the exact words from the ad that support it (copied, at most 12 words).
- If the ad does not say it, leave the field out. An empty answer is fine.
Answer: {"attributes": {field: value}, "evidence": {field: "words from the ad"}}"""

AI_CATEGORY_SYSTEM = """You pick the category of a classified ad from a fixed list, and whether it is a sale or a rent.
Use only what the ad says. Answer: {"category": "<one path from the list, or null>",
"transaction_type": "sale" | "rent_long" | "rent_short" | null}. rent_short = by the day/night (holiday rental)."""


def _form_for_ai(ui_tx: dict[str, Any], missing: set[str]) -> list[dict[str, Any]]:
    rows = []
    for g in ui_tx.get("groups", []):
        for f in g.get("fields", []):
            if f["key"] not in missing:
                continue
            row: dict[str, Any] = {"key": f["key"], "label": (f.get("label") or {}).get("en") or f["key"],
                                   "type": f["widget"]}
            if f.get("options"):
                row["options"] = [{"value": o["value"], "label": (o.get("label") or {}).get("en") or o["value"]}
                                  for o in f["options"]][:120]
            for k in ("min", "max", "unit"):
                if k in f:
                    row[k] = f[k]
            rows.append(row)
    return rows


def _supported(value: Any, quote: str | None, hay: str, option_labels: list[str]) -> bool:
    """Keep an AI value only if the ad backs it: the quote is in the ad, or the number / option word is."""
    if quote and len(fold(quote)) >= 3 and re.sub(r"\s+", " ", fold(quote)).strip(" .\"'") in hay:
        return True
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        digits = str(int(value)) if float(value).is_integer() else str(value)
        return digits in hay.replace(" ", "").replace(".", "").replace(",", "")
    words = [fold(str(value)).replace("_", " "), *[fold(x) for x in option_labels]]
    return any(len(w) >= 3 and w in hay for w in words)


def ad_text(title: str | None, description: str | None, specs: list[dict[str, str]],
            breadcrumbs: list[str], price_text: str | None = None) -> str:
    lines = [f"Title: {title or ''}"]
    if breadcrumbs:
        lines.append("Category on the site: " + " > ".join(breadcrumbs))
    if price_text:
        lines.append(f"Price: {price_text}")
    lines += [f"{s['label']}: {s['value']}" for s in specs[:60]]
    if description:
        lines.append("Description:\n" + description[:3500])
    return "\n".join(lines)


async def ai_category(settings: Any, text: str, leaves: list[dict[str, str]]) -> tuple[str | None, str | None]:
    from vendii.modules.ai import llm

    if not llm.enabled(settings) or not leaves:
        return None, None
    listing = "\n".join(f"{c['path']} — {c['name']}" for c in leaves[:200])
    try:
        out = await asyncio.wait_for(llm.chat_json(settings, AI_CATEGORY_SYSTEM, [
            {"role": "user", "content": f"Categories:\n{listing}\n\nAd:\n{text[:4000]}"}],
            max_tokens=120, temperature=0.0), timeout=20)
    except TimeoutError:
        return None, None
    if not out:
        return None, None
    paths = {c["path"] for c in leaves}
    cat = out.get("category") if out.get("category") in paths else None
    tx = out.get("transaction_type") if out.get("transaction_type") in {"sale", "rent_long", "rent_short"} else None
    return cat, tx


async def ai_map(settings: Any, text: str, ui_tx: dict[str, Any], missing: set[str]) -> tuple[dict[str, Any], dict[str, str], str]:
    """(attributes, evidence, status) — status is "used", "off", "failed" or "not_needed"."""
    from vendii.modules.ai import llm

    if not missing:
        return {}, {}, "not_needed"
    if not llm.enabled(settings):
        return {}, {}, "off"
    form = _form_for_ai(ui_tx, missing)
    if not form:
        return {}, {}, "not_needed"
    payload = json.dumps({"form": form, "missing": sorted(missing)}, ensure_ascii=False)
    try:
        out = await asyncio.wait_for(llm.chat_json(settings, AI_SYSTEM, [
            {"role": "user", "content": f"{payload}\n\nAd:\n{text[:6000]}"}], max_tokens=900, temperature=0.0),
            timeout=25)
    except TimeoutError:
        return {}, {}, "failed"
    if not out or not isinstance(out.get("attributes"), dict):
        return {}, {}, "failed"
    hay = re.sub(r"\s+", " ", fold(text))
    ev: dict[str, Any] = out["evidence"] if isinstance(out.get("evidence"), dict) else {}
    by_key = {f["key"]: f for f in form}
    kept: dict[str, Any] = {}
    quotes: dict[str, str] = {}
    for k, v in out["attributes"].items():
        if k not in by_key or v in (None, "", [], {}):
            continue
        labels = [o["label"] for o in by_key[k].get("options", []) if o["value"] == v]
        quote = ev.get(k) if isinstance(ev.get(k), str) else None
        if not _supported(v, quote, hay, labels):
            continue
        kept[k] = v
        if quote:
            quotes[k] = quote[:120]
    return kept, quotes, "used"
