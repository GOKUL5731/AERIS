"""Build a verified workbook from selected data, without modifying its source."""

from contextlib import closing
from datetime import datetime, time, timedelta
from io import BytesIO
import math
from pathlib import Path

from backend.live_data import LIMIT, WIDTH, TableError, checked_book, table


def tidy(value):
    if isinstance(value, str):
        value = value.strip()
        if len(value) > 4096:
            raise TableError("A cell exceeds 4,096 characters.")
        return value or None
    if isinstance(value, (dict, list)):
        raise TableError(
            "Choose flat records. Nested lists and objects need their own table."
        )
    if isinstance(value, float) and not math.isfinite(value):
        raise TableError("Replace non-finite numbers before converting this file.")
    if type(value) is int and abs(value) >= 10**15:
        return str(value)
    if isinstance(value, timedelta):
        raise TableError("Convert durations to seconds before cleaning this workbook.")
    return value


def worksheets(path, skip):
    if path.suffix.lower() != ".xlsx":
        with closing(table(path)) as source:
            yield "Data", source
        return
    with closing(checked_book(path, False)) as book:
        if len(book.worksheets) > 24:
            raise TableError("Select a workbook with at most 24 worksheets.")
        for sheet in book.worksheets:
            if sheet.sheet_state != "visible":
                skip.append(("Hidden sheet", None, None, "Excluded"))
                continue
            if (sheet.max_row or 0) > LIMIT + 1 or (sheet.max_column or 0) > WIDTH:
                raise TableError(
                    "Choose up to 10,000 rows and 64 columns per worksheet."
                )

            def values():
                for row in sheet.iter_rows():
                    for cell in row:
                        if cell.data_type in ("f", "e"):
                            raise TableError(
                                f"Found a formula or error in {sheet.title} at {cell.coordinate}. Use a values-only copy or ask for a data report."
                            )
                    yield [cell.value for cell in row]

            yield sheet.title, values()


def transform(source, name, log, stop, remove_duplicates, counts):
    rows = []
    seen = {}
    for pos, raw in enumerate(source, 1):
        if pos % 100 == 1:
            stop()
        if pos > LIMIT + 1 or len(raw) > WIDTH:
            raise TableError("Use up to 10,000 rows and 64 columns per worksheet.")
        counts["cells"] += len(raw)
        if counts["cells"] > 650000:
            raise TableError("Clean up to 650,000 cells at a time.")
        values = tuple(tidy(v) for v in raw)
        if not any(v is not None for v in values):
            counts["blank"] += 1
            log.append((name, pos, None, "Blank row removed"))
            continue
        trimmed = sum(isinstance(v, str) and v.strip() != v for v in raw)
        counts["trim"] += trimmed
        if not rows:
            values = tuple(str(v) if v is not None else "" for v in values)
            if not all(values) or len(set(v.casefold() for v in values)) != len(values):
                raise TableError(f"Use unique nonempty column headings in {name}.")
        else:
            if len(values) != len(rows[0]):
                raise TableError(f"Column count changed in {name} at row {pos}.")
            key = tuple((type(v), v) for v in values)
            if key in seen:
                counts["duplicates"] += 1
                if remove_duplicates:
                    log.append(
                        (
                            name,
                            pos,
                            None,
                            f"Duplicate removed. First source row {seen[key]}",
                        )
                    )
                    continue
                log.append(
                    (
                        name,
                        pos,
                        len(rows) + 1,
                        f"Duplicate kept. First source row {seen[key]}",
                    )
                )
            else:
                seen[key] = pos
            counts["missing"] += values.count(None)
        if trimmed:
            log.append((name, pos, len(rows) + 1, f"Trimmed {trimmed} cells"))
        rows.append(values)
    return rows


