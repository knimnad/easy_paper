# Easy Paper

Easy Paper is a production-focused Windows desktop application for converting scanned MCQ exam content into clean, printable papers with professional formatting and export workflows.

It combines:

- AI-assisted extraction (Gemini vision),
- local image cleanup and region detection,
- an interactive editor/preview workflow,
- paper-grade pagination,
- DOCX/PDF export,
- offline single-device licensing,
- secure local API key storage using Windows DPAPI.

## 1. Product Scope

Easy Paper is designed for teachers, paper setters, tuition institutes, and exam publishers who need to transform raw scans/screenshots into standardized exam papers quickly while preserving math notation and figure layouts.

Core outcomes:

- extract question stem + options + figures from image input,
- allow manual correction before output,
- keep output structure consistent for printing,
- reduce data loss during page splitting,
- enforce commercial distribution control via offline license files.

## 2. Technical Highlights

- Desktop stack: PyQt6 with custom QSS-based UI system.
- AI extraction provider: Gemini (`google-genai` SDK, model configurable).
- Fallback-ready architecture: abstract LLM service layer (`LLMService`) with provider-specific implementations.
- Local region extraction: PaddleOCR/PP-Structure-lite strategy with OpenCV fallback heuristics.
- Math rendering: hybrid text + image rendering path for LaTeX expressions.
- Pagination engine: page-aware paper preview that keeps question blocks together and exports from rendered page HTML for high fidelity.
- Export engines:
  - DOCX via `python-docx` with A4 setup, borders, and non-splitting table rows.
  - PDF via Qt print pipeline using already-rendered preview pages.
- Security:
  - Offline signed license validation (Ed25519).
  - Device-locked license IDs.
  - DPAPI encryption for locally stored secrets.
- Distribution:
  - PyInstaller build (`easy_paper.spec`)
  - Inno Setup installer (`installer/EasyPaper.iss`) with shortcut creation and first-run settings bootstrap.

## 3. End-to-End Workflow

1. User drops/pastes/selects a question image.
2. UI dispatches extraction in a background worker thread.
3. Gemini returns structured JSON (`question_text`, `options`, `figures`).
4. Shared parser sanitizes/repairs JSON, normalizes fields, builds `Question` model.
5. Image service crops figures/options and cleans scanned artifacts.
6. User edits question/option/figure content manually if needed.
7. Preview tab displays single-question layout behavior.
8. Paper tab composes all questions into paginated A4 preview pages.
9. Export:
   - DOCX: structured document generation using model state.
   - PDF: direct page-by-page render of paper preview HTML (preview-to-PDF fidelity).

## 4. Architecture

### 4.1 UI Layer (`ui/`)

- `main_window.py`
  - application shell, top toolbar, status bar branding, and tab orchestration.
  - background extraction worker (`LLMWorker`) for non-blocking UI.
  - central export actions (`_on_export_docx`, `_on_export_pdf`).
- `drop_zone.py`
  - drag/drop + browse + Ctrl+V image ingestion.
- `question_list.py`
  - ordered sidebar list, renumbering, reorder up/down, delete.
- `editor_widget.py`
  - manual editing of question stem, options, and figures.
  - supports image paste/browse for options/figures with same cleanup pipeline.
- `preview_widget.py`
  - single-question live preview and layout controls (columns, figure position, option placement).
  - LaTeX conversion and rendering helpers.
- `paper_preview_widget.py`
  - full-paper A4 page simulation with title block controls and page break visualization.
  - block-level pagination logic and rendered-page caching for PDF export.
- `settings_dialog.py`
  - model selection and provider settings handling.
- `license_dialog.py`
  - activation UI for importing signed device license file.
- `styles.py`
  - centralized visual theme (dark toolbar + light content panels).

### 4.2 Domain Model (`models/`)

- `question.py`
  - `Question`, `OptionItem`, `Figure`, `BoundingBox`.
  - enums for `OptionType`, `FigureLayout`, and side-layout option placement.
  - per-question layout controls:
    - option columns (1/2/3/4/5),
    - figure width,
    - option image height,
    - equation scale.

### 4.3 Services Layer (`services/`)

- `llm_service.py`
  - abstract base service and shared extraction prompt.
  - JSON parsing/sanitization/repair for malformed or truncated model responses.
- `gemini_service.py`
  - Gemini-specific request/response handling with token logging and friendly error translation.
- `groq_service.py`
  - optional alternate provider implementation retained for architecture extensibility.
