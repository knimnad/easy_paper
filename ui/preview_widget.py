"""
Live preview widget showing the extracted question and options.

Displays question text, options (text or image), and figures in a
read-only rich-text panel that mimics the final exam paper layout.

Inline LaTeX ($...$) uses hybrid rendering:
  ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â¢ Fractions ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ inline images (matplotlib, sized to match font)
  ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â¢ Everything else ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ real text (Unicode symbols, HTML <sub>/<sup>)
Fraction images are <img> tags (inline) so they stay on the same line.

Option layout is controlled by the option_columns setting:
  1 col ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ vertical (each option on its own line)
  2 cols ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ rows of 2 (row-major: 1,2 / 3,4 / 5)
  3 cols ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ rows of 3 (row-major: 1,2,3 / 4,5)
  5 cols ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ all in a single row
"""

from __future__ import annotations

import hashlib
import html
import logging
import math
import re
from pathlib import Path
from typing import Optional
from urllib.parse import unquote, urlparse

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image

from PyQt6.QtCore import Qt, pyqtSignal, QSizeF
from PyQt6.QtGui import QFont, QFontMetricsF
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextBrowser,
    QComboBox, QSpinBox, QFrame,
)

from config import TEMP_DIR, A4_WIDTH_MM, A4_HEIGHT_MM, PAGE_MARGIN_MM
from models.question import (
    Question,
    OptionType,
    FigureLayout,
    SideOptionPlacement,
)

logger = logging.getLogger(__name__)


# ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
# LaTeX ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ HTML conversion helpers
# ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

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
    # Calculus / operators (sqrt is handled separately as an image)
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
    # Delimiters (stripped ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â rendered by surrounding text)
    r"\left": "", r"\right": "",
    r"\Big": "", r"\big": "", r"\bigg": "", r"\Bigg": "",
    # Font commands (stripped ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â we use the document font)
    r"\text": "", r"\mathrm": "", r"\mathbf": "", r"\mathit": "",
    r"\mathcal": "", r"\mathbb": "", r"\mathfrak": "",
    r"\textrm": "", r"\textbf": "", r"\textit": "",
}



# ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
# Fraction image renderer  (matplotlib ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â sized to match text font)
# ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

_FRAC_CACHE: dict[str, Path] = {}
_FRAC_SIZE = 14   # pt ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â kept in sync with preview font size
_FRAC_DPI = 300   # high DPI for crisp, bold rendering
_FRAC_SLOTS: list[str] = []  # placeholder protection for sub/sup processing
_MATH_RENDER_PROFILE = {
    # Unified print-like style so fractions/roots/composites look consistent.
    "frac": {"img_scale": 2.25, "font_boost": 7, "font_weight": "normal"},
    "sqrt": {"img_scale": 2.25, "font_boost": 7, "font_weight": "normal"},
    "expr": {"img_scale": 2.25, "font_boost": 7, "font_weight": "normal"},
    "expr_frac": {"img_scale": 3.30, "font_boost": 9, "font_weight": "normal"},
}
_MATH_IMAGE_SCALE = 1.0  # Runtime multiplier (e.g. per-question Opt Eq control).
_MATH_FONT_FAMILY = "dejavusans"  # Switched from question font family bucket.


def set_math_font(font_name: str, font_size: int) -> None:
    """Update math image sizing/style to match current question font settings."""
    global _FRAC_SIZE, _MATH_FONT_FAMILY
    name = (font_name or "").strip().lower()
    # Map UI font choice to the closest stable mathtext family.
    family = "stix" if any(k in name for k in ("times", "cambria", "georgia", "serif")) else "dejavusans"
    if font_size != _FRAC_SIZE or family != _MATH_FONT_FAMILY:
        _FRAC_SIZE = font_size
        _MATH_FONT_FAMILY = family
        _FRAC_CACHE.clear()


def set_math_image_scale(scale: float) -> None:
    """Set runtime scaling factor for equation images (clamped)."""
    global _MATH_IMAGE_SCALE
    _MATH_IMAGE_SCALE = max(0.5, min(float(scale), 2.0))


def _render_math_image(latex_expr: str, prefix: str) -> Optional[str]:
    r"""Render a LaTeX math expression as a small inline PNG image.

    Uses matplotlib mathtext to produce high-quality math (fractions,
    square-roots, etc.) as an inline ``<img>`` sized to match the
    surrounding text.
    The image height is matched to the surrounding text font size so
    it blends naturally.  Returns an ``<img>`` tag or None on failure.
    """
    profile = _MATH_RENDER_PROFILE.get(prefix, _MATH_RENDER_PROFILE["frac"])
    profile_key = (
        f"{profile['img_scale']}|{profile['font_boost']}|{profile['font_weight']}"
    )
    scale_key = f"{_MATH_IMAGE_SCALE:.3f}"
    cache_key = f"{prefix}|{_FRAC_SIZE}|{_MATH_FONT_FAMILY}|{profile_key}|{scale_key}|{latex_expr}"
    key_hash = hashlib.md5(cache_key.encode()).hexdigest()[:12]

    # Keep height proportional to expression kind and runtime eq scale.
    eff_scale = float(profile["img_scale"]) * _MATH_IMAGE_SCALE
    img_h = max(1, int(_FRAC_SIZE * eff_scale))

    cached = _FRAC_CACHE.get(key_hash)
    if cached and cached.exists():
        url = "file:///" + str(cached).replace("\\", "/")
        return (
            f'<img src="{url}" height="{img_h}" '
            f'style="vertical-align: middle;" />'
        )

    try:
        TEMP_DIR.mkdir(parents=True, exist_ok=True)

        fig = plt.figure(figsize=(0.01, 0.01))
        fig.patch.set_alpha(0.0)
        fig.text(
            0, 0,
            f"${latex_expr}$",
            fontsize=(_FRAC_SIZE + int(profile["font_boost"])) * _MATH_IMAGE_SCALE,
            color="black",
            usetex=False,
            math_fontfamily=_MATH_FONT_FAMILY,
            fontweight=str(profile["font_weight"]),
        )
        out = TEMP_DIR / f"{prefix}_{key_hash}.png"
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
        logger.debug("matplotlib math render failed", exc_info=True)
        return None

