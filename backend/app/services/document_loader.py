"""Step 1: read the PDFs.

Each page becomes an ordered list of Elements. Tables are pulled out separately
and rewritten as "Column: value" rows, because plain text extraction separates a
fee from the product it belongs to.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from .preprocessing import clean_text

HEADING_PATTERN = re.compile(
    r"^(?:(?:section|chapter|part|annexure|appendix)\s+[\dA-Z]+\b.*|\d{1,2}(?:\.\d{1,2}){0,3}\.?\s+[A-Z].*)$",
    re.IGNORECASE,
)
MAX_HEADING_CHARS = 120
CONTENTS_ENTRY = re.compile(r"^\W*\[.+\]\(#.+\)$")  # "[Section 1: ...](#section-1)"


@dataclass
class Element:
    kind: str  # "heading" | "text" | "table_row"
    text: str
    page: int  # 1-based, as a PDF viewer shows it


@dataclass
class TableData:
    y0: float
    rows: list[list[str]]
    bold_header: bool


def _page_chars(page: pymupdf.Page) -> list[dict]:
    """Every text line as characters, with missing-glyph boxes restored.

    When a font has no rupee sign, PDF generators draw a box from ZapfDingbats
    instead. PyMuPDF reports that box as an ordinary letter ("I1,000"), so the font
    name is the only way to tell. preprocessing.py then turns the box into a rupee.
    """
    lines = []
    for block_no, block in enumerate(page.get_text("rawdict", sort=True)["blocks"]):
        for line in block.get("lines", []):
            chars = []
            for span in line["spans"]:
                dingbat = "dingbats" in span["font"].lower()
                bold = bool(span["flags"] & 16) or "bold" in span["font"].lower()
                for c in span["chars"]:
                    x0, y0, x1, y1 = c["bbox"]
                    chars.append({
                        "c": "■" if dingbat and c["c"].strip() else c["c"],
                        "centre": pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2),
                        "size": span["size"], "bold": bold,
                    })
            if any(c["c"].strip() for c in chars):
                lines.append({"chars": chars, "bbox": line["bbox"], "block": block_no})
    return lines


def _read_table(table, lines: list[dict]) -> TableData:
    rows, bold_header = [], False
    for row_no, row in enumerate(table.rows):
        cells, row_chars = [], []
        for box in row.cells:
            if box is None:  # covered by a merged cell
                cells.append("")
                continue
            rect = pymupdf.Rect(box)
            parts = []
            for line in lines:
                inside = [c for c in line["chars"] if c["centre"] in rect]
                parts.append("".join(c["c"] for c in inside))
                row_chars.extend(c for c in inside if c["c"].strip())
            cells.append(clean_text(" ".join(p for p in parts if p.strip()), in_table=True))
        rows.append(cells)
        if row_no == 0:
            bold_header = bool(row_chars) and all(c["bold"] for c in row_chars)
    rows = [r for r in rows if any(r)]
    return TableData(table.bbox[1], rows, bold_header)


def _one_row_tables(lines: list[dict]) -> list[tuple[pymupdf.Rect, TableData]]:
    """Table pieces of one row, which find_tables() misses. They appear where a
    page break leaves only the header behind, or carries only the last row over.
    Each is a text block with three or more columns side by side."""
    blocks: dict[int, list[dict]] = {}
    for line in lines:
        blocks.setdefault(line["block"], []).append(line)
    found = []
    for block in blocks.values():
        columns: dict[int, list[str]] = {}
        for line in block:
            columns.setdefault(round(line["bbox"][0]), []).append("".join(c["c"] for c in line["chars"]))
        if len(columns) < 3:
            continue
        box = pymupdf.Rect(block[0]["bbox"])
        for line in block[1:]:
            box |= pymupdf.Rect(line["bbox"])
        cells = [clean_text(" ".join(columns[x]), in_table=True) for x in sorted(columns)]
        bold = all(c["bold"] for line in block for c in line["chars"] if c["c"].strip())
        found.append((box, TableData(box.y0, [cells], bold)))
    return found


def table_to_rows(rows: list[list[str]]) -> list[str]:
    """[[Product, Fee], [Neo, Zero]] -> ["Product: Neo; Fee: Zero"]"""
    if not rows:
        return []
    if len(rows) == 1:
        return ["; ".join(c for c in rows[0] if c)]
    header, lines = rows[0], []
    for row in rows[1:]:
        parts = [
            f"{header[i]}: {value}" if i < len(header) and header[i] else value
            for i, value in enumerate(row) if value
        ]
        lines.append("; ".join(parts))
    return lines


def _continue_table(table: TableData, previous: TableData | None) -> TableData:
    """A table split by a page break usually has no header on the second page.
    Give it the header from the page before."""
    if not previous or not previous.rows or len(table.rows[0]) != len(previous.rows[0]):
        return table
    header = previous.rows[0]
    if table.rows[0] == header or (table.bold_header and previous.bold_header):
        return table  # it has its own header
    return TableData(table.y0, [header, *table.rows], previous.bold_header)


def _text_lines(lines: list[dict], table_boxes: list[pymupdf.Rect]) -> list[dict]:
    """Lines outside tables, with the font information headings are found by."""
    out = []
    for line in lines:
        box = pymupdf.Rect(line["bbox"])
        centre = pymupdf.Point((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2)
        if any(centre in t for t in table_boxes):
            continue
        visible = [c for c in line["chars"] if c["c"].strip()]
        out.append({
            "text": "".join(c["c"] for c in line["chars"]).strip(),
            "size": max(c["size"] for c in visible),
            "bold": all(c["bold"] for c in visible),
            "y0": box.y0, "y1": box.y1, "block": line["block"],
        })
    return out


def _furniture_key(text: str) -> str:
    """'Page 3 of 25' and 'Page 4 of 25' share a key."""
    return re.sub(r"\d+", "#", text.lower()).strip()


def _find_furniture(pages: list[tuple[float, list[dict]]]) -> set[str]:
    """Headers and footers: top/bottom margin lines repeated on most pages."""
    if len(pages) < 3:
        return set()
    counts: Counter[str] = Counter()
    for height, lines in pages:
        counts.update(
            {_furniture_key(l["text"]) for l in lines if _in_margin(l, height)}
        )
    return {key for key, n in counts.items() if n >= max(3, len(pages) * 0.5)}


def _in_margin(line: dict, height: float) -> bool:
    return line["y1"] < height * 0.10 or line["y0"] > height * 0.90


def _is_heading(line: dict, body_size: float) -> bool:
    text = line["text"]
    if len(text) > MAX_HEADING_CHARS or text.endswith((".", ";", ",")):
        return False
    if re.match(r"^(?:q|faq|a)\s*[\d.:)-]", text, re.IGNORECASE) or text.endswith("?"):
        return False  # FAQ questions stay with their answers
    if not re.search(r"[A-Za-z]{3}", text):
        return False
    emphasised = line["bold"] or line["size"] > body_size * 1.08
    if HEADING_PATTERN.match(text):
        return emphasised or bool(re.match(r"^section\s+\d+\s*[:.\-–—]", text, re.IGNORECASE))
    return line["size"] > body_size * 1.15


def load_pdf(path: Path) -> list[Element]:
    """Read one PDF into headings, paragraphs and table rows, in reading order."""
    with pymupdf.open(path) as doc:
        raw_pages = []
        for page in doc:
            chars = _page_chars(page)
            found = [t for t in page.find_tables().tables if t.row_count and t.col_count > 1]
            boxes = [pymupdf.Rect(t.bbox) for t in found]
            tables = [t for t in (_read_table(t, chars) for t in found) if t.rows]
            outside = [
                l for l in chars
                if not any(pymupdf.Rect(l["bbox"]).intersects(box) for box in boxes)
            ]
            for box, table in _one_row_tables(outside):
                boxes.append(box)
                tables.append(table)
            lines = _text_lines(chars, boxes)
            raw_pages.append((page.rect.height, lines, sorted(tables, key=lambda t: t.y0)))

    furniture = _find_furniture([(h, lines) for h, lines, _ in raw_pages])
    sizes = Counter()
    for _, lines, _ in raw_pages:
        for line in lines:
            sizes[round(line["size"], 1)] += len(line["text"])
    body_size = sizes.most_common(1)[0][0] if sizes else 10.0

    elements: list[Element] = []
    open_table: TableData | None = None  # the table that ended the previous page
    for page_no, (height, lines, tables) in enumerate(raw_pages, start=1):
        items: list[tuple[float, Element]] = []
        paragraph: list[dict] = []

        def flush() -> None:
            if paragraph:
                text = clean_text("\n".join(l["text"] for l in paragraph))
                if text:
                    items.append((paragraph[0]["y0"], Element("text", text, page_no)))
                paragraph.clear()

        lines = [
            l for l in lines
            if not (_in_margin(l, height) and _furniture_key(l["text"]) in furniture)
        ]
        heading_block = None
        for line in lines:
            if CONTENTS_ENTRY.match(line["text"]):
                continue
            # The second line of a wrapped FAQ question is not a heading.
            wrapped = paragraph and paragraph[-1]["block"] == line["block"]
            if not wrapped and _is_heading(line, body_size):
                flush()
                text = clean_text(line["text"])
                if line["block"] == heading_block and not HEADING_PATTERN.match(text):
                    items[-1][1].text += f" {text}"  # a long heading on two lines
                else:
                    items.append((line["y0"], Element("heading", text, page_no)))
                heading_block = line["block"]
                continue
            if paragraph and paragraph[-1]["block"] != line["block"]:
                flush()
            paragraph.append(line)
        flush()

        first_text = min((l["y0"] for l in lines), default=height)
        last_text = max((l["y0"] for l in lines), default=0.0)
        if tables and tables[0].y0 < first_text:
            tables[0] = _continue_table(tables[0], open_table)
        open_table = tables[-1] if tables and tables[-1].y0 > last_text else None
        for table in tables:
            if table is open_table and len(table.rows) == 1 and page_no < len(raw_pages):
                continue  # only the header fits here; the rows follow on the next page
            items.extend((table.y0, Element("table_row", row, page_no)) for row in table_to_rows(table.rows))
        items.sort(key=lambda item: item[0])
        elements.extend(e for _, e in items)
    return elements

