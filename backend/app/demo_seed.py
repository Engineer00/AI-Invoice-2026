"""
Sample invoices for the public demo.

When the database has no invoices, ten made-up invoices are loaded, each with its PDF
(backend/demo_seed/pdfs/, drawn by backend/demo_seed/make_sample_pdfs.py). They cover
every screen: clean extractions, approved invoices, a handwritten invoice, missing
supplier tax numbers, a blurry scan and an ambiguous discount.

All companies, numbers and people are fictional. "Jalal Sons" is a dummy buyer name.

Settings (environment variables):
- DEMO_SEED=0 turns the samples off (for real use).
- DEMO_RESET_HOURS=N wipes everything (samples and visitor uploads) and reloads the
  samples every N hours. Default 24 on Vercel, 0 (never) elsewhere.
"""
from __future__ import annotations

import logging
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from app.db import IS_SERVERLESS, PG_LOCK_ID, USE_POSTGRES, dumps, get_conn, get_meta, set_meta

logger = logging.getLogger("invoice-backend.demo")

PDF_DIR = Path(__file__).resolve().parents[1] / "demo_seed" / "pdfs"

SEED_ENABLED = os.getenv("DEMO_SEED", "1") != "0"
RESET_HOURS = float(os.getenv("DEMO_RESET_HOURS", "24" if IS_SERVERLESS else "0") or 0)

BUYER = {
    "Buyer_Name": "Jalal Sons",
    "Buyer_NTN": "4410273-6",
    "Buyer_GST_No": "32-77-8761-412-55",
    "Buyer_Registration_No": "REG-JS-1187",
}

SUPPLIERS = {
    "indus": {
        "Supplier_Name": "Indus Valley Foods (Pvt) Ltd",
        "Supplier_NTN": "3810294-1",
        "Supplier_GST_No": "03-00-2100-512-77",
        "Supplier_Registration_No": "REG-IVF-2041",
    },
    "ravi": {
        "Supplier_Name": "Ravi Beverages Ltd",
        "Supplier_NTN": "2275618-4",
        "Supplier_GST_No": "17-01-3344-098-21",
        "Supplier_Registration_No": "REG-RBL-0932",
    },
    "margalla": {
        "Supplier_Name": "Margalla Home Care",
        "Supplier_NTN": "5093371-2",
        "Supplier_GST_No": "06-02-9915-230-48",
        "Supplier_Registration_No": "REG-MHC-5520",
    },
    "karakoram": {
        "Supplier_Name": "Karakoram Dairy Products",
        "Supplier_NTN": "6620154-9",
        "Supplier_GST_No": "11-04-5508-761-30",
        "Supplier_Registration_No": "REG-KDP-3108",
    },
    "sialkot": {
        # Tax numbers are not printed on this supplier's invoice (the "missing fields" case).
        "Supplier_Name": "Sialkot Packaging Co.",
        "Supplier_NTN": None,
        "Supplier_GST_No": None,
        "Supplier_Registration_No": None,
    },
}


def _amounts(exclusive: float, *, discount: float = 0, ret: float = 0, incentive: float = 0) -> dict[str, float]:
    gst = round(exclusive * 0.18, 2)  # 18% sales tax
    inclusive = round(exclusive + gst, 2)
    advance = round(inclusive * 0.005, 2)  # 0.5% advance income tax
    net = round(inclusive + advance - discount - ret - incentive, 2)
    return {
        "Exclusive_Value": exclusive,
        "GST_Sales_Tax": gst,
        "Inclusive_Value": inclusive,
        "Advance_Tax": advance,
        "Net_Amount": net,
        "Return": ret,
        "Discount": discount,
        "Incentive": incentive,
    }


