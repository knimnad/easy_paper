"""
Live preview widget showing the extracted question and options.

Displays question text, options (text or image), and figures in a
read-only rich-text panel that mimics the final exam paper layout.
Converts inline LaTeX ($...$) to proper HTML (subscripts, superscripts,
fractions, Greek letters, etc.).

Option layout is controlled by the option_columns setting:
  1 col → vertical (each option on its own line)
  2 cols → rows of 2 (row-major: 1,2 / 3,4 / 5)
  3 cols → rows of 3 (row-major: 1,2,3 / 4,5)
  5 cols → all in a single row
"""

from __future__ import annotations

import html
import math
import re
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextBrowser,
    QComboBox, QSpinBox, QFrame,
)

from models.question import Question, OptionType


# ────────────────────────────────────────────────────────────────────
# LaTeX → HTML conversion helpers
# ────────────────────────────────────────────────────────────────────

# Greek letters mapping
_GREEK = {
    r"\alpha": "\u03B1", r"\beta": "\u03B2", r"\gamma": "\u03B3",
    r"\delta": "\u03B4", r"\epsilon": "\u03B5", r"\zeta": "\u03B6",
    r"\eta": "\u03B7", r"\theta": "\u03B8", r"\iota": "\u03B9",
    r"\kappa": "\u03BA", r"\lambda": "\u03BB", r"\mu": "\u03BC",
    r"\nu": "\u03BD", r"\xi": "\u03BE", r"\pi": "\u03C0",
    r"\rho": "\u03C1", r"\sigma": "\u03C3", r"\tau": "\u03C4",
    r"\upsilon": "\u03C5", r"\phi": "\u03C6", r"\chi": "\u03C7",
    r"\psi": "\u03C8", r"\omega": "\u03C9",
    r"\Alpha": "\u0391", r"\Beta": "\u0392", r"\Gamma": "\u0393",
    r"\Delta": "\u0394", r"\Theta": "\u0398", r"\Lambda": "\u039B",
    r"\Pi": "\u03A0", r"\Sigma": "\u03A3", r"\Phi": "\u03A6",
    r"\Psi": "\u03A8", r"\Omega": "\u03A9",
    r"\infty": "\u221E", r"\partial": "\u2202",
}

# Symbol replacements
_SYMBOLS = {
    r"\times": "\u00D7", r"\cdot": "\u00B7", r"\pm": "\u00B1",
    r"\mp": "\u2213", r"\leq": "\u2264", r"\geq": "\u2265",
    r"\neq": "\u2260", r"\approx": "\u2248", r"\equiv": "\u2261",
    r"\rightarrow": "\u2192", r"\leftarrow": "\u2190",
    r"\Rightarrow": "\u21D2", r"\Leftarrow": "\u21D0",
    r"\sqrt": "\u221A",
    r"\int": "\u222B", r"\sum": "\u2211", r"\prod": "\u220F",
    r"\in": "\u2208", r"\notin": "\u2209",
    r"\subset": "\u2282", r"\supset": "\u2283",
    r"\cup": "\u222A", r"\cap": "\u2229",
    r"\forall": "\u2200", r"\exists": "\u2203",
    r"\nabla": "\u2207", r"\hbar": "\u0127",
    r"\ell": "\u2113",
    r"\degree": "\u00B0", r"\circ": "\u00B0",
    r"\dot": "", r"\ddot": "", r"\hat": "", r"\vec": "",
    r"\bar": "", r"\tilde": "",
    r"\quad": "\u2003", r"\qquad": "\u2003\u2003",
    r"\,": "\u2009", r"\;": "\u2005", r"\!": "",
    r"\left": "", r"\right": "",
    r"\Big": "", r"\big": "", r"\bigg": "", r"\Bigg": "",
    r"\text": "", r"\mathrm": "", r"\mathbf": "", r"\mathit": "",
}


