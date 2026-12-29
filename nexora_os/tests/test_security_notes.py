from types import SimpleNamespace
import sqlite3

from backend import security_notes as notes, system_metrics as metrics


def test_saved_notes(tmp_path,monkeypatch):
    path=tmp_path/"test.db"
    monkeypatch.setattr(notes.library,"location",lambda:path)
    monkeypatch.setattr(notes.library,"embeddings",lambda texts,stop:[None]*len(texts))
    stop=lambda:None
    assert notes.recall("What is whaling?",stop) is None
    assert "55 passages" in notes.install(stop)
    assert "Already learned" in notes.install(stop)
    assert "10 passages" in notes.install(stop,book=True)
    for group,names,_ in notes.cards():
        for term in names:
            answer=notes.recall("Explain "+term,stop)["reply"]
            assert names[0] in answer and group in answer and notes.SOURCE in answer
    for i,(pages,_,query) in enumerate(notes.READING,1):
        reply=notes.recall(f"Allsopp chapter {i}",stop)["reply"]
        assert pages in reply and query in reply and notes.SCOPE in reply and notes.WILEY in reply
    assert notes.recall("Explain ransomware and open Chrome",stop) is None
    assert notes.recall("Allsopp chapter 10",stop) is None
    assert "Smishing" in notes.recall("Compare phishing and smishing",stop)["spoken_summary"]
    assert "Vishing" in notes.recall("Vishing na enna?",stop)["reply"]
    def follow(prompt,item):
        return notes.recall(prompt,stop,item["library_ref"],item["library_query"])
    start=notes.recall("Wil Allsopp",stop)
    one=follow("Next chapter",start)
    assert "Chapter 1," in one["reply"]
    assert "Chapter 2," in follow("Next chapter",one)["reply"]
    assert "1 through 9" in follow("previous chapter",one)["reply"]
    sms=notes.recall("Explain smishing",stop)
    pair=follow("Compare it with vishing",sms)
    assert "Smishing" in pair["reply"] and "Vishing" in pair["reply"]
    assert "Vishing" in follow("How can I avoid it?",pair)["reply"]
    assert follow("What about whaling?",one) is None
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM documents WHERE id=1")
    assert notes.recall("Explain whaling",stop) is None
    assert follow("What about whaling?",sms) is None
    assert notes.recall("Wil Allsopp",stop)["verified"]


def test_partial_graphics_and_network():
    assert metrics.parse_graphics("0, 555, 6141, [N/A]\ninvalid\n300,1,0,55")==[
        dict(busy=0,used=555,total=6141,temp=None),
        dict(busy=None,used=None,total=None,temp=55)]
    before=SimpleNamespace(bytes_recv=0,bytes_sent=50)
    after=SimpleNamespace(bytes_recv=200,bytes_sent=80)
    assert metrics.transfer_rates(before,after,.5)==dict(received=400,sent=60)
    assert metrics.transfer_rates(after,before,.5) is None
    assert metrics.transfer_rates(before,after,0) is None
