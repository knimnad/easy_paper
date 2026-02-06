"""
Rich text editor widget for manually editing question content.

Provides a structured form with fields for question text and each option,
allowing teachers to correct OCR errors, fix LaTeX, or change option text
before exporting to DOCX.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtGui import QFont, QPixmap
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit,
    QLineEdit, QGroupBox, QScrollArea, QFrame, QPushButton,
    QSizePolicy, QComboBox,
)

from models.question import Question, OptionItem, OptionType


class OptionEditor(QFrame):
    """Editor for a single option (text input or image display)."""

    changed = pyqtSignal()

    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        self._label = label
        self._option_type = OptionType.TEXT
        self._image_path: Optional[Path] = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(8)

        # Label
        lbl = QLabel(f"<b>{self._label}.</b>")
        lbl.setFixedWidth(28)
        layout.addWidget(lbl)

        # Type selector
        self._type_combo = QComboBox()
        self._type_combo.addItems(["Text", "Image"])
        self._type_combo.setFixedWidth(70)
        self._type_combo.currentIndexChanged.connect(self._on_type_changed)
        layout.addWidget(self._type_combo)

        # Text input
        self._text_edit = QLineEdit()
        self._text_edit.setPlaceholderText(f"Option {self._label} text (LaTeX ok: $...$)")
        self._text_edit.textChanged.connect(lambda: self.changed.emit())
        layout.addWidget(self._text_edit, stretch=1)

        # Image preview (hidden by default)
        self._image_label = QLabel("[No image]")
        self._image_label.setFixedHeight(40)
        self._image_label.setVisible(False)
        layout.addWidget(self._image_label)

    def _on_type_changed(self, index: int) -> None:
        is_image = index == 1
        self._option_type = OptionType.IMAGE if is_image else OptionType.TEXT
        self._text_edit.setVisible(not is_image)
        self._image_label.setVisible(is_image)
        self.changed.emit()

    def load_option(self, opt: OptionItem) -> None:
        """Populate from an OptionItem."""
        if opt.option_type == OptionType.IMAGE:
            self._type_combo.setCurrentIndex(1)
            self._image_path = opt.image_path
            if opt.image_path and opt.image_path.exists():
                pix = QPixmap(str(opt.image_path))
                scaled = pix.scaledToHeight(
                    36, Qt.TransformationMode.SmoothTransformation
                )
                self._image_label.setPixmap(scaled)
            else:
                self._image_label.setText("[Image not found]")
        else:
            self._type_combo.setCurrentIndex(0)
            self._text_edit.setText(opt.text)

    def to_option_item(self) -> OptionItem:
        """Export current state as an OptionItem."""
        return OptionItem(
            label=self._label,
            option_type=self._option_type,
            text=self._text_edit.text() if self._option_type == OptionType.TEXT else "",
            image_path=self._image_path if self._option_type == OptionType.IMAGE else None,
        )


class EditorWidget(QWidget):
    """
    Full question editor with question text and A-E option editors.

    Signals:
        question_updated(Question): Emitted when any field changes.
    """

    question_updated = pyqtSignal(object)  # Question

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_question: Optional[Question] = None
        self._option_editors: list[OptionEditor] = []
        self._loading = False  # Guard against signal feedback loop
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        header = QLabel("Edit Question")
        header.setObjectName("subheading")
        layout.addWidget(header)

        # Scroll area for the editor fields
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(scroll)

        container = QWidget()
        self._form_layout = QVBoxLayout(container)
        self._form_layout.setSpacing(10)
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
        self._form_layout.addLayout(num_row)

        # Question text
        self._form_layout.addWidget(QLabel("Question Text:"))
        self._text_edit = QTextEdit()
        self._text_edit.setPlaceholderText(
            "Enter question text here. Use $...$ for LaTeX math."
        )
        self._text_edit.setMaximumHeight(120)
        self._text_edit.setFont(QFont("Segoe UI", 11))
        self._text_edit.textChanged.connect(self._on_field_changed)
        self._form_layout.addWidget(self._text_edit)

        # Options A-E
        self._form_layout.addWidget(QLabel("Options:"))
        for label in ["A", "B", "C", "D", "E"]:
            editor = OptionEditor(label)
            editor.changed.connect(self._on_field_changed)
            self._option_editors.append(editor)
            self._form_layout.addWidget(editor)

        self._form_layout.addStretch()

    # ── Public API ─────────────────────────────────────────────

    def load_question(self, question: Question) -> None:
        """Populate the editor with a Question's data."""
        # Block signals while loading to prevent the feedback loop where
        # setting a field triggers _on_field_changed → get_question() which
        # reads still-empty fields and overwrites the question with blanks.
        self._loading = True
        try:
            self._current_question = question

            self._num_edit.setText(str(question.number) if question.number > 0 else "")
            self._text_edit.setPlainText(question.text)

            # Load options
            for i, editor in enumerate(self._option_editors):
                if i < len(question.options):
                    editor.load_option(question.options[i])
                    editor.setVisible(True)
                else:
                    editor.setVisible(False)
        finally:
            self._loading = False

    def get_question(self) -> Optional[Question]:
        """
        Build and return a Question from the current editor state.
        Returns None if no question is loaded.
        """
        if self._current_question is None:
            return None

        q = self._current_question
        # Update fields from editor (mutates in place)
        num_text = self._num_edit.text().strip()
        q.number = int(num_text) if num_text.isdigit() else 0
        q.text = self._text_edit.toPlainText().strip()

        # Rebuild options from visible editors
        new_options = []
        for editor in self._option_editors:
            if editor.isVisible():
                new_options.append(editor.to_option_item())
        q.options = new_options

        return q

    def clear(self) -> None:
        """Reset editor to blank state."""
        self._current_question = None
        self._num_edit.clear()
        self._text_edit.clear()
        for editor in self._option_editors:
            editor.setVisible(False)

    # ── Internal ───────────────────────────────────────────────

    def _on_field_changed(self) -> None:
        """Emit updated question when any field changes."""
        if self._loading:
            return  # Don't fire during load_question — fields are still being set
        q = self.get_question()
        if q:
            self.question_updated.emit(q)
