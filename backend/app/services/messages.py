"""Everything the agent says, in English and Hindi. Fixed texts keep the call predictable."""

from app.schemas.details import Language

SLOT_SPOKEN = {
    "English": {"10:00-12:00": "10 AM to 12 PM", "12:00-14:00": "12 PM to 2 PM",
                "14:00-16:00": "2 PM to 4 PM", "16:00-18:00": "4 PM to 6 PM"},
    "Hindi": {"10:00-12:00": "सुबह 10 से 12 बजे", "12:00-14:00": "दोपहर 12 से 2 बजे",
              "14:00-16:00": "दोपहर 2 से 4 बजे", "16:00-18:00": "शाम 4 से 6 बजे"},
}

MESSAGES: dict[str, dict[str, str]] = {
    "greeting": {
        "English": "Hello! This is the home appliance repair service. We are calling to confirm your repair visit "
                   "scheduled for tomorrow, {slot}.\nPress 1 to confirm your visit.\nPress 2 to cancel your visit.\n"
                   "Press 3 to reschedule your visit.",
        "Hindi": "नमस्ते! यह होम अप्लायंस रिपेयर सर्विस है। हम कल {slot} की आपकी रिपेयर विज़िट की पुष्टि के लिए फोन कर रहे हैं।\n"
                 "पुष्टि के लिए 1 दबाएँ।\nकैंसल करने के लिए 2 दबाएँ।\nसमय बदलने के लिए 3 दबाएँ।",
    },
    "menu": {"English": "Please press 1 to confirm your visit, 2 to cancel or 3 to reschedule.",
             "Hindi": "विज़िट की पुष्टि के लिए 1, कैंसल के लिए 2 या समय बदलने के लिए 3 दबाएँ।"},
    "wrong_key": {
        "English": "Sorry, {value} is not a valid option. Please press 1 to confirm, 2 to cancel or 3 to reschedule.",
        "Hindi": "माफ़ कीजिए, {value} सही विकल्प नहीं है। पुष्टि के लिए 1, कैंसल के लिए 2 या समय बदलने के लिए 3 दबाएँ।",
    },
    "not_understood": {
        "English": "Sorry, I did not understand that. Please press 1 to confirm, 2 to cancel or 3 to reschedule.",
        "Hindi": "माफ़ कीजिए, मैं समझ नहीं पाया। पुष्टि के लिए 1, कैंसल के लिए 2 या समय बदलने के लिए 3 दबाएँ।",
    },
    "confirmed": {"English": "Thank you. I need a few details for the technician.",
                  "Hindi": "धन्यवाद। तकनीशियन के लिए मुझे कुछ जानकारी चाहिए।"},
    "reschedule": {"English": "Sure, let us find another time.", "Hindi": "ज़रूर, हम दूसरा समय देखते हैं।"},
    "changed_mind": {
        "English": "No problem. I have not kept the earlier confirmation. Would you like to cancel the visit (press 2) or "
                   "choose another time (press 3)?",
        "Hindi": "कोई बात नहीं। मैंने पहले की पुष्टि हटा दी है। क्या आप विज़िट कैंसल करना चाहेंगे (2 दबाएँ) या दूसरा समय चुनना चाहेंगे (3 दबाएँ)?",
    },
    "cancelled": {"English": "Your visit is cancelled. Thank you for telling us. Goodbye!",
                  "Hindi": "आपकी विज़िट कैंसल कर दी गई है। बताने के लिए धन्यवाद। नमस्ते!"},
    "opted_out": {"English": "Understood. You will not get any more automated calls from us. Goodbye.",
                  "Hindi": "ठीक है। अब आपको हमारी ओर से कोई ऑटोमेटिक कॉल नहीं आएगी। नमस्ते।"},
    "ask_appliance_problem": {"English": "What is wrong with your appliance?", "Hindi": "आपके उपकरण में क्या खराबी है?"},
    "ask_address_landmark": {"English": "Is there a landmark near your address?", "Hindi": "आपके पते के पास कोई पहचान की जगह (लैंडमार्क) है?"},
    "ask_time_confirm": {
        "English": "Your visit is booked for {slot}. Does that time suit you, or would you prefer another slot?",
        "Hindi": "आपकी विज़िट {slot} के लिए बुक है। क्या यह समय ठीक है, या आप दूसरा स्लॉट चाहेंगे?",
    },
    "ask_time_open": {"English": "Which time tomorrow would you prefer: {options}?",
                      "Hindi": "कल आपको कौन सा समय ठीक रहेगा: {options}?"},
    "ask_time_ambiguous": {"English": "I want to book the right time. Which slot do you prefer: {options}?",
                           "Hindi": "मैं सही समय बुक करना चाहता हूँ। आपको कौन सा स्लॉट चाहिए: {options}?"},
    "ask_time_closed": {"English": "Our technicians visit between 10 AM and 6 PM. Which slot do you prefer: {options}?",
                        "Hindi": "हमारे तकनीशियन सुबह 10 से शाम 6 बजे तक आते हैं। आपको कौन सा स्लॉट चाहिए: {options}?"},
    "sorry_repeat": {"English": "Sorry, I did not catch that. {question}", "Hindi": "माफ़ कीजिए, मैं समझ नहीं पाया। {question}"},
    "slot_full": {"English": "Sorry, {slot} is already full tomorrow. I can offer {options}. Which one suits you?",
                  "Hindi": "माफ़ कीजिए, कल {slot} का स्लॉट भर चुका है। मैं {options} दे सकता हूँ। आपको कौन सा ठीक रहेगा?"},
    "booked": {"English": "All set. {technician} will visit you tomorrow, {slot}. Thank you!",
               "Hindi": "हो गया। {technician} कल {slot} आपके यहाँ आएँगे। धन्यवाद!"},
    "emergency": {
        "English": "This may be unsafe. Please stop using the appliance. If you can reach the switch safely, turn off the power "
                   "at the wall. Do not touch it if it is wet, sparking or smoking. If you see fire or heavy smoke, leave the "
                   "house and call 112. I am passing this to our staff now as urgent.",
        "Hindi": "यह खतरनाक हो सकता है। कृपया उपकरण का इस्तेमाल बंद कर दें। अगर सुरक्षित हो तो मेन स्विच से बिजली बंद कर दें। "
                 "उपकरण गीला हो या उसमें से चिंगारी या धुआँ निकल रहा हो तो उसे न छुएँ। आग या ज़्यादा धुआँ दिखे तो घर से बाहर निकलें "
                 "और 112 पर कॉल करें। मैं यह मामला अभी हमारी टीम को अर्जेंट के रूप में भेज रहा हूँ।",
    },
    "no_price": {
        "English": "I don’t have confirmed pricing information for that repair. Let me connect you with a human representative.",
        "Hindi": "उस रिपेयर की पक्की कीमत मेरे पास नहीं है। मैं आपको हमारे प्रतिनिधि से जोड़ता हूँ।",
    },
    "no_answer_found": {
        "English": "I don’t have confirmed information about that. Let me connect you with a human representative.",
        "Hindi": "इसके बारे में मेरे पास पक्की जानकारी नहीं है। मैं आपको हमारे प्रतिनिधि से जोड़ता हूँ।",
    },
    "handoff": {"English": "I am passing this to our staff. A person will help you with your visit. Thank you.",
                "Hindi": "मैं यह मामला हमारी टीम को दे रहा हूँ। हमारा प्रतिनिधि आपकी विज़िट में मदद करेगा। धन्यवाद।"},
}


def say(key: str, language: Language, **values: str) -> str:
    return MESSAGES[key][language].format(**values)


def spoken_slot(slot: str, language: Language) -> str:
    return SLOT_SPOKEN[language][slot]


def spoken_options(slots: list[str], language: Language) -> str:
    names = [spoken_slot(slot, language) for slot in slots]
    joiner = " या " if language == "Hindi" else " or "
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + joiner + names[-1]
