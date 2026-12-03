# -*- coding: utf-8 -*-
"""
Excel for Mac as the write path's hands: open a workbook in Excel, check the
cells a change is about to touch, apply it with Excel's own commands, let
Excel recalculate, save and close. The Mac's equivalent of COM (PHASE2.md
§13). write.py drives this; nothing here takes a snapshot or verifies the
result.

Why AppleScript run by osascript, and why it looks the way it does:

  * Nothing a change carries is written into the script's source. Values
    travel as arguments, one operation per argument with tab-separated
    fields, so no emoji depends on the source encoding. Numbers travel as two
    digit strings, numerator and denominator (1234.56 -> "123456" "100"), so
    no decimal point meets a Spanish-locale parser. A division of two whole
    reals gives the same double as the literal.
  * Every guard runs before the first change. A guard compares a cell with
    what the plan says is there. Text is compared considering case and every
    character; numbers within half a centavo; dates by serial number.
  * Text and numbers are written with `value`, formulas with `formula` (the
    en-US form, as in VBA), dates as a serial number plus a number format.
    Nothing is left to the typing parser that misread the ledger's dates.
  * A category is copied inside Excel from its `Categorias` cell, so its
    string never leaves Excel.
  * On any error the workbook is closed without saving. With AutoSave on (a
    OneDrive file) edits already made may have been saved; that is why
    write.py runs every plan on a copy first and gates the live file after.
"""

import os
import re
import subprocess
import tempfile
import time

APP = "Microsoft Excel"

SCRIPT = r'''
on split(t, d)
	set oldDelims to AppleScript's text item delimiters
	set AppleScript's text item delimiters to d
	set parts to text items of t
	set AppleScript's text item delimiters to oldDelims
	return parts
end split

on num(m, d)
	return (m as real) / (d as real)
end num

on guardCell(wbName, f)
	set sheetName to item 2 of f
	set addr to item 3 of f
	set gk to item 4 of f
	tell application "Microsoft Excel"
		set rg to range addr of worksheet sheetName of workbook wbName
		set v to value of rg
		set v2 to value2 of rg
	end tell
	set loc to sheetName & "!" & addr
	if gk is "empty" then
		if v is not "" then error "GUARD " & loc & ": expected an empty cell" number 9101
	else if gk is "text" then
		considering case, diacriticals, hyphens, punctuation and white space
			if class of v is not text or v is not (item 5 of f) then error "GUARD " & loc & ": the text is not what the plan expects" number 9102
		end considering
	else if gk is "number" then
		if class of v is not real and class of v is not integer then error "GUARD " & loc & ": expected a number" number 9103
		set x to my num(item 5 of f, item 6 of f)
		set dv to v - x
		if dv < 0 then set dv to -dv
		if dv > 0.005 then error "GUARD " & loc & ": the number is not what the plan expects" number 9104
	else if gk is "date" then
		if class of v2 is not real and class of v2 is not integer then error "GUARD " & loc & ": expected a date" number 9105
		if (v2 as integer) is not ((item 5 of f) as integer) then error "GUARD " & loc & ": the date is not what the plan expects" number 9106
	else
		error "unknown guard kind " & gk number 9107
	end if
end guardCell

on change(wbName, f)
	set k to item 1 of f
	set sheetName to item 2 of f
	set addr to item 3 of f
	tell application "Microsoft Excel"
		set ws to worksheet sheetName of workbook wbName
		if k is "copy" then
			copy range (range addr of ws) destination (range (item 4 of f) of ws)
		else if k is "clear" then
			-- `clear contents` and `clear range` do nothing here, silently
			-- (measured 2026-09-23). An empty value leaves a truly empty
			-- cell that keeps its format.
			set value of range addr of ws to ""
		else if k is "number" then
			set value of range addr of ws to my num(item 4 of f, item 5 of f)
		else if k is "text" then
			set value of range addr of ws to (item 4 of f)
		else if k is "formula" then
			set formula of range addr of ws to (item 4 of f)
		else if k is "date" then
			set value of range addr of ws to ((item 4 of f) as real)
			set number format of range addr of ws to (item 5 of f)
		else if k is "category" then
			-- Through a variable: `set value of X to (value of Y)` in one line
			-- writes an empty cell (measured 2026-09-23).
			set catText to value of range ("A" & (item 4 of f)) of worksheet "Categorias" of workbook wbName
			if catText is "" then error "Categorias!A" & (item 4 of f) & " is empty" number 9109
			set value of range addr of ws to catText
		else if k is "card" then
			-- A card label, from its cell in the TARJETAS list (item 4 is the cell, e.g. J3).
			set cardText to value of range (item 4 of f) of worksheet "Categorias" of workbook wbName
			if cardText is "" then error "Categorias!" & (item 4 of f) & " is empty" number 9109
			set value of range addr of ws to cardText
		else if k is "color" then
			set color of font object of range addr of ws to {(item 4 of f) as integer, (item 5 of f) as integer, (item 6 of f) as integer}
		else if k is "format" then
			set number format of range addr of ws to (item 4 of f)
		else
			error "unknown operation " & k number 9108
		end if
	end tell
end change

on run argv
	set wbName to item 1 of argv
	set ops to rest of argv
	try
		tell application "Microsoft Excel"
			if read only of workbook wbName then error "READ-ONLY: the workbook opened read-only" number 9100
		end tell
		repeat with op in ops
			set f to my split(op as text, tab)
			if item 1 of f is "guard" then my guardCell(wbName, f)
		end repeat
		repeat with op in ops
			set f to my split(op as text, tab)
			if item 1 of f is not "guard" then my change(wbName, f)
		end repeat
		tell application "Microsoft Excel"
			calculate
			save workbook wbName
			close workbook wbName saving no
		end tell
		return "OK"
	on error msg number n
		tell application "Microsoft Excel"
			try
				close workbook wbName saving no
			end try
		end tell
		error msg number n
	end try
end run
'''


