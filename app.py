# -*- coding: utf-8 -*-
import json
import sys

from PySide6 import QtCore, QtWidgets

from license_generator import (
    generate_activation_code,
    normalize_machine_id,
    read_activation_payload,
)
from license_store import LicenseStore


class PermanentGrantDialog(QtWidgets.QDialog):
    def __init__(self, machine_id, previous_names, added_names, final_names, parent=None):
        super().__init__(parent)
        self.setWindowTitle("确认永久离线授权")
        self.setModal(True)
        self.setMinimumWidth(610)
        layout = QtWidgets.QVBoxLayout(self)
        title = QtWidgets.QLabel("请最后核对本次授权")
        title.setStyleSheet("font-size:20px;font-weight:bold;color:#991b1b;")
        layout.addWidget(title)
        details = QtWidgets.QLabel(
            f"计算机码：{machine_id}\n\n"
            f"原有权限：{'、'.join(previous_names) or '无'}\n"
            f"本次新增：{'、'.join(added_names) or '无（换机/重发）'}\n"
            f"最终权限：{'、'.join(final_names)}\n\n"
            "永久离线激活码一旦发送给客户，无法远程撤销。")
        details.setWordWrap(True)
        details.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        details.setStyleSheet(
            "font-size:14px;color:#1f2937;background:#fef2f2;"
            "border:1px solid #fecaca;border-radius:8px;padding:12px;")
        layout.addWidget(details)
        self.confirm_check = QtWidgets.QCheckBox("我已核对订单、计算机码和最终授权版本")
        self.confirm_check.setStyleSheet("font-size:14px;font-weight:bold;")
        layout.addWidget(self.confirm_check)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Cancel |
            QtWidgets.QDialogButtonBox.StandardButton.Ok)
        self.ok_button = buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
        self.ok_button.setText("确认生成永久激活码")
        self.ok_button.setEnabled(False)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("返回检查")
        self.confirm_check.toggled.connect(self.ok_button.setEnabled)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class AddEditionDialog(QtWidgets.QDialog):
    """Collect a new edition only after its client-side pairing is confirmed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("新增产品版本")
        self.setModal(True)
        self.setMinimumWidth(640)
        layout = QtWidgets.QVBoxLayout(self)

        warning = QtWidgets.QLabel(
            "配对条件（必须全部满足）\n"
            "1. 应用程序 edition_config.py 已加入该版本；EDITIONS 的键与 "
            "EditionConfig.edition_id 完全相同。\n"
            "2. 应用程序 main.py 的 LICENSE_EDITION_NAMES 已加入同一编号。\n"
            "3. 词汇、短语、不规则动词等资源路径都有效；需要体验版时，也已配置"
            "对应体验数据路径。\n"
            "4. 应用程序完成上述修改后已经重新打包发布。\n"
            "5. 下方“内部编号”必须与应用程序编号逐字符完全一致；显示名称只供"
            "客服查看，不参与授权配对。\n\n"
            "注意：只在本生成器中新增，不会自动给应用程序增加版本；编号不匹配时，"
            "旧客户端或未配置的客户端将无法识别这项授权。")
        warning.setWordWrap(True)
        warning.setMaximumWidth(610)
        warning.setStyleSheet(
            "font-size:14px;color:#991b1b;background:#fff7ed;"
            "border:1px solid #fdba74;border-radius:8px;padding:12px;")
        layout.addWidget(warning)

        examples = QtWidgets.QLabel(
            "现有配对示例：zhongkao＝初中英语词汇　gaokao＝高中英语词汇　"
            "cet4＝大学4级英语词汇　cet6＝大学6级英语词汇　kaoyan＝考研英语词汇")
        examples.setWordWrap(True)
        examples.setMaximumWidth(610)
        examples.setStyleSheet("color:#4b5563;")
        layout.addWidget(examples)

        form = QtWidgets.QFormLayout()
        self.edition_id_input = QtWidgets.QLineEdit()
        self.edition_id_input.setPlaceholderText(
            "必须复制应用程序中的编号，例如 ielts（不是随意起名）")
        self.display_name_input = QtWidgets.QLineEdit()
        self.display_name_input.setPlaceholderText("客户和客服看到的名称，例如 雅思英语")
        form.addRow("应用程序内部编号：", self.edition_id_input)
        form.addRow("显示名称：", self.display_name_input)
        layout.addLayout(form)

        self.client_confirm = QtWidgets.QCheckBox(
            "我已确认客户端完成同编号配置、资源准备和重新打包")
        self.client_confirm.setStyleSheet("font-weight:bold;")
        layout.addWidget(self.client_confirm)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Cancel |
            QtWidgets.QDialogButtonBox.StandardButton.Ok)
        self.ok_button = buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
        self.ok_button.setText("确认新增并建立配对")
        self.ok_button.setEnabled(False)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.edition_id_input.textChanged.connect(self._update_ok_state)
        self.display_name_input.textChanged.connect(self._update_ok_state)
        self.client_confirm.toggled.connect(self._update_ok_state)
        layout.addWidget(buttons)

    def _update_ok_state(self):
        self.ok_button.setEnabled(bool(
            self.edition_id_input.text().strip() and
            self.display_name_input.text().strip() and
            self.client_confirm.isChecked()))

    def values(self):
        return (self.edition_id_input.text().strip(),
                self.display_name_input.text().strip())


class LicenseGeneratorWindow(QtWidgets.QMainWindow):
    def __init__(self, store=None):
        super().__init__()
        self.store = store or LicenseStore()
        self.current_record = None
        self.is_transfer = False
        self.permission_checks = {}
        self.edition_rows = []
        self.last_entitlement_text = ""
        self.setWindowTitle("英思成英语词汇复习软件 客服激活码生成器")
        self.setMinimumSize(940, 820)
        self.resize(1060, 900)
        self._build_ui()
        self._refresh_everything()

    def _build_ui(self):
        central = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(16, 14, 16, 14)
        title = QtWidgets.QLabel("英思成英语词汇复习软件 客服永久离线授权管理")
        title.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size:23px;font-weight:bold;color:#111827;")
        root.addWidget(title)
        warning = QtWidgets.QLabel(
            "本程序含私密签名能力，只能由客服保管，绝不能发送给客户。"
            "客户每次只需提供一个计算机码，并粘贴一个累计激活码。")
        warning.setWordWrap(True)
        warning.setStyleSheet(
            "font-size:13px;color:#7f1d1d;background:#fff7ed;"
            "border:1px solid #fed7aa;border-radius:7px;padding:8px;")
        root.addWidget(warning)
        self.tabs = QtWidgets.QTabWidget()
        self.issue_tab = self._build_issue_tab()
        self.records_tab = self._build_records_tab()
        self.editions_tab = self._build_editions_tab()
        self.backup_tab = self._build_backup_tab()
        self.tabs.addTab(self.issue_tab, "生成／增加授权")
        self.tabs.addTab(self.records_tab, "客户授权记录")
        self.tabs.addTab(self.editions_tab, "产品版本管理")
        self.tabs.addTab(self.backup_tab, "备份设置")
        root.addWidget(self.tabs, 1)
        self.setCentralWidget(central)

    def _build_issue_tab(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        form = QtWidgets.QFormLayout()
        form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        machine_row = QtWidgets.QHBoxLayout()
        self.machine_input = QtWidgets.QLineEdit()
        self.machine_input.setPlaceholderText(
            "从客户新版英思成英语词汇复习软件中复制，以 EMPC3- 开头")
        self.machine_input.setMinimumHeight(38)
        paste_button = QtWidgets.QPushButton("粘贴")
        lookup_button = QtWidgets.QPushButton("查询已有授权")
        machine_row.addWidget(self.machine_input, 1)
        machine_row.addWidget(paste_button)
        machine_row.addWidget(lookup_button)
        form.addRow("客户计算机码：", machine_row)

        self.order_input = QtWidgets.QLineEdit()
        self.order_input.setPlaceholderText("可选；用于电脑损坏后的售后查询")
        form.addRow("订单号／购买编号：", self.order_input)
        self.note_input = QtWidgets.QLineEdit()
        self.note_input.setPlaceholderText("可选；购买平台账号、微信昵称或客服备注")
        form.addRow("客户备注：", self.note_input)
        layout.addLayout(form)

        self.match_label = QtWidgets.QLabel("尚未查询")
        self.match_label.setWordWrap(True)
        self.match_label.setStyleSheet(
            "font-size:14px;color:#374151;background:#f8fafc;"
            "border:1px solid #e2e8f0;border-radius:7px;padding:9px;")
        layout.addWidget(self.match_label)

        permission_box = QtWidgets.QGroupBox("最终累计授权版本（已有权限自动锁定，不可取消）")
        permission_layout = QtWidgets.QVBoxLayout(permission_box)
        permission_toolbar = QtWidgets.QHBoxLayout()
        permission_hint = QtWidgets.QLabel("勾选客户本次购买的版本")
        permission_hint.setStyleSheet("color:#6b7280;")
        self.quick_add_edition_button = QtWidgets.QPushButton("＋ 新增产品版本")
        self.quick_add_edition_button.setToolTip("增加以后可授权的新产品版本")
        permission_toolbar.addWidget(permission_hint)
        permission_toolbar.addStretch(1)
        permission_toolbar.addWidget(self.quick_add_edition_button)
        permission_layout.addLayout(permission_toolbar)
        self.permission_container = QtWidgets.QWidget()
        self.permission_grid = QtWidgets.QGridLayout(self.permission_container)
        self.permission_grid.setContentsMargins(8, 6, 8, 6)
        self.permission_grid.setHorizontalSpacing(20)
        self.permission_grid.setVerticalSpacing(10)
        self.permission_grid.setColumnStretch(0, 1)
        self.permission_grid.setColumnStretch(1, 1)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(150)
        scroll.setWidget(self.permission_container)
        permission_layout.addWidget(scroll)
        layout.addWidget(permission_box)

        action_row = QtWidgets.QHBoxLayout()
        self.generate_button = QtWidgets.QPushButton("核对并生成累计激活码")
        self.generate_button.setMinimumHeight(44)
        self.generate_button.setStyleSheet(
            "QPushButton{background:#2563eb;color:white;border:none;border-radius:8px;"
            "font-size:16px;font-weight:bold;}QPushButton:hover{background:#1d4ed8;}")
        resend_button = QtWidgets.QPushButton("重新复制现有激活码")
        clear_button = QtWidgets.QPushButton("清空／新客户")
        action_row.addWidget(self.generate_button, 1)
        action_row.addWidget(resend_button)
        action_row.addWidget(clear_button)
        layout.addLayout(action_row)

        self.code_output = QtWidgets.QPlainTextEdit()
        self.code_output.setReadOnly(True)
        self.code_output.setPlaceholderText("生成后的一个累计激活码显示在这里")
        self.code_output.setFixedHeight(135)
        layout.addWidget(self.code_output)
        copy_row = QtWidgets.QHBoxLayout()
        copy_code = QtWidgets.QPushButton("复制激活码")
        copy_reply = QtWidgets.QPushButton("复制客服回复")
        copy_row.addWidget(copy_code)
        copy_row.addWidget(copy_reply)
        copy_row.addStretch(1)
        layout.addLayout(copy_row)
        self.issue_status = QtWidgets.QLabel("")
        self.issue_status.setWordWrap(True)
        layout.addWidget(self.issue_status)
        layout.addStretch(1)

        paste_button.clicked.connect(self._paste_machine)
        lookup_button.clicked.connect(self._lookup_record)
        self.machine_input.returnPressed.connect(self._lookup_record)
        self.generate_button.clicked.connect(self._generate)
        resend_button.clicked.connect(self._resend_existing)
        clear_button.clicked.connect(self._clear_issue)
        copy_code.clicked.connect(self._copy_code)
        copy_reply.clicked.connect(self._copy_reply)
        self.quick_add_edition_button.clicked.connect(self._add_edition)
        return page

    def _build_records_tab(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        hint = QtWidgets.QLabel(
            "双击记录可返回发码页面。换电脑时先输入新计算机码和原订单号，再查询授权。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.records_table = QtWidgets.QTableWidget(0, 7)
        self.records_table.setHorizontalHeaderLabels(
            ["编号", "订单号", "客户备注", "当前机器", "累计版本", "更新时间", "激活码尾号"])
        self.records_table.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.records_table.setEditTriggers(
            QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.records_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.records_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.records_table, 1)
        refresh = QtWidgets.QPushButton("刷新记录")
        refresh.clicked.connect(self._refresh_records)
        layout.addWidget(refresh)
        self.records_table.cellDoubleClicked.connect(self._open_record_row)
        return page

    def _build_editions_tab(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        hint = QtWidgets.QLabel(
            "新增前，应用程序必须已配置同一内部编号和完整版本资源。"
            "内部编号一经发放不能修改或删除；停止销售时请设为停用。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.editions_table = QtWidgets.QTableWidget(0, 3)
        self.editions_table.setHorizontalHeaderLabels(["内部编号", "显示名称", "状态"])
        self.editions_table.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.editions_table.setEditTriggers(
            QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.editions_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.ResizeMode.Stretch)
        buttons = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton("＋ 新增版本")
        rename = QtWidgets.QPushButton("修改显示名称")
        toggle = QtWidgets.QPushButton("启用／停用")
        buttons.addWidget(add)
        buttons.addWidget(rename)
        buttons.addWidget(toggle)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        layout.addWidget(self.editions_table, 1)
        add.clicked.connect(self._add_edition)
        rename.clicked.connect(self._rename_edition)
        toggle.clicked.connect(self._toggle_edition)
        return page

    def _build_backup_tab(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        local = QtWidgets.QLabel(
            f"工作数据库：{self.store.db_path}\n本地历史备份：{self.store.local_backup_dir}")
        local.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        local.setWordWrap(True)
        layout.addWidget(local)
        hint = QtWidgets.QLabel(
            "同步备份目录可以选择百度网盘、坚果云、OneDrive、移动硬盘或NAS中的任意文件夹。"
            "生成器只确认备份已写入该目录，最终上传状态请查看云盘客户端。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        row = QtWidgets.QHBoxLayout()
        self.sync_dir_input = QtWidgets.QLineEdit()
        self.sync_dir_input.setPlaceholderText("可选：输入或浏览选择任意同步备份目录")
        browse = QtWidgets.QPushButton("浏览选择")
        save = QtWidgets.QPushButton("保存设置")
        row.addWidget(self.sync_dir_input, 1)
        row.addWidget(browse)
        row.addWidget(save)
        layout.addLayout(row)
        buttons = QtWidgets.QHBoxLayout()
        backup_now = QtWidgets.QPushButton("立即备份全部")
        restore = QtWidgets.QPushButton("从加密备份恢复")
        buttons.addWidget(backup_now)
        buttons.addWidget(restore)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.backup_status = QtWidgets.QLabel("")
        self.backup_status.setWordWrap(True)
        self.backup_status.setStyleSheet(
            "font-size:14px;color:#374151;background:#f8fafc;"
            "border:1px solid #e2e8f0;border-radius:7px;padding:10px;")
        layout.addWidget(self.backup_status)
        layout.addStretch(1)
        browse.clicked.connect(self._browse_sync_dir)
        save.clicked.connect(self._save_backup_settings)
        backup_now.clicked.connect(self._backup_now)
        restore.clicked.connect(self._restore_backup)
        return page

    def _refresh_everything(self):
        self._refresh_permissions()
        self._refresh_records()
        self._refresh_editions_table()
        settings = self.store.settings()
        self.sync_dir_input.setText(settings.get("sync_backup_dir", ""))
        self._refresh_backup_status()

    def _edition_map(self):
        return {row["edition_id"]: row["display_name"]
                for row in self.store.list_editions()}

    def _refresh_permissions(self):
        while self.permission_grid.count():
            item = self.permission_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        existing = set(self.store.entitlements(self.current_record))
        self.permission_checks = {}
        self.edition_rows = self.store.list_editions(active_only=True)
        for index, row in enumerate(self.edition_rows):
            edition_id = row["edition_id"]
            check = QtWidgets.QCheckBox(row["display_name"])
            check.setProperty("edition_id", edition_id)
            if edition_id in existing:
                check.setChecked(True)
                check.setEnabled(False)
                state = QtWidgets.QLabel("已有权限")
                state.setStyleSheet("color:#166534;font-weight:bold;")
            else:
                state = QtWidgets.QLabel("本次可新增")
                state.setStyleSheet("color:#6b7280;")
            self.permission_checks[edition_id] = check
            edition_item = QtWidgets.QWidget()
            item_layout = QtWidgets.QHBoxLayout(edition_item)
            item_layout.setContentsMargins(0, 0, 0, 0)
            item_layout.setSpacing(8)
            item_layout.addWidget(check)
            item_layout.addWidget(state)
            item_layout.addStretch(1)
            self.permission_grid.addWidget(
                edition_item, index // 2, index % 2)

    def _paste_machine(self):
        self.machine_input.setText(QtWidgets.QApplication.clipboard().text().strip())
        self._lookup_record()

    def _normalized_machine(self):
        return normalize_machine_id(self.machine_input.text())

    def _lookup_record(self):
        try:
            machine_id = self._normalized_machine()
        except Exception as exc:
            self._set_issue_error(str(exc))
            return
        record = self.store.find_by_machine(machine_id)
        self.is_transfer = False
        if record is None and self.order_input.text().strip():
            order_record = self.store.find_by_order(self.order_input.text())
            if order_record is not None:
                answer = QtWidgets.QMessageBox.question(
                    self, "发现原订单",
                    "该订单已有授权记录，但新计算机码与原电脑不匹配。\n\n"
                    "是否按换机处理，并保留原有全部版本权限？",
                    QtWidgets.QMessageBox.StandardButton.Yes |
                    QtWidgets.QMessageBox.StandardButton.No)
                if answer == QtWidgets.QMessageBox.StandardButton.Yes:
                    record = order_record
                    self.is_transfer = True
        self.current_record = record
        if record is None:
            self.match_label.setText("新计算机／未找到授权记录：请核对订单后选择购买版本。")
            self.code_output.clear()
        else:
            self.order_input.setText(record["order_number"])
            self.note_input.setText(record["customer_note"])
            names = self._names(self.store.entitlements(record))
            prefix = "换机记录已找到" if self.is_transfer else "已找到同一台电脑的授权"
            self.match_label.setText(
                f"{prefix}（记录#{record['id']}）\n已有权限：{'、'.join(names)}")
            if not self.is_transfer:
                self.code_output.setPlainText(record["activation_code"])
                self.last_entitlement_text = "、".join(names)
        self._refresh_permissions()
        self._set_issue_ok("查询完成。")

    def _names(self, edition_ids):
        mapping = self._edition_map()
        return [mapping.get(item, item) for item in edition_ids]

    def _generate(self):
        try:
            machine_id = self._normalized_machine()
        except Exception as exc:
            self._set_issue_error(str(exc))
            return
        if self.current_record is None:
            matching = self.store.find_by_machine(machine_id)
            if matching is not None:
                self.current_record = matching
                self._refresh_permissions()
        previous = self.store.entitlements(self.current_record)
        selected = [edition_id for edition_id, check in self.permission_checks.items()
                    if check.isChecked()]
        final_permissions = list(previous)
        for edition_id in selected:
            if edition_id not in final_permissions:
                final_permissions.append(edition_id)
        if not final_permissions:
            self._set_issue_error("请至少选择一个客户已经购买的正式版本。")
            return
        added = [item for item in final_permissions if item not in previous]
        if self.current_record is not None and not added and not self.is_transfer:
            self._resend_existing()
            return
        dialog = PermanentGrantDialog(
            machine_id, self._names(previous), self._names(added),
            self._names(final_permissions), self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        try:
            code = generate_activation_code(machine_id, final_permissions)
            event = "transfer" if self.is_transfer else (
                "upgrade" if self.current_record is not None else "issue")
            record = self.store.save_license(
                machine_id, final_permissions, code,
                order_number=self.order_input.text(),
                customer_note=self.note_input.text(),
                license_id=self.current_record["id"] if self.current_record else None,
                event_type=event,
            )
        except Exception as exc:
            self._set_issue_error(f"生成或保存失败：{exc}")
            return
        self.current_record = record
        self.is_transfer = False
        self.code_output.setPlainText(code)
        self.last_entitlement_text = "、".join(self._names(final_permissions))
        QtWidgets.QApplication.clipboard().setText(code)
        backup_message = self._automatic_backup()
        self._refresh_everything()
        self.code_output.setPlainText(code)
        self._set_issue_ok(
            f"永久激活码已生成并复制。累计解锁：{self.last_entitlement_text}\n{backup_message}")

    def _resend_existing(self):
        if self.current_record is None or self.is_transfer:
            self._set_issue_error("请先查询原授权；换机必须重新生成绑定新电脑的激活码。")
            return
        code = self.current_record["activation_code"]
        self.code_output.setPlainText(code)
        self.last_entitlement_text = "、".join(
            self._names(self.store.entitlements(self.current_record)))
        QtWidgets.QApplication.clipboard().setText(code)
        self._set_issue_ok("现有累计激活码已重新复制，没有生成新授权。")

    def _copy_code(self):
        code = self.code_output.toPlainText().strip()
        if not code:
            self._set_issue_error("当前没有可以复制的激活码。")
            return
        QtWidgets.QApplication.clipboard().setText(code)
        self._set_issue_ok("激活码已复制。")

    def _copy_reply(self):
        code = self.code_output.toPlainText().strip()
        if not code:
            self._set_issue_error("当前没有可以复制的激活码。")
            return
        try:
            payload = read_activation_payload(code)
            permissions = "、".join(self._names(payload["entitlements"]))
        except Exception:
            permissions = self.last_entitlement_text
        reply = (
            "您好，这是您的英思成英语词汇复习软件单机累计激活码：\n\n"
            f"{code}\n\n"
            f"本次累计解锁：{permissions}\n\n"
            "请完整复制激活码，粘贴到软件的“版本管理／激活正式版”中。")
        QtWidgets.QApplication.clipboard().setText(reply)
        self._set_issue_ok("客服回复已复制。")

    def _clear_issue(self):
        self.current_record = None
        self.is_transfer = False
        self.machine_input.clear()
        self.order_input.clear()
        self.note_input.clear()
        self.code_output.clear()
        self.last_entitlement_text = ""
        self.match_label.setText("尚未查询")
        self.issue_status.clear()
        self._refresh_permissions()
        self.machine_input.setFocus()

    def _set_issue_ok(self, text):
        self.issue_status.setStyleSheet("font-size:13px;color:#166534;")
        self.issue_status.setText(text)

    def _set_issue_error(self, text):
        self.issue_status.setStyleSheet("font-size:13px;color:#dc2626;")
        self.issue_status.setText(text)

    def _refresh_records(self):
        rows = self.store.recent_licenses()
        mapping = self._edition_map()
        self.records_table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            machine = row["current_machine_id"]
            machine_short = machine[:17] + "…" + machine[-8:] if len(machine) > 30 else machine
            permissions = "、".join(
                mapping.get(item, item) for item in self.store.entitlements(row))
            code_tail = row["activation_code"][-8:]
            values = [row["id"], row["order_number"], row["customer_note"],
                      machine_short, permissions, row["updated_at"], code_tail]
            for column, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(str(value))
                item.setData(QtCore.Qt.ItemDataRole.UserRole, row["id"])
                self.records_table.setItem(row_index, column, item)

    def _open_record_row(self, row, _column):
        item = self.records_table.item(row, 0)
        if item is None:
            return
        record_id = item.data(QtCore.Qt.ItemDataRole.UserRole)
        record = self.store.connection.execute(
            "SELECT * FROM licenses WHERE id=?", (record_id,)).fetchone()
        if record is None:
            return
        self.current_record = record
        self.is_transfer = False
        self.machine_input.setText(record["current_machine_id"])
        self.order_input.setText(record["order_number"])
        self.note_input.setText(record["customer_note"])
        self.code_output.setPlainText(record["activation_code"])
        self.match_label.setText(
            f"已打开授权记录#{record['id']}，已有权限："
            f"{'、'.join(self._names(self.store.entitlements(record)))}")
        self._refresh_permissions()
        self.tabs.setCurrentWidget(self.issue_tab)

    def _selected_edition(self):
        row = self.editions_table.currentRow()
        if row < 0:
            return None
        return self.editions_table.item(row, 0).text()

    def _refresh_editions_table(self):
        rows = self.store.list_editions()
        self.editions_table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            values = [row["edition_id"], row["display_name"],
                      "启用" if row["active"] else "停用"]
            for column, value in enumerate(values):
                self.editions_table.setItem(
                    index, column, QtWidgets.QTableWidgetItem(str(value)))

    def _add_edition(self):
        dialog = AddEditionDialog(self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        edition_id, name = dialog.values()
        try:
            self.store.add_edition(edition_id, name)
            self._automatic_backup()
            self._refresh_everything()
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "新增失败", str(exc))

    def _rename_edition(self):
        edition_id = self._selected_edition()
        if not edition_id:
            QtWidgets.QMessageBox.information(self, "请选择版本", "请先选择一行版本。")
            return
        row = self.editions_table.currentRow()
        current_name = self.editions_table.item(row, 1).text()
        name, ok = QtWidgets.QInputDialog.getText(
            self, "修改显示名称", "新显示名称：", text=current_name)
        if ok:
            try:
                self.store.update_edition(edition_id, display_name=name)
                self._automatic_backup()
                self._refresh_everything()
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, "修改失败", str(exc))

    def _toggle_edition(self):
        edition_id = self._selected_edition()
        if not edition_id:
            QtWidgets.QMessageBox.information(self, "请选择版本", "请先选择一行版本。")
            return
        row = self.editions_table.currentRow()
        active = self.editions_table.item(row, 2).text() == "启用"
        action = "停用" if active else "启用"
        answer = QtWidgets.QMessageBox.question(
            self, f"确认{action}",
            f"内部编号不会删除，确定{action}“{edition_id}”吗？")
        if answer == QtWidgets.QMessageBox.StandardButton.Yes:
            self.store.update_edition(edition_id, active=not active)
            self._automatic_backup()
            self._refresh_everything()

    def _browse_sync_dir(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "选择同步备份目录", self.sync_dir_input.text())
        if path:
            self.sync_dir_input.setText(path)

    def _save_backup_settings(self):
        self.store.save_settings(sync_backup_dir=self.sync_dir_input.text().strip())
        self._refresh_backup_status("同步备份目录设置已保存。")

    def _automatic_backup(self):
        sync_dir = self.store.settings().get("sync_backup_dir", "")
        try:
            local_path, sync_path = self.store.create_backup(sync_dir)
            if sync_path:
                return f"本地备份成功；已写入同步目录：{sync_path}"
            return f"本地备份成功：{local_path}；尚未设置同步备份目录。"
        except Exception as exc:
            return f"授权已保存，但同步备份出现问题：{exc}"

    def _backup_now(self):
        message = self._automatic_backup()
        self._refresh_backup_status(message)

    def _refresh_backup_status(self, prefix=""):
        settings = self.store.settings()
        text = (
            f"{prefix}\n" if prefix else "") + (
            f"最近备份时间：{settings.get('last_backup_at', '尚未备份')}\n"
            f"最近本地备份：{settings.get('last_local_backup', '无')}\n"
            f"最近同步目录备份：{settings.get('last_sync_backup', '未设置或无')}")
        self.backup_status.setText(text)

    def _restore_backup(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "选择英思成英语词汇复习软件授权备份", str(self.store.local_backup_dir),
            "英思成英语词汇复习软件授权备份 (*.embak)")
        if not path:
            return
        answer = QtWidgets.QMessageBox.warning(
            self, "确认恢复",
            "恢复将使用所选备份替换当前授权数据库。程序会先备份当前数据库。\n\n"
            "确定继续吗？",
            QtWidgets.QMessageBox.StandardButton.Yes |
            QtWidgets.QMessageBox.StandardButton.No)
        if answer != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            self.store.create_backup()
            self.store.restore_backup(path)
            self.current_record = None
            self.is_transfer = False
            self._refresh_everything()
            QtWidgets.QMessageBox.information(self, "恢复成功", "授权数据库已恢复。")
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "恢复失败", str(exc))

    def closeEvent(self, event):
        self.store.close()
        super().closeEvent(event)


def main():
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("英思成英语词汇复习软件客服激活码生成器")
    window = LicenseGeneratorWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
