"""PDF reading, cleaning and chunking."""
import shutil

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.config import DOCUMENTS
from app.services.chunking import chunk_document
from app.services.document_loader import CONTENTS_ENTRY, Element, load_pdf
from app.services.ingestion import sync_index
from app.services.preprocessing import clean_text, extract_numbers


def text_of(path):
    return "\n".join(e.text for e in load_pdf(path))


def test_missing_rupee_sign_is_restored_in_text_and_tables(pdf_dir):
    assert "₹1,000" in text_of(pdf_dir / "sample_1.pdf")
    assert "Joining Fee: ₹999" in text_of(pdf_dir / "sample_3.pdf")


def test_table_values_stay_with_their_columns(pdf_dir):
    rows = [e.text for e in load_pdf(pdf_dir / "sample_1.pdf") if e.kind == "table_row"]
    assert rows[0] == (
        "Tenure: 1 year to less than 2 years; Regular Rate: 7.50% p.a.; Senior Citizen Rate: 8.00% p.a."
    )


def test_repeated_header_and_page_numbers_are_removed(pdf_dir):
    text = text_of(pdf_dir / "sample_2.pdf")
    assert "TEST DOCUMENT" not in text and "Page 1" not in text


def test_table_split_over_pages_keeps_its_header(tmp_path):
    rows = [["Tenure", "Rate"]] + [[f"{i} months", f"{i / 10:.2f}%"] for i in range(1, 80)]
    table = Table(rows, colWidths=[200, 200])
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
    SimpleDocTemplate(str(tmp_path / "long.pdf"), pagesize=A4).build([table])
    found = load_pdf(tmp_path / "long.pdf")
    assert max(e.page for e in found) > 1
    assert [e.text for e in found] == [f"Tenure: {a}; Rate: {b}" for a, b in rows[1:]]


def test_header_alone_at_page_end_is_joined_to_its_rows(tmp_path):
    grid = TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)])
    table = Table([["Code", "Limit", "Fee"], ["A1", "10", "Free"], ["B2", "20", "5"]], colWidths=[150] * 3)
    table.setStyle(grid)
    # Leaves room for one row on the first page.
    story = [Spacer(1, 675), table]
    SimpleDocTemplate(str(tmp_path / "t.pdf"), pagesize=A4).build(story)
    found = [(e.page, e.text) for e in load_pdf(tmp_path / "t.pdf")]
    assert found == [(2, "Code: A1; Limit: 10; Fee: Free"), (2, "Code: B2; Limit: 20; Fee: 5")]


def test_wrapped_faq_question_is_not_split_into_a_heading(tmp_path):
    style = getSampleStyleSheet()["Heading2"]
    question = "Q004: How many airport lounge visits come with the Luxe card in one full year? (Card operational case 4)"
    story = [Paragraph(question, style), Paragraph("Four visits.", getSampleStyleSheet()["BodyText"])]
    SimpleDocTemplate(str(tmp_path / "q.pdf"), pagesize=A4).build(story)
    assert [(e.kind, e.text) for e in load_pdf(tmp_path / "q.pdf")] == [("text", question), ("text", "Four visits.")]


def test_contents_list_and_markdown_marks_are_removed():
    assert CONTENTS_ENTRY.match("• [Section 1: Policy Clause 1](#section-1)")
    assert clean_text("a penalty of **1.00%** and `x`") == "a penalty of 1.00% and x"


def test_cleaning_keeps_financial_values():
    raw = "Fee is ■1,00,000   plus 18%\nGST within T+2 business days"
    assert clean_text(raw) == "Fee is ₹1,00,000 plus 18% GST within T+2 business days"
    assert clean_text("■ 24 months minimum") == "• 24 months minimum"


def test_numbers_compare_by_value():
    assert extract_numbers("₹1,00,000 at 8.00%") == {"100000", "8"}
    assert extract_numbers("3%") != extract_numbers("3.49%")


