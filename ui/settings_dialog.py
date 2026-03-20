"""
Settings dialog for configuring LLM provider and model.

API keys are NOT editable here — they live in ~/.easy_paper/settings.json
(or via environment variables GEMINI_API_KEY / GROQ_API_KEY).
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QLabel,
    QComboBox, QGroupBox, QDialogButtonBox,
)

from config import load_settings, save_settings

# Models offered per provider
_GEMINI_MODELS = [
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite-preview",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-1.5-flash",
]

_GROQ_MODELS = [
    "meta-llama/llama-4-scout-17b-16e-instruct",
    "meta-llama/llama-4-maverick-17b-128e-instruct",
]

_PROVIDER_MODELS = {
    "gemini": _GEMINI_MODELS,
    "groq": _GROQ_MODELS,
}


class SettingsDialog(QDialog):
    """Modal dialog for app settings (provider + model selection)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(480)
        self.setModal(True)
        self._settings = load_settings()
        self._setup_ui()
        self._load_values()

    # ── UI setup ──────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(16)

        # ── LLM Provider group ────────────────────────────────────
        llm_group = QGroupBox("LLM Provider")
        llm_form = QFormLayout(llm_group)

        # Provider combo
        self._provider_combo = QComboBox()
        self._provider_combo.addItem("Gemini", "gemini")
        self._provider_combo.addItem("Groq", "groq")
        self._provider_combo.currentIndexChanged.connect(
            self._on_provider_changed
        )
        llm_form.addRow("Provider:", self._provider_combo)

        # Model combo (editable so users can type custom model names)
        self._model_combo = QComboBox()
        self._model_combo.setEditable(True)
        llm_form.addRow("Model:", self._model_combo)

        layout.addWidget(llm_group)

        # ── Info label ────────────────────────────────────────────
        info = QLabel(
            "API keys are managed in  <b>~/.easy_paper/settings.json</b><br>"
            "or via environment variables "
            "<code>GEMINI_API_KEY</code> / <code>GROQ_API_KEY</code>."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #666; padding: 4px 8px;")
        layout.addWidget(info)

        # ── Dialog buttons ────────────────────────────────────────
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    # ── Value loading / saving ────────────────────────────────────

    def _load_values(self) -> None:
        """Populate fields from current settings."""
        provider = self._settings.get("active_provider", "gemini")
        idx = self._provider_combo.findData(provider)
        if idx >= 0:
            self._provider_combo.setCurrentIndex(idx)
        else:
            self._provider_combo.setCurrentIndex(0)

        # _on_provider_changed will populate the model list;
        # we trigger it explicitly to set the right model afterwards.
        self._on_provider_changed()

        # Now set the saved model
        if provider == "groq":
            model = self._settings.get(
                "groq_model",
                "meta-llama/llama-4-scout-17b-16e-instruct",
            )
        else:
            model = self._settings.get("gemini_model", "gemini-2.5-flash")

        model_idx = self._model_combo.findText(model)
        if model_idx >= 0:
            self._model_combo.setCurrentIndex(model_idx)
        else:
            # Custom model name — just set it as text
            self._model_combo.setEditText(model)

    def _on_provider_changed(self) -> None:
        """Repopulate the model combo when the provider changes."""
        provider = self._provider_combo.currentData() or "gemini"
        models = _PROVIDER_MODELS.get(provider, _GEMINI_MODELS)

        self._model_combo.blockSignals(True)
        self._model_combo.clear()
        self._model_combo.addItems(models)
        self._model_combo.blockSignals(False)

    def _save(self) -> None:
        """Save settings to disk and close."""
        provider = self._provider_combo.currentData() or "gemini"
        model = self._model_combo.currentText().strip()

        self._settings["active_provider"] = provider

        # Persist the model under the correct provider key
        if provider == "groq":
            self._settings["groq_model"] = model
        else:
            self._settings["gemini_model"] = model

        save_settings(self._settings)
        self.accept()

    def get_settings(self) -> dict:
        """Return the current settings dict (after save)."""
        return self._settings