- `image_service.py`
  - local region extraction integration,
  - crop generation for options/figures,
  - background cleaning, edge-noise trimming, quality preservation.
- `local_layout_service.py`
  - local detector strategy:
    - lightweight layout + OCR path,
    - optional PP-Structure backend,
    - OpenCV fallback component detection.
- `docx_service.py`
  - A4 document assembly,
  - page border + typography control,
  - option grid generation with anti-split row behavior.
- `license_service.py`
  - single-device offline validation using embedded public key (`assets/license_public_key.pem`).
- `secret_store.py`
  - DPAPI encrypt/decrypt wrappers for Windows local secret protection.

### 4.4 Configuration (`config.py`)

Responsibilities:

- app constants (`APP_NAME`, version, A4 metrics),
- user writable directories (`~/.easy_paper`),
- runtime settings load/save,
- `.env` hydration to process environment,
- encrypted secret persistence via DPAPI (`gemini_api_key_enc`, `groq_api_key_enc`).

## 5. Pagination and Export Fidelity Design

The paper rendering pipeline is intentionally strict:

- paper preview computes A4 page metrics from widget width,
- each question renders as a block (`break-inside: avoid`),
- block heights are measured using `QTextDocument` before pagination,
- a safety margin is applied to prevent risky edge overflow,
- rebalance step shifts overflow blocks to next page,
- rendered page HTML is cached (`_rendered_page_html`),
- PDF export iterates those cached pages and draws them one by one.

Why this matters:

- preview and exported PDF page break points remain aligned,
- question + options + figure blocks are less likely to split unexpectedly,
- layout decisions are visible before export.

## 6. Math Rendering Strategy

`preview_widget.py` implements mixed math rendering:

- inline LaTeX tokens are normalized and converted to HTML/Unicode where possible,
- complex fractions/square roots can render as generated images via matplotlib,
- sizing is dynamically tied to selected body/option font sizes.

DOCX path:

- uses `latex_to_unicode()` conversions for broad compatibility in Word,
- sets `Cambria Math` where needed for readable formula output.

## 7. Security and Commercial Controls

### 7.1 Offline Licensing

- License format: JSON payload + base64 Ed25519 signature.
- Payload includes:
  - `product`,
  - `customer_name`,
  - `device_id`,
  - `issued_at`,
  - `expires_at`,
  - `license_id`,
  - `edition`.
- Device binding: derived from machine-specific fingerprint hash.
- Enforcement policy (`EASY_PAPER_LICENSE_ENFORCE`):
  - `auto` (default),
  - explicit `true/false` modes.

Activation flow:

1. App starts.
2. If enforcement is enabled and no valid installed license exists, activation dialog opens.
3. User imports license file.
4. Signature, product, device, expiry are validated.
5. Installed license is copied to `~/.easy_paper/license.json`.

### 7.2 Secret Handling (API Keys)

- Runtime settings live in `~/.easy_paper/settings.json`.
- Secret fields are stored encrypted on Windows using DPAPI (`dpapi:<base64>` format).
- Plaintext fields are migrated/cleared on save.
- `.env` and environment variables can still override at runtime.

Important: DPAPI protects at-rest local storage, but does not make embedded installer secrets unextractable from binaries if distributed broadly.

## 8. Prerequisites

- OS: Windows 10/11 (x64 recommended for packaged distribution).
- Python: 3.11 preferred for development.
- Pip dependencies from:
  - `requirements.txt` (floating),
  - `requirements-stable.lock.txt` (stable/reproducible).
- Inno Setup 6.x for installer compilation.

## 9. Local Development Setup

### 9.1 Quick Start (stable venv rebuild)

```powershell
.\scripts\rebuild_stable_venv.ps1
```

This script:

- creates a fresh `.venv`,
- installs locked dependencies,
- copies `sitecustomize.py` into site-packages for Windows DLL bootstrap.

### 9.2 Manual Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 9.3 Run

```powershell
.\scripts\run_app.ps1
```

or:

```powershell
.\.venv\Scripts\python.exe main.py
```

## 10. Settings and Runtime Data Paths

- Settings directory: `~/.easy_paper/`
- Main settings file: `~/.easy_paper/settings.json`
- Logs: `~/.easy_paper/logs/easy_paper.log`
- Temp image workspace: `~/.easy_paper/temp`
- Installed license: `~/.easy_paper/license.json`

## 11. Build and Packaging

