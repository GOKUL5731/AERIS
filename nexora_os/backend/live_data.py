"""Offline tabular analysis. Expressions, macros and HTML in imported cells stay inert."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from contextlib import closing
from datetime import datetime
import csv
import html
import json
import math
import re
import statistics
import zipfile
from itertools import islice
from pathlib import Path


LIMIT = 10000
WIDTH = 64


class TableError(ValueError):
    """A safe validation message to display to the operator."""


def xml_records(path):
    from defusedxml import ElementTree
    from defusedxml.common import DefusedXmlException

    try:
        root = ElementTree.parse(path, forbid_dtd=True).getroot()
    except (ElementTree.ParseError, DefusedXmlException) as exc:
        raise TableError("Choose a valid XML file without DTDs or entities.") from exc
    if not len(root) or len(root) > LIMIT or len({row.tag for row in root}) != 1:
        raise TableError("Choose an XML list of up to 10,000 records of the same type.")
    if root.text and root.text.strip():
        raise TableError("Use flat XML records without mixed text.")
    rows = []
    for row in root:
        if (row.text or "").strip() or (row.tail or "").strip():
            raise TableError("Use flat XML records without mixed text.")
        record = {"@" + name: value for name, value in row.attrib.items()}
        for cell in row:
            if (
                len(cell)
                or cell.attrib
                or cell.tag in record
                or (cell.tail or "").strip()
            ):
                raise TableError("Use unique, flat XML fields without nested records.")
            record[cell.tag] = cell.text
        rows.append(record)
    return rows


def read_database(path, stop, include):
    import sqlite3

    if path.stat().st_size > 12 * 1024**2:
        raise TableError("Maximum file size is 12 MiB.")
    if any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-journal")):
        raise TableError("Choose a closed SQLite database or a standalone backup.")
    skipped = []
    try:
        with closing(
            sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            names = [
                r[0]
                for r in db.execute(
                    "SELECT name FROM pragma_table_list WHERE schema='main' AND type='table' AND name NOT GLOB 'sqlite_*' ORDER BY name LIMIT 25"
                )
            ]
            if len(names) > 24:
                raise TableError("Choose a database with at most 24 user tables.")
            for name in names:
                stop()
                try:
                    quoted = '"' + name.replace('"', '""') + '"'
                    if any(c[-1] for c in db.execute(f"PRAGMA table_xinfo({quoted})")):
                        raise TableError(
                            "Generated or hidden columns are not analyzed."
                        )
                    cursor = db.execute(f"SELECT * FROM {quoted} LIMIT {LIMIT + 1}")

                    def records():
                        yield [column[0] for column in cursor.description]
                        for row in cursor:
                            if any(isinstance(item, bytes) for item in row):
                                raise TableError("Binary values are not supported.")
                            yield row

                    data = read_sheet(records(), stop, name)
                except TableError as exc:
                    skipped.append((name, str(exc)))
                    continue
                include(data)
    except sqlite3.Error as exc:
        raise TableError(
            "Could not read this SQLite database. Choose a standalone, unencrypted backup."
        ) from exc
    return skipped


def table(path):
    if path.stat().st_size > 12 * 1024**2:
        raise TableError("Maximum file size is 12 MiB.")
    ext = path.suffix.lower()
    if ext == ".xlsx":
        with closing(checked_book(path, True)) as book:
            sheet = next(
                (sheet for sheet in book.worksheets if sheet.sheet_state == "visible"),
                None,
            )
            if sheet is None:
                raise TableError("No visible sheets.")
            if (sheet.max_column or 0) > WIDTH or (sheet.max_row or 0) > LIMIT + 1:
                raise TableError("Use up to 64 columns and 10,000 data rows.")
            yield from sheet.iter_rows(values_only=True)
    elif ext in (".csv", ".tsv"):
        with path.open(encoding="utf-8-sig", newline="") as stream:
            yield from csv.reader(
                stream, delimiter="\t" if ext == ".tsv" else ",", strict=True
            )
    elif ext in (".json", ".xml"):
        rows = (
            xml_records(path)
            if ext == ".xml"
            else json.loads(path.read_text(encoding="utf-8-sig"))
        )
        if (
            not isinstance(rows, list)
            or not rows
            or not all(isinstance(r, dict) for r in rows)
        ):
            raise TableError("Choose a JSON list of records.")
        columns = list(dict.fromkeys(key for r in rows for key in r))
        yield columns
        for row in rows:
            yield [row.get(k) for k in columns]
    else:
        raise TableError("Choose CSV, TSV, XLSX, JSON or flat XML.")


def checked_book(path, cached):
    import openpyxl

    if path.stat().st_size > 12 * 1024**2:
        raise TableError("Maximum file size is 12 MiB.")
    with zipfile.ZipFile(path) as z:
        if sum(info.file_size for info in z.infolist()) > 64 * 1024**2:
            raise TableError("Workbook is too large when expanded.")
    return openpyxl.load_workbook(
        path, read_only=True, data_only=cached, keep_links=False
    )


@dataclass
class Sheet:
    name: str
    columns: tuple = ()
    rows: list = field(default_factory=list)
    positions: list = field(default_factory=list)
    formulas: int = 0
    uncached: list = field(default_factory=list)
    errors: list = field(default_factory=list)


def read_sheet(stream, stop, name="", expressions=None):
    data = Sheet(name)
    total = 0
    for i, row in enumerate(islice(stream, LIMIT + 2)):
        if i % 128 == 0:
            stop()
        if i > LIMIT or len(row) > WIDTH or not row:
            raise TableError(
                "Use a rectangular table up to 10,000 rows and 64 columns."
            )
        if expressions is not None:
            original = next(expressions, ())
            values = []
            for idx, cell in enumerate(row):
                if idx < len(original) and original[idx].data_type == "f":
                    data.formulas += 1
                    if cell.value is None:
                        data.uncached.append(original[idx].coordinate)
                if cell.data_type == "e":
                    data.errors.append(cell.coordinate)
                    values.append(None)
                else:
                    values.append(cell.value)
            row = values
        values = tuple("" if v is None else str(v).strip() for v in row)
        total += sum(map(len, values))
        if total > 12_000_000:
            raise TableError("Table text exceeds 12 million characters.")
        if any(len(v) > 4096 for v in values):
            raise TableError("A cell exceeds 4,096 characters.")
        if i == 0:
            data.columns = values
            if not all(values) or len(set(x.casefold() for x in values)) != len(values):
                raise TableError("Provide unique column headings.")
        elif len(values) != len(data.columns):
            raise TableError(f"Column count changed at row {i + 1}.")
        elif any(values):
            data.rows.append(values)
            data.positions.append(i + 1)
    if not data.rows:
        if data.uncached or data.errors:
            raise TableError(
                f"No usable rows. {len(data.uncached)} formulas without saved results and {len(data.errors)} Excel errors."
            )
        raise TableError("No data rows found.")
    return data


def load(path, stop):
    with closing(table(path)) as rows:
        data = read_sheet(rows, stop)
    return data.columns, data.rows


def number(value):
    try:
        result = float(value)
        if math.isfinite(result) and abs(result) < 1e150:
            return result
    except ValueError:
        pass
    return None


def fmt(x):
    return f"{x:,.6g}"


def issue(label, items):
    if not items:
        return ""
    shown = ", ".join(str(i) for i in items[:10])
    if len(items) > 10:
        shown += f" and {len(items) - 10:,} more"
    return f'<p class="issue"><b>{label}</b> {html.escape(shown)}</p>'


def bars(title, pairs):
    peak = max(n for _, n in pairs)
    parts = [f"<figure><figcaption>{title}</figcaption>"]
    for label, n in pairs:
        parts.append(
            f'<div class="bar"><span>{html.escape(label)}</span><i style="width:{100 * n / peak:.3f}%"></i><b>{n:,}</b></div>'
        )
    return "".join(parts) + "</figure>"


def distribution(numbers):
    lo, hi = min(numbers), max(numbers)
    if hi == lo:
        return ""
    counts = Counter(numbers)
    if len(counts) <= 7:
        return bars("Rows by value", [(fmt(x), n) for x, n in sorted(counts.items())])
    bins = [0] * 6
    if all(n.is_integer() for n in numbers) and max(abs(lo), abs(hi)) < 1e12:
        width = math.ceil((hi - lo + 1) / 6)
        for x in numbers:
            bins[int((x - lo) // width)] += 1
        return bars(
            "Rows by range",
            [
                (
                    f"{int(lo + i * width):,} – {int(min(hi, lo + (i + 1) * width - 1)):,}",
                    n,
                )
                for i, n in enumerate(bins)
                if lo + i * width <= hi
            ],
        )
    for x in numbers:
        bins[min(5, int((x - lo) / (hi - lo) * 6))] += 1
    edges = [lo + (hi - lo) * i / 6 for i in range(7)]
    return bars(
        "Rows by range",
        [
            (f"{fmt(edges[i])} to {'< ' if i < 5 else ''}{fmt(edges[i + 1])}", n)
            for i, n in enumerate(bins)
        ],
    )


def month_keys(sheet):
    for i, column in enumerate(sheet.columns):
        dates = [row[i] for row in sheet.rows]
        try:
            keys = [
                datetime.fromisoformat(v.removesuffix("Z")).strftime("%Y-%m")
                if v
                else None
                for v in dates
            ]
        except ValueError:
            continue
        if len(set(keys) - {None}) >= 2:
            return column, keys


def trend(dates, numbers):
    if not dates:
        return ""
    label, keys = dates
    groups = defaultdict(list)
    for key, x in zip(keys, numbers):
        if key and x is not None:
            groups[key].append(x)
    if len(groups) < 2:
        return ""
    series = sorted((k, statistics.mean(v)) for k, v in groups.items())[-12:]
    lo, hi = min(v for _, v in series), max(v for _, v in series)
    months = [int(k[:4])*12+int(k[5:]) for k,_ in series]
    gaps = months[-1]-months[0]+1-len(series)
    points = [
        (8 + 464 * (months[i]-months[0]) / (months[-1]-months[0]),
         48 if hi == lo else 88 - 80 * (value - lo) / (hi - lo))
        for i, (_, value) in enumerate(series)
    ]
    segments = "".join(f'<line x1="{x:.2f}" y1="{y:.2f}" x2="{u:.2f}" y2="{v:.2f}"/>'
                       for i,((x,y),(u,v)) in enumerate(zip(points,points[1:]))
                       if months[i+1]-months[i]==1)
    change = series[-1][1]-series[0][1]
    delta = ("+" if change>0 else "")+fmt(change)
    warning = f" · {gaps} missing month{'s' if gaps!=1 else ''}" if gaps else ""
    dots = "".join(
        f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4"><title>{key} · {fmt(v)}</title></circle>'
        for (x, y), (key, v) in zip(points, series)
    )
    values = "".join(
        f"<li>{key} · {fmt(v)} ({len(groups[key]):,} rows)</li>" for key, v in series
    )
    return f"""<figure><figcaption>Monthly mean by {html.escape(label)} · latest {len(series)} observed months</figcaption>
    <div class="delta">First to last mean · {delta}{warning}</div>
    <svg viewBox="0 0 480 96" role="img" aria-label="Monthly means"><g stroke="currentColor" stroke-width="2">{segments}</g>{dots}</svg>
    <div class="axis"><span>{series[0][0]} · {fmt(series[0][1])}</span><span>{series[-1][0]} · {fmt(series[-1][1])}</span></div>
    <details><summary>Monthly values</summary><ul>{values}</ul></details></figure>"""


def profile(sheet, idx, dates):
    values = [row[idx] for row in sheet.rows]
    missing = [pos for pos, v in zip(sheet.positions, values) if not v]
    parsed = [number(v) if v else None for v in values]
    numeric = [x for x in parsed if x is not None]
    counts = Counter(v for v in values if v)
    summary = f"{len(counts):,} distinct"
    plot = ""
    warnings = issue("Missing on rows", missing)
    if dates and sheet.columns[idx] == dates[0]:
        months = Counter(key for key in dates[1] if key)
        summary += f" · {min(months)} to {max(months)}"
        plot = bars(
            "Rows per month · latest observed months", sorted(months.items())[-12:]
        )
    elif numeric and re.search(r"(?:^|[\s_-])(id|code|phone|postcode|zip|pin|isbn|sku)$",sheet.columns[idx],re.I):
        summary += " · treated as identifiers"
    elif numeric and len(numeric) + len(missing) == len(values):
        summary = f"Mean {fmt(statistics.mean(numeric))} · median {fmt(statistics.median(numeric))} · range {fmt(min(numeric))} to {fmt(max(numeric))}"
        if len(numeric) >= 4:
            q1, _, q3 = statistics.quantiles(numeric, method="inclusive")
            margin = (q3 - q1) * 1.5
            outside = [
                pos
                for pos, x in zip(sheet.positions, parsed)
                if x is not None and not q1 - margin <= x <= q3 + margin
            ]
            summary += f" · {len(outside):,} potential outliers"
            warnings += issue("Check rows", outside)
        plot = distribution(numeric) + trend(dates, parsed)
    elif numeric:
        summary += f" · mixed values ({len(numeric):,} numeric)"
        warnings += issue(
            "Non-numeric on rows",
            [
                pos
                for pos, v, x in zip(sheet.positions, values, parsed)
                if v and x is None
            ],
        )
    elif 1 < len(counts) < len(values) - len(missing) and max(map(len, counts)) <= 70:
        plot = bars("Most frequent values · rows", counts.most_common(5))
    return f"""<article><h3>{html.escape(sheet.columns[idx])}</h3>
      <small>{len(missing):,} missing · {summary}</small>{warnings}{plot}</article>"""


def quality(duplicates, missing):
    return f"{duplicates:,} duplicate row{'s' if duplicates != 1 else ''} · {missing:,} missing cell{'s' if missing != 1 else ''}"


def section(sheet, stop):
    seen = set()
    duplicates = []
    for pos, row in zip(sheet.positions, sheet.rows):
        if row in seen:
            duplicates.append(pos)
        seen.add(row)
    missing = sum(row.count("") for row in sheet.rows)
    summary = f"{len(sheet.rows):,} data rows · {len(sheet.columns)} columns · {quality(len(duplicates), missing)}"
    output = [
        f"<h2>{html.escape(sheet.name)}</h2><p>{summary}</p>",
        issue("Repeated rows", duplicates),
    ]
    if sheet.formulas:
        output.append(
            f"<small>{sheet.formulas:,} formula cells · {len(sheet.uncached):,} without a saved result</small>"
        )
    output.extend(
        [
            issue("No saved result", sheet.uncached),
            issue("Excel errors", sheet.errors),
            '<div class="grid">',
        ]
    )
    dates = month_keys(sheet)
    for i in range(len(sheet.columns)):
        stop()
        output.append(profile(sheet, i, dates))
    output.append("</div>")
    review = []
    if duplicates:
        review.append(f"Check {len(duplicates):,} repeated row{'s' if len(duplicates)!=1 else ''} before calculating totals.")
    if missing:
        n,idx = max((sum(not row[i] for row in sheet.rows),i) for i in range(len(sheet.columns)))
        review.append(f"{sheet.columns[idx]} has {n:,} missing value{'s' if n!=1 else ''} across {len(sheet.rows):,} rows ({n/len(sheet.rows):.1%}).")
    if sheet.uncached or sheet.errors:
        review.append("Resolve spreadsheet errors and recalculate formulas in the source workbook before relying on these results.")
    return summary, "".join(output), len(duplicates), missing, review


STYLE = """
:root{color-scheme:light;background:#f6f4f0;color:#272522;font:16px/1.5 'Segoe UI',system-ui,sans-serif}
body{max-width:1080px;margin:auto;padding:4vw;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
header{color:#a13810;font-weight:700;letter-spacing:.13em;font-size:.8rem;border-top:4px solid;padding-top:1rem}
h1,h2,h3{line-height:1.15;margin-bottom:.45rem;letter-spacing:-.025em}
h2{margin-top:2rem}h3{margin-top:0;font-size:1.25rem}
a{color:#853713;text-underline-offset:4px;margin-right:16px;display:inline-block;padding:6px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:14px}
article{background:white;border:1px solid #dedbd5;border-radius:14px;padding:20px;min-width:0;break-inside:avoid}
small,figcaption,.axis,details{color:#57534f;font-size:.89rem}
.issue{color:#883513;font-size:.91rem;background:#fff2e4;border-left:3px solid #c25119;padding:8px 12px}
figure{margin:18px 0 4px;border-top:1px solid #e4ded9;padding-top:12px}
figcaption{font-weight:600;margin-bottom:8px}.bar{display:grid;grid-template-columns:40% 1fr 46px;align-items:center;gap:6px;font-size:.85rem;padding:3px 0}
.bar i{background:#c64b19;height:10px;border-radius:0 4px 4px 0}
.bar b{text-align:right}svg{width:100%;color:#19655e;fill:currentColor}.axis{display:flex;justify-content:space-between;gap:5px}summary{cursor:pointer;padding-top:10px}
@media print{body{padding:0}.bar i{print-color-adjust:exact}nav{display:none}}
.overview{background:#211e1c;color:#fff9f2;padding:clamp(16px,3vw,32px);border-radius:16px;margin:22px 0}
.overview h2{margin:0 0 18px}.overview a{color:#ffb186;font-weight:600}
.overview p{margin:0;padding:12px 0;border-top:1px solid #ffffff36}
.delta{color:#19655e;font-weight:600;font-size:.9rem;margin-bottom:10px}
@media print{.overview,.overview a{background:white;color:black}.overview{padding:0}}
"""


def visit_tables(path, stop, include):
    """Read valid tables one at a time for both reports and spoken questions."""
    omitted = []
    hidden = 0
    database = path.suffix.lower() in (".db", ".sqlite", ".sqlite3")
    if database:
        omitted = read_database(path, stop, include)
    elif path.suffix.lower() == ".xlsx":
        with (
            closing(checked_book(path, True)) as book,
            closing(checked_book(path, False)) as raw,
        ):
            visible = [
                sheet for sheet in book.worksheets if sheet.sheet_state == "visible"
            ]
            hidden = len(book.worksheets) - len(visible)
            if len(visible) > 24:
                raise TableError("Use up to 24 visible worksheets per workbook.")
            for sheet in visible:
                stop()
                try:
                    if (sheet.max_column or 0) > WIDTH or (
                        sheet.max_row or 0
                    ) > LIMIT + 1:
                        raise TableError(
                            "Use up to 64 columns and 10,000 data rows per sheet."
                        )
                    data = read_sheet(
                        sheet.iter_rows(),
                        stop,
                        sheet.title,
                        raw[sheet.title].iter_rows(),
                    )
                except TableError as exc:
                    omitted.append((sheet.title, str(exc)))
                    if len(visible) == 1:
                        raise
                    continue
                include(data)
    else:
        with closing(table(path)) as source:
            include(read_sheet(source, stop, "Column profiles"))
    return hidden, omitted


def render_report(path, stop, *, snapshot=None):
    path = Path(path)
    stop()
    sections = []
    nav = []
    summaries = []
    notices = []
    rows = hidden = skipped = repeated = blanks = 0

    def include(sheet):
        nonlocal rows, repeated, blanks
        summary, body, duplicates, missing, review = section(sheet, stop)
        repeated += duplicates
        blanks += missing
        rows += len(sheet.rows)
        summaries.append(summary)
        target = f"sheet-{len(summaries)}"
        if review:
            notices.append((missing+duplicates,f'<p><a href="#{target}">{html.escape(sheet.name)}</a><br>{html.escape(" ".join(review))}</p>'))
        nav.append(f'<a href="#{target}">{html.escape(sheet.name)}</a>')
        sections.append(f'<section id="{target}">{body}</section>')

    database = path.suffix.lower() in (".db", ".sqlite", ".sqlite3")
    title = path.name
    if snapshot is None:
        hidden, omitted = visit_tables(path, stop, include)
    else:
        title = snapshot["title"]
        omitted = []
        for table in snapshot["tables"]:
            stop()
            include(Sheet(table["name"], tuple(table["columns"]),
                          list(map(tuple, table["rows"])), table["positions"]))
    skipped = len(omitted)
    for name, reason in omitted:
        sections.append(
            f'<p class="issue">Skipped {html.escape(name)} · {html.escape(reason)}</p>'
        )
    if not summaries:
        raise TableError(
            "No usable tables. Check headers, data rows and supported cell types."
        )
    headline = (
        summaries[0]
        if len(summaries) == 1
        else f"{rows:,} data rows across {len(summaries)} "
        + ("tables" if database else "worksheets")
    )
    if len(summaries) > 1:
        headline += f" · {quality(repeated, blanks)}"
    if database:
        headline += " · read-only SQLite"
    if skipped:
        headline += f" · {skipped} skipped"
    if hidden:
        headline += f" · {hidden} hidden sheet{'s' if hidden != 1 else ''} excluded"
    notes = "Blank rows are ignored. Duplicate rows match after trimming surrounding spaces. Outliers fall more than 1.5 interquartile ranges beyond the quartiles."
    if database:
        notes += " SQLite analysis excludes internal tables, views and virtual tables. Row numbers refer to query results with headers on row 1, not database IDs. No changes were made."
    if snapshot is not None:
        notes += " Library snapshot saved " + html.escape(snapshot["created"]) + ". Only visible static data was saved. Row numbers refer to the original workbook."
    elif path.suffix.lower() == ".xlsx":
        notes += " Excel values come from the saved workbook. Formulas are never executed. Errors and formulas without cached values count as missing. Rows with no usable values are omitted."
    overview = ""
    if notices:
        top = "".join(body for _,body in sorted(notices,key=lambda item:-item[0])[:3])
        overview = f'<aside class="overview"><h2>Where to start</h2>{top}</aside>'
    report = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>Aeris data report</title><style>{STYLE}</style></head><body>
    <header>AERIS &nbsp; / &nbsp; DATA REPORT</header><h1>{html.escape(title)}</h1><p>{headline}</p>
    {overview}<details><summary>How Aeris calculated this report</summary><p>{notes}</p></details><nav>{"".join(nav) if len(nav)>1 else ""}</nav>{"".join(sections)}</body></html>"""
    return headline, report.encode()


def analyze(path, stop, destination=None):
    headline, content = render_report(path, stop)
    from backend.table_results import publish

    result = publish("report", content, stop, destination)
    return headline + "\nVerified report saved in " + str(result)
