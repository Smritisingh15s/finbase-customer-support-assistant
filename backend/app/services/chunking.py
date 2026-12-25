"""Step 3: split documents into chunks that keep their section and source.

Rules:
- a chunk never crosses a section heading;
- an FAQ question stays with its answer;
- table rows are never cut, and each row already carries its column names;
- text that repeats with only its reference numbers changed is indexed once, and
  that one chunk remembers every clause code. See merge_repeats().
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from langchain_text_splitters import RecursiveCharacterTextSplitter

from .document_loader import Element

# FB-OPS-007, PL-REG-001. Two hyphens at least, so AES-256 is not a clause.
CLAUSE = re.compile(r"\b[A-Z]{2,}(?:-[A-Z0-9]+)+-\d+\b")
NAMED_CLAUSE = re.compile(r"\bClause ([A-Z]{2,}(?:-[A-Z0-9]+)*-\d+)\b")
EFFECTIVE_DATE = re.compile(r"Effective Date:\s*(.+)")
SECTION_NUMBER = re.compile(r"^(?:section\s+)?(\d{1,2}(?:\.\d{1,2})*)", re.IGNORECASE)
NUMBERED_FAQ = re.compile(r"^(?:FAQ|Q)[\s\-#]*\d+\s*[.:)\-]", re.IGNORECASE)
PLAIN_QUESTION = re.compile(r"^.{8,250}\?$")

# Reference numbers, as opposed to amounts, rates and time limits.
FAQ_CASE = re.compile(r"\s*\((?:[A-Za-z]+ )+(?:case|inquiry|query) \d+\)")
_REFERENCES = [
    (re.compile(r"^(?:FAQ|Q)[\s\-#]*\d+", re.IGNORECASE), "Q"),
    (FAQ_CASE, ""),
    (re.compile(r"\b[A-Z]{2,}(?:-[A-Z0-9]+)*-\d+\b"), "CODE"),
    (re.compile(r"^(• [A-Z][a-z]+) \d+\.\d+:", re.MULTILINE), r"\1:"),
]


@dataclass
class Block:
    kind: str  # text | table | faq
    text: str
    page: int
    page_end: int


@dataclass
class Chunk:
    text: str
    source: str
    title: str
    category: str
    section: str
    kind: str
    page: int
    page_end: int
    effective: str = ""
    clauses: list[str] = field(default_factory=list)
    repeats: int = 0  # how many other places say the same

    @property
    def id(self) -> str:
        return f"{self.source}-{hashlib.sha1(f'{self.section}|{self.text}'.encode()).hexdigest()[:16]}"

    @property
    def search_text(self) -> str:
        """What gets embedded: the chunk plus where it sits in the document."""
        return f"{self.title}. {self.section}\n{FAQ_CASE.sub('', self.text)}"

    def metadata(self) -> dict:
        return {
            "source": self.source, "title": self.title, "category": self.category,
            "section": self.section, "kind": self.kind, "page": self.page,
            "page_end": self.page_end, "effective": self.effective,
            "clause": self.clauses[0] if self.clauses else "",
            "clauses": " ".join(self.clauses), "repeats": self.repeats,
        }


# --- Sections and blocks ----------------------------------------------------


def _depth(heading: str) -> int:
    match = SECTION_NUMBER.match(heading)
    return match.group(1).count(".") + 1 if match else 1


def split_sections(elements: list[Element]) -> list[tuple[str, list[Element]]]:
    """[(“Section 6: Foreclosure > 6.2 Charges”, its elements), ...]"""
    sections: list[tuple[str, list[Element]]] = []
    path: list[tuple[int, str]] = []
    for e in elements:
        if e.kind == "heading":
            depth = _depth(e.text)
            while path and path[-1][0] >= depth:
                path.pop()
            path.append((depth, e.text))
            sections.append((" > ".join(text for _, text in path), []))
        else:
            if not sections:
                sections.append(("Introduction", []))
            sections[-1][1].append(e)
    return [(name, content) for name, content in sections if content]


def group_blocks(elements: list[Element]) -> list[Block]:
    """Join each FAQ question with its answer."""
    blocks: list[Block] = []
    numbered = False  # inside a "Q001:" item, which runs until the next one
    for e in elements:
        first_line = e.text.split("\n")[0]
        if e.kind == "table_row":
            blocks.append(Block("table", e.text, e.page, e.page))
            numbered = False
        elif NUMBERED_FAQ.match(first_line) or PLAIN_QUESTION.match(first_line):
            blocks.append(Block("faq", e.text, e.page, e.page))
            numbered = bool(NUMBERED_FAQ.match(first_line))
        elif blocks and blocks[-1].kind == "faq" and (numbered or blocks[-1].text.endswith("?")):
            blocks[-1].text += f"\n{e.text}"
            blocks[-1].page_end = e.page
        else:
            blocks.append(Block("text", e.text, e.page, e.page))
    return blocks


def pack_blocks(blocks: list[Block], size: int, overlap: int) -> list[Block]:
    """Fill chunks up to `size` with whole blocks; split only oversized ones."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=size, chunk_overlap=overlap, separators=["\n\n", "\n", ". ", "; ", " "],
        keep_separator="end",
    )
    packed: list[Block] = []
    for b in blocks:
        if len(b.text) > size:
            packed.extend(Block(b.kind, p.strip(), b.page, b.page_end) for p in splitter.split_text(b.text))
            continue
        last = packed[-1] if packed else None
        if last and b.kind != "faq" and last.kind == b.kind and len(last.text) + len(b.text) < size:
            last.text += f"\n{b.text}"
            last.page_end = b.page_end
        else:
            packed.append(Block(b.kind, b.text, b.page, b.page_end))
    return packed


