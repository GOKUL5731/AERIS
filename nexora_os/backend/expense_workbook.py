"""Create an editable monthly workbook with no macros or external data."""
from datetime import date, datetime
import hashlib
from io import BytesIO
import re
import uuid

from backend import office_export

DEFAULTS = ("Housing", "Groceries", "Eating out", "Travel", "Utilities", "Health",
            "Education", "Shopping", "Subscriptions", "Other")


def parse(text):
    text = " ".join(text.split()).rstrip(".!?")
    verb = r"(?:(?:can|could|would) you )?(?:please )?(?:create|make|prepare|build|generate|set up|i need|i want)(?: me)? (?:an? |my )?"
    topic = r"(?:(?:personal|monthly|household|family|daily) )*(?:expenses?|spending|budget|expenditure)"
    fmt = r"(?:excel|workbook|spreadsheet|xlsx)(?: (?:sheet|file|workbook|spreadsheet))?"
    pattern = (verb + rf"(?:{topic}(?: (?:tracker|planner|log|sheet))? (?:in |using |as an? )?{fmt}|"
               rf"{fmt} (?:to (?:track|manage|record) |for (?:tracking )?)?(?:my )?{topic}(?: (?:tracker|planner|log))?)"
               r"(?: with (?:categories (?:for |of )?)?(.+))?")
    match = re.fullmatch(pattern, text, re.I)
    if not match:
        return
    if not match[1]:
        return DEFAULTS
    names = re.split(r"\s*,\s*(?:and )?|\s+and\s+", match[1], flags=re.I)
    if (not 2 <= len(names) <= 16 or len({n.casefold() for n in names}) != len(names)
            or any(not re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+)*", n) or len(n)>28
                   or re.search(r"\b(?:send|share|open|delete|email|then|save|upload|formulas?|charts?|totals?)\b", n, re.I)
                   for n in names)):
        raise ValueError("For custom categories, list 2 to 16 different names, such as Food, Rent and Travel.")
    return tuple(n[0].upper()+n[1:] for n in names)


