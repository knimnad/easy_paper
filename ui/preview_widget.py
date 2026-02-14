"""
Live preview widget showing the extracted question and options.

Displays question text, options (text or image), and figures in a
read-only rich-text panel that mimics the final exam paper layout.

Inline LaTeX ($...$) uses hybrid rendering:
  • Fractions → inline images (matplotlib, sized to match font)
  • Everything else → real text (Unicode symbols, HTML <sub>/<sup>)
Fraction images are <img> tags (inline) so they stay on the same line.

Option layout is controlled by the option_columns setting:
  1 col → vertical (each option on its own line)
  2 cols → rows of 2 (row-major: 1,2 / 3,4 / 5)
  3 cols → rows of 3 (row-major: 1,2,3 / 4,5)
  5 cols → all in a single row
"""

from __future__ import annotations

import hashlib
import html
import logging
import math
import re
from pathlib import Path
from typing import Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextBrowser,
    QComboBox, QSpinBox, QFrame,
)

from config import TEMP_DIR
from models.question import Question, OptionType, FigureLayout

logger = logging.getLogger(__name__)


# ────────────────────────────────────────────────────────────────────
# LaTeX → HTML conversion helpers
# ────────────────────────────────────────────────────────────────────

# Greek letters mapping (including variant forms commonly used in physics)
_GREEK = {
    # Lowercase
    r"\alpha": "\u03B1", r"\beta": "\u03B2", r"\gamma": "\u03B3",
    r"\delta": "\u03B4", r"\epsilon": "\u03B5", r"\zeta": "\u03B6",
    r"\eta": "\u03B7", r"\theta": "\u03B8", r"\iota": "\u03B9",
    r"\kappa": "\u03BA", r"\lambda": "\u03BB", r"\mu": "\u03BC",
    r"\nu": "\u03BD", r"\xi": "\u03BE", r"\pi": "\u03C0",
    r"\rho": "\u03C1", r"\sigma": "\u03C3", r"\tau": "\u03C4",
    r"\upsilon": "\u03C5", r"\phi": "\u03C6", r"\chi": "\u03C7",
    r"\psi": "\u03C8", r"\omega": "\u03C9",
    # Variant forms (very common in physics / engineering)
    r"\varepsilon": "\u03B5", r"\varphi": "\u03C6",
    r"\vartheta": "\u03D1", r"\varrho": "\u03F1",
    r"\varsigma": "\u03C2", r"\varpi": "\u03D6",
    # Uppercase
    r"\Alpha": "\u0391", r"\Beta": "\u0392", r"\Gamma": "\u0393",
    r"\Delta": "\u0394", r"\Theta": "\u0398", r"\Lambda": "\u039B",
    r"\Xi": "\u039E", r"\Pi": "\u03A0", r"\Sigma": "\u03A3",
    r"\Phi": "\u03A6", r"\Psi": "\u03A8", r"\Omega": "\u03A9",
    # Special
    r"\infty": "\u221E", r"\partial": "\u2202",
}

