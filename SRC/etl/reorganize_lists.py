# -*- coding: utf-8 -*-
"""
One tab for every dropdown. Driven through Excel COM, because openpyxl silently
drops the dropdowns when it writes (build_excel.py: "verified: 70 -> 0").

After Stage 0 the expense dropdowns already read 'Categorias', but 'Listas'
still held 13 columns: nine dead Gastos lists, and two live lists each stored
twice (deudas in C and M, ahorros in F and H). This:

  1. rewrites 'Categorias' as three headed sections -- GASTOS (+ a GRUPO label,
     sorted by it), DEUDAS, AHORROS -- plus a how-to column
  2. fixes the two Stage 0 spellings the list itself still carried
     (consolidate_categories.py built the union BEFORE renaming, so the
     dropdown offered '📱Teléfono' while every budget row says '📱 Teléfono' --
     picking it hid the charge from the month's totals)
  3. drops three look-alikes nothing ever used (two Colmados, Taxi)
  4. repoints the deudas/ahorros dropdowns at PF_Deudas / PF_Ahorros
  5. deletes every PF_Lista_* name, then the 'Listas' sheet

GRUPO is a label only. Nothing reads it; the dropdown is column A alone.

From 2027 the groups and their order are ERWIN/categories_2027.json's
(categories.py), not GROUPS below, and the 2026 spelling fixes do not apply.
The budget rows are read from each month (block_layout.py). Historical: it
needs the 'Listas' sheet, which this run deleted in 2026.

Usage: python reorganize_lists.py <out.xlsx>     (never writes the live workbook)
Gates run at the end; promotion to the live file is left to the operator.
"""
import collections, json, os, re, shutil, sys, zipfile
import openpyxl

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ymir_paths as p
import block_layout
import categories as cats_json

CAT_SHEET, OLD_SHEET = "Categorias", "Listas"
COL_GASTOS, COL_GRUPO, COL_DEUDAS, COL_AHORROS, COL_NOTAS = 1, 2, 4, 6, 8   # A B D F H
NAMES = {"PF_Categorias": "A", "PF_Deudas": "D", "PF_Ahorros": "F"}
REPOINT = {"pf_lista_03": "PF_Deudas", "pf_lista_13": "PF_Deudas",
           "pf_lista_06": "PF_Ahorros", "pf_lista_08": "PF_Ahorros"}
EXAMPLE_ROWS = {"ejemplo"}          # template placeholders, not options

RENAMES = {"\U0001F4F1Tel\u00e9fono": "\U0001F4F1 Tel\u00e9fono",
           "\U0001F4E6Courrier":      "\U0001F4E6 Courrier"}
DROP = {"\U0001F951Colmado", "\U0001F6F5 Colmado", "\U0001F695 Taxi"}

# Group order is dropdown order. Keyed by the text after the emoji, so the
# exact strings (ZWJ sequences and all) are always taken from the workbook.
GROUPS = [
    ("Hogar", ["Renta", "Hipoteca", "Electricidad", "Servicios Hogar", "Teléfono",
               "Internet", "Suscripciones", "Decoración", "Laundry", "Limpieza",
               "Servicio de casa", "Compras Loft"]),
    ("Comida", ["Supermercado", "Colmado", "Verdulero", "Meal Prep", "Fast Food",
                "Delivery"]),
    ("Transporte y vehículo", ["Transporte", "Uber", "Combustible",
                               "Peajes / Estacionamientos", "Pago Vehículo",
                               "Seguro vehículo", "Marbete", "Mantenimiento",
                               "Reparaciones", "Lavado vehículo"]),
    ("Salud", ["Seguro médico", "Consulta médica", "Emergencias",
               "Vitaminas / Suplementos", "Terapia", "Gym", "Deporte"]),
    ("Cuidado personal", ["Pelo", "Uñas", "Cejas", "Maquillaje",
                          "Productos de la piel", "Ropa / Accesorios"]),
    ("Mascotas", ["Comida mascota", "Veterinaria", "Seguro mascota"]),
    ("Educación", ["Estudios", "Cursos", "Clases", "Libros", "Material de estudio"]),
    ("Familia y donaciones", ["Dinerito de Mami", "Dinerito de Papi", "Dinerito de Abu",
                              "Guardería", "Aniversario", "Regalos", "Diezmo",
                              "Donaciones"]),
    ("Ocio y viajes", ["Salidas", "Concierto", "Viajes", "Diving", "Membresía"]),
    ("Compras", ["Compras", "Courrier"]),
    ("Deudas y bancos", ["Tarjeta de crédito", "Préstamo personal 1",
                         "Préstamo personal 2", "Scotiabank", "BHD", "APAP", "Jetblue"]),
    ("Otros", ["Propinas", "Extra 1", "Extra 2"]),
]
BAND = [0xF2F2F2, 0xFFFFFF]   # alternate fill per group, BGR ints for COM