def render(names, month):
    import xlsxwriter
    stream = BytesIO()
    end = 7 + len(names)
    with xlsxwriter.Workbook(stream, {"in_memory": True, "strings_to_formulas": False,
                                      "strings_to_urls": False}) as book:
        summary = book.add_worksheet("Monthly")
        log = book.add_worksheet("Expenses")
        def style(**kw):
            return book.add_format(dict(font_name="Calibri", font_size=11, valign="vcenter") | kw)
        title = style(bg_color="#182638", font_color="white", bold=True, font_size=18, indent=1)
        tip = style(font_color="#465971", bg_color="#EFF3F8", indent=1)
        header = style(bg_color="#225C60", font_color="white", bold=True, indent=1)
        number = '#,##0.00;[Red](#,##0.00);"-"'
        entry = style(bg_color="#E7F3FD", font_color="#114D82", num_format=number)
        label = style(bg_color="#E7F3FD", font_color="#114D82", indent=1)
        amount = style(num_format=number, font_color="#182638")
        total = style(num_format=number, bold=True, bg_color="#182638", font_color="white")
        dates = {"validate":"date","criteria":"between","minimum":datetime(1901,1,1),
                 "maximum":datetime(9998,12,31)}
        for sheet in (summary, log):
            sheet.hide_gridlines(2)
            sheet.set_landscape()
            sheet.fit_to_pages(1, 0)
            sheet.set_default_row(22)
            sheet.set_row(0, 40)
        summary.set_tab_color("#225C60")
        log.set_tab_color("#3279AC")
        summary.set_column("A:A", 31)
        summary.set_column("B:D", 19)
        summary.set_column("E:E", 3)
        summary.set_column("F:K", 10)
        summary.merge_range("A1:K1", "Monthly spending", title)
        summary.merge_range("A2:K2", "Choose a month and set budgets in blue. Add purchases on Expenses. Use one currency throughout.", tip)
        summary.write("A4", "Reporting month", header)
        summary.write_datetime("B4", datetime(month.year, month.month, 1),
                               style(bg_color="#E7F3FD", font_color="#114D82", num_format="mmmm yyyy", align="center"))
        summary.data_validation("B4", dict(dates, ignore_blank=False))
        summary.merge_range("C4:K4", "Enter any date in the month you want to review.", tip)
        summary.write_row("A6", ["Category", "Budget", "Spent", "Remaining"], header)
        summary.freeze_panes(6, 1)
        book.define_name("Categories", "=Monthly!$A$7:$A$%d" % (end-1))
        for i, name in enumerate(names, 7):
            summary.write_string(f"A{i}", name, label)
            summary.write_blank(f"B{i}", None, entry)
            summary.write_formula(f"C{i}", f'=SUMIFS(Expenses!$C$6:$C$1005,Expenses!$B$6:$B$1005,A{i},'
                                  'Expenses!$A$6:$A$1005,">="&DATE(YEAR($B$4),MONTH($B$4),1),'
                                  'Expenses!$A$6:$A$1005,"<"&DATE(YEAR($B$4),MONTH($B$4)+1,1))', amount)
            summary.write_formula(f"D{i}", f'=IF(B{i}="","",B{i}-C{i})', amount, "")
        summary.write(f"A{end}", "Total", header)
        summary.write_formula(f"B{end}", f"=SUM(B7:B{end-1})", total)
        # Include pasted purchases even when their category no longer matches a label.
        summary.write_formula(f"C{end}", '=SUMIFS(Expenses!$C$6:$C$1005,'
                              'Expenses!$A$6:$A$1005,">="&DATE(YEAR($B$4),MONTH($B$4),1),'
                              'Expenses!$A$6:$A$1005,"<"&DATE(YEAR($B$4),MONTH($B$4)+1,1))', total)
        summary.write_formula(f"D{end}", f'=IF(COUNT(B7:B{end-1})=0,"",B{end}-C{end})', total, "")
        summary.merge_range(f"A{end+1}:D{end+1}", "", style(font_color="#9A2E18", bold=True))
        summary.write_formula(f"A{end+1}", f'=IF(ROUND(C{end}-SUM(C7:C{end-1}),2)<>0,'
                              '"Check for missing or duplicate categories in this month.","")',
                              style(font_color="#9A2E18",bold=True), "")
        summary.conditional_format(f"D7:D{end-1}", {"type":"cell","criteria":"<","value":0,
                                   "format":style(bg_color="#FFE6DF",font_color="#9A2E18")})
        note = max(end+2,15)
        summary.merge_range(f"A{note}:K{note}", "Set category names before entering expenses. If you rename one later, update its entries too.", tip)
        chart = book.add_chart({"type":"bar"})
        for col, color in [("B", "#A6BECE"), ("C", "#187669")]:
            chart.add_series({"name":"=Monthly!$%s$6" % col, "categories":"=Monthly!$A$7:$A$%d" % (end-1),
                              "values":"=Monthly!$%s$7:$%s$%d" % (col,col,end-1), "fill":{"color":color}})
        chart.set_size({"width":430,"height":max(210, 27*len(names))})
        chart.set_y_axis({"reverse":True})
        chart.set_legend({"position":"bottom"})
        chart.set_chartarea({"border":{"none":True}})
        summary.insert_chart("F6", chart)
        log.set_column("A:A", 18, style(num_format="dd mmm yyyy"))
        log.set_column("B:B", 31)
        log.set_column("C:C", 19, amount)
        log.set_column("D:D", 46)
        log.merge_range("A1:D1", "Expense log", title)
        log.merge_range("A2:D2", "Use one row per purchase. Choose a category from the list and enter a positive amount.", tip)
        log.merge_range("A3:D3", "Monthly includes the first 1,000 entries. Change the reporting month there to review another month.", tip)
        log.write_row("A5", ["Date", "Category", "Amount", "Description"], header)
        log.freeze_panes(5, 0)
        log.autofilter("A5:D1005")
        log.data_validation("B6:B1005", {"validate":"list","source":"=Categories"})
        log.data_validation("A6:A1005", dates)
        for sheet, cells in [(summary,f"B7:B{end-1}"), (log,"C6:C1005")]:
            sheet.data_validation(cells, {"validate":"decimal","criteria":">=" if sheet==summary else ">","value":0})
    return stream.getvalue()


def save(names, stop, signal):
    import openpyxl
    stop()
    signal("document")
    data = render(names, date.today())
    book = openpyxl.load_workbook(BytesIO(data))
    try:
        sheet = book["Monthly"]
        if (book.sheetnames != ["Monthly","Expenses"] or
                any(sheet[f"A{i}"].value != name or not sheet[f"C{i}"].value.startswith("=SUMIFS(")
                    for i,name in enumerate(names,7)) or
                not sheet[f"C{7+len(names)}"].value.startswith("=SUMIFS(Expenses!") or
                sheet[f"B{7+len(names)}"].value != f"=SUM(B7:B{6+len(names)})"):
            raise ValueError("The workbook failed verification. Nothing saved.")
    finally:
        book.close()
    stop()
    signal("saving")
    path = office_export.exports_folder()/f"Monthly spending-{uuid.uuid4().hex[:10]}.xlsx"
    with path.open("xb") as output:
        output.write(data)
    if path.read_bytes()!=data:
        raise ValueError("The saved file didn't match the workbook. Check your Exports folder.")
    return path,hashlib.sha256(data).digest()
