"""Hindi and English understanding without an LLM.

These rules do two jobs:
1. They run the whole demo when there is no Gemini key, or when Gemini fails.
2. They act as a safety net beside Gemini for things that must never be missed:
   emergencies, "do not call me again", and vague times.

They cover the everyday phrases of this scenario, not all of Hindi or English.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

from app.config.settings import TIME_SLOTS
from app.schemas.details import DetailField, ExtractedReply, Intent, IntentResult, Language


def normalise(text: str) -> str:
    """Lower-case, straighten quotes, and unify the ways Hindi letters can be typed."""
    text = unicodedata.normalize("NFD", text).replace("\u093c", "").replace("\u0901", "\u0902")
    return unicodedata.normalize("NFC", text).replace("’", "'").lower().strip()


def has(text: str, *patterns: str) -> bool:
    return any(re.search(pattern, text) for pattern in patterns)


# --- Language ---------------------------------------------------------------

ROMAN_HINDI = {
    "hai", "hain", "nahi", "nahin", "mera", "meri", "mere", "ke", "ki", "ka", "ko", "paas", "kal",
    "subah", "shaam", "sham", "dopahar", "baje", "raha", "rahi", "mein", "aap", "mujhe", "karo",
    "haan", "kitna", "kya", "aana", "aaiye", "badbu", "pani", "paani",
}


def detect_language(text: str) -> Language:
    if re.search(r"[\u0900-\u097f]", text):
        return "Hindi"
    words = re.findall(r"[a-z]+", text.lower())
    return "Hindi" if sum(word in ROMAN_HINDI for word in words) >= 2 else "English"


# --- Emergencies ------------------------------------------------------------

EMERGENCY = (
    r"\bburn(ing|t|s)?\b", r"\bsmok(e|ing|es)\b", r"\bspark(s|ing|ed)?\b", r"\bfire\b", r"\bflames?\b",
    r"\bgas (leak|smell)", r"smell of gas", r"smell(s|ing)? (like |of )?gas",
    r"electric(al)? shock", r"\bshocks? (me|when)", r"(got|get|getting|gives?|giving) (me )?(a |an )?shock", r"\bexplod",
    r"जल(ने|ी|ा) की (बदबू|गंध|महक|स्मेल)", r"जल (रहा|रही|गया|गई)", r"धुआं|धुंआ|धुआ", r"चिंगारी", r"आग(?![ेाम])",
    r"करंट (लग|मार|आ)", r"गैस (लीक|की बदबू|की गंध)",
    r"jal(ne|i|a) ki (badbu|smell|mahak)", r"\bdhu+a+n?\b", r"chingari", r"\baag\b", r"current (lag|maar)",
)
NOT_AN_EMERGENCY = (
    r"\b(no|not any|without|there is no|there's no) (burning|burnt|smoke|sparks?|fire|gas)( smell| leak)?",
    r"\bfire (station|brigade|department|exit)\b",
)


def is_emergency(text: str) -> bool:
    cleaned = normalise(text)
    for pattern in NOT_AN_EMERGENCY:
        cleaned = re.sub(pattern, " ", cleaned)
    return has(cleaned, *EMERGENCY)


# --- Time -------------------------------------------------------------------

TimeKind = Literal["none", "slot", "ambiguous", "closed", "other_date"]


@dataclass
class TimeResult:
    kind: TimeKind
    slot: str | None = None
    candidates: list[str] = field(default_factory=list)


HOUR = r"(\d{1,2})(?::(\d{2}))?"
MERIDIEM = r"(a\.?m\b\.?|p\.?m\b\.?)"
CLOCK = r"(?:बजे|baje|o'?clock)"
OTHER_DATE = (
    r"day after( tomorrow)?", r"next (week|month|day|mon|tue|wed|thu|fri|sat|sun)", r"another (day|date)",
    r"(some|any) other (day|date)", r"different (day|date)", r"\b(mon|tues|wednes|thurs|fri|satur|sun)day\b",
    r"परसों", r"अगले (हफ्ते|सप्ताह|महीने|दिन)", r"(दूसरे|किसी और|और किसी) दिन", r"(सोम|मंगल|बुध|गुरु|शुक्र|शनि|रवि)वार",
    r"\bparson?\b", r"agle (hafte|din|mahine)", r"(dusre|kisi aur) din",
)
# Vague words, and the slots they could mean.
VAGUE = (
    (r"after (my )?lunch|लंच के बाद|(खाने|भोजन) के बाद|lunch ke baad|khane ke baad", ("14:00-16:00", "16:00-18:00")),
    (r"before (my )?lunch|लंच से पहले|lunch se pehle", ("10:00-12:00", "12:00-14:00")),
    (r"\bafternoon\b|दोपहर|\bdopahar\b", ("12:00-14:00", "14:00-16:00")),
    (r"\bmorning\b|सुबह|\bsubah\b|before noon", ("10:00-12:00",)),
    (r"\bevening\b|शाम|\bsha+m\b", ("16:00-18:00",)),
    (r"\bany ?time\b|whenever|कभी भी|kabhi bhi|\blater\b|sometime|some time|\bsoon\b", TIME_SLOTS),
)
HEDGE = r"\bmaybe\b|\bperhaps\b|\bprobably\b|not sure|शायद|\bshayad\b"


DAY_PART = rf"(?:morning|afternoon|evening|सुबह|दोपहर|शाम|subah|dopahar|sha+m|{HOUR}\s*(?:{MERIDIEM}|{CLOCK}))"
REFUSED_TIME = re.compile(
    rf"(?:\bnot|n't|\bcannot)\s+(?:be\s+)?(?:free|available|home|at home|possible|convenient|okay|ok|do|make)?\s*"
    rf"(?:it\s+)?(?:tomorrow\s+)?(?:in the|at|around|before)?\s*(?P<before>{DAY_PART})"
    rf"|(?P<after>{DAY_PART})\s*(?:slot|time|में|को|का समय|mein|ko)?\s*(?:is|will|does|would|do)?\s*(?:not\b|n't|नहीं|nah?in?\b)")
# (10, 0), (0, 2), (2, 4), (4, 6): "10 to 12" is clearly a slot even without "AM".
SLOT_EDGES = {(int(s[:2]) % 12, int(s[6:8]) % 12) for s in TIME_SLOTS}


def _to_24_hour(hour: int, meridiem: str | None, text: str) -> int | None:
    if hour > 23:
        return None
    if meridiem:
        is_pm = meridiem.startswith("p")
        return hour % 12 + (12 if is_pm else 0) if hour <= 12 else hour
    if hour > 12:
        return hour
    if has(text, r"शाम|\bsha+m\b|दोपहर|dopahar|evening|afternoon|रात|\braat\b|night"):
        return hour % 12 + 12
    if has(text, r"सुबह|subah|morning"):
        return hour
    # Visits run from 10 to 18, so a bare "3" means 15:00. "7" stays outside hours.
    return hour + 12 if 1 <= hour <= 5 else hour


def _slot_for(hour: int) -> str | None:
    return next((s for s in TIME_SLOTS if int(s[:2]) <= hour < int(s[6:8])), None)


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def parse_time(text: str, bare_number_is_time: bool = False) -> TimeResult:
    """Turn words about time into one slot, or say why that is not possible."""
    text = normalise(text)
    if has(text, *OTHER_DATE):
        return TimeResult("other_date")

    # "not free in the morning" / "morning is not possible": we know what to avoid, not what to book.
    refused = REFUSED_TIME.search(text)
    if refused:
        inner = parse_time(refused.group("before") or refused.group("after"))
        avoid = inner.candidates or [inner.slot]
        return TimeResult("ambiguous", candidates=[s for s in TIME_SLOTS if s not in avoid])

    # Ranges such as "10 to 12", "2-4 pm", "10 से 12 बजे"
    span = re.search(rf"{HOUR}\s*{MERIDIEM}?\s*(?:{CLOCK})?\s*(?:-|–|to|and|se|से)\s*{HOUR}\s*{MERIDIEM}?", text)
    if span and (bare_number_is_time or span.group(3) or span.group(6) or ":" in span.group()
                 or has(text, CLOCK, r"\bbetween\b|\bfrom\b|\bslot\b|के बीच")
                 or (int(span.group(1)) % 12, int(span.group(4)) % 12) in SLOT_EDGES):
        # "2-4 pm" puts pm on both numbers, but "10 to 12 pm" does not.
        first, last = int(span.group(1)), int(span.group(4))
        start_meridiem = span.group(3) or (span.group(6) if span.group(6) and first < last < 12 else None)
        start = _to_24_hour(first, start_meridiem, text)
        end = _to_24_hour(last, span.group(6), text)
        if start is not None and end is not None and end <= start and end <= 12:
            end += 12  # "4 to 6": the 6 follows the 4, so it is also in the evening
        if start is not None and end is not None and start < end:
            fits = [s for s in TIME_SLOTS if int(s[:2]) < end and int(s[6:8]) > start]
            if not fits:
                return TimeResult("closed", candidates=list(TIME_SLOTS))
            return TimeResult("slot", fits[0]) if len(fits) == 1 else TimeResult("ambiguous", candidates=fits)

    # Clock times such as "10 AM", "around 4", "2 बजे"
    hours: list[int] = []
    for match in re.finditer(rf"(\b(?:at|around|about|by|after|before|post)\s+)?(?<![\d:]){HOUR}\s*{MERIDIEM}?\s*({CLOCK})?", text):
        before, hour, minutes, meridiem, clock = match.groups()
        if not (before or minutes or meridiem or clock or bare_number_is_time):
            continue
        value = _to_24_hour(int(hour), meridiem, text)
        if value is None:
            continue
        tail = text[match.end():match.end() + 12]
        if (before or "").strip() in ("after", "post") or re.match(r"\s*(के बाद|ke baad)", tail):
            options = [s for s in TIME_SLOTS if int(s[:2]) >= value]
        elif (before or "").strip() in ("before", "by") or re.match(r"\s*(से पहले|के पहले|se pehle)", tail):
            options = [s for s in TIME_SLOTS if int(s[6:8]) <= value]
        else:
            hours.append(value)
            continue
        if not options:
            return TimeResult("closed", candidates=list(TIME_SLOTS))
        return TimeResult("slot", options[0]) if len(options) == 1 else TimeResult("ambiguous", candidates=options)
    if hours:
        slots = _unique([slot for hour in hours if (slot := _slot_for(hour))])
        if not slots:
            return TimeResult("closed", candidates=list(TIME_SLOTS))
        return TimeResult("slot", slots[0]) if len(slots) == 1 else TimeResult("ambiguous", candidates=slots)

    options = _unique([slot for pattern, slots in VAGUE[:-1] if re.search(pattern, text) for slot in slots])
    if not options and re.search(VAGUE[-1][0], text):
        options = list(TIME_SLOTS)
    if not options:
        return TimeResult("none")
    if len(options) == 1 and not re.search(HEDGE, text):
        return TimeResult("slot", options[0])
    return TimeResult("ambiguous", candidates=options)


# --- Intent -----------------------------------------------------------------

OPT_OUT = (
    r"(do not|don'?t|never|stop|quit) (ever )?(call|phone|ring|contact)(ing)?\b(?! (before|after|until|at|between))",
    r"remove (my|this) number", r"unsubscribe", r"(कॉल|फोन|फ़ोन) (मत|ना|न) कर", r"(दोबारा|फिर से|फिर) (कॉल|फोन) (मत|नहीं|न)",
    r"(call|phone) (mat|na) kar",
)
HUMAN = (
    r"\b(human|real person|representative|manager|supervisor|customer care|operator)\b",
    r"(speak|talk) (to|with) (a |an |some)?(one|person|agent|staff)", r"\ban agent\b",
    r"इंसान|प्रतिनिधि|मैनेजर|किसी (व्यक्ति|आदमी) से", r"\binsaan\b|kisi se baat",
)
QUESTION = (
    r"\bhow (much|many|long|do|can|should)\b", r"\bwhat('s| is| are| time| will)?\b", r"\bwhich\b", r"\bwhen (will|do|does|is|are)\b",
    r"\bdo you\b", r"\bis there\b", r"\bwill (the|you|someone)\b", r"\bdoes\b", r"\b(price|cost|charges?|fees?|policy|warranty)\b",
    r"कितन[ाेी]|क्या |कौन|कब |कैसे|नीति|कीमत|खर्च|वारंटी", r"\bkitn[aei]\b|\bkya\b|\bkaise\b|\bkharcha\b",
)
NOT_HOME = (
    r"(not|n't) (be |going to be )?(at )?home", r"(not|n't) be (there|around|available)", r"\bnot (available|there)\b",
    r"(going|will be) (out|away)\b", r"out of (town|station)", r"nobody (will be|is) (at )?home",
    r"घर (पर|में|पे) (कोई )?नहीं", r"बाहर (जा|रह|हूं)", r"ghar (pe|par|mein) (koi )?nah",
)
RESCHEDULE = (
    r"re-?schedul", r"(another|different|other|new) (time|slot)", r"(change|move|shift) (the |my |it|to )*(time|visit|slot|appointment|to\b)",
    r"postpone", r"(समय|टाइम) (बदल|चेंज)", r"(दूसर[ेा]|और) (समय|टाइम)", r"time (badal|change)", r"रीशेड्यूल|रिशेड्यूल",
)
CANCEL = (
    r"\bcancel", r"(don'?t|do not|no longer) (need|want)", r"(don'?t|do not) come", r"रद्द|कैंसल|कैंसिल", r"मत आ", r"नहीं चाहिए",
    r"nah?in? chahiye|\bmat aa",
)
YES = (
    r"^(yes|yeah|yep|yup|ok(ay)?|sure|confirm(ed)?|correct|right|fine|please confirm|that works|sounds good|one)\b",
    r"\b(i|we) (can )?confirm\b", r"\bthat('s| is) (fine|ok|okay|good)\b", r"\b(same|current) (time|slot)\b|\bkeep it\b",
    r"^(हां|हा|जी|ठीक|सही|बिल्कुल)", r"कन्फर्म|वही (समय|टाइम)", r"^(haa?n|ji|theek|thik)\b",
)
NO = (r"^(no|nope|nah|not really)\b", r"^(नहीं|ना|जी नहीं)", r"^(nah?in?)\b")


def classify_intent(text: str) -> IntentResult:
    language = detect_language(text)
    t = normalise(text)

    def result(intent: Intent) -> IntentResult:
        return IntentResult(intent=intent, language=language)

    if not re.search(r"\w", t):
        return result("unclear")
    if has(t, *OPT_OUT):
        return result("opt_out")
    if has(t, r"(don'?t|do not) cancel"):
        return result("confirm")
    if has(t, *HUMAN):
        return result("request_human")
    # "Can you come at 4?" is a time preference, not a question for the FAQ.
    if has(t, *QUESTION) and parse_time(t).kind == "none":
        return result("ask_question")
    # "I am not available in the morning" is a time preference.
    if has(t, *NOT_HOME) and not REFUSED_TIME.search(t):
        return result("not_home")
    if has(t, *RESCHEDULE):
        return result("reschedule")
    if has(t, *CANCEL):
        return result("cancel")
    if has(t, *NO) and not re.search(r"^(no|नहीं) (cooling|water|power|heat|sound)", t):
        return result("provide_details" if parse_time(t).kind != "none" else "decline")
    if has(t, *YES):
        return result("confirm")
    if t.endswith("?") and parse_time(t).kind == "none":
        return result("ask_question")
    return result("provide_details")


# --- Details ----------------------------------------------------------------

APPLIANCES = (
    (r"washing machine|washer|(वॉशिंग|वाशिंग|वाॅशिंग) मशीन", "Washing machine"), (r"fridge|refrigerator|फ्रिज|रेफ्रिजरेटर", "Refrigerator"),
    (r"\ba\.?c\b|air ?condition|एसी|ए\.सी", "Air conditioner"), (r"microwave|oven|माइक्रोवेव|ओवन", "Microwave"),
    (r"geyser|water heater|गीजर", "Water heater"), (r"\btv\b|television|टीवी|टेलीविजन", "Television"), (r"machine|मशीन", "Machine"),
)
# Hindi faults and their English meaning. Emergencies come first.
HINDI_FAULTS = (
    (r"जल(ने|ी|ा) की|jal(ne|i|a) ki|जल (रहा|रही)", "has a burning smell"), (r"धुआं|धुंआ|dhua", "giving off smoke"), (r"चिंगारी|chingari", "sparking"),
    (r"करंट|current (lag|maar)", "giving electric shocks"),
    (r"पानी (बाहर )?(नहीं|नही) निकल|पानी निकल (नहीं|नही)|pa+ni (nah?in?|nahi) nikal", "not draining"),
    (r"ठंड[ाीे]?( पानी)? (नहीं|नही)|ठंडक नहीं|thand[ai] nah", "not cooling"), (r"गर[ममे](ी)? (नहीं|नही)|garam nah", "not heating"),
    (r"(चालू|स्टार्ट|ऑन) (नहीं|नही)|(chalu|start|on) nah", "not turning on"), (r"घूम (नहीं|नही)|(नहीं|नही) घूम|ghoom nah|nahi ghoom", "not spinning"),
    (r"लीक|टपक|रिस रह|leak|tapak", "leaking"), (r"आवाज|शोर|awaa?z", "making noise"),
    (r"(काम|चल) (नहीं|नही)|खराब|बंद (हो|पड़|है)|(kaam|chal) nah|kharab|band ho", "not working"),
)
FAULT_WORDS = (
    r"\bnot\b|n't\b|\bno (cooling|water|power|heat|sound|picture|display)\b|\bwon'?t\b|\bstopp?(ed|s)?\b|\bstuck\b|\bbroken?\b|\bbroke\b|\bdead\b",
    r"leak|noise|nois(y|e)|vibrat|shak(e|ing)|smell|\berror\b|\bfault|\bproblem with\b|\bissue\b|\bdamage|\btrip(s|ping)?\b|\bslow\b|\bcrack|\bjam",
    r"overheat|\bdrain|\bspin|\bcool|\bheat|\bburn|\bsmok|\bspark|\bshock|\bflicker|\brust",
)
# "not free", "not possible": about the customer's day, not about the appliance.
NOT_A_FAULT = r"(not|n't|नहीं) (be )?(free|available|home|at home|possible|convenient|suitable|sure|ok|okay)\b|not suit|same time|can('t|not) (do|make)"
NOT_AN_ANSWER = r"^(i )?(really )?(don'?t|do not) (know|remember)|^no idea|^not sure|^hmm+|^um+|^what\b|पता नहीं|मालूम नहीं|(pata|maloom|malum) nah"

STOP_LANDMARK = (r"(?=\s*(?:[,.;।\n]|$|\b(?:around|at|after|before|by|from|between)\s+(?:\d|lunch|noon)|\bin the (?:morning|afternoon|evening)|"
                 r"\b(?:and|but|please|come|any ?time|sometime|tomorrow|maybe)\b|\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m|p\.m|to\b|-)))")
LANDMARK_EN = re.compile(rf"\b(?:near(?:by)?|opposite(?: to)?|opp\.?|behind|beside|next to|in front of|close to|across from|adjacent to)\s+.+?{STOP_LANDMARK}", re.I)
LANDMARK_HI = re.compile(r"([^,.;।\n]+?)\s+(के पास|के सामने|के पीछे|के बगल में|के (?:नज़दीक|नजदीक|नज़दीक)|के करीब|ke pa+s|ke sa+mne|ke pee?che|ke bagal mein)(?:\s+(?:में|ही))?", re.I)
APPLIANCE_PARTS = r"(near|behind|beside|next to|in front of|close to) (the |my )?(door|drum|bottom|motor|back|top|compressor|hose|pipe|wall|plug|switch)\b"
TIME_WORDS = re.compile(
    rf"(?:please )?(?:come |visit )?(?:\b(?:at|around|about|by|after|before|between|from|in the|sometime|कल)\s+)*"
    rf"(?:\d{{1,2}}(?::\d{{2}})?\s*(?:(?:am|pm|a\.m\.?|p\.m\.?|बजे|baje|o'?clock)\b|बजे|(?=\s*(?:-|–|to|से)\s*\d))(?:\s*(?:-|–|to|से)\s*\d{{1,2}}(?::\d{{2}})?\s*(?:am|pm|बजे)?)?"
    rf"|(?:at|around|after|before)\s+\d{{1,2}}(?::\d{{2}})?\b|\blunch\b|\bmorning\b|\bafternoon\b|\bevening\b|\bany ?time\b|सुबह|शाम(?: को)?|दोपहर(?: को| में)?|लंच|कभी भी)"
    rf"(?:\s*(?:के बाद|से पहले|के बीच|maybe|please|tomorrow))*", re.I)
FILLER_START = re.compile(r"^(?:(?:hi|hello|yes|yeah|ok|okay|sure|well|so|and|but|actually|please|also|हां|हाँ|जी|और|the problem is(?: that)?|it's that|मेरा घर|घर|हमारा घर|mera ghar|ghar|my house is|my home is|it is|it's|we are|we're|i am|i'm|landmark is|the landmark is|address is|my|our|the|मेरी|मेरा|हमारी|meri|mera)[\s,]+)+", re.I)


def _tidy(text: str) -> str:
    return FILLER_START.sub("", text.strip(" ,.;।-\n")).strip(" ,.;।-\n")


def _find_landmark(text: str) -> tuple[str | None, str]:
    """Return the landmark and the rest of the text without it."""
    match = LANDMARK_EN.search(text)
    if match and not re.match(APPLIANCE_PARTS, match.group(), re.I):
        found = match.group().strip(" ,.;।")
        return found[0].upper() + found[1:], text[:match.start()] + " , " + text[match.end():]
    match = LANDMARK_HI.search(text)
    if match:
        # Drop an earlier sentence that had no punctuation: "... निकल रहा है सिटी मॉल के पास"
        before = re.split(r"(?:\s(?:है|हैं|हूँ|hai|hain)\s)", match.group(1))
        place = _tidy(before[-1])
        if place:
            rest = text[:match.start()] + match.group(1)[: -len(before[-1])] + " , " + text[match.end():]
            return f"{place} {match.group(2)}", rest
    return None, text


def _find_problem(text: str, asked: bool) -> str | None:
    """Describe the fault. Never guess: an appliance name alone is not a fault."""
    t = normalise(text)
    appliance = next((name for pattern, name in APPLIANCES if re.search(pattern, t)), None)
    if detect_language(text) == "Hindi":
        faults = [english for pattern, english in HINDI_FAULTS if re.search(pattern, t)]
        if faults:
            if len(faults) > 1 and "not working" in faults:
                faults.remove("not working")
            return f"{appliance or 'Appliance'} {' and '.join(faults)}"
    clauses = [c for c in (_tidy(part) for part in re.split(r"[,.;।\n]", text)) if c and not has(normalise(c), NOT_A_FAULT)]
    useful = [c for c in clauses if len(c.split()) >= 2 and has(normalise(c), *FAULT_WORDS)]
    if not useful and asked:
        useful = [c for c in clauses if len(c.split()) >= 3 and not has(normalise(c), r"^(है|हैं|hai)$")]
    if not useful:
        return None
    problem = "; ".join(useful)
    return problem[0].upper() + problem[1:]


def extract_details(text: str, asked_field: DetailField | None = None) -> ExtractedReply:
    language = detect_language(text)
    emergency = is_emergency(text)
    if has(normalise(text), NOT_AN_ANSWER):
        return ExtractedReply(language=language, is_emergency=emergency, confidence=0.3)

    is_statement = classify_intent(text).intent == "provide_details"
    time = parse_time(text, bare_number_is_time=asked_field == "preferred_time_slot")
    landmark, rest = _find_landmark(text)
    without_time = TIME_WORDS.sub(" , ", rest) if time.kind != "none" else rest
    problem = _find_problem(without_time, asked=asked_field == "appliance_problem" and is_statement)

    confidence = 0.95
    if landmark is None and asked_field == "address_landmark" and problem is None and time.kind == "none":
        # We asked for a landmark, so a plain "City Mall" is the answer.
        candidate = _tidy(without_time)
        if len(candidate) >= 3 and is_statement:
            landmark, confidence = candidate, 0.85
    if time.kind in ("ambiguous", "closed"):
        confidence = 0.6
    if problem is None and landmark is None and time.kind == "none":
        confidence = 0.3
    return ExtractedReply(
        appliance_problem=problem, address_landmark=landmark,
        time_phrase=text if time.kind != "none" else None, preferred_time_slot=time.slot,
        language=language, is_emergency=emergency, confidence=confidence,
    )