NOTES = [
    "CÓMO USAR ESTA HOJA",
    "Cada columna con título alimenta un menú desplegable:",
    "  GASTOS -> la categoría de cada gasto y los bloques Fijos / Variables, los 12 meses.",
    "  DEUDAS -> el bloque Abono a Deudas de cada mes y la hoja Deudas.",
    "  AHORROS -> el bloque Abono a Ahorros de cada mes y la hoja Ahorros.",
    "",
    "AÑADIR: escríbela en la primera celda vacía debajo de la última de su columna.",
    "Aparece en el desplegable enseguida. No dejes celdas vacías en medio.",
    "",
    "GRUPO es solo una etiqueta para ordenar la lista; puedes cambiarla.",
    "",
    "OJO: no cambies el nombre de una categoría que ya tiene gastos. Los gastos",
    "viejos guardan el nombre viejo y dejan de sumarse en los totales del mes.",
]

key = lambda s: re.sub(r"^[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", "", s).strip()


def groups_for(year=None):
    """(GROUPS, RENAMES, DROP) for a workbook's year. From 2027: the JSON's
    groups, as consecutive runs in its order (which is Categorias' order), and
    no spelling fixes or look-alikes to drop."""
    if year is None or cats_json.for_year(year) is None:
        return GROUPS, RENAMES, DROP
    runs = []
    for name in cats_json.categories():
        g = cats_json.groups()[name]
        if not runs or runs[-1][0] != g:
            runs.append((g, []))
        runs[-1][1].append(key(name))
    return runs, {}, set()


# --------------------------------------------------------------------------
# read-only survey: raw XML, so rules openpyxl would not parse still count
# --------------------------------------------------------------------------

def _cells(sqref):
    out = set()
    for part in sqref.split():
        a, _, b = part.partition(":")
        b = b or a
        (c1, r1), (c2, r2) = [openpyxl.utils.cell.coordinate_from_string(x) for x in (a, b)]
        c1, c2 = openpyxl.utils.column_index_from_string(c1), openpyxl.utils.column_index_from_string(c2)
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                out.add((c, r))
    return out


