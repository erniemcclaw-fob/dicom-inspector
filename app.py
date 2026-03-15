"""
app.py — DICOM Inspector web server

Serves the file browser UI and provides a JSON API for browsing
received DICOM files and inspecting their metadata.

Endpoints:
  GET  /              → web UI
  GET  /api/files     → list all received .dcm files (newest first)
  GET  /api/file      → full tag dump for a given file path
  GET  /api/config    → current AE title + port
  POST /api/config    → update AE title + port (restarts receiver)
"""

import os
import sys
import json
import signal
import subprocess
import threading
import argparse
from pathlib import Path
from datetime import datetime
from typing import Optional

import pydicom
import uvicorn
from fastapi import FastAPI, Query, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# ── Config ─────────────────────────────────────────────────────────────────────

DEFAULT_AE_TITLE    = os.getenv("AE_TITLE",     "INSPECTOR")
DEFAULT_LISTEN_PORT = int(os.getenv("LISTEN_PORT",  "11112"))
DEFAULT_STORAGE     = os.getenv("STORAGE_PATH",     "./received")
DEFAULT_WEB_PORT    = int(os.getenv("WEB_PORT",     "8765"))

storage_path = Path(DEFAULT_STORAGE)

# ── FastAPI app ────────────────────────────────────────────────────────────────

app = FastAPI(title="DICOM Inspector")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ── Helpers ────────────────────────────────────────────────────────────────────

SKIP_PIXELS = {0x7FE00010}  # PixelData — don't include raw bytes in JSON

def tag_to_dict(elem) -> dict:
    """Convert a pydicom DataElement to a JSON-serialisable dict."""
    tag_str = f"({elem.tag.group:04X},{elem.tag.element:04X})"
    vr      = elem.VR
    name    = elem.keyword or elem.name or "Unknown"

    if elem.tag in SKIP_PIXELS:
        return {"tag": tag_str, "vr": vr, "name": name, "value": "<pixel data omitted>"}

    try:
        if vr == "SQ":
            value = [
                [tag_to_dict(sub) for sub in item]
                for item in elem.value
            ]
        elif vr in ("OB", "OW", "OD", "OF", "OL", "OV", "UN"):
            raw = bytes(elem.value) if elem.value else b""
            value = f"<binary {len(raw)} bytes>"
        elif hasattr(elem.value, "__iter__") and not isinstance(elem.value, (str, bytes)):
            value = [str(v) for v in elem.value]
        else:
            value = str(elem.value)
    except Exception as e:
        value = f"<error: {e}>"

    return {"tag": tag_str, "vr": vr, "name": name, "value": value}


def dataset_to_tags(ds) -> list[dict]:
    """Flatten a pydicom Dataset to a list of tag dicts."""
    tags = []
    # File meta first
    if hasattr(ds, "file_meta") and ds.file_meta:
        for elem in ds.file_meta:
            d = tag_to_dict(elem)
            d["group"] = "File Meta"
            tags.append(d)
    # Main dataset
    for elem in ds:
        if elem.tag in SKIP_PIXELS:
            d = tag_to_dict(elem)
            d["group"] = "Main"
            tags.append(d)
        else:
            d = tag_to_dict(elem)
            d["group"] = "Main"
            tags.append(d)
    return tags


def file_summary(path: Path) -> dict:
    """Return a lightweight summary dict for a .dcm file."""
    try:
        ds = pydicom.dcmread(str(path), stop_before_pixels=True)
        return {
            "path":         str(path.relative_to(storage_path)),
            "abs_path":     str(path),
            "size_bytes":   path.stat().st_size,
            "modified":     datetime.fromtimestamp(path.stat().st_mtime).isoformat(),
            "patient_name": str(getattr(ds, "PatientName",        "")),
            "patient_id":   str(getattr(ds, "PatientID",          "")),
            "study_date":   str(getattr(ds, "StudyDate",          "")),
            "modality":     str(getattr(ds, "Modality",           "")),
            "study_desc":   str(getattr(ds, "StudyDescription",   "")),
            "series_desc":  str(getattr(ds, "SeriesDescription",  "")),
            "sop_uid":      str(getattr(ds, "SOPInstanceUID",     "")),
            "study_uid":    str(getattr(ds, "StudyInstanceUID",   "")),
            "rows":         int(getattr(ds, "Rows",    0)),
            "columns":      int(getattr(ds, "Columns", 0)),
            "transfer_syntax": str(getattr(ds.file_meta, "TransferSyntaxUID", ""))
                               if hasattr(ds, "file_meta") and ds.file_meta else "",
        }
    except Exception as e:
        return {
            "path":       str(path.relative_to(storage_path)),
            "abs_path":   str(path),
            "size_bytes": path.stat().st_size,
            "modified":   datetime.fromtimestamp(path.stat().st_mtime).isoformat(),
            "error":      str(e),
        }


# ── API routes ─────────────────────────────────────────────────────────────────

@app.get("/api/files")
def list_files(search: str = "", limit: int = 500):
    """Return a list of all received .dcm files, newest first."""
    files = sorted(
        storage_path.rglob("*.dcm"),
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )[:limit]

    summaries = [file_summary(f) for f in files]

    if search:
        s = search.lower()
        summaries = [
            f for f in summaries
            if s in f.get("patient_name", "").lower()
            or s in f.get("patient_id",   "").lower()
            or s in f.get("modality",      "").lower()
            or s in f.get("study_desc",    "").lower()
            or s in f.get("path",          "").lower()
        ]

    return summaries


@app.get("/api/file")
def get_file_tags(path: str = Query(..., description="Relative path from storage root")):
    """Return full DICOM tag tree for a given file."""
    full_path = (storage_path / path).resolve()

    # Security: make sure it's within storage_path
    try:
        full_path.relative_to(storage_path.resolve())
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid path")

    if not full_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    try:
        ds = pydicom.dcmread(str(full_path))
        return {
            "summary": file_summary(full_path),
            "tags":    dataset_to_tags(ds),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/config")
def get_config():
    return {
        "ae_title":    os.getenv("AE_TITLE",     DEFAULT_AE_TITLE),
        "listen_port": int(os.getenv("LISTEN_PORT", str(DEFAULT_LISTEN_PORT))),
        "storage_path": str(storage_path),
        "web_port":    DEFAULT_WEB_PORT,
    }


@app.get("/api/stats")
def get_stats():
    files = list(storage_path.rglob("*.dcm"))
    total_bytes = sum(f.stat().st_size for f in files)
    return {
        "total_files": len(files),
        "total_bytes": total_bytes,
        "storage_path": str(storage_path),
    }


# ── Static files / SPA ────────────────────────────────────────────────────────

@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "web" / "index.html")


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DICOM Inspector web UI")
    parser.add_argument("--web-port",    default=DEFAULT_WEB_PORT, type=int)
    parser.add_argument("--storage-path", default=DEFAULT_STORAGE)
    args = parser.parse_args()

    storage_path = Path(args.storage_path)
    storage_path.mkdir(parents=True, exist_ok=True)

    print(f"""
╔══════════════════════════════════════════╗
║  DICOM Inspector — Web UI                ║
║  URL      : http://localhost:{args.web_port:<13}║
║  Storage  : {str(storage_path):<30}║
╚══════════════════════════════════════════╝
""")

    uvicorn.run(app, host="0.0.0.0", port=args.web_port, log_level="warning")