# Symbol replacements
_SYMBOLS = {
    # Arithmetic / relational
    r"\times": "\u00D7", r"\cdot": "\u00B7", r"\pm": "\u00B1",
    r"\mp": "\u2213", r"\div": "\u00F7",
    r"\leq": "\u2264", r"\geq": "\u2265", r"\le": "\u2264", r"\ge": "\u2265",
    r"\neq": "\u2260", r"\ne": "\u2260",
    r"\approx": "\u2248", r"\equiv": "\u2261",
    r"\sim": "\u223C", r"\simeq": "\u2243", r"\cong": "\u2245",
    r"\propto": "\u221D",
    r"\ll": "\u226A", r"\gg": "\u226B",
    # Arrows (all directions)
    r"\rightarrow": "\u2192", r"\leftarrow": "\u2190",
    r"\uparrow": "\u2191", r"\downarrow": "\u2193",
    r"\leftrightarrow": "\u2194", r"\updownarrow": "\u2195",
    r"\Rightarrow": "\u21D2", r"\Leftarrow": "\u21D0",
    r"\Uparrow": "\u21D1", r"\Downarrow": "\u21D3",
    r"\Leftrightarrow": "\u21D4",
    r"\to": "\u2192", r"\gets": "\u2190",
    r"\mapsto": "\u21A6", r"\implies": "\u27F9", r"\iff": "\u27FA",
    r"\longrightarrow": "\u27F6", r"\longleftarrow": "\u27F5",
    # Calculus / operators
    r"\sqrt": "\u221A",
    r"\int": "\u222B", r"\sum": "\u2211", r"\prod": "\u220F",
    r"\oint": "\u222E",
    # Set theory / logic
    r"\in": "\u2208", r"\notin": "\u2209",
    r"\subset": "\u2282", r"\supset": "\u2283",
    r"\subseteq": "\u2286", r"\supseteq": "\u2287",
    r"\cup": "\u222A", r"\cap": "\u2229",
    r"\forall": "\u2200", r"\exists": "\u2203",
    r"\neg": "\u00AC", r"\wedge": "\u2227", r"\vee": "\u2228",
    r"\oplus": "\u2295", r"\otimes": "\u2297",
    # Geometry / misc
    r"\nabla": "\u2207", r"\hbar": "\u0127",
    r"\ell": "\u2113",
    r"\angle": "\u2220", r"\perp": "\u22A5", r"\parallel": "\u2225",
    r"\triangle": "\u25B3",
    r"\therefore": "\u2234", r"\because": "\u2235",
    r"\degree": "\u00B0", r"\circ": "\u00B0",
    r"\dagger": "\u2020", r"\ddagger": "\u2021",
    r"\bullet": "\u2022", r"\star": "\u2605",
    # Math function names (upright text, not italic)
    r"\sin": "sin", r"\cos": "cos", r"\tan": "tan",
    r"\cot": "cot", r"\sec": "sec", r"\csc": "csc",
    r"\arcsin": "arcsin", r"\arccos": "arccos", r"\arctan": "arctan",
    r"\sinh": "sinh", r"\cosh": "cosh", r"\tanh": "tanh",
    r"\log": "log", r"\ln": "ln", r"\exp": "exp",
    r"\lim": "lim", r"\min": "min", r"\max": "max",
    r"\det": "det", r"\dim": "dim", r"\mod": "mod",
    # Accents / decorations (stripped)
    r"\dot": "", r"\ddot": "", r"\hat": "", r"\vec": "",
    r"\bar": "", r"\tilde": "", r"\overline": "", r"\underline": "",
    # Spacing
    r"\quad": "\u2003", r"\qquad": "\u2003\u2003",
    r"\,": "\u2009", r"\;": "\u2005", r"\!": "",
    # Delimiters (stripped — rendered by surrounding text)
    r"\left": "", r"\right": "",
    r"\Big": "", r"\big": "", r"\bigg": "", r"\Bigg": "",
    # Font commands (stripped — we use the document font)
    r"\text": "", r"\mathrm": "", r"\mathbf": "", r"\mathit": "",
    r"\mathcal": "", r"\mathbb": "", r"\mathfrak": "",
    r"\textrm": "", r"\textbf": "", r"\textit": "",
}



# ────────────────────────────────────────────────────────────────────
# Fraction image renderer  (matplotlib — sized to match text font)
# ────────────────────────────────────────────────────────────────────

_FRAC_CACHE: dict[str, Path] = {}
_FRAC_SIZE = 14   # pt — kept in sync with preview font size
_FRAC_DPI = 300   # high DPI for crisp, bold rendering
_FRAC_SLOTS: list[str] = []  # placeholder protection for sub/sup processing


def set_math_font(font_name: str, font_size: int) -> None:
    """Update the size used for rendering fraction images.

    Call this whenever the preview font changes so fraction images
    are re-rendered at the matching size.
    """
    global _FRAC_SIZE
    if font_size != _FRAC_SIZE:
        _FRAC_SIZE = font_size
        _FRAC_CACHE.clear()


