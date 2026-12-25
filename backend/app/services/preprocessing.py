"""Step 2: clean extracted text without changing any amount, rate or condition."""
import re
import unicodedata

# Characters a PDF gives when its font has no rupee glyph.
_BOX = "■□▪▫◼◻\ufffd"
_BOX_BULLET = re.compile(rf"^[{_BOX}•●◦]\s+", re.MULTILINE)
_BOX_RUPEE = re.compile(rf"[{_BOX}]\s?(?=\d)")
_LIST_START = re.compile(r"^(?:[-•*]|\d{1,2}[.)]\s|\([a-z\d]{1,3}\)|[a-z]\)|Q\s*\d*[.:]|A\s*\d*[.:]|FAQ)", re.IGNORECASE)


def normalise_symbols(text: str, in_table: bool = False) -> str:
    # NFC, not NFKC: NFKC would turn "10²" into "102".
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\u00a0", " ").replace("\u200b", "").replace("\u00ad", "")
    text = text.replace("**", "").replace("`", "")  # Markdown marks left in the PDFs
    text = text.replace("ﬁ", "fi").replace("ﬂ", "fl")
    if not in_table:
        # A box followed by a space at the start of a line is a bullet.
        text = _BOX_BULLET.sub("• ", text)
    text = _BOX_RUPEE.sub("₹", text)
    return re.sub(r"₹\s+(?=\d)", "₹", text)


def join_wrapped_lines(text: str) -> str:
    """Undo line wrapping, but keep list items and FAQ questions on own lines."""
    out: list[str] = []
    for line in (l.strip() for l in text.split("\n")):
        if not line:
            continue
        if out and not _LIST_START.match(line):
            if re.search(r"[a-z]-$", out[-1]) and line[0].islower():
                # "pre-\npayment": keep the hyphen, which is always safe to read.
                out[-1] += line
            else:
                out[-1] += " " + line
        else:
            out.append(line)
    return "\n".join(out)


def clean_text(text: str, in_table: bool = False) -> str:
    text = normalise_symbols(text, in_table)
    text = join_wrapped_lines(text)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


# --- Numbers, used by keyword search and by the answer checks ---------------

NUMBER = re.compile(r"\d+(?:,\d+)*(?:\.\d+)?")


def normalise_number(raw: str) -> str:
    """'1,00,000' -> '100000', '8.00' -> '8', '3.50' -> '3.5'"""
    value = raw.replace(",", "")
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    return value.lstrip("0") or "0"


def extract_numbers(text: str) -> set[str]:
    return {normalise_number(m) for m in NUMBER.findall(text)}


def extract_percentages(text: str) -> set[str]:
    found = re.findall(rf"({NUMBER.pattern})\s*(?:%|per ?cent\b)", text, re.IGNORECASE)
    return {normalise_number(m) + "%" for m in found}
