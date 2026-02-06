"""
Settings dialog for configuring API key, model, and export preferences.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPushButton,
    QGroupBox, QDialogButtonBox, QMessageBox,
)

from config import load_settings, save_settings


class SettingsDialog(QDialog):
    """Modal dialog for app settings."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(480)
        self.setModal(True)
        self._settings = load_settings()
        self._setup_ui()
        self._load_values()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(16)

        # ── API Settings ───────────────────────────────────────
        api_group = QGroupBox("Gemini API")
        api_form = QFormLayout(api_group)

        self._api_key_edit = QLineEdit()
        self._api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_key_edit.setPlaceholderText("Enter your Google Gemini API key")
        api_form.addRow("API Key:", self._api_key_edit)

        # Toggle visibility
        show_key_btn = QPushButton("Show")
        show_key_btn.setObjectName("btnSecondary")
        show_key_btn.setFixedWidth(60)
        show_key_btn.setCheckable(True)
        show_key_btn.toggled.connect(
            lambda checked: self._api_key_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        key_row = QHBoxLayout()
        key_row.addWidget(self._api_key_edit)
        key_row.addWidget(show_key_btn)
        # Re-add with custom layout
        api_form.removeRow(0)
        api_form.addRow("API Key:", key_row)

        self._model_combo = QComboBox()
        self._model_combo.setEditable(True)  # Allow custom model names
        self._model_combo.addItems([
            "gemini-2.5-flash",
            "gemini-2.5-pro",
            "gemini-2.0-flash",
            "gemini-2.0-flash-lite",
            "gemini-1.5-flash",
        ])
        api_form.addRow("Model:", self._model_combo)

        layout.addWidget(api_group)

        # ── Export Settings ────────────────────────────────────
        export_group = QGroupBox("DOCX Export")
        export_form = QFormLayout(export_group)

        self._font_combo = QComboBox()
        self._font_combo.addItems([
            "Times New Roman", "Arial", "Calibri", "Cambria", "Georgia",
        ])
        self._font_combo.setEditable(True)
        export_form.addRow("Font:", self._font_combo)

        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(8, 18)
        self._font_size_spin.setSuffix(" pt")
        export_form.addRow("Font Size:", self._font_size_spin)

        self._max_width_spin = QDoubleSpinBox()
        self._max_width_spin.setRange(1.0, 5.0)
        self._max_width_spin.setSingleStep(0.1)
        self._max_width_spin.setSuffix(" in")
        self._max_width_spin.setDecimals(1)
        export_form.addRow("Max Image Width:", self._max_width_spin)

        self._cols_spin = QSpinBox()
        self._cols_spin.setRange(1, 3)
        export_form.addRow("Option Columns:", self._cols_spin)

        layout.addWidget(export_group)

        # ── Dialog buttons ─────────────────────────────────────
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _load_values(self) -> None:
        """Populate fields from settings."""
        self._api_key_edit.setText(self._settings.get("gemini_api_key", ""))
        model = self._settings.get("gemini_model", "gemini-2.5-flash")
        idx = self._model_combo.findText(model)
        if idx >= 0:
            self._model_combo.setCurrentIndex(idx)

        self._font_combo.setCurrentText(
            self._settings.get("font_name", "Times New Roman")
        )
        self._font_size_spin.setValue(self._settings.get("font_size_pt", 11))
        self._max_width_spin.setValue(
            self._settings.get("max_image_width_inches", 2.8)
        )
        self._cols_spin.setValue(self._settings.get("option_columns", 2))

    def _save(self) -> None:
        """Save settings to disk and close."""
        self._settings["gemini_api_key"] = self._api_key_edit.text().strip()
        self._settings["gemini_model"] = self._model_combo.currentText()
        self._settings["font_name"] = self._font_combo.currentText()
        self._settings["font_size_pt"] = self._font_size_spin.value()
        self._settings["max_image_width_inches"] = self._max_width_spin.value()
        self._settings["option_columns"] = self._cols_spin.value()

        save_settings(self._settings)
        self.accept()

    def get_settings(self) -> dict:
        """Return the current settings dict."""
        return self._settings
