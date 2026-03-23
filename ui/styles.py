"""
QSS Stylesheets for the Easy Paper application.
Modern, clean design with a professional color palette.
"""

MAIN_STYLESHEET = """
/* ── Global ────────────────────────────────────────────────── */
QMainWindow {
    background-color: #f5f5f5;
}

QWidget {
    font-family: "Segoe UI", "Arial", sans-serif;
    font-size: 13px;
    color: #1a1a2e;
}

/* ── Top Toolbar ───────────────────────────────────────────── */
QToolBar {
    background-color: #1a1a2e;
    border: none;
    padding: 4px 8px;
    spacing: 6px;
}

QToolBar QToolButton {
    color: #e0e0e0;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 6px 14px;
    font-weight: 500;
    font-size: 13px;
}

QToolBar QToolButton:hover {
    background-color: #2d2d4a;
    border-color: #4a4a6a;
}

QToolBar QToolButton:pressed {
    background-color: #3d3d5c;
}

/* ── Buttons ───────────────────────────────────────────────── */
QPushButton {
    background-color: #2563eb;
    color: white;
    border: none;
    border-radius: 6px;
    padding: 8px 20px;
    font-weight: 600;
    font-size: 13px;
    min-height: 18px;
}

QPushButton:hover {
    background-color: #1d4ed8;
}

QPushButton:pressed {
    background-color: #1e40af;
}

QPushButton:disabled {
    background-color: #94a3b8;
    color: #e2e8f0;
}

QPushButton#btnSecondary {
    background-color: #f1f5f9;
    color: #334155;
    border: 1px solid #cbd5e1;
}

QPushButton#btnSecondary:hover {
    background-color: #e2e8f0;
}

QPushButton#btnDanger {
    background-color: #dc2626;
    color: #ffffff;
    border: 1px solid #b91c1c;
    padding: 6px 12px;
}

QPushButton#btnDanger:hover {
    background-color: #b91c1c;
}

QPushButton#btnSuccess {
    background-color: #16a34a;
}

QPushButton#btnSuccess:hover {
    background-color: #15803d;
}

/* ── Drop Zone ─────────────────────────────────────────────── */
QFrame#dropZone {
    background-color: #ffffff;
    border: 2px dashed #94a3b8;
    border-radius: 12px;
    min-height: 230px;
}

QFrame#dropZone:hover {
    border-color: #2563eb;
    background-color: #eff6ff;
}

QFrame#dropZone:focus {
    border-color: #2563eb;
    border-style: solid;
    background-color: #eff6ff;
}

QFrame#dropZoneActive {
    background-color: #dbeafe;
    border: 2px dashed #2563eb;
    border-radius: 12px;
    min-height: 230px;
}

/* ── Cards / Panels ────────────────────────────────────────── */
QFrame#card {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 12px;
}

QGroupBox {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 16px;
    padding-top: 28px;
    margin-top: 8px;
    font-weight: 600;
    font-size: 13px;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 4px 12px;
    color: #1e293b;
}

/* ── Question List ─────────────────────────────────────────── */
QListWidget {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}

QListWidget::item {
    padding: 10px 12px;
    border-bottom: 1px solid #f1f5f9;
    border-radius: 4px;
    margin: 2px;
}

QListWidget::item:selected {
    background-color: #dbeafe;
    color: #1e40af;
    border: 1px solid #93c5fd;
}

QListWidget::item:hover {
    background-color: #f8fafc;
}


/* Option editor list: item widgets control their own spacing */
QListWidget#optionEditorList {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 6px;
}

QListWidget#optionEditorList::item {
    padding: 0px;
    margin: 0px;
    border: none;
}

QListWidget#optionEditorList::item:selected {
    background: transparent;
    border: none;
}

QFrame#optionRow {
    background-color: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
}

/* ── Text Editor ───────────────────────────────────────────── */
QTextEdit {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 10px;
    font-family: "Segoe UI", "Arial", sans-serif;
    font-size: 13px;
    selection-background-color: #bfdbfe;
    selection-color: #1e293b;
}

QTextEdit:focus {
    border-color: #2563eb;
}

/* ── Line Edits ────────────────────────────────────────────── */
QLineEdit {
    background-color: #ffffff;
    border: 1px solid #d1d5db;
    border-radius: 6px;
    padding: 8px 12px;
    font-size: 13px;
}

QLineEdit:focus {
    border-color: #2563eb;
    outline: none;
}

QComboBox, QSpinBox {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #d1d5db;
    border-radius: 6px;
    padding: 6px 10px;
}

QComboBox:focus, QSpinBox:focus {
    border-color: #2563eb;
}

QComboBox QLineEdit {
    background: transparent;
    color: #0f172a;
    selection-background-color: #bfdbfe;
    selection-color: #1e293b;
}

QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    selection-background-color: #dbeafe;
    selection-color: #1e3a8a;
    outline: 0;
}

QComboBox QAbstractItemView::item {
    min-height: 26px;
    padding: 4px 8px;
}

QComboBox QAbstractItemView::item:hover {
    background-color: #eff6ff;
    color: #1e3a8a;
}

/* ── Labels ────────────────────────────────────────────────── */
QLabel#heading {
    font-size: 18px;
    font-weight: 700;
    color: #0f172a;
}

QLabel#subheading {
    font-size: 14px;
    font-weight: 600;
    color: #334155;
}

QLabel#muted {
    color: #64748b;
    font-size: 12px;
}

/* ── Scroll Areas ──────────────────────────────────────────── */
QScrollArea {
    border: none;
    background-color: transparent;
}

QScrollBar:vertical {
    background-color: #f1f5f9;
    width: 8px;
    border-radius: 4px;
}

QScrollBar::handle:vertical {
    background-color: #cbd5e1;
    border-radius: 4px;
    min-height: 30px;
}

QScrollBar::handle:vertical:hover {
    background-color: #94a3b8;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

/* ── Status Bar ────────────────────────────────────────────── */
QStatusBar {
    background-color: #1e293b;
    color: #cbd5e1;
    font-size: 12px;
    padding: 2px 8px;
}

/* ── Splitter ──────────────────────────────────────────────── */
QSplitter::handle {
    background-color: #e2e8f0;
}

QSplitter::handle:horizontal {
    width: 2px;
}

/* ── Progress Bar ──────────────────────────────────────────── */
QProgressBar {
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    background-color: #f1f5f9;
    text-align: center;
    font-size: 11px;
    color: #334155;
    height: 20px;
}

QProgressBar::chunk {
    background-color: #2563eb;
    border-radius: 5px;
}

/* ── Dialog ────────────────────────────────────────────────── */
QDialog {
    background-color: #f8fafc;
}

/* ── Tab Widget ────────────────────────────────────────────── */
QTabWidget::pane {
    border: 1px solid #e2e8f0;
    border-radius: 0 0 8px 8px;
    background-color: #ffffff;
}

QTabBar::tab {
    background-color: #f1f5f9;
    border: 1px solid #e2e8f0;
    border-bottom: none;
    padding: 8px 18px;
    margin-right: 2px;
    border-radius: 6px 6px 0 0;
    font-weight: 500;
}

QTabBar::tab:selected {
    background-color: #ffffff;
    color: #2563eb;
    font-weight: 600;
}

QTabBar::tab:hover {
    background-color: #e2e8f0;
}
"""

