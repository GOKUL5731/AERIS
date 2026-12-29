import json
from pathlib import Path
from zipfile import ZipFile
import pytest
from backend import live_skills, live_projects, presence
from backend.ide import site_plan, site_bundle, live_site


def test_names_and_subjects():
    step = live_skills.plan(
        "Build a four-page website for Lotus with Home, Our Work, Rates and FAQ"
    )[0]
    assert step.pages == ("Home", "Our Work", "Rates", "FAQ")
    assert not site_plan.needs_names(step)
    assert step.value == "Lotus"
    assert site_plan.needs_names(
        site_plan.plan("Build a four-page website for Lotus with Home, About, FAQ")
    )
    assert not site_plan.plan("Create a website for an orchard with a pond")
    for bad in (
        "Home,Home",
        "Home, ../page",
        "Home, Test #2",
        "Home, One, one",
        "Home, One Two, One-Two",
        "Home, <img>",
        "Home, a,b,c,d,e,f,g,h",
    ):
        with pytest.raises(ValueError):
            site_plan.labels(bad)
    assert site_plan.filename("CON") == "page-con.html"


def test_structure_validation():
    initial = {"names": ["Home", "Rates", "FAQ"], "copy": {"Rates": "Current rates"}}
    changed = site_plan.revise_layout(initial, "rename", ("Rates", "Fees"))
    assert changed["copy"] == {"Fees": "Current rates"} and initial["copy"] == {
        "Rates": "Current rates"
    }
    for op, args in [
        ("remove", ("Home", "")),
        ("add", ("FAQ", "copy")),
        ("rename", ("Rates", "../unsafe")),
        ("rename", ("Rates", "About")),
    ]:
        with pytest.raises(ValueError):
            site_plan.revise_layout(initial, op, args)


def test_scoped_site_turn(tmp_path, monkeypatch):
    monkeypatch.setattr(live_projects, "ROOT", tmp_path / "projects")
    monkeypatch.setattr(live_skills, "DB", tmp_path / "history.db")
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(
        presence, "confirm", lambda *_: pytest.fail("unexpected confirmation")
    )

    def generate(body, site):
        return json.dumps({key: key + " test" for key in site["required"]})

    monkeypatch.setattr(presence, "answer", generate)
    turn = presence.routes().routes[0].endpoint

    def send(text, ref="", choice=""):
        return turn(presence.Conversation(text=text, site_ref=ref, choice=choice))

    ask = send("Build a four-page website")
    follow = send("A ceramics studio called River Clay", choice=ask["choice"])
    repeat = send("Home, Prices and FAQ", choice=follow["choice"])
    assert "4 pages" in repeat["reply"] and not live_projects.ROOT.exists()
    result = send("Home, Classes, Prices and FAQ", choice=repeat["choice"])
    assert result.get("verified"), result
    page = result["sitePreview"]
    assert "<b>River Clay</b>" in page["html"]
    assert all(c["links"] == 17 for c in page["checks"])
    assert "a ceramics studio called" not in page["html"]
    for instruction, names in [
        ("Rename the Prices page to Fees", ["Home", "Classes", "Fees", "FAQ"]),
        ("Remove the Classes page", ["Home", "Fees", "FAQ"]),
        (
            "Add a Visit page with text Come to <our> studio",
            ["Home", "Fees", "FAQ", "Visit"],
        ),
    ]:
        result = send(instruction, page["sha256"])
        assert result.get("verified"), result
        page = result["sitePreview"]
        assert page["pages"] == names
        with ZipFile(
            Path(result["reply"].splitlines()[-1]).parent / "site.zip"
        ) as archive:
            assert archive.namelist() == list(map(site_plan.filename, names))
    assert b"&lt;our&gt;" in site_bundle.snapshot(page["bundle"], "page-visit.html")
    assert send("Undo last website edit")["sitePreview"]["pages"] == [
        "Home",
        "Fees",
        "FAQ",
    ]


def test_custom_copy_is_checked_and_escaped():
    with pytest.raises(ValueError):
        live_site.render(
            "Studio",
            lambda *_: json.dumps({k: "demo" for k in live_site.FIELDS}),
            {"Classes": None},
        )
    assert not site_plan.needs_names(live_skills.Step("site", "test"))


@pytest.mark.parametrize(
    "text",
    [
        "Home, FAQ",
        "Home, Our Story, Lessons, Workshops, News, Press, Studio Visits, FAQ",
    ],
)
def test_page_limits_in_browser(tmp_path, text):
    names = site_plan.labels(text)
    layout = {
        "names": list(names),
        "copy": {label: "Read about " + label for label in site_plan.extras(names)},
    }
    source = live_site.render(
        "River Clay",
        lambda *_: json.dumps({key: key + " copy" for key in live_site.FIELDS}),
    )
    report = site_bundle.build(tmp_path, source, lambda: None, layout)
    assert report["passed"]
    assert len(report["files"]) == len(names)
    assert all(c["links"] == len(names) ** 2 + 1 and c["faq"] for c in report["checks"])