def _render_fraction_image(latex_expr: str) -> Optional[str]:
    r"""Render a LaTeX fraction as a small inline PNG image.

    Uses matplotlib mathtext to produce a properly stacked fraction.
    The image height is matched to the surrounding text font size so
    it blends naturally.  Returns an ``<img>`` tag or None on failure.
    """
    cache_key = f"{_FRAC_SIZE}|{latex_expr}"
    key_hash = hashlib.md5(cache_key.encode()).hexdigest()[:12]

    # Height in pixels — 3× the font size gives a readable stacked
    # fraction while staying compatible with surrounding text lines.
    img_h = int(_FRAC_SIZE * 3.0)

    cached = _FRAC_CACHE.get(key_hash)
    if cached and cached.exists():
        url = "file:///" + str(cached).replace("\\", "/")
        return (
            f'<img src="{url}" height="{img_h}" '
            f'style="vertical-align: middle;" />'
        )

    try:
        TEMP_DIR.mkdir(parents=True, exist_ok=True)

        # Use dejavusans — its strokes are naturally thicker than
        # Computer Modern, making fractions clearly readable even
        # at small display sizes.
        fig = plt.figure(figsize=(0.01, 0.01))
        fig.patch.set_alpha(0.0)
        fig.text(
            0, 0,
            f"${latex_expr}$",
            fontsize=_FRAC_SIZE + 10,   # render large, scale down for detail
            color="black",
            usetex=False,
            math_fontfamily="dejavusans",  # thick readable strokes
            fontweight="bold",
        )
        out = TEMP_DIR / f"frac_{key_hash}.png"
        fig.savefig(
            str(out),
            dpi=_FRAC_DPI,
            transparent=True,
            bbox_inches="tight",
            pad_inches=0.02,
        )
        plt.close(fig)

        _FRAC_CACHE[key_hash] = out
        url = "file:///" + str(out).replace("\\", "/")
        return (
            f'<img src="{url}" height="{img_h}" '
            f'style="vertical-align: middle;" />'
        )
    except Exception:
        logger.debug("matplotlib fraction render failed", exc_info=True)
        return None


