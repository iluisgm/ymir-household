# -*- coding: utf-8 -*-
"""
Stage 0, part one -- driven through Excel COM, because openpyxl silently drops
the x14 extension holding the dropdowns (build_excel.py: "verified: 70 -> 0").

  1. one canonical 'Categorias' sheet = the union of the 9 Gastos lists
  2. every expense-category dropdown repointed at it
  3. the two approved spacing renames, in budget cells AND history
  4. an audit column in free column J of each ledger

Does NOT resize the budget blocks. That is the separate second step.

Usage: python3 consolidate.py <out.xlsx>       (never writes the live workbook)
"""
import openpyxl, shutil, os, sys
from openpyxl.utils import get_column_letter as CL

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import ymir_paths as p

MONTHS = ["Ene","Feb","Mar","Abr","May","Jun","Jul","Ago","Sep","Oct","Nov","Dic"]
CAT_SHEET = "Categorias"          # plain ASCII keeps the defined-name formula simple
CAT_NAME = "PF_Categorias"
AUDIT_COL, AUDIT_HDR_ROW = 10, 31   # column J, verified free in all 12 sheets

RENAMES = {
    "\U0001F4F1Tel\u00e9fono": "\U0001F4F1 Tel\u00e9fono",
    "\U0001F4E6Courrier":      "\U0001F4E6 Courrier",
}

# Listas column -> defined name. Gastos columns only; C/F/H/M stay untouched.
GASTOS_COLS = {1: "PF_Lista_01", 2: "PF_Lista_02", 4: "PF_Lista_04", 5: "PF_Lista_05",
               7: "PF_Lista_07", 9: "PF_Lista_09", 10: "PF_Lista_10",
               11: "PF_Lista_11", 12: "PF_Lista_12"}
n = lambda v: str(v).strip() if v is not None else ""


def survey(path):
    """Read-only: the union of the Gastos lists, and every range that uses one."""
    wb = openpyxl.load_workbook(path, data_only=True)
    ls = wb["Listas"]
    union, seen = [], set()
    for c in sorted(GASTOS_COLS):
        for r in range(5, ls.max_row + 1):
            v = n(ls.cell(r, c).value)
            if v and v not in seen:
                seen.add(v)
                union.append(v)

    gastos = {v.lower() for v in GASTOS_COLS.values()}
    targets, other = [], 0
    for sh in wb.sheetnames:
        for dv in wb[sh].data_validations.dataValidation:
            f1 = (dv.formula1 or "").strip().lstrip("=").lower()
            if f1 in gastos:
                targets.append((sh, str(dv.sqref)))
            else:
                other += 1
    return union, targets, other


def apply_com(path, union, targets):
    import win32com.client as win32
    excel = None
    try:
        excel = win32.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        wb = excel.Workbooks.Open(os.path.abspath(path))

        # -- 1. the canonical sheet ---------------------------------------
        try:
            wb.Worksheets(CAT_SHEET).Delete()
        except Exception:
            pass
        cs = wb.Worksheets.Add()
        cs.Name = CAT_SHEET
        cs.Range("A1").Value = "CATEGORIA"
        cs.Range("B1").Value = "NOTAS"
        cs.Range("A1:B1").Font.Bold = True
        for i, v in enumerate(union, start=2):
            cs.Cells(i, 1).Value = v
        cs.Columns("A").ColumnWidth = 36
        cs.Columns("B").ColumnWidth = 46
        cs.Range("B2").Value = ("Lista unica de categorias de gastos: vale para los 12 meses. "
                                "Para anadir una, escribela en la primera celda vacia debajo "
                                "de la ultima. Para quitarla, borra la celda sin dejar huecos.")

        # -- 2. one dynamic name over it ----------------------------------
        formula = ("=OFFSET('%s'!$A$2,0,0,MAX(1,COUNTA('%s'!$A$2:$A$1000)),1)"
                   % (CAT_SHEET, CAT_SHEET))
        try:
            wb.Names(CAT_NAME).Delete()
        except Exception:
            pass
        wb.Names.Add(Name=CAT_NAME, RefersTo=formula)

        # -- 3. repoint every expense dropdown ----------------------------
        repointed = 0
        for sheet, sqref in targets:
            ws = wb.Worksheets(sheet)
            for area in sqref.split():
                rng = ws.Range(area)
                rng.Validation.Delete()
                # positional, not keyword: pywin32 keyword args fail here with 0x800A03EC
                # signature is (Type, AlertStyle, Operator, Formula1)
                rng.Validation.Add(3, 1, 1, "=" + CAT_NAME)
                rng.Validation.IgnoreBlank = True
                rng.Validation.InCellDropdown = True
                repointed += 1

        # -- 4. renames: budget cells + history ---------------------------
        renamed = 0
        for m in MONTHS:
            ws = wb.Worksheets(m)
            for old, new in RENAMES.items():
                guard = 0
                while True:
                    found = ws.Cells.Find(What=old, LookAt=1)   # 1 = xlWhole
                    if found is None:
                        break
                    found.Value = new
                    renamed += 1
                    guard += 1
                    if guard > 300:
                        raise RuntimeError("rename loop ran away on %s" % m)

        # -- 5. audit column ---------------------------------------------
        for m in MONTHS:
            ws = wb.Worksheets(m)
            c = ws.Cells(AUDIT_HDR_ROW, AUDIT_COL)
            c.Value = "REF. BOT"
            c.Font.Bold = True
            ws.Columns(CL(AUDIT_COL)).ColumnWidth = 16

        excel.CalculateFullRebuild()
        wb.SaveAs(os.path.abspath(path), FileFormat=51)   # 51 = xlsx
        wb.Close(SaveChanges=False)
        excel.Quit()
        excel = None
        return repointed, renamed
    finally:
        if excel is not None:
            try:
                excel.Quit()
            except Exception:
                pass


def main(out):
    src = p.current_workbook()
    union, targets, other = survey(src)
    print("union of the 9 Gastos lists : %d options" % len(union))
    print("dropdown rules to repoint   : %d" % len(targets))
    print("other rules left untouched  : %d" % other)

    shutil.copy2(src, out)
    rep, ren = apply_com(out, union, targets)
    print("repointed ranges            : %d" % rep)
    print("cells renamed               : %d" % ren)
    print("wrote:", out)


if __name__ == "__main__":
    main(sys.argv[1])