# kind: clean | handwritten | missing | blurry | ambiguous
# approved: shown as already approved by staff
SAMPLES: list[dict[str, Any]] = [
    {"file": "sample-01-indus-valley-foods.pdf", "supplier": "indus", "no": "IVF-26-0712", "date": "08/07/2026",
     "grn": "GRN-2026-0418", "location": "Lahore", "kind": "clean", "approved": True,
     "money": _amounts(184500, discount=3690, incentive=1845),
     "lines": [("Basmati rice 25 kg", 40, 3150), ("Cooking oil 5 L", 60, 1525)]},
    {"file": "sample-02-ravi-beverages.pdf", "supplier": "ravi", "no": "RBL/8841", "date": "2026-08-03",
     "grn": "GRN-2026-0455", "location": "Karachi", "kind": "clean", "approved": True,
     "money": _amounts(96800, discount=1936),
     "lines": [("Mango juice 1 L (12 pack)", 55, 1240), ("Mineral water 1.5 L (6 pack)", 80, 357.5)]},
    {"file": "sample-03-margalla-home-care.pdf", "supplier": "margalla", "no": "MHC-2026-1093", "date": "19-08-2026",
     "grn": "GRN-2026-0471", "location": "Islamabad", "kind": "clean", "approved": False,
     "money": _amounts(62350, ret=1200),
     "lines": [("Dishwash liquid 1 L", 150, 245), ("Floor cleaner 2 L", 55, 465)]},
    {"file": "sample-04-karakoram-dairy.pdf", "supplier": "karakoram", "no": "KDP 30217", "date": "02/09/2026",
     "grn": "GRN-2026-0502", "location": "Lahore", "kind": "clean", "approved": True,
     "money": _amounts(141200, discount=2824, incentive=1412),
     "lines": [("UHT milk 1 L (12 pack)", 70, 1690), ("Butter 200 g", 120, 190)]},
    {"file": "sample-05-indus-valley-foods.pdf", "supplier": "indus", "no": "IVF-26-0934", "date": "21/09/2026",
     "grn": "GRN-2026-0538", "location": "Faisalabad", "kind": "clean", "approved": False,
     "money": _amounts(203750, discount=4075),
     "lines": [("Basmati rice 25 kg", 45, 3150), ("Lentils 5 kg", 100, 620)]},
    {"file": "sample-06-ravi-beverages.pdf", "supplier": "ravi", "no": "RBL/9106", "date": "2026-10-06",
     "grn": "GRN-2026-0577", "location": "Karachi", "kind": "clean", "approved": False,
     "money": _amounts(118400, discount=2368, incentive=1184),
     "lines": [("Mango juice 1 L (12 pack)", 70, 1240), ("Lemon drink 500 ml (24 pack)", 40, 790)]},
    {"file": "sample-07-karakoram-dairy-handwritten.pdf", "supplier": "karakoram", "no": "KDP 30488", "date": "17/10/26",
     "grn": "GRN-2026-0596", "location": "Lahore", "kind": "handwritten", "approved": False,
     "money": _amounts(58600, discount=1172),
     "lines": [("Yogurt 1 kg", 90, 340), ("Cheese slices 200 g", 60, 466.67)]},
    {"file": "sample-08-sialkot-packaging-missing-tax-ids.pdf", "supplier": "sialkot", "no": "SPC-0457", "date": "04/11/2026",
     "grn": "GRN-2026-0623", "location": "Sialkot", "kind": "missing", "approved": False,
     "money": _amounts(47900),
     "lines": [("Corrugated boxes (large)", 500, 64), ("Packing tape rolls", 200, 79.5)]},
    {"file": "sample-09-margalla-home-care-blurry-scan.pdf", "supplier": "margalla", "no": "MHC-2026-1207", "date": "12-11-2026",
     "grn": "GRN-2026-0641", "location": "Islamabad", "kind": "blurry", "approved": False,
     "money": _amounts(73150, ret=900),
     "lines": [("Laundry powder 1 kg", 160, 285), ("Glass cleaner 500 ml", 90, 306.11)]},
    {"file": "sample-10-ravi-beverages-ambiguous-discount.pdf", "supplier": "ravi", "no": "RBL/9377", "date": "2026-11-20",
     "grn": "GRN-2026-0660", "location": "Karachi", "kind": "ambiguous", "approved": False,
     "money": _amounts(132600, discount=3978),
     "lines": [("Mineral water 1.5 L (6 pack)", 150, 357.5), ("Mango juice 1 L (12 pack)", 64, 1233.98)]},
]

ALL_FIELDS = [
    "Invoice_Date", "Invoice_No",
    "Supplier_Name", "Supplier_NTN", "Supplier_GST_No", "Supplier_Registration_No",
    "Buyer_Name", "Buyer_NTN", "Buyer_GST_No", "Buyer_Registration_No",
    "Exclusive_Value", "GST_Sales_Tax", "Inclusive_Value", "Advance_Tax", "Net_Amount",
    "Return", "Discount", "Incentive", "Location", "GRN",
]


def sample_data(s: dict[str, Any]) -> dict[str, Any]:
    """The full field set for one sample, as printed on its PDF."""
    d: dict[str, Any] = {"Invoice_Date": s["date"], "Invoice_No": s["no"]}
    d.update(SUPPLIERS[s["supplier"]])
    d.update(BUYER)
    d.update(s["money"])
    d["Location"] = s["location"]
    d["GRN"] = s["grn"]
    return d


def _diag(status: str, conf: float, reason: str = "", audit: bool = False) -> dict[str, Any]:
    return {"status": status, "reason": reason, "confidence": conf, "requires_audit": audit}


