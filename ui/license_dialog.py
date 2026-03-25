"""License activation dialog for offline one-device licensing."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QLabel,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QFileDialog,
)

from services.license_service import LicenseService, ValidationResult, LicenseStatus


class LicenseDialog(QDialog):
    """Shows device ID and imports a signed license file."""

    def __init__(
        self,
        service: LicenseService,
        initial_result: ValidationResult,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._initial_result = initial_result
        self._setup_ui()
        self._set_status(initial_result)

    def _setup_ui(self) -> None:
        self.setWindowTitle("Easy Paper - Activation Required")
        self.setModal(True)
        self.setMinimumWidth(640)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        title = QLabel("License Activation")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        layout.addWidget(title)

        subtitle = QLabel(
            "This copy of Easy Paper requires a valid offline license file "
            "for this device."
        )
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        device_row = QHBoxLayout()
        device_row.setSpacing(8)
        device_row.addWidget(QLabel("Device ID:"))

        self._device_id_edit = QLineEdit(self._service.get_device_id())
        self._device_id_edit.setReadOnly(True)
        self._device_id_edit.setMinimumWidth(360)
        device_row.addWidget(self._device_id_edit, stretch=1)

        copy_btn = QPushButton("Copy Device ID")
        copy_btn.clicked.connect(self._on_copy_device_id)
        device_row.addWidget(copy_btn)

        layout.addLayout(device_row)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        self._status_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(self._status_label)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addStretch()

        import_btn = QPushButton("Import License File")
        import_btn.clicked.connect(self._on_import_license)
        actions.addWidget(import_btn)

        close_btn = QPushButton("Exit")
        close_btn.setObjectName("btnDanger")
        close_btn.clicked.connect(self.reject)
        actions.addWidget(close_btn)

        layout.addLayout(actions)

    def _on_copy_device_id(self) -> None:
        QGuiApplication.clipboard().setText(self._service.get_device_id())
        self._status_label.setStyleSheet("color: #0f766e;")
        self._status_label.setText("Device ID copied. Send this ID to receive your license file.")

    def _on_import_license(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select License File",
            str(Path.home()),
            "License Files (*.json *.license);;All Files (*)",
        )
        if not path:
            return

        result = self._service.install_license_file(Path(path))
        self._set_status(result)
        if result.is_valid:
            self.accept()

    def _set_status(self, result: ValidationResult) -> None:
        if result.status == LicenseStatus.VALID:
            color = "#166534"
        elif result.status == LicenseStatus.DISABLED:
            color = "#475569"
        else:
            color = "#b91c1c"

        self._status_label.setStyleSheet(f"color: {color};")
        self._status_label.setText(result.message)
