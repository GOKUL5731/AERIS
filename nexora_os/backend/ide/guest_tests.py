"""Runner supplied as text to isolated CPython. Never import a project on the host."""
import contextlib
import functools
import importlib.util
import inspect
import json
import re
import sys
import types
import unittest
from collections import deque


class Quiet:
    def write(self, data):
        return len(data)

    def flush(self):
        pass


class Marks:
    """Small synchronous pytest subset, only installed inside the WASI guest."""
    @staticmethod
    def parametrize(argnames, argvalues):
        single = isinstance(argnames,str) and "," not in argnames
        if isinstance(argnames,str):
            keys = [key.strip() for key in argnames.rstrip(",").split(",")]
        else:
            keys = list(argnames)
        if (not keys or len(set(keys))!=len(keys) or
                not all(isinstance(key,str) and key.isidentifier() for key in keys)):
            raise ValueError("Expected distinct parameter names.")
        if not isinstance(argvalues,(tuple,list,range)) or not 1<=len(argvalues)<=100:
            raise ValueError("Use a list, tuple or range with 1 to 100 cases.")
        rows=[]
        for values in argvalues:
            if single:
                values=(values,)
            if not isinstance(values,(list,tuple)) or len(values)!=len(keys):
                raise ValueError("Parameter count does not match the test values.")
            rows.append(dict(zip(keys,values)))

        def decorate(func):
            existing=getattr(func,"_aeris_cases",[{}])
            if len(existing)*len(rows)>100:
                raise ValueError("Select a project containing 1 to 100 supported tests.")
            if set(existing[0]).intersection(keys):
                raise ValueError("Repeated test parameter.")
            func._aeris_cases=[dict(previous,**row) for previous in existing for row in rows]
            return func
        return decorate


@contextlib.contextmanager
def raises(expected_exception, *, match=None):
    exceptions=expected_exception if isinstance(expected_exception,tuple) else (expected_exception,)
    if not exceptions or not all(isinstance(t,type) and issubclass(t,BaseException) for t in exceptions):
        raise TypeError("Expected an exception type.")
    info=types.SimpleNamespace()
    try:
        yield info
    except exceptions as error:
        if match is not None and not re.search(match,str(error)):
            raise AssertionError("Exception message did not match "+str(match)) from error
        info.type=type(error)
        info.value=error
    else:
        raise AssertionError("Expected "+", ".join(t.__name__ for t in exceptions)+" but no exception was raised.")


def function_cases(obj):
    if inspect.iscoroutinefunction(obj) or inspect.isgeneratorfunction(obj) or inspect.isasyncgenfunction(obj):
        raise TypeError("Use synchronous tests without fixtures.")
    parameters=inspect.signature(obj).parameters
    rows=getattr(obj,"_aeris_cases",None)
    if rows is None:
        if parameters:
            raise TypeError("Use synchronous tests without fixtures.")
        yield "",obj
        return
    if not rows or any(p.kind not in (p.POSITIONAL_OR_KEYWORD,p.KEYWORD_ONLY) or
                       p.default is not p.empty for p in parameters.values()):
        raise TypeError("Use named test parameters without defaults or fixtures.")
    for index,row in enumerate(rows):
        if set(row)!=set(parameters):
            raise TypeError("Each test argument needs a parameter value. Fixtures are unsupported.")
        case=functools.partial(obj,**row)
        case.__name__=obj.__name__
        yield "["+str(index)+"]",case


