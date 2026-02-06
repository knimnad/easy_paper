"""
Sidebar widget showing the list of added questions.

Allows selecting a question for editing/preview, reordering, and deletion.
"""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPushButton, QAbstractItemView,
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
        btn_row.setSpacing(6)

        self._move_up_btn = QPushButton("\u25B2 Up")
        self._move_up_btn.setObjectName("btnSecondary")
        self._move_up_btn.setFixedWidth(70)
        self._move_up_btn.clicked.connect(self._move_up)
        btn_row.addWidget(self._move_up_btn)

        self._move_down_btn = QPushButton("\u25BC Down")
        self._move_down_btn.setObjectName("btnSecondary")
        self._move_down_btn.setFixedWidth(70)
        self._move_down_btn.clicked.connect(self._move_down)
        btn_row.addWidget(self._move_down_btn)

        btn_row.addStretch()

        self._delete_btn = QPushButton("Delete")
        self._delete_btn.setObjectName("btnDanger")
        self._delete_btn.setFixedWidth(80)
        self._delete_btn.clicked.connect(self._on_delete)
        btn_row.addWidget(self._delete_btn)

        layout.addLayout(btn_row)

    # ── Public API ─────────────────────────────────────────────

    def add_question(self, question: Question) -> None:
        """Add a question to the list."""
        self._questions[question.id] = question
        num = question.number if question.number > 0 else self._list.count() + 1
        question.number = num

        item = QListWidgetItem(f"Q{num}: {self._truncate(question.text, 50)}")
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
                item.setText(f"Q{num}: {self._truncate(question.text, 50)}")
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

    # ── Internals ──────────────────────────────────────────────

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
                    item.setText(f"Q{i + 1}: {self._truncate(q.text, 50)}")

    def _update_count(self) -> None:
        n = self._list.count()
        self._count_label.setText(f"{n} question{'s' if n != 1 else ''}")

    @staticmethod
    def _truncate(text: str, max_len: int) -> str:
        text = text.replace("\n", " ").strip()
        return text[:max_len] + "..." if len(text) > max_len else text
