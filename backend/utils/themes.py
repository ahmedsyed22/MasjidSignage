"""TV colour themes.

The sync payload sends the chosen theme's colours, so a new theme here needs no new TV app.
Colours are "#RRGGBB" or "#AARRGGBB" (alpha first, like Android). The TV falls back to
Emerald for a missing theme or any colour it cannot read.
"""

DEFAULT_THEME = "emerald"

# role -> what it colours on the TV
ROLES = {
    "bg_top": "background gradient, top",
    "bg_middle": "background gradient, middle",
    "bg_bottom": "background gradient, bottom",
    "bg_deepest": "outer edge of the Iqamah takeover",
    "chip": "countdown bar and clock bar",
    "on_chip": "text on the countdown bar",
    "accent": "masjid name, Hijri date, titles, next prayer (gold)",
    "accent_deep": "lower end of the gold countdown gradient",
    "accent_soft": "next prayer row fill",
    "on_accent": "text on gold",
    "text": "normal text",
    "text_strong": "clock, big numbers, highlighted times",
    "text_dim": "labels and small print",
    "warning": "tomorrow caption, Iqamah change alerts",
    "warning_soft": "Iqamah change alert fill",
    "danger": "offline dot, errors",
    "panel": "card fill",
    "qr_label": "label text on white QR cards",
}

THEMES = {
    "emerald": {
        "label": "Emerald & Gold", "dark": True,
        "colors": {
            "bg_top": "#0B4A36", "bg_middle": "#062E22", "bg_bottom": "#041F17", "bg_deepest": "#020F0B",
            "chip": "#146C50", "on_chip": "#FFFFFF", "accent": "#E6C36A", "accent_deep": "#C9A14A",
            "accent_soft": "#40E6C36A", "on_accent": "#041F17", "text": "#F6F1E3", "text_strong": "#FFFFFF",
            "text_dim": "#B9D3C8", "warning": "#FFB74D", "warning_soft": "#33FFB74D", "danger": "#EF7B7B",
            "panel": "#26000000", "qr_label": "#041F17",
        },
    },
    "navy": {
        "label": "Midnight Navy & Gold", "dark": True,
        "colors": {
            "bg_top": "#173A66", "bg_middle": "#0D2546", "bg_bottom": "#06152B", "bg_deepest": "#030A16",
            "chip": "#245592", "on_chip": "#FFFFFF", "accent": "#E6C36A", "accent_deep": "#C9A14A",
            "accent_soft": "#40E6C36A", "on_accent": "#06152B", "text": "#F3F0E8", "text_strong": "#FFFFFF",
            "text_dim": "#B3C3DB", "warning": "#FFB74D", "warning_soft": "#33FFB74D", "danger": "#EF7B7B",
            "panel": "#2E000000", "qr_label": "#06152B",
        },
    },
    "maroon": {
        "label": "Maroon & Gold", "dark": True,
        "colors": {
            "bg_top": "#5E1828", "bg_middle": "#3E0E1A", "bg_bottom": "#24060D", "bg_deepest": "#120306",
            "chip": "#8C2A3E", "on_chip": "#FFFFFF", "accent": "#E6C36A", "accent_deep": "#C9A14A",
            "accent_soft": "#40E6C36A", "on_accent": "#24060D", "text": "#F6EEE6", "text_strong": "#FFFFFF",
            "text_dim": "#DDBFC3", "warning": "#FFB74D", "warning_soft": "#33FFB74D", "danger": "#FF8A80",
            "panel": "#2E000000", "qr_label": "#24060D",
        },
    },
    "charcoal": {
        "label": "Charcoal & Gold", "dark": True,
        "colors": {
            "bg_top": "#303034", "bg_middle": "#1E1E22", "bg_bottom": "#111113", "bg_deepest": "#08080A",
            "chip": "#4A4A52", "on_chip": "#FFFFFF", "accent": "#E6C36A", "accent_deep": "#C9A14A",
            "accent_soft": "#38E6C36A", "on_accent": "#141416", "text": "#F2F0EB", "text_strong": "#FFFFFF",
            "text_dim": "#BDBDC4", "warning": "#FFB74D", "warning_soft": "#33FFB74D", "danger": "#EF7B7B",
            "panel": "#0FFFFFFF", "qr_label": "#141416",
        },
    },
    "teal": {
        "label": "Teal & Sand", "dark": True,
        "colors": {
            "bg_top": "#0C4D52", "bg_middle": "#083639", "bg_bottom": "#042528", "bg_deepest": "#021315",
            "chip": "#17777D", "on_chip": "#FFFFFF", "accent": "#EBD3A2", "accent_deep": "#D2B47C",
            "accent_soft": "#3DEBD3A2", "on_accent": "#042528", "text": "#F5F1E8", "text_strong": "#FFFFFF",
            "text_dim": "#B3D3D4", "warning": "#FFC069", "warning_soft": "#33FFC069", "danger": "#FF8A80",
            "panel": "#29000000", "qr_label": "#042528",
        },
    },
    "light": {
        "label": "Daylight (cream & emerald)", "dark": False,
        "colors": {
            "bg_top": "#FCF9F1", "bg_middle": "#F5EFE1", "bg_bottom": "#ECE4D0", "bg_deepest": "#E2D8BF",
            "chip": "#146C50", "on_chip": "#FFFFFF", "accent": "#0B5A3E", "accent_deep": "#08442F",
            "accent_soft": "#1F0B5A3E", "on_accent": "#FFFFFF", "text": "#1F362D", "text_strong": "#0A241B",
            "text_dim": "#56695F", "warning": "#9A5800", "warning_soft": "#269A5800", "danger": "#C62828",
            "panel": "#9EFFFFFF", "qr_label": "#0A241B",
        },
    },
}

CHOICES = {key: t["label"] for key, t in THEMES.items()}


def resolve(masjid_theme, screen_theme=None):
    """Theme key for a screen: its own choice, else the masjid's, else Emerald."""
    for key in (screen_theme, masjid_theme):
        if key and key in THEMES:
            return key
    return DEFAULT_THEME


def payload_theme(masjid_theme, screen_theme=None):
    key = resolve(masjid_theme, screen_theme)
    t = THEMES[key]
    return {"id": key, "name": t["label"], "dark": t["dark"], "colors": dict(t["colors"])}

