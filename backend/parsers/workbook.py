"""Unified .xls / .xlsx workbook loader with merged-cell support and teacher-name normalization."""

from __future__ import annotations

import datetime
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openpyxl
import xlrd


@dataclass
class SheetGrid:
    name: str
    nrows: int
    ncols: int
    rows: list[list[Any]]
    # Each merge is (r1, r2, c1, c2) with 0-based inclusive bounds.
    merges: list[tuple[int, int, int, int]] = field(default_factory=list)
    _merge_lookup: dict[tuple[int, int], tuple[int, int, int, int]] = field(
        default_factory=dict, repr=False
    )

    def __post_init__(self) -> None:
        lookup: dict[tuple[int, int], tuple[int, int, int, int]] = {}
        for r1, r2, c1, c2 in self.merges:
            for r in range(r1, r2 + 1):
                for c in range(c1, c2 + 1):
                    lookup[(r, c)] = (r1, r2, c1, c2)
        self._merge_lookup = lookup

    def val(self, r: int, c: int) -> Any:
        if r < 0 or r >= self.nrows or c < 0 or c >= self.ncols:
            return None
        v = self.rows[r][c]
        if v == "":
            return None
        return v

    def text(self, r: int, c: int) -> str:
        return format_cell_text(self.val(r, c))

    def merge_span(self, r: int, c: int) -> tuple[int, int, int, int]:
        return self._merge_lookup.get((r, c), (r, r, c, c))

    def is_merge_origin(self, r: int, c: int) -> bool:
        r1, _, c1, _ = self.merge_span(r, c)
        return r == r1 and c == c1

    def merged_val(self, r: int, c: int) -> Any:
        r1, _, c1, _ = self.merge_span(r, c)
        return self.val(r1, c1)

    def merged_text(self, r: int, c: int) -> str:
        return format_cell_text(self.merged_val(r, c))


def format_cell_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime.time):
        return f"{v.hour}:{v.minute:02d}"
    if isinstance(v, datetime.datetime):
        return f"{v.hour}:{v.minute:02d}"
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return str(v)
    return str(v).strip()


def load_workbook_sheets(source: str | Path | bytes) -> list[SheetGrid]:
    """Load an .xls or .xlsx file (or raw bytes) into uniform SheetGrid objects."""
    if isinstance(source, (str, Path)):
        raw = Path(source).read_bytes()
    else:
        raw = source

    magic = raw[:4]
    if magic == b"\xd0\xcf\x11\xe0":
        return _load_xls(raw)
    if magic[:2] == b"PK":
        return _load_xlsx(raw)
    raise ValueError(f"Unsupported Excel file signature: {magic.hex()}")


def _load_xls(raw: bytes) -> list[SheetGrid]:
    try:
        wb = xlrd.open_workbook(file_contents=raw, formatting_info=True)
    except Exception:
        wb = xlrd.open_workbook(file_contents=raw)

    sheets: list[SheetGrid] = []
    for sname in wb.sheet_names():
        ws = wb.sheet_by_name(sname)
        rows: list[list[Any]] = []
        for r in range(ws.nrows):
            row_vals = []
            for c in range(ws.ncols):
                cell = ws.cell(r, c)
                v = cell.value
                if cell.ctype == xlrd.XL_CELL_DATE:
                    try:
                        tup = xlrd.xldate_as_tuple(v, wb.datemode)
                        if tup[0] == 0 and tup[1] == 0 and tup[2] == 0:
                            v = datetime.time(tup[3], tup[4])
                        else:
                            v = f"{tup[0]}-{tup[1]:02d}-{tup[2]:02d}"
                    except Exception:
                        pass
                row_vals.append(v)
            rows.append(row_vals)
        # xlrd merged_cells are (rlo, rhi, clo, chi) half-open
        merges = [
            (rlo, rhi - 1, clo, chi - 1)
            for (rlo, rhi, clo, chi) in getattr(ws, "merged_cells", [])
        ]
        sheets.append(
            SheetGrid(
                name=sname.strip(),
                nrows=ws.nrows,
                ncols=ws.ncols,
                rows=rows,
                merges=merges,
            )
        )
    return sheets


def _load_xlsx(raw: bytes) -> list[SheetGrid]:
    wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
    sheets: list[SheetGrid] = []
    for sname in wb.sheetnames:
        ws = wb[sname]
        nrows = ws.max_row or 0
        ncols = ws.max_column or 0
        rows: list[list[Any]] = []
        for row in ws.iter_rows(min_row=1, max_row=nrows, min_col=1, max_col=ncols, values_only=True):
            rows.append(list(row))
        merges = [
            (m.min_row - 1, m.max_row - 1, m.min_col - 1, m.max_col - 1)
            for m in ws.merged_cells.ranges
        ]
        sheets.append(
            SheetGrid(
                name=sname.strip(),
                nrows=nrows,
                ncols=ncols,
                rows=rows,
                merges=merges,
            )
        )
    return sheets


NON_NAME_WORDS = {
    "班级",
    "班主任",
    "备课组长",
    "段长",
    "周课时",
    "备注",
    "主考",
    "副主考",
    "巡考",
    "机动监考",
    "机动监考①",
    "机动监考②",
    "考场",
    "地点",
    "科类",
    "人数",
    "选科",
    "科目",
    "时间",
    "无",
    "待定",
    "自习",
    "空",
    "/",
    "-",
}

_CN_NAME_RE = re.compile(r"^[\u4e00-\u9fff·•]{2,5}$")


def parse_teacher_entries(raw: Any) -> list[tuple[str, str]]:
    """Parse one cell into a list of (clean_name, note) pairs.

    Examples:
        '张  曼' -> [('张曼', '')]
        '丘林燕（女）' -> [('丘林燕', '女')]
        '卢莉萍/刘高飞' -> [('卢莉萍', ''), ('刘高飞', '')]
        '佘怡颖4\\n鲍鹭滨4' -> [('佘怡颖', '4节'), ('鲍鹭滨', '4节')]
        '裴涛、周锌锌、李萱' -> [('裴涛', ''), ('周锌锌', ''), ('李萱', '')]
    """
    text = format_cell_text(raw)
    if not text:
        return []

    # Split on newlines, slashes, Chinese/English commas, enumeration commas, semicolons
    tokens = re.split(r"[\r\n/、，,;；]+", text)
    results: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for tok in tokens:
        t = tok.strip()
        if not t:
            continue
        note_parts: list[str] = []

        # Extract parenthesized notes like （女） or (段长助理)
        for m in re.finditer(r"[（(]([^）)]+)[）)]", t):
            note_parts.append(m.group(1).strip())
        t = re.sub(r"[（(][^）)]*[）)]", "", t)

        # Extract trailing digits like '佘怡颖4'
        m_num = re.search(r"(\d+)$", t.strip())
        if m_num:
            note_parts.append(f"{m_num.group(1)}节")
            t = t[: m_num.start()]

        # Remove all spaces/tabs/invisible chars inside Chinese names
        clean = re.sub(r"[\s\u3000\t\xa0]+", "", t)
        if not clean or clean in NON_NAME_WORDS:
            continue
        if not _CN_NAME_RE.match(clean):
            continue

        note = "·".join(p for p in note_parts if p)
        key = (clean, note)
        if key not in seen:
            seen.add(key)
            results.append(key)

    return results


def infer_campus_from_text(text: str) -> str:
    if "东渡" in text:
        return "东渡校区"
    if "同安" in text:
        return "同安校区"
    if "初中" in text or "初一" in text or "初二" in text or "初三" in text or "博雅书院" in text:
        return "初中部"
    return "未知校区"
