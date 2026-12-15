import sys
import time
import threading
import os
import json
import logging
import subprocess
from datetime import datetime

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QTextEdit, QPushButton, QSpinBox, QSlider, QGroupBox,
    QCheckBox, QSizePolicy, QComboBox, QShortcut
)
from PyQt5.QtCore import Qt, pyqtSignal, QObject, QPoint
from PyQt5.QtGui import (
    QFont, QIcon, QKeySequence, QPixmap, QPainter, QColor, QPolygon
)
import pyautogui
import code_sol
import keys
import plain_text_sol
import tags


# Shown in the title bar, and checked against the release tag by the build
# workflow: bump this in the release commit, then tag it vMAJOR.MINOR.PATCH.
VERSION = "2.5.0"


class Signals(QObject):
    countdown_update = pyqtSignal(int)
    typing_finished = pyqtSignal()
    status_update = pyqtSignal(str)
    keys_used = pyqtSignal(str)


def resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)


class AutoTyper(QMainWindow):
    PLAIN_TEXT = "Plain Text"

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Auto Typer v{VERSION}")
        self.setWindowIcon(QIcon(resource_path("icon.ico")))
        self.resize(1000, 750)

        self.setup_logging()
        self.recent_keys = self.load_recent_keys()
        self.init_ui()

        self.signals = Signals()
        self.signals.countdown_update.connect(self.update_countdown)
        self.signals.typing_finished.connect(self.on_typing_finished)
        self.signals.status_update.connect(self.update_status)
        self.signals.keys_used.connect(self.on_keys_used)

        self.stop_flag = False
        self.typing_thread = None
        self.current_line = 0
        self.keys_settled = False
        self.failsafe_hit = False
        pyautogui.FAILSAFE = True

    def setup_logging(self):
        self.log_dir = os.path.join(os.path.expanduser("~"), "AutoTyper_Logs")
        os.makedirs(self.log_dir, exist_ok=True)
        log_file = os.path.join(self.log_dir, f"autotyper_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[logging.FileHandler(log_file, encoding='utf-8')]
        )
        self.logger = logging.getLogger(__name__)
        self.logger.info("AutoTyper started")

    def log(self, msg):
        if self.detailed_logging.isChecked():
            self.logger.info(msg)

    def report(self, msg):
        self.signals.status_update.emit(msg)

    def report_line(self, number):
        self.current_line = number
        self.signals.status_update.emit(f"Executing line {number}...")

    def report_wait(self, seconds):
        unit = "second" if seconds == 1 else "seconds"
        self.signals.status_update.emit(
            f"Executing line {self.current_line}... "
            f"Waiting for {seconds} {unit}..."
        )

    def remember_keys(self, label):
        self.signals.keys_used.emit(label)

    def recent_keys_path(self):
        base = (
            os.environ.get("LOCALAPPDATA")
            or os.environ.get("APPDATA")
            or os.path.expanduser("~")
        )
        folder = os.path.join(base, "AutoTyper")
        os.makedirs(folder, exist_ok=True)
        return os.path.join(folder, "recent_keys.json")

    def load_recent_keys(self):
        try:
            with open(self.recent_keys_path(), encoding="utf-8") as handle:
                saved = json.load(handle)
            keys = [str(key) for key in saved if str(key).strip()]
            if keys:
                return keys[:tags.MAX_RECENT_KEYS]
        except (OSError, ValueError, TypeError):
            pass
        return list(tags.DEFAULT_RECENT_KEYS)

    def make_arrow_image(self, color):
        # Qt ignores width/height on ::down-arrow, so a CSS border triangle
        # renders as a rectangle. A real image is the only reliable arrow.
        try:
            folder = os.path.dirname(self.recent_keys_path())
            path = os.path.join(folder, f"arrow_{color.lstrip('#')}.png")
            pixmap = QPixmap(14, 9)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(color))
            painter.drawPolygon(
                QPolygon([QPoint(1, 2), QPoint(13, 2), QPoint(7, 8)])
            )
            painter.end()
            if pixmap.save(path, "PNG"):
                return path.replace("\\", "/")
        except OSError as error:
            self.logger.warning(f"Could not draw the dropdown arrow: {error}")
        return ""

    def make_spin_arrow(self, direction, color):
        # Styling QSpinBox's buttons throws away the arrows Qt would have drawn,
        # and a CSS border triangle renders as a rectangle inside a subcontrol,
        # so the arrows have to be real images too.
        try:
            folder = os.path.dirname(self.recent_keys_path())
            path = os.path.join(folder, f"spin_{direction}_{color.lstrip('#')}.png")
            pixmap = QPixmap(9, 6)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(color))
            if direction == "up":
                corners = [QPoint(0, 5), QPoint(8, 5), QPoint(4, 0)]
            else:
                corners = [QPoint(0, 0), QPoint(8, 0), QPoint(4, 5)]
            painter.drawPolygon(QPolygon(corners))
            painter.end()
            if pixmap.save(path, "PNG"):
                return path.replace("\\", "/")
        except OSError as error:
            self.logger.warning(f"Could not draw the spin box arrow: {error}")
        return ""

    def save_recent_keys(self):
        try:
            with open(self.recent_keys_path(), "w", encoding="utf-8") as handle:
                json.dump(self.recent_keys, handle, indent=2)
        except OSError as error:
            self.logger.warning(f"Could not save recent keys: {error}")

    def open_logs_folder(self):
        if sys.platform == 'win32':
            os.startfile(self.log_dir)
        elif sys.platform == 'darwin':
            subprocess.run(['open', self.log_dir])
        else:
            subprocess.run(['xdg-open', self.log_dir])

    def init_ui(self):
        self.apply_stylesheet()
        self.build_layout()

    def apply_stylesheet(self):
        style = """
            QMainWindow { background-color: #1e1e2e; }
            QLabel {
                color: #cdd6f4;
                font-family: 'Segoe UI', sans-serif;
            }
            QTextEdit {
                background-color: #181825;
                color: #cdd6f4;
                border: 2px solid #313244;
                border-radius: 12px;
                font-family: 'Consolas', monospace;
                font-size: 15px;
                padding: 12px;
            }
            QGroupBox {
                border: 2px solid #313244;
                border-radius: 12px;
                background-color: #1e1e2e;
                margin-top: 8px;
                padding: 8px;
                font-weight: bold;
                color: #cba6f7;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 15px;
                padding: 0 10px;
                color: #cba6f7;
            }
            QComboBox {
                background-color: #181825;
                color: #cdd6f4;
                border: 2px solid #313244;
                border-radius: 8px;
                padding: 4px 6px;
                min-width: 90px;
                max-height: 30px;
            }
            QComboBox:disabled {
                color: #6c7086;
                border: 2px solid #262637;
            }
            QSpinBox {
                background-color: #181825;
                color: #cdd6f4;
                border: 2px solid #313244;
                border-radius: 8px;
                padding: 4px 24px 4px 8px;
                min-width: 90px;
                min-height: 22px;
            }
            QSpinBox:focus { border: 2px solid #89b4fa; }
            QSpinBox::up-button {
                subcontrol-origin: border;
                subcontrol-position: top right;
                background-color: #313244;
                border: none;
                border-top-right-radius: 6px;
                width: 20px;
                margin: 2px 2px 0 0;
            }
            QSpinBox::down-button {
                subcontrol-origin: border;
                subcontrol-position: bottom right;
                background-color: #313244;
                border: none;
                border-bottom-right-radius: 6px;
                width: 20px;
                margin: 0 2px 2px 0;
            }
            QSpinBox::up-button:hover, QSpinBox::down-button:hover {
                background-color: #45475a;
            }
            QSpinBox::up-button:pressed, QSpinBox::down-button:pressed {
                background-color: #585b70;
            }
            QSpinBox::up-arrow { __SPIN_UP__ }
            QSpinBox::down-arrow { __SPIN_DOWN__ }
            QSpinBox::up-arrow:hover { __SPIN_UP_HOVER__ }
            QSpinBox::down-arrow:hover { __SPIN_DOWN_HOVER__ }
            QComboBox::drop-down {
                border: none;
                width: 22px;
            }
            QComboBox::down-arrow {
                __ARROW_IMAGE__
                margin-right: 8px;
            }
            QComboBox::down-arrow:hover {
                __ARROW_HOVER__
            }
            QComboBox QAbstractItemView {
                background-color: #181825;
                color: #cdd6f4;
                selection-background-color: #45475a;
                max-height: 150px;
                min-height: 30px;
            }
            QSlider::groove:horizontal {
                background: #313244;
                height: 6px;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background: #89b4fa;
                border: 2px solid #cdd6f4;
                width: 16px;
                margin: -5px 0;
                border-radius: 8px;
            }
            QPushButton {
                border-radius: 10px;
                padding: 12px;
                font-weight: bold;
                font-size: 14px;
                color: #1e1e2e;
            }
            QPushButton#startBtn {
                background-color: #89b4fa;
            }
            QPushButton#startBtn:hover {
                background-color: #b4befe;
            }
            QPushButton#startBtn:pressed {
                background-color: #74c7ec;
            }
            QPushButton#startBtn:disabled {
                background-color: #45475a;
                color: #9399b2;
            }
            QPushButton#stopBtn {
                background-color: #f38ba8;
            }
            QPushButton#stopBtn:hover {
                background-color: #eba0ac;
            }
            QPushButton#stopBtn:pressed {
                background-color: #f5c2e7;
            }
            QPushButton#stopBtn:disabled {
                background-color: #45475a;
                color: #9399b2;
            }
            QPushButton#logBtn {
                background-color: #a6e3a1;
                color: #1e1e2e;
                padding: 6px 14px;
                font-size: 12px;
                border-radius: 8px;
            }
            QPushButton#logBtn:hover {
                background-color: #b4f0b0;
            }
            QPushButton#clearBtn {
                background-color: #313244;
                color: #cdd6f4;
                padding: 6px 14px;
                font-size: 12px;
                font-weight: normal;
                border-radius: 8px;
            }
            QPushButton#clearBtn:hover {
                background-color: #45475a;
                color: #89b4fa;
            }
            QPushButton#tagBtn {
                background-color: #cba6f7;
                color: #1e1e2e;
                padding: 6px 12px;
                font-family: 'Consolas', monospace;
                font-size: 12px;
                border-radius: 8px;
            }
            QPushButton#tagBtn:hover {
                background-color: #ddb6fc;
            }
            QPushButton#keyChip {
                background-color: #313244;
                color: #cdd6f4;
                padding: 6px 10px;
                font-size: 12px;
                font-weight: normal;
                border-radius: 8px;
            }
            QPushButton#keyChip:hover {
                background-color: #45475a;
                color: #89b4fa;
            }
            QCheckBox {
                color: #cdd6f4;
                font-size: 12px;
                spacing: 8px;
            }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 2px solid #585b70;
                background-color: #181825;
            }
            QCheckBox::indicator:checked {
                background-color: #89b4fa;
                border: 2px solid #89b4fa;
            }
            QCheckBox::indicator:hover {
                border: 2px solid #89b4fa;
            }
        """

        arrow = self.make_arrow_image("#cdd6f4")
        arrow_hover = self.make_arrow_image("#89b4fa")
        fallback = (
            "image: none;"
            "border-left: 5px solid transparent;"
            "border-right: 5px solid transparent;"
            "border-top: 6px solid %s;"
        )
        style = style.replace(
            "__ARROW_IMAGE__",
            f"image: url({arrow});" if arrow else fallback % "#cdd6f4",
        )
        style = style.replace(
            "__ARROW_HOVER__",
            f"image: url({arrow_hover});" if arrow_hover else fallback % "#89b4fa",
        )
        for marker, direction, color in (
            ("__SPIN_UP__", "up", "#cdd6f4"),
            ("__SPIN_DOWN__", "down", "#cdd6f4"),
            ("__SPIN_UP_HOVER__", "up", "#89b4fa"),
            ("__SPIN_DOWN_HOVER__", "down", "#89b4fa"),
        ):
            path = self.make_spin_arrow(direction, color)
            # With no image Qt falls back to its own arrow, which still reads fine.
            style = style.replace(marker, f'image: url("{path}");' if path else "")
        self.setStyleSheet(style)

    def build_layout(self):
        central = QWidget()
        self.setCentralWidget(central)
        main = QVBoxLayout(central)
        main.setContentsMargins(20, 15, 20, 15)
        main.setSpacing(12)

        title = QLabel("Auto Typer")
        title.setFont(QFont("Segoe UI", 24, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("color: #cba6f7;")
        main.addWidget(title)

        subtitle = QLabel("Smart Code Typing with VS Code Integration")
        subtitle.setFont(QFont("Segoe UI", 11))
        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setStyleSheet("color: #9399b2; margin-bottom: 6px;")
        main.addWidget(subtitle)

        text_group = QGroupBox("Text to Type")
        text_layout = QVBoxLayout(text_group)
        self.text_edit = QTextEdit()
        self.text_edit.setMinimumHeight(240)
        self.text_edit.setPlaceholderText(
            "Paste your code here...\n\n"
            "Tags:  <KeyPress> Ctrl + C <KeyPress>    <Wait> 120 <Wait>\n"
            "A space starts the next press:  <KeyPress> Right Right Right <KeyPress>\n"
            "A tag-only line types no newline - use <KeyPress> Enter <KeyPress>"
        )
        self.text_edit.textChanged.connect(self.update_counts)
        text_layout.addWidget(self.text_edit)

        counts_row = QHBoxLayout()
        self.counts_label = QLabel()
        self.counts_label.setStyleSheet("color: #9399b2; font-size: 12px;")
        counts_row.addWidget(self.counts_label)
        counts_row.addStretch()
        clear_btn = QPushButton("Clear")
        clear_btn.setObjectName("clearBtn")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setToolTip("Clear the text (Undo with Ctrl+Z)")
        clear_btn.clicked.connect(self.clear_text)
        counts_row.addWidget(clear_btn)
        text_layout.addLayout(counts_row)
        self.update_counts()

        main.addWidget(text_group)

        tag_group = QGroupBox("Quick Insert")
        tag_layout = QHBoxLayout(tag_group)
        tag_layout.setSpacing(8)

        keypress_btn = QPushButton("<KeyPress>")
        keypress_btn.setObjectName("tagBtn")
        keypress_btn.setCursor(Qt.PointingHandCursor)
        keypress_btn.setToolTip(
            "Insert an empty KeyPress tag (Ctrl+K)\n"
            "'+' joins a combo, a space starts the next press"
        )
        keypress_btn.clicked.connect(self.insert_keypress_tag)
        tag_layout.addWidget(keypress_btn)

        wait_btn = QPushButton("<Wait>")
        wait_btn.setObjectName("tagBtn")
        wait_btn.setCursor(Qt.PointingHandCursor)
        wait_btn.setToolTip("Insert an empty Wait tag (Ctrl+Shift+W)")
        wait_btn.clicked.connect(self.insert_wait_tag)
        tag_layout.addWidget(wait_btn)

        recent_label = QLabel("Recent:")
        recent_label.setStyleSheet("color: #9399b2; font-size: 12px;")
        tag_layout.addWidget(recent_label)

        self.recent_container = QWidget()
        self.recent_layout = QHBoxLayout(self.recent_container)
        self.recent_layout.setContentsMargins(0, 0, 0, 0)
        self.recent_layout.setSpacing(6)
        tag_layout.addWidget(self.recent_container)

        tag_layout.addStretch()

        self.key_picker = QComboBox()
        self.key_picker.addItem("All keys...")
        self.key_picker.addItems(tags.PICKER_KEYS)
        self.key_picker.setMaxVisibleItems(12)
        self.key_picker.setToolTip("Pick any key or combo to insert as a tag")
        self.key_picker.activated.connect(self.on_key_picked)
        tag_layout.addWidget(self.key_picker)

        main.addWidget(tag_group)
        self.refresh_recent_keys()

        QShortcut(QKeySequence("Ctrl+K"), self, self.insert_keypress_tag)
        QShortcut(QKeySequence("Ctrl+Shift+W"), self, self.insert_wait_tag)

        controls = QHBoxLayout()
        controls.setSpacing(10)

        g1 = QGroupBox("Initial Delay")
        l1 = QHBoxLayout(g1)
        self.delay_spin = QSpinBox()
        self.delay_spin.setRange(0, 60)
        self.delay_spin.setValue(5)
        self.delay_spin.setSuffix(" sec")
        self.delay_spin.setToolTip("Time to switch to the target window")
        l1.addWidget(QLabel("Delay:"))
        l1.addWidget(self.delay_spin)
        controls.addWidget(g1)

        g2 = QGroupBox("Line Delay")
        l2 = QHBoxLayout(g2)
        self.line_delay_spin = QSpinBox()
        self.line_delay_spin.setRange(0, 300)
        self.line_delay_spin.setValue(0)
        self.line_delay_spin.setSuffix(" sec")
        l2.addWidget(QLabel("After each line:"))
        l2.addWidget(self.line_delay_spin)
        controls.addWidget(g2)

        g3 = QGroupBox("Typing Speed")
        l3 = QHBoxLayout(g3)
        self.speed_slider = QSlider(Qt.Horizontal)
        self.speed_slider.setRange(1, 200)
        self.speed_slider.setValue(45)
        self.speed_slider.setMinimumWidth(160)
        self.speed_slider.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.speed_slider.valueChanged.connect(self.update_speed_label)
        self.speed_label = QLabel("Fast")
        l3.addWidget(QLabel("Char Speed:"))
        l3.addWidget(self.speed_slider)
        l3.addWidget(self.speed_label)
        controls.addWidget(g3)
        main.addLayout(controls)

        options = QHBoxLayout()
        options.setSpacing(10)

        g4 = QGroupBox("Language Preset")
        l4 = QHBoxLayout(g4)
        self.lang_combo = QComboBox()
        self.lang_combo.addItems(
            sorted([self.PLAIN_TEXT, *code_sol.PROFILES], key=str.lower)
        )
        self.lang_combo.setCurrentText(self.PLAIN_TEXT)
        self.lang_combo.setToolTip(
            "Pick the format you are typing into VS Code. Brackets, quotes and\n"
            "indentation are then handled the way VS Code does for that format."
        )
        self.lang_combo.currentTextChanged.connect(self.on_language_changed)
        
        # Ensure dropdown has scrollbar and limited height
        self.lang_combo.setMaxVisibleItems(6)
        
        l4.addWidget(QLabel("Language:"))
        l4.addWidget(self.lang_combo)
        self.indent_info_label = QLabel("(4 spaces)")
        self.indent_info_label.setStyleSheet("color: #a6e3a1; font-weight: bold;")
        l4.addWidget(self.indent_info_label)
        l4.addStretch()
        options.addWidget(g4)

        g_mode = QGroupBox("Input Mode")
        l_mode = QHBoxLayout(g_mode)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Standard", keys.STANDARD)
        self.mode_combo.addItem("Real Keystrokes", keys.REAL)
        if keys.real_supported():
            self.mode_combo.setToolTip(
                "Standard: virtual key input (pyautogui), fine for most apps.\n"
                "Real Keystrokes: hardware scan codes (pydirectinput), for apps\n"
                "that ignore virtual keys: games, remote desktops, DirectInput."
            )
        else:
            self.mode_combo.setEnabled(False)
            self.mode_combo.setToolTip(keys.real_unavailable_reason())
        l_mode.addWidget(QLabel("Mode:"))
        # Wide enough for the longest mode name plus the dropdown arrow.
        # The window stylesheet's min-width beats setMinimumWidth, so the
        # width has to be raised in a stylesheet too.
        mode_width = self.mode_combo.fontMetrics().horizontalAdvance("Real Keystrokes") + 40
        self.mode_combo.setStyleSheet(f"QComboBox {{ min-width: {mode_width}px; }}")
        l_mode.addWidget(self.mode_combo)
        l_mode.addStretch()
        options.addWidget(g_mode)

        g5 = QGroupBox("Features")
        l5 = QVBoxLayout(g5)
        self.detailed_logging = QCheckBox("Detailed logging (to file)")
        self.detailed_logging.setChecked(False)
        self.detailed_logging.setToolTip("Write every step of a run to the log file")
        l5.addWidget(self.detailed_logging)
        self.shift_enter = QCheckBox("Shift+Enter for new lines")
        self.shift_enter.setToolTip(
            "Press Shift+Enter instead of Enter between lines.\n"
            "For chat apps, where Enter would send the message."
        )
        self.shift_enter.setChecked(False)
        l5.addWidget(self.shift_enter)
        options.addWidget(g5)

        log_btn = QPushButton("📂 Open Logs")
        log_btn.setObjectName("logBtn")
        log_btn.setCursor(Qt.PointingHandCursor)
        log_btn.clicked.connect(self.open_logs_folder)
        log_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        options.addWidget(log_btn)

        main.addLayout(options)

        self.countdown_label = QLabel("Ready")
        self.countdown_label.setAlignment(Qt.AlignCenter)
        self.countdown_label.setFont(QFont("Segoe UI", 15, QFont.Bold))
        self.countdown_label.setStyleSheet("color: #a6e3a1; padding: 6px;")
        main.addWidget(self.countdown_label)

        btn_layout = QHBoxLayout()
        self.start_btn = QPushButton("▶ Start Typing")
        self.start_btn.setObjectName("startBtn")
        self.start_btn.setMinimumHeight(50)
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.clicked.connect(self.start_typing)
        self.stop_btn = QPushButton("⏹ Stop")
        self.stop_btn.setObjectName("stopBtn")
        self.stop_btn.setMinimumHeight(50)
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.clicked.connect(self.stop_typing)
        self.stop_btn.setEnabled(False)
        btn_layout.addWidget(self.start_btn)
        btn_layout.addWidget(self.stop_btn)
        main.addLayout(btn_layout)

        self.status_label = QLabel("Status: Idle")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("color: #9399b2;")
        main.addWidget(self.status_label)

        self.on_language_changed(self.lang_combo.currentText())

    def refresh_recent_keys(self):
        while self.recent_layout.count():
            widget = self.recent_layout.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()

        for label in self.recent_keys[:8]:
            chip = QPushButton(label)
            chip.setObjectName("keyChip")
            chip.setCursor(Qt.PointingHandCursor)
            chip.setToolTip(f"Insert {tags.keypress_tag(label)}")
            chip.clicked.connect(
                lambda _checked=False, key=label: self.insert_key_tag(key)
            )
            self.recent_layout.addWidget(chip)

    def insert_snippet(self, snippet, caret_offset):
        cursor = self.text_edit.textCursor()
        start = cursor.selectionStart()
        cursor.insertText(snippet)
        cursor.setPosition(start + caret_offset)
        self.text_edit.setTextCursor(cursor)
        self.text_edit.setFocus()

    def insert_keypress_tag(self):
        self.insert_snippet(tags.KEYPRESS_SNIPPET, tags.KEYPRESS_CARET)

    def insert_wait_tag(self):
        self.insert_snippet(tags.WAIT_SNIPPET, tags.WAIT_CARET)

    def insert_key_tag(self, label):
        tag = tags.keypress_tag(label)
        self.insert_snippet(tag, len(tag))
        self.on_keys_used(label)

    def on_key_picked(self, index):
        if index <= 0:
            return
        self.insert_key_tag(self.key_picker.itemText(index))
        self.key_picker.setCurrentIndex(0)

    def on_keys_used(self, label):
        if label in self.recent_keys:
            self.recent_keys.remove(label)
        self.recent_keys.insert(0, label)
        del self.recent_keys[tags.MAX_RECENT_KEYS:]
        self.refresh_recent_keys()
        self.save_recent_keys()

    def on_language_changed(self, lang):
        profile = code_sol.PROFILES.get(lang)
        if profile is None:
            self.indent_info_label.hide()
            self.log(f"Language set to {lang}")
        else:
            self.indent_info_label.setText(f"({profile.indent} spaces)")
            self.indent_info_label.show()
            self.log(f"Language set to {lang}, indent size = {profile.indent}")

    def update_counts(self):
        text = self.text_edit.toPlainText()
        chars = len(text)
        lines = len(text.split("\n"))
        self.counts_label.setText(
            f"{chars:,} character{'' if chars == 1 else 's'} \u00b7 "
            f"{lines:,} line{'' if lines == 1 else 's'}"
        )

    def clear_text(self):
        # Through the cursor rather than clear(), so Ctrl+Z can bring it back.
        cursor = self.text_edit.textCursor()
        cursor.select(cursor.Document)
        cursor.removeSelectedText()
        self.text_edit.setFocus()

    def update_speed_label(self, val):
        if val < 30:   text = "Very Fast"
        elif val < 60: text = "Fast"
        elif val < 100: text = "Medium"
        elif val < 150: text = "Slow"
        else:          text = "Very Slow"
        self.speed_label.setText(text)

    def update_countdown(self, sec):
        if sec > 0:
            self.countdown_label.setText(f"Starting in {sec} seconds...")
            self.countdown_label.setStyleSheet("color: #fab387;")
        else:
            self.countdown_label.setText("Typing in progress...")
            self.countdown_label.setStyleSheet("color: #a6e3a1;")

    def update_status(self, msg):
        self.status_label.setText(f"Status: {msg}")
        self.status_label.setStyleSheet(
            "color: #fab387;" if "Waiting" in msg else "color: #9399b2;"
        )

    def start_typing(self):
        if not self.text_edit.toPlainText().strip():
            self.status_label.setText("Status: Please enter some text!")
            return

        problems = tags.validate(self.text_edit.toPlainText())
        if problems:
            self.status_label.setText(f"Status: {problems[0]}")
            for problem in problems:
                self.logger.warning(f"Tag problem: {problem}")
            return

        self.stop_flag = False
        self.failsafe_hit = False
        self.current_line = 0
        mode = self.mode_combo.currentData()
        keys.set_mode(mode)
        self.mode_combo.setEnabled(False)
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.status_label.setText("Status: Starting...")
        self.status_label.setStyleSheet("color: #9399b2;")
        self.log(f"--- New typing session ({self.mode_combo.currentText()} mode) ---")
        self.typing_thread = threading.Thread(target=self.typing_worker, daemon=True)
        self.typing_thread.start()

    def typing_worker(self):
        initial_delay = self.delay_spin.value()
        line_delay = self.line_delay_spin.value()

        for i in range(initial_delay, 0, -1):
            if self.stop_flag:
                self.signals.typing_finished.emit()
                return
            self.signals.countdown_update.emit(i)
            time.sleep(1)

        if self.stop_flag:
            self.signals.typing_finished.emit()
            return

        self.signals.countdown_update.emit(0)
        text = self.text_edit.toPlainText()

        shift_enter = self.shift_enter.isChecked()
        language = self.lang_combo.currentText()
        self.keys_settled = False

        try:
            self._type_text(text, line_delay, shift_enter, language)
        except keys.failsafe_errors():
            # Mouse thrown into a screen corner: the failsafe panic button.
            self.stop_flag = True
            self.failsafe_hit = True
            self.logger.warning("Stopped by the failsafe (mouse in a screen corner)")
        finally:
            self.signals.typing_finished.emit()

    def _type_text(self, text, line_delay, shift_enter, language):
        if language in code_sol.PROFILES:
            code_sol.type_text(self, text, line_delay, language, shift_enter)
        else:
            plain_text_sol.type_text(self, text, line_delay, shift_enter)

    def stop_typing(self):
        self.stop_flag = True
        self.status_label.setText("Status: Stopping...")
        self.log("Stop requested")

    def on_typing_finished(self):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.countdown_label.setText("Ready")
        self.countdown_label.setStyleSheet("color: #a6e3a1;")
        self.mode_combo.setEnabled(keys.real_supported())
        if self.stop_flag:
            reason = " (mouse in a screen corner)" if self.failsafe_hit else ""
            self.status_label.setText(f"Status: Stopped{reason}")
            self.status_label.setStyleSheet("color: #f38ba8;")
        elif keys.skipped:
            count = keys.skipped
            self.status_label.setText(
                f"Status: Done, but {count} character{'' if count == 1 else 's'} "
                f"had no key on this keyboard and {'was' if count == 1 else 'were'} skipped"
            )
            self.status_label.setStyleSheet("color: #fab387;")
        else:
            self.status_label.setText("Status: Idle")
            self.status_label.setStyleSheet("color: #9399b2;")
        self.log("Typing session ended")


if __name__ == "__main__":
    pyautogui.PAUSE = 0.01
    app = QApplication(sys.argv)
    window = AutoTyper()
    window.show()
    sys.exit(app.exec_())