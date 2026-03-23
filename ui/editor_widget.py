"""
Rich text editor widget for manually editing question content.

Provides a structured form with fields for question text and each option,
allowing teachers to correct OCR errors, fix LaTeX, or change option text
before exporting to DOCX. Supports drag-and-drop reordering of options
and figures. Ctrl+V pastes images from clipboard into figures or options.
"""

from __future__ import annotations

import logging
import shutil
import uuid
from pathlib import Path
from typing import Optional

from PIL import Image

logger = logging.getLogger(__name__)

from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtGui import QFont, QPixmap, QKeyEvent, QKeySequence
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit,
    QLineEdit, QScrollArea, QFrame, QPushButton,
    QComboBox, QListWidget, QListWidgetItem, QAbstractItemView,
    QFileDialog,
)

from config import TEMP_DIR
from models.question import Question, OptionItem, OptionType, Figure
from services.image_service import ImageService
from ui.clipboard_utils import save_clipboard_image


LABEL_LETTERS = ["A", "B", "C", "D", "E"]


def _prepare_manual_image(src_path: Path, prefix: str) -> Optional[Path]:
    """Apply the same scan-cleaning pipeline for manually added images."""
    try:
        if not src_path.exists():
            return None

        TEMP_DIR.mkdir(parents=True, exist_ok=True)
        out_path = TEMP_DIR / f"{prefix}_{uuid.uuid4().hex[:8]}.png"

        with Image.open(src_path) as src:
            cleaned = ImageService._preserve_scan_quality(src)
            cleaned = ImageService._clean_scan_background(cleaned)
            cleaned = ImageService._trim_edge_noise(cleaned)
            cleaned.save(out_path, "PNG")

        return out_path
    except Exception as exc:
        logger.warning("Manual image cleaning failed for %s: %s", src_path, exc)
        return None


class _PasteAwareLineEdit(QLineEdit):
    """QLineEdit that detects Ctrl+V when clipboard has an image.

    Instead of pasting text, it emits ``image_paste_requested`` so the
    parent OptionEditor can switch to Image mode and paste the image.
    When clipboard has text (no image), normal paste proceeds.
    """

    image_paste_requested = pyqtSignal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.matches(QKeySequence.StandardKey.Paste):
            from ui.clipboard_utils import clipboard_has_image
            if clipboard_has_image():
                self.image_paste_requested.emit()
                event.accept()
                return
        super().keyPressEvent(event)


