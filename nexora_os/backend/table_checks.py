"""Read-only operational checks for an already selected spreadsheet."""
from collections import Counter
from datetime import date,datetime
import re
from backend.live_data import TableError

FIELDS={
    "invoice":("invoice number","invoice no","invoice id","invoice #","invoice"),
    "delivery":("delivery id","tracking number","order id","order number","shipment id"),
    "task":("task id","task name","task"),
    "item":("sku","product id","product name","item","product"),
    "stock":("stock","in stock","on hand","quantity on hand","stock quantity"),
    "threshold":("reorder level","reorder point","minimum stock","min stock"),
}

def norm(s):
    return " ".join(s.casefold().replace("_"," ").split()).rstrip(".")

def parse(text):
    query=re.sub(r"^(?:which|find|check for|show me|show|list|identify|flag|what are) (?:the |my |all )?","",text)
    dup=re.fullmatch(r"(?:duplicate|repeated) (?:values in |entries in )?(.{1,64})",query)
    if dup:
        field=dup[1]
        if field in {"invoice numbers","invoices","invoice ids"}:
            field="invoice"
        return "duplicates",field
    late=re.fullmatch(r"(overdue|late|past due) (deliveries|shipments|invoices|tasks)|(deliveries|shipments|invoices|tasks) (?:are |have gone )?(?:overdue|late|past due)",query)
    if late:
        return "overdue",{"deliveries":"delivery","shipments":"delivery","tasks":"task","invoices":"invoice"}[late[2] or late[3]]
    if re.fullmatch(r"(?:products|items|skus) (?:need (?:to be )?(?:restocking|restocked|reordering)|are (?:low on stock|below (?:the )?reorder level))",query):
        return "restock","item"


def columns(sheet,q):
    def pick(names):
        for name in names:
            found=[i for i,c in enumerate(sheet.columns) if norm(c)==name]
            if len(found)==1:
                return found[0]
        return None
    cols=[pick(FIELDS.get(q.field,(q.field,)))]
    if q.op=="overdue":
        cols.extend([pick((q.field+" due date","due date","expected delivery date","expected delivery","promised date") if q.field=="delivery" else (q.field+" due date","due date")),
                     pick((q.field+" status","payment status","status") if q.field=="invoice" else (q.field+" status","status"))])
    elif q.op=="restock":
        cols.extend([pick(FIELDS["stock"]),pick(FIELDS["threshold"])])
    return cols


def calculate(sheet,q,stop):
    from backend.table_questions import numeric
    cols=columns(sheet,q)
    if None in cols:
        raise TableError("Check the identifier and column headings. Say List columns.")
    items=[]
    counts=Counter()
    skipped=0
    today=date.today()
    for n,row in enumerate(sheet.rows):
        if not n%128:
            stop()
        label=row[cols[0]].strip()
        if not label:
            skipped+=1
            continue
        if q.op=="duplicates":
            counts[label]+=1
            continue
        a,b=row[cols[1]],row[cols[2]]
        if q.op=="restock":
            try:
                actual,limit=numeric(a),numeric(b)
            except TableError:
                skipped+=1
                continue
            if actual<limit:
                items.append((limit-actual,f"{label} · {a} in stock, minimum {b} · short by {limit-actual}"))
        else:
            status=norm(b)
            if status in {"done","complete","completed","paid","delivered","cancelled","canceled","closed","void","refunded"}:
                continue
            if status not in {"open","pending","in transit","shipped","processing","out for delivery","unpaid","overdue","late","in progress","not started","partially paid","delayed","scheduled","outstanding"}:
                skipped+=1
                continue
            try:
                days=(today-datetime.fromisoformat(a.removesuffix("Z")).date()).days
            except ValueError:
                skipped+=1
                continue
            if days>0:
                items.append((days,f"{label} · {days} day{'s' if days!=1 else ''} overdue · due {a[:10]} · {b}"))
    title=f"overdue {q.field} record{'s' if len(items)!=1 else ''} as of {today}"
    if q.op=="duplicates":
        items=[(n,f"{v} · {n} occurrences") for v,n in counts.items() if n>1]
        title="repeated value"+("s" if len(items)!=1 else "")+" in "+sheet.columns[cols[0]]
    if q.op=="restock":
        title="item below its reorder level" if len(items)==1 else "items below their reorder level"
    items.sort(key=lambda pair:-pair[0])
    summary=f"{sheet.name} · {len(items)} {title}"
    if skipped:
        summary+=f" · {skipped} row{'s' if skipped!=1 else ''} skipped due to missing or unclear values"
    if len(items)>20:
        summary+=" · showing first 20"
    return "\n".join([summary]+[s[:180] for _,s in items[:20]])
