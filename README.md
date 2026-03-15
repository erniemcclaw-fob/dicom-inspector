# DICOM Inspector

A lightweight DICOM C-STORE receiver and metadata browser for Mac. No Docker required.

## What it does

- Listens for incoming DICOM files over the network (C-STORE SCP)
- Saves each received file to `./received/<date>/<StudyUID>/`
- Serves a web UI at `http://localhost:8765` to browse files and inspect every DICOM tag

## Quick start

```bash
# Install dependencies (once)
pip3 install -r requirements.txt

# Start with defaults (AE=INSPECTOR, port=11112, web UI=8765)
chmod +x run.sh
./run.sh
```

Then open **http://localhost:8765** in your browser.

## Configuration

```bash
# Custom AE title and port
./run.sh --ae-title MY_SCANNER --port 11113

# All options
./run.sh \
  --ae-title    INSPECTOR \   # AE title this SCP responds to
  --port        11112 \       # DICOM C-STORE listen port
  --storage     ./received \  # where .dcm files are saved
  --web-port    8765          # web UI port
```

Or use environment variables:
```bash
AE_TITLE=MY_AE LISTEN_PORT=11113 ./run.sh
```

## Sending a test image

If you have `dcmtk` installed:
```bash
# C-ECHO (ping)
echoscu 127.0.0.1 11112 -aec INSPECTOR

# C-STORE a file
storescu 127.0.0.1 11112 -aec INSPECTOR /path/to/file.dcm

# Install dcmtk on Mac
brew install dcmtk
```

Or from Horos, OsiriX, or any DICOM viewer: add `INSPECTOR` as a DICOM node at
`127.0.0.1:11112` and send images using the app's "Send to" function.

## File storage layout

```
received/
└── 2026-03-15/
    └── 1.2.840.10008.5.1.4.1.1.2.xxx/   ← StudyInstanceUID
        ├── 1.2.3.4.5.xxx.dcm
        ├── 1.2.3.4.5.yyy.dcm
        └── ...
```

## Web UI features

- **File list** — all received files, newest first, with patient name, modality, timestamp
- **Search** — filter by patient name, ID, modality, or path
- **Tag inspector** — click any file to see its full DICOM tag tree (group, element, VR, value)
- **File meta toggle** — show/hide the (0002,xxxx) file meta header tags
- **Tag filter** — search within tags by name, tag number, or value
- **Auto-refresh** — file list updates every 5 seconds automatically
