"""
DOCX generation service.

Builds a professional exam paper document from a list of Question objects
using python-docx. Supports text with inline LaTeX markers, image-based
options, embedded figures, and smart option layout (single-row, two-row,
or vertical depending on option length).
"""

from __future__ import annotations

import logging
import math
import re
from pathlib import Path

from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor, Emu
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

from config import A4_WIDTH_MM, A4_HEIGHT_MM, PAGE_MARGIN_MM
from models.question import Question, OptionItem, OptionType

logger = logging.getLogger(__name__)

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Constants for layout
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

DEFAULT_FONT = "Times New Roman"
DEFAULT_FONT_SIZE = Pt(11)
OPTION_FONT_SIZE = Pt(10.5)
HEADING_FONT_SIZE = Pt(12)
MAX_IMAGE_WIDTH = Inches(2.5)  # Max width for option/figure images
FIGURE_MAX_WIDTH = Inches(4.0)  # Wider allowance for question figures
PAGE_MARGIN = Cm(PAGE_MARGIN_MM / 10.0)

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# LaTeX â†’ plain-text/unicode conversion for DOCX
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

_GREEK_UNICODE = {
    r"\alpha": "\u03B1", r"\beta": "\u03B2", r"\gamma": "\u03B3",
    r"\delta": "\u03B4", r"\epsilon": "\u03B5", r"\zeta": "\u03B6",
    r"\eta": "\u03B7", r"\theta": "\u03B8", r"\mu": "\u03BC",
    r"\nu": "\u03BD", r"\pi": "\u03C0", r"\rho": "\u03C1",
    r"\sigma": "\u03C3", r"\tau": "\u03C4", r"\phi": "\u03C6",
    r"\omega": "\u03C9", r"\Omega": "\u03A9", r"\Delta": "\u0394",
    r"\Sigma": "\u03A3", r"\Gamma": "\u0393", r"\Lambda": "\u039B",
    r"\infty": "\u221E",
}

_SYMBOL_UNICODE = {
    r"\times": "\u00D7", r"\cdot": "\u00B7", r"\pm": "\u00B1",
    r"\leq": "\u2264", r"\geq": "\u2265", r"\neq": "\u2260",
    r"\approx": "\u2248", r"\rightarrow": "\u2192",
    r"\Rightarrow": "\u21D2", r"\leftarrow": "\u2190",
    r"\int": "\u222B", r"\sum": "\u2211",
    r"\sqrt": "\u221A", r"\partial": "\u2202",
    r"\nabla": "\u2207",
    r"\left": "", r"\right": "",
}

# Unicode superscript/subscript digits
_SUP_DIGITS = str.maketrans("0123456789+-=()nixy", "\u2070\u00B9\u00B2\u00B3\u2074\u2075\u2076\u2077\u2078\u2079\u207A\u207B\u207C\u207D\u207E\u207F\u2071\u02E3\u02B8")
_SUB_DIGITS = str.maketrans("0123456789+-=()aeioruvx", "\u2080\u2081\u2082\u2083\u2084\u2085\u2086\u2087\u2088\u2089\u208A\u208B\u208C\u208D\u208E\u2090\u2091\u1D62\u2092\u1D63\u1D64\u1D65\u2093")


def _find_brace_group(s: str, start: int) -> tuple[str, int]:
    """Extract content inside {...} starting at `start`."""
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


def latex_to_unicode(latex: str) -> str:
    """Convert LaTeX math to Unicode plain text (for DOCX runs)."""
    s = latex.strip()

    # Replace Greek/symbols
    for cmd in sorted(list(_GREEK_UNICODE.keys()) + list(_SYMBOL_UNICODE.keys()), key=len, reverse=True):
        repl = _GREEK_UNICODE.get(cmd, _SYMBOL_UNICODE.get(cmd, ""))
        s = s.replace(cmd, repl)

    # Handle \frac{a}{b} â†’ a/b
    s = _convert_frac_unicode(s)

    # Handle subscripts: _{...} or _x
    s = _convert_sub_unicode(s)

    # Handle superscripts: ^{...} or ^x
    s = _convert_sup_unicode(s)

    # Clean braces
    s = s.replace("{", "").replace("}", "")
    s = re.sub(r'\s+', ' ', s).strip()
    return s


