import pytest
from backend import page_actions, task_intent

rows=[("Budget","1,200 USD"),("Spending","1,500 USD")]

@pytest.mark.parametrize("prompt,answer",[
    ("From this page subtract spending from budget","-300 USD"),
    ("Calculate budget minus spending on this page","-300 USD"),
    ("On this page subtract budget from spending","300 USD"),
    ("What is the difference between budget and spending on this page?","300 USD"),
    ("Using the table, add budget and spending","2,700 USD"),
])
def test_direction(prompt,answer):
    ok,reply=page_actions.facts(prompt,rows)
    assert ok and reply.split(" — ")[-1]==answer
    assert task_intent.parse(prompt).kind=="facts"

def test_labels_and_operations():
    data=[("Total area","12 km²"),("Water area","17 km²")]
    assert page_actions.facts("Read total area",data)==(True,"- Total area — 12 km²")
    assert page_actions.facts("Total area minus water area",data)[1].endswith(" — -5 km²")
    assert not page_actions.facts("sum and difference of spending and budget",rows)[0]
    assert not page_actions.facts("subtract expenses from budget and spending",rows)[0]
    assert not page_actions.facts("difference between budget and spending",[("Budget","100 USD"),("Spending","70 EUR")])[0]