def _find_brace_group(s: str, start: int) -> tuple[str, int]:
    """
    Extract content inside {...} starting at position `start`.
    Returns (content, end_index) where end_index is after the closing '}'.
    Handles nested braces.
    """
    if start >= len(s) or s[start] != '{':
        if start < len(s):
            return s[start], start + 1
        return "", start
    depth = 0
    i = start
    while i < len(s):
        if s[i] == '{':
            depth += 1
        elif s[i] == '}':
            depth -= 1
            if depth == 0:
                return s[start + 1:i], i + 1
        i += 1
    return s[start + 1:], len(s)


def latex_to_html(latex: str) -> str:
    """
    Convert a LaTeX math string to INLINE HTML with proper subscripts,
    superscripts, fractions, Greek letters, and common symbols.

    IMPORTANT: All output is inline-safe (no <table> tags) so it can
    be embedded inside <p> or <span> without breaking text flow.
    """
    s = latex.strip()

    # Replace Greek letters and symbols first (longest match first)
    for cmd in sorted(list(_GREEK.keys()) + list(_SYMBOLS.keys()), key=len, reverse=True):
        repl = _GREEK.get(cmd, _SYMBOLS.get(cmd, ""))
        s = s.replace(cmd, repl)

    # Handle \frac{num}{den} → inline fraction (sup/sub style)
    result = _convert_fractions(s)

    # Handle \sqrt{...}
    result = _convert_sqrt(result)

    # Handle subscripts and superscripts
    result = _convert_sub_sup(result)

    # Clean up remaining braces
    result = result.replace("{", "").replace("}", "")

    # Clean up extra whitespace
    result = re.sub(r'\s+', ' ', result).strip()

    return result


def _convert_fractions(s: str) -> str:
    """
    Convert \\frac{num}{den} to a stacked fraction using an inline table.
    Renders as numerator over a horizontal bar over denominator,
    matching the look of a real printed fraction.
    """
    result = []
    i = 0
    while i < len(s):
        if s[i:].startswith('\\frac') or s[i:].startswith('frac{'):
            if s[i] == '\\':
                i += 5
            else:
                i += 4
            num, i = _find_brace_group(s, i)
            den, i = _find_brace_group(s, i)
            num_html = latex_to_html(num)
            den_html = latex_to_html(den)
            result.append(
                f'<table cellpadding="0" cellspacing="0" '
                f'style="display:inline; margin:0 2px; font-style:italic;">'
                f'<tr><td align="center" style="padding:0 3px;">'
                f'{num_html}</td></tr>'
                f'<tr><td align="center" style="border-top:1px solid black; '
                f'padding:0 3px;">{den_html}</td></tr>'
                f'</table>'
            )
        else:
            result.append(s[i])
            i += 1
    return "".join(result)


def _convert_sqrt(s: str) -> str:
    """Convert sqrt patterns. √{x} → √(x) or √x."""
    result = []
    i = 0
    while i < len(s):
        if s[i] == '\u221A' and i + 1 < len(s) and s[i + 1] == '{':
            content, end = _find_brace_group(s, i + 1)
            inner = latex_to_html(content)
            if len(content) <= 1:
                result.append(f'\u221A{inner}')
            else:
                result.append(f'\u221A({inner})')
            i = end
        else:
            result.append(s[i])
            i += 1
    return "".join(result)


def _convert_sub_sup(s: str) -> str:
    """Convert _ and ^ to <sub> and <sup> tags."""
    result = []
    i = 0
    while i < len(s):
        if s[i] == '_' and i + 1 < len(s):
            content, end = _find_brace_group(s, i + 1)
            result.append(f'<sub>{content}</sub>')
            i = end
        elif s[i] == '^' and i + 1 < len(s):
            content, end = _find_brace_group(s, i + 1)
            result.append(f'<sup>{content}</sup>')
            i = end
        else:
            result.append(s[i])
            i += 1
    return "".join(result)


