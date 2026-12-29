"""Check text bounds on read-only test slides using installed Windows PowerPoint."""
from pathlib import Path
import sys,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.embedded_browser import BrowserReport
from backend.research_sources import Source
from backend.research_office import deck
from win32com.client import Dispatch
items=[Source(("Solar radiation and conversion efficiency of silicon photovoltaic cells "*2).strip(),
    "https://example.org/"+str(i),"A sample excerpt for testing daylight capture and solar panel output. "*18,
    "Reference excerpt") for i in (1,2,3)]
report=BrowserReport("","Solar energy and the performance of photovoltaic panels",items,
    "Local interpretation · unverified\n"+"A comparison of the two sources [1] and [2] with different technologies. "*6,
    ["Only the available excerpts were compared. Check original sources for context."],"Retrieved 2026-12-21")
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/"check.pptx"
    path.write_bytes(deck(report))
    app=Dispatch("PowerPoint.Application")
    doc=app.Presentations.Open(str(path),True,False,False)
    try:
        errors=[]
        for slide in doc.Slides:
            for shape in slide.Shapes:
                if shape.HasTextFrame and shape.TextFrame.HasText:
                    frame=shape.TextFrame.TextRange
                    if frame.BoundHeight>shape.Height+1 or frame.BoundWidth>shape.Width+1:
                        errors.append((slide.SlideIndex,shape.Name,frame.BoundHeight,shape.Height))
        print(doc.Slides.Count,"slides",errors)
        assert not errors
    finally:
        doc.Close()
    from backend.research_office import word
    from win32com.client import DispatchEx
    path=Path(tmp)/"check.docx"
    path.write_bytes(word(report))
    word_app=DispatchEx("Word.Application")
    try:
        document=word_app.Documents.Open(str(path),ReadOnly=True,AddToRecentFiles=False,Visible=False)
        try:
            content=document.Content.Text
            assert report.topic in content and all(s.url in content and s.excerpt[:100] in content for s in items)
            print("Word reopened",document.ComputeStatistics(2),"pages with source evidence")
        finally:
            document.Close(False)
    finally:
        word_app.Quit(False)
