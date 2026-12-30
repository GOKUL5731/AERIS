from backend import portfolio_visits as v
from backend.live_skills import parse, execute

def test_report_printable_on_windows_with_no_subscriptions():
    report=v.summarize({"today":"2027-01-02","rows":[],"mobile":{"enabled":0}})
    assert b"Enable portfolio alerts" in report.encode("cp1252")

def test_mobile_push_acceptance_is_not_delivery():
    assert "unavailable" in v.mobile_status(None)
    assert "Enable portfolio alerts" in v.mobile_status({"enabled":0})
    assert "acceptance" not in v.mobile_status({"enabled":1,"accepted":0})
    status=v.mobile_status({"enabled":1,"lastAccepted":{"site":"aws","at":1704067200000}})
    assert "AWS · 01 Jan 05:30 IST" in status
    assert "delivery unconfirmed" in status

def test_report_window():
    data={"today":"2027-01-02","rows":[{"d":"2027-01-02","site":"firebase","event":"view","n":3},
          {"d":"2026-12-31","site":"aws","event":"view","n":4},{"d":"2026-12-01","site":"aws","event":"view","n":20}]}
    text=v.summarize(data)
    assert "Firebase 3" in text and "Last 7 days · 7" in text and "Last 30 days · 7" in text

def test_single_page_metrics_do_not_imply_unique_visitors():
    data={"today":"2027-01-02","rows":[dict(d="2027-01-02",site="aws",event=e,n=1)
                                    for e in ("view","guide","contact","end")]}
    text=v.summarize(data)
    assert "Today · 1 view (" in text and "1 page load with guide activity" in text
    assert "1 page load with a contact click · 1 page exit\n" in text
    assert v.new_views("",text) and not v.new_views(text,text)

def test_request(monkeypatch):
    monkeypatch.setattr(v,"report",lambda:"report ready")
    for phrase in ["Show me my portfolio visitors","Aeris, portfolio report","How many people visited my portfolio today?"]:
        assert "portfolio" in parse(phrase).describe()
        assert execute(parse(phrase))=="report ready"
    assert not v.requested("open my portfolio")
    assert not v.requested("delete portfolio report")

def test_report_unavailable(monkeypatch):
    monkeypatch.setattr(v,"fetch",lambda:1/0)
    assert "unavailable" in v.report()

def test_report_checks_counts(monkeypatch):
    row=dict(d="2027-01-02",site="aws",event="view",n=2)
    for rows in ({},[row,row],[dict(row,site="unknown")],[dict(row,event="invalid")],
                 [dict(row,n=-1)],[dict(row,n=True)],[dict(row,d="2027-01-03")]):
        monkeypatch.setattr(v,"fetch",lambda:dict(today="2027-01-02",rows=rows))
        assert "unavailable" in v.report()
    monkeypatch.setattr(v,"fetch",lambda:dict(today="2027-01-02",rows=[]))
    assert isinstance(v.report(),v.VisitorReport)

def test_scoped_reports(monkeypatch):
    rows=[dict(d=d,site=s,event="view",n=n) for d,s,n in [
        ("2027-01-02","firebase",3),("2027-01-01","aws",5),("2027-01-01","firebase",2),
        ("2026-12-27","aws",7),("2026-12-26","aws",20)]]
    monkeypatch.setattr(v,"fetch",lambda:{"today":"2027-01-02","rows":rows})
    for phrase,expected in [
        ("How many visits did my portfolio get yesterday?", "Yesterday · 7 views"),
        ("Show me the AWS portfolio stats for the last 7 days", "Last 7 days · 12 views"),
        ("How many people visited my Firebase portfolio yesterday?", "Yesterday · 2 views"),
        ("Portfolio traffic on S3 over the past week", "Last 7 days · 12 views"),
        ("My portfolio views last week", "Last week · 27 views"),
        ("Portfolio report this week", "This week · 10 views"),
        ("Aeris, how many visitors did my portfolio have in the last 30 days?", "Last 30 days · 37 views"),
        ("Show my portfolio views for the last 3 days", "Last 3 days · 10 views"),
        ("Firebase portfolio report today", "Today · 3 views")]:
        step=parse(phrase)
        assert step and step.kind=="portfolio_visits",phrase
        result=execute(step)
        assert expected in result and 'repeat' in result,result
    for phrase in ("send portfolio stats to Bob","open portfolio", "portfolio views for the last 45 days",
                   "change portfolio alerts", "portfolio report yesterday and delete it"):
        assert not v.requested(phrase)

def test_only_new_views_trigger_alerts():
    def text(day,n,tail):
        return f"Portfolio · {day} IST\nToday · {n} views (AWS {n}, Firebase 0)\n{tail}"
    initial=text('2027-01-02',4,'0 exits')
    assert not v.new_views(initial,text('2027-01-02',4,'1 exit and phone alert'))
    assert not v.new_views(initial,text('2027-01-02',3,'correction'))
    assert not v.new_views(initial,text('2027-01-03',0,'midnight'))
    assert v.new_views(initial,text('2027-01-03',1,'first view'))
    assert v.new_views(initial,text('2027-01-02',5,'another view'))

def test_tray(tmp_path,monkeypatch):
    from PySide6.QtWidgets import QApplication,QMenu,QMessageBox
    from PySide6.QtTest import QTest
    from PySide6.QtCore import QTimer
    app=QApplication.instance() or QApplication([])
    menu=QMenu()
    notices=[]
    class Tray:
        def showMessage(self,title,text):
            notices.append(text)
    monkeypatch.setattr(v,"report",lambda:"Portfolio · today\nToday · 2 views\n1 guide")
    monkeypatch.setattr(QMessageBox,"information",lambda *args:notices.append(args[-1]))
    (tmp_path/"portfolio-report.dpapi").touch()
    v.install(menu,Tray(),tmp_path)
    action,alerts=menu.actions()
    alerts.trigger()
    assert (tmp_path/"portfolio-alerts-muted").exists()
    alerts.trigger()
    action.trigger()
    QTest.qWait(1300)
    assert notices and action.isEnabled()
    (tmp_path/"portfolio-latest.txt").write_text("old")
    next(timer for timer in menu.findChildren(QTimer) if timer.interval()==300000).timeout.emit()
    QTest.qWait(1300)
    assert len(notices)==2
