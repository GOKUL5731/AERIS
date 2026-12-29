"""Short-lived follow-up questions about manually selected local tables."""

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal, InvalidOperation, localcontext
from hashlib import sha256
from pathlib import Path
import re
from time import monotonic

from backend.live_data import TableError, visit_tables
from backend import table_ranking as ranking
from backend import table_checks


@dataclass(frozen=True)
class Question:
    op: str
    field: str = ""
    group: str = ""
    condition: tuple = ()
    sheet: str = ""
    rank: str = ""
    meaning: str = ""
    evidence: bool = False


@dataclass
class Selection:
    path: Path
    digest: bytes
    until: float
    previous: Question | ranking.Ranking | None = None
    pending: Question | ranking.Ranking | None = None
    choices: tuple = ()
    register: object = None
    workbook_ref: str = ""
    choosing_measure: bool = False


class MeasureChoice(TableError):
    def __init__(self, candidates):
        self.candidates=tuple(candidates)


_active = _linked = _recipient = None
_candidates = []


def forget():
    global _active, _linked, _recipient, _candidates
    _active = _linked = _recipient = None
    _candidates = []


def bind(path,digest,register=None,ref=""):
    global _active
    forget()
    _active=Selection(path,digest,monotonic()+1800,register=register,workbook_ref=ref)


def workbook_ref():
    return _active.workbook_ref if _active and monotonic()<_active.until else ""


def signature(path):
    from backend.live_workbench import reparse

    if reparse(path) or not path.is_file() or path.stat().st_size > 12 * 1024**2:
        raise TableError("Select a local data file up to 12 MiB.")
    return sha256(path.read_bytes()).digest()


def select(path, stop):
    global _active
    from backend.live_data import analyze

    forget()
    before = signature(path)
    result = analyze(path, stop)
    stop()
    if before != signature(path):
        raise TableError("The table changed during analysis. Select it again.")
    _active = Selection(path, before, monotonic() + 1800)
    return result


def controls():
    if _active is None or monotonic() >= _active.until:
        return None
    return {
        "choices": list(_active.choices),
        "devices": [label for _, label in _candidates],
        "sharing": bool(_recipient),
    }


def key(text):
    return " ".join(text.casefold().split()).strip("\"'")


