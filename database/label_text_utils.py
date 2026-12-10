# database/label_text_utils.py
"""Arabic-safe font loading, contextual shaping, BiDi ordering, and Pillow text drawing for barcode labels."""

import os
import re
import sys

try:
    from PIL import Image, ImageDraw, ImageFont, features as pil_features
except ImportError:
    Image = ImageDraw = ImageFont = pil_features = None

try:
    import arabic_reshaper as _arabic_reshaper
except ImportError:
    _arabic_reshaper = None

try:
    from bidi.algorithm import get_display as _bidi_get_display
except ImportError:
    _bidi_get_display = None

_ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
_HARAKAT = frozenset(
    "\u0610\u0611\u0612\u0613\u0614\u0615\u0616\u0617\u0618\u0619\u061A"
    "\u064B\u064C\u064D\u064E\u064F\u0650\u0651\u0652\u0653\u0654\u0655"
    "\u0656\u0657\u0658\u0659\u065A\u065B\u065C\u065D\u065E\u065F\u0670"
)

# Unicode Arabic Presentation Forms-B: (isolated, final, initial, medial)
_ARABIC_FORMS = {
    "\u0621": ("\uFE80", None, None, None),         # HAMZA
    "\u0622": ("\uFE81", "\uFE82", None, None),     # ALEF WITH MADDA
    "\u0623": ("\uFE83", "\uFE84", None, None),     # ALEF WITH HAMZA ABOVE
    "\u0624": ("\uFE85", "\uFE86", None, None),     # WAW WITH HAMZA ABOVE
    "\u0625": ("\uFE87", "\uFE88", None, None),     # ALEF WITH HAMZA BELOW
    "\u0626": ("\uFE89", "\uFE8A", "\uFE8B", "\uFE8C"),  # YEH WITH HAMZA ABOVE
    "\u0627": ("\uFE8D", "\uFE8E", None, None),     # ALEF
    "\u0628": ("\uFE8F", "\uFE90", "\uFE91", "\uFE92"),  # BEH
    "\u0629": ("\uFE93", "\uFE94", None, None),     # TEH MARBUTA
    "\u062A": ("\uFE95", "\uFE96", "\uFE97", "\uFE98"),  # TEH
    "\u062B": ("\uFE99", "\uFE9A", "\uFE9B", "\uFE9C"),  # THEH
    "\u062C": ("\uFE9D", "\uFE9E", "\uFE9F", "\uFEA0"),  # JEEM
    "\u062D": ("\uFEA1", "\uFEA2", "\uFEA3", "\uFEA4"),  # HAH
    "\u062E": ("\uFEA5", "\uFEA6", "\uFEA7", "\uFEA8"),  # KHAH
    "\u062F": ("\uFEA9", "\uFEAA", None, None),     # DAL
    "\u0630": ("\uFEAB", "\uFEAC", None, None),     # THAL
    "\u0631": ("\uFEAD", "\uFEAE", None, None),     # REH
    "\u0632": ("\uFEAF", "\uFEB0", None, None),     # ZAIN
    "\u0633": ("\uFEB1", "\uFEB2", "\uFEB3", "\uFEB4"),  # SEEN
    "\u0634": ("\uFEB5", "\uFEB6", "\uFEB7", "\uFEB8"),  # SHEEN
    "\u0635": ("\uFEB9", "\uFEBA", "\uFEBB", "\uFEBC"),  # SAD
    "\u0636": ("\uFEBD", "\uFEBE", "\uFEBF", "\uFEC0"),  # DAD
    "\u0637": ("\uFEC1", "\uFEC2", "\uFEC3", "\uFEC4"),  # TAH
    "\u0638": ("\uFEC5", "\uFEC6", "\uFEC7", "\uFEC8"),  # ZAH
    "\u0639": ("\uFEC9", "\uFECA", "\uFECB", "\uFECC"),  # AIN
    "\u063A": ("\uFECD", "\uFECE", "\uFECF", "\uFED0"),  # GHAIN
    "\u0640": ("\u0640", "\u0640", "\u0640", "\u0640"),  # TATWEEL
    "\u0641": ("\uFED1", "\uFED2", "\uFED3", "\uFED4"),  # FEH
    "\u0642": ("\uFED5", "\uFED6", "\uFED7", "\uFED8"),  # QAF
    "\u0643": ("\uFED9", "\uFEDA", "\uFEDB", "\uFEDC"),  # KAF
    "\u0644": ("\uFEDD", "\uFEDE", "\uFEDF", "\uFEE0"),  # LAM
    "\u0645": ("\uFEE1", "\uFEE2", "\uFEE3", "\uFEE4"),  # MEEM
    "\u0646": ("\uFEE5", "\uFEE6", "\uFEE7", "\uFEE8"),  # NOON
    "\u0647": ("\uFEE9", "\uFEEA", "\uFEEB", "\uFEEC"),  # HEH
    "\u0648": ("\uFEED", "\uFEEE", None, None),     # WAW
    "\u0649": ("\uFEEF", "\uFEF0", None, None),     # ALEF MAKSURA
    "\u064A": ("\uFEF1", "\uFEF2", "\uFEF3", "\uFEF4"),  # YEH
    "\u067E": ("\uFB56", "\uFB57", "\uFB58", "\uFB59"),  # PEH
    "\u0686": ("\uFB7A", "\uFB7B", "\uFB7C", "\uFB7D"),  # TCHEH
    "\u0698": ("\uFB8A", "\uFB8B", None, None),     # JEH
    "\u06A9": ("\uFB8E", "\uFB8F", "\uFB90", "\uFB91"),  # KEHEH
    "\u06AF": ("\uFB92", "\uFB93", "\uFB94", "\uFB95"),  # GAF
    "\u06CC": ("\uFBFC", "\uFBFD", "\uFBFE", "\uFBFF"),  # FARSI YEH
}

