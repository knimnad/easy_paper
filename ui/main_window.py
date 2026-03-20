"""
Main application window.

Orchestrates all UI components: drop zone, question list, editor, preview,
and export actions. Manages the LLM API calls in a background thread.
"""

from __future__ import annotations

import logging
import traceback
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal, QObject
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
    QToolBar, QStatusBar, QFileDialog, QMessageBox, QProgressBar,
    QLabel, QTabWidget, QApplication, QPushButton, QInputDialog,
)

from config import (
    load_settings, save_settings, APP_NAME, APP_VERSION, TEMP_DIR,
    A4_WIDTH_MM, A4_HEIGHT_MM,
)
from models.question import Question, FigureLayout, SideOptionPlacement
from services.llm_service import LLMService
from services.gemini_service import GeminiService
from services.groq_service import GroqService
from services.image_service import ImageService
from services.docx_service import DocxService
from ui.drop_zone import DropZone
from ui.preview_widget import PreviewWidget
from ui.editor_widget import EditorWidget
from ui.paper_preview_widget import PaperPreviewWidget
from ui.question_list import QuestionListWidget
from ui.settings_dialog import SettingsDialog
from ui.styles import MAIN_STYLESHEET

logger = logging.getLogger(__name__)


# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Background worker for LLM API calls
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

class _LLMWorkerSignals(QObject):
    """Signals for the LLM background worker."""
    finished = pyqtSignal(object)    # Question
    error = pyqtSignal(str)          # error message


class LLMWorker(QThread):
    """Runs LLM extraction in a background thread."""

    def __init__(
        self,
        llm_service: LLMService,
        image_service: ImageService,
        image_path: Path,
    ):
        super().__init__()
        self.signals = _LLMWorkerSignals()
        self._llm = llm_service
        self._image_svc = image_service
        self._image_path = image_path

    def run(self) -> None:
        try:
            # Step 1: Extract question via the active LLM provider
            question = self._llm.extract_question(self._image_path)

            # Step 2: Crop image regions (options & figures)
            self._image_svc.process_question(question)

            self.signals.finished.emit(question)
        except Exception as exc:
            logger.error("LLM error: %s", exc)
            self.signals.error.emit(str(exc))


# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Main Window
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

