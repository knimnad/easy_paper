"""
Easy Paper — Application Entry Point

Launches the PyQt6 desktop application for converting scanned exam
questions into formatted DOCX papers using Google Gemini Vision AI.
"""

import sys
import logging
from pathlib import Path

from PyQt6.QtWidgets import QApplication, QDialog
from PyQt6.QtCore import Qt

from services.license_service import LicenseService
from ui.license_dialog import LicenseDialog
from ui.main_window import MainWindow
from config import APP_NAME, TEMP_DIR


def setup_logging() -> None:
    """Configure application-wide logging."""
    log_dir = Path.home() / ".easy_paper" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "easy_paper.log"

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )
    # Silence all library loggers — only show our app logs
    for name in ("PIL", "urllib3", "google", "matplotlib", "httpx",
                 "httpcore", "tenacity", "groq", "anyio"):
        logging.getLogger(name).setLevel(logging.CRITICAL)


def main() -> None:
    """Application entry point."""
    setup_logging()
    logger = logging.getLogger(__name__)
    logger.info("Starting %s", APP_NAME)

    # Enable high-DPI scaling
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("EasyPaper")

    license_service = LicenseService()
    if license_service.should_enforce():
        license_result = license_service.validate_installed_license()
        if not license_result.is_valid:
            logger.warning("License check failed: %s", license_result.status.value)
            dialog = LicenseDialog(license_service, license_result)
            if dialog.exec() != int(QDialog.DialogCode.Accepted):
                logger.warning("Application closed because activation was not completed.")
                sys.exit(2)

    window = MainWindow()
    window.show()

    exit_code = app.exec()

    # Cleanup temp files
    try:
        for f in TEMP_DIR.glob("*"):
            f.unlink(missing_ok=True)
    except Exception:
        pass

    logger.info("Application exited with code %d", exit_code)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()


