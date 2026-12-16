"""60+ caption styles for ClipForge burned-in subtitles.

Every style converts to an ASS subtitle style for ffmpeg/libass:
font, size, colours, outline, shadow, background box, position,
bold/italic and karaoke word-highlight colour.

Pick by name (``--caption-style hormozi-yellow``) or number
(``--caption-style 1``). ``--list-styles`` prints them all.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CaptionStyle:
    name: str
    font: str = "DejaVu Sans"
    size: int = 64
    primary: str = "FFFFFF"      # text colour RRGGBB
    highlight: str = "FFD400"    # karaoke word-highlight colour
    outline: str = "000000"
    outline_width: int = 4
    shadow: int = 2
    box: str | None = None       # background box colour, None = no box
    alignment: int = 2           # ASS: 2 bottom-centre, 5 middle, 8 top
    margin_v: int = 320
    bold: bool = True
    italic: bool = False
    karaoke: bool = False
    uppercase: bool = False

    def ass_colour(self, rgb: str, alpha: str = "00") -> str:
        """RRGGBB -> ASS &HAABBGGRR."""
        r, g, b = rgb[0:2], rgb[2:4], rgb[4:6]
        return f"&H{alpha}{b}{g}{r}".upper()

    def ass_style_line(self, style_name: str = "Caption") -> str:
        border_style = 3 if self.box else 1
        back = self.ass_colour(self.box, "40") if self.box else "&H80000000"
        return (
            f"Style: {style_name},{self.font},{self.size},"
            f"{self.ass_colour(self.primary)},"
            f"{self.ass_colour(self.highlight)},"
            f"{self.ass_colour(self.outline)},{back},"
            f"{-1 if self.bold else 0},{-1 if self.italic else 0},0,0,"
            f"100,100,0,0,{border_style},{self.outline_width},{self.shadow},"
            f"{self.alignment},60,60,{self.margin_v},1"
        )


def _s(name, **kw):
    return CaptionStyle(name=name, **kw)


# Curated famous styles first, then generated colour/position families.
_CURATED = [
    _s("viral-yellow-pop", primary="FFE600", highlight="FF3D00", size=76,
       outline_width=7, shadow=3, karaoke=True, uppercase=True, margin_v=380),
    _s("karaoke-gold", primary="FFFFFF", highlight="FFC400", size=70,
       outline_width=6, karaoke=True, uppercase=True, margin_v=340),
    _s("clean-subtitle", size=56, outline_width=0, box="000000",
       bold=False, margin_v=260),
    _s("bold-white-stroke", highlight="00E5FF", size=80, outline_width=9,
       uppercase=True, margin_v=400),
    _s("sunset-pop", primary="FFAB40", highlight="FF1744", size=70,
       outline="3E2723", outline_width=5, shadow=3, karaoke=True,
       uppercase=True, margin_v=340),
    _s("mint-fresh", primary="B9F6CA", highlight="00E676", size=66,
       outline="00331A", outline_width=4, karaoke=True, margin_v=320),
    _s("royal-purple", primary="EA80FC", highlight="FFD740", size=68,
       outline="2A0A4D", outline_width=5, shadow=3, uppercase=True,
       margin_v=340),
    _s("red-punch", primary="FF1744", highlight="FFFFFF", size=74,
       outline_width=7, shadow=3, uppercase=True, margin_v=380),
    _s("sky-clean", primary="E1F5FE", highlight="03A9F4", size=64,
       outline="0D2B45", outline_width=4, karaoke=True, margin_v=320),
    _s("mono-type", font="DejaVu Sans Mono", primary="CCFF90", size=58,
       outline_width=0, box="102010", margin_v=300),
    _s("hormozi-yellow", primary="FFD400", highlight="FFFFFF", size=72,
       outline_width=6, uppercase=True, margin_v=380),
    _s("mrbeast-bold", size=78, outline_width=8, uppercase=True, margin_v=420),
    _s("karaoke-pop", karaoke=True, primary="FFFFFF", highlight="00E5FF",
       size=68, outline_width=5),
    _s("karaoke-yellow", karaoke=True, primary="FFFFFF", highlight="FFD400",
       size=68, outline_width=5, uppercase=True),
    _s("minimal-white", size=52, bold=False, outline_width=2, shadow=0,
       margin_v=240),
    _s("neon-glow", primary="39FF14", highlight="FF10F0", outline="0A2A0A",
       outline_width=3, shadow=4, size=66),
    _s("neon-pink", primary="FF71CE", highlight="01CDFE", outline="2A0A2A",
       outline_width=3, shadow=4, size=66),
    _s("typewriter", font="DejaVu Sans Mono", size=56, bold=False,
       box="000000", primary="00FF66", outline_width=0),
    _s("cinematic", font="DejaVu Serif", size=54, bold=False, italic=True,
       outline_width=2, margin_v=200),
    _s("news-ticker", box="C00000", size=56, alignment=2, margin_v=120,
       outline_width=0, uppercase=True),
    _s("podcast-clean", box="000000", size=58, outline_width=0, margin_v=300),
    _s("podcast-yellow", box="FFD400", primary="000000", outline="FFD400",
       size=58, outline_width=0, uppercase=True),
    _s("top-banner", alignment=8, margin_v=180, size=64, uppercase=True),
    _s("center-punch", alignment=5, margin_v=0, size=84, outline_width=8,
       uppercase=True),
    _s("bottom-safe", size=60, margin_v=520),  # above Shorts UI buttons
    _s("red-alert", primary="FF2222", highlight="FFFFFF", size=72,
       outline_width=6, uppercase=True),
    _s("gold-luxury", font="DejaVu Serif", primary="D4AF37", size=62,
       outline="3A2A00", outline_width=3),
    _s("ice-blue", primary="AEE9FF", highlight="FFFFFF", outline="00334D",
       size=64),
    _s("fire-orange", primary="FF7B00", highlight="FFE600", outline="4D1A00",
       size=68, uppercase=True),
    _s("purple-haze", primary="C77DFF", highlight="FFFFFF", outline="2A0A4D",
       size=64),
    _s("green-screen", primary="00FF41", font="DejaVu Sans Mono", size=56,
       outline="003B00"),
    _s("retro-vhs", font="DejaVu Sans Mono", primary="FFF6D5", size=58,
       outline="7A2E2E", italic=True),
    _s("comic-pop", primary="FFF200", outline="000000", outline_width=7,
       size=74, uppercase=True, shadow=4),
    _s("soft-shadow", size=58, outline_width=0, shadow=6, bold=False),
    _s("outline-only", primary="FFFFFF", outline_width=10, size=70,
       uppercase=True),
    _s("karaoke-fire", karaoke=True, primary="FFFFFF", highlight="FF4500",
       size=70, outline_width=6, uppercase=True),
    _s("karaoke-mint", karaoke=True, primary="EFFFFF", highlight="2EE6A8",
       size=64),
    _s("karaoke-royal", karaoke=True, primary="FFFFFF", highlight="7B2FF7",
       size=66),
    _s("urdu-classic", primary="FFF8E1", highlight="FFD400", size=66,
       outline_width=5),
    _s("urdu-green", primary="FFFFFF", highlight="00C853", box="004D40",
       size=62, outline_width=0),
]

_COLOURS = [
    ("crimson", "DC143C"), ("royal-blue", "4169E1"), ("emerald", "00A86B"),
    ("amber", "FFBF00"), ("magenta", "FF00FF"), ("cyan", "00FFFF"),
    ("lime", "BFFF00"), ("coral", "FF7F50"), ("violet", "8F00FF"),
    ("turquoise", "40E0D0"), ("rose", "FF007F"), ("sky", "87CEEB"),
    ("peach", "FFDAB9"), ("mint", "98FF98"), ("lavender", "E6E6FA"),
    ("bronze", "CD7F32"), ("silver", "C0C0C0"), ("olive", "B5C000"),
    ("navy-pop", "7FB2FF"), ("blood-orange", "FF4D00"),
]

_GENERATED = []
for i, (cname, hexv) in enumerate(_COLOURS):
    _GENERATED.append(_s(f"{cname}-bold", primary=hexv, size=68,
                         outline_width=6, uppercase=(i % 2 == 0)))
    _GENERATED.append(_s(f"{cname}-box", box=hexv, primary="000000"
                         if cname in ("amber", "lime", "peach", "mint",
                                      "lavender", "silver", "sky")
                         else "FFFFFF",
                         outline=hexv, outline_width=0, size=60))

STYLES: list[CaptionStyle] = _CURATED + _GENERATED  # 30 + 40 = 70 styles
_BY_NAME = {s.name: s for s in STYLES}


def get_style(name_or_number: str | int | None) -> CaptionStyle:
    """Resolve a style by name or 1-based number; default hormozi-yellow."""
    if name_or_number is None:
        return STYLES[0]
    text = str(name_or_number).strip().lower()
    if text.isdigit():
        idx = int(text) - 1
        if 0 <= idx < len(STYLES):
            return STYLES[idx]
        raise ValueError(
            f"caption style number must be 1-{len(STYLES)}, got {text}")
    if text in _BY_NAME:
        return _BY_NAME[text]
    raise ValueError(
        f"unknown caption style '{text}'. Run --list-styles to see all "
        f"{len(STYLES)} styles.")


def list_styles() -> str:
    lines = [f"{len(STYLES)} caption styles (use name or number):"]
    for i, s in enumerate(STYLES, 1):
        tags = []
        if s.karaoke:
            tags.append("karaoke")
        if s.box:
            tags.append("box")
        if s.alignment == 8:
            tags.append("top")
        if s.alignment == 5:
            tags.append("center")
        suffix = f"  [{', '.join(tags)}]" if tags else ""
        lines.append(f"{i:>3}. {s.name}{suffix}")
    return "\n".join(lines)
