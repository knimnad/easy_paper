"""
DOCX generation service.

Builds a professional exam paper document from a list of Question objects
using python-docx. Supports text with inline LaTeX markers, image-based
options, embedded figures, and a compact 2-column option layout.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

from models.question import Question, OptionItem, OptionType

logger = logging.getLogger(__name__)

# ────────────────────────────────────────────────────────────────────
# Constants for layout
# ────────────────────────────────────────────────────────────────────

DEFAULT_FONT = "Times New Roman"
DEFAULT_FONT_SIZE = Pt(11)
OPTION_FONT_SIZE = Pt(10.5)
HEADING_FONT_SIZE = Pt(14)
MAX_IMAGE_WIDTH = Inches(2.5)  # Max width for option/figure images
FIGURE_MAX_WIDTH = Inches(4.0)  # Wider allowance for question figures
PAGE_MARGIN = Cm(1.5)


class DocxService:
    """Generates DOCX exam papers from Question objects."""

    def __init__(
        self,
        font_name: str = DEFAULT_FONT,
        font_size_pt: int = 11,
        max_image_width_inches: float = 2.5,
        option_columns: int = 2,
    ):
        self._font_name = font_name
        self._font_size = Pt(font_size_pt)
        self._option_font_size = Pt(font_size_pt - 0.5)
        self._max_img_width = Inches(max_image_width_inches)
        self._fig_max_width = Inches(min(max_image_width_inches * 1.6, 5.0))
        self._option_cols = option_columns

    # ── Public API ─────────────────────────────────────────────────

    def generate(
        self,
        questions: list[Question],
        output_path: Path,
        title: str = "Examination Paper",
        subtitle: str = "",
    ) -> Path:
        """
        Generate a DOCX file from a list of questions.

        Args:
            questions: Ordered list of Question objects.
            output_path: Where to save the .docx file.
            title: Paper title at the top.
            subtitle: Optional subtitle (e.g. course name, date).

        Returns:
            The output_path for convenience.
        """
        doc = Document()
        self._setup_document(doc)
        self._add_header(doc, title, subtitle)

        for idx, question in enumerate(questions):
            q_num = question.number if question.number > 0 else idx + 1
            self._add_question(doc, question, q_num)

        doc.save(str(output_path))
        logger.info("DOCX saved to %s", output_path)
        return output_path

    # ── Document setup ─────────────────────────────────────────────

    def _setup_document(self, doc: Document) -> None:
        """Set page margins and default font."""
        for section in doc.sections:
            section.top_margin = PAGE_MARGIN
            section.bottom_margin = PAGE_MARGIN
            section.left_margin = Cm(2.0)
            section.right_margin = Cm(2.0)

        style = doc.styles["Normal"]
        font = style.font
        font.name = self._font_name
        font.size = self._font_size
        font.color.rgb = RGBColor(0, 0, 0)

        # Set East-Asian font fallback (for equation compatibility)
        rpr = style.element.get_or_add_rPr()
        rFonts = rpr.find(qn("w:rFonts"))
        if rFonts is None:
            rFonts = rpr.makeelement(qn("w:rFonts"), {})
            rpr.append(rFonts)
        rFonts.set(qn("w:eastAsia"), self._font_name)

        # Tighten paragraph spacing globally
        pf = style.paragraph_format
        pf.space_before = Pt(2)
        pf.space_after = Pt(2)
        pf.line_spacing = 1.15

    def _add_header(self, doc: Document, title: str, subtitle: str) -> None:
        """Add paper title and optional subtitle."""
        p_title = doc.add_paragraph()
        p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p_title.add_run(title)
        run.bold = True
        run.font.size = HEADING_FONT_SIZE
        run.font.name = self._font_name

        if subtitle:
            p_sub = doc.add_paragraph()
            p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run_sub = p_sub.add_run(subtitle)
            run_sub.font.size = Pt(11)
            run_sub.font.name = self._font_name

        # Divider line
        doc.add_paragraph("─" * 70).alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ── Question rendering ─────────────────────────────────────────

    def _add_question(self, doc: Document, question: Question, num: int) -> None:
        """Render a single question with options and figures."""
        # Question text
        q_para = doc.add_paragraph()
        q_para.paragraph_format.space_before = Pt(8)
        self._add_text_with_latex(q_para, f"{num}. {question.text}")

        # Figures (before options)
        for fig in question.figures:
            if fig.image_path and fig.image_path.exists():
                fig_para = doc.add_paragraph()
                fig_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                run = fig_para.add_run()
                run.add_picture(str(fig.image_path), width=self._fig_max_width)
                if fig.caption:
                    cap_para = doc.add_paragraph()
                    cap_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    cap_run = cap_para.add_run(fig.caption)
                    cap_run.italic = True
                    cap_run.font.size = Pt(9)

        # Options — 2-column table for space efficiency
        if question.options:
            self._add_options_table(doc, question.options)

    def _add_options_table(self, doc: Document, options: list[OptionItem]) -> None:
        """
        Render options in a borderless 2-column table.
        Each row holds 2 options side by side to save space.
        """
        cols = self._option_cols
        rows_needed = (len(options) + cols - 1) // cols
        table = doc.add_table(rows=rows_needed, cols=cols)
        table.alignment = WD_TABLE_ALIGNMENT.LEFT

        # Remove all borders
        self._remove_table_borders(table)

        for idx, option in enumerate(options):
            row_idx = idx // cols
            col_idx = idx % cols
            cell = table.cell(row_idx, col_idx)

            # Clear default paragraph
            if cell.paragraphs:
                p = cell.paragraphs[0]
            else:
                p = cell.add_paragraph()

            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)

            if option.option_type == OptionType.TEXT:
                self._add_text_with_latex(
                    p, f"{option.label}. {option.text}", self._option_font_size
                )
            elif option.option_type == OptionType.IMAGE and option.image_path:
                # Label run
                label_run = p.add_run(f"{option.label}. ")
                label_run.font.size = self._option_font_size
                label_run.font.name = self._font_name
                # Image run
                if option.image_path.exists():
                    img_run = p.add_run()
                    img_run.add_picture(
                        str(option.image_path), width=self._max_img_width
                    )
                else:
                    err_run = p.add_run("[Image not found]")
                    err_run.font.color.rgb = RGBColor(200, 0, 0)
            else:
                # Fallback: just text
                self._add_text_with_latex(
                    p, f"{option.label}. {option.text}", self._option_font_size
                )

    # ── Text helpers ───────────────────────────────────────────────

    def _add_text_with_latex(self, paragraph, text: str, font_size=None) -> None:
        """
        Add text to a paragraph, highlighting LaTeX segments.

        Inline LaTeX ($...$) is rendered in italic+bold as a visual marker.
        In a future version this could be converted to OMML via Pandoc.
        """
        font_size = font_size or self._font_size

        # Split on LaTeX delimiters: $...$
        parts = re.split(r"(\$[^$]+\$)", text)
        for part in parts:
            if part.startswith("$") and part.endswith("$"):
                # LaTeX math segment
                latex_content = part[1:-1]  # strip $ delimiters
                run = paragraph.add_run(f" {latex_content} ")
                run.font.name = "Cambria Math"
                run.font.size = font_size
                run.italic = True
            else:
                run = paragraph.add_run(part)
                run.font.name = self._font_name
                run.font.size = font_size

    @staticmethod
    def _remove_table_borders(table) -> None:
        """Remove all borders from a table (makes it invisible)."""
        tbl = table._tbl
        tblPr = tbl.tblPr if tbl.tblPr is not None else tbl.makeelement(
            qn("w:tblPr"), {}
        )
        borders = tblPr.makeelement(qn("w:tblBorders"), {})
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            element = borders.makeelement(
                qn(f"w:{edge}"),
                {
                    qn("w:val"): "none",
                    qn("w:sz"): "0",
                    qn("w:space"): "0",
                    qn("w:color"): "auto",
                },
            )
            borders.append(element)
        tblPr.append(borders)