def parse(raw, state):
    text = key(raw).rstrip(".?!")
    text = re.sub(r"^(?:hey )?(?:aeris|mira|kai|g)[, ]+", "", text)
    text = re.sub(r"^(?:can you |please |could you )", "", text)
    if text in {"forget this spreadsheet", "forget this table", "close table analysis"}:
        return "forget"
    if not state:
        if text.startswith("use sheet number "):
            return "expired"
        return
    if state.pending:
        choice = re.sub(r"^(?:use |on |in )?(?:(?:the )?(?:sheet|table) )?", "", text)
        if state.choosing_measure:
            from backend.browser_choice import spoken_number
            index_choice=spoken_number(choice.removeprefix("number "))
            for i,name in enumerate(state.choices,1):
                if choice==key(name) or index_choice==i:
                    return replace(state.pending,meaning="",field=key(name))
            if text in {"cancel","never mind"}:
                return "cancel"
            return parse(raw,replace(state,pending=None,choices=(),choosing_measure=False))
        words = "one two three four five six seven eight nine ten".split()
        if choice.removeprefix("number ") in words:
            choice = "number " + str(1 + words.index(choice.removeprefix("number ")))
        for i, name in enumerate(state.choices):
            if choice == key(name) or choice == f"number {i + 1}":
                return replace(state.pending, sheet=name)
    if text in {
        "list sheets",
        "list worksheets",
        "list tables",
        "which sheets are available",
        "what sheets are there",
    }:
        return Question("sheets")
    sheet = ""
    match = re.search(r" (?:on|in|from) (?:the )?(?:worksheet|sheet|table) (.+)$", text)
    if match:
        sheet = match[1]
        text = text[: match.start()]
    if text in {
        "list columns",
        "show columns",
        "show me the columns",
        "what are the columns",
        "what columns are there",
        "list the columns",
    }:
        return Question("columns", sheet=sheet)
    check=table_checks.parse(text)
    if check:
        return Question(*check,sheet=sheet)
    ranked = ranking.parse(text,sheet,state.previous)
    if ranked:
        return ranked
    condition = ()
    match = re.search(
        r" where (.+?) (is not|is|equals|above|below|greater than|less than|>=|<=|=|>|<) (.+)$",
        text,
    )
    if match:
        condition = match.groups()
        text = text[: match.start()]
    prior = state.previous
    if isinstance(prior,Question):
        if text in {"how did you get that","how did you calculate that","show your work",
                    "show the calculation","show me the breakdown","which rows did you use",
                    "show the source rows","explain that number"} and not (sheet or condition):
            return replace(prior,evidence=True)
        if prior.group and text in {"what about the lowest","and the lowest","and the least",
                                   "what about the least","what about the highest","and the highest",
                                   "what about the most","and the most"}:
            return replace(prior,rank="min" if text.endswith(("lowest","least")) else "max",
                           condition=condition or prior.condition,sheet=sheet or prior.sheet)
        by = re.fullmatch(
            r"(?:now |and |what about |break (?:it|that) down |group (?:it|that) )?by (.+)",
            text,
        )
        if by:
            return replace(
                prior,
                group=by[1],
                condition=condition or prior.condition,
                sheet=sheet or prior.sheet,
                rank="",
            )
        if (
            text
            in {
                "which is highest",
                "which was highest",
                "which one is highest",
                "which is lowest",
                "which one is lowest",
            }
            and prior.group
        ):
            return replace(prior, rank="max" if text.endswith("highest") else "min")
        if text in {"and", "now", "what about", "same", "same calculation"} and (
            condition or sheet
        ):
            return replace(
                prior,
                condition=condition or prior.condition,
                sheet=sheet or prior.sheet,
            )
        if (
            text
            in {
                "what about the average",
                "and the average",
                "now the average",
                "and the total",
                "what about the total",
            }
            and prior.field
        ):
            return replace(
                prior, op="average" if text.endswith("average") else "sum", rank=""
            )
    text = re.sub(
        r"^(?:show me |show |calculate |give me |what is |what's |what was |find )(?:the )?",
        "",
        text,
    )
    natural=re.fullmatch(
        r"(?:which|what) (.{1,55}?) (earned|made|brought in|generated|cost|sold|had|has|accounted for)"
        r" (?:the )?(most|least|fewest)(?: (.{1,55}))?",text)
    if natural:
        group,verb,direction,field=natural.groups()
        if field in {"rows","entries","records"}:
            return Question("count","",group,condition,sheet,"max" if direction=="most" else "min")
        meaning=field or {"earned":"revenue","made":"revenue","brought in":"revenue",
                           "cost":"cost","sold":"quantity"}.get(verb)
        if meaning:
            return Question("sum","",group,condition,sheet,"max" if direction=="most" else "min",meaning)
    rank = re.fullmatch(
        r"which (.+?) (?:had|has) the (highest|lowest|largest|smallest) (total |average )?(.+)",
        text,
    )
    if rank:
        return Question(
            "average" if rank[3] == "average " else "sum",
            rank[4],
            rank[1],
            condition,
            sheet,
            "max" if rank[2] in ("highest", "largest") else "min",
        )
    text, _, group = text.partition(" by ")
    if text in {
        "count rows",
        "count records",
        "how many rows",
        "how many records",
        "how many rows are there",
        "how many records are there",
        "row count",
    }:
        return Question("count", group=group, condition=condition, sheet=sheet)
    match = re.fullmatch(
        r"(total|sum|mean|average|median|minimum|maximum|min|max|lowest|highest|count missing|count distinct)(?: of| for| in)? (.+)",
        text,
    )
    if match:
        op = {
            "mean": "average",
            "total": "sum",
            "min": "minimum",
            "max": "maximum",
            "lowest": "minimum",
            "highest": "maximum",
        }.get(match[1], match[1])
        return Question(op, match[2], group, condition, sheet)