def execute(files):
    adapter=types.ModuleType("pytest")
    adapter.mark=Marks()
    adapter.raises=raises
    sys.modules["pytest"]=adapter
    sys.path.extend(["/project", "/project/src", "/project/tests"])
    suite = unittest.TestSuite()
    names = {}
    calls = deque(maxlen=40)
    outcomes = []

    def observe(frame,event,arg):
        code = frame.f_code
        if event=="call" and code.co_filename.startswith("/project/") and code.co_name!="<module>":
            where = (code.co_filename[9:],code.co_firstlineno,code.co_name)
            if where not in calls:
                calls.append(where)

    class Results(unittest.TestResult):
        def startTest(self, test):
            super().startTest(test)
            calls.clear()
            sys.setprofile(observe)

        def stopTest(self, test):
            sys.setprofile(None)
            super().stopTest(test)

        def record(self, test, status, err=None):
            row = {"test":names.get(test,str(test)),"status":status}
            if err:
                row["error"] = (err[0].__name__+": "+str(err[1]))[:240]
                row["calls"] = list(calls)[-12:]
            outcomes.append(row)

        def addSuccess(self,test):
            self.record(test,"pass")

        def addFailure(self,test,err):
            self.record(test,"fail",err)

        def addError(self,test,err):
            self.record(test,"error",err)

        def addSkip(self,test,reason):
            self.record(test,"skip")

        def addExpectedFailure(self,test,err):
            self.record(test,"expected failure",err)

        def addUnexpectedSuccess(self,test):
            self.record(test,"unexpected success")

        def addSubTest(self,test,subtest,err):
            if err is not None:
                self.record(test,"fail",err)
                super().addSubTest(test,subtest,err)

    with contextlib.redirect_stdout(Quiet()),contextlib.redirect_stderr(Quiet()):
        for index,path in enumerate(files):
            try:
                spec=importlib.util.spec_from_file_location("aeris_test_"+str(index),"/project/"+path)
                module=importlib.util.module_from_spec(spec)
                sys.modules[spec.name]=module
                spec.loader.exec_module(module)
                hooks={"pytestmark","pytest_plugins","setup_module","teardown_module",
                       "setup_function","teardown_function"}
                if hooks.intersection(vars(module)) or any(key.startswith("pytest_") for key in vars(module)):
                    raise TypeError("Module-level pytest hooks, setup and marks require a full pytest runner.")
                count=0
                for name,obj in sorted(vars(module).items()):
                    if getattr(obj,"__module__",None)!=spec.name:
                        continue
                    if inspect.isfunction(obj) and name.startswith("test_"):
                        for suffix,case in function_cases(obj):
                            test=unittest.FunctionTestCase(case)
                            names[test]=path+"::"+name+suffix
                            suite.addTest(test)
                            count+=1
                            if len(names)>100:
                                raise ValueError("Select a project containing 1 to 100 supported tests.")
                    if inspect.isclass(obj) and name.startswith("Test") and not issubclass(obj,unittest.TestCase):
                        raise TypeError("Use unittest.TestCase classes or standalone test functions.")
                    if inspect.isclass(obj) and issubclass(obj,unittest.TestCase):
                        for test in unittest.defaultTestLoader.loadTestsFromTestCase(obj):
                            method=getattr(test,test._testMethodName)
                            if (hasattr(method,"_aeris_cases") or inspect.iscoroutinefunction(method)
                                    or inspect.isgeneratorfunction(method) or inspect.isasyncgenfunction(method)):
                                raise TypeError("Use synchronous unittest methods without parameter decorators.")
                            names[test]=path+"::"+name+"."+test._testMethodName
                            suite.addTest(test)
                            count+=1
                if not count:
                    raise ValueError("No supported tests found in this file.")
            except BaseException as exc:
                error = {"error":path+" · "+type(exc).__name__+": "+str(exc)[:180]}
                if isinstance(exc, SyntaxError) and (exc.filename or "").startswith("/project/"):
                    error["syntax"] = {"file":exc.filename[9:], "line":exc.lineno, "reason":exc.msg[:120]}
                return error
        if not 1<=len(names)<=100:
            return {"error":"Select a project containing 1 to 100 supported tests."}
        result=Results()
        suite.run(result)
        sys.setprofile(None)
    return {"tests":outcomes,"discovered":list(names.values()),"ran":result.testsRun}


if __name__=="__main__":
    print(json.dumps(execute(json.loads(sys.argv[1])),ensure_ascii=True))
