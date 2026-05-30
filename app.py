# -*- coding: utf-8 -*-
import sys

from PySide6 import QtCore, QtWidgets

from license_generator import generate_activation_code


class LicenseGeneratorWindow(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("客服激活码生成器")
        self.setMinimumSize(720, 460)
        self._build_ui()

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        title = QtWidgets.QLabel("客服激活码生成器")
        title.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 22px; font-weight: bold; color: #111827;")
        layout.addWidget(title)

        hint = QtWidgets.QLabel("把用户通过淘宝聊天发来的“本机识别码”粘贴到下面，然后点击生成。")
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size: 14px; color: #374151;")
        layout.addWidget(hint)

        machine_label = QtWidgets.QLabel("用户本机识别码：")
        machine_label.setStyleSheet("font-size: 14px; font-weight: bold;")
        layout.addWidget(machine_label)

        machine_row = QtWidgets.QHBoxLayout()
        self.machine_input = QtWidgets.QLineEdit()
        self.machine_input.setPlaceholderText("例如：867AE04E-9C902CF4-5344DE41-9A3008B2")
        self.machine_input.setMinimumHeight(36)
        paste_button = QtWidgets.QPushButton("粘贴")
        paste_button.setMinimumHeight(36)
        machine_row.addWidget(self.machine_input, 1)
        machine_row.addWidget(paste_button)
        layout.addLayout(machine_row)

        button_row = QtWidgets.QHBoxLayout()
        self.generate_button = QtWidgets.QPushButton("生成并复制激活码")
        self.generate_button.setMinimumHeight(42)
        self.generate_button.setStyleSheet(
            "QPushButton { background: #2563eb; color: white; border: none; border-radius: 8px; "
            "font-size: 16px; font-weight: bold; }"
            "QPushButton:hover { background: #1d4ed8; }"
        )
        self.clear_button = QtWidgets.QPushButton("清空")
        self.clear_button.setMinimumHeight(42)
        button_row.addWidget(self.generate_button, 1)
        button_row.addWidget(self.clear_button)
        layout.addLayout(button_row)

        code_label = QtWidgets.QLabel("生成的激活码：")
        code_label.setStyleSheet("font-size: 14px; font-weight: bold;")
        layout.addWidget(code_label)

        self.code_output = QtWidgets.QPlainTextEdit()
        self.code_output.setReadOnly(True)
        self.code_output.setPlaceholderText("生成后会显示在这里，并自动复制到剪贴板。")
        self.code_output.setFixedHeight(115)
        layout.addWidget(self.code_output)

        reply_row = QtWidgets.QHBoxLayout()
        self.copy_code_button = QtWidgets.QPushButton("复制激活码")
        self.copy_reply_button = QtWidgets.QPushButton("复制淘宝回复")
        reply_row.addWidget(self.copy_code_button)
        reply_row.addWidget(self.copy_reply_button)
        layout.addLayout(reply_row)

        self.status_label = QtWidgets.QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("font-size: 13px; color: #166534;")
        layout.addWidget(self.status_label)

        paste_button.clicked.connect(self._paste_machine_id)
        self.generate_button.clicked.connect(self._generate)
        self.clear_button.clicked.connect(self._clear)
        self.copy_code_button.clicked.connect(self._copy_code)
        self.copy_reply_button.clicked.connect(self._copy_reply)
        self.machine_input.returnPressed.connect(self._generate)

    def _normalize_machine_id(self):
        return self.machine_input.text().strip().upper().replace(" ", "")

    def _paste_machine_id(self):
        self.machine_input.setText(QtWidgets.QApplication.clipboard().text().strip())
        self.machine_input.setFocus()

    def _generate(self):
        machine_id = self._normalize_machine_id()
        if not machine_id:
            self._set_error("请先粘贴用户的本机识别码。")
            return
        try:
            code = generate_activation_code(machine_id)
        except Exception as exc:
            self._set_error(f"生成失败：{exc}")
            return
        self.code_output.setPlainText(code)
        QtWidgets.QApplication.clipboard().setText(code)
        self.status_label.setStyleSheet("font-size: 13px; color: #166534;")
        self.status_label.setText("已生成，并已自动复制激活码。可以直接粘贴发给用户。")

    def _copy_code(self):
        code = self.code_output.toPlainText().strip()
        if not code:
            self._set_error("还没有生成激活码。")
            return
        QtWidgets.QApplication.clipboard().setText(code)
        self.status_label.setStyleSheet("font-size: 13px; color: #166534;")
        self.status_label.setText("激活码已复制。")

    def _copy_reply(self):
        code = self.code_output.toPlainText().strip()
        if not code:
            self._set_error("还没有生成激活码。")
            return
        reply = (
            "您好，您的专属激活码如下：\n\n"
            f"{code}\n\n"
            "请复制整段激活码，粘贴到学习工具的激活窗口中完成激活。"
        )
        QtWidgets.QApplication.clipboard().setText(reply)
        self.status_label.setStyleSheet("font-size: 13px; color: #166534;")
        self.status_label.setText("淘宝回复已复制。")

    def _clear(self):
        self.machine_input.clear()
        self.code_output.clear()
        self.status_label.clear()
        self.machine_input.setFocus()

    def _set_error(self, message):
        self.status_label.setStyleSheet("font-size: 13px; color: #dc2626;")
        self.status_label.setText(message)


def main():
    app = QtWidgets.QApplication(sys.argv)
    window = LicenseGeneratorWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