class MainWindow(QMainWindow):
    """Central application window."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setMinimumSize(1100, 700)
        self.resize(1280, 780)

        # Load settings
        self._settings = load_settings()

        # LLM Services â€” both are created once; we switch between them
        self._gemini = GeminiService(
            api_key=self._settings.get("gemini_api_key", ""),
            model_name=self._settings.get("gemini_model", "gemini-2.5-flash"),
        )
        self._groq = GroqService(
            api_key=self._settings.get("groq_api_key", ""),
            model_name=self._settings.get(
                "groq_model",
                "meta-llama/llama-4-scout-17b-16e-instruct",
            ),
        )
        self._active_provider: str = self._settings.get(
            "active_provider", "gemini"
        )
        self._image_svc = ImageService()
        self._docx_svc = self._create_docx_service()

        # State
        self._questions: dict[str, Question] = {}  # id -> Question
        self._active_worker: Optional[LLMWorker] = None
        self._active_input_path: Optional[Path] = None

        # Sticky defaults â€” last-used per-question settings become
        # defaults for the next generated question.
        self._default_option_columns: int = 2
        self._default_figure_layout: FigureLayout = FigureLayout.CENTER
        self._default_figure_width: int = 350
        self._default_option_image_height: int = 60
        self._default_option_equation_scale: int = 100
        self._default_side_option_placement: SideOptionPlacement = SideOptionPlacement.UNDER_BOTH

        # Build UI
        self._setup_toolbar()
        self._setup_central_widget()
        self._setup_statusbar()
        self.setStyleSheet(MAIN_STYLESHEET)

        # Apply initial settings to both preview toolbars (keep them in sync)
        _init_font = self._settings.get("font_name", "Times New Roman")
        _init_size = self._settings.get("font_size_pt", 11)
        self._paper_preview.set_font(_init_font)
        self._paper_preview.set_font_size(_init_size)
        self._paper_preview.set_title(self._settings.get("paper_title", "Examination Paper"))
        self._preview.set_font(_init_font)
        self._preview.set_font_size(_init_size)

    # â”€â”€ Active LLM service â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    @property
    def _llm_service(self) -> LLMService:
        """Return whichever LLM service is currently active."""
        if self._active_provider == "groq":
            return self._groq
        return self._gemini

    # â”€â”€ Service factory â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _create_docx_service(self) -> DocxService:
        return DocxService(
            font_name=self._settings.get("font_name", "Times New Roman"),
            font_size_pt=self._settings.get("font_size_pt", 11),
            max_image_width_inches=self._settings.get("max_image_width_inches", 2.8),
        )

    # â”€â”€ Toolbar â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _setup_toolbar(self) -> None:
        toolbar = QToolBar("Main Toolbar")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        # App title
        title_label = QLabel(f"  {APP_NAME}  ")
        title_label.setStyleSheet(
            "color: white; font-weight: bold; font-size: 15px; margin-right: 16px;"
        )
        toolbar.addWidget(title_label)

        toolbar.addSeparator()

        # Actions
        self._act_new = QAction("New Paper", self)
        self._act_new.setToolTip("Clear all questions and start fresh")
        self._act_new.triggered.connect(self._on_new_paper)
        toolbar.addAction(self._act_new)

        self._act_export = QAction("Export DOCX", self)
        self._act_export.setToolTip("Generate and save the exam paper as DOCX")
        self._act_export.triggered.connect(self._on_export_docx)
        toolbar.addAction(self._act_export)

        toolbar.addSeparator()

        self._act_settings = QAction("Settings", self)
        self._act_settings.setToolTip("Configure LLM provider and model")
        self._act_settings.triggered.connect(self._on_open_settings)
        toolbar.addAction(self._act_settings)

    # â”€â”€ Central Widget â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _setup_central_widget(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(8)

        # â”€â”€ Left panel: Question list + drop zone â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)

        self._drop_zone = DropZone()
        self._drop_zone.image_dropped.connect(self._on_image_dropped)
        left_layout.addWidget(self._drop_zone)

        # Progress indicator
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)  # indeterminate
        self._progress.setVisible(False)
        self._progress.setFixedHeight(20)
        left_layout.addWidget(self._progress)

        self._status_label = QLabel("")
        self._status_label.setObjectName("muted")
        self._status_label.setVisible(False)
        left_layout.addWidget(self._status_label)

        self._question_list = QuestionListWidget()
        self._question_list.question_selected.connect(self._on_question_selected)
        self._question_list.delete_requested.connect(self._on_question_delete)
        left_layout.addWidget(self._question_list, stretch=1)

        # â”€â”€ Right panel: Editor + Preview + Paper tabs â”€â”€â”€â”€â”€â”€â”€â”€â”€
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self._tabs = QTabWidget()

        # Editor tab
        self._editor = EditorWidget()
        self._editor.question_updated.connect(self._on_question_updated)
        self._tabs.addTab(self._editor, "Edit")

        # Preview tab
        self._preview = PreviewWidget()
        self._preview.question_updated.connect(self._on_preview_question_updated)
        self._tabs.addTab(self._preview, "Preview")

        # Paper tab (full paper preview with toolbar and export)
        self._paper_preview = PaperPreviewWidget()
        self._paper_preview.export_docx_requested.connect(self._on_export_docx)
        self._paper_preview.export_pdf_requested.connect(self._on_export_pdf)
        self._tabs.addTab(self._paper_preview, "Paper")

        # Sync font settings when switching tabs
        self._tabs.currentChanged.connect(self._on_tab_changed)

        right_layout.addWidget(self._tabs)

        # â”€â”€ Splitter â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left_panel)
        splitter.addWidget(right_panel)
        splitter.setSizes([340, 740])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        main_layout.addWidget(splitter)

    # â”€â”€ Status Bar â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _setup_statusbar(self) -> None:
        self._statusbar = QStatusBar()
        self.setStatusBar(self._statusbar)
        self._statusbar.showMessage("Ready â€” drop an image to get started")

    # â”€â”€ Slot: Image dropped â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _on_image_dropped(self, file_path: str) -> None:
        """Handle a new image being uploaded via drop zone."""
        path = Path(file_path)
        if not path.exists():
            QMessageBox.warning(self, "File Not Found", f"Cannot find: {file_path}")
            return

        # Check API key for the active provider
        if self._active_provider == "groq":
            key_name = "groq_api_key"
            provider_label = "Groq"
        else:
            key_name = "gemini_api_key"
            provider_label = "Gemini"

        if not self._settings.get(key_name):
            QMessageBox.warning(
                self,
                "API Key Required",
                f"No {provider_label} API key is configured.\n\n"
                f"Please set '{key_name}' in\n"
                f"  ~/.easy_paper/settings.json\n"
                f"or set the environment variable "
                f"{'GROQ_API_KEY' if self._active_provider == 'groq' else 'GEMINI_API_KEY'}.",
            )
            return

        # Start background worker with the active LLM service
        self._active_input_path = path
        self._set_processing(True, f"Processing {path.name} via {provider_label}...")
        self._active_worker = LLMWorker(self._llm_service, self._image_svc, path)
        self._active_worker.signals.finished.connect(self._on_extraction_done)
        self._active_worker.signals.error.connect(self._on_extraction_error)
        self._active_worker.start()

    # â”€â”€ Slot: Extraction complete â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _on_extraction_done(self, question: Question) -> None:
        """Handle successful question extraction."""
        self._cleanup_temp_scan(question.source_image_path)
        self._set_processing(False)
        question.number = self._question_list.count() + 1

        # Apply sticky defaults from the last question the user configured
        question.option_columns = self._default_option_columns
        question.figure_layout = self._default_figure_layout
        question.figure_width = self._default_figure_width
        question.option_image_height = self._default_option_image_height
        question.option_equation_scale = self._default_option_equation_scale
        question.side_option_placement = self._default_side_option_placement

        # Store and display
        self._questions[question.id] = question
        self._question_list.add_question(question)
        self._editor.load_question(question)
        self._preview.show_question(question)
        self._tabs.setCurrentIndex(0)  # Show editor

        self._statusbar.showMessage(
            f"Extracted Q{question.number} â€” {len(question.options)} options, "
            f"{len(question.figures)} figure(s)"
        )
        self._drop_zone.reset()
        self._active_input_path = None

    def _on_extraction_error(self, error_msg: str) -> None:
        """Handle extraction failure."""
        self._cleanup_temp_scan(self._active_input_path)
        self._set_processing(False)
        self._statusbar.showMessage("Extraction failed")
        QMessageBox.critical(
            self,
            "Extraction Error",
            f"Failed to extract question:\n\n{error_msg}",
        )
        self._active_input_path = None

    # â”€â”€ Slot: Question list selection â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _on_question_selected(self, question_id: str) -> None:
        """Load a question into the editor and preview when selected."""
        q = self._questions.get(question_id)
        if q:
            self._editor.load_question(q)
            self._preview.show_question(q)

    def _on_question_delete(self, question_id: str) -> None:
        """Delete a question after confirmation."""
        reply = QMessageBox.question(
            self,
            "Delete Question",
            "Are you sure you want to remove this question?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._questions.pop(question_id, None)
            self._question_list.remove_question(question_id)
            self._editor.clear()
            self._preview.clear()
            self._statusbar.showMessage("Question deleted")

    def _on_question_updated(self, question: Question) -> None:
        """Update preview and list when the editor modifies a question."""
        self._questions[question.id] = question
        self._question_list.update_question(question)
        self._preview.show_question(question)

    def _on_preview_question_updated(self, question: Question) -> None:
        """Update store and list when the preview toolbar modifies a question."""
        self._questions[question.id] = question
        self._question_list.update_question(question)

        # Remember these settings as defaults for next new question
        self._default_option_columns = question.option_columns
        self._default_figure_layout = question.figure_layout
        self._default_figure_width = question.figure_width
        self._default_option_image_height = question.option_image_height
        self._default_option_equation_scale = getattr(question, "option_equation_scale", 100)
        self._default_side_option_placement = getattr(
            question, "side_option_placement", SideOptionPlacement.UNDER_BOTH
        )

    # â”€â”€ Slot: Tab changed â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _on_tab_changed(self, index: int) -> None:
        """Sync font settings and refresh content when switching tabs."""
        if index == 1:
            # Switching to Preview â†’ pick up Paper tab's font settings
            self._preview.set_font(self._paper_preview.get_font_name())
            self._preview.set_font_size(self._paper_preview.get_font_size())
        elif index == 2:
            # Switching to Paper â†’ pick up Preview tab's font settings
            self._paper_preview.set_font(self._preview.get_font_name())
            self._paper_preview.set_font_size(self._preview.get_font_size())
            ordered = self._question_list.get_ordered_questions()
            self._paper_preview.set_questions(ordered)

    # â”€â”€ Slot: Export DOCX â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _on_export_docx(self) -> None:
        """Generate and save the DOCX file."""
        questions = self._question_list.get_ordered_questions()
        if not questions:
            QMessageBox.information(
                self, "No Questions", "Add at least one question before exporting."
            )
            return

        # Use Paper tab toolbar settings if available, otherwise ask
        if self._tabs.currentIndex() == 2:
            title = self._paper_preview.get_title()
        else:
            title, ok = QInputDialog.getText(
                self, "Paper Title", "Enter the exam paper title:",
                text=self._settings.get("paper_title", "Examination Paper"),
            )
            if not ok:
                return

        # File save dialog
        default_dir = self._settings.get("default_export_dir", str(Path.home()))
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save DOCX",
            str(Path(default_dir) / "exam_paper.docx"),
            "Word Document (*.docx);;All Files (*)",
        )
        if not path:
            return

        try:
            # Build DOCX service with Paper tab overrides when applicable
            if self._tabs.currentIndex() == 2:
                self._docx_svc = DocxService(
                    font_name=self._paper_preview.get_font_name(),
                    font_size_pt=self._paper_preview.get_font_size(),
                    max_image_width_inches=self._settings.get("max_image_width_inches", 2.8),
                )
            else:
                self._docx_svc = self._create_docx_service()

            self._docx_svc.generate(
                questions=questions,
                output_path=Path(path),
                title=title,
            )
            self._statusbar.showMessage(f"Exported {len(questions)} questions to {path}")
            QMessageBox.information(
                self,
                "Export Complete",
                f"Paper saved successfully!\n\n{path}",
            )
        except Exception as exc:
            logger.error("DOCX export error: %s", exc, exc_info=True)
            QMessageBox.critical(
                self,
                "Export Error",
                f"Failed to generate DOCX:\n\n{exc}",
            )

    # â”€â”€ Slot: Export PDF â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _on_export_pdf(self) -> None:
        """Generate and save a PDF that matches the Paper tab preview exactly."""
        questions = self._question_list.get_ordered_questions()
        if not questions:
            QMessageBox.information(
                self, "No Questions", "Add at least one question before exporting."
            )
            return

        # Ensure paper preview is up-to-date
        self._paper_preview.set_questions(questions)

        default_dir = self._settings.get("default_export_dir", str(Path.home()))
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save PDF",
            str(Path(default_dir) / "exam_paper.pdf"),
            "PDF Files (*.pdf);;All Files (*)",
        )
        if not path:
            return

        try:
            import re
            from PyQt6.QtPrintSupport import QPrinter
            from PyQt6.QtCore import QMarginsF, QRectF, QUrl, QSizeF
            from PyQt6.QtGui import (
                QPageSize, QPageLayout, QPainter, QPixmap,
                QTextDocument,
            )

            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(path)

            # Set page size and margins
            page_layout = QPageLayout(
                QPageSize(QPageSize.PageSizeId.A4),
                QPageLayout.Orientation.Portrait,
                QMarginsF(0, 0, 0, 0),  # Margins are embedded in preview HTML
            )
            printer.setPageLayout(page_layout)
            printer.setFullPage(True)

            browser = self._paper_preview.get_browser()
            source_doc = browser.document()
            source_page_size = self._paper_preview.get_render_page_size()
            page_html_list = self._paper_preview.get_rendered_pages_html()

            if not page_html_list:
                page_html_list = [source_doc.toHtml()]

            source_width = source_page_size.width()
            if source_width <= 0:
                source_width = browser.viewport().width()
            if source_width <= 0:
                source_width = 800  # fallback

            source_page_h = source_page_size.height()
            if source_page_h <= 0:
                source_page_h = source_width * (A4_HEIGHT_MM / A4_WIDTH_MM)

            # Gather image URLs used by rendered pages so each page document can resolve resources.
            img_src_re = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.IGNORECASE)
            image_sources: set[str] = set()
            for page_html in page_html_list:
                for src in img_src_re.findall(page_html):
                    src = (src or '').strip()
                    if src:
                        image_sources.add(src)

            resource_cache: dict[str, object] = {}
            for src in image_sources:
                qurl = QUrl(src)
                local_path = qurl.toLocalFile()
                if local_path:
                    pix = QPixmap(local_path)
                    if not pix.isNull():
                        resource_cache[src] = pix
                        continue
                resource = source_doc.resource(QTextDocument.ResourceType.ImageResource, qurl)
                if resource is not None:
                    resource_cache[src] = resource

            page_rect = printer.pageRect(QPrinter.Unit.DevicePixel)
            scale = page_rect.width() / source_width if source_width > 0 else 1.0

            painter = QPainter()
            if not painter.begin(printer):
                raise RuntimeError("Failed to initialise PDF painter")

            for page_idx, page_html in enumerate(page_html_list):
                if page_idx > 0:
                    printer.newPage()

                page_doc = QTextDocument()
                page_doc.setDefaultFont(source_doc.defaultFont())
                for src, resource in resource_cache.items():
                    page_doc.addResource(
                        QTextDocument.ResourceType.ImageResource,
                        QUrl(src),
                        resource,
                    )
                page_doc.setHtml(page_html)
                page_doc.setPageSize(QSizeF(source_width, source_page_h))

                painter.save()
                painter.scale(scale, scale)
                page_doc.drawContents(painter, QRectF(0, 0, source_width, source_page_h))
                painter.restore()

            painter.end()

            self._statusbar.showMessage(f"Exported PDF to {path}")
            QMessageBox.information(
                self,
                "Export Complete",
                f"PDF saved successfully!\n\n{path}",
            )
        except Exception as exc:
            logger.error("PDF export error: %s", exc, exc_info=True)
            QMessageBox.critical(
                self,
                "Export Error",
                f"Failed to generate PDF:\n\n{exc}",
            )

    # â”€â”€ Slot: New Paper â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _on_new_paper(self) -> None:
        """Clear all questions and start fresh."""
        if self._questions:
            reply = QMessageBox.question(
                self,
                "New Paper",
                "This will remove all questions. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self._questions.clear()
        self._question_list.clear_all()
        self._editor.clear()
        self._preview.clear()
        self._paper_preview.set_questions([])
        self._drop_zone.reset()
        self._statusbar.showMessage("Ready â€” drop an image to get started")

    # â”€â”€ Slot: Settings â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _on_open_settings(self) -> None:
        """Open the settings dialog."""
        dialog = SettingsDialog(self)
        if dialog.exec():
            new_settings = dialog.get_settings()
            self._settings = new_settings

            # Switch active provider
            self._active_provider = new_settings.get(
                "active_provider", "gemini"
            )

            # Update the model on the active service
            if self._active_provider == "groq":
                model = new_settings.get(
                    "groq_model",
                    "meta-llama/llama-4-scout-17b-16e-instruct",
                )
                self._groq.update_model(model)
            else:
                model = new_settings.get(
                    "gemini_model", "gemini-2.5-flash"
                )
                self._gemini.update_model(model)

            provider_label = (
                "Groq" if self._active_provider == "groq" else "Gemini"
            )
            self._statusbar.showMessage(
                f"Settings saved â€” provider: {provider_label}, model: {model}"
            )

    # â”€â”€ Helpers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _set_processing(self, active: bool, message: str = "") -> None:
        """Show/hide processing indicators."""
        self._progress.setVisible(active)
        self._status_label.setText(message)
        self._status_label.setVisible(active)
        self._drop_zone.setEnabled(not active)
        if active:
            self._statusbar.showMessage(message)

    def _cleanup_temp_scan(self, path: Optional[Path]) -> None:
        """Delete only app-generated temp scan files (never user originals)."""
        if path is None:
            return
        try:
            resolved = path.resolve()
            if (resolved.parent == TEMP_DIR.resolve()
                    and resolved.name.startswith("scan_")
                    and resolved.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".webp"}):
                resolved.unlink(missing_ok=True)
        except Exception:
            # Cleanup should never break user flow.
            pass




