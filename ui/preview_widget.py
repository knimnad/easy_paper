"""
Live preview widget showing the extracted question and options.

Displays question text, options (text or image), and figures in a
read-only rich-text panel that mimics the final DOCX layout.
"""

from __future__ import annotations

import html
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QTextBrowser, QScrollArea, QFrame,
)

from models.question import Question, OptionType


class PreviewWidget(QWidget):
    """Read-only rich preview of a question's contents."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        header = QLabel("Preview")
        header.setObjectName("subheading")
        layout.addWidget(header)

        self._browser = QTextBrowser()
        self._browser.setReadOnly(True)
        self._browser.setOpenExternalLinks(False)
        self._browser.setFont(QFont("Segoe UI", 11))
        layout.addWidget(self._browser)

    # ── Public API ─────────────────────────────────────────────

    def show_question(self, question: Question) -> None:
        """Render a Question as styled HTML in the preview."""
        html_content = self._build_html(question)
        self._browser.setHtml(html_content)

    def clear(self) -> None:
        """Clear the preview."""
        self._browser.clear()

    # ── HTML builder ───────────────────────────────────────────

    def _build_html(self, q: Question) -> str:
        """Build an HTML representation of the question for QTextBrowser."""
        parts = []
        parts.append(
            '<div style="font-family: Segoe UI, Arial; font-size: 13px; '
            'padding: 8px;">'
        )

        # Question number and text
        num = q.number if q.number > 0 else "?"
        q_text = self._format_latex(html.escape(q.text))
        parts.append(
            f'<p style="font-size: 14px; margin-bottom: 8px;">'
            f'<b>{num}.</b> {q_text}</p>'
        )

        # Figures
        for fig in q.figures:
            if fig.image_path and fig.image_path.exists():
                img_uri = fig.image_path.as_uri() if hasattr(fig.image_path, 'as_uri') else fig.image_path.as_posix()
                # Use file:/// protocol for local images
                file_url = "file:///" + str(fig.image_path).replace("\\", "/")
                parts.append(
                    f'<p style="text-align: center;">'
                    f'<img src="{file_url}" style="max-width: 90%;" />'
                    f'</p>'
                )
                if fig.caption:
                    parts.append(
                        f'<p style="text-align: center; font-style: italic; '
                        f'font-size: 11px; color: #666;">{html.escape(fig.caption)}</p>'
                    )

        # Options in a table (2-column)
        if q.options:
            parts.append(
                '<table style="width: 100%; border-collapse: collapse; '
                'margin-top: 6px;" cellpadding="4">'
            )
            cols = 2
            for i in range(0, len(q.options), cols):
                parts.append("<tr>")
                for j in range(cols):
                    idx = i + j
                    if idx < len(q.options):
                        opt = q.options[idx]
                        cell_html = self._render_option(opt)
                        parts.append(
                            f'<td style="vertical-align: top; padding: 4px 8px;">'
                            f'{cell_html}</td>'
                        )
                    else:
                        parts.append("<td></td>")
                parts.append("</tr>")
            parts.append("</table>")

        parts.append("</div>")
        return "\n".join(parts)

    def _render_option(self, opt) -> str:
        """Render a single option as HTML."""
        label = html.escape(opt.label)
        if opt.option_type == OptionType.IMAGE and opt.image_path and opt.image_path.exists():
            file_url = "file:///" + str(opt.image_path).replace("\\", "/")
            return (
                f'<b>{label}.</b> '
                f'<img src="{file_url}" style="max-width: 200px; '
                f'vertical-align: middle;" />'
            )
        else:
            text = self._format_latex(html.escape(opt.text))
            return f"<b>{label}.</b> {text}"

    @staticmethod
    def _format_latex(text: str) -> str:
        """
        Highlight LaTeX segments with a distinct style.
        Replaces $...$ with styled <span> tags for visibility.
        """
        import re
        def _replace(m):
            content = m.group(1)
            return (
                f'<span style="font-family: Cambria Math, serif; '
                f'font-style: italic; color: #2563eb;">{content}</span>'
            )
        return re.sub(r"\$([^$]+)\$", _replace, text)