def resolve_measure(sheet,q):
    """Use one unambiguous, visible field. Never silently substitute profit for sales."""
    terms={
        "revenue":{"revenue","sales","sales amount","invoice amount","order value","total revenue","sales revenue"},
        "quantity":{"quantity","units","qty","units sold","quantity sold"},
        "cost":{"cost","costs","total cost","expenses","expense amount"},
        "profit":{"profit","net profit"},
    }
    wanted=terms.get(q.meaning,{q.meaning})
    if q.meaning in {"orders","transactions"}:
        base=q.meaning[:-1]
        ids=[key(c) for c in sheet.columns if key(c).replace("_"," ") in {base+" id",base+" number",base+" no"}]
        if len(ids)==1:
            return replace(q,field=ids[0],op="count distinct",meaning="")
        if not ids and index(sheet,q.meaning) is None:
            return replace(q,op="count",meaning="")
    exact=[key(c) for c in sheet.columns if key(c).replace("_"," ")==q.meaning]
    candidates=exact or [key(c) for c in sheet.columns if key(c).replace("_"," ") in wanted]
    if len(candidates)>1:
        raise MeasureChoice(candidates)
    if not candidates:
        return None
    return replace(q,field=candidates[0],meaning="")


def index(sheet, name):
    for i, col in enumerate(sheet.columns):
        if key(col) == key(name):
            return i
    return None


def column(sheet, name):
    i = index(sheet, name)
    if i is None:
        raise TableError("Choose a column from " + ", ".join(sheet.columns)[:700] + ".")
    return i


def numeric(text):
    try:
        value = Decimal(text)
    except InvalidOperation:
        value = None
    if (
        value is None
        or not value.is_finite()
        or abs(value.adjusted()) > 150
        or len(value.as_tuple().digits) > 80
    ):
        raise TableError(
            "That calculation needs finite numeric values. Check mixed or formatted cells in the report."
        )
    return value


def matches(cell, op, target):
    if op in ("is", "is not", "equals", "="):
        same = not cell if target in ("blank", "missing") else key(cell) == key(target)
        return not same if op == "is not" else same
    if not cell:
        return False
    x, y = numeric(cell), numeric(target)
    if op in ("above", "greater than", ">"):
        return x > y
    if op in ("below", "less than", "<"):
        return x < y
    return x >= y if op == ">=" else x <= y