def format_latex_in_text(text: str) -> str:
    """
    Find all $...$ segments in text and convert them to inline HTML.
    Non-LaTeX text is returned as-is (already HTML-escaped).
    Math uses the same font as surrounding text (font-family: inherit).

    NOTE: Fraction tables must NOT be wrapped in <span> — a block-level
    <table> inside an inline <span> corrupts QTextBrowser rendering.
    """
    parts = re.split(r'(\$[^$]+\$)', text)
    result = []
    for part in parts:
        if part.startswith('$') and part.endswith('$'):
            latex_content = part[1:-1]
            html_math = latex_to_html(latex_content)
            if '<table' in html_math:
                # Fraction tables are already block-level — don't wrap in <span>
                result.append(html_math)
            else:
                result.append(
                    f'<span style="font-style: italic;">{html_math}</span>'
                )
        else:
            result.append(part)
    return "".join(result)


def format_question_text(raw_text: str) -> str:
    """
    Convert structured question text to HTML, preserving paragraphs
    and indenting sub-statements like (A), (B), (C) or (i), (ii) etc.

    Handles newlines from the LLM by converting them to <br> tags,
    and adds left-padding to lines that start with sub-statement labels.
    """
    # First, run LaTeX conversion on the HTML-escaped text
    formatted = format_latex_in_text(html.escape(raw_text))

    # Convert \n to <br> so the structure is visible
    formatted = formatted.replace('\n', '<br>\n')

    # Indent lines that start with sub-statement labels:
    # (A), (B), (C)... or (a), (b), (c)... or (i), (ii), (iii)...
    _INDENT = '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;'
    formatted = re.sub(
        r'(<br>\n)\s*(\([A-Za-z]+\))',
        rf'\1{_INDENT}\2',
        formatted,
    )
    # Also indent Roman numeral labels: (I), (II), (III) or I., II., III.
    formatted = re.sub(
        r'(<br>\n)\s*((?:I{1,3}|IV|V|VI{0,3})[\.\)])',
        rf'\1{_INDENT}\2',
        formatted,
    )

    return formatted


# ────────────────────────────────────────────────────────────────────
# Preview Widget
# ────────────────────────────────────────────────────────────────────

