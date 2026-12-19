import sys

from PySide6.QtWidgets import QApplication, QMainWindow

from companion.config import APP_NAME


def main() -> int:
    app = QApplication(sys.argv)
    window = QMainWindow()
    window.setWindowTitle(APP_NAME)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
