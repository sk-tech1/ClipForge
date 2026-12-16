"""ClipForge languages: 8 languages, captions and SEO in each one."""
from __future__ import annotations

LANGUAGES = {
    "en": {"name": "English", "whisper": "en", "rtl": False,
           "hook_words": ["never", "nobody", "secret", "shocking", "truth",
                          "mistake", "free", "why", "how", "stop", "warning"],
           "comment": "Do you agree or not? Tell me in the comments 👇",
           "tags": ["shorts", "viral", "clip", "fyp", "trending"]},
    "roman-urdu": {"name": "Roman Urdu", "whisper": "ur", "rtl": False,
           "hook_words": ["kabhi", "koi", "raaz", "sach", "galti", "muft",
                          "hairan", "kyun", "kese", "ruk"],
           "comment": "Aap ke khayal me ye baat sahi hai ya ghalat? Comment me batao 👇",
           "tags": ["shorts", "viral", "urdu", "pakistan", "romanurdu"]},
    "ur": {"name": "Urdu", "whisper": "ur", "rtl": True,
           "hook_words": ["کبھی", "کوئی", "راز", "سچ", "غلطی", "مفت", "کیوں"],
           "comment": "آپ کے خیال میں یہ بات صحیح ہے یا غلط؟ کمنٹ میں بتائیں 👇",
           "tags": ["shorts", "viral", "urdu", "pakistan"]},
    "hi": {"name": "Hindi", "whisper": "hi", "rtl": False,
           "hook_words": ["kabhi", "koi", "raaz", "sach", "galti", "muft",
                          "kyun", "kaise"],
           "comment": "Aapko kya lagta hai, ye sahi hai ya galat? Comment karo 👇",
           "tags": ["shorts", "viral", "hindi", "india"]},
    "ar": {"name": "Arabic", "whisper": "ar", "rtl": True,
           "hook_words": ["أبدا", "سر", "حقيقة", "خطأ", "مجاني", "لماذا"],
           "comment": "هل توافق أم لا؟ أخبرني في التعليقات 👇",
           "tags": ["shorts", "viral", "arabic"]},
    "es": {"name": "Spanish", "whisper": "es", "rtl": False,
           "hook_words": ["nunca", "nadie", "secreto", "verdad", "error",
                          "gratis", "porque", "como"],
           "comment": "¿Estás de acuerdo o no? Cuéntame en los comentarios 👇",
           "tags": ["shorts", "viral", "espanol"]},
    "tr": {"name": "Turkish", "whisper": "tr", "rtl": False,
           "hook_words": ["asla", "kimse", "sir", "gercek", "hata",
                          "ucretsiz", "neden", "nasil"],
           "comment": "Katılıyor musun, katılmıyor musun? Yorumlarda söyle 👇",
           "tags": ["shorts", "viral", "turkce"]},
    "pt": {"name": "Portuguese", "whisper": "pt", "rtl": False,
           "hook_words": ["nunca", "ninguem", "segredo", "verdade", "erro",
                          "gratis", "porque"],
           "comment": "Você concorda ou não? Me conta nos comentários 👇",
           "tags": ["shorts", "viral", "portugues"]},
}

ALIASES = {"urdu": "roman-urdu", "romanurdu": "roman-urdu",
           "english": "en", "hindi": "hi", "arabic": "ar",
           "spanish": "es", "turkish": "tr", "portuguese": "pt"}


def get_language(code: str | None) -> dict:
    code = (code or "en").lower().strip()
    code = ALIASES.get(code, code)
    if code not in LANGUAGES:
        raise ValueError(
            f"Language '{code}' is not available. Available: {', '.join(LANGUAGES)}")
    return {"code": code, **LANGUAGES[code]}


def list_languages() -> str:
    lines = [f"{len(LANGUAGES)} languages:"]
    for code, info in LANGUAGES.items():
        lines.append(f"  {code:12s} {info['name']}")
    return "\n".join(lines)
