import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

_BIDI_ISOLATE_CHARS = ("\u2066", "\u2067", "\u2068", "\u2069", "\u200e", "\u200f")


def _is_rtl_active() -> bool:
    try:
        from i18n import is_rtl
        return bool(is_rtl())
    except Exception:
        return False


def _strip_bidi_isolates(text: str) -> str:
    for ch in _BIDI_ISOLATE_CHARS:
        text = text.replace(ch, "")
    return text


def wrap_ltr(text) -> str:
    """Wrap numeric/code text in Unicode LTR isolates so RTL BiDi never reorders spaces or signs."""
    s = _strip_bidi_isolates("" if text is None else str(text))
    return f"\u2066{s}\u2069"


def _to_decimal(value):
    if value is None:
        return Decimal("0")
    if isinstance(value, Decimal):
        return value

    text = _strip_bidi_isolates(str(value)).strip()
    if not text or text in {"<NULL>", "None", "nan", "NaN"}:
        return Decimal("0")

    # Extract numeric pattern if embedded in descriptive text (e.g. 'Total TTC: 29 950,00 DA')
    match = re.search(r'[-+]?\s*\d[\d\s\xa0\u202f.,]*', text)
    if match:
        text = match.group(0)

    normalized = (
        text.replace(" ", "")
        .replace("\xa0", "")
        .replace("\u202f", "")
        .replace("\t", "")
        .replace("DA", "")
        .replace("DZD", "")
        .replace("€", "")
        .replace("$", "")
        .strip()
    )
    if "," in normalized and "." in normalized:
        if normalized.rfind(",") > normalized.rfind("."):
            normalized = normalized.replace(".", "").replace(",", ".")
        else:
            normalized = normalized.replace(",", "")
    elif "," in normalized:
        normalized = normalized.replace(",", ".")

    try:
        return Decimal(normalized)
    except (InvalidOperation, ValueError):
        return Decimal("0")


def quantity_to_int(value):
    return int(_to_decimal(value).to_integral_value(rounding=ROUND_HALF_UP))


def format_quantity(value, suffix=None, dash_zero=False):
    quantity = quantity_to_int(value)
    if dash_zero and quantity == 0:
        return "-"
    text = str(quantity)
    if _is_rtl_active():
        text = f"\u2066{text}\u2069"
    if suffix:
        return f"{text} {suffix}"
    return text


def format_money(value, currency=None):
    amount = _to_decimal(value)
    formatted = f"{amount:,.2f}"
    int_part, dec_part = formatted.split(".")
    text = f"{int_part.replace(',', ' ')},{dec_part}"
    if _is_rtl_active():
        if currency:
            cur_str = str(currency)
            if any("\u0600" <= ch <= "\u06FF" for ch in cur_str):
                return f"\u2066{text}\u2069 {cur_str}"
            return f"\u2066{text} {cur_str}\u2069"
        return f"\u2066{text}\u2069"
    if currency:
        return f"{text} {currency}"
    return text


def format_money_ltr(value, currency=None, prefix=""):
    """Wrap formatted monetary values in Unicode LTR isolates so BiDi/RTL never splits digits or signs."""
    core = _strip_bidi_isolates(format_money(value, currency=currency))
    return f"\u2066{prefix}{core}\u2069"
