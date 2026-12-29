"""Run the actual local coding model and WASI through an isolated Windows conversation."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions to check repair results.")
    with tempfile.TemporaryDirectory(prefix="aeris-repair-") as tmp:
        root = Path(tmp)
        os.environ["AERIS_DATA_ROOT"] = tmp
        from backend import live_projects, live_skills, live_workbench, presence
        from backend.ide.project_tests import snapshot, passed

        shop = root / "shop"
        shop.mkdir()
        (shop / "invoice.py").write_text(
            "def total(price, quantity)  # subtotal\n    return price + quantity\n")
        (shop / "cart.py").write_text(
            "from invoice import total\ndef subtotal(price, quantity):\n    return total(price, quantity) + 1\n")
        (shop / "test_bill.py").write_text(
            "from cart import subtotal as total\nimport pytest\n"
            "@pytest.mark.parametrize('price,quantity,expected', [(12,5,60),(0,3,0),(7,1,7),(4,0,0)])\n"
            "def test_sales(price,quantity,expected):\n"
            "    assert total(price,quantity)==expected\n"
            "def test_invalid():\n"
            "    with pytest.raises(TypeError): total(None,2)\n"
            if "--parametrize" in sys.argv else
            "from cart import subtotal as total\nimport unittest\nclass TestBill(unittest.TestCase):\n"
            "    def test_sales(self):self.assertEqual(total(12,5),60)\n"
            "    def test_free(self):self.assertEqual(total(0,3),0)\n"
            "    def test_one(self):self.assertEqual(total(7,1),7)\n")
        before = snapshot(shop, lambda: None)
        with (patch.object(presence, "DATA", root),
              patch.object(live_projects, "ROOT", root / "reviews"),
              patch.object(live_skills, "DB", root / "memory.sqlite"),
              patch.object(live_workbench, "picker", return_value=shop),
              patch.object(presence, "confirm", return_value=True)):
            turn = presence.routes().routes[0].endpoint
            result = turn(presence.Conversation(text="Run my project and fix the errors."))
        print(result["reply"])
        assert snapshot(shop, lambda: None) == before
        review, = (root / "reviews").glob("python-review-*")
        report = json.loads((review / "verification.json").read_text(encoding="utf8"))
        assert report["passed"] and passed(report["readback_tests"])
        if "--parametrize" in sys.argv:
            assert report["baseline"]["ran"]==report["readback_tests"]["ran"]==5
            assert report["baseline"]["discovered"]==report["readback_tests"]["discovered"]
        assert report["changed"] == ["cart.py", "invoice.py"]
        assert (review / "source/test_bill.py").read_bytes() == before["test_bill.py"]
        assert "repaired copy" in result["spoken_summary"]
        # Independent examples were never included in the model input.
        from backend.ide.project_tests import run_tests
        copy = snapshot(review / "source", lambda: None)
        copy["test_extra.py"] = (
            b"from cart import subtotal\ndef test_more():\n"
            b"    for p in (2, 12.5, 32):\n"
            b"        for q in (0, 2, 7, 15): assert subtotal(p, q) == p*q\n")
        assert passed(run_tests(copy, lambda: None))
        print("Verified saved files, originals, spoken summary and 12 unseen input pairs.")


if __name__ == "__main__":
    main()