# --- Repeats ----------------------------------------------------------------


def _without_references(text: str) -> str:
    for pattern, replacement in _REFERENCES:
        text = pattern.sub(replacement, text)
    return " ".join(text.split())


def _same_content_key(section: str, block: Block) -> tuple[str, str]:
    """Equal for two blocks that differ only in reference numbers. Amounts, rates
    and periods stay in the key, so 18 months and 26 months never merge. So does
    the section title, because "Joining fee: zero" depends on which card it is."""
    text = block.text
    if block.kind == "faq":
        text = text.split("\n•")[0]  # question and answer, without the audit notes
    return re.sub(r"\b\d+(?:\.\d+)*\b", "#", section), _without_references(text)


def _merge_faq_text(copies: list[Block]) -> str:
    """Question, answer, and only the notes that every copy agrees on. Notes such as
    "loan tier code PL-02" change from copy to copy, so they don't limit the answer."""
    head, *notes = copies[0].text.split("\n•")
    others = [set(c.text.split("\n•")[1:]) for c in copies[1:]]
    return "\n•".join([head, *(n for n in notes if all(n in o for o in others))])


def _clauses(text: str) -> list[str]:
    return list(dict.fromkeys(NAMED_CLAUSE.findall(text) + CLAUSE.findall(text)))


def merge_repeats(blocks: list[tuple[str, Block]]) -> list[tuple[str, Block, list[str], int]]:
    """The FinBase PDFs repeat each FAQ ten times, and one operations template in
    about fifteen sections, with new reference numbers each time. Indexed as they
    are, copies of a single FAQ would fill every place in the results."""
    groups: dict[tuple[str, str], list[tuple[str, Block]]] = {}
    for section, block in blocks:
        groups.setdefault(_same_content_key(section, block), []).append((section, block))
    merged = []
    for copies in groups.values():
        section, first = copies[0]
        if first.kind == "faq" and len(copies) > 1:
            text = _merge_faq_text([b for _, b in copies])
            first = Block("faq", text, first.page, first.page_end)
        clauses = list(dict.fromkeys(c for _, b in copies for c in _clauses(b.text)))
        merged.append((section, first, clauses, len(copies) - 1))
    return merged


# --- All together -----------------------------------------------------------


def chunk_document(
    elements: list[Element], source: str, title: str, category: str,
    chunk_size: int = 700, chunk_overlap: int = 100,
) -> list[Chunk]:
    dates = (EFFECTIVE_DATE.search(e.text) for e in elements[:20])
    effective = next((m.group(1).strip() for m in dates if m), "")

    blocks: list[tuple[str, Block]] = []
    for section, content in split_sections(elements):
        # FAQs are merged at full length first, since merging makes them shorter.
        faqs: list[Block] = []
        rest: list[Block] = []
        for b in group_blocks(content):
            (faqs if b.kind == "faq" else rest).append(b)
        blocks += [(section, b) for b in [*pack_blocks(rest, chunk_size, chunk_overlap), *faqs]]

    chunks: list[Chunk] = []
    for section, block, clauses, repeats in merge_repeats(blocks):
        for part in pack_blocks([block], chunk_size, chunk_overlap):
            text = part.text
            question = block.text.split("\n")[0]
            if block.kind == "faq" and not text.startswith(question):
                text = f"{question}\n{text}"  # a long answer repeats its question
            chunks.append(Chunk(
                text=text, source=source, title=title, category=category, section=section,
                kind=part.kind, page=part.page, page_end=part.page_end, effective=effective,
                clauses=clauses, repeats=repeats,
            ))
    return chunks
