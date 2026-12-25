"""Small made-up PDFs for the tests. They are NOT the FinBase documents.

They copy the awkward parts of the real ones: repeated headers, page numbers,
fee tables, FAQs, near-identical clauses and a font without a rupee sign.

To try the app without the real files:
    python tests/make_sample_pdfs.py some_folder
"""
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

H, T, P = "heading", "table", "para"
BREAK = ("break", None)

CONTENT = {
    "sample_1.pdf": [
        (H, "Section 1: Fixed Deposit Tenures"),
        (P, "The minimum fixed deposit amount is ₹1,000. Clause FD-TEN-101 applies to all retail customers."),
        (H, "1.1 Interest Rate Matrix"),
        (T, [["Tenure", "Regular Rate", "Senior Citizen Rate"],
             ["1 year to less than 2 years", "7.50% p.a.", "8.00% p.a."],
             ["2 years to less than 3 years", "7.25% p.a.", "7.75% p.a."]]),
        BREAK,
        (H, "Section 2: Premature Withdrawal"),
        (P, "A penalty of 1.00% applies to fixed deposits closed before maturity. Clause FD-PEN-201."),
        BREAK,
        (H, "Section 3: Frequently Asked Questions"),
        (P, "Q1: Who counts as a senior citizen for a fixed deposit?"),
        (P, "Customers aged 60 years and above receive the senior citizen rate."),
    ],
    "sample_2.pdf": [
        (H, "Section 1: UPI Limits"),
        (P, "The standard daily UPI limit is ₹1,00,000. After a UPI PIN reset, outward payments are restricted to ₹5,000 during the first 24 hours. Clause UPI-LIM-110."),
        BREAK,
        (H, "Section 2: Failed Transactions"),
        (P, "If a UPI payment fails after the account is debited, the amount is reversed automatically within T+1 business days. Clause UPI-REV-210."),
        BREAK,
        (H, "Section 3: Error Codes"),
        (T, [["Code", "Meaning"], ["U30", "Debit has failed at the bank"], ["U69", "Collect request expired"]]),
    ],
    "sample_3.pdf": [
        (H, "Section 1: Credit Card Fee Schedule"),
        (T, [["Card", "Joining Fee", "Annual Fee", "Cashback"],
             ["FinBase Neo Credit Card", "Zero", "Zero", "1% on eligible retail transactions"],
             ["FinBase Prime Credit Card", "₹999", "₹999", "2% on eligible retail transactions"]]),
        BREAK,
        (H, "Section 2: Finance Charges"),
        (P, "Unpaid credit card balances attract interest of 3.49% per month. Clause CC-INT-220."),
        BREAK,
        (H, "Section 3: Exclusions"),
        (P, "Fuel and wallet loads do not earn cashback. Clause CC-EXC-310."),
    ],
    "sample_4.pdf": [
        (H, "Section 1: Savings Account Balance"),
        (P, "The FinBase savings account is a zero balance account. Clause SB-BAL-101."),
        BREAK,
        (H, "Section 2: Savings Interest Slabs"),
        (T, [["Balance", "Interest Rate"], ["Up to ₹1,00,000", "3.00% p.a."], ["Above ₹1,00,000", "5.00% p.a."]]),
        BREAK,
        (H, "Section 3: ATM Charges"),
        (P, "Five ATM withdrawals a month are free. After that each costs ₹21 plus GST. Clause SB-ATM-310."),
    ],
    "sample_5.pdf": [
        (H, "Section 1: Personal Loan Eligibility"),
        (P, "Applicants need a CIBIL score of 700 or above for a personal loan. Clause PL-ELG-101."),
        BREAK,
        (H, "Section 2: Processing Charges"),
        (P, "The personal loan processing fee is 2% of the loan amount plus 18% GST. Clause PL-FEE-201."),
        BREAK,
        (H, "Section 3: Foreclosure"),
        (H, "3.1 Foreclosure Charges"),
        (T, [["Loan closed", "Foreclosure charge"],
             ["Before completing 24 months", "3% of the outstanding principal plus 18% GST"],
             ["After 24 months", "Zero"]]),
        (P, "Clause PL-FCL-301: this schedule applies to salaried borrowers."),
        (P, "Clause PL-FCL-302: this schedule applies to self-employed borrowers."),
    ],
    "sample_6.pdf": [
        (H, "Section 1: Accepted Documents"),
        (P, "Aadhaar, PAN, passport and voter ID are accepted for KYC. Clause KYC-DOC-101."),
        BREAK,
        (H, "Section 2: Video KYC"),
        (P, "Video KYC needs the original PAN card, a working camera and a location inside India. Clause KYC-VID-201."),
        BREAK,
        (H, "Section 3: Reporting Fraud"),
        (P, "Report an unauthorised transaction within 3 days to have zero liability. Clause SEC-FRD-301."),
    ],
}


def _pdf_text(text: str) -> str:
    # Helvetica has no rupee sign, which gives the black box the brief warns about.
    return text.replace("₹", "■")


def _furniture(canvas, doc) -> None:
    canvas.setFont("Helvetica", 8)
    canvas.drawString(72, A4[1] - 40, "TEST DOCUMENT - not a real policy")
    canvas.drawString(72, 30, f"Page {doc.page}")


def make_pdf(path: Path, content: list[tuple]) -> None:
    styles = getSampleStyleSheet()
    flow = []
    for kind, value in content:
        if kind == "break":
            flow.append(PageBreak())
        elif kind == H:
            flow.append(Paragraph(_pdf_text(value), styles["Heading2"]))
        elif kind == P:
            flow.append(Paragraph(_pdf_text(value), styles["BodyText"]))
        else:
            table = Table([[Paragraph(_pdf_text(c), styles["BodyText"]) for c in row] for row in value])
            table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
            flow += [table, Spacer(1, 10)]
    SimpleDocTemplate(str(path), pagesize=A4).build(flow, onFirstPage=_furniture, onLaterPages=_furniture)


def make_all(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in CONTENT.items():
        make_pdf(folder / name, content)
    return folder


if __name__ == "__main__":
    print("Wrote test PDFs to", make_all(Path(sys.argv[1])))
