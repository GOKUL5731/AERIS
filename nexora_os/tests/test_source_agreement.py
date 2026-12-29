import pytest
from backend import source_agreement as check, embedded_browser as browser, presence
from backend.research_sources import Source

def pair(a,b):
    return [Source("Original","https://first.org/a",a,"Page"),Source("Update","https://second.org/b",b,"Page")]

@pytest.mark.parametrize("left,right",[
    ("1.5 km","1,500 meters"),("60 minutes","1 hour"),("1 kilogram","1000 g"),
    ("2 kilowatt-hours","2000 Wh"),("20%","20 percent")])
def test_equivalent(left,right):
    ok,text=check.compare(pair(*[f"The measured average was {v}." for v in (left,right)]))
    assert ok and "Matching figures" in text and left in text and right in text

@pytest.mark.parametrize("left,right",[
    ("The measured average was 2 kg.","The measured average was 2 km."),
    ("In 2024 the class enrolled 150 students.","In 2025 the class enrolled 200 students."),
    ("The campus has 200 students.","The small campus has 250 students."),
    ("The completion rate was 25 percent.","The completion rate was 25 percentage points."),
    ("The test took 5 minutes.","The test took at least 10 minutes."),
    ("The test is required for admission.","The test is not only required for admission.")])
def test_no_inference(left,right):
    ok,text=check.compare(pair(left,right))
    assert not ok and "unclear" in text

def test_topic_and_negation():
    a="The morning shuttle is available on weekends. The bus has 50 seats."
    b="The morning shuttle is not available on weekends. The bus has 40 seats."
    ok,text=check.compare(pair(a,b))
    assert ok and "Possible contradiction" in text and "Different figures" in text
    ok,text=check.compare(pair(a,b),topic="shuttle")
    assert ok and "seats" not in text
    assert not check.compare(pair(a,b),topic="airplanes")[0]

def test_deep_followup_and_same_host(monkeypatch,tmp_path):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"answer",lambda *_:pytest.fail("Unexpected model call"))
    items=pair("First","Second")
    items[1]=Source("Update","https://first.org/b","Second","Page")
    pages=["Archive\n"*1500+f"The annual program enrolled {n} students." for n in [700,900]]
    key=browser.remember(browser.BrowserReport("","Agreement",items,pages=pages))
    turn=presence.routes().routes[0].endpoint
    result=turn(presence.Conversation(text="Do these sources agree about enrollment?",browser_ref=key))
    assert result["verified"] and "Different figures" in result["reply"]
    result=turn(presence.Conversation(text="Do these sources agree about students?",browser_ref=key))
    assert result["verified"] and result["source_count"]==2 and "share a host" in result["reply"]
    assert "[1]" in result["reply"] and "[2]" in result["reply"]
    browser.discard(key)
    stale=turn(presence.Conversation(text="Do these sources agree?",browser_ref=key))
    assert not stale["verified"] and "browser_ref" not in stale

def test_shared_opening_distinct_results(monkeypatch):
    urls=["https://first.org/","https://second.org/"]
    def visit(verb,url):
        n=50 if url==urls[0] else 60
        text="Identical introductory text. "*800+f"The shuttle has {n} seats."
        return True,(url,"Shuttle",text)
    def answer(body):
        assert "50 seats" in body.document and "60 seats" in body.document
        return "The capacities differ [1] [2]."
    monkeypatch.setattr(presence,"answer",answer)
    ok,report=browser.compare_pages(urls,False,visit,lambda:None,lambda *_:None)
    assert ok and "Different figures" in report and "first difference" in report

def test_repetition_in_introduction_to_example():
    intro="The following example calculates the result for each sample:"
    ok,text=check.compare(pair(intro,intro),topic="sample")
    assert ok and "Repeated wording" in text