def _render_fraction_image(latex_expr: str) -> Optional[str]:
    """Backward-compatible wrapper for fraction images."""
    return _render_math_image(latex_expr, "frac")


# ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
# LaTeX string helpers
# ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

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


def _normalize_slash_fraction(s: str) -> str:
    """Convert a single top-level slash to \frac{..}{..}.

    Example: "m/\sqrt{2}" -> "\frac{m}{\sqrt{2}}"
    Leaves strings unchanged if they already contain \frac or have
    multiple top-level slashes.
    """
    if "\\frac" in s:
        return s

    depth = 0
    slash_idx = -1
    for i, ch in enumerate(s):
        if ch == "{":
            depth += 1
        elif ch == "}" and depth > 0:
            depth -= 1
        elif ch == "/" and depth == 0:
            if slash_idx != -1:
                return s
            slash_idx = i

    if slash_idx <= 0 or slash_idx >= len(s) - 1:
        return s

    num = s[:slash_idx].strip()
    den = s[slash_idx + 1:].strip()
    if not num or not den:
        return s

    return f"\\frac{{{num}}}{{{den}}}"


def _normalize_sqrt_braces(s: str) -> str:
    """Normalize \sqrtX / \sqrt X into \sqrt{X} for stable full-expression rendering."""
    if not s:
        return s
    # \sqrt 2 -> \sqrt{2}, \sqrt x -> \sqrt{x}
    s = re.sub(r'\\sqrt\s+([A-Za-z0-9])', r'\\sqrt{\1}', s)
    # \sqrt2 -> \sqrt{2}, \sqrtx -> \sqrt{x}
    s = re.sub(r'\\sqrt([A-Za-z0-9])', r'\\sqrt{\1}', s)
    return s


def _normalize_sqrt_command_fraction(s: str) -> str:
    """Convert \sqrt\frac{a}{b} into \sqrt{\frac{a}{b}} before math rendering."""
    if not s:
        return s

    result: list[str] = []
    i = 0
    while i < len(s):
        is_sqrt = s[i:].startswith("\\sqrt") or s[i:].startswith("sqrt")
        if not is_sqrt:
            result.append(s[i])
            i += 1
            continue

        sqrt_len = 5 if s[i:].startswith("\\sqrt") else 4
        j = i + sqrt_len
        while j < len(s) and s[j].isspace():
            j += 1

        is_frac = s[j:].startswith("\\frac") or s[j:].startswith("frac")
        if not is_frac:
            result.append(s[i])
            i += 1
            continue

        frac_len = 5 if s[j:].startswith("\\frac") else 4
        brace_start = j + frac_len
        while brace_start < len(s) and s[brace_start].isspace():
            brace_start += 1

        num, after_num = _find_brace_group(s, brace_start)
        den, after_den = _find_brace_group(s, after_num)
        if num and den:
            result.append(f"\\sqrt{{\\frac{{{num}}}{{{den}}}}}")
            i = after_den
            continue

        result.append(s[i])
        i += 1

    return "".join(result)

def _normalize_simple_sqrt_fraction(s: str) -> str:
    """Convert simple \sqrt{a/b} bodies to \sqrt{\frac{a}{b}} for better visual balance."""
    if not s or "\\frac" in s:
        return s
    return re.sub(
        r"\\sqrt\{([^{}\/]+)\/([^{}\/]+)\}",
        r"\\sqrt{\\frac{\1}{\2}}",
        s,
    )


def _needs_full_expression_image(latex_expr: str) -> bool:
    """True when expression should be rendered as one math image."""
    s = (latex_expr or "").strip()
    if not s:
        return False
    if any(tok in s for tok in ("\\sqrt", "sqrt{", "\\frac", "frac{")):
        return True
    return _normalize_slash_fraction(s) != s


def _render_full_expression_image(latex_expr: str) -> Optional[str]:
    """Render the whole expression as one image for consistent baseline/style."""
    expr = _normalize_sqrt_braces(_normalize_slash_fraction((latex_expr or "").strip()))
    expr = _normalize_sqrt_command_fraction(expr)
    expr = _normalize_simple_sqrt_fraction(expr)
    if not expr:
        return None
    prefix = "expr_frac" if "\\frac" in expr else "expr"
    return _render_math_image(expr, prefix)


