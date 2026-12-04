"""
Draws the sample invoice PDFs used by the public demo (backend/demo_seed/pdfs/).

Run from the backend folder after changing SAMPLES in app/demo_seed.py:
    python demo_seed/make_sample_pdfs.py

The handwritten sample uses a handwriting font when one is installed (Windows: Ink Free
or Segoe Print); otherwise it falls back to a built-in font. All data is fictional.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pymupdf

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.demo_seed import PDF_DIR, SAMPLES, sample_data  # noqa: E402

HAND_FONTS = [Path(r"C:\Windows\Fonts\Inkfree.ttf"), Path(r"C:\Windows\Fonts\segoepr.ttf")]
INK = (0.08, 0.2, 0.6)
GREY = (0.45, 0.45, 0.45)
DARK = (0.1, 0.1, 0.12)


def money(v) -> str:
    return f"{v:,.2f}" if isinstance(v, (int, float)) else ""


def draw_invoice(s: dict) -> bytes:
    d = sample_data(s)
    kind = s["kind"]
    hand_font = next((f for f in HAND_FONTS if f.exists()), None) if kind == "handwritten" else None

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)  # A4
    if hand_font:
        page.insert_font(fontname="hand", fontfile=str(hand_font))

    def text(x, y, t, size=10, bold=False, color=DARK):
        page.insert_text((x, y), str(t), fontsize=size, fontname="hebo" if bold else "helv", color=color)

    def value(x, y, t, size=10, bold=False):
        """Values: handwritten on the handwritten sample, printed otherwise."""
        if hand_font:
            page.insert_text((x, y + 1), str(t), fontsize=size + 3, fontname="hand", color=INK)
        else:
            text(x, y, t, size, bold)

    # Watermark so nobody mistakes a sample for a real invoice.
    page.insert_text((70, 560), "SAMPLE - DEMO DATA", fontsize=58, fontname="hebo",
                     color=(0.93, 0.93, 0.95), morph=(pymupdf.Point(297, 421), pymupdf.Matrix(-30)))

    # Supplier header
    page.draw_rect(pymupdf.Rect(36, 36, 559, 118), color=(0.2, 0.3, 0.55), fill=(0.94, 0.96, 1.0), width=1)
    text(50, 62, d["Supplier_Name"], 17, bold=True, color=(0.12, 0.2, 0.45))
    if d["Supplier_NTN"]:
        text(50, 82, f"NTN: {d['Supplier_NTN']}     STRN / GST No: {d['Supplier_GST_No']}", 9.5)
        text(50, 97, f"Registration No: {d['Supplier_Registration_No']}", 9.5)
    else:
        text(50, 82, "Industrial Estate, Sialkot     Tel: 052-0000000", 9.5)
    text(50, 111, "Fictional company for demonstration only", 7.5, color=GREY)
    text(400, 66, "SALES TAX INVOICE", 13, bold=True)

    # Invoice facts
    y = 150
    labels = [("Invoice No:", d["Invoice_No"]), ("Invoice Date:", d["Invoice_Date"]), ("GRN:", d["GRN"]),
              ("Location:", d["Location"])]
    for i, (lab, val) in enumerate(labels):
        text(360, y + i * 18, lab, 10, bold=True)
        value(445, y + i * 18, val)

    # Buyer
    text(50, y, "Bill to:", 10, bold=True)
    text(50, y + 18, d["Buyer_Name"], 11, bold=True)
    text(50, y + 36, f"NTN: {d['Buyer_NTN']}", 9.5)
    text(50, y + 51, f"STRN / GST No: {d['Buyer_GST_No']}", 9.5)
    text(50, y + 66, f"Registration No: {d['Buyer_Registration_No']}", 9.5)

    # Line items: amounts add up to the exclusive value.
    excl = d["Exclusive_Value"]
    (n1, q1, _), (n2, q2, _) = s["lines"]
    a1 = round(excl * 0.6, 2)
    a2 = round(excl - a1, 2)
    rows = [(n1, q1, a1 / q1, a1), (n2, q2, a2 / q2, a2)]

    ty = 260
    page.draw_rect(pymupdf.Rect(36, ty, 559, ty + 22), color=None, fill=(0.2, 0.3, 0.55))
    for x, h in [(46, "Description"), (330, "Qty"), (390, "Rate (PKR)"), (480, "Amount (PKR)")]:
        text(x, ty + 15, h, 9.5, bold=True, color=(1, 1, 1))
    for i, (name, qty, rate, amt) in enumerate(rows):
        ry = ty + 42 + i * 22
        text(46, ry, name, 10)
        value(330, ry, qty)
        value(390, ry, money(rate))
        value(480, ry, money(amt))
        page.draw_line((36, ry + 8), (559, ry + 8), color=(0.85, 0.85, 0.88), width=0.6)

    # Totals
    tot = [
        ("Value excluding sales tax", d["Exclusive_Value"]),
        ("Sales tax / GST @ 18%", d["GST_Sales_Tax"]),
        ("Value including sales tax", d["Inclusive_Value"]),
        ("Advance income tax @ 0.5%", d["Advance_Tax"]),
    ]
    if kind == "ambiguous":
        tot.append(("Trade discount 3%", round(d["Inclusive_Value"] * 0.03, 2)))
    tot += [
        ("Discount", d["Discount"]),
        ("Return", d["Return"]),
        ("Incentive", d["Incentive"]),
        ("NET AMOUNT PAYABLE", d["Net_Amount"]),
    ]
    yy = 380
    for i, (lab, val) in enumerate(tot):
        last = i == len(tot) - 1
        ly = yy + i * 20
        if last:
            page.draw_rect(pymupdf.Rect(300, ly - 14, 559, ly + 7), color=None, fill=(0.94, 0.96, 1.0))
        text(310, ly, lab, 10, bold=last)
        value(480, ly, money(val), 10, bold=last)

    text(46, 760, "Goods received in good condition. Payment within 30 days of invoice date.", 8.5, color=GREY)
    text(46, 774, "This is a computer-generated sample invoice made for a software demo. Not a real document.",
         8.5, color=GREY)
    if hand_font:
        page.insert_text((400, 730), "Received - A. Khan", fontsize=14, fontname="hand", color=INK)

    pdf = doc.tobytes(garbage=3, deflate=True)
    doc.close()

    if kind == "blurry":
        pdf = blur(pdf)
    return pdf


def blur(pdf: bytes) -> bytes:
    """Turn the page into a low-resolution scan, so some digits are hard to read."""
    src = pymupdf.open(stream=pdf, filetype="pdf")
    pix = src[0].get_pixmap(dpi=34)
    src.close()
    out = pymupdf.open()
    page = out.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=pix.tobytes("jpeg", jpg_quality=40))
    data = out.tobytes(garbage=3, deflate=True)
    out.close()
    return data


def main() -> None:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    for s in SAMPLES:
        path = PDF_DIR / s["file"]
        path.write_bytes(draw_invoice(s))
        print(f"{path.name}: {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
