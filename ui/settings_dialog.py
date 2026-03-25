"""
Settings dialog for configuring Gemini model.

API key is NOT editable here - it is loaded from ~/.easy_paper/settings.json
(or via environment variable GEMINI_API_KEY).
"""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QVBoxLayout,
)

from config import load_settings, save_settings

_GEMINI_MODELS = [
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite-preview",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-1.5-flash",
]


class SettingsDialog(QDialog):
    """Modal dialog for app settings (Gemini model selection)."""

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

        llm_group = QGroupBox("Gemini")
        llm_form = QFormLayout(llm_group)

        self._model_combo = QComboBox()
        self._model_combo.setEditable(True)
        self._model_combo.addItems(_GEMINI_MODELS)
        llm_form.addRow("Model:", self._model_combo)

        layout.addWidget(llm_group)

        info = QLabel(
            "API key is managed in <b>~/.easy_paper/settings.json</b><br>"
            "or via environment variable <code>GEMINI_API_KEY</code>."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #666; padding: 4px 8px;")
        layout.addWidget(info)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _load_values(self) -> None:
        model = self._settings.get("gemini_model", "gemini-2.5-flash")
        idx = self._model_combo.findText(model)
        if idx >= 0:
            self._model_combo.setCurrentIndex(idx)
        else:
            self._model_combo.setEditText(model)

    def _save(self) -> None:
        model = self._model_combo.currentText().strip()
        self._settings["active_provider"] = "gemini"
        self._settings["gemini_model"] = model

        save_settings(self._settings)
        self.accept()

    def get_settings(self) -> dict:
        """Return the current settings dict (after save)."""
        return self._settings