def _convert_frac_unicode(s: str) -> str:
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
            result.append(f"{num}/{den}")
        else:
            result.append(s[i])
            i += 1
    return "".join(result)


def _convert_sub_unicode(s: str) -> str:
    result = []
    i = 0
    while i < len(s):
        if s[i] == '_' and i + 1 < len(s):
            content, end = _find_brace_group(s, i + 1)
            translated = content.translate(_SUB_DIGITS)
            result.append(translated)
            i = end
        else:
            result.append(s[i])
            i += 1
    return "".join(result)


def _convert_sup_unicode(s: str) -> str:
    result = []
    i = 0
    while i < len(s):
        if s[i] == '^' and i + 1 < len(s):
            content, end = _find_brace_group(s, i + 1)
            translated = content.translate(_SUP_DIGITS)
            result.append(translated)
            i = end
        else:
            result.append(s[i])
            i += 1
    return "".join(result)


class DocxService:
    """Generates DOCX exam papers from Question objects."""

    def __init__(
        self,
        font_name: str = DEFAULT_FONT,
        font_size_pt: int = 11,
        max_image_width_inches: float = 2.5,
    ):
        self._font_name = font_name
        self._font_size = Pt(font_size_pt)
        self._option_font_size = Pt(font_size_pt - 0.5)
        self._max_img_width = Inches(max_image_width_inches)
        self._fig_max_width = Inches(min(max_image_width_inches * 1.6, 5.0))
        self._page_content_width_dxa = 0  # set during _setup_document

    # â”€â”€ Public API â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def generate(
        self,
        questions: list[Question],
        output_path: Path,
        title: str = "Examination Paper",
        subtitle: str = "",
    ) -> Path:
        doc = Document()
        self._setup_document(doc)
        self._add_header(doc, title, subtitle)

        for idx, question in enumerate(questions):
            q_num = question.number if question.number > 0 else idx + 1
            self._add_question(doc, question, q_num)

        doc.save(str(output_path))
        logger.info("DOCX saved to %s", output_path)
        return output_path

    # â”€â”€ Document setup â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _setup_document(self, doc: Document) -> None:
        for section in doc.sections:
            section.page_width = Cm(A4_WIDTH_MM / 10.0)
            section.page_height = Cm(A4_HEIGHT_MM / 10.0)
            section.orientation = WD_ORIENT.PORTRAIT
            section.top_margin = PAGE_MARGIN
            section.bottom_margin = PAGE_MARGIN
            section.left_margin = PAGE_MARGIN
            section.right_margin = PAGE_MARGIN
            self._add_page_border(section)

            # Calculate content width in DXA (twentieths of a point).
            # In some python-docx versions, subtracting Length objects yields plain int.
            page_width_emu = int(getattr(section.page_width, "emu", section.page_width))
            left_margin_emu = int(getattr(section.left_margin, "emu", section.left_margin))
            right_margin_emu = int(getattr(section.right_margin, "emu", section.right_margin))
            content_width_emu = max(0, page_width_emu - left_margin_emu - right_margin_emu)
            self._page_content_width_dxa = int(content_width_emu * 20 / 914400)

        style = doc.styles["Normal"]
        font = style.font
        font.name = self._font_name
        font.size = self._font_size
        font.color.rgb = RGBColor(0, 0, 0)

        # Set font for all character sets
        rpr = style.element.get_or_add_rPr()
        rFonts = rpr.find(qn("w:rFonts"))
        if rFonts is None:
            rFonts = rpr.makeelement(qn("w:rFonts"), {})
            rpr.append(rFonts)
        rFonts.set(qn("w:eastAsia"), self._font_name)
        rFonts.set(qn("w:cs"), self._font_name)
        rFonts.set(qn("w:hAnsi"), self._font_name)

        pf = style.paragraph_format
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.line_spacing = 1.05

        self._add_compat_mode(doc)

    def _add_header(self, doc: Document, title: str, subtitle: str) -> None:
        heading = doc.add_heading(title, level=1)
        heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
        heading.paragraph_format.space_before = Pt(0)
        heading.paragraph_format.space_after = Pt(6)
        for run in heading.runs:
            run.font.name = self._font_name
            run.font.size = HEADING_FONT_SIZE
            run.font.color.rgb = RGBColor(0, 0, 0)

        if subtitle:
            p_sub = doc.add_paragraph()
            p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run_sub = p_sub.add_run(subtitle)
            run_sub.font.size = Pt(11)
            run_sub.font.name = self._font_name

        rule = doc.add_paragraph("\u2500" * 60)
        rule.alignment = WD_ALIGN_PARAGRAPH.CENTER
        rule.paragraph_format.space_before = Pt(0)
        rule.paragraph_format.space_after = Pt(6)

    # â”€â”€ Question rendering â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _add_question(self, doc: Document, question: Question, num: int) -> None:
        """Render one full question block and keep it together on a page when possible."""
        block_table = doc.add_table(rows=1, cols=1)
        block_table.alignment = WD_TABLE_ALIGNMENT.LEFT
        self._remove_table_borders(block_table)

        # Fix table width to printable content width.
        tbl = block_table._tbl
        tblPr = tbl.tblPr if tbl.tblPr is not None else tbl.makeelement(qn("w:tblPr"), {})
        tblW = OxmlElement("w:tblW")
        tblW.set(qn("w:w"), str(self._page_content_width_dxa))
        tblW.set(qn("w:type"), "dxa")
        tblPr.append(tblW)

        # Keep the full question row on the same page when it fits.
        self._set_row_cant_split(block_table.rows[0])

        cell = block_table.cell(0, 0)
        q_para = cell.paragraphs[0] if cell.paragraphs else cell.add_paragraph()
        q_para.paragraph_format.space_before = Pt(4)
        q_para.paragraph_format.space_after = Pt(0)
        q_para.paragraph_format.line_spacing = 1.05
        q_para.paragraph_format.keep_together = True
        q_para.paragraph_format.keep_with_next = True
        self._add_text_with_latex(q_para, f"{num}. {question.text}")

        # Figures
        fig_width_inches = question.figure_width / 96.0  # px to approx inches
        fig_width = Inches(min(fig_width_inches, 5.0))
        for fig in question.figures:
            if fig.image_path and fig.image_path.exists():
                fig_para = cell.add_paragraph()
                fig_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                fig_para.paragraph_format.space_before = Pt(2)
                fig_para.paragraph_format.space_after = Pt(2)
                fig_para.paragraph_format.keep_together = True
                fig_para.paragraph_format.keep_with_next = bool(fig.caption)
                run = fig_para.add_run()
                run.add_picture(str(fig.image_path), width=fig_width)
                if fig.caption:
                    cap_para = cell.add_paragraph()
                    cap_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    cap_para.paragraph_format.space_before = Pt(0)
                    cap_para.paragraph_format.space_after = Pt(2)
                    cap_para.paragraph_format.keep_together = True
                    cap_para.paragraph_format.keep_with_next = bool(question.options)
                    cap_run = cap_para.add_run(fig.caption)
                    cap_run.italic = True
                    cap_run.font.size = Pt(9)

        # Options (use per-question column count)
        if question.options:
            opt_img_width = Inches(question.option_image_height / 96.0 * 1.5)
            self._add_options_grid(cell, question.options, question.option_columns, opt_img_width)

    def _add_options_grid(
        self, container, options: list[OptionItem],
        cols: int = 2, opt_img_width: Inches = None,
    ) -> None:
        n = len(options)
        cols = min(cols, n)
        rows = math.ceil(n / cols)

        table = container.add_table(rows=rows, cols=cols)
        table.alignment = WD_TABLE_ALIGNMENT.LEFT

        # Set explicit table width
        tbl = table._tbl
        tblPr = tbl.tblPr if tbl.tblPr is not None else tbl.makeelement(qn("w:tblPr"), {})
        tblW = OxmlElement("w:tblW")
        tblW.set(qn("w:w"), str(self._page_content_width_dxa))
        tblW.set(qn("w:type"), "dxa")
        tblPr.append(tblW)

        # Set explicit column widths
        col_width_dxa = self._page_content_width_dxa // cols

        self._remove_table_borders(table)

        for row_i in range(rows):
            self._set_row_cant_split(table.rows[row_i])
            for col_i in range(cols):
                opt_idx = row_i * cols + col_i
                cell = table.cell(row_i, col_i)

                # Set explicit cell width
                tcPr = cell._tc.get_or_add_tcPr()
                tcW = OxmlElement("w:tcW")
                tcW.set(qn("w:w"), str(col_width_dxa))
                tcW.set(qn("w:type"), "dxa")
                tcPr.append(tcW)

                if opt_idx < n:
                    p = cell.paragraphs[0] if cell.paragraphs else cell.add_paragraph()
                    p.paragraph_format.space_before = Pt(0)
                    p.paragraph_format.space_after = Pt(0)
                    p.paragraph_format.line_spacing = 1.0
                    p.paragraph_format.keep_together = True
                    p.paragraph_format.keep_with_next = False
                    self._add_option_content(p, options[opt_idx], opt_idx + 1, opt_img_width)

    def _add_option_content(self, p, option: OptionItem, num: int, opt_img_width=None) -> None:
        label_size = Pt(max(1, self._option_font_size.pt - 1))
        if option.option_type == OptionType.TEXT:
            label_run = p.add_run(f"({num})  ")
            label_run.font.size = label_size
            label_run.font.name = self._font_name
            label_run.bold = False
            self._add_text_with_latex(p, option.text, self._option_font_size)
        elif option.option_type == OptionType.IMAGE and option.image_path:
            label_run = p.add_run(f"({num})  ")
            label_run.font.size = label_size
            label_run.font.name = self._font_name
            label_run.bold = False
            if option.image_path.exists():
                img_run = p.add_run()
                width = opt_img_width or self._max_img_width
                img_run.add_picture(str(option.image_path), width=width)
            else:
                err_run = p.add_run("[Image not found]")
                err_run.font.color.rgb = RGBColor(200, 0, 0)
        else:
            label_run = p.add_run(f"({num})  ")
            label_run.font.size = label_size
            label_run.font.name = self._font_name
            label_run.bold = False
            self._add_text_with_latex(p, option.text, self._option_font_size)

    # â”€â”€ Text helpers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _add_text_with_latex(self, paragraph, text: str, font_size=None) -> None:
        font_size = font_size or self._font_size

        parts = re.split(r"(\$[^$]+\$)", text)
        for part in parts:
            if part.startswith("$") and part.endswith("$"):
                latex_content = part[1:-1]
                unicode_text = latex_to_unicode(latex_content)
                run = paragraph.add_run(f" {unicode_text} ")
                run.font.name = "Cambria Math"
                run.font.size = font_size
                run.italic = True
            else:
                run = paragraph.add_run(part)
                run.font.name = self._font_name
                run.font.size = font_size

    @staticmethod
    def _remove_table_borders(table) -> None:
        tbl = table._tbl
        tblPr = tbl.tblPr if tbl.tblPr is not None else tbl.makeelement(qn("w:tblPr"), {})
        borders = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            element = OxmlElement(f"w:{edge}")
            element.set(qn("w:val"), "none")
            element.set(qn("w:sz"), "0")
            element.set(qn("w:space"), "0")
            element.set(qn("w:color"), "auto")
            borders.append(element)
        tblPr.append(borders)

    @staticmethod
    def _set_row_cant_split(row) -> None:
        """Prevent Word from splitting this table row across pages."""
        tr = row._tr
        trPr = tr.get_or_add_trPr()
        if trPr.find(qn("w:cantSplit")) is None:
            trPr.append(OxmlElement("w:cantSplit"))

    @staticmethod
    def _add_compat_mode(doc: Document) -> None:
        """Add Word compatibility settings for better rendering."""
        settings = doc.settings.element
        compat = settings.find(qn("w:compat"))
        if compat is None:
            compat = OxmlElement("w:compat")
            settings.append(compat)
        cs = OxmlElement("w:compatSetting")
        cs.set(qn("w:name"), "compatibilityMode")
        cs.set(qn("w:uri"), "http://schemas.microsoft.com/office/word")
        cs.set(qn("w:val"), "15")
        compat.append(cs)

    @staticmethod
    def _add_page_border(section) -> None:
        """Add a thin page border to match printed exam paper styling."""
        sect_pr = section._sectPr
        existing = sect_pr.find(qn("w:pgBorders"))
        if existing is not None:
            sect_pr.remove(existing)

        borders = OxmlElement("w:pgBorders")
        borders.set(qn("w:offsetFrom"), "page")

        for edge in ("top", "left", "bottom", "right"):
            element = OxmlElement(f"w:{edge}")
            element.set(qn("w:val"), "single")
            element.set(qn("w:sz"), "6")
            element.set(qn("w:space"), "10")
            element.set(qn("w:color"), "666666")
            borders.append(element)

        sect_pr.append(borders)




