# -*- coding: utf-8 -*-
"""
Excel for Windows (COM) as the write path's hands: the same operations as
excel_mac.py, for Beto's machine, where Erwin runs on Telegram.

It follows the COM pattern Stage 0 proved on that machine
(give_orphans_a_row.py, reorganize_lists.py): headless Excel, work on a copy in
%TEMP%, CalculateFullRebuild, SaveAs to that same temp path, never into the
OneDrive folder (headless Excel raises "Cannot access" there, PHASE2.md §8.9).
So on Windows the live step is a promotion: the gated copy is copied over the
live workbook, replacing the whole file, which is why Excel must be closed on
both machines. First run 2026-09-23, `--copy-only`, 15/15 gates; the live step
was unlocked after it (WINDOWS_LIVE in write.py, PHASE2.md §14).

Needs pywin32 (`pip install pywin32`). Keyword arguments through pywin32 can
fail with a bare 0x800A03EC (PHASE2.md §8.9), so every call here is
positional.
"""

import os


class ExcelError(RuntimeError):
    pass


def _num(m, d):
    return float(m) / float(d)


def ensure_closed(path):
    lock = os.path.join(os.path.dirname(path), "~$" + os.path.basename(path))
    if os.path.exists(lock):
        raise ExcelError(f"{os.path.basename(path)} is open in Excel on this machine. Close it first.")


def prepare_copy(path):
    pass


def _guard(wb, f):
    kind, sheet, addr = f[3], f[1], f[2]
    rg = wb.Worksheets(sheet).Range(addr)
    v, v2 = rg.Value, rg.Value2
    where = f"{sheet}!{addr}"
    if kind == "empty":
        if v not in (None, ""):
            raise ExcelError(f"GUARD {where}: expected an empty cell")
    elif kind == "text":
        if not isinstance(v, str) or v != f[4]:
            raise ExcelError(f"GUARD {where}: the text is not what the plan expects")
    elif kind == "number":
        if isinstance(v, bool) or not isinstance(v, (int, float)) or abs(v - _num(f[4], f[5])) > 0.005:
            raise ExcelError(f"GUARD {where}: the number is not what the plan expects")
    elif kind == "date":
        if not isinstance(v2, (int, float)) or int(round(v2)) != int(f[4]):
            raise ExcelError(f"GUARD {where}: the date is not what the plan expects")
    else:
        raise ExcelError(f"unknown guard kind {kind}")


def _change(wb, f):
    k, sheet, addr = f[0], f[1], f[2]
    ws = wb.Worksheets(sheet)
    rg = ws.Range(addr)
    if k == "copy":
        rg.Copy(ws.Range(f[3]))
    elif k == "clear":
        rg.ClearContents()
    elif k == "number":
        rg.Value = _num(f[3], f[4])
    elif k == "text":
        rg.Value = f[3]
    elif k == "formula":
        rg.Formula = f[3]
    elif k == "date":
        rg.Value = float(f[3])
        rg.NumberFormat = f[4]
    elif k == "category":
        rg.Value = wb.Worksheets("Categorias").Range("A" + f[3]).Value
    elif k == "card":
        value = wb.Worksheets("Categorias").Range(f[3]).Value
        if value in (None, ""):
            raise ExcelError(f"Categorias!{f[3]} is empty")
        rg.Value = value
    elif k == "color":
        rg.Font.Color = int(f[3]) + int(f[4]) * 256 + int(f[5]) * 65536
    elif k == "format":
        rg.NumberFormat = f[3]
    else:
        raise ExcelError(f"unknown operation {k}")


def apply(path, encoded_ops):
    """Guards, then changes, on the workbook at `path` (a copy in %TEMP%), then
    recalculate and save it in place. Raises ExcelError, nothing saved, on failure."""
    import win32com.client as win32

    ops = [op.split("\t") for op in encoded_ops]
    excel = win32.DispatchEx("Excel.Application")
    excel.Visible = False
    excel.DisplayAlerts = False
    wb = None
    try:
        wb = excel.Workbooks.Open(os.path.abspath(path))
        if wb.ReadOnly:
            raise ExcelError("READ-ONLY: the workbook opened read-only")
        for f in ops:
            if f[0] == "guard":
                _guard(wb, f)
        for f in ops:
            if f[0] != "guard":
                _change(wb, f)
        excel.CalculateFullRebuild()
        wb.SaveAs(os.path.abspath(path), 51)
        wb.Close(False)
        wb = None
        return "OK"
    except ExcelError:
        raise
    except Exception as e:  # COM raises its own zoo of types
        raise ExcelError(str(e))
    finally:
        if wb is not None:
            try:
                wb.Close(False)
            except Exception:
                pass
        try:
            excel.Quit()
        except Exception:
            pass