def _extraction(s: dict[str, Any]) -> SimpleNamespace:
    """What the AI step would have produced for this sample (same shape as PageExtraction)."""
    data = sample_data(s)
    kind = s["kind"]
    diag = {f: _diag("ok", 0.97) for f in ALL_FIELDS}
    unreadable: list[str] = []
    reasons: list[str] = []
    system_reasons: list[str] = []
    needs_rescan = False
    system_conf = 0.96

    if kind == "handwritten":
        for f in ["Invoice_No", "Invoice_Date", "Exclusive_Value", "GST_Sales_Tax", "Net_Amount", "Discount", "GRN"]:
            diag[f] = _diag("handwritten", 0.88, "Handwritten but clearly readable")
        system_conf = 0.9
        system_reasons = ["handwritten_values_read"]
    elif kind == "missing":
        for f in ["Supplier_NTN", "Supplier_GST_No", "Supplier_Registration_No"]:
            diag[f] = _diag("missing", 0.0, "Not printed on the invoice")
        system_conf = 0.7
        system_reasons = ["missing_supplier_identifiers"]
    elif kind == "blurry":
        for f in ["GST_Sales_Tax", "Net_Amount"]:
            data[f] = None  # no-guess rule: unreadable values are left empty
            diag[f] = _diag("blurry", 0.31, "Digits blurred in the scan", True)
            unreadable.append(f)
        diag["Invoice_No"] = _diag("ok", 0.74, "Slightly blurred")
        needs_rescan = True
        reasons = ["model_flagged_unreadable", "render_retry_used"]
        system_conf = 0.52
        system_reasons = ["low_readability"]
    elif kind == "ambiguous":
        diag["Discount"] = _diag(
            "ambiguous", 0.58, "Two discount figures printed (3% and 3,978); please confirm", True
        )
        system_conf = 0.78
        system_reasons = ["ambiguous_field"]

    confs = [v["confidence"] for v in diag.values() if v["status"] != "missing"]
    return SimpleNamespace(
        page_no=1,
        data=data,
        raw_quality={},
        needs_rescan=needs_rescan,
        unreadable_fields=unreadable,
        reasons=reasons,
        avg_field_confidence=round(sum(confs) / len(confs), 3) if confs else None,
        system_confidence=system_conf,
        system_reasons=system_reasons,
        field_diagnostics=diag,
        raw_text="",
    )


def _lock(conn) -> None:
    if USE_POSTGRES:
        conn.execute("SELECT pg_advisory_lock(?)", (PG_LOCK_ID + 1,))


def _unlock(conn) -> None:
    if USE_POSTGRES:
        conn.execute("SELECT pg_advisory_unlock(?)", (PG_LOCK_ID + 1,))


def _wipe(conn) -> None:
    for table in ("invoices", "jobs", "documents", "parties"):
        conn.execute(f"DELETE FROM {table}")


def _seed(conn, insert_invoice: Callable[..., Any]) -> int:
    base = datetime.now(timezone.utc) - timedelta(days=len(SAMPLES))
    count = 0
    for i, s in enumerate(SAMPLES):
        pdf_path = PDF_DIR / s["file"]
        if not pdf_path.exists():
            logger.warning("Sample PDF missing, skipped: %s", pdf_path)
            continue
        created = (base + timedelta(days=i, hours=2)).isoformat()
        doc_id = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO documents (id, filename, stored_path, content, is_sample, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (doc_id, s["file"], "db", pdf_path.read_bytes(), 1, created),
        )
        inv_id, _needs_review, low_readability = insert_invoice(conn, doc_id=doc_id, p=_extraction(s))
        status_sql = ", status = 'approved'" if s["approved"] else ""
        conn.execute(
            f"UPDATE invoices SET created_at = ?, updated_at = ?{status_sql} WHERE id = ?",
            (created, created, inv_id),
        )
        conn.execute(
            """
            INSERT INTO jobs (id, document_id, status, total_pages, processed_pages, message, error,
                              invoice_ids_json, has_low_readability, created_at, updated_at)
            VALUES (?, ?, 'completed', 1, 1, 'Completed', NULL, ?, ?, ?, ?)
            """,
            (uuid.uuid4().hex, doc_id, dumps([inv_id]), 1 if low_readability else 0, created, created),
        )
        count += 1
    set_meta(conn, "demo_seeded_at", str(time.time()))
    conn.commit()
    return count


def ensure_demo_data(insert_invoice: Callable[..., Any]) -> None:
    """Load the samples if the database has no invoices yet."""
    if not SEED_ENABLED:
        return
    conn = get_conn()
    try:
        _lock(conn)
        try:
            n = conn.execute("SELECT COUNT(*) AS n FROM invoices").fetchone()["n"]
            if int(n) == 0:
                loaded = _seed(conn, insert_invoice)
                logger.info("Loaded %s sample invoices", loaded)
        finally:
            _unlock(conn)
    finally:
        conn.close()


_last_reset_check = 0.0


def maybe_daily_reset(insert_invoice: Callable[..., Any]) -> None:
    """Every RESET_HOURS, put the demo back to its original sample state."""
    global _last_reset_check
    if not SEED_ENABLED or RESET_HOURS <= 0:
        return
    now = time.time()
    if now - _last_reset_check < 600:  # look at most every 10 minutes per process
        return
    _last_reset_check = now
    conn = get_conn()
    try:
        seeded_at = float(get_meta(conn, "demo_seeded_at") or 0)
        if now - seeded_at < RESET_HOURS * 3600:
            return
        _lock(conn)
        try:
            seeded_at = float(get_meta(conn, "demo_seeded_at") or 0)  # another instance may have reset
            if now - seeded_at < RESET_HOURS * 3600:
                return
            _wipe(conn)
            loaded = _seed(conn, insert_invoice)
            logger.info("Demo reset: reloaded %s sample invoices", loaded)
        finally:
            _unlock(conn)
    finally:
        conn.close()