def latex_to_html(latex: str) -> str:
    """
    Convert a LaTeX math string to HTML.

    Hybrid rendering for best results:
      ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â¢ Fractions ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ inline <img> (matplotlib, sized to match font)
      ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â¢ Everything else ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ real text (Unicode + HTML <sub>/<sup>)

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
    s = _normalize_sqrt_braces(_normalize_slash_fraction(s))
    s = _normalize_sqrt_command_fraction(s)

    # Replace Greek letters and symbols first (longest match first)
    for cmd in sorted(list(_GREEK.keys()) + list(_SYMBOLS.keys()), key=len, reverse=True):
        repl = _GREEK.get(cmd, _SYMBOLS.get(cmd, ""))
        s = s.replace(cmd, repl)

    # Pass 1: render sqrt that wrap fractions (e.g. \sqrt{\frac{k}{m}}).
    result = _convert_sqrt(s, only_with_frac=True)

    # Render fractions next (handles remaining raw \sqrt inside numerator/denominator).
    result = _convert_fractions(result)

    # Pass 2: render any remaining sqrt expressions.
    result = _convert_sqrt(result, only_with_frac=False)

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


def _fallback_fraction_html(num_html: str, den_html: str) -> str:
    """Last-resort stacked fraction HTML (never slash notation)."""
    return (
        '<table style="display:inline-table; vertical-align:middle; '
        'border-collapse:collapse; margin:0 1px;">'
        '<tr><td style="text-align:center; border-bottom:1px solid #000; '
        'padding:0 2px;">' + num_html + '</td></tr>'
        '<tr><td style="text-align:center; padding:0 2px;">' + den_html + '</td></tr>'
        '</table>'
    )


def _convert_fractions(s: str) -> str:
    r"""Convert \\frac{num}{den} to an inline fraction image.

    Renders the fraction via matplotlib as a small PNG image sized to
    match the current text font.  The ``<img>`` tag is inline so it
    stays on the same line as surrounding text (unlike ``<table>``).

    The HTML is stored in ``_FRAC_SLOTS`` and replaced by a short
    placeholder to protect it from later sub/sup processing.
    Falls back to stacked HTML fraction if image rendering fails.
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
                # Fallback: stacked fraction HTML (no slash notation).
                num_html = latex_to_html(num)
                den_html = latex_to_html(den)
                num_d = f'({num_html})' if _is_compound(num_html) else num_html
                den_d = f'({den_html})' if _is_compound(den_html) else den_html
                result.append(_fallback_fraction_html(num_d, den_d))
        else:
            result.append(s[i])
            i += 1
    return "".join(result)


def _convert_sqrt(s: str, only_with_frac: bool = False) -> str:
    """Convert \sqrt{...} patterns to inline math.

    If ``only_with_frac`` is True, only radicals that contain fractions are
    rendered in this pass (used before fraction conversion).
    """
    global _FRAC_SLOTS
    result: list[str] = []
    i = 0
    while i < len(s):
        if s[i:].startswith("\\sqrt") or s[i:].startswith("sqrt{"):
            # Skip command part (\sqrt or sqrt)
            if s[i] == "\\":
                i += 5
            else:
                i += 4
            content, i = _find_brace_group(s, i)

            has_frac = ("\\frac" in content) or ("frac{" in content)
            if only_with_frac and not has_frac:
                result.append(f"\\sqrt{{{content}}}")
                continue

            # Full LaTeX for mathtext
            sqrt_latex = f"\\sqrt{{{content}}}"
            img = _render_math_image(sqrt_latex, "sqrt")
            if img:
                idx = len(_FRAC_SLOTS)
                _FRAC_SLOTS.append(img)
                result.append(f"\x01FRAC{idx}\x01")
            else:
                # Fallback: plain Unicode sqrt with parentheses
                inner = content.replace("{", "").replace("}", "")
                if len(inner) <= 1:
                    result.append(f"\u221A{inner}")
                else:
                    result.append(f"\u221A({inner})")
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


def _repair_broken_math_delimiters(text: str) -> str:
    """Repair common missing $ delimiters without touching valid math blocks."""
    if not text:
        return text

    parts = re.split(r"(\$[^$]*\$)", text)
    rebuilt: list[str] = []
    for part in parts:
        if not part or (part.startswith("$") and part.endswith("$")):
            rebuilt.append(part)
            continue

        fixed = re.sub(
            r"(?<!\$)(\\(?:frac\{[^{}]+\}\{[^{}]+\}|sqrt\{[^{}]+\}))\$",
            r"$\1$",
            part,
        )
        fixed = re.sub(
            r"(?<!\$)(\\(?:frac\s*\{[^{}]+\}\s*\{[^{}]+\}|sqrt\s*\{[^{}]+\}))(?!\$)",
            r"$\1$",
            fixed,
        )
        rebuilt.append(_wrap_bare_latex_math(fixed))

    return "".join(rebuilt)

def _wrap_bare_latex_math(text: str) -> str:
    """Wrap bare LaTeX math runs in $...$ when delimiters are missing."""
    if not text or "\\" not in text:
        return text

    parts = re.split(r"(\$[^$]*\$)", text)
    rebuilt: list[str] = []

    for part in parts:
        if not part or (part.startswith("$") and part.endswith("$")):
            rebuilt.append(part)
            continue

        out: list[str] = []
        i = 0
        while i < len(part):
            if part[i] != "\\" or i + 1 >= len(part) or not part[i + 1].isalpha():
                out.append(part[i])
                i += 1
                continue

            j = i
            depth = 0
            while j < len(part):
                ch = part[j]
                if ch == "\\" and j + 1 < len(part) and part[j + 1].isalpha():
                    j += 1
                    while j < len(part) and part[j].isalpha():
                        j += 1
                    continue
                if ch == "{":
                    depth += 1
                    j += 1
                    continue
                if ch == "}":
                    if depth == 0:
                        break
                    depth -= 1
                    j += 1
                    continue
                if depth == 0 and ch in "&,;:?!\n\r\t":
                    break
                j += 1

            expr = part[i:j].rstrip()
            if expr:
                out.append(f"${expr}$")
            i = max(j, i + 1)

        rebuilt.append("".join(out))

    return "".join(rebuilt)

def _file_url_to_path(file_url: str) -> Optional[Path]:
    """Convert a file:/// URL emitted by the HTML renderer back to a local path."""
    if not file_url:
        return None
    parsed = urlparse(file_url)
    if parsed.scheme != "file":
        return None
    path_str = unquote(parsed.path or "")
    if re.match(r"^/[A-Za-z]:", path_str):
        path_str = path_str[1:]
    return Path(path_str)


