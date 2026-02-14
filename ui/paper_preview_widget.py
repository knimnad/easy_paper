"""
Full paper preview widget with formatting toolbar and export buttons.

Shows ALL questions together, styled like a real exam paper.
Provides a formatting toolbar for font, size, and title,
plus export buttons for DOCX and PDF.
Option columns are per-question (set in the Preview tab toolbar).
"""

from __future__ import annotations

import html as html_mod
import logging
import math
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal, QSizeF
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextBrowser,
    QComboBox, QSpinBox, QLineEdit, QPushButton, QFrame,
)

from models.question import Question, OptionType, FigureLayout
from ui.preview_widget import format_latex_in_text, format_question_text, set_math_font

logger = logging.getLogger(__name__)


class PaperPreviewWidget(QWidget):
    """
    Full paper preview showing all questions with a formatting toolbar.

    Signals:
        export_docx_requested(): emitted when the user clicks Export DOCX
        export_pdf_requested(): emitted when the user clicks Export PDF
    """

    export_docx_requested = pyqtSignal()
    export_pdf_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._questions: list[Question] = []
        self._setup_ui()

    # ── UI Setup ──────────────────────────────────────────────

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        # ── Formatting Toolbar ────────────────────────────────
        toolbar = QFrame()
        toolbar.setObjectName("card")
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(12, 8, 12, 8)
        toolbar_layout.setSpacing(10)

        # Paper title
        toolbar_layout.addWidget(QLabel("Title:"))
        self._title_edit = QLineEdit("Examination Paper")
        self._title_edit.setMinimumWidth(200)
        self._title_edit.textChanged.connect(self._on_settings_changed)
        toolbar_layout.addWidget(self._title_edit)

        toolbar_layout.addWidget(self._make_separator())

        # Font
        toolbar_layout.addWidget(QLabel("Font:"))
        self._font_combo = QComboBox()
        self._font_combo.addItems([
            "Times New Roman", "Arial", "Calibri", "Cambria", "Georgia",
        ])
        self._font_combo.setEditable(True)
        self._font_combo.setMinimumWidth(140)
        self._font_combo.currentTextChanged.connect(self._on_settings_changed)
        toolbar_layout.addWidget(self._font_combo)

        # Font size
        toolbar_layout.addWidget(QLabel("Size:"))
        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(8, 24)
        self._font_size_spin.setValue(11)
        self._font_size_spin.setSuffix(" pt")
        self._font_size_spin.valueChanged.connect(self._on_settings_changed)
        toolbar_layout.addWidget(self._font_size_spin)

        toolbar_layout.addStretch()
        layout.addWidget(toolbar)

        # ── Paper Browser ─────────────────────────────────────
        self._browser = QTextBrowser()
        self._browser.setReadOnly(True)
        self._browser.setOpenExternalLinks(False)
        self._browser.setFont(QFont("Times New Roman", 11))
        self._browser.setStyleSheet(
            "QTextBrowser { background-color: #ffffff; border: 1px solid #e2e8f0; "
            "border-radius: 8px; padding: 0px; }"
        )
        layout.addWidget(self._browser, stretch=1)

        # ── Export Buttons ────────────────────────────────────
        export_bar = QHBoxLayout()
        export_bar.setSpacing(10)
        export_bar.addStretch()

        self._export_docx_btn = QPushButton("Export DOCX")
        self._export_docx_btn.setObjectName("btnSuccess")
        self._export_docx_btn.setFixedWidth(130)
        self._export_docx_btn.clicked.connect(self.export_docx_requested.emit)
        export_bar.addWidget(self._export_docx_btn)

        self._export_pdf_btn = QPushButton("Export PDF")
        self._export_pdf_btn.setFixedWidth(130)
        self._export_pdf_btn.clicked.connect(self.export_pdf_requested.emit)
        export_bar.addWidget(self._export_pdf_btn)

        layout.addLayout(export_bar)

    @staticmethod
    def _make_separator() -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setFrameShadow(QFrame.Shadow.Sunken)
        sep.setFixedWidth(2)
        return sep

    # ── Public API ────────────────────────────────────────────

    def set_questions(self, questions: list[Question]) -> None:
        """Set the full list of questions and refresh the preview."""
        self._questions = list(questions)
        self._refresh()

    def set_title(self, title: str) -> None:
        self._title_edit.setText(title)

    def set_font(self, font_name: str) -> None:
        self._font_combo.setCurrentText(font_name)

    def set_font_size(self, size: int) -> None:
        self._font_size_spin.setValue(size)

    def get_title(self) -> str:
        return self._title_edit.text().strip() or "Examination Paper"

    def get_font_name(self) -> str:
        return self._font_combo.currentText()

    def get_font_size(self) -> int:
        return self._font_size_spin.value()

    def get_browser(self) -> QTextBrowser:
        """Return the QTextBrowser for PDF printing."""
        return self._browser

    # ── Slots ─────────────────────────────────────────────────

    def _on_settings_changed(self) -> None:
        self._refresh()

    # ── HTML Generation ───────────────────────────────────────

    def _refresh(self) -> None:
        if not self._questions:
            self._browser.setHtml(
                '<div style="padding: 40px; text-align: center; color: #64748b; '
                'font-family: sans-serif; font-size: 14px;">'
                'No questions added yet.<br>Add questions using the Edit tab, '
                'then switch here to preview the full paper.</div>'
            )
            return

        font = self.get_font_name()
        size = self.get_font_size()
        title = self.get_title()
        # Keep fraction images in sync with current font
        set_math_font(font, size)

        html_parts = []
        html_parts.append(
            f'<div style="font-family: \'{font}\', \'Cambria Math\', serif; '
            f'font-size: {size}pt; padding: 30px 36px; line-height: 1.6; color: #000;">'
        )

        # Title
        html_parts.append(
            f'<h1 style="text-align: center; font-size: {size + 4}pt; '
            f'margin-bottom: 4px; font-family: \'{font}\', serif;">{html_mod.escape(title)}</h1>'
        )
        html_parts.append(
            '<hr style="border: none; border-top: 1.5px solid #333; margin: 8px 0 20px 0;" />'
        )

        for q in self._questions:
            html_parts.append(self._build_question_html(q, font, size))

        html_parts.append('</div>')
        self._browser.setHtml('\n'.join(html_parts))

        # Set A4 page size on the document so the browser shows
        # visual page breaks when content exceeds one page.
        # A4 = 210 × 297 mm.  We use the browser width as the
        # effective page width and compute page height proportionally.
        doc = self._browser.document()
        browser_w = self._browser.viewport().width()
        if browser_w > 0:
            # A4 aspect ratio: 297/210 ≈ 1.414
            page_h = browser_w * 1.414
            doc.setPageSize(QSizeF(browser_w, page_h))

    def _build_question_html(self, q: Question, font: str, size: int) -> str:
        parts = []

        num = q.number if q.number > 0 else "?"
        q_text = format_question_text(q.text)
        fig_w = q.figure_width
        layout = q.figure_layout

        # Collect figure HTML snippets
        fig_html_list = []
        for fig in q.figures:
            if fig.image_path and fig.image_path.exists():
                file_url = "file:///" + str(fig.image_path).replace("\\", "/")
                fig_piece = f'<img src="{file_url}" width="{fig_w}" />'
                if fig.caption:
                    cap = html_mod.escape(fig.caption)
                    fig_piece += (
                        f'<br/><span style="font-style: italic; '
                        f'font-size: {max(size - 2, 8)}pt; color: #555;">'
                        f'{cap}</span>'
                    )
                fig_html_list.append(fig_piece)

        has_figs = len(fig_html_list) > 0

        if layout == FigureLayout.SIDE and has_figs:
            # ── Side layout: text + options on left, figure(s) on right ─
            # Options go INSIDE the left cell so they sit directly
            # below the question text, filling the space beside the figure.
            figs_combined = "<br/>".join(fig_html_list)
            opts_html = ""
            if q.options:
                opts_html = self._render_options(
                    q.options, q.option_columns, font, size,
                    q.option_image_height,
                )
            parts.append(
                f'<table width="100%" cellpadding="0" cellspacing="0"'
                f' style="margin-bottom: 2px; margin-top: 14px;">'
                f'<tr>'
                f'<td width="1%" style="vertical-align: top; white-space: nowrap; '
                f'font-size: {size}pt; padding-right: 6px; '
                f'font-family: \'{font}\', serif;">'
                f'<b>{num}.</b></td>'
                # Question text + options stacked on the left
                f'<td style="font-size: {size}pt; text-align: justify; '
                f'vertical-align: top; padding-right: 10px; '
                f'font-family: \'{font}\', serif;">'
                f'{q_text}'
                f'{opts_html}'
                f'</td>'
                f'<td width="{fig_w + 20}px" style="vertical-align: top; '
                f'text-align: center;">'
                f'{figs_combined}</td>'
                f'</tr></table>'
            )
        else:
            # ── Center layout (default): text above, figure below ─
            parts.append(
                f'<table width="100%" cellpadding="0" cellspacing="0"'
                f' style="margin-bottom: 2px; margin-top: 14px;">'
                f'<tr>'
                f'<td width="1%" style="vertical-align: top; white-space: nowrap; '
                f'font-size: {size}pt; padding-right: 6px; '
                f'font-family: \'{font}\', serif;">'
                f'<b>{num}.</b></td>'
                f'<td width="99%" style="font-size: {size}pt; text-align: justify; '
                f'font-family: \'{font}\', serif;">'
                f'{q_text}</td>'
                f'</tr></table>'
            )
            for fh in fig_html_list:
                parts.append(
                    f'<p style="text-align: center; margin: 10px 0;">{fh}</p>'
                )

            # Options (center layout — outside the question table)
            if q.options:
                parts.append(self._render_options(q.options, q.option_columns, font, size, q.option_image_height))

        return '\n'.join(parts)

    def _render_options(
        self, options: list, cols: int, font: str, size: int, opt_img_h: int = 55,
    ) -> str:
        n = len(options)
        cols = min(cols, n)
        rows = math.ceil(n / cols)
        width_pct = max(15, 100 // cols)
        opt_size = max(size - 1, 8)

        parts = [
            '<table width="100%" cellpadding="0" cellspacing="0"'
            ' style="margin-top: 2px; margin-left: 16px;">'
        ]

        for row_i in range(rows):
            parts.append('<tr>')
            for col_i in range(cols):
                opt_idx = row_i * cols + col_i
                if opt_idx < n:
                    content = self._render_option_content(options[opt_idx], opt_img_h)
                    parts.append(
                        f'<td width="{width_pct}%" style="padding: 4px 12px 4px 0; '
                        f'font-size: {opt_size}pt; vertical-align: top; '
                        f'font-family: \'{font}\', serif;">'
                        f'<b>({opt_idx + 1})</b>&nbsp;&nbsp;{content}</td>'
                    )
                else:
                    parts.append(f'<td width="{width_pct}%"></td>')
            parts.append('</tr>')

        parts.append('</table>')
        return '\n'.join(parts)

    @staticmethod
    def _render_option_content(opt, img_height: int = 55) -> str:
        if opt.option_type == OptionType.IMAGE and opt.image_path and opt.image_path.exists():
            file_url = "file:///" + str(opt.image_path).replace("\\", "/")
            return (
                f'<img src="{file_url}" height="{img_height}" '
                f'style="vertical-align: middle;" />'
            )
        else:
            return format_latex_in_text(html_mod.escape(opt.text))