class OptionEditor(QFrame):
    """Editor for a single option (text input or image display).

    Ctrl+V pastes an image from clipboard anywhere in the option row —
    in the text field, on the image area, or on the frame itself.
    Auto-switches to Image mode when an image is pasted.
    """

    changed = pyqtSignal()
    delete_requested = pyqtSignal()
    row_geometry_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._option_type = OptionType.TEXT
        self._image_path: Optional[Path] = None
        self.setObjectName("optionRow")
        self.setMinimumHeight(42)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(10)

        # Type selector
        self._type_combo = QComboBox()
        self._type_combo.addItems(["Text", "Image"])
        self._type_combo.setFixedWidth(86)
        self._type_combo.setMinimumHeight(30)
        self._type_combo.currentIndexChanged.connect(self._on_type_changed)
        layout.addWidget(self._type_combo)

        # Text input — uses custom subclass that intercepts Ctrl+V with image
        self._text_edit = _PasteAwareLineEdit()
        self._text_edit.setPlaceholderText("Option text (LaTeX ok: $...$). Ctrl+V to paste image.")
        self._text_edit.setMinimumHeight(30)
        self._text_edit.textChanged.connect(lambda: self.changed.emit())
        self._text_edit.image_paste_requested.connect(self._do_image_paste)
        layout.addWidget(self._text_edit, stretch=1)

        # Image preview and browse (hidden by default)
        self._image_label = QLabel("[No image — click here, then Ctrl+V]")
        self._image_label.setFixedHeight(50)
        self._image_label.setVisible(False)
        layout.addWidget(self._image_label)

        self._image_browse_btn = QPushButton("Browse...")
        self._image_browse_btn.setObjectName("btnSecondary")
        self._image_browse_btn.setVisible(False)
        self._image_browse_btn.clicked.connect(self._on_browse_image)
        layout.addWidget(self._image_browse_btn)

        # Delete button
        self._del_btn = QPushButton("Delete")
        self._del_btn.setObjectName("btnDanger")
        self._del_btn.setMinimumHeight(30)
        self._del_btn.setMinimumWidth(74)
        self._del_btn.setToolTip("Remove this option")
        self._del_btn.clicked.connect(self.delete_requested.emit)
        layout.addWidget(self._del_btn)

        self._adjust_row_height()

    # ── Ctrl+V paste ───────────────────────────────────────────

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Handle Ctrl+V on the frame itself (when Image mode is active)."""
        if event.matches(QKeySequence.StandardKey.Paste):
            from ui.clipboard_utils import clipboard_has_image
            if clipboard_has_image():
                self._do_image_paste()
                event.accept()
                return
        super().keyPressEvent(event)

    def _do_image_paste(self) -> None:
        """Switch to Image mode (if needed) and paste from clipboard."""
        if self._option_type == OptionType.TEXT:
            self._type_combo.setCurrentIndex(1)  # switch to Image
        self._paste_image()

    def _paste_image(self) -> None:
        """Paste image from clipboard for this option."""
        try:
            saved = save_clipboard_image(prefix="opt")
            if saved and saved.exists():
                prepared = _prepare_manual_image(saved, prefix="opt")
                self._image_path = prepared if prepared else saved
                pix = QPixmap(str(self._image_path))
                scaled = pix.scaledToHeight(46, Qt.TransformationMode.SmoothTransformation)
                self._image_label.setPixmap(scaled)
                self.changed.emit()
        except Exception:
            pass  # never crash on paste

    # ── Type change ────────────────────────────────────────────

    def _on_type_changed(self, index: int) -> None:
        is_image = index == 1
        self._option_type = OptionType.IMAGE if is_image else OptionType.TEXT
        self._text_edit.setVisible(not is_image)
        self._image_label.setVisible(is_image)
        self._image_browse_btn.setVisible(is_image)
        self._adjust_row_height()
        self.changed.emit()

    def _adjust_row_height(self) -> None:
        if self._option_type == OptionType.IMAGE:
            self.setMinimumHeight(68)
        else:
            self.setMinimumHeight(42)
        self.updateGeometry()
        self.row_geometry_changed.emit()

    def _on_browse_image(self) -> None:
        """Open file dialog to set option image."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Option Image", "",
            "Images (*.png *.jpg *.jpeg *.bmp *.tiff *.tif *.webp);;All Files (*)"
        )
        if path:
            src = Path(path)
            if src.exists():
                prepared = _prepare_manual_image(src, prefix="opt")
                if prepared is not None:
                    self._image_path = prepared
                else:
                    TEMP_DIR.mkdir(parents=True, exist_ok=True)
                    dest = TEMP_DIR / f"opt_{uuid.uuid4().hex[:8]}.png"
                    shutil.copy2(src, dest)
                    self._image_path = dest
                pix = QPixmap(str(self._image_path))
                scaled = pix.scaledToHeight(46, Qt.TransformationMode.SmoothTransformation)
                self._image_label.setPixmap(scaled)
            self.changed.emit()

    def load_option(self, opt: OptionItem) -> None:
        """Populate from an OptionItem."""
        if opt.option_type == OptionType.IMAGE:
            self._type_combo.setCurrentIndex(1)
            self._image_path = opt.image_path
            if opt.image_path and opt.image_path.exists():
                pix = QPixmap(str(opt.image_path))
                scaled = pix.scaledToHeight(46, Qt.TransformationMode.SmoothTransformation)
                self._image_label.setPixmap(scaled)
            else:
                self._image_label.setText("[Image not found]")
        else:
            self._type_combo.setCurrentIndex(0)
            self._text_edit.setText(opt.text)

    def to_option_item(self, label: str) -> OptionItem:
        """Export current state as an OptionItem with given label."""
        return OptionItem(
            label=label,
            option_type=self._option_type,
            text=self._text_edit.text() if self._option_type == OptionType.TEXT else "",
            image_path=self._image_path if self._option_type == OptionType.IMAGE else None,
        )


