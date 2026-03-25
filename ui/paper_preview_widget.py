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
import re
from pathlib import Path

from PIL import Image

from PyQt6.QtCore import Qt, pyqtSignal, QSizeF
from PyQt6.QtGui import QFont, QTextDocument, QPainter, QPen, QColor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextBrowser,
    QComboBox, QSpinBox, QLineEdit, QTextEdit, QPushButton, QFrame,
)

from config import A4_WIDTH_MM, A4_HEIGHT_MM, PAGE_MARGIN_MM
from models.question import Question, OptionType, FigureLayout, SideOptionPlacement
from ui.preview_widget import (
    format_latex_in_text,
    format_question_text,
    _deep_unescape_html,
    _fix_double_escaped_entities,
    _normalize_comparison_entities,
    resolve_option_layout,
    set_math_font,
    set_math_image_scale,
)

logger = logging.getLogger(__name__)

class _PageBreakTextBrowser(QTextBrowser):
    """QTextBrowser that overlays dashed lines at page boundaries."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._page_height_px: float = 0.0

    def set_page_height_px(self, page_height: float) -> None:
        self._page_height_px = max(0.0, float(page_height))
        self.viewport().update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._page_height_px <= 1.0:
            return

        scroll_y = float(self.verticalScrollBar().value())
        viewport_h = float(self.viewport().height())
        if viewport_h <= 0:
            return

        first_break = int(scroll_y // self._page_height_px) + 1
        last_break = int(math.ceil((scroll_y + viewport_h) / self._page_height_px))
        if last_break < first_break:
            return

        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        pen = QPen(QColor("#94a3b8"))
        pen.setStyle(Qt.PenStyle.DashLine)
        pen.setWidth(1)
        painter.setPen(pen)

        left = 8
        right = max(left + 1, self.viewport().width() - 8)
        for break_idx in range(first_break, last_break + 1):
            y = int(round((break_idx * self._page_height_px) - scroll_y))
            if 0 < y < self.viewport().height():
                painter.drawLine(left, y, right, y)

        painter.end()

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
        self._rendered_page_html: list[str] = []
        self._render_page_size = QSizeF()
        self._setup_ui()


    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        toolbar = QFrame()
        toolbar.setObjectName("card")
        toolbar_layout = QVBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(12, 8, 12, 8)
        toolbar_layout.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(10)
        row1.addWidget(QLabel("Title:"))
        self._title_edit = QTextEdit()
        self._title_edit.setPlainText("Paper 01\nPubudu Wijesinghe\nUnit 01")
        self._title_edit.setMinimumHeight(74)
        self._title_edit.setMaximumHeight(74)
        self._title_edit.setMinimumWidth(360)
        self._title_edit.setPlaceholderText("Paper 01\nPubudu Wijesinghe\nUnit 06")
        self._title_edit.textChanged.connect(self._on_settings_changed)
        row1.addWidget(self._title_edit, stretch=1)

        row1.addWidget(QLabel("Line 1:"))
        self._title_size_spin = QSpinBox()
        self._title_size_spin.setRange(10, 40)
        self._title_size_spin.setValue(22)
        self._title_size_spin.setSuffix(" pt")
        self._title_size_spin.valueChanged.connect(self._on_settings_changed)
        row1.addWidget(self._title_size_spin)

        row1.addWidget(QLabel("Line 2:"))
        self._title_size_line2_spin = QSpinBox()
        self._title_size_line2_spin.setRange(10, 40)
        self._title_size_line2_spin.setValue(18)
        self._title_size_line2_spin.setSuffix(" pt")
        self._title_size_line2_spin.valueChanged.connect(self._on_settings_changed)
        row1.addWidget(self._title_size_line2_spin)

        row1.addWidget(QLabel("Line 3+:"))
        self._title_size_line3_spin = QSpinBox()
        self._title_size_line3_spin.setRange(10, 40)
        self._title_size_line3_spin.setValue(18)
        self._title_size_line3_spin.setSuffix(" pt")
        self._title_size_line3_spin.valueChanged.connect(self._on_settings_changed)
        row1.addWidget(self._title_size_line3_spin)
        toolbar_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        row2.addWidget(QLabel("Body Font:"))
        self._font_combo = QComboBox()
        self._font_combo.addItems([
            "Times New Roman", "Arial", "Calibri", "Cambria", "Georgia",
        ])
        self._font_combo.setEditable(True)
        self._font_combo.setMinimumWidth(140)
        self._font_combo.currentTextChanged.connect(self._on_settings_changed)
        row2.addWidget(self._font_combo)

        row2.addWidget(QLabel("Body Size:"))
        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(8, 24)
        self._font_size_spin.setValue(11)
        self._font_size_spin.setSuffix(" pt")
        self._font_size_spin.valueChanged.connect(self._on_settings_changed)
        row2.addWidget(self._font_size_spin)

        hint = QLabel("Tip: use **bold** in title text for emphasis.")
        hint.setObjectName("muted")
        row2.addWidget(hint)

        row2.addStretch()
        toolbar_layout.addLayout(row2)
        layout.addWidget(toolbar)

        self._browser = _PageBreakTextBrowser()
        self._browser.setReadOnly(True)
        self._browser.setOpenExternalLinks(False)
        self._browser.setFont(QFont("Times New Roman", 11))
        self._browser.setStyleSheet(
            "QTextBrowser { background-color: #ffffff; border: 1px solid #e2e8f0; "
            "border-radius: 8px; padding: 0px; }"
        )
        layout.addWidget(self._browser, stretch=1)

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


    def set_questions(self, questions: list[Question]) -> None:
        """Set the full list of questions and refresh the preview."""
        self._questions = list(questions)
        self._refresh()

    def set_title(self, title: str) -> None:
        self._title_edit.setPlainText((title or "").strip() or "Examination Paper")

    def set_font(self, font_name: str) -> None:
        self._font_combo.setCurrentText(font_name)

    def set_font_size(self, size: int) -> None:
        self._font_size_spin.setValue(size)

    def get_title(self) -> str:
        first_line = self.get_title_lines()[0]
        plain = re.sub(r"\*\*(.+?)\*\*", r"\1", first_line).strip()
        return plain or "Examination Paper"

    def get_title_lines(self) -> list[str]:
        raw = self._title_edit.toPlainText().replace("\r\n", "\n")
        lines = [line.strip() for line in raw.split("\n") if line.strip()]
        return lines or ["Examination Paper"]

    def get_font_name(self) -> str:
        return self._font_combo.currentText()

    def get_font_size(self) -> int:
        return self._font_size_spin.value()

    def get_title_font_size(self) -> int:
        return self._title_size_spin.value()

    def get_title_line2_size(self) -> int:
        return self._title_size_line2_spin.value()

    def get_title_line3_size(self) -> int:
        return self._title_size_line3_spin.value()

    @staticmethod
    def _format_title_bold_markdown(text: str) -> str:
        escaped = html_mod.escape(text)
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)

    def _build_header_html(self) -> str:
        title_font = self.get_font_name()
        title_font_css = title_font.replace("'", "\\'")
        title_lines = self.get_title_lines()
        line1_size = self.get_title_font_size()
        line2_size = self.get_title_line2_size()
        line3_size = self.get_title_line3_size()

        title_parts: list[str] = []
        for idx, line in enumerate(title_lines):
            line_html = self._format_title_bold_markdown(line)
            if idx == 0:
                line_size = line1_size
                line_weight = 700
            elif idx == 1:
                line_size = line2_size
                line_weight = 600
            else:
                line_size = line3_size
                line_weight = 600

            # Keep title rows visually close without looking cramped.
            margin_bottom = 1 if idx < len(title_lines) - 1 else 0
            style = (
                "text-align: center; "
                f"font-family: '{title_font_css}', serif; "
                f"font-size: {line_size}pt; "
                f"font-weight: {line_weight}; "
                "line-height: 1.08; "
                f"margin: 0 0 {margin_bottom}px 0;"
            )
            title_parts.append(f'<div style="{style}">{line_html}</div>')

        return ''.join(title_parts) + (
            '<hr style="border: none; border-top: 1px solid #444; margin: 5px 0 10px 0;" />'
        )

    def get_browser(self) -> QTextBrowser:
        """Return the QTextBrowser for PDF printing."""
        return self._browser

    def get_rendered_pages_html(self) -> list[str]:
        return list(self._rendered_page_html)

    def get_render_page_size(self) -> QSizeF:
        return QSizeF(self._render_page_size.width(), self._render_page_size.height())


    def _on_settings_changed(self) -> None:
        self._refresh()


    def _compute_page_metrics(self) -> tuple[float, float, float]:
        """Return (page_width_px, page_height_px, margin_px) for A4 simulation."""
        # Use widget width instead of viewport width so pagination does not
        # shift when scrollbars appear/disappear between preview and export.
        browser_w = max(1, self._browser.width())
        page_w = max(620.0, float(browser_w - 24))
        page_h = page_w * (A4_HEIGHT_MM / A4_WIDTH_MM)
        margin_px = page_w * (PAGE_MARGIN_MM / A4_WIDTH_MM)
        return page_w, page_h, margin_px

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._questions:
            self._refresh()

    def _refresh(self) -> None:
        if not self._questions:
            self._rendered_page_html = []
            self._render_page_size = QSizeF()
            self._browser.set_page_height_px(0.0)
            self._browser.setHtml(
                '<div style="padding: 40px; text-align: center; color: #64748b; '
                'font-family: sans-serif; font-size: 14px;">'
                'No questions added yet.<br>Add questions using the Edit tab, '
                'then switch here to preview the full paper.</div>'
            )
            return

        font = self.get_font_name()
        size = self.get_font_size()
        set_math_font(font, size)

        page_w, page_h, margin_px = self._compute_page_metrics()
        self._browser.set_page_height_px(page_h)

        # Requested effective paper margin and inner padding in mm.
        margin_inner = float(page_w * (10.0 / A4_WIDTH_MM))
        frame_border_px = 1.0
        frame_inner_pad_px = float(page_w * (4.0 / A4_WIDTH_MM))

        frame_w = max(320.0, page_w - (2.0 * margin_inner))
        frame_h = max(420.0, page_h - (2.0 * margin_inner))
        content_w = max(200.0, frame_w - (2.0 * (frame_inner_pad_px + frame_border_px)))
        content_h = max(260.0, frame_h - (2.0 * (frame_inner_pad_px + frame_border_px)))

        self._content_width_px = int(content_w)

        header_html = self._build_header_html()
        first_page_top_gap_px = max(55.0, page_h * 0.05)
        # QTextDocument used by PDF export ignores some CSS top spacing styles
        # (e.g., padding-top/empty height div). Use repeated blank block lines
        # so preview and exported PDF keep identical top offset on page 1.
        spacer_line_html = '<div style="margin: 0; padding: 0;">&nbsp;</div>'
        spacer_line_h = max(
            1.0,
            self._measure_html_height(spacer_line_html, font, size, content_w),
        )
        spacer_lines = max(0, int(round(first_page_top_gap_px / spacer_line_h)))
        first_page_header_html = (spacer_line_html * spacer_lines) + header_html

        block_html = [self._build_question_html(q, font, size) for q in self._questions]
        header_h = self._measure_html_height(first_page_header_html, font, size, content_w) + 4.0

        # Keep a small safety pad so late image/layout settling does not cause
        # a question block to spill across page boundaries.
        safety_pad = max(8.0, float(size) * 0.75)

        # First-page candidate height includes header HTML already.
        usable_first = max(80.0, content_h - safety_pad)
        usable_other = max(80.0, content_h - safety_pad)

        pages: list[list[str]] = []
        current: list[str] = []

        for block in block_html:
            candidate_blocks = current + [block]
            on_first_page = len(pages) == 0
            page_limit = usable_first if on_first_page else usable_other

            candidate_body = ''.join(candidate_blocks)
            if on_first_page:
                candidate_body = first_page_header_html + candidate_body
            candidate_h = self._measure_html_height(candidate_body, font, size, content_w) + 4.0

            if current and candidate_h > page_limit:
                pages.append(current)
                current = [block]
            else:
                current = candidate_blocks

        if current:
            pages.append(current)

        if not pages:
            pages = [[]]
        else:
            pages = self._rebalance_pages(
                pages,
                first_page_header_html,
                font,
                size,
                content_w,
                usable_first,
                usable_other,
            )

        html_parts: list[str] = ['<div style="margin: 0; padding: 0; background: #fff; font-size: 0; line-height: 0;">']
        rendered_pages: list[str] = []
        for page_idx, page_blocks in enumerate(pages):
            page_parts: list[str] = []
            page_parts.append(
                f'<div style="width: {page_w:.1f}px; height: {page_h:.1f}px; margin: 0 auto; '
                'background: #fff; box-sizing: border-box; display: block;">'
            )
            page_parts.append(
                f'<div style="width: {frame_w:.1f}px; height: {frame_h:.1f}px; '
                f"margin: {margin_inner:.1f}px; border: 1px solid #444; box-sizing: border-box; "
                f"padding: {frame_inner_pad_px:.1f}px; overflow: hidden; "
                f"font-family: '{font}', 'Cambria Math', serif; "
                f'font-size: {size}pt; line-height: 1.28; color: #000; background: #fff;">'
            )

            if page_idx == 0:
                page_parts.append(first_page_header_html)

            for block in page_blocks:
                page_parts.append(block)

            page_parts.append('</div></div>')
            page_html = ''.join(page_parts)
            rendered_pages.append(page_html)
            html_parts.append(page_html)

        html_parts.append('</div>')
        self._rendered_page_html = rendered_pages
        self._render_page_size = QSizeF(page_w, page_h)
        self._browser.setHtml(''.join(html_parts))
        doc = self._browser.document()
        doc.setPageSize(QSizeF(page_w, page_h))

    def _measure_html_height(self, body_html: str, font: str, size: int, width_px: float) -> float:
        """Measure rendered HTML height with the same typography used in the paper preview."""
        probe = QTextDocument()
        probe.setDefaultFont(QFont(font, size))
        probe.setHtml(
            f"<div style=\"font-family: '{font}', 'Cambria Math', serif; "
            f"font-size: {size}pt; line-height: 1.28; color: #000;\">{body_html}</div>"
        )
        probe.setTextWidth(max(120.0, float(width_px)))
        return float(probe.size().height())

    
    def _rebalance_pages(
        self,
        pages: list[list[str]],
        header_html: str,
        font: str,
        size: int,
        width_px: float,
        usable_first: float,
        usable_other: float,
    ) -> list[list[str]]:
        """Move trailing blocks to next pages until each page fits its usable area."""
        normalized = [list(page) for page in pages if page]
        if not normalized:
            return [[]]

        page_idx = 0
        while page_idx < len(normalized):
            page_limit = usable_first if page_idx == 0 else usable_other
            while len(normalized[page_idx]) > 1:
                page_body = ''.join(normalized[page_idx])
                if page_idx == 0:
                    page_body = header_html + page_body
                measured_h = self._measure_html_height(page_body, font, size, width_px)
                if measured_h <= page_limit:
                    break

                overflow_block = normalized[page_idx].pop()
                if page_idx + 1 >= len(normalized):
                    normalized.append([])
                normalized[page_idx + 1].insert(0, overflow_block)
            page_idx += 1

        return [page for page in normalized if page] or [[]]
    def _build_question_html(self, q: Question, font: str, size: int) -> str:
        parts = []

        num = q.number if q.number > 0 else "?"
        q_text = format_question_text(q.text)
        fig_w = q.figure_width
        layout = q.figure_layout
        opt_eq = getattr(q, "option_equation_scale", 100)
        set_math_image_scale(1.0)

        # Collect figure HTML snippets with explicit dimensions so QTextDocument
        # reserves figure height before the options block is laid out.
        content_width_px = max(200, int(getattr(self, "_content_width_px", fig_w * 2)))
        fig_html_list = []
        max_rendered_fig_w = 0
        figure_max_px = max(140, int(content_width_px * (0.35 if layout == FigureLayout.SIDE else 0.90)))
        for fig in q.figures:
            if fig.image_path and fig.image_path.exists():
                file_url = "file:///" + str(fig.image_path).replace("\\", "/")
                render_w = max(40, min(fig_w, figure_max_px))
                render_h_attr = ""
                try:
                    with Image.open(fig.image_path) as im:
                        src_w, src_h = im.size
                    if src_w > 0 and src_h > 0:
                        scale = max(0.25, min(3.0, render_w / float(src_w)))
                        render_w = max(40, int(round(src_w * scale)))
                        render_h = max(40, int(round(src_h * scale)))
                        render_h_attr = f' height="{render_h}"'
                except Exception:
                    pass
                fig_piece = (
                    f'<img src="{file_url}" width="{render_w}"{render_h_attr} '
                    f'style="display: block; margin: 0 auto; image-rendering: auto;" />'
                )
                max_rendered_fig_w = max(max_rendered_fig_w, render_w)
                fig_html_list.append(fig_piece)

        has_figs = len(fig_html_list) > 0

        if layout == FigureLayout.SIDE and has_figs:
            # Side layout: question text on the left, figure(s) on the right.
            # Options can be placed under question-only (left) or under both columns.
            figs_combined = "<br/>".join(fig_html_list)
            side_figure_col_px = min(max(120, max_rendered_fig_w + 14), max(120, int(content_width_px * 0.48)))
            side_text_col_px = max(180, int(content_width_px - side_figure_col_px - 26))
            placement = getattr(q, "side_option_placement", SideOptionPlacement.UNDER_BOTH)
            placement_value = placement.value if isinstance(placement, SideOptionPlacement) else str(placement)
            opts_inline = ""
            opts_below = ""
            if q.options:
                if placement_value == SideOptionPlacement.UNDER_QUESTION.value:
                    requested_cols = max(1, min(q.option_columns, len(q.options)))
                    rendered_contents_probe = [self._render_option_content(opt, q.option_image_height) for opt in q.options]

                    left_cols, _ = resolve_option_layout(
                        rendered_contents_probe,
                        requested_cols,
                        max(160, side_text_col_px - 8),
                        size,
                        q.option_image_height,
                        inside_side_question_column=True,
                        font_name=font,
                    )
                    full_cols, _ = resolve_option_layout(
                        rendered_contents_probe,
                        requested_cols,
                        max(220, content_width_px - 12),
                        size,
                        q.option_image_height,
                        inside_side_question_column=False,
                        font_name=font,
                    )

                    if requested_cols >= 5 and left_cols < requested_cols and full_cols >= requested_cols:
                        opts_below = self._render_options(
                            q.options,
                            q.option_columns,
                            font,
                            size,
                            q.option_image_height,
                            opt_eq,
                            available_width_px=max(220, content_width_px - 12),
                        )
                    else:
                        opts_inline = self._render_options(
                            q.options,
                            q.option_columns,
                            font,
                            size,
                            q.option_image_height,
                            opt_eq,
                            inside_side_question_column=True,
                            available_width_px=max(160, side_text_col_px - 8),
                        )
                else:
                    opts_below = self._render_options(
                        q.options,
                        q.option_columns,
                        font,
                        size,
                        q.option_image_height,
                        opt_eq,
                        available_width_px=max(220, content_width_px - 12),
                    )
            parts.append(
                f'<table width="100%" cellpadding="0" cellspacing="0"'
                f' style="margin-bottom: 1px; margin-top: 8px;">'
                f'<tr>'
                f'<td width="1%" style="vertical-align: top; white-space: nowrap; '
                f'font-size: {size}pt; padding-right: 6px; '
                f'font-family: \'{font}\', serif;">'
                f'<b>{num}.</b></td>'
                # Question text (+ optional inline options)
                f'<td style="width: {side_text_col_px}px; font-size: {size}pt; text-align: justify; '
                f'vertical-align: top; padding-right: 10px; '
                f'font-family: \'{font}\', serif;">'
                f'{q_text}{opts_inline}'
                f'</td>'
                f'<td style="width: {side_figure_col_px}px; vertical-align: top; '
                f'text-align: center;">'
                f'{figs_combined}</td>'
                f'</tr></table>'
            )
            if opts_below:
                parts.append(opts_below)
        else:
            parts.append(
                f'<table width="100%" cellpadding="0" cellspacing="0"'
                f' style="margin-bottom: 1px; margin-top: 8px;">'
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
                    f'<p style="text-align: center; margin: 5px 0;">{fh}</p>'
                )
            parts.append('<div style="clear: both; height: 0;"></div>')

            if q.options:
                parts.append(
                    self._render_options(
                        q.options,
                        q.option_columns,
                        font,
                        size,
                        q.option_image_height,
                        opt_eq,
                        available_width_px=max(220, content_width_px - 12),
                    )
                )

        block_html = '\n'.join(parts)
        return (
            '<div style="display: block; break-inside: avoid; page-break-inside: avoid; margin: 0; padding: 0; overflow: hidden;">'
            f'{block_html}'
            '</div>'
        )

    def _render_options(
        self, options: list, cols: int, font: str, size: int, opt_img_h: int = 55,
        opt_eq_scale: int = 100,
        inside_side_question_column: bool = False,
        available_width_px: int | None = None,
    ) -> str:
        n = len(options)
        if n == 0:
            return ""
        requested_cols = min(cols, n)
        opt_size = size
        # Match option math rendering (fractions/sqrt) to option font size.
        set_math_image_scale(max(0.6, min(opt_eq_scale / 100.0, 1.8)))
        set_math_font(font, opt_size)

        rendered_contents = [self._render_option_content(opt, opt_img_h) for opt in options]
        layout_settings = {
            "left_margin_px": 0 if inside_side_question_column else 12,
            "cell_right_pad_px": 6 if inside_side_question_column else 10,
            "label_pad_em": 0.45,
            "row_pad_px": 2,
        }
        effective_cols = requested_cols
        if available_width_px is not None:
            effective_cols, layout_settings = resolve_option_layout(
                rendered_contents,
                requested_cols,
                available_width_px,
                opt_size,
                opt_img_h,
                inside_side_question_column=inside_side_question_column,
                font_name=font,
            )
        cols = max(1, effective_cols)
        rows = math.ceil(n / cols)
        width_pct = 100.0 / cols

        left_margin_px = int(layout_settings["left_margin_px"])
        cell_right_pad_px = int(layout_settings["cell_right_pad_px"])
        label_pad_em = float(layout_settings["label_pad_em"])
        row_pad_px = int(layout_settings["row_pad_px"])
        table_layout = "fixed"

        parts = [
            '<table width="100%" cellpadding="0" cellspacing="0"'
            f' style="margin-top: 1px; margin-left: {left_margin_px}px; table-layout: {table_layout};">'
        ]

        for row_i in range(rows):
            parts.append('<tr>')
            for col_i in range(cols):
                opt_idx = row_i * cols + col_i
                if opt_idx < n:
                    content = rendered_contents[opt_idx]
                    parts.append(
                        f'<td width="{width_pct:.2f}%" style="padding: {row_pad_px}px {cell_right_pad_px}px {row_pad_px}px 0; '
                        f'font-size: {opt_size}pt; vertical-align: top; '
                        f'font-family: \'{font}\', serif;">'
                        '<table width="100%" cellpadding="0" cellspacing="0" '
                        'style="border-collapse: collapse; margin: 0; table-layout: fixed;">'
                        '<tr>'
                        '<td width="1%" style="vertical-align: top; white-space: nowrap; '
                        'padding-right: 0.45em;">'
                        f'<span style="font-size: {max(8, opt_size - 1)}pt; font-weight: normal;">({opt_idx + 1})</span>'
                        '</td>'
                        '<td style="vertical-align: top;">'
                        f'{content}'
                        '</td>'
                        '</tr></table>'
                        '</td>'
                    )
                else:
                    parts.append(f'<td width="{width_pct}%"></td>')
            parts.append('</tr>')

        parts.append('</table>')
        # Restore default equation image scale and question-level math size.
        set_math_image_scale(1.0)
        set_math_font(font, size)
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
            return _fix_double_escaped_entities(format_latex_in_text(html_mod.escape(_normalize_comparison_entities(opt.text or "")), force_full_math_image=True))
