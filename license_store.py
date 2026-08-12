# -*- coding: utf-8 -*-
"""Local authorization records plus encrypted versioned backups."""
import datetime
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from cryptography.fernet import Fernet, InvalidToken

from license_generator import (
    DEFAULT_EDITIONS,
    backup_encryption_key,
    machine_ids_match,
    normalize_machine_id,
)


def default_data_dir() -> Path:
    root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(root) / "EngMasterLicenseGenerator"


def _now() -> str:
    return datetime.datetime.now(
        datetime.timezone.utc).isoformat(timespec="seconds")


class LicenseStore:
    def __init__(self, data_dir=None):
        self.data_dir = Path(data_dir or default_data_dir())
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "license_records.db"
        self.local_backup_dir = self.data_dir / "backups"
        self.local_backup_dir.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.data_dir / "settings.json"
        self._cipher = Fernet(backup_encryption_key())
        self.connection = None
        self._connect()
        self._initialize()

    def _connect(self):
        self.connection = sqlite3.connect(str(self.db_path))
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys=ON")

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def _initialize(self):
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS editions (
                edition_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS licenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_number TEXT NOT NULL DEFAULT '',
                customer_note TEXT NOT NULL DEFAULT '',
                current_machine_id TEXT NOT NULL,
                entitlements_json TEXT NOT NULL,
                activation_code TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS machine_aliases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                license_id INTEGER NOT NULL REFERENCES licenses(id),
                machine_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(license_id, machine_id)
            );
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                license_id INTEGER NOT NULL REFERENCES licenses(id),
                event_type TEXT NOT NULL,
                machine_id TEXT NOT NULL,
                entitlements_json TEXT NOT NULL,
                activation_code TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """)
        count = self.connection.execute(
            "SELECT COUNT(*) FROM editions").fetchone()[0]
        if not count:
            now = _now()
            self.connection.executemany(
                "INSERT INTO editions(edition_id,display_name,active,sort_order,created_at) "
                "VALUES(?,?,1,?,?)",
                [(edition_id, name, index, now)
                 for index, (edition_id, name) in enumerate(DEFAULT_EDITIONS, 1)])
        legacy_names = {
            "zhongkao": "中考英语",
            "gaokao": "高考英语",
            "cet4": "大学英语四级",
            "cet6": "大学英语六级",
            "kaoyan": "考研英语",
        }
        for edition_id, display_name in DEFAULT_EDITIONS:
            self.connection.execute(
                "UPDATE editions SET display_name=? "
                "WHERE edition_id=? AND display_name=?",
                (display_name, edition_id, legacy_names[edition_id]))
        self.connection.commit()

    def settings(self) -> dict:
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def save_settings(self, **updates):
        data = self.settings()
        data.update(updates)
        temp_path = self.settings_path.with_suffix(".tmp")
        temp_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp_path, self.settings_path)

    def list_editions(self, active_only=False):
        query = "SELECT * FROM editions"
        if active_only:
            query += " WHERE active=1"
        query += " ORDER BY sort_order, edition_id"
        return list(self.connection.execute(query))

    def add_edition(self, edition_id, display_name):
        edition_id = str(edition_id).strip().lower()
        display_name = str(display_name).strip()
        if not display_name:
            raise ValueError("版本显示名称不能为空。")
        import re
        if not re.fullmatch(r"[a-z][a-z0-9_-]{1,31}", edition_id):
            raise ValueError("内部编号只能使用小写字母、数字、下划线或短横线。")
        next_order = self.connection.execute(
            "SELECT COALESCE(MAX(sort_order),0)+1 FROM editions").fetchone()[0]
        self.connection.execute(
            "INSERT INTO editions VALUES(?,?,1,?,?)",
            (edition_id, display_name, next_order, _now()))
        self.connection.commit()

    def update_edition(self, edition_id, display_name=None, active=None):
        if display_name is not None:
            display_name = str(display_name).strip()
            if not display_name:
                raise ValueError("版本显示名称不能为空。")
            self.connection.execute(
                "UPDATE editions SET display_name=? WHERE edition_id=?",
                (display_name, edition_id))
        if active is not None:
            self.connection.execute(
                "UPDATE editions SET active=? WHERE edition_id=?",
                (1 if active else 0, edition_id))
        self.connection.commit()

    @staticmethod
    def entitlements(row):
        return list(json.loads(row["entitlements_json"])) if row else []

    def _license_rows(self):
        return list(self.connection.execute("SELECT * FROM licenses ORDER BY id"))

    def find_by_machine(self, machine_id):
        normalized = normalize_machine_id(machine_id)
        aliases = self.connection.execute(
            "SELECT license_id,machine_id FROM machine_aliases ORDER BY id DESC")
        for alias in aliases:
            if machine_ids_match(alias["machine_id"], normalized):
                return self.connection.execute(
                    "SELECT * FROM licenses WHERE id=?", (alias["license_id"],)
                ).fetchone()
        return None

    def find_by_order(self, order_number):
        order_number = str(order_number or "").strip()
        if not order_number:
            return None
        return self.connection.execute(
            "SELECT * FROM licenses WHERE order_number=? ORDER BY updated_at DESC LIMIT 1",
            (order_number,)).fetchone()

    def save_license(self, machine_id, entitlements, activation_code,
                     order_number="", customer_note="", license_id=None,
                     event_type="issue"):
        machine_id = normalize_machine_id(machine_id)
        entitlements = list(dict.fromkeys(entitlements))
        now = _now()
        encoded = json.dumps(entitlements, ensure_ascii=False)
        with self.connection:
            if license_id is None:
                cursor = self.connection.execute(
                    "INSERT INTO licenses(order_number,customer_note,current_machine_id,"
                    "entitlements_json,activation_code,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (str(order_number).strip(), str(customer_note).strip(), machine_id,
                     encoded, activation_code, now, now))
                license_id = cursor.lastrowid
            else:
                self.connection.execute(
                    "UPDATE licenses SET order_number=?,customer_note=?,current_machine_id=?,"
                    "entitlements_json=?,activation_code=?,updated_at=? WHERE id=?",
                    (str(order_number).strip(), str(customer_note).strip(), machine_id,
                     encoded, activation_code, now, license_id))
            self.connection.execute(
                "INSERT OR IGNORE INTO machine_aliases(license_id,machine_id,created_at) "
                "VALUES(?,?,?)", (license_id, machine_id, now))
            self.connection.execute(
                "INSERT INTO history(license_id,event_type,machine_id,entitlements_json,"
                "activation_code,created_at) VALUES(?,?,?,?,?,?)",
                (license_id, event_type, machine_id, encoded, activation_code, now))
        return self.connection.execute(
            "SELECT * FROM licenses WHERE id=?", (license_id,)).fetchone()

    def recent_licenses(self, limit=200):
        return list(self.connection.execute(
            "SELECT * FROM licenses ORDER BY updated_at DESC LIMIT ?", (limit,)))

    def _database_snapshot(self) -> bytes:
        with tempfile.TemporaryDirectory() as temp_dir:
            snapshot_path = Path(temp_dir) / "snapshot.db"
            snapshot = sqlite3.connect(str(snapshot_path))
            try:
                self.connection.backup(snapshot)
            finally:
                snapshot.close()
            return snapshot_path.read_bytes()

    @staticmethod
    def _atomic_write(path: Path, data: bytes):
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(path.suffix + ".tmp")
        temp_path.write_bytes(data)
        os.replace(temp_path, path)

    def create_backup(self, sync_dir=None):
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"英思成英语词汇复习软件授权备份_{stamp}.embak"
        encrypted = self._cipher.encrypt(self._database_snapshot())
        local_path = self.local_backup_dir / filename
        self._atomic_write(local_path, encrypted)
        sync_path = None
        sync_value = str(sync_dir or "").strip()
        if sync_value:
            sync_path = Path(sync_value) / filename
            self._atomic_write(sync_path, encrypted)
        self.save_settings(
            last_backup_at=_now(),
            last_local_backup=str(local_path),
            last_sync_backup=str(sync_path or ""),
        )
        return local_path, sync_path

    def restore_backup(self, backup_path):
        backup_path = Path(backup_path)
        try:
            decrypted = self._cipher.decrypt(backup_path.read_bytes())
        except (OSError, InvalidToken) as exc:
            raise ValueError("备份文件无法读取、已经损坏或不属于本生成器。") from exc
        with tempfile.TemporaryDirectory() as temp_dir:
            candidate = Path(temp_dir) / "restore.db"
            candidate.write_bytes(decrypted)
            check = sqlite3.connect(str(candidate))
            try:
                result = check.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                check.close()
            if result != "ok":
                raise ValueError("备份数据库完整性检查失败。")
            self.close()
            replacement = self.db_path.with_suffix(".restore")
            shutil.copy2(candidate, replacement)
            os.replace(replacement, self.db_path)
            self._connect()
            self._initialize()