def test_chunks_know_their_page_section_and_clause(pdf_dir):
    category, title = DOCUMENTS["sample_5.pdf"]
    chunks = chunk_document(load_pdf(pdf_dir / "sample_5.pdf"), "sample_5.pdf", title, category)
    fee = next(c for c in chunks if "3% of the outstanding" in c.text)
    assert (fee.page, fee.section) == (3, "Section 3: Foreclosure > 3.1 Foreclosure Charges")
    assert next(c for c in chunks if "processing fee" in c.text).clauses == ["PL-FEE-201"]


def chunk(*elements):
    return chunk_document([Element(*e) for e in elements], "x.pdf", "X", "x")


def test_repeated_template_is_indexed_once_with_every_code():
    chunks = chunk(
        ("heading", "Section 7: Standards 7", 1), ("text", "Standard FB-OPS-007 limits PINs to 3 tries.", 1),
        ("heading", "Section 8: Standards 8", 2), ("text", "Standard FB-OPS-008 limits PINs to 3 tries.", 2),
        ("heading", "Section 9: Standards 9", 3), ("text", "Standard FB-OPS-009 limits PINs to 5 tries.", 3),
    )
    assert [(c.clauses, c.repeats) for c in chunks] == [(["FB-OPS-007", "FB-OPS-008"], 1), (["FB-OPS-009"], 0)]


def test_same_words_under_different_products_are_kept():
    chunks = chunk(
        ("heading", "1.1 Neo Card", 1), ("text", "Joining fee is zero.", 1),
        ("heading", "1.2 Luxe Card", 1), ("text", "Joining fee is zero.", 1),
    )
    assert [c.section for c in chunks] == ["1.1 Neo Card", "1.2 Luxe Card"]


def test_repeated_faqs_merge_only_when_question_and_answer_match():
    def faq(n, months, fee, tier):
        return [("text", f"Q{n:03}: What if I close my loan in {months} months? (Operational case {n})", n),
                ("text", f"The charge is {fee}%. [Clause PL-REG-{n:03}]", n),
                ("text", f"• Applies to tier PL-{tier:02}.", n), ("text", "• Reply within 24 hours.", n)]

    chunks = chunk(("heading", "Section 23: FAQ", 1), *faq(1, 18, 3, 2), *faq(2, 26, 1.5, 3), *faq(3, 18, 3, 4))
    assert [c.clauses for c in chunks] == [["PL-REG-001", "PL-REG-003"], ["PL-REG-002"]]
    # The tier differs between the copies, so it must not look like a condition.
    assert "tier" not in chunks[0].text and "Reply within 24 hours" in chunks[0].text


def test_faq_question_stays_with_its_answer(pdf_dir):
    category, title = DOCUMENTS["sample_1.pdf"]
    chunks = chunk_document(load_pdf(pdf_dir / "sample_1.pdf"), "sample_1.pdf", title, category)
    faq = next(c for c in chunks if c.kind == "faq")
    assert "senior citizen for a fixed deposit?" in faq.text and "60 years" in faq.text


def test_long_text_is_split_within_the_size_limit():
    text = " ".join(f"Sentence number {i} about loans." for i in range(100))
    chunks = chunk_document([Element("text", text, 1)], "x.pdf", "X", "x", 700, 100)
    assert len(chunks) > 3 and all(len(c.text) <= 700 for c in chunks)


def test_only_changed_pdfs_are_indexed_again(store, settings, pdf_dir, tmp_path):
    before = store.count()
    assert set(sync_index(store, settings).values()) == {"unchanged"}

    folder = shutil.copytree(pdf_dir, tmp_path / "changed")
    shutil.copy(folder / "sample_2.pdf", folder / "sample_1.pdf")
    (folder / "sample_6.pdf").unlink()
    report = sync_index(store, settings.model_copy(update={"data_dir": folder}))
    assert report["sample_1.pdf"].startswith("indexed")
    assert report["sample_6.pdf"].startswith("removed")
    assert report["sample_3.pdf"] == "unchanged"
    assert store.count() < before
    assert not [c for c in store.all_chunks().values() if c["source"] == "sample_6.pdf"]