_LAM_ALEF_LIGATURES = {
    "\u0622": ("\uFEF5", "\uFEF6"),  # LAM + ALEF MADDA
    "\u0623": ("\uFEF7", "\uFEF8"),  # LAM + ALEF HAMZA ABOVE
    "\u0625": ("\uFEF9", "\uFEFA"),  # LAM + ALEF HAMZA BELOW
    "\u0627": ("\uFEFB", "\uFEFC"),  # LAM + ALEF
}

_MIRROR_PAIRS = str.maketrans("()[]{}<>", ")(][}{><")


def contains_arabic(text: str) -> bool:
    return bool(text and _ARABIC_RE.search(text))


def _has_raqm() -> bool:
    if pil_features is None:
        return False
    try:
        return bool(pil_features.check("raqm"))
    except Exception:
        return False


def _reshape_arabic_builtin(text: str) -> str:
    """Contextual Arabic letter joining with Lam-Alef ligatures (zero external deps)."""
    # Strip combining marks only for neighbor lookup while preserving them in output
    chars = list(text)
    n = len(chars)
    out = []
    i = 0

    def prev_base_idx(idx: int) -> int:
        j = idx - 1
        while j >= 0 and chars[j] in _HARAKAT:
            j -= 1
        return j

    def next_base_idx(idx: int) -> int:
        j = idx + 1
        while j < n and chars[j] in _HARAKAT:
            j += 1
        return j

    while i < n:
        ch = chars[i]
        if ch not in _ARABIC_FORMS:
            out.append(ch)
            i += 1
            continue

        p_idx = prev_base_idx(i)
        connect_prev = (
            p_idx >= 0
            and chars[p_idx] in _ARABIC_FORMS
            and _ARABIC_FORMS[chars[p_idx]][2] is not None
        )

        # Lam + Alef ligature check
        if ch == "\u0644":
            n_idx = next_base_idx(i)
            if n_idx < n and chars[n_idx] in _LAM_ALEF_LIGATURES:
                lig_iso, lig_fin = _LAM_ALEF_LIGATURES[chars[n_idx]]
                out.append(lig_fin if connect_prev else lig_iso)
                # Preserve any harakat between Lam and Alef
                for k in range(i + 1, n_idx):
                    out.append(chars[k])
                i = n_idx + 1
                continue

        n_idx = next_base_idx(i)
        connect_next = (
            n_idx < n
            and chars[n_idx] in _ARABIC_FORMS
            and _ARABIC_FORMS[chars[n_idx]][1] is not None
        )

        iso, fin, ini, med = _ARABIC_FORMS[ch]
        if connect_prev and connect_next and med is not None:
            out.append(med)
        elif connect_prev and fin is not None:
            out.append(fin)
        elif connect_next and ini is not None:
            out.append(ini)
        else:
            # Use base Unicode character for isolated form (fonts like Cairo.ttf omit U+FE80..U+FEF1 isolated glyphs)
            out.append(ch)
        i += 1

    return "".join(out)


