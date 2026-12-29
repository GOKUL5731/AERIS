"""Real Excel recalculation with temporary data in a separate, hidden instance."""
from datetime import date
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import win32com.client

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import presence, live_projects


def serial(year, month, day):
    return (date(year,month,day)-date(1899,12,30)).days


with TemporaryDirectory() as tmp:
    presence.DATA = Path(tmp)
    live_projects.ROOT = Path(tmp)/"Projects"
    turn = presence.routes().routes[0].endpoint
    result = turn(presence.Conversation(text="Make a monthly expense tracker in Excel with Food, Rent and Travel"))
    assert result["verified"],result
    path = Path(result["reply"].splitlines()[-1])
    assert path.parent == live_projects.ROOT/"Exports"
    app = win32com.client.DispatchEx("Excel.Application")
    try:
        app.DisplayAlerts = False
        app.AutomationSecurity = 3
        book = app.Workbooks.Open(str(path),UpdateLinks=0,ReadOnly=True)
        try:
            summary = book.Worksheets("Monthly")
            log = book.Worksheets("Expenses")
            assert summary.ChartObjects().Count==1
            assert log.Range("B6").Validation.Type==3
            summary.Range("B4").Value2=serial(2026,12,11)
            summary.Range("B7:B9").Value=((100,), (500,), (60,))
            log.Range("A6:C9").Value=((serial(2026,11,30),"Food",550),
                                      (serial(2026,12,1),"Food",130.25),
                                      (serial(2026,12,31),"Rent",470),
                                      (serial(2027,1,1),"Travel",20))
            log.Range("A1005:C1005").Value=((serial(2026,12,25),"Food",5),)
            app.CalculateFull()
            assert summary.Range("D7").Value2==-35.25,summary.Range("D7").Value2
            assert summary.Range("C10").Value2==605.25
            assert summary.Range("D10").Value2==54.75
            summary.Range("B4").Value2=serial(2027,1,1)
            app.CalculateFull()
            assert summary.Range("C10").Value2==20
            assert summary.Range("D10").Value2==640
            log.Range("B9").Value="Unknown"
            app.CalculateFull()
            assert summary.Range("C10").Value2==20
            assert "missing" in summary.Range("A11").Value
            print("PASS Windows chat to Excel, chart, category list, 1000th row, overspend and year rollover")
        finally:
            book.Close(False)
    finally:
        app.Quit()
