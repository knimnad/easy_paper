"""
Sidebar widget showing the list of added questions.

Allows selecting a question for editing/preview, reordering, and deletion.
"""

from __future__ import annotations

import re
from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPushButton, QAbstractItemView, QSizePolicy, QStyle,
)

from models.question import Question


class QuestionListWidget(QWidget):
    """
    Sidebar list of questions added to the paper.

    Signals:
        question_selected(str): Emitted with the question ID when selected.
        delete_requested(str): Emitted with the question ID to delete.
    """

    question_selected = pyqtSignal(str)   # question.id
    delete_requested = pyqtSignal(str)    # question.id

    def __init__(self, parent=None):
        super().__init__(parent)
        self._questions: dict[str, Question] = {}  # id -> Question
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Header
        header_row = QHBoxLayout()
        title = QLabel("Questions")
        title.setObjectName("subheading")
        header_row.addWidget(title)
        header_row.addStretch()

        self._count_label = QLabel("0 questions")
        self._count_label.setObjectName("muted")
        header_row.addWidget(self._count_label)
        layout.addLayout(header_row)

        # List
        self._list = QListWidget()
        self._list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self._list.currentItemChanged.connect(self._on_selection_changed)
        layout.addWidget(self._list)

        # Buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        btn_h = 38

        self._move_up_btn = QPushButton("Up")
        self._move_up_btn.setObjectName("btnSecondary")
        self._move_up_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowUp))
        self._move_up_btn.setMinimumHeight(btn_h)
        self._move_up_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._move_up_btn.clicked.connect(self._move_up)
        btn_row.addWidget(self._move_up_btn, 1)

        self._move_down_btn = QPushButton("Down")
        self._move_down_btn.setObjectName("btnSecondary")
        self._move_down_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowDown))
        self._move_down_btn.setMinimumHeight(btn_h)
        self._move_down_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._move_down_btn.clicked.connect(self._move_down)
        btn_row.addWidget(self._move_down_btn, 1)

        self._delete_btn = QPushButton("Delete")
        self._delete_btn.setObjectName("btnDanger")
        self._delete_btn.setMinimumHeight(btn_h)
        self._delete_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._delete_btn.clicked.connect(self._on_delete)
        btn_row.addWidget(self._delete_btn, 1)

        layout.addLayout(btn_row)

    def add_question(self, question: Question) -> None:
        """Add a question to the list."""
        self._questions[question.id] = question
        num = question.number if question.number > 0 else self._list.count() + 1
        question.number = num

        item = QListWidgetItem(f"Q{num}: {self._truncate(self._sanitize_for_list(question.text), 50)}")
        item.setData(Qt.ItemDataRole.UserRole, question.id)
        self._list.addItem(item)
        self._list.setCurrentItem(item)
        self._update_count()

    def update_question(self, question: Question) -> None:
        """Update the display text for an existing question."""
        self._questions[question.id] = question
        for i in range(self._list.count()):
            item = self._list.item(i)
            if item and item.data(Qt.ItemDataRole.UserRole) == question.id:
                num = question.number if question.number > 0 else i + 1
                item.setText(f"Q{num}: {self._truncate(self._sanitize_for_list(question.text), 50)}")
                break

    def remove_question(self, question_id: str) -> None:
        """Remove a question from the list."""
        self._questions.pop(question_id, None)
        for i in range(self._list.count()):
            item = self._list.item(i)
            if item and item.data(Qt.ItemDataRole.UserRole) == question_id:
                self._list.takeItem(i)
                break
        self._renumber()
        self._update_count()

    def get_ordered_questions(self) -> list[Question]:
        """Return questions in their current list order."""
        result = []
        for i in range(self._list.count()):
            item = self._list.item(i)
            if item:
                qid = item.data(Qt.ItemDataRole.UserRole)
                q = self._questions.get(qid)
                if q:
                    q.number = i + 1
                    result.append(q)
        return result

    def count(self) -> int:
        return self._list.count()

    def clear_all(self) -> None:
        """Remove all questions."""
        self._list.clear()
        self._questions.clear()
        self._update_count()

    def _on_selection_changed(self, current: QListWidgetItem, previous) -> None:
        if current:
            qid = current.data(Qt.ItemDataRole.UserRole)
            self.question_selected.emit(qid)

    def _on_delete(self) -> None:
        current = self._list.currentItem()
        if current:
            qid = current.data(Qt.ItemDataRole.UserRole)
            self.delete_requested.emit(qid)

    def _move_up(self) -> None:
        row = self._list.currentRow()
        if row > 0:
            item = self._list.takeItem(row)
            self._list.insertItem(row - 1, item)
            self._list.setCurrentRow(row - 1)
            self._renumber()

    def _move_down(self) -> None:
        row = self._list.currentRow()
        if row < self._list.count() - 1:
            item = self._list.takeItem(row)
            self._list.insertItem(row + 1, item)
            self._list.setCurrentRow(row + 1)
            self._renumber()

    def _renumber(self) -> None:
        """Renumber all questions based on current list order."""
        for i in range(self._list.count()):
            item = self._list.item(i)
            if item:
                qid = item.data(Qt.ItemDataRole.UserRole)
                q = self._questions.get(qid)
                if q:
                    q.number = i + 1
                    item.setText(f"Q{i + 1}: {self._truncate(self._sanitize_for_list(q.text), 50)}")

    def _update_count(self) -> None:
        n = self._list.count()
        self._count_label.setText(f"{n} question{'s' if n != 1 else ''}")

    @staticmethod
    def _truncate(text: str, max_len: int) -> str:
        text = text.replace("\n", " ").strip()
        return text[:max_len] + "..." if len(text) > max_len else text

    @staticmethod
    def _sanitize_for_list(text: str) -> str:
        """Convert raw LLM question text to a clean one-line sidebar preview."""
        s = (text or "")

        # Normalize whitespace/newlines early.
        s = s.replace("\r\n", "\n").replace("\r", "\n")
        s = " ".join(part for part in s.split("\n") if part.strip())

        # Remove markdown emphasis markers.
        s = s.replace("**", "").replace("__", "")

        # Normalize escaped backslashes from JSON/LLM output.
        s = s.replace("\\\\", "\\")

        # Convert simple LaTeX math delimiters $...$ / $$...$$ to plain content.
        s = re.sub(r"\$\$(.+?)\$\$", r"\1", s)
        s = re.sub(r"\$(.+?)\$", r"\1", s)

        # Convert a few common LaTeX constructs to readable plain text.
        s = re.sub(r"\\text\{([^{}]*)\}", r"\1", s)
        s = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1/\2)", s)
        s = re.sub(r"\\sqrt\{([^{}]+)\}", r"sqrt(\1)", s)

        symbol_map = {
            r"\alpha": "alpha",
            r"\beta": "beta",
            r"\gamma": "gamma",
            r"\delta": "delta",
            r"\theta": "theta",
            r"\mu": "mu",
            r"\omega": "omega",
            r"\pi": "pi",
        }
        for k, v in symbol_map.items():
            s = s.replace(k, v)

        # Drop remaining standalone LaTeX commands and braces.
        s = re.sub(r"\\[A-Za-z]+", "", s)
        s = s.replace("{", "").replace("}", "")

        # Collapse duplicated spaces and tidy punctuation spacing.
        s = re.sub(r"\s+", " ", s).strip()
        s = re.sub(r"\s+([,.;:!?])", r"\1", s)
        return s