class FigureItemWidget(QFrame):
    """Widget for a single figure in the figures list.

    Shows a clear thumbnail preview of the figure image with
    browse (replace), paste (Ctrl+V), and delete buttons.
    """

    delete_requested = pyqtSignal()
    changed = pyqtSignal()

    def __init__(self, fig: Figure, parent=None):
        super().__init__(parent)
        self._fig = fig
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._setup_ui()

    @property
    def figure(self) -> Figure:
        """The Figure data object this widget represents."""
        return self._fig

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)

        # Thumbnail — large enough to actually see the figure
        self._thumb = QLabel()
        self._thumb.setFixedSize(100, 80)
        self._thumb.setStyleSheet(
            "background: #f0f0f0; border: 1px solid #ccc; border-radius: 4px;"
        )
        self._thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._update_thumb()
        layout.addWidget(self._thumb)

        # Right side: caption + action buttons
        right = QVBoxLayout()
        right.setSpacing(4)

        # Caption
        caption_text = self._fig.caption or "Figure"
        if len(caption_text) > 50:
            caption_text = caption_text[:47] + "..."
        self._caption = QLabel(caption_text)
        self._caption.setWordWrap(True)
        right.addWidget(self._caption)

        # Action buttons row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(4)

        self._browse_btn = QPushButton("Browse")
        self._browse_btn.setFixedHeight(22)
        self._browse_btn.setObjectName("btnSecondary")
        self._browse_btn.setToolTip("Replace this figure with a new image")
        self._browse_btn.clicked.connect(self._on_browse)
        btn_row.addWidget(self._browse_btn)

        self._paste_btn = QPushButton("Paste")
        self._paste_btn.setFixedHeight(22)
        self._paste_btn.setObjectName("btnSecondary")
        self._paste_btn.setToolTip("Replace with clipboard image (Ctrl+V)")
        self._paste_btn.clicked.connect(self._on_paste)
        btn_row.addWidget(self._paste_btn)

        self._del_btn = QPushButton("\u2715 Delete")
        self._del_btn.setFixedHeight(22)
        self._del_btn.setObjectName("btnDanger")
        self._del_btn.setToolTip("Remove this figure")
        self._del_btn.clicked.connect(self.delete_requested.emit)
        btn_row.addWidget(self._del_btn)

        btn_row.addStretch()
        right.addLayout(btn_row)

        layout.addLayout(right, stretch=1)

    # ── Keyboard paste ────────────────────────────────────────

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.matches(QKeySequence.StandardKey.Paste):
            self._on_paste()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_paste(self) -> None:
        """Replace this figure's image from clipboard."""
        try:
            saved = save_clipboard_image(prefix="fig")
            if saved and saved.exists():
                prepared = _prepare_manual_image(saved, prefix="fig")
                self._fig.image_path = prepared if prepared else saved
                self._update_thumb()
                self.changed.emit()
        except Exception:
            pass

    def _on_browse(self) -> None:
        """Replace this figure's image via file browser."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Replace Figure Image", "",
            "Images (*.png *.jpg *.jpeg *.bmp *.tiff *.tif *.webp);;All Files (*)"
        )
        if path:
            src = Path(path)
            if src.exists():
                prepared = _prepare_manual_image(src, prefix="fig_replace")
                if prepared is not None:
                    self._fig.image_path = prepared
                else:
                    TEMP_DIR.mkdir(parents=True, exist_ok=True)
                    dest = TEMP_DIR / f"fig_replace_{uuid.uuid4().hex[:8]}.png"
                    shutil.copy2(src, dest)
                    self._fig.image_path = dest
                self._update_thumb()
                self.changed.emit()

    def _update_thumb(self) -> None:
        if self._fig.image_path and self._fig.image_path.exists():
            pix = QPixmap(str(self._fig.image_path))
            scaled = pix.scaled(
                96, 76, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            self._thumb.setPixmap(scaled)
        else:
            self._thumb.setText("[No image]")


class FigureListWidget(QFrame):
    """Container widget that displays figure items in a vertical layout.

    Uses a simple QVBoxLayout instead of QListWidget to avoid the
    unreliable setItemWidget() behaviour in PyQt6. Click anywhere in
    this widget (even on the empty placeholder area) to focus it,
    then press Ctrl+V to paste a figure image from the clipboard.
    """

    paste_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMinimumHeight(80)
        self.setMaximumHeight(400)
        self.setStyleSheet(
            "FigureListWidget { border: 1px solid #ccc; border-radius: 4px; }"
            "FigureListWidget:focus { border: 2px solid #4A90D9; "
            "background-color: #f0f7ff; }"
        )

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(6, 6, 6, 6)
        self._layout.setSpacing(6)

        # Placeholder label shown when there are no figures
        self._placeholder = QLabel("Click here, then Ctrl+V to paste a figure image")
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder.setStyleSheet("color: #999; padding: 16px 0;")
        self._layout.addWidget(self._placeholder)

        self._layout.addStretch()

    # ── Public helpers ─────────────────────────────────────────

    def add_figure_widget(self, widget: FigureItemWidget) -> None:
        """Insert a figure widget before the trailing stretch."""
        idx = self._layout.count() - 1           # before stretch
        self._layout.insertWidget(idx, widget)
        self._refresh_placeholder()

    def clear_figures(self) -> None:
        """Remove every FigureItemWidget (keeps placeholder + stretch)."""
        to_remove: list[QWidget] = []
        for i in range(self._layout.count()):
            item = self._layout.itemAt(i)
            w = item.widget() if item else None
            if isinstance(w, FigureItemWidget):
                to_remove.append(w)
        for w in to_remove:
            self._layout.removeWidget(w)
            w.setParent(None)
            w.deleteLater()
        self._refresh_placeholder()

    def figure_widgets(self) -> list[FigureItemWidget]:
        """Return all FigureItemWidget children in layout order."""
        result: list[FigureItemWidget] = []
        for i in range(self._layout.count()):
            item = self._layout.itemAt(i)
            w = item.widget() if item else None
            if isinstance(w, FigureItemWidget):
                result.append(w)
        return result

    # ── Internal ───────────────────────────────────────────────

    def _refresh_placeholder(self) -> None:
        has_figures = len(self.figure_widgets()) > 0
        self._placeholder.setVisible(not has_figures)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.matches(QKeySequence.StandardKey.Paste):
            self.paste_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        """Grab focus when clicked — even on empty area."""
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)


class EditorWidget(QWidget):
    """
    Full question editor with question text, options (drag-drop reorderable),
    and figures (add/remove/reorder). Ctrl+V pastes images contextually.

    Signals:
        question_updated(Question): Emitted when any field changes.
    """

    question_updated = pyqtSignal(object)  # Question

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_question: Optional[Question] = None
        self._option_list: Optional[QListWidget] = None
        self._figure_list: Optional[FigureListWidget] = None
        self._loading = False
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        header = QLabel("Edit Question")
        header.setObjectName("subheading")
        layout.addWidget(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(scroll)

        container = QWidget()
        form = QVBoxLayout(container)
        form.setSpacing(10)
        scroll.setWidget(container)

        # Question number
        num_row = QHBoxLayout()
        num_row.addWidget(QLabel("Q#:"))
        self._num_edit = QLineEdit()
        self._num_edit.setFixedWidth(60)
        self._num_edit.setPlaceholderText("1")
        self._num_edit.textChanged.connect(self._on_field_changed)
        num_row.addWidget(self._num_edit)
        num_row.addStretch()
        form.addLayout(num_row)

        # Question text
        form.addWidget(QLabel("Question Text:"))
        self._text_edit = QTextEdit()
        self._text_edit.setPlaceholderText(
            "Enter question text here. Use $...$ for LaTeX math."
        )
        self._text_edit.setMaximumHeight(120)
        self._text_edit.setFont(QFont("Segoe UI", 11))
        self._text_edit.textChanged.connect(self._on_field_changed)
        form.addWidget(self._text_edit)

        # Figures section
        fig_label = QLabel("Figures (click below, then Ctrl+V to paste):")
        form.addWidget(fig_label)
        fig_row = QHBoxLayout()
        self._add_fig_btn = QPushButton("+ Browse Figure")
        self._add_fig_btn.setObjectName("btnSecondary")
        self._add_fig_btn.setToolTip("Browse for a figure image file")
        self._add_fig_btn.clicked.connect(self._on_add_figure)
        fig_row.addWidget(self._add_fig_btn)
        fig_row.addStretch()
        form.addLayout(fig_row)

        self._figure_list = FigureListWidget()
        self._figure_list.paste_requested.connect(self._on_paste_figure)
        form.addWidget(self._figure_list)

        # Options section
        opt_header = QHBoxLayout()
        opt_header.addWidget(QLabel("Options (Ctrl+V to paste image, drag to reorder):"))
        opt_header.addStretch()
        self._add_opt_btn = QPushButton("+ Add Option")
        self._add_opt_btn.setObjectName("btnSecondary")
        self._add_opt_btn.clicked.connect(self._on_add_option)
        opt_header.addWidget(self._add_opt_btn)
        form.addLayout(opt_header)

        self._option_list = QListWidget()
        self._option_list.setObjectName("optionEditorList")
        self._option_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self._option_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self._option_list.setMinimumHeight(220)
        self._option_list.setSpacing(4)
        form.addWidget(self._option_list)

        form.addStretch()

    # ── Paste figure via Ctrl+V on figure list ─────────────────

    def _on_paste_figure(self) -> None:
        """Paste a figure image from clipboard (triggered by Ctrl+V on figure list)."""
        try:
            if self._current_question is None:
                return
            saved = save_clipboard_image(prefix="fig")
            if saved and saved.exists():
                prepared = _prepare_manual_image(saved, prefix="fig")
                fig = Figure(bbox=None, image_path=prepared if prepared else saved, caption="")
                self._current_question.figures.append(fig)
                self._sync_figure_list()
                self._on_field_changed()
        except Exception:
            pass  # never crash on paste

    # ── Add option / figure ────────────────────────────────────

    def _on_add_option(self) -> None:
        """Add a new blank option to the list."""
        if self._current_question is None:
            return
        item = QListWidgetItem()
        editor = OptionEditor()
        editor.changed.connect(self._on_field_changed)
        editor.row_geometry_changed.connect(lambda e=editor: self._refresh_option_item_size(e))
        editor.delete_requested.connect(lambda e=editor: self._on_option_delete(e))
        self._option_list.addItem(item)
        self._option_list.setItemWidget(item, editor)
        self._refresh_option_item_size(editor)
        self._on_field_changed()

    def _refresh_option_item_size(self, editor: OptionEditor) -> None:
        if not self._option_list:
            return
        for i in range(self._option_list.count()):
            item = self._option_list.item(i)
            if item and self._option_list.itemWidget(item) is editor:
                hint = editor.sizeHint().expandedTo(editor.minimumSizeHint())
                hint.setHeight(max(hint.height(), editor.minimumHeight()))
                item.setSizeHint(hint)
                return

    def _on_option_delete(self, editor: OptionEditor) -> None:
        """Remove an option when its delete button (✕) is clicked."""
        if not self._option_list:
            return
        for i in range(self._option_list.count()):
            item = self._option_list.item(i)
            if self._option_list.itemWidget(item) is editor:
                self._option_list.takeItem(i)
                self._on_field_changed()
                return

    def _on_add_figure(self) -> None:
        """Open file dialog to add a figure image."""
        if self._current_question is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Add Figure Image", "",
            "Images (*.png *.jpg *.jpeg *.bmp *.tiff *.tif *.webp);;All Files (*)"
        )
        if not path:
            return
        src = Path(path)
        if not src.exists():
            return

        prepared = _prepare_manual_image(src, prefix=f"{self._current_question.id}_fig_manual")
        if prepared is None:
            TEMP_DIR.mkdir(parents=True, exist_ok=True)
            prepared = TEMP_DIR / f"{self._current_question.id}_fig_manual_{len(self._current_question.figures)}.png"
            shutil.copy2(src, prepared)

        fig = Figure(bbox=None, image_path=prepared, caption="")
        self._current_question.figures.append(fig)
        self._sync_figure_list()
        self._on_field_changed()

    def _sync_figure_list(self) -> None:
        """Repopulate figure list from current question."""
        if not self._figure_list or not self._current_question:
            return
        self._figure_list.clear_figures()
        n = len(self._current_question.figures)
        logger.info("_sync_figure_list: %d figure(s) in question", n)
        for fig in self._current_question.figures:
            logger.info("  figure: path=%s exists=%s caption=%r",
                        fig.image_path,
                        fig.image_path.exists() if fig.image_path else False,
                        fig.caption)
            widget = FigureItemWidget(fig)
            widget.delete_requested.connect(lambda w=widget: self._on_figure_delete(w))
            widget.changed.connect(self._on_field_changed)
            self._figure_list.add_figure_widget(widget)

    def _on_figure_delete(self, widget: FigureItemWidget) -> None:
        """Remove figure when delete button is clicked."""
        if not self._current_question or not self._figure_list:
            return
        fig_to_remove = widget.figure
        self._current_question.figures = [
            f for f in self._current_question.figures if f is not fig_to_remove
        ]
        self._sync_figure_list()
        self._on_field_changed()

    # ── Public API ─────────────────────────────────────────────

    def load_question(self, question: Question) -> None:
        """Populate the editor with a Question's data."""
        self._loading = True
        try:
            self._current_question = question

            self._num_edit.setText(str(question.number) if question.number > 0 else "")
            self._text_edit.setPlainText(question.text)

            # Load figures
            self._sync_figure_list()

            # Load options
            self._option_list.clear()
            for opt in question.options:
                item = QListWidgetItem()
                editor = OptionEditor()
                editor.load_option(opt)
                editor.changed.connect(self._on_field_changed)
                editor.row_geometry_changed.connect(lambda e=editor: self._refresh_option_item_size(e))
                editor.delete_requested.connect(lambda e=editor: self._on_option_delete(e))
                self._option_list.addItem(item)
                self._option_list.setItemWidget(item, editor)
                self._refresh_option_item_size(editor)
        finally:
            self._loading = False

    def get_question(self) -> Optional[Question]:
        """Build and return a Question from the current editor state."""
        if self._current_question is None:
            return None

        q = self._current_question
        num_text = self._num_edit.text().strip()
        q.number = int(num_text) if num_text.isdigit() else 0
        q.text = self._text_edit.toPlainText().strip()

        # Rebuild options from list order
        new_options = []
        for i in range(self._option_list.count()):
            item = self._option_list.item(i)
            widget = self._option_list.itemWidget(item)
            if isinstance(widget, OptionEditor):
                label = LABEL_LETTERS[i] if i < len(LABEL_LETTERS) else str(i + 1)
                new_options.append(widget.to_option_item(label))
        q.options = new_options

        # Rebuild figures from widget order (only if the list has widgets;
        # if the figure area is empty but the question had figures,
        # preserve the originals to avoid accidental data loss).
        fig_widgets = self._figure_list.figure_widgets()
        if fig_widgets:
            q.figures = [w.figure for w in fig_widgets]
        elif not q.figures:
            q.figures = []

        return q

    def clear(self) -> None:
        """Reset editor to blank state."""
        self._current_question = None
        self._num_edit.clear()
        self._text_edit.clear()
        self._option_list.clear()
        self._figure_list.clear_figures()

    def _on_field_changed(self) -> None:
        if self._loading:
            return
        q = self.get_question()
        if q:
            self.question_updated.emit(q)