### 11.1 Build executable (PyInstaller)

```powershell
.\.venv\Scripts\python.exe -m PyInstaller easy_paper.spec
```

Output:

- `dist\EasyPaper\EasyPaper.exe`

### 11.2 Build installer (Inno Setup)

Set installer-time API key:

```powershell
$env:GEMINI_API_KEY="YOUR_KEY_HERE"
```

Compile:

```powershell
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" "installer\EasyPaper.iss"
```

Output (default):

- `installer\Output\EasyPaperSetup.exe`

Installer behavior:

- installs app to `C:\Program Files\Easy Paper`,
- creates Start Menu shortcut,
- optional desktop shortcut task,
- writes initial user settings file to `%USERPROFILE%\.easy_paper\settings.json`,
- launches app post-install (unless silent mode).

## 12. Offline License Operations (CLI)

### 12.1 Generate signing keys (owner machine only)

```powershell
.\.venv\Scripts\python.exe scripts\license_manager.py generate-keys
```

Default outputs:

- private: `license_keys\private_key.pem`
- public: `assets\license_public_key.pem`

### 12.2 Get customer machine device ID

On target machine:

```powershell
.\.venv\Scripts\python.exe scripts\license_manager.py device-id
```

or from activation dialog "Copy Device ID".

### 12.3 Issue license file

```powershell
.\.venv\Scripts\python.exe scripts\license_manager.py issue `
  --private-key license_keys\private_key.pem `
  --customer "Customer_Name" `
  --device-id "EP-XXXX-XXXX-XXXX-XXXX" `
  --expires 2026-12-31 `
  --out licenses\Customer_Name.json `
  --force
```

Lifetime license:

```powershell
--expires lifetime
```

### 12.4 Activate in app

- start app on customer machine,
- open activation dialog,
- import issued `.json` license.

## 13. Repository Layout

```text
easy_paper/
|- assets/                     # icons, public key, branding assets
|- installer/                  # Inno Setup script(s)
|- models/                     # question domain model
|- scripts/                    # operational scripts (run, venv rebuild, license manager)
|- services/                   # LLM/image/export/license/secret services
|- ui/                         # PyQt widgets and rendering logic
|- main.py                     # app entry point
|- config.py                   # runtime config + settings persistence
|- easy_paper.spec             # PyInstaller spec
|- requirements.txt
|- requirements-stable.lock.txt
`- sitecustomize.py            # native runtime bootstrap for Windows
```

## 14. Engineering Decisions and Trade-offs

- Desktop-first architecture to keep editing/pagination responsive and offline-friendly.
- Shared LLM parser layer to minimize provider-specific divergence.
- Strong emphasis on render predictability over minimal code complexity.
- Local preprocessing pipeline retained even with AI extraction to improve figure quality and reduce watermark/noise.
- Offline signed licensing chosen to support one-device commercial distribution without mandatory online license servers.

## 15. Common Troubleshooting

- `PermissionError` when rebuilding PyInstaller output:
  - close running `EasyPaper.exe`,
  - ensure no Explorer preview/antivirus lock on `dist\EasyPaper`.
- `No module named ...` in packaged build:
  - rebuild `.venv` using `scripts\rebuild_stable_venv.ps1`,
  - rebuild PyInstaller from clean environment.
- Installer cannot find `ISCC.exe`:
  - verify Inno Setup install path and call full executable path.
- App says API key not configured:
  - ensure `~/.easy_paper/settings.json` exists with `gemini_api_key` (or encrypted variant),
  - or set `GEMINI_API_KEY` environment variable before launch.
- License rejected:
  - verify device ID matches exactly,
  - verify `product` is `Easy Paper`,
  - verify expiry date format (`YYYY-MM-DD` or `lifetime`),
  - ensure public/private key pair are from the same generation.

## 16. Security Notes

- Never commit:
  - `license_keys/` private keys,
  - customer license files,
  - real API keys.
- Current `.gitignore` already excludes sensitive licensing artifacts and `.env`.
- For stronger commercial hardening in future releases:
  - code signing,
  - backend proxy for API key isolation,
  - telemetry-backed seat/license analytics,
  - update channel with signature verification.

## 17. Status

This project is production-capable for controlled Windows distribution and demonstrates full-stack desktop product engineering across:

- AI integration,
- parsing resilience,
- rendering/pagination correctness,
- document generation,
- installer/release engineering,
- license enforcement and local secret security.