class ExcelError(RuntimeError):
    pass


def _osascript(args, timeout=300):
    r = subprocess.run(["osascript"] + args, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        # osascript prefixes the temp script's path and a character range; the
        # message worth reading is what follows "error:".
        msg = (r.stderr or r.stdout).strip()
        raise ExcelError(re.sub(r"^.*?(?:execution|script) error: ", "", msg))
    return r.stdout.strip()


def open_workbooks():
    """Names of the workbooks Excel has open, or [] when Excel is not running."""
    running = subprocess.run(["pgrep", "-x", APP], capture_output=True).returncode == 0
    if not running:
        return []
    out = _osascript(["-e", f'tell application "{APP}" to get name of every workbook'])
    if out in ("", "missing value"):
        return []
    return [n.strip() for n in out.split(", ")]


def ensure_closed(path):
    name = os.path.basename(path)
    lock = os.path.join(os.path.dirname(path), "~$" + name)
    if name in open_workbooks() or os.path.exists(lock):
        raise ExcelError(f"{name} is open in Excel on this Mac. Close it first; "
                         "the write path never edits a workbook someone has open.")


def prepare_copy(path):
    """A copy made from a sandboxed app can carry quarantine; Excel may then open
    it read-only (Protected View)."""
    subprocess.run(["xattr", "-d", "com.apple.quarantine", path], capture_output=True)


def apply(path, encoded_ops, wait=90):
    """Open `path` in Excel, run the guards, then the changes; recalculate, save,
    close. `encoded_ops` come from write.load_plan(). Raises ExcelError on any
    failure, having closed the workbook without saving."""
    name = os.path.basename(path)
    ensure_closed(path)
    subprocess.run(["open", "-a", APP, path], check=True)
    deadline = time.time() + wait
    while name not in open_workbooks():
        if time.time() > deadline:
            raise ExcelError(f"Excel did not open {name} within {wait}s")
        time.sleep(1)
    with tempfile.NamedTemporaryFile("w", suffix=".applescript", delete=False, encoding="utf-8") as fh:
        fh.write(SCRIPT)
        script = fh.name
    try:
        return _osascript([script, name] + list(encoded_ops))
    except ExcelError:
        # A script that fails to compile never reaches its own error handler,
        # so make sure nothing is left open, and nothing saved.
        if name in open_workbooks():
            subprocess.run(["osascript", "-e", f'tell application "{APP}" to close workbook "{name}" saving no'],
                           capture_output=True)
        raise
    finally:
        os.remove(script)
