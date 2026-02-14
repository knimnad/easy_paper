"""
Drag-and-drop image upload zone widget.

Accepts image files via drag-and-drop, file browser dialog,
or clipboard paste (Ctrl+V). Just click on the zone and paste.
Emits a signal with the file path when an image is uploaded.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtGui import (
    QDragEnterEvent, QDropEvent, QPixmap, QFont,
    QKeyEvent, QKeySequence, QMouseEvent,
)
from PyQt6.QtWidgets import (
    QFrame, QVBoxLayout, QLabel, QPushButton, QFileDialog,
)

from ui.clipboard_utils import clipboard_has_image, save_clipboard_image

SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".webp"}


class DropZone(QFrame):
    """
    A drag-and-drop zone for uploading scanned question images.

    Signals:
        image_dropped(str): Emitted with the file path of the uploaded image.
    """

    image_dropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(200)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(12)

        # Icon / emoji label
        self._icon_label = QLabel("\U0001f4e4")  # 📤
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_font = QFont()
        icon_font.setPointSize(36)
        self._icon_label.setFont(icon_font)
        layout.addWidget(self._icon_label)

        # Instruction text
        self._text_label = QLabel(
            "Drag & drop, Browse, or click here and Ctrl+V to paste"
        )
        self._text_label.setObjectName("subheading")
        self._text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._text_label.setWordWrap(True)
        layout.addWidget(self._text_label)

        self._hint_label = QLabel("Supports PNG, JPG, BMP, TIFF, WebP — or paste from Snipping Tool / screenshot")
        self._hint_label.setObjectName("muted")
        self._hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint_label.setWordWrap(True)
        layout.addWidget(self._hint_label)

        # Browse button
        self._browse_btn = QPushButton("Browse Files")
        self._browse_btn.setObjectName("btnSecondary")
        self._browse_btn.setFixedWidth(160)
        self._browse_btn.clicked.connect(self._open_file_dialog)
        layout.addWidget(self._browse_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        # Preview thumbnail (hidden by default)
        self._preview = QLabel()
        self._preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview.setVisible(False)
        self._preview.setMaximumHeight(120)
        layout.addWidget(self._preview)

        self._filename_label = QLabel()
        self._filename_label.setObjectName("muted")
        self._filename_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._filename_label.setVisible(False)
        layout.addWidget(self._filename_label)

    # ── Click to focus + Ctrl+V paste ─────────────────────────

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Grab focus when the zone is clicked (so Ctrl+V works)."""
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Handle Ctrl+V to paste an image from clipboard."""
        if event.matches(QKeySequence.StandardKey.Paste):
            self._paste_from_clipboard()
            event.accept()
            return
        super().keyPressEvent(event)

    def _paste_from_clipboard(self) -> None:
        """Save clipboard image to temp file and emit it."""
        if not clipboard_has_image():
            return
        saved = save_clipboard_image(prefix="scan")
        if saved and saved.exists():
            self._handle_file(str(saved))

    # ── Drag and Drop ──────────────────────────────────────────

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if Path(url.toLocalFile()).suffix.lower() in SUPPORTED_EXTENSIONS:
                    event.acceptProposedAction()
                    self.setObjectName("dropZoneActive")
                    self.style().unpolish(self)
                    self.style().polish(self)
                    return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.setObjectName("dropZone")
        self.style().unpolish(self)
        self.style().polish(self)

    def dropEvent(self, event: QDropEvent) -> None:
        self.setObjectName("dropZone")
        self.style().unpolish(self)
        self.style().polish(self)

        for url in event.mimeData().urls():
            file_path = url.toLocalFile()
            if Path(file_path).suffix.lower() in SUPPORTED_EXTENSIONS:
                self._handle_file(file_path)
                event.acceptProposedAction()
                return
        event.ignore()

    # ── File dialog ────────────────────────────────────────────

    def _open_file_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Question Image",
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.tiff *.tif *.webp);;All Files (*)",
        )
        if path:
            self._handle_file(path)

    # ── Handle uploaded file ───────────────────────────────────

    def _handle_file(self, file_path: str) -> None:
        """Show preview and emit signal."""
        p = Path(file_path)

        # Update preview thumbnail
        pixmap = QPixmap(file_path)
        if not pixmap.isNull():
            scaled = pixmap.scaledToHeight(
                100, Qt.TransformationMode.SmoothTransformation
            )
            self._preview.setPixmap(scaled)
            self._preview.setVisible(True)

        self._filename_label.setText(p.name)
        self._filename_label.setVisible(True)

        self.image_dropped.emit(file_path)

    def reset(self) -> None:
        """Clear the preview and reset the drop zone."""
        self._preview.setVisible(False)
        self._filename_label.setVisible(False)
        self._filename_label.setText("")