def aggregate(op, values):
    if op == "count":
        return len(values)
    if op == "count missing":
        return values.count("")
    if op == "count distinct":
        return len(set(values) - {""})
    numbers = [numeric(v) for v in values if v]
    if not numbers:
        return None
    if op == "minimum":
        return min(numbers)
    if op == "maximum":
        return max(numbers)
    if op == "median":
        numbers.sort()
        n = len(numbers)
        return (numbers[(n - 1) // 2] + numbers[n // 2]) / 2
    total = sum(numbers)
    return total / len(numbers) if op == "average" else total


def display(x):
    if x is None:
        return "No numeric values"
    if isinstance(x, int):
        return f"{x:,}"
    if x and (x.adjusted() < -6 or x.adjusted() > 18):
        return f"{x:.8g}"
    return f"{x:,.6f}".rstrip("0").rstrip(".")


class Calculation(str):
    def __new__(cls, text, speech):
        answer = super().__new__(cls, text)
        answer.speech = speech
        return answer


def calculate(sheet, q, stop):
    if q.op == "columns":
        return f"{sheet.name} · " + ", ".join(sheet.columns)[:1200]
    measure = column(sheet, q.field) if q.field else None
    by_month = q.group == "month" and index(sheet, q.group) is None
    group = None
    if by_month:
        candidates = []
        for i in range(len(sheet.columns)):
            try:
                dates = [
                    datetime.fromisoformat(r[i].removesuffix("Z")).strftime("%Y-%m")
                    if r[i]
                    else ""
                    for r in sheet.rows
                ]
                if any(dates):
                    candidates.append(dates)
            except ValueError:
                pass
        if len(candidates) != 1:
            raise TableError("Grouping by month needs one unambiguous date column.")
    elif q.group:
        group = column(sheet, q.group)
    if q.condition:
        filter_col = column(sheet, q.condition[0])
    groups = defaultdict(list)
    positions=defaultdict(list)
    count = missing = 0
    for i, row in enumerate(sheet.rows):
        if i % 128 == 0:
            stop()
        if q.condition and not matches(row[filter_col], *q.condition[1:]):
            continue
        category = (
            candidates[0][i] if by_month else row[group] if group is not None else ""
        )
        value = row[measure] if measure is not None else "1"
        groups[category].append(value)
        if q.evidence and (not value if q.op=="count missing" else bool(value)):
            positions[category].append((sheet.positions[i],value))
        missing += not value
        count += 1
    if not count:
        return f"No rows matched in {sheet.name}."
    with localcontext() as ctx:
        ctx.prec = 400
        results = [(k, aggregate(q.op, v)) for k, v in groups.items()]
    name = f"{q.op} of {sheet.columns[measure]}" if measure is not None else "row count"
    if q.op == "count missing":
        name = f"missing values in {sheet.columns[measure]}"
    elif q.op == "count distinct":
        name = f"distinct values in {sheet.columns[measure]}"
    if q.group:
        name += " by " + q.group
    if q.condition:
        name += " where " + " ".join(q.condition)
    if q.rank:
        vals = [v for _, v in results if v is not None]
        if not vals:
            return "No numeric values matched."
        best = (max if q.rank == "max" else min)(vals)
        results = [(k, v) for k, v in results if v == best]
        name = ("Highest " if q.rank == "max" else "Lowest ") + name
    results.sort(key=lambda pair: pair[0].casefold())
    lines = [f"{sheet.name} · {name}"]
    for k, v in results[:20]:
        lines.append(f"{k[:90] or '(blank)'} · {display(v)}" if q.group else display(v))
        if q.evidence and len(lines)<25:
            inputs=positions[k]
            if inputs:
                shown=inputs[:8]
                lines.append("Source rows · "+", ".join(str(n) for n,_ in shown)+
                             (f" (first 8 of {len(inputs)})" if len(inputs)>8 else ""))
                if q.op in ("sum","average") and len(inputs)<=8:
                    expression=" + ".join(str(numeric(value)) for _,value in shown)
                    if q.op=="average":
                        expression=f"({expression}) / {len(inputs)}"
                    lines.append(expression+" = "+display(v))
    if len(results) > 20:
        lines.append(f"Showing 20 of {len(results):,} groups.")
    lines.append(
        f"{count:,} matching row{'s' if count != 1 else ''} · {missing:,} missing value{'s' if missing != 1 else ''}"
    )
    if sheet.errors or sheet.uncached:
        lines.append(
            "Some Excel results were unavailable. See the report for affected cells."
        )
    if q.group:
        spoken = [f"{k[:50] or 'Blank'} at {display(v)}" for k, v in results[:4]]
        speech = f"{name.capitalize()}. " + ", ".join(spoken) + "."
        if len(results) > 4:
            speech += f" There are {len(results) - 4} more groups."
    elif q.op.startswith("count"):
        speech = (
            f"I found {display(results[0][1])} {name}."
            if measure is not None
            else f"I found {count:,} matching {'row' if count == 1 else 'rows'}."
        )
    elif results[0][1] is None:
        speech = "There are no numeric values in the matching rows."
    else:
        speech = f"The {name} is {display(results[0][1])}."
    if q.evidence and results:
        label,result=results[0]
        used=positions[label]
        if used:
            detail="rows "+", ".join(str(n) for n,_ in used[:4]) if len(used)<=4 else f"{len(used)} contributing rows"
            speech=f"For {label[:50] or name}, I used {detail}. "
            if q.op in ("sum","average"):
                speech+=("I added the values" if q.op=="sum" else f"I divided the sum by {len(used)}")
                speech+=f" to get {display(result)}."
            else:
                speech+=f"The {name} is {display(result)}."
            if len(results)>1:
                speech+=" The other groups are in the chat."
    if missing and not q.op.startswith("count"):
        speech += (
            f" I excluded {missing} missing {'value' if missing == 1 else 'values'}."
        )
    return Calculation("\n".join(lines), speech[:350])


def device_list():
    import aeris_devices

    return aeris_devices.registered()


def share(command, state):
    """Only Windows can choose a recipient. Bind choices to the original device IDs."""
    global _recipient, _linked, _candidates
    if command == "stop sharing table":
        _recipient = _linked = None
        _candidates = []
        return "Table sharing stopped."
    if not state:
        return "Analyze a file on Windows before sharing it."
    devices = device_list()
    if command == "share table with phone":
        _candidates = [
            (
                owner,
                f"{device['name']} · {datetime.fromtimestamp(device['created']):%d %b %Y %H:%M} · {owner[:6]}",
            )
            for owner, device in devices.items()
        ]
        if not _candidates:
            return "Pair your phone with Windows first."
        return (
            "Choose one browser to see column names, grouped values and answers through Cloudflare for the rest of this table session. This replaces any previous recipient.\n"
            + "\n".join(f"{i}. {label}" for i, (_, label) in enumerate(_candidates, 1))
        )
    choice = command.split()[-1]
    words = "one two three four five six seven eight nine ten".split()
    index = (
        words.index(choice)
        if choice in words
        else int(choice) - 1
        if choice.isdecimal()
        else -1
    )
    if not 0 <= index < len(_candidates):
        return "Say “Share table with phone” to choose a paired browser."
    owner, label = _candidates[index]
    _candidates = []
    if owner not in devices:
        return "That browser is no longer paired."
    _recipient = owner
    _linked = Selection(state.path, state.digest, state.until,register=state.register)
    return f"Table questions enabled for {label}. Say “Stop sharing table” to disconnect it."


def phone_answer(owner, command, stop, lock):
    """Separate follow-up context. No access to desktop commands or generated text."""

    def permitted():
        return (
            _recipient == owner
            and _linked is not None
            and _active is not None
            and monotonic() < _linked.until
            and owner in device_list()
        )

    denied = (
        403,
        {"detail": "On Windows, analyze a table and choose Share table with phone."},
    )
    if not permitted():
        return denied
    state = _linked
    if not isinstance(command, str) or not 0 < len(command.strip()) <= 500:
        return 422, {"detail": "Ask a table question of up to 500 characters."}
    try:
        reply = answer(command, stop, lock, linked=state)
        if not permitted() or _linked is not state:
            return denied
        if reply is None:
            reply = "Ask for a total, count, average or breakdown using the column names. Say “List columns” to see them."
        from backend.presence import Conversation
        from backend.spoken_reply import delivery

        message = {
            "reply": str(reply),
            "kind": "system",
            "spoken_summary": getattr(
                reply, "speech", " ".join(reply.splitlines()[:3])[:350]
            ),
        }
        lines = delivery(Conversation(text=command), message)
        return 200, {
            "reply": str(reply),
            "choices": list(state.choices),
            "delivery": lines,
        }
    except (ValueError, OSError):
        return 409, {"detail": "Could not read the table. Check the file on Windows."}


def handle_phone(device, body):
    import json
    import aeris_devices
    from backend.presence import desktop, check_stop, HTTPException

    try:
        check_stop()
        return phone_answer(
            aeris_devices.fingerprint(device),
            json.loads(body)["text"],
            check_stop,
            desktop,
        )
    except HTTPException:
        return 423, {"detail": "Table analysis is paused."}
    except (KeyError, TypeError, ValueError):
        return 422, {"detail": "Invalid table question."}


def answer(command, stop, lock, linked=None):
    state = linked or _active
    if state and monotonic() >= state.until:
        forget()
        state = None
    request = key(command).rstrip(".?!")
    if not linked and re.fullmatch(
        r"share table with phone|stop sharing table|share table with device (?:[0-9]{1,2}|[a-z]+)",
        request,
    ):
        if not lock.acquire(False):
            return "Finish the current desktop request first."
        try:
            if state is not _active:
                return "The table changed. Please ask again."
            return share(request, state)
        finally:
            lock.release()
    try:
        q = parse(command, state)
    except TableError as exc:
        return str(exc)
    if q is None:
        return None
    if not lock.acquire(False):
        return "Finish the current desktop request first."
    try:
        if q == "expired":
            return "Please analyze the file again to choose a sheet."
        if q == "cancel":
            state.pending=None
            state.choices=()
            state.choosing_measure=False
            return "Cancelled the comparison."
        if q == "forget":
            if linked:
                state.previous = state.pending = None
                state.choices = ()
                return "Phone questions cleared."
            forget()
            return "Spreadsheet questions cleared. Your files are unchanged."
        if state is not (_linked if linked else _active):
            return "The selected table changed. Please ask again."
        if signature(state.path) != state.digest:
            forget()
            return "The selected file changed. Analyze it again before asking about the new data."
        state.pending=None
        state.choices=()
        state.choosing_measure=False
        if q.op not in {"columns","sheets"}:
            state.previous=None
        names = []
        options = []
        selected = None
        selected_query = None
        operational=q.op in {"duplicates","overdue","restock"}

        def consider(sheet):
            nonlocal selected,selected_query
            stop()
            names.append(sheet.name)
            if q.sheet and key(q.sheet) != key(sheet.name):
                return
            if q.op == "sheets":
                return
            resolved=q
            if isinstance(q,Question) and q.meaning:
                if index(sheet,q.group) is None:
                    return
                resolved=resolve_measure(sheet,q)
                if not resolved:
                    return
            fields = q.fields() if isinstance(q,ranking.Ranking) else [
                q.field,
                q.group if q.group != "month" else "",
                q.condition[0] if q.condition else "",
            ]
            if operational and None in table_checks.columns(sheet,q):
                return
            if not operational and not q.sheet and any(v and index(sheet, v) is None for v in fields):
                return
            if not options:
                selected = sheet
                selected_query = resolved
            options.append(sheet.name)

        if state.register is not None:
            consider(state.register)
        else:
            visit_tables(state.path, stop, consider)
        if signature(state.path) != state.digest:
            forget()
            return "The file changed while I was reading it. Analyze it again."
        state.pending = None
        state.choices = ()
        if q.op == "sheets":
            return "Available tables · " + ", ".join(names)
        if not options:
            if isinstance(q,Question) and q.meaning:
                return "I couldn't match "+q.group+" and "+q.meaning+" in one table. Say List columns to choose the fields."
            if operational:
                needed={"duplicates":"the requested column","overdue":"an identifier, due date and status","restock":"an item, stock and reorder level"}
                return "I need "+needed[q.op]+" in the same sheet. Say List columns to check."
            if isinstance(q,ranking.Ranking):
                return "I couldn't match every ranking column. Say “List columns” to check the headings."
            if not q.sheet and q.field and not q.group and not q.condition:
                return "I couldn't match that column. Say list columns to see the exact headings."
            return "No matching table. Available tables · " + ", ".join(names)
        if len(options) > 1:
            state.pending = q
            state.choices = tuple(options)
            return "Which table should I use?\n" + "\n".join(
                f"{i}. {name}" for i, name in enumerate(options, 1)
            )
        q=selected_query
        if operational:
            state.previous=None
            return table_checks.calculate(selected,q,stop)
        result = ranking.calculate(selected,q,stop) if isinstance(q,ranking.Ranking) else calculate(selected, q, stop)
        if q.op != "columns":
            state.previous = replace(q, sheet=selected.name, **({"evidence":False} if isinstance(q,Question) else {}))
        return result
    except MeasureChoice as exc:
        state.pending=q
        state.choosing_measure=True
        state.choices=exc.candidates
        return "Which amount should I compare?\n"+"\n".join(
            f"{i}. {label}" for i,label in enumerate(state.choices,1))
    except TableError as exc:
        return str(exc)
    except OSError:
        forget()
        return "The selected table is unavailable. Select it again."
    finally:
        lock.release()
