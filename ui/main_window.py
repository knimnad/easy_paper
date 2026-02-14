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

from config import load_settings, save_settings, APP_NAME, APP_VERSION
from models.question import Question, FigureLayout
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


# ────────────────────────────────────────────────────────────────────
# Background worker for LLM API calls
# ────────────────────────────────────────────────────────────────────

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
            logger.error("LLM worker error: %s", exc, exc_info=True)
            self.signals.error.emit(str(exc))


# ────────────────────────────────────────────────────────────────────
# Main Window
# ────────────────────────────────────────────────────────────────────

class MainWindow(QMainWindow):
    """Central application window."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setMinimumSize(1100, 700)
        self.resize(1280, 780)

        # Load settings
        self._settings = load_settings()

        # LLM Services — both are created once; we switch between them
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

        # Sticky defaults — last-used per-question settings become
        # defaults for the next generated question.
        self._default_option_columns: int = 2
        self._default_figure_layout: FigureLayout = FigureLayout.CENTER
        self._default_figure_width: int = 350
        self._default_option_image_height: int = 60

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

    # ── Active LLM service ────────────────────────────────────

    @property
    def _llm_service(self) -> LLMService:
        """Return whichever LLM service is currently active."""
        if self._active_provider == "groq":
            return self._groq
        return self._gemini

    # ── Service factory ────────────────────────────────────────

    def _create_docx_service(self) -> DocxService:
        return DocxService(
            font_name=self._settings.get("font_name", "Times New Roman"),
            font_size_pt=self._settings.get("font_size_pt", 11),
            max_image_width_inches=self._settings.get("max_image_width_inches", 2.8),
        )

    # ── Toolbar ────────────────────────────────────────────────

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

    # ── Central Widget ─────────────────────────────────────────

    def _setup_central_widget(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(8)

        # ── Left panel: Question list + drop zone ──────────────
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

        # ── Right panel: Editor + Preview + Paper tabs ─────────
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

        # ── Splitter ───────────────────────────────────────────
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left_panel)
        splitter.addWidget(right_panel)
        splitter.setSizes([340, 740])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        main_layout.addWidget(splitter)

    # ── Status Bar ─────────────────────────────────────────────

    def _setup_statusbar(self) -> None:
        self._statusbar = QStatusBar()
        self.setStatusBar(self._statusbar)
        self._statusbar.showMessage("Ready — drop an image to get started")

    # ── Slot: Image dropped ────────────────────────────────────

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
        self._set_processing(True, f"Processing {path.name} via {provider_label}...")
        self._active_worker = LLMWorker(self._llm_service, self._image_svc, path)
        self._active_worker.signals.finished.connect(self._on_extraction_done)
        self._active_worker.signals.error.connect(self._on_extraction_error)
        self._active_worker.start()

    # ── Slot: Extraction complete ──────────────────────────────

    def _on_extraction_done(self, question: Question) -> None:
        """Handle successful question extraction."""
        self._set_processing(False)
        question.number = self._question_list.count() + 1

        # Apply sticky defaults from the last question the user configured
        question.option_columns = self._default_option_columns
        question.figure_layout = self._default_figure_layout
        question.figure_width = self._default_figure_width
        question.option_image_height = self._default_option_image_height

        # Store and display
        self._questions[question.id] = question
        self._question_list.add_question(question)
        self._editor.load_question(question)
        self._preview.show_question(question)
        self._tabs.setCurrentIndex(0)  # Show editor

        self._statusbar.showMessage(
            f"Extracted Q{question.number} — {len(question.options)} options, "
            f"{len(question.figures)} figure(s)"
        )
        self._drop_zone.reset()

    def _on_extraction_error(self, error_msg: str) -> None:
        """Handle extraction failure."""
        self._set_processing(False)
        self._statusbar.showMessage("Extraction failed")
        QMessageBox.critical(
            self,
            "Extraction Error",
            f"Failed to extract question:\n\n{error_msg}",
        )

    # ── Slot: Question list selection ──────────────────────────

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

    # ── Slot: Tab changed ──────────────────────────────────────

    def _on_tab_changed(self, index: int) -> None:
        """Sync font settings and refresh content when switching tabs."""
        if index == 1:
            # Switching to Preview → pick up Paper tab's font settings
            self._preview.set_font(self._paper_preview.get_font_name())
            self._preview.set_font_size(self._paper_preview.get_font_size())
        elif index == 2:
            # Switching to Paper → pick up Preview tab's font settings
            self._paper_preview.set_font(self._preview.get_font_name())
            self._paper_preview.set_font_size(self._preview.get_font_size())
            ordered = self._question_list.get_ordered_questions()
            self._paper_preview.set_questions(ordered)

    # ── Slot: Export DOCX ──────────────────────────────────────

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

    # ── Slot: Export PDF ───────────────────────────────────────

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
            import math as _math
            from PyQt6.QtPrintSupport import QPrinter
            from PyQt6.QtCore import QMarginsF, QRectF, QUrl
            from PyQt6.QtGui import (
                QPageSize, QPageLayout, QPainter, QPixmap,
                QTextDocument,
            )
            from models.question import OptionType

            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(path)

            # Set page size and margins
            page_layout = QPageLayout(
                QPageSize(QPageSize.PageSizeId.A4),
                QPageLayout.Orientation.Portrait,
                QMarginsF(15, 15, 15, 15),  # mm
            )
            printer.setPageLayout(page_layout)

            # ── Build a print document that matches the preview exactly ──
            browser = self._paper_preview.get_browser()
            source_doc = browser.document()
            source_width = browser.viewport().width()
            if source_width <= 0:
                source_width = 800  # fallback

            # Clone the browser document to preserve layout and cached resources
            print_doc = source_doc.clone()

            # Pre-load all image resources into the clone so they render in PDF
            for q in questions:
                for fig in q.figures:
                    if fig.image_path and fig.image_path.exists():
                        url_str = "file:///" + str(fig.image_path).replace("\\", "/")
                        img = QPixmap(str(fig.image_path))
                        if not img.isNull():
                            print_doc.addResource(
                                QTextDocument.ResourceType.ImageResource,
                                QUrl(url_str), img,
                            )
                for opt in q.options:
                    if opt.option_type == OptionType.IMAGE and opt.image_path and opt.image_path.exists():
                        url_str = "file:///" + str(opt.image_path).replace("\\", "/")
                        img = QPixmap(str(opt.image_path))
                        if not img.isNull():
                            print_doc.addResource(
                                QTextDocument.ResourceType.ImageResource,
                                QUrl(url_str), img,
                            )

            # Set the same text width as the browser viewport so the layout
            # (tables, columns, image sizes) matches the preview exactly
            print_doc.setTextWidth(source_width)

            # ── Render to PDF using QPainter with uniform scaling ────────
            page_rect = printer.pageRect(QPrinter.Unit.DevicePixel)

            # Scale factor: map browser width → printer page width
            scale = page_rect.width() / source_width
            # Page height in source (browser) coordinates
            page_h_src = page_rect.height() / scale
            # Total document height in source coordinates
            doc_height = print_doc.size().height()
            num_pages = max(1, _math.ceil(doc_height / page_h_src))

            painter = QPainter()
            if not painter.begin(printer):
                raise RuntimeError("Failed to initialise PDF painter")

            for page_idx in range(num_pages):
                if page_idx > 0:
                    printer.newPage()

                painter.save()
                painter.scale(scale, scale)
                painter.translate(0, -page_idx * page_h_src)

                # Clip to the current page area (in document coordinates)
                clip = QRectF(0, page_idx * page_h_src, source_width, page_h_src)
                print_doc.drawContents(painter, clip)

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

    # ── Slot: New Paper ────────────────────────────────────────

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
        self._statusbar.showMessage("Ready — drop an image to get started")

    # ── Slot: Settings ─────────────────────────────────────────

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
                f"Settings saved — provider: {provider_label}, model: {model}"
            )

    # ── Helpers ────────────────────────────────────────────────

    def _set_processing(self, active: bool, message: str = "") -> None:
        """Show/hide processing indicators."""
        self._progress.setVisible(active)
        self._status_label.setText(message)
        self._status_label.setVisible(active)
        self._drop_zone.setEnabled(not active)
        if active:
            self._statusbar.showMessage(message)
