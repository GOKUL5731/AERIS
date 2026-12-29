"""Run actual public research through chat. Only the folder, permission and history are isolated."""
from pathlib import Path
import sys,tempfile
from win32com.client import DispatchEx
from docx import Document

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend import desktop_research,live_skills,presence

with tempfile.TemporaryDirectory() as temp:
    folder=Path(temp)
    live_skills.DB=folder/"test.db"
    presence.DATA=folder/"data"
    output=Path(sys.argv[1]).absolute() if len(sys.argv)>1 else folder
    output.mkdir(exist_ok=True,parents=True)
    desktop_research.target_dir=lambda:output
    presence.confirm=lambda source,label:"GitHub" in label and "Desktop" in label
    ask=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
    for fmt,kind in [("docx","Word report"),("pptx","PowerPoint presentation")]:
        prompt=f"G, research the latest AI frameworks, compare them, create a {kind} and save it on my desktop."
        result=ask(presence.Conversation(text=prompt))
        assert result.get("verified"),result["reply"][:200]
        file=Path(result["reply"].splitlines()[1])
        assert file.parent==output and file.suffix=="."+fmt
        print(fmt,file.stat().st_size,result["reply"].splitlines()[0],flush=True)
        assert "Repository comparison" in result["reply"]
        if fmt=="docx":
            table=Document(file).tables[0]
            assert len(table.rows)==6 and len(table.columns)==5
            app=DispatchEx("Word.Application")
            try:
                doc=app.Documents.Open(str(file),ReadOnly=True,AddToRecentFiles=False,Visible=False)
                try:
                    print("Word",doc.ComputeStatistics(2),"pages")
                    assert doc.Tables.Count==1 and doc.Tables(1).Rows.Count==6
                finally: doc.Close(False)
            finally: app.Quit(False)
        else:
            assert "Changes since" in result["reply"]
            app=DispatchEx("PowerPoint.Application")
            deck=app.Presentations.Open(str(file),True,False,False)
            try:
                errors=[]
                tables=0
                for slide in deck.Slides:
                    for shape in slide.Shapes:
                        if shape.HasTable:
                            tables+=1
                            assert shape.Table.Rows.Count==6
                            assert shape.Top+shape.Height<=deck.PageSetup.SlideHeight-60
                        if shape.HasTextFrame and shape.TextFrame.HasText:
                            frame=shape.TextFrame.TextRange
                            if frame.BoundHeight>shape.Height+1 or frame.BoundWidth>shape.Width+1:
                                errors.append((slide.SlideIndex,shape.Name))
                print("PowerPoint",deck.Slides.Count,"slides, overflow",errors)
                assert not errors and tables==1
            finally: deck.Close()
    print("PASS two independent network runs, desktop readback, history comparison, native Word and PowerPoint")