def write_tab(book, name, rows, formats, stop):
    sheet = book.add_worksheet(name)
    sheet.freeze_panes(1, 0)
    sheet.hide_gridlines(2)
    sheet.set_tab_color("#B8461E")
    widths = [14] * len(rows[0])
    for i, row in enumerate(rows):
        if i % 100 == 0:
            stop()
        for j, value in enumerate(row):
            if value is None:
                continue
            style = "header" if not i else "even" if i % 2 == 0 else "odd"
            if isinstance(value, datetime):
                style = "date"
            elif isinstance(value, time):
                style = "time"
            widths[j] = max(widths[j], min(64, len(str(value)) + 4))
            if isinstance(value, str):
                sheet.write_string(i, j, value, formats[style])
            else:
                sheet.write(i, j, value, formats[style])
    for j, width in enumerate(widths):
        sheet.set_column(j, j, width)
    sheet.set_row(0, 26)
    if len(rows) > 1:
        sheet.autofilter(0, 0, len(rows) - 1, len(widths) - 1)


def verify(payload, tabs, stop):
    import openpyxl

    with closing(
        openpyxl.load_workbook(
            BytesIO(payload), read_only=True, data_only=False, keep_links=False
        )
    ) as book:
        if book.sheetnames != list(tabs):
            raise TableError("The exported worksheet list did not match.")
        for name, expected in tabs.items():
            sheet = book[name]
            if sheet.max_row != len(expected) or sheet.max_column != len(expected[0]):
                raise TableError("The exported table dimensions did not match.")
            for i, row in enumerate(sheet.iter_rows()):
                if i % 100 == 0:
                    stop()
                for cell, value in zip(row, expected[i]):
                    if cell.data_type in ("f", "e") or cell.value != value:
                        raise TableError(
                            f"Could not verify {name} at output row {i + 1}. The original is unchanged."
                        )


def clean(path, stop, remove_duplicates=False, destination=None):
    from xlsxwriter import Workbook

    path = Path(path)
    stop()
    counts = dict(blank=0, duplicates=0, missing=0, trim=0, cells=0)
    tabs = {}
    log = []
    for name, source in worksheets(path, log):
        rows = transform(source, name, log, stop, remove_duplicates, counts)
        if rows:
            tabs[name] = rows
        else:
            log.append((name, None, None, "Empty sheet excluded"))
    if not tabs:
        raise TableError("No visible data found.")
    total = sum(len(tab) - 1 for tab in tabs.values())
    if total == 0:
        raise TableError("No data rows found.")

    def count(n, unit):
        return f"{n:,} {unit}" + ("" if n == 1 else "s")

    summary = count(total, "row") + " saved in a new Excel workbook."
    if counts["trim"]:
        summary += " Trimmed " + count(counts["trim"], "cell") + "."
    if counts["blank"]:
        summary += " Removed " + count(counts["blank"], "blank row") + "."
    if counts["duplicates"]:
        verb = "Removed" if remove_duplicates else "Kept"
        summary += f" {verb} " + count(counts["duplicates"], "duplicate row") + "."
    elif remove_duplicates:
        summary += " No duplicates found."
    if counts["missing"]:
        summary += " Left " + count(counts["missing"], "missing cell") + " blank."
    if any(row[0] == "Hidden sheet" for row in log):
        summary += " Hidden sheets were excluded."
    title = "Cleaning log"
    suffix = 1
    while title.casefold() in {n.casefold() for n in tabs}:
        suffix += 1
        title = f"Cleaning log {suffix}"
    tabs[title] = [
        ("Worksheet", "Source row", "Output row", "Change"),
        *(log or [("All", None, None, "No changes needed")]),
    ]
    stream = BytesIO()
    with Workbook(
        stream,
        {"in_memory": True, "strings_to_urls": False, "strings_to_formulas": False},
    ) as book:
        formats = {
            "header": book.add_format(
                {
                    "bold": True,
                    "font_color": "#FFFFFF",
                    "bg_color": "#162435",
                    "valign": "vcenter",
                }
            ),
            "even": book.add_format({"bg_color": "#F1F5F7"}),
            "odd": book.add_format({}),
            "date": book.add_format({"num_format": "yyyy-mm-dd hh:mm:ss"}),
            "time": book.add_format({"num_format": "hh:mm:ss"}),
        }
        for name, rows in tabs.items():
            write_tab(book, name, rows, formats, stop)
    payload = stream.getvalue()
    verify(payload, tabs, stop)
    stop()
    from backend.table_results import publish

    target = publish("workbook", payload, stop, destination)
    return summary + "\nVerified Excel copy saved in " + str(target)