def survey(path):
    z = zipfile.ZipFile(path)
    wbx = z.read("xl/workbook.xml").decode("utf8")
    rels = z.read("xl/_rels/workbook.xml.rels").decode("utf8")
    rmap = {}
    for rel in re.findall(r"<Relationship [^>]*>", rels):
        rid = re.search(r'Id="([^"]+)"', rel).group(1)
        rmap[rid] = re.search(r'Target="([^"]+)"', rel).group(1)
    sheets = re.findall(r'<sheet [^>]*name="([^"]+)"[^>]*r:id="([^"]+)"', wbx)
    names = dict(re.findall(r'<definedName [^>]*name="([^"]+)"[^>]*>([^<]*)<', wbx))
    dv = collections.defaultdict(lambda: collections.defaultdict(set))   # formula -> sheet -> cells
    for name, rid in sheets:
        t = rmap[rid].lstrip("/")
        t = t if t.startswith("xl/") else "xl/" + t
        x = z.read(t).decode("utf8")
        for m in re.finditer(r'<dataValidation\b[^>]*sqref="([^"]+)"[^>]*>.*?<formula1>([^<]*)</formula1>', x, re.S):
            dv[m.group(2).lstrip("=").lower()][name] |= _cells(m.group(1))
        for m in re.finditer(r"<x14:dataValidation\b.*?</x14:dataValidation>", x, re.S):
            f = re.search(r"<xm:f>([^<]*)</xm:f>", m.group(0))
            s = re.search(r"<xm:sqref>([^<]*)</xm:sqref>", m.group(0))
            if f and s:
                dv[f.group(1).lstrip("=").lower()][name] |= _cells(s.group(1))
    series = collections.Counter()
    for f in z.namelist():
        if f.startswith("xl/charts/chart") and f.endswith(".xml"):
            series.update(re.findall(r"<c:f>([^<]*)</c:f>", z.read(f).decode("utf8")))
    return [s for s, _ in sheets], names, dv, series


def plan(path, year=None):
    groups, renames, drop = groups_for(year)
    wb = openpyxl.load_workbook(path, data_only=True)
    cs, ls = wb[CAT_SHEET], wb[OLD_SHEET]
    current = [cs.cell(r, 1).value for r in range(2, cs.max_row + 1)]
    current = [v for v in current if v not in (None, "")]

    col = lambda c: [ls.cell(r, c).value for r in range(5, ls.max_row + 1)
                     if ls.cell(r, c).value not in (None, "")]
    real = lambda xs: [v for v in xs if str(v).strip().lower() not in EXAMPLE_ROWS]
    deudas, deudas2 = real(col(3)), real(col(13))
    ahorros, ahorros2 = real(col(8)), real(col(6))
    assert deudas == deudas2, "Listas C and M differ beyond the example row"
    assert ahorros == ahorros2, "Listas H and F differ beyond the example row"

    kept = [renames.get(v, v) for v in current if v not in drop]
    missing_drop = drop - set(current)
    assert not missing_drop, "expected look-alikes not found: %r" % missing_drop
    by_key = {}
    for v in kept:
        assert key(v) not in by_key, "two categories share the key %r" % key(v)
        by_key[key(v)] = v
    gastos = []
    for g, keys in groups:
        for k in keys:
            gastos.append((by_key.pop(k), g))
    assert not by_key, "categories with no group: %r" % sorted(by_key)
    assert sorted(v for v, _ in gastos) == sorted(kept)
    return gastos, deudas, ahorros


# --------------------------------------------------------------------------
# the edit, through COM
# --------------------------------------------------------------------------

