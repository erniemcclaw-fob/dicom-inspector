"""
receiver.py — DICOM SCP (C-STORE listener)

Accepts incoming DICOM C-STORE associations and saves each file to:
  ./received/<YYYY-MM-DD>/<StudyInstanceUID>/<SOPInstanceUID>.dcm

Configuration via environment variables or command-line args:
  AE_TITLE   (default: INSPECTOR)
  LISTEN_PORT (default: 11112)
  STORAGE_PATH (default: ./received)
"""

import os
import sys
import logging
import argparse
import hashlib
from datetime import datetime
from pathlib import Path

from pynetdicom import AE, evt, AllStoragePresentationContexts, ALL_TRANSFER_SYNTAXES
from pynetdicom.sop_class import Verification
import pydicom

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("dicom-receiver")


def get_storage_path(ds, base_path: Path) -> Path:
    """Build a hierarchical storage path for a DICOM dataset."""
    study_date = getattr(ds, "StudyDate", None) or datetime.now().strftime("%Y%m%d")
    # Format as YYYY-MM-DD
    try:
        date_folder = f"{study_date[:4]}-{study_date[4:6]}-{study_date[6:8]}"
    except Exception:
        date_folder = datetime.now().strftime("%Y-%m-%d")

    study_uid  = getattr(ds, "StudyInstanceUID",  "UNKNOWN_STUDY")
    sop_uid    = getattr(ds, "SOPInstanceUID",    f"instance_{datetime.now().timestamp()}")

    dest = base_path / date_folder / str(study_uid)
    dest.mkdir(parents=True, exist_ok=True)
    return dest / f"{sop_uid}.dcm"


def make_handler(base_path: Path):
    def handle_store(event):
        ds = event.dataset
        ds.file_meta = event.file_meta

        filepath = get_storage_path(ds, base_path)

        # Write raw bytes exactly as received — no re-encoding
        with open(filepath, "wb") as f:
            ds.save_as(f, write_like_original=True)

        size_kb = filepath.stat().st_size / 1024
        patient = getattr(ds, "PatientName", "Unknown")
        modality = getattr(ds, "Modality", "??")
        sop_uid  = getattr(ds, "SOPInstanceUID", "unknown")

        logger.info(
            f"  ✓ Stored [{modality}] {patient} → {filepath.name} ({size_kb:.1f} KB)"
        )
        return 0x0000  # Success

    return handle_store


def run(ae_title: str, port: int, storage_path: Path):
    storage_path.mkdir(parents=True, exist_ok=True)

    ae = AE(ae_title=ae_title)

    # Accept all storage SOP classes with all transfer syntaxes
    for context in AllStoragePresentationContexts:
        ae.add_supported_context(context.abstract_syntax, ALL_TRANSFER_SYNTAXES)

    # Also accept C-ECHO (ping)
    ae.add_supported_context(Verification)

    handlers = [
        (evt.EVT_C_STORE, make_handler(storage_path)),
        (evt.EVT_C_ECHO,  lambda e: 0x0000),
        (evt.EVT_CONN_OPEN,  lambda e: logger.info(
            f"  → Connection from {e.address[0]}:{e.address[1]}"
        )),
        (evt.EVT_CONN_CLOSE, lambda e: logger.info("  ← Connection closed")),
    ]

    print(f"""
╔══════════════════════════════════════════╗
║  DICOM Inspector — Receiver              ║
║  AE Title : {ae_title:<30}║
║  Port     : {port:<30}║
║  Storage  : {str(storage_path):<30}║
╚══════════════════════════════════════════╝
Waiting for incoming DICOM associations...
Press Ctrl+C to stop.
""")

    ae.start_server(
        ("0.0.0.0", port),
        block=True,
        evt_handlers=handlers,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DICOM C-STORE receiver")
    parser.add_argument("--ae-title",     default=os.getenv("AE_TITLE",    "INSPECTOR"))
    parser.add_argument("--port",         default=int(os.getenv("LISTEN_PORT", "11112")), type=int)
    parser.add_argument("--storage-path", default=os.getenv("STORAGE_PATH", "./received"))
    args = parser.parse_args()

    run(
        ae_title=args.ae_title,
        port=args.port,
        storage_path=Path(args.storage_path),
    )
