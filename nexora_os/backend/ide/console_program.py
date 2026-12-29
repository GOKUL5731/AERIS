"""Package one tested solve function with a fixed command-line front end."""
import json
import re

from backend.ide.python_sandbox import isolated, VerificationError


class VerifiedProgram(str):
    """Created only after the published entry point has passed the isolated checks."""


def reference_cases(task):
    """Hold back independent edge cases for recognized problems with unambiguous units."""
    goal=" ".join(task.casefold().split()).rstrip(".?!")
    goal=re.sub(r"^convert(?:s|ing)? (?:a temperature (?:in|from) |from )?","",goal)
    goal=goal.replace("degrees ","").replace(" into "," to ")
    conversions={
        "celsius to fahrenheit":[[0,32],[100,212],[-40,-40],[1,33.8],[2.5,36.5],[-7.5,18.5]],
        "fahrenheit to celsius":[[32,0],[212,100],[-40,-40],[41,5],[36.5,2.5],[18.5,-7.5]],
        "kilometers to meters":[[0,0],[1,1000],[.75,750],[1.25,1250]],
        "meters to kilometers":[[0,0],[1000,1],[50,.05],[1750,1.75]],
        "hours to minutes":[[0,0],[1,60],[2.25,135],[.125,7.5]],
        "minutes to seconds":[[0,0],[1,60],[3.5,210],[.25,15]],
    }
    if goal in conversions:
        return conversions[goal]
    if re.fullmatch(r"count(?:s)? (?:the (?:number of )?)?words in (?:a |an |the )?(?:sentence|string|text)",goal):
        return [["rain falls",2],["",0],["  a   b\tc ",3],["one",1],["  ",0],["ஒரு சிறிய கதை",3]]
    if re.fullmatch(r"sort(?:s)? (?:a )?(?:list of )?(?:numbers|integers)(?: in (?:ascending|descending) order)?",goal):
        return [[values,sorted(values,reverse="descending" in goal)] for values in
                ([4,2,1],[],[8],[-2,7,0,-2],[3,3,3],[8,4,3,9,1,0])]
    return None


MAIN = """from solution import solve
import json
import sys


def main(args):
    if args == ["--help"]:
        print("Pass one value as an argument or enter it when prompted.")
        print("Use --json VALUE for typed JSON or --text VALUE for literal text.")
        return
    if not args:
        raw = input("Enter a value: ")
    elif len(args) == 1:
        raw = args[0]
    elif len(args) == 2 and args[0] in ("--json", "--text"):
        raw = args[1]
    else:
        sys.exit("Use --help for examples of accepted input.")
    if args[:1] == ["--text"]:
        value = raw
    else:
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            if args[:1] == ["--json"]:
                sys.exit("Invalid JSON value.")
            value = raw
    print(json.dumps(solve(value), allow_nan=False))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ArithmeticError, ValueError, TypeError, LookupError) as error:
        sys.exit(f"Check your input: {error}")
"""


def package(folder,cases,stop):
    from backend.ide.python_project import same
    main=folder/"main.py"
    main.write_text(MAIN,encoding="utf8")
    tests=("import unittest\nfrom solution import solve\n\n\nclass Examples(unittest.TestCase):\n"
           + "".join(f"    def test_case_{i}(self):\n        self.assertEqual(solve({value!r}), {expected!r})\n\n"
                     for i,(value,expected) in enumerate(cases,1))
           + '\nif __name__ == "__main__":\n    unittest.main()\n')
    (folder/"test_solution.py").write_text(tests,encoding="utf8")
    if main.read_text("utf8")!=MAIN or (folder/"test_solution.py").read_text("utf8")!=tests:
        raise VerificationError("Program readback failed. Nothing published.")
    report=isolated(["",[x for x,y in cases],str(folder),True],stop)
    if "error" in report or not same(report.get("results"),[y for x,y in cases]):
        raise VerificationError("The saved command-line program failed its isolated tests. Nothing published.")
    return report["results"]


def instructions(cases):
    example=json.dumps(cases[0][0],ensure_ascii=False)
    output=json.dumps(cases[0][1],ensure_ascii=False)
    return ("\nRun python main.py from this directory and enter the following example at the prompt.\n"
            +example+"\nExpected output\n"+output+"\n\nRun python test_solution.py to repeat the function tests.\n"
            "The solution lives in solution.py. Pass --text to keep a numeric string as text.\n")