def apply_com(path, gastos, deudas, ahorros, dv_before):
    import win32com.client as win32
    excel = None
    try:
        excel = win32.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        wb = excel.Workbooks.Open(os.path.abspath(path))
        cs = wb.Worksheets(CAT_SHEET)
        cs.Cells.Clear()          # contents + formats; the tab colour is a sheet property and stays

        heads = {COL_GASTOS: "GASTOS", COL_GRUPO: "GRUPO", COL_DEUDAS: "DEUDAS",
                 COL_AHORROS: "AHORROS", COL_NOTAS: NOTES[0]}
        for c, h in heads.items():
            cell = cs.Cells(1, c)
            cell.Value = h
            cell.Font.Bold = True
            cell.Font.Color = 0xFFFFFF
            cell.Interior.Color = 0x5A3A1F     # dark blue (BGR)
        cs.Cells(1, COL_GRUPO).Interior.Color = 0x7A5A3F

        band, prev = 1, None
        for i, (v, g) in enumerate(gastos, start=2):
            if g != prev:
                band, prev = 1 - band, g
            cs.Cells(i, COL_GASTOS).Value = v
            cs.Cells(i, COL_GRUPO).Value = g
            cs.Range(cs.Cells(i, COL_GASTOS), cs.Cells(i, COL_GRUPO)).Interior.Color = BAND[band]
        for i, v in enumerate(deudas, start=2):
            cs.Cells(i, COL_DEUDAS).Value = v
        for i, v in enumerate(ahorros, start=2):
            cs.Cells(i, COL_AHORROS).Value = v
        for i, line in enumerate(NOTES[1:], start=2):
            cs.Cells(i, COL_NOTAS).Value = line
        cs.Cells(13, COL_NOTAS).Font.Bold = True

        cs.Cells(1, COL_GRUPO).Font.Italic = True
        cs.Columns(COL_GRUPO).Font.Italic = True
        cs.Columns(COL_GRUPO).Font.Color = 0x606060
        cs.Cells(1, COL_GRUPO).Font.Color = 0xFFFFFF
        for c, w in {1: 34, 2: 22, 3: 3, 4: 32, 5: 3, 6: 38, 7: 3, 8: 80}.items():
            cs.Columns(c).ColumnWidth = w
        cs.Activate()
        excel.ActiveWindow.FreezePanes = False
        cs.Range("A2").Select()
        excel.ActiveWindow.FreezePanes = True

        for nm, c in NAMES.items():
            try:
                wb.Names(nm).Delete()
            except Exception:
                pass
            wb.Names.Add(Name=nm, RefersTo="=OFFSET('%s'!$%s$2,0,0,MAX(1,COUNTA('%s'!$%s$2:$%s$1000)),1)"
                         % (CAT_SHEET, c, CAT_SHEET, c, c))

        repointed = 0
        for old, new in REPOINT.items():
            for sheet, cells in dv_before.get(old, {}).items():
                ws = wb.Worksheets(sheet)
                for (c, r) in sorted(cells):
                    rng = ws.Cells(r, c)
                    rng.Validation.Delete()
                    # positional: keyword args fail with 0x800A03EC (PHASE2 §8.9)
                    rng.Validation.Add(3, 1, 1, "=" + new)
                    rng.Validation.IgnoreBlank = True
                    rng.Validation.InCellDropdown = True
                    repointed += 1

        for i in range(wb.Names.Count, 0, -1):
            if wb.Names(i).Name.upper().startswith("PF_LISTA_"):
                wb.Names(i).Delete()
        wb.Worksheets(OLD_SHEET).Delete()

        excel.CalculateFullRebuild()
        wb.SaveAs(os.path.abspath(path), FileFormat=51)
        wb.Close(SaveChanges=False)
        excel.Quit()
        excel = None
        return repointed
    finally:
        if excel is not None:
            try:
                excel.Quit()
            except Exception:
                pass


# --------------------------------------------------------------------------
# gates
# --------------------------------------------------------------------------

def _norm(v):
    # ArrayFormula objects compare by identity, so compare what they say.
    if isinstance(v, openpyxl.worksheet.formula.ArrayFormula):
        return ("array", v.ref, v.text)
    # A full recalculation can move the 17th significant digit of a ratio.
    if isinstance(v, float):
        return round(v, 9)
    return v


def _grid(path, data_only):
    wb = openpyxl.load_workbook(path, data_only=data_only)
    out = {}
    for ws in wb.worksheets:
        if ws.title in (CAT_SHEET, OLD_SHEET):
            continue
        out[ws.title] = {(c.row, c.column): _norm(c.value) for row in ws.iter_rows()
                         for c in row if c.value is not None}
    return out


def _etl(path):
    import build_data as bd
    wb = openpyxl.load_workbook(path, data_only=True)
    months = [bd.read_month(wb, m) for m in bd.MONTHS if m in wb.sheetnames]
    debts = bd.read_debts(wb)
    savings = bd.read_savings(wb)
    blob = {"months": months, "debts": debts, "savings": savings,
            "summary": bd.read_summary(wb), "rollup": bd.read_category_rollup(wb),
            "cards": bd.read_cards(wb)}
    return json.dumps(blob, sort_keys=True, default=str)