def estimate_rendered_fragment_width_px(
    fragment: str,
    font_size_pt: int,
    fallback_img_h: int,
    font_name: str = "",
) -> int:
    """Estimate rendered width for a small HTML fragment used inside an option cell."""
    total_px = 0.0

    for attrs in re.findall(r"<img\b([^>]*)>", fragment, flags=re.IGNORECASE):
        src_match = re.search(r'src="([^"]+)"', attrs)
        width_match = re.search(r'width="(\d+)"', attrs)
        height_match = re.search(r'height="(\d+)"', attrs)
        display_w = int(width_match.group(1)) if width_match else 0
        display_h = int(height_match.group(1)) if height_match else fallback_img_h
        if display_w <= 0 and src_match:
            img_path = _file_url_to_path(src_match.group(1))
            try:
                if img_path and img_path.exists():
                    with Image.open(img_path) as im:
                        src_w, src_h = im.size
                    if src_w > 0 and src_h > 0:
                        display_w = int(round(src_w * (display_h / float(src_h))))
            except Exception:
                display_w = 0
        if display_w <= 0:
            display_w = max(int(font_size_pt * 1.35), int(display_h * 1.1))
        total_px += float(display_w)

    text_only = re.sub(r"<img\b[^>]*>", " ", fragment, flags=re.IGNORECASE)
    text_only = re.sub(r"<[^>]+>", "", text_only)
    text_only = _deep_unescape_html(text_only).replace("\xa0", " ")
    text_only = re.sub(r"\s+", " ", text_only).strip()

    qf = QFont(font_name or "Calibri")
    qf.setPointSizeF(float(max(8, font_size_pt)))
    fm = QFontMetricsF(qf)

    if text_only:
        total_px += float(fm.horizontalAdvance(text_only))

    min_w = max(float(fm.horizontalAdvance("MMM")), float(max(font_size_pt, 10) * 1.6))
    # Small safety buffer to avoid borderline clipping while still allowing tighter packing.
    return int(math.ceil(max(total_px + 4.0, min_w)))
def _candidate_option_columns(requested_cols: int, item_count: int) -> list[int]:
    """Return allowed fallback columns using only the UI-supported set."""
    allowed = [1, 2, 3, 5]
    requested_cols = max(1, int(requested_cols))
    candidates = [c for c in allowed if c <= requested_cols and c <= max(1, item_count)]
    if requested_cols >= 5 and 5 <= item_count and 5 not in candidates:
        candidates.append(5)
    candidates = sorted(set(candidates), reverse=True)
    if not candidates:
        return [1]
    return candidates


def resolve_option_layout(
    rendered_contents: list[str],
    requested_cols: int,
    available_width_px: int,
    font_size_pt: int,
    fallback_img_h: int,
    inside_side_question_column: bool = False,
    font_name: str = "",
) -> tuple[int, dict[str, float]]:
    """Choose the tightest option layout that still fits the printable width."""
    n = len(rendered_contents)
    if n == 0:
        return 1, {
            "left_margin_px": 0,
            "cell_right_pad_px": 0,
            "label_pad_em": 0.2,
            "row_pad_px": 2,
            "fit_factor_text": 1.0,
            "fit_factor_img": 1.0,
        }

    requested_cols = max(1, min(requested_cols, n))
    usable_width_px = max(120, int(available_width_px))

    presets = [
        {
            "name": "normal",
            "left_margin_px": 0 if inside_side_question_column else 16,
            "cell_right_pad_px": 6 if inside_side_question_column else 12,
            "label_pad_em": 0.45,
            "label_px": 34,
            "row_pad_px": 5,
            "fit_factor_text": 1.18,
            "fit_factor_img": 0.98,
        },
        {
            "name": "compact",
            "left_margin_px": 0 if inside_side_question_column else 8,
            "cell_right_pad_px": 4 if inside_side_question_column else 6,
            "label_pad_em": 0.25,
            "label_px": 30,
            "row_pad_px": 4,
            "fit_factor_text": 1.26,
            "fit_factor_img": 1.02,
        },
        {
            "name": "tight",
            "left_margin_px": 0,
            "cell_right_pad_px": 2,
            "label_pad_em": 0.12,
            "label_px": 24,
            "row_pad_px": 3,
            "fit_factor_text": 1.38,
            "fit_factor_img": 1.06,
        },
    ]

    fragment_widths = [
        estimate_rendered_fragment_width_px(content, font_size_pt, fallback_img_h, font_name=font_name)
        for content in rendered_contents
    ]
    fragment_has_images = [
        bool(re.search(r"<img\b", content, flags=re.IGNORECASE))
        for content in rendered_contents
    ]

    for preset in presets:
        estimated_widths = [
            width + int(preset["label_px"]) + int(preset["cell_right_pad_px"])
            for width in fragment_widths
        ]
        for cols in _candidate_option_columns(requested_cols, n):
            content_budget_px = max(80, usable_width_px - int(preset["left_margin_px"]))
            cell_width_px = content_budget_px / cols
            fits = True
            for width, has_img in zip(estimated_widths, fragment_has_images):
                fit_factor = float(preset["fit_factor_img"] if has_img else preset["fit_factor_text"])
                if width > cell_width_px * fit_factor:
                    fits = False
                    break
            if fits:
                return cols, preset

    return 1, presets[-1]
def resolve_option_columns(
    rendered_contents: list[str],
    requested_cols: int,
    available_width_px: int,
    font_size_pt: int,
    fallback_img_h: int,
    inside_side_question_column: bool = False,
    font_name: str = "",
) -> int:
    """Backward-compatible wrapper returning only the chosen column count."""
    cols, _ = resolve_option_layout(
        rendered_contents,
        requested_cols,
        available_width_px,
        font_size_pt,
        fallback_img_h,
        inside_side_question_column=inside_side_question_column,
        font_name=font_name,
    )
    return cols