def _bidi_visual_rtl_builtin(shaped_text: str) -> str:
    """Reorder shaped RTL string to visual LTR order while keeping Latin/numeric runs intact."""
    # Split into runs: LTR (ASCII letters, digits, and internal punctuation like -, /, :, ., NBSP) vs everything else
    tokens = re.findall(r"[A-Za-z0-9]+(?:[._:/\-+\xa0,][A-Za-z0-9]+)*|[^A-Za-z0-9]+", shaped_text)
    visual_parts = []
    for tok in reversed(tokens):
        if re.match(r"^[A-Za-z0-9]", tok):
            visual_parts.append(tok)
        else:
            visual_parts.append(tok[::-1].translate(_MIRROR_PAIRS))
    return "".join(visual_parts)


def prepare_pillow_text(text: str, *, force_fallback: bool = False):
    """
    Return (render_text, extra_draw_kwargs) for Pillow ImageDraw.text / textbbox.

    - When Pillow has libraqm (`features.check('raqm')`) and force_fallback is False,
      delegate shaping & BiDi to HarfBuzz/FriBidi via direction='rtl', language='ar'.
    - Otherwise reshape + BiDi reorder so Windows / PyInstaller builds without libraqm
      still display connected, right-to-left Arabic glyphs.
    """
    text = "" if text is None else str(text)
    if not contains_arabic(text):
        return text, {}

    if not force_fallback and _has_raqm():
        return text, {"direction": "rtl", "language": "ar"}

    if _arabic_reshaper is not None and _bidi_get_display is not None:
        try:
            return _bidi_get_display(_arabic_reshaper.reshape(text)), {}
        except Exception:
            pass

    shaped = _reshape_arabic_builtin(text)
    return _bidi_visual_rtl_builtin(shaped), {}


def _candidate_font_paths(preferred_font: str = None):
    """Return ordered candidate TrueType font paths supporting both Arabic and Latin."""
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    meipass = getattr(sys, "_MEIPASS", None)

    candidates = []
    if meipass:
        candidates.append(os.path.join(meipass, "assets", "fonts", "Cairo.ttf"))
    candidates.append(os.path.join(project_root, "assets", "fonts", "Cairo.ttf"))
    candidates.append(os.path.join(os.path.abspath("."), "assets", "fonts", "Cairo.ttf"))

    if preferred_font:
        candidates.append(preferred_font)

    # Cross-platform Arabic-capable system fonts
    candidates.extend([
        "arial.ttf",
        "tahoma.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/tahoma.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
        "/usr/share/fonts/noto/NotoSansArabic-Regular.ttf",
        "DejaVuSans.ttf",
    ])
    return candidates


def load_label_font(size_pt: int, preferred_font: str = None):
    """Load the best available TrueType font (Arabic + Latin) at the requested point size."""
    if ImageFont is None:
        return None
    size = max(6, int(round(float(size_pt or 10))))
    for path in _candidate_font_paths(preferred_font):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def draw_label_text(
    img,
    draw,
    text: str,
    x_px: int,
    y_px: int,
    size_pt: int,
    angle: int = 0,
    font_name: str = None,
    fill=0,
):
    """Draw Latin or Arabic text onto a Pillow label image with optional rotation."""
    if not text or Image is None or ImageDraw is None:
        return
    font = load_label_font(size_pt, font_name)
    render_text, kwargs = prepare_pillow_text(text)

    if int(angle or 0) == 0:
        try:
            draw.text((x_px, y_px), render_text, font=font, fill=fill, **kwargs)
        except Exception:
            fallback_text, _ = prepare_pillow_text(text, force_fallback=True)
            draw.text((x_px, y_px), fallback_text, font=font, fill=fill)
        return

    try:
        bbox = draw.textbbox((0, 0), render_text, font=font, **kwargs)
    except Exception:
        render_text, kwargs = prepare_pillow_text(text, force_fallback=True)
        bbox = draw.textbbox((0, 0), render_text, font=font)

    pad = 4
    tw = max(1, (bbox[2] - bbox[0]) + pad * 2)
    th = max(1, (bbox[3] - bbox[1]) + pad * 2)
    txt_img = Image.new("L", (tw, th), 255)
    txt_draw = ImageDraw.Draw(txt_img)
    txt_draw.text((pad - bbox[0], pad - bbox[1]), render_text, font=font, fill=fill, **kwargs)
    txt_img = txt_img.rotate(int(angle), expand=True, fillcolor=255)
    img.paste(txt_img, (x_px, y_px))
