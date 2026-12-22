"""Persistent teacher contact directory (`data/.teacher_contacts.json`) + Excel/CSV importer."""

from __future__ import annotations

import csv
import datetime
import io
import json
import re
from pathlib import Path
from typing import Any

from backend.parsers.workbook import load_workbook_sheets
from backend.services.store import DATA_DIR

CONTACTS_FILE = DATA_DIR / ".teacher_contacts.json"


def _clean_phone(val: Any) -> str:
    s = str(val or "").strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return re.sub(r"\s+", " ", s)


class ContactsStore:
    """Stores per-teacher phone, short_phone, office, and remark locally (gitignored)."""

    def __init__(self, path: Path = CONTACTS_FILE) -> None:
        self.path = path
        self._data: dict[str, dict[str, str]] = {}
        self.reload()

    def reload(self) -> None:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._data = raw
                    return
            except Exception:
                pass
        self._data = {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def all(self) -> dict[str, dict[str, str]]:
        return dict(self._data)

    def get(self, name: str) -> dict[str, str]:
        k = re.sub(r"\s+", "", name or "")
        return dict(self._data.get(k) or {})

    def upsert(
        self,
        name: str,
        phone: str = "",
        short_phone: str = "",
        office: str = "",
        remark: str = "",
    ) -> dict[str, str]:
        k = re.sub(r"\s+", "", name or "")
        if not k:
            raise ValueError("教师姓名不能为空")
        entry = {
            "phone": _clean_phone(phone),
            "short_phone": _clean_phone(short_phone),
            "office": str(office or "").strip(),
            "remark": str(remark or "").strip(),
            "updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        if not any((entry["phone"], entry["short_phone"], entry["office"], entry["remark"])):
            self._data.pop(k, None)
            self._save()
            return {}
        self._data[k] = entry
        self._save()
        return entry

    def delete(self, name: str) -> bool:
        k = re.sub(r"\s+", "", name or "")
        if k in self._data:
            del self._data[k]
            self._save()
            return True
        return False

    def import_from_bytes(self, raw_bytes: bytes, filename: str) -> dict[str, Any]:
        """Batch import contacts from .xlsx / .xls / .csv address-book files."""
        ext = Path((filename or "").lower()).suffix
        rows_list: list[list[str]] = []

        if ext == ".csv":
            text = ""
            for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
                try:
                    text = raw_bytes.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if not text:
                raise ValueError("无法解码 CSV 文件编码")
            reader = csv.reader(io.StringIO(text))
            rows_list = [[c.strip() for c in r] for r in reader if any(c.strip() for c in r)]
        else:
            sheets = load_workbook_sheets(raw_bytes)
            for s in sheets:
                for r in range(s.nrows):
                    row = [s.text(r, c).strip() for c in range(min(s.ncols, 25))]
                    if any(row):
                        rows_list.append(row)

        if not rows_list:
            raise ValueError("文件中未读取到有效数据")

        # Locate header row
        col_map: dict[str, int] = {}
        hdr_idx = -1
        for idx, row in enumerate(rows_list[:15]):
            clean_row = [re.sub(r"\s+", "", x) for x in row]
            tmp: dict[str, int] = {}
            for ci, cell in enumerate(clean_row):
                if not cell:
                    continue
                if "name" not in tmp and any(k in cell for k in ("姓名", "教师", "老师", "名字")):
                    tmp["name"] = ci
                elif "short_phone" not in tmp and any(k in cell for k in ("短号", "分机", "小号", "办公电话", "座机")):
                    tmp["short_phone"] = ci
                elif "phone" not in tmp and any(k in cell for k in ("手机", "电话", "联系", "号码")):
                    tmp["phone"] = ci
                elif "office" not in tmp and any(k in cell for k in ("办公室", "部门", "教研组", "处室", "校区", "年级")):
                    tmp["office"] = ci
                elif "remark" not in tmp and any(k in cell for k in ("备注", "职务", "说明")):
                    tmp["remark"] = ci
            if "name" in tmp and ("phone" in tmp or "short_phone" in tmp):
                col_map = tmp
                hdr_idx = idx
                break

        # Fallback: if no explicit header, detect 2-column (Name, 11-digit phone)
        if hdr_idx < 0:
            col_map = {"name": 0, "phone": 1}
            hdr_idx = -1

        imported = 0
        updated = 0
        now_iso = datetime.datetime.now().isoformat(timespec="seconds")

        for row in rows_list[hdr_idx + 1 :]:
            ni = col_map["name"]
            if ni >= len(row):
                continue
            name = re.sub(r"\s+", "", row[ni])
            if not name or any(k in name for k in ("姓名", "教师", "合计", "备注")):
                continue
            phone = _clean_phone(row[col_map["phone"]]) if "phone" in col_map and col_map["phone"] < len(row) else ""
            short_p = (
                _clean_phone(row[col_map["short_phone"]])
                if "short_phone" in col_map and col_map["short_phone"] < len(row)
                else ""
            )
            office = (
                row[col_map["office"]].strip()
                if "office" in col_map and col_map["office"] < len(row)
                else ""
            )
            remark = (
                row[col_map["remark"]].strip()
                if "remark" in col_map and col_map["remark"] < len(row)
                else ""
            )
            if not (phone or short_p or office or remark):
                continue

            existed = name in self._data
            prev = self._data.get(name, {})
            self._data[name] = {
                "phone": phone or prev.get("phone", ""),
                "short_phone": short_p or prev.get("short_phone", ""),
                "office": office or prev.get("office", ""),
                "remark": remark or prev.get("remark", ""),
                "updated_at": now_iso,
            }
            if existed:
                updated += 1
            else:
                imported += 1

        self._save()
        return {
            "ok": True,
            "imported_count": imported,
            "updated_count": updated,
            "total_contacts": len(self._data),
        }

    def merge_portal_contacts(self, items: list[dict[str, str]]) -> dict[str, Any]:
        """Merge sanitized staff contacts fetched from the school portal API.

        Automatically clears any previously stored masked ('*') phone numbers.
        """
        imported = 0
        updated = 0
        now_iso = datetime.datetime.now().isoformat(timespec="seconds")

        # Purge any previously stored '*' masked phone values first
        for entry in self._data.values():
            if "*" in str(entry.get("phone") or ""):
                entry["phone"] = ""
            if "*" in str(entry.get("short_phone") or ""):
                entry["short_phone"] = ""

        for item in items:
            name = re.sub(r"\s+", "", str(item.get("name") or ""))
            if not name:
                continue
            phone = _clean_phone(item.get("phone"))
            if "*" in phone:
                phone = ""
            short_p = _clean_phone(item.get("short_phone"))
            if "*" in short_p:
                short_p = ""
            office = str(item.get("office") or "").strip()
            remark = str(item.get("remark") or "").strip()
            if not (phone or short_p or office or remark):
                continue

            existed = name in self._data
            prev = self._data.get(name, {})
            prev_phone = "" if "*" in str(prev.get("phone") or "") else str(prev.get("phone") or "")
            prev_short = "" if "*" in str(prev.get("short_phone") or "") else str(prev.get("short_phone") or "")
            self._data[name] = {
                "phone": phone or prev_phone,
                "short_phone": short_p or prev_short,
                "office": office or prev.get("office", ""),
                "remark": prev.get("remark", "") or remark,
                "updated_at": now_iso,
            }
            if existed:
                updated += 1
            else:
                imported += 1

        self._save()
        return {
            "ok": True,
            "fetched_count": len(items),
            "imported_count": imported,
            "updated_count": updated,
            "total_contacts": len(self._data),
        }


contacts_store = ContactsStore()
