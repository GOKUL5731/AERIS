"""Search and calculate against the same immutable local spreadsheet snapshot."""

from dataclasses import replace
import re
from pathlib import Path
from backend import table_questions as questions, table_ranking, table_checks
from backend.live_data import Sheet, TableError, read_sheet


def index_tables(tables):
    lines, chunks, saved = [], [], []
    for table in tables:
        name, rows = table["name"], table["rows"]
        sheet = read_sheet((values for _, values in rows), lambda: None, name)
        positions = [n for n, _ in rows[1:]]
        saved.append(
            dict(
                name=name,
                columns=list(sheet.columns),
                rows=[list(row) for row in sheet.rows],
                positions=positions,
            )
        )
        lines.append(name)
        for number, values in zip(positions, sheet.rows, strict=True):
            text = " | ".join(
                f"{key}: {value}" for key, value in zip(sheet.columns, values) if value
            )
            lines.append(text)
            if len(text) > 850:
                raise TableError(
                    "Choose a narrower table with up to 850 characters per labeled row."
                )
            if (
                chunks
                and chunks[-1]["sheet"] == name
                and number == chunks[-1]["end"] + 1
                and len(chunks[-1]["text"]) + len(text) < 850
            ):
                chunks[-1]["text"] += "\n" + text
                chunks[-1]["end"] = number
            else:
                chunks.append(dict(sheet=name, start=number, end=number, text=text))
            if len(chunks) > 260:
                raise TableError(
                    "Choose a shorter workbook or split it into separate files."
                )
    if not chunks:
        raise TableError(
            "No visible data rows found. Use a workbook with column headings and data."
        )
    return lines, chunks, saved


def answer(tables, question, stop, *, previous="", sheet_number=None):
    """Use the existing table engine without binding the live workbook or a phone session."""
    state = questions.Selection(Path(), b"", 0)
    try:
        prior = questions.parse(previous, state) if previous else None
        if isinstance(prior, str):
            prior = None
        requested = questions.key(
            re.sub(r"^(?:on |in )?(?:sheet |worksheet )?", "", question, flags=re.I)
        )
        if sheet_number is not None:
            if not prior or not 1 <= sheet_number <= len(tables):
                return "Ask for the calculation again to choose a sheet.", {}
            requested = questions.key(tables[sheet_number - 1]["name"])
        if prior and any(questions.key(t["name"]) == requested for t in tables):
            query = replace(prior, sheet=requested)
            question = previous
        else:
            query = questions.parse(question, state)
        if not query or isinstance(query, str):
            return None
        if query.op == "sheets":
            return "Available sheets · " + ", ".join(t["name"] for t in tables), {}
        context = {"library_query": question}
        options = []
        for data in tables:
            stop()
            sheet = Sheet(**data)
            if query.sheet and questions.key(query.sheet) != questions.key(sheet.name):
                continue
            q = query
            if isinstance(q, questions.Question) and q.meaning:
                if questions.index(sheet, q.group) is None:
                    continue
                q = questions.resolve_measure(sheet, q)
                if not q:
                    continue
            if q.op in {"duplicates", "overdue", "restock"}:
                if None in table_checks.columns(sheet, q):
                    continue
            else:
                fields = (
                    q.fields()
                    if isinstance(q, table_ranking.Ranking)
                    else [
                        q.field,
                        q.group if q.group != "month" else "",
                        q.condition[0] if q.condition else "",
                    ]
                )
                if any(
                    field and questions.index(sheet, field) is None for field in fields
                ):
                    continue
            options.append((sheet, q))
        if not options:
            return (
                "No matching sheet or column. Ask for list columns on sheet followed by the sheet name.",
                context,
            )
        if len(options) > 1:
            names = {sheet.name for sheet, _ in options}
            context["library_sheets"] = [
                dict(number=n, name=t["name"])
                for n, t in enumerate(tables, 1)
                if t["name"] in names
            ][:20]
            return (
                "More than one sheet matches. Choose a sheet or say “What about” followed by its name.\n"
                + ", ".join(sheet.name for sheet, _ in options)
            ), context
        sheet, q = options[0]
        if isinstance(q, table_ranking.Ranking):
            return str(table_ranking.calculate(sheet, q, stop)), context
        if q.op in {"duplicates", "overdue", "restock"}:
            return str(table_checks.calculate(sheet, q, stop)), context
        return str(questions.calculate(sheet, replace(q, evidence=True), stop)), context
    except TableError as error:
        return str(error), {}