def gates(before, after, gastos, deudas, ahorros):
    ok = True
    def gate(name, passed, detail=""):
        nonlocal ok
        ok &= passed
        print("  [%s] %s %s" % ("PASS" if passed else "FAIL", name, detail))

    sb, nb, db, chb = survey(before)
    sa, na, da, cha = survey(after)
    total = lambda d: sum(len(c) for f in d.values() for c in f.values())
    gate("dropdown coverage", total(db) == total(da), "%d -> %d cells" % (total(db), total(da)))
    gate("expense cells untouched", db["pf_categorias"] == da["pf_categorias"],
         "%d cells" % sum(map(len, da["pf_categorias"].values())))
    for new in ("PF_Deudas", "PF_Ahorros"):
        want = collections.defaultdict(set)
        for old, n in REPOINT.items():
            if n == new:
                for s, c in db.get(old, {}).items():
                    want[s] |= c
        got = da.get(new.lower(), {})
        gate(new + " covers exactly the old cells", dict(want) == dict(got),
             "%d cells" % sum(map(len, got.values())))
    gate("no PF_Lista_* rules left", not any(f.startswith("pf_lista_") for f in da))
    gate("no PF_Lista_* names left", not any(k.upper().startswith("PF_LISTA_") for k in na),
         "names: %s" % sorted(na))
    gate("Listas sheet gone, nothing else moved",
         sa == [s for s in sb if s != OLD_SHEET], str(sa))
    gate("chart series identical", chb == cha, "%d series" % sum(cha.values()))

    for label, d_o in (("formulas", False), ("cached values", True)):
        gb, ga = _grid(before, d_o), _grid(after, d_o)
        diff = [(s, k) for s in gb for k in set(gb[s]) | set(ga.get(s, {}))
                if gb[s].get(k) != ga.get(s, {}).get(k)]
        gate("every other sheet's %s unchanged" % label, not diff, "%d diffs %s" % (len(diff), diff[:5]))

    gate("dashboard ETL output identical", _etl(before) == _etl(after))

    # The dropdown must offer what the budget blocks actually hold.
    wb = openpyxl.load_workbook(after, data_only=True)
    layouts = block_layout.of_workbook(openpyxl.load_workbook(after, read_only=True))
    offered = {v for v, _ in gastos}
    budget = set()
    for m in ("Ene","Feb","Mar","Abr","May","Jun","Jul","Ago","Sep","Oct","Nov","Dic"):
        for r in layouts[m].rows:
            for c in ("L", "S"):
                v = wb[m]["%s%d" % (c, r)].value
                if isinstance(v, str) and v.strip():
                    budget.add(v)
    gate("every budgeted category is in the dropdown", budget <= offered,
         "missing: %r" % sorted(budget - offered))
    cs = wb[CAT_SHEET]
    read = lambda c: [cs.cell(r, c).value for r in range(2, cs.max_row + 1) if cs.cell(r, c).value]
    gate("Categorias holds exactly the planned lists",
         read(1) == [v for v, _ in gastos] and read(4) == deudas and read(6) == ahorros,
         "%d gastos / %d deudas / %d ahorros" % (len(read(1)), len(read(4)), len(read(6))))
    return ok


def main(out):
    src = p.current_workbook()
    before = out + ".before.xlsx"
    shutil.copy2(src, before)                 # freeze the exact bytes we plan against
    gastos, deudas, ahorros = plan(before, p.workbook_year(src))
    _, _, dv, _ = survey(before)
    print("gastos %d (in %d groups) / deudas %d / ahorros %d"
          % (len(gastos), len({g for _, g in gastos}), len(deudas), len(ahorros)))
    shutil.copy2(before, out)
    print("cells repointed: %d" % apply_com(out, gastos, deudas, ahorros, dv))
    print("gates:")
    passed = gates(before, out, gastos, deudas, ahorros)
    print("ALL GATES PASS" if passed else "GATES FAILED -- do not promote")
    print("wrote:", out)
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main(sys.argv[1])
