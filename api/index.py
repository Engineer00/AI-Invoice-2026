"""
Vercel entry point for the FastAPI backend.

vercel.json sends every /api/... request here; FastAPI then routes it by its original path.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "backend"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.main import app  # noqa: E402,F401
