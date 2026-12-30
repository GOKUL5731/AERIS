"""Open the private portfolio report without restarting the Windows host."""
from PySide6.QtWidgets import QApplication, QMessageBox
from backend.portfolio_visits import report

if __name__ == "__main__":
    app = QApplication([])
    QMessageBox.information(None, "Aeris · Portfolio", report())
