"""Compare the same local readings with a deliberately invalid grouped agent."""
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import live_skills as skills, live_reports, report_team
from backend.agents.registry import AgentRegistry

def benchmark():
    with TemporaryDirectory() as folder, patch.object(skills,"DB",Path(folder)/"report.db"):
        stop=lambda:None
        for n in range(40):
            skills.notebook(skills.Step("task",f"Review specimen {n}"))
            skills.notebook(skills.Step("reminder",f"Collect readings {n}",3600))
        live_reports.agent("create","alpha tasks reminders",stop)
        live_reports.agent("create","bravo tasks reminders",stop)
        original=AgentRegistry.run_agent
        read=skills.execute
        delegate=live_reports.delegate
        reads=[]
        def broken(self,key,payload):
            result=original(self,key,payload)
            if self._agents[key].spec.name=="alpha":
                result["summary"]="incorrect result"
            return result
        def count(step):
            reads.append(step.kind)
            return read(step)
        def uncached(*args,**kwargs):
            kwargs.pop("readings_cache",None)
            return delegate(*args,**kwargs)
        def measure(label,expected,workers):
            times=[]
            for _ in range(9):
                reads.clear()
                start=perf_counter()
                report=report_team.run("tasks reminders",stop)
                times.append((perf_counter()-start)*1000)
                assert report.verified and "incorrect result" not in report
                assert "Review specimen 39" in report and "Collect readings 0" in report
                assert [c["agent"] for c in report.checks]==workers
                assert len(reads)==expected
            print(f"{label} · {expected} reads · {median(times):.2f} ms median over 9 runs")
        with patch.object(AgentRegistry,"run_agent",broken),patch.object(skills,"execute",count):
            with patch.object(report_team,"cooling",return_value=set()):
                with patch.object(report_team,"delegate",uncached):
                    measure("Repeated reads",4,["tasks","reminders"])
                measure("Reused readings",2,["tasks","reminders"])
            measure("Alternate saved agent",2,["bravo"])

if __name__=="__main__":
    benchmark()
