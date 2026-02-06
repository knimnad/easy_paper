# Easy Paper

A local desktop application that converts scanned exam questions into well-formatted DOCX question papers.

## Features

- **Drag & Drop Upload** – Upload scanned images of exam questions
- **AI-Powered Extraction** – Uses Google Gemini Pro Vision to extract question text, options, and figures
- **LaTeX Math Support** – Preserves inline LaTeX equations from extracted content
- **Image Option Handling** – Detects and crops image-based answer options using bounding boxes
- **Rich Text Editor** – Edit extracted questions before exporting
- **Professional DOCX Output** – Generates exam papers with 2-column option layout and proper formatting
- **Offline-First** – All processing runs locally except the Gemini API call

## Tech Stack

- Python 3.10+
- PyQt6 (Desktop GUI)
- google-generativeai (Gemini Pro Vision API)
- Pillow + NumPy (Image processing)
- python-docx (Word document generation)

## Setup

1. Install dependencies:
   ```
   pip install -r requirements.txt
   ```

2. Set your Gemini API key in the app settings (gear icon) or set the environment variable:
   ```
   set GEMINI_API_KEY=your_api_key_here
   ```

3. Run the application:
   ```
   python main.py
   ```

## Building an Executable

```
pyinstaller easy_paper.spec
```

The built `.exe` will be in the `dist/` folder.

## Project Structure

```
easy_paper/
├── main.py                  # Application entry point
├── requirements.txt
├── easy_paper.spec          # PyInstaller spec
├── config.py                # App-wide configuration
├── models/
│   └── question.py          # Question data model
├── services/
│   ├── gemini_service.py    # Gemini API wrapper
│   ├── image_service.py     # Image processing & cropping
│   └── docx_service.py      # DOCX generation engine
├── ui/
│   ├── main_window.py       # Main application window
│   ├── drop_zone.py         # Drag-and-drop upload widget
│   ├── preview_widget.py    # Live question preview
│   ├── editor_widget.py     # Rich text editor for editing
│   ├── question_list.py     # Sidebar list of added questions
│   ├── settings_dialog.py   # API key and export settings
│   └── styles.py            # QSS stylesheets
└── assets/
    └── icon.png
```