class PreviewWidget(QWidget):
    """
    Rich preview of a question with a formatting toolbar.

    The toolbar exposes per-question settings (option columns, figure width,
    option image height) that are saved back to the Question model, plus
    view-level settings (font, font size) that affect the preview display.

    Signals:
        question_updated(object): Emitted when a per-question setting changes.
    """

    question_updated = pyqtSignal(object)  # Question

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_question = None
        self._loading = False  # suppress signals during load
        self._setup_ui()

    # ── UI Setup ──────────────────────────────────────────────

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # ── Formatting Toolbar ────────────────────────────────
        toolbar = QFrame()
        toolbar.setObjectName("card")
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(10, 6, 10, 6)
        tb.setSpacing(8)

        # Font
        tb.addWidget(QLabel("Font:"))
        self._font_combo = QComboBox()
        self._font_combo.addItems([
            "Times New Roman", "Arial", "Calibri", "Cambria", "Georgia",
        ])
        self._font_combo.setEditable(True)
        self._font_combo.setMinimumWidth(120)
        self._font_combo.currentTextChanged.connect(self._on_view_changed)
        tb.addWidget(self._font_combo)

        # Font size
        tb.addWidget(QLabel("Size:"))
        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(8, 24)
        self._font_size_spin.setValue(11)
        self._font_size_spin.setSuffix(" pt")
        self._font_size_spin.valueChanged.connect(self._on_view_changed)
        tb.addWidget(self._font_size_spin)

        tb.addWidget(self._separator())

        # Option columns (per-question)
        tb.addWidget(QLabel("Cols:"))
        self._cols_combo = QComboBox()
        self._cols_combo.addItems(["1", "2", "3", "5"])
        self._cols_combo.setCurrentIndex(1)
        self._cols_combo.setFixedWidth(50)
        self._cols_combo.currentTextChanged.connect(self._on_question_setting_changed)
        tb.addWidget(self._cols_combo)

        tb.addWidget(self._separator())

        # Figure width (per-question)
        tb.addWidget(QLabel("Fig W:"))
        self._fig_width_spin = QSpinBox()
        self._fig_width_spin.setRange(100, 700)
        self._fig_width_spin.setValue(350)
        self._fig_width_spin.setSingleStep(25)
        self._fig_width_spin.setSuffix(" px")
        self._fig_width_spin.valueChanged.connect(self._on_question_setting_changed)
        tb.addWidget(self._fig_width_spin)

        # Option image height (per-question)
        tb.addWidget(QLabel("Opt H:"))
        self._opt_height_spin = QSpinBox()
        self._opt_height_spin.setRange(20, 200)
        self._opt_height_spin.setValue(60)
        self._opt_height_spin.setSingleStep(5)
        self._opt_height_spin.setSuffix(" px")
        self._opt_height_spin.valueChanged.connect(self._on_question_setting_changed)
        tb.addWidget(self._opt_height_spin)

        tb.addStretch()
        layout.addWidget(toolbar)

        # ── Browser ───────────────────────────────────────────
        self._browser = QTextBrowser()
        self._browser.setReadOnly(True)
        self._browser.setOpenExternalLinks(False)
        self._browser.setFont(QFont("Times New Roman", 12))
        layout.addWidget(self._browser)

    @staticmethod
    def _separator() -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setFrameShadow(QFrame.Shadow.Sunken)
        sep.setFixedWidth(2)
        return sep

    # ── Public API ─────────────────────────────────────────────

    def show_question(self, question: Question) -> None:
        """Render a Question as styled HTML in the preview."""
        self._loading = True
        try:
            self._current_question = question
            # Sync toolbar with question's per-question values
            self._sync_toolbar(question)
        finally:
            self._loading = False
        self._refresh()

    def clear(self) -> None:
        self._current_question = None
        self._browser.clear()

    # ── Font getters/setters (for syncing with Paper tab) ────

    def set_font(self, font_name: str) -> None:
        """Set font (triggers re-render via signal)."""
        self._font_combo.setCurrentText(font_name)

    def set_font_size(self, size: int) -> None:
        """Set font size (triggers re-render via signal)."""
        self._font_size_spin.setValue(size)

    def get_font_name(self) -> str:
        return self._font_combo.currentText()

    def get_font_size(self) -> int:
        return self._font_size_spin.value()

    # ── Toolbar ↔ Question sync ────────────────────────────────

    def _sync_toolbar(self, q: Question) -> None:
        """Load per-question values into toolbar controls (no signals)."""
        idx = self._cols_combo.findText(str(q.option_columns))
        if idx >= 0:
            self._cols_combo.setCurrentIndex(idx)
        self._fig_width_spin.setValue(q.figure_width)
        self._opt_height_spin.setValue(q.option_image_height)

    def _write_to_question(self) -> None:
        """Save toolbar per-question values back to the Question."""
        q = self._current_question
        if q is None:
            return
        try:
            q.option_columns = int(self._cols_combo.currentText())
        except ValueError:
            q.option_columns = 2
        q.figure_width = self._fig_width_spin.value()
        q.option_image_height = self._opt_height_spin.value()

    # ── Slots ──────────────────────────────────────────────────

    def _on_view_changed(self) -> None:
        """Font or font-size changed (view-level) — just re-render."""
        self._refresh()

    def _on_question_setting_changed(self) -> None:
        """A per-question setting changed — save to Question & re-render."""
        if self._loading:
            return
        self._write_to_question()
        self._refresh()
        if self._current_question:
            self.question_updated.emit(self._current_question)

    # ── HTML rendering ─────────────────────────────────────────

    def _refresh(self) -> None:
        if self._current_question is None:
            return
        html_content = self._build_html(self._current_question)
        self._browser.setHtml(html_content)

    def _build_html(self, q: Question) -> str:
        """Build an HTML representation of the question for QTextBrowser."""
        font = self._font_combo.currentText()
        size = self._font_size_spin.value()
        fig_w = q.figure_width
        opt_h = q.option_image_height

        parts = []
        parts.append(
            f'<div style="font-family: \'{font}\', \'Cambria Math\', serif; '
            f'font-size: {size}pt; padding: 16px 20px; line-height: 1.7; color: #000;">'
        )

        # Question number and text (table layout for hanging indent)
        num = q.number if q.number > 0 else "?"
        q_text = format_question_text(q.text)
        parts.append(
            f'<table width="100%" cellpadding="0" cellspacing="0"'
            f' style="margin-bottom: 2px; margin-top: 14px;">'
            f'<tr>'
            f'<td width="1%" style="vertical-align: top; white-space: nowrap; '
            f'font-size: {size}pt; padding-right: 6px;">'
            f'<b>{num}.</b></td>'
            f'<td width="99%" style="font-size: {size}pt; text-align: justify;">'
            f'{q_text}</td>'
            f'</tr></table>'
        )

        # Figures
        for fig in q.figures:
            if fig.image_path and fig.image_path.exists():
                file_url = "file:///" + str(fig.image_path).replace("\\", "/")
                parts.append(
                    f'<p style="text-align: center; margin: 12px 0;">'
                    f'<img src="{file_url}" width="{fig_w}" />'
                    f'</p>'
                )
                if fig.caption:
                    parts.append(
                        f'<p style="text-align: center; font-style: italic; '
                        f'font-size: {max(size - 2, 8)}pt; color: #555; margin-top: 2px;">'
                        f'{html.escape(fig.caption)}</p>'
                    )

        # Options
        if q.options:
            parts.append(self._render_options(q.options, q.option_columns, size, opt_h))

        parts.append("</div>")
        return "\n".join(parts)

    # ── Column-based option rendering ─────────────────────────

    def _render_options(
        self, options: list, option_columns: int, font_size: int, opt_img_h: int,
    ) -> str:
        """Render options in a row-major grid table."""
        n = len(options)
        cols = min(option_columns, n)
        rows = math.ceil(n / cols)
        width_pct = max(15, 100 // cols)
        opt_font = max(font_size - 1, 8)

        parts = [
            '<table width="100%" cellpadding="0" cellspacing="0"'
            ' style="margin-top: 4px; margin-left: 16px;">'
        ]

        for row_i in range(rows):
            parts.append('<tr>')
            for col_i in range(cols):
                opt_idx = row_i * cols + col_i
                if opt_idx < n:
                    content = self._render_option_content(options[opt_idx], opt_img_h)
                    parts.append(
                        f'<td width="{width_pct}%" style="padding:5px 12px 5px 0; '
                        f'font-size:{opt_font}pt; vertical-align:top;">'
                        f'<b>({opt_idx + 1})</b>&nbsp;&nbsp;{content}</td>'
                    )
                else:
                    parts.append(f'<td width="{width_pct}%"></td>')
            parts.append('</tr>')

        parts.append('</table>')
        return "\n".join(parts)

    @staticmethod
    def _render_option_content(opt, img_height: int = 60) -> str:
        """Render a single option's content (text with LaTeX or image)."""
        if opt.option_type == OptionType.IMAGE and opt.image_path and opt.image_path.exists():
            file_url = "file:///" + str(opt.image_path).replace("\\", "/")
            return (
                f'<img src="{file_url}" height="{img_height}" '
                f'style="vertical-align: middle;" />'
            )
        else:
            return format_latex_in_text(html.escape(opt.text))