# ────────────────────────────────────────────────────────────────────
# LaTeX string helpers
# ────────────────────────────────────────────────────────────────────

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
    Convert a LaTeX math string to HTML.

    Hybrid rendering for best results:
      • Fractions → inline <img> (matplotlib, sized to match font)
      • Everything else → real text (Unicode + HTML <sub>/<sup>)

    Fraction images are protected from sub/sup processing via placeholders.
    Unknown \\commands are stripped (backslash removed) so raw LaTeX
    never leaks into the preview.
    """
    global _FRAC_SLOTS
    # Save outer slots so recursive calls (for numerator/denominator)
    # don't clobber the parent's list.
    outer_slots = _FRAC_SLOTS
    _FRAC_SLOTS = []

    s = latex.strip()

    # Replace Greek letters and symbols first (longest match first)
    for cmd in sorted(list(_GREEK.keys()) + list(_SYMBOLS.keys()), key=len, reverse=True):
        repl = _GREEK.get(cmd, _SYMBOLS.get(cmd, ""))
        s = s.replace(cmd, repl)

    # Handle \frac{num}{den} → stacked HTML table (placeholder-protected)
    result = _convert_fractions(s)

    # Handle \sqrt{...}
    result = _convert_sqrt(result)

    # Handle subscripts and superscripts
    result = _convert_sub_sup(result)

    # Clean up remaining braces
    result = result.replace("{", "").replace("}", "")

    # Strip any remaining unknown \commands (show text without backslash)
    result = re.sub(r'\\([a-zA-Z]+)', r'\1', result)

    # Clean up extra whitespace
    result = re.sub(r'\s+', ' ', result).strip()

    # Restore fraction HTML (protected from sub/sup mangling)
    my_slots = _FRAC_SLOTS
    for idx, frac_html in enumerate(my_slots):
        result = result.replace(f'\x01FRAC{idx}\x01', frac_html)

    # Restore parent's slots
    _FRAC_SLOTS = outer_slots

    return result


def _is_compound(expr: str) -> bool:
    """Check if a math expression has operators (needs parentheses)."""
    text = re.sub(r'<[^>]+>', '', expr)
    return any(c in text for c in '+-\u00B1\u2213=')


def _convert_fractions(s: str) -> str:
    r"""Convert \\frac{num}{den} to an inline fraction image.

    Renders the fraction via matplotlib as a small PNG image sized to
    match the current text font.  The ``<img>`` tag is inline so it
    stays on the same line as surrounding text (unlike ``<table>``).

    The HTML is stored in ``_FRAC_SLOTS`` and replaced by a short
    placeholder to protect it from later sub/sup processing.
    Falls back to slash notation if image rendering fails.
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

            # Build the full raw LaTeX and render as an inline image
            frac_latex = f'\\frac{{{num}}}{{{den}}}'
            img = _render_fraction_image(frac_latex)
            if img:
                idx = len(_FRAC_SLOTS)
                _FRAC_SLOTS.append(img)
                result.append(f'\x01FRAC{idx}\x01')
            else:
                # Fallback: readable slash notation
                num_html = latex_to_html(num)
                den_html = latex_to_html(den)
                num_d = f'({num_html})' if _is_compound(num_html) else num_html
                den_d = f'({den_html})' if _is_compound(den_html) else den_html
                result.append(f'{num_d} / {den_d}')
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
    Find all $...$ segments and convert them to inline HTML.

    Hybrid rendering:
      • Fractions → small inline <img> (matplotlib, sized to match font)
      • Everything else → real text (Unicode symbols, HTML <sub>/<sup>)

    Because fractions are <img> (not <table>), they stay on the same
    line as surrounding text — no line-breaking issues.

    Non-LaTeX text is returned as-is (already HTML-escaped).
    """
    parts = re.split(r'(\$[^$]+\$)', text)
    result = []
    for part in parts:
        if part.startswith('$') and part.endswith('$'):
            latex_content = part[1:-1]
            html_math = latex_to_html(latex_content)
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

        # Figure layout / structure (per-question)
        tb.addWidget(QLabel("Structure:"))
        self._structure_combo = QComboBox()
        self._structure_combo.addItems(["Figure Center", "Figure Side"])
        self._structure_combo.setFixedWidth(120)
        self._structure_combo.setToolTip(
            "Figure Center — figure below question text\n"
            "Figure Side — figure to the right of question text"
        )
        self._structure_combo.currentIndexChanged.connect(self._on_question_setting_changed)
        tb.addWidget(self._structure_combo)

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
        # Figure layout
        struct_idx = 0 if q.figure_layout == FigureLayout.CENTER else 1
        self._structure_combo.setCurrentIndex(struct_idx)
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
        q.figure_layout = (
            FigureLayout.SIDE if self._structure_combo.currentIndex() == 1
            else FigureLayout.CENTER
        )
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
        # Keep fraction images in sync with current font
        set_math_font(font, size)
        fig_w = q.figure_width
        opt_h = q.option_image_height
        layout = q.figure_layout

        parts = []
        parts.append(
            f'<div style="font-family: \'{font}\', \'Cambria Math\', serif; '
            f'font-size: {size}pt; padding: 16px 20px; line-height: 1.7; color: #000;">'
        )

        num = q.number if q.number > 0 else "?"
        q_text = format_question_text(q.text)

        # Collect figure HTML snippets
        fig_html_list = []
        for fig in q.figures:
            if fig.image_path and fig.image_path.exists():
                file_url = "file:///" + str(fig.image_path).replace("\\", "/")
                fig_piece = f'<img src="{file_url}" width="{fig_w}" />'
                if fig.caption:
                    cap = html.escape(fig.caption)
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
                    q.options, q.option_columns, size, opt_h
                )
            parts.append(
                f'<table width="100%" cellpadding="0" cellspacing="0"'
                f' style="margin-bottom: 2px; margin-top: 14px;">'
                f'<tr>'
                # Question number
                f'<td width="1%" style="vertical-align: top; white-space: nowrap; '
                f'font-size: {size}pt; padding-right: 6px;">'
                f'<b>{num}.</b></td>'
                # Question text + options stacked on the left
                f'<td style="font-size: {size}pt; text-align: justify; '
                f'vertical-align: top; padding-right: 10px;">'
                f'{q_text}'
                f'{opts_html}'
                f'</td>'
                # Figure(s) on the right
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
                f'font-size: {size}pt; padding-right: 6px;">'
                f'<b>{num}.</b></td>'
                f'<td width="99%" style="font-size: {size}pt; text-align: justify;">'
                f'{q_text}</td>'
                f'</tr></table>'
            )
            for fh in fig_html_list:
                parts.append(
                    f'<p style="text-align: center; margin: 12px 0;">{fh}</p>'
                )

            # Options (center layout — outside the question table)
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