def _normalize_comparison_entities(value: str) -> str:
    """Normalize any escaped <, >, <=, >= chains to plain comparator characters."""
    s = _deep_unescape_html(value or "")
    # Handle comparator entities even when OCR/LLM introduces odd spacing/case.
    s = re.sub(
        r"&\s*(?:amp;\s*)*(lt|gt)\s*;?",
        lambda m: "<" if m.group(1).lower() == "lt" else ">",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"&\s*(?:amp;\s*)*(le|ge)\s*;?",
        lambda m: "<=" if m.group(1).lower() == "le" else ">=",
        s,
        flags=re.IGNORECASE,
    )
    # Keep readable spacing around comparison operators.
    s = re.sub(r"\s*(<=|>=|<|>)\s*", lambda m: f" {m.group(1)} ", s)
    s = re.sub(r"\s{2,}", " ", s)
    return s.strip()


def _fix_double_escaped_entities(value: str) -> str:
    """Collapse nested escaped comparator entities to a single HTML entity."""
    s = value or ""
    prev = None
    # Repeatedly fold &amp;amp;lt; -> &amp;lt; -> &lt; (and same for gt/le/ge).
    while s != prev:
        prev = s
        s = re.sub(
            r"&(?:amp;)+(lt|gt|le|ge);",
            lambda m: f"&{m.group(1).lower()};",
            s,
            flags=re.IGNORECASE,
        )
    # Also normalize malformed spacing/case variants: & LT ;, &gT;, ...
    s = re.sub(
        r"&\s*(lt|gt|le|ge)\s*;?",
        lambda m: f"&{m.group(1).lower()};",
        s,
        flags=re.IGNORECASE,
    )
    return s

def _deep_unescape_html(value: str, max_rounds: int = 8) -> str:
    """Decode HTML entities repeatedly to handle doubly-escaped LLM/OCR text."""
    out = value or ""
    for _ in range(max_rounds):
        nxt = html.unescape(out)
        if nxt == out:
            break
        out = nxt
    return out


def format_latex_in_text(text: str, force_full_math_image: bool = False) -> str:
    """
    Find all $...$ segments and convert them to inline HTML.

    Hybrid rendering:
      Ã¢â‚¬Â¢ Fractions ? small inline <img> (matplotlib, sized to match font)
      Ã¢â‚¬Â¢ Everything else ? real text (Unicode symbols, HTML <sub>/<sup>)

    Because fractions are <img> (not <table>), they stay on the same
    line as surrounding text Ã¢â‚¬â€ no line-breaking issues.

    Non-LaTeX text is returned as-is (already HTML-escaped).
    """
    text = _repair_broken_math_delimiters(text)
    parts = re.split(r'(\$[^$]+\$)', text)
    result = []
    for part in parts:
        if part.startswith('$') and part.endswith('$'):
            # Normalize escaped comparators inside math blocks so they render as real operators.
            latex_content = _normalize_comparison_entities(_deep_unescape_html(part[1:-1]))
            if force_full_math_image or _needs_full_expression_image(latex_content):
                img = _render_full_expression_image(latex_content)
                if img:
                    html_math = img
                else:
                    html_math = latex_to_html(latex_content)
            else:
                html_math = latex_to_html(latex_content)
            result.append(
                f'<span style="font-style: italic;">{html_math}</span>'
            )
        else:
            result.append(part)
    return "".join(result)


def format_question_text(raw_text: str) -> str:
    """
    Convert structured question text to HTML while preserving line breaks.

    Sub-statement lines like (A), (B), (C) are rendered as two-column rows
    so wrapped text aligns under the statement text (not under the marker).
    """
    if not raw_text:
        return ""
    raw_text = _normalize_comparison_entities(raw_text)

    marker_re = re.compile(
        r"^\s*(\([A-Za-z]+\)|[A-Za-z][\.)]|(?:I{1,3}|IV|V|VI{0,3})[\.)])\s+(.*)$"
    )
    option_re = re.compile(r"^\s*\(\d+\)\s+")

    out: list[str] = []
    lines = raw_text.splitlines()
    i = 0

    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()

        if not stripped:
            out.append('<div style="margin: 0; height: 0.75em;"></div>')
            i += 1
            continue

        m = marker_re.match(stripped)
        if m:
            marker = m.group(1)
            text_parts = [m.group(2).strip()]
            j = i + 1

            # Merge OCR hard-wrapped continuation lines for this marker.
            while j < len(lines):
                nxt = lines[j].strip()
                if not nxt or marker_re.match(nxt) or option_re.match(nxt):
                    break
                if re.search(r"[.!?]\s*$", text_parts[-1]):
                    break
                text_parts.append(nxt)
                j += 1

            marker_html = _fix_double_escaped_entities(format_latex_in_text(html.escape(_normalize_comparison_entities(marker))))
            content_html = _fix_double_escaped_entities(format_latex_in_text(html.escape(_normalize_comparison_entities(" ".join(text_parts)))))
            out.append(
                '<table width="100%" cellpadding="0" cellspacing="0" '
                'style="border-collapse: collapse; margin: 0;">'
                '<tr>'
                '<td width="1%" style="vertical-align: top; white-space: nowrap; '
                'padding-right: 0.45em;">'
                f'{marker_html}'
                '</td>'
                '<td style="vertical-align: top;">'
                f'{content_html}'
                '</td>'
                '</tr></table>'
            )
            i = j
            continue

        line_html = _fix_double_escaped_entities(format_latex_in_text(html.escape(_normalize_comparison_entities(line))))
        out.append(f'<div style="margin:0;">{line_html}</div>')
        i += 1

    return "\n".join(out)


# ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
# Preview Widget
# ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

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

    # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ UI Setup ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Formatting Toolbar ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        toolbar = QFrame()
        toolbar.setObjectName("card")
        tb = QVBoxLayout(toolbar)
        tb.setContentsMargins(10, 4, 10, 4)
        tb.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)
        tb.addLayout(top_row)

        text_group = QLabel("Text")
        text_group.setStyleSheet("color:#64748b; font-weight:600; padding-right:4px;")
        top_row.addWidget(text_group)

        # Font
        top_row.addWidget(QLabel("Font:"))
        self._font_combo = QComboBox()
        self._font_combo.addItems([
            "Times New Roman", "Arial", "Calibri", "Cambria", "Georgia",
        ])
        self._font_combo.setEditable(True)
        self._font_combo.setMinimumWidth(145)
        self._font_combo.currentTextChanged.connect(self._on_view_changed)
        top_row.addWidget(self._font_combo)

        # Font size
        top_row.addWidget(QLabel("Size:"))
        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(8, 24)
        self._font_size_spin.setValue(11)
        self._font_size_spin.setSuffix(" pt")
        self._font_size_spin.setMinimumWidth(84)
        self._font_size_spin.valueChanged.connect(self._on_view_changed)
        top_row.addWidget(self._font_size_spin)

        top_row.addWidget(self._separator())

        layout_group = QLabel("Layout")
        layout_group.setStyleSheet("color:#64748b; font-weight:600; padding-right:4px;")
        top_row.addWidget(layout_group)

        # Option columns (per-question)
        cols_lbl = QLabel("Cols:")
        cols_lbl.setToolTip("Option columns (1/2/3/5). Controls how answer options are arranged.")
        top_row.addWidget(cols_lbl)
        self._cols_combo = QComboBox()
        self._cols_combo.addItems(["1", "2", "3", "5"])
        self._cols_combo.setCurrentIndex(1)
        self._cols_combo.setMinimumWidth(70)
        self._cols_combo.currentTextChanged.connect(self._on_question_setting_changed)
        self._cols_combo.setToolTip("Option columns (1/2/3/5). Controls how answer options are arranged.")
        top_row.addWidget(self._cols_combo)
        top_row.addStretch()

        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(8)
        tb.addLayout(bottom_row)

        structure_group = QLabel("Structure")
        structure_group.setStyleSheet("color:#64748b; font-weight:600; padding-right:4px;")
        bottom_row.addWidget(structure_group)

        # Figure layout / structure (per-question)
        structure_lbl = QLabel("Type:")
        structure_lbl.setToolTip("Figure placement relative to question text.")
        bottom_row.addWidget(structure_lbl)
        self._structure_combo = QComboBox()
        self._structure_combo.addItems(["Figure Center", "Figure Side"])
        self._structure_combo.setMinimumWidth(130)
        self._structure_combo.setToolTip(
            "Figure Center - figure below question text\n"
            "Figure Side - figure to the right of question text"
        )
        self._structure_combo.currentIndexChanged.connect(self._on_question_setting_changed)
        self._structure_combo.setToolTip("Figure placement relative to question text.")
        bottom_row.addWidget(self._structure_combo)

        # Option placement for side-figure layout (per-question)
        opt_pos_lbl = QLabel("Opt Pos:")
        opt_pos_lbl.setToolTip("Option placement in side-figure mode: Under Question (left column) or Under Both (full width below).")
        bottom_row.addWidget(opt_pos_lbl)
        self._opt_place_combo = QComboBox()
        self._opt_place_combo.addItem("Under Both", SideOptionPlacement.UNDER_BOTH.value)
        self._opt_place_combo.addItem("Under Question", SideOptionPlacement.UNDER_QUESTION.value)
        self._opt_place_combo.setMinimumWidth(150)
        self._opt_place_combo.currentIndexChanged.connect(self._on_question_setting_changed)
        self._opt_place_combo.setToolTip("Option placement in side-figure mode: Under Question (left column) or Under Both (full width below).")
        bottom_row.addWidget(self._opt_place_combo)

        bottom_row.addWidget(self._separator())

        media_group = QLabel("Media")
        media_group.setStyleSheet("color:#64748b; font-weight:600; padding-right:4px;")
        bottom_row.addWidget(media_group)

        # Figure width (per-question)
        fig_w_lbl = QLabel("Fig W:")
        fig_w_lbl.setToolTip("Figure width in pixels for question figures.")
        bottom_row.addWidget(fig_w_lbl)
        self._fig_width_spin = QSpinBox()
        self._fig_width_spin.setRange(100, 700)
        self._fig_width_spin.setValue(350)
        self._fig_width_spin.setSingleStep(25)
        self._fig_width_spin.setSuffix(" px")
        self._fig_width_spin.setMinimumWidth(92)
        self._fig_width_spin.valueChanged.connect(self._on_question_setting_changed)
        self._fig_width_spin.setToolTip("Figure width in pixels for question figures.")
        bottom_row.addWidget(self._fig_width_spin)

        # Option image height (per-question)
        opt_h_lbl = QLabel("Opt H:")
        opt_h_lbl.setToolTip("Height (px) for image-type options only.")
        bottom_row.addWidget(opt_h_lbl)
        self._opt_height_spin = QSpinBox()
        self._opt_height_spin.setRange(20, 200)
        self._opt_height_spin.setValue(60)
        self._opt_height_spin.setSingleStep(5)
        self._opt_height_spin.setSuffix(" px")
        self._opt_height_spin.setMinimumWidth(92)
        self._opt_height_spin.valueChanged.connect(self._on_question_setting_changed)
        self._opt_height_spin.setToolTip("Height (px) for image-type options only.")
        bottom_row.addWidget(self._opt_height_spin)

        # Equation image scale in options (per-question)
        opt_eq_lbl = QLabel("Opt Eq:")
        opt_eq_lbl.setToolTip("Scale (%) for equation images rendered inside text options.")
        bottom_row.addWidget(opt_eq_lbl)
        self._opt_eq_spin = QSpinBox()
        self._opt_eq_spin.setRange(60, 180)
        self._opt_eq_spin.setValue(100)
        self._opt_eq_spin.setSingleStep(5)
        self._opt_eq_spin.setSuffix(" %")
        self._opt_eq_spin.setMinimumWidth(92)
        self._opt_eq_spin.valueChanged.connect(self._on_question_setting_changed)
        self._opt_eq_spin.setToolTip("Scale (%) for equation images rendered inside text options.")
        bottom_row.addWidget(self._opt_eq_spin)
        bottom_row.addStretch()

        layout.addWidget(toolbar)

        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Browser ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        self._browser = QTextBrowser()
        self._browser.setReadOnly(True)
        self._browser.setOpenExternalLinks(False)
        self._browser.setFont(QFont("Times New Roman", 12))
        self._browser.setStyleSheet("QTextBrowser { background-color: #ffffff; border: 1px solid #e2e8f0; padding: 8px; }")
        layout.addWidget(self._browser)

    @staticmethod
    def _separator() -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setFrameShadow(QFrame.Shadow.Sunken)
        sep.setFixedWidth(2)
        return sep

    # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Public API ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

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

    # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Font getters/setters (for syncing with Paper tab) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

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

    # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Toolbar ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬Â Question sync ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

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
        self._opt_eq_spin.setValue(getattr(q, "option_equation_scale", 100))
        placement = getattr(q, "side_option_placement", SideOptionPlacement.UNDER_BOTH)
        placement_value = placement.value if isinstance(placement, SideOptionPlacement) else str(placement)
        place_idx = self._opt_place_combo.findData(placement_value)
        if place_idx >= 0:
            self._opt_place_combo.setCurrentIndex(place_idx)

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
        q.option_equation_scale = self._opt_eq_spin.value()
        placement_value = self._opt_place_combo.currentData() or SideOptionPlacement.UNDER_BOTH.value
        q.side_option_placement = SideOptionPlacement(placement_value)

    # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Slots ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

    def _on_view_changed(self) -> None:
        """Font or font-size changed (view-level) ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â just re-render."""
        self._refresh()

    def _on_question_setting_changed(self) -> None:
        """A per-question setting changed ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â save to Question & re-render."""
        if self._loading:
            return
        self._write_to_question()
        self._refresh()
        if self._current_question:
            self.question_updated.emit(self._current_question)

    # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ HTML rendering ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

    def _compute_page_metrics(self) -> tuple[float, float, float]:
        """Return (page_width_px, page_height_px, margin_px) for A4 simulation."""
        viewport_w = max(1, self._browser.viewport().width())
        page_w = max(620.0, float(viewport_w - 24))
        page_h = page_w * (A4_HEIGHT_MM / A4_WIDTH_MM)
        margin_px = page_w * (PAGE_MARGIN_MM / A4_WIDTH_MM)
        return page_w, page_h, margin_px

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._current_question is not None:
            self._refresh()

    def _refresh(self) -> None:
        if self._current_question is None:
            return
        html_content = self._build_html(self._current_question)
        self._browser.setHtml(html_content)

        page_w, page_h, _ = self._compute_page_metrics()
        self._browser.document().setPageSize(QSizeF(page_w, page_h))

    def _build_html(self, q: Question) -> str:
        # Build an HTML representation of the question for QTextBrowser.
        font = self._font_combo.currentText()
        size = self._font_size_spin.value()
        # Keep fraction images in sync with current font
        set_math_font(font, size)
        fig_w = q.figure_width
        opt_h = q.option_image_height
        opt_eq = getattr(q, "option_equation_scale", 100)
        layout = q.figure_layout
        set_math_image_scale(1.0)
        page_w, page_h, margin_px = self._compute_page_metrics()
        content_width_px = max(200, int(page_w - (margin_px * 2.0)))

        parts = []
        parts.append(
            f'<div style="width: {page_w:.1f}px; min-height: {page_h:.1f}px; margin: 0 auto; '
            'background: #fff; box-sizing: border-box;">'
        )
        parts.append(
            f'<div style="font-family: \'{font}\', \'Cambria Math\', serif; '
            f'font-size: {size}pt; padding: {margin_px:.1f}px {margin_px:.1f}px {margin_px:.1f}px {margin_px:.1f}px; '
            'line-height: 1.7; color: #000; box-sizing: border-box;">'
        )

        num = q.number if q.number > 0 else "?"
        q_text = format_question_text(q.text)

        # Collect figure HTML snippets with explicit dimensions so QTextDocument
        # reserves figure height before the options block is laid out.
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
                    rendered_contents_probe = [self._render_option_content(opt, opt_h) for opt in q.options]

                    left_cols, _ = resolve_option_layout(
                        rendered_contents_probe,
                        requested_cols,
                        max(160, side_text_col_px - 8),
                        size,
                        opt_h,
                        inside_side_question_column=True,
                        font_name=font,
                    )
                    full_cols, _ = resolve_option_layout(
                        rendered_contents_probe,
                        requested_cols,
                        max(220, content_width_px - 16),
                        size,
                        opt_h,
                        inside_side_question_column=False,
                        font_name=font,
                    )

                    if requested_cols >= 5 and left_cols < requested_cols and full_cols >= requested_cols:
                        # Honor requested columns by using full-width area below both columns.
                        opts_below = self._render_options(
                            q.options,
                            q.option_columns,
                            font,
                            size,
                            opt_h,
                            opt_eq,
                            available_width_px=max(220, content_width_px - 16),
                            show_fit_note=False,
                        )
                    else:
                        opts_inline = self._render_options(
                            q.options,
                            q.option_columns,
                            font,
                            size,
                            opt_h,
                            opt_eq,
                            inside_side_question_column=True,
                            available_width_px=max(160, side_text_col_px - 8),
                            show_fit_note=True,
                        )
                else:
                    opts_below = self._render_options(
                        q.options,
                        q.option_columns,
                        font,
                        size,
                        opt_h,
                        opt_eq,
                        available_width_px=max(220, content_width_px - 16),
                        show_fit_note=True,
                    )
            parts.append(
                f'<table width="100%" cellpadding="0" cellspacing="0"'
                f' style="margin-bottom: 2px; margin-top: 14px;">'
                f'<tr>'
                # Question number
                f'<td width="1%" style="vertical-align: top; white-space: nowrap; '
                f'font-size: {size}pt; padding-right: 6px;">'
                f'<b>{num}.</b></td>'
                # Question text (+ optional inline options)
                f'<td style="width: {side_text_col_px}px; font-size: {size}pt; text-align: justify; '
                f'vertical-align: top; padding-right: 10px;">'
                f'{q_text}{opts_inline}'
                f'</td>'
                # Figure(s) on the right
                f'<td style="width: {side_figure_col_px}px; vertical-align: top; '
                f'text-align: center;">'
                f'{figs_combined}</td>'
                f'</tr></table>'
            )
            if opts_below:
                parts.append(opts_below)
        else:
            # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Center layout (default): text above, figure below ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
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
            parts.append('<div style="clear: both; height: 0;"></div>')

            # Options (center layout ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â outside the question table)
            if q.options:
                parts.append(
                    self._render_options(
                        q.options,
                        q.option_columns,
                        font,
                        size,
                        opt_h,
                        opt_eq,
                        available_width_px=max(220, content_width_px - 16),
                        show_fit_note=True,
                    )
                )

        parts.append("</div></div>")
        return "\n".join(parts)

    # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Column-based option rendering ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

    def _render_options(
        self, options: list, option_columns: int, font_name: str, font_size: int,
        opt_img_h: int, opt_eq_scale: int = 100,
        inside_side_question_column: bool = False,
        available_width_px: Optional[int] = None,
        show_fit_note: bool = False,
    ) -> str:
        """Render options in a row-major grid table."""
        n = len(options)
        if n == 0:
            return ""
        requested_cols = min(option_columns, n)
        opt_font = font_size
        # Match option math rendering (fractions/sqrt) to option font size.
        set_math_image_scale(max(0.6, min(opt_eq_scale / 100.0, 1.8)))
        set_math_font(font_name, opt_font)

        rendered_contents = [self._render_option_content(opt, opt_img_h) for opt in options]
        layout_settings = {
            "left_margin_px": 0 if inside_side_question_column else 16,
            "cell_right_pad_px": 6 if inside_side_question_column else 12,
            "label_pad_em": 0.45,
            "row_pad_px": 5,
        }
        effective_cols = requested_cols
        if available_width_px is not None:
            effective_cols, layout_settings = resolve_option_layout(
                rendered_contents,
                requested_cols,
                available_width_px,
                opt_font,
                opt_img_h,
                inside_side_question_column=inside_side_question_column,
                font_name=font_name,
            )
        cols = max(1, effective_cols)
        rows = math.ceil(n / cols)
        width_pct = 100.0 / cols

        left_margin_px = int(layout_settings["left_margin_px"])
        cell_right_pad_px = int(layout_settings["cell_right_pad_px"])
        label_pad_em = float(layout_settings["label_pad_em"])
        row_pad_px = int(layout_settings["row_pad_px"])
        table_layout = "fixed"

        parts = []
        if show_fit_note and effective_cols < requested_cols:
            parts.append(
                f'<div style="margin-top: 4px; margin-left: {left_margin_px}px; color: #9a3412; '
                f'font-size: {max(9, font_size - 2)}pt;">'
                f'Preview note: tried to pack {requested_cols} columns into the page width. '
                f'Even after tightening spacing, only {effective_cols} columns fit safely.'
                f'</div>'
            )
        parts.append(
            '<table width="100%" cellpadding="0" cellspacing="0"'
            f' style="margin-top: 4px; margin-left: {left_margin_px}px; table-layout: {table_layout};">'
        )

        for row_i in range(rows):
            parts.append('<tr>')
            for col_i in range(cols):
                opt_idx = row_i * cols + col_i
                if opt_idx < n:
                    content = rendered_contents[opt_idx]
                    parts.append(
                        f'<td width="{width_pct:.2f}%" style="padding:{row_pad_px}px {cell_right_pad_px}px {row_pad_px}px 0; '
                        f'font-size:{opt_font}pt; vertical-align:top;">'
                        '<table width="100%" cellpadding="0" cellspacing="0" '
                        'style="border-collapse: collapse; margin: 0; table-layout: fixed;">'
                        '<tr>'
                        '<td width="1%" style="vertical-align: top; white-space: nowrap; '
                        'padding-right: 0.45em;">'
                        f'<span style="font-size: {max(8, opt_font - 1)}pt; font-weight: normal;">({opt_idx + 1})</span>'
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
        # Restore default equation image scale and main math font size.
        set_math_image_scale(1.0)
        set_math_font(font_name, font_size)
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
            return _fix_double_escaped_entities(format_latex_in_text(html.escape(_normalize_comparison_entities(opt.text or "")), force_full_math_image=True))
















