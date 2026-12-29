"""Opt-in desktop test. Only a newly created disposable form can receive test input."""
import os,sys,time
from pathlib import Path
import win32api as api,win32gui as gui,win32con as con
if __name__=="__main__" and sys.argv[1:]==["--fixture"]:
    wc=gui.WNDCLASS()
    wc.hInstance=api.GetModuleHandle(None)
    wc.lpszClassName="AerisDisposableTest"
    wc.hbrBackground=con.COLOR_WINDOW+1
    wc.lpfnWndProc=gui.DefWindowProc
    gui.RegisterClass(wc)
    main=gui.CreateWindowEx(0,wc.lpszClassName,"Aeris field test",con.WS_OVERLAPPEDWINDOW,320,230,560,330,0,0,wc.hInstance,None)
    def control(name,y,initial):
        gui.CreateWindowEx(0,"Static",name,con.WS_CHILD|con.WS_VISIBLE,24,y,90,28,main,0,0,None)
        return gui.CreateWindowEx(con.WS_EX_CLIENTEDGE,"Edit",initial,con.WS_CHILD|con.WS_VISIBLE|con.WS_TABSTOP,125,y,320,38,main,y,0,None)
    other=control("Company",52,"Protected")
    city=control("City",125,"")
    gui.ShowWindow(main,con.SW_SHOW)
    try: gui.SetForegroundWindow(main)
    except gui.error: pass
    print(main,city,other,os.getpid(),flush=True)
    start=time.monotonic()
    while gui.IsWindow(main) and time.monotonic()-start<60:
        gui.PumpWaitingMessages()
        time.sleep(.01)
    sys.exit()

def run():
    from concurrent.futures import ThreadPoolExecutor
    from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
    import threading,subprocess,tempfile,functools
    from PySide6.QtWidgets import QApplication,QWidget
    from PySide6.QtCore import QTimer
    import win32process
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root))
    from backend import field_guide,app_work,presence,desktop_context
    app=QApplication([])
    app.setQuitOnLastWindowClosed(False)
    owner=QWidget()
    with tempfile.TemporaryDirectory() as tmp,ThreadPoolExecutor(1) as pool,ThreadingHTTPServer(('127.0.0.1',0),functools.partial(SimpleHTTPRequestHandler,directory=str(root/'frontend/dist'))) as server:
        presence.DATA=Path(tmp)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        guide=field_guide.install(owner,'http://127.0.0.1:'+str(server.server_port))
        original_show=field_guide.show
        def diagnostic(rect,label,man,valid,stop,**kw):
            print("Guide",rect,[(s.name(),s.geometry(),s.devicePixelRatio()) for s in app.screens()],api.GetMonitorInfo(api.MonitorFromPoint(rect[:2],2)),flush=True)
            def checked():
                ok=valid()
                if not ok: print('Changed',gui.GetForegroundWindow()==hwnd,api.GetLastInputInfo()==stamp,flush=True)
                return ok
            return original_show(rect,label,man,checked,stop,**kw)
        field_guide.show=diagnostic
        stamp=api.GetLastInputInfo()
        time.sleep(1)
        if stamp!=api.GetLastInputInfo():raise RuntimeError("Input active")
        proc=subprocess.Popen([sys.executable,__file__,"--fixture"],stdout=subprocess.PIPE,text=True)
        hwnd,city,other,child=map(int,proc.stdout.readline().split())
        import psutil
        assert child==proc.pid or psutil.Process(child).ppid()==proc.pid
        assert win32process.GetWindowThreadProcessId(hwnd)[1]==child
        def exercise():
            import pythoncom
            pythoncom.CoInitialize()
            try:
                target=desktop_context.target_for(hwnd)
                print("Fixture foreground",gui.GetForegroundWindow()==hwnd,gui.IsWindowEnabled(hwnd),flush=True)
                for _ in range(300):
                    if gui.GetForegroundWindow()==hwnd: break
                    time.sleep(.1)
                assert gui.GetForegroundWindow()==hwnd,"Fixture not activated"
                stamp=api.GetLastInputInfo()
                time.sleep(.8)
                assert target and target.pid==child
                app_work.find_windows=lambda name,*a:[target] if name=="survey" and desktop_context.target_for(hwnd)==target else []
                presence.confirm=lambda source,prompt: api.GetLastInputInfo()==stamp and "Aeris field test" in prompt and "Oslo" in prompt
                turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith('/turn'))
                for cmd,person in [("Point to the City field in Survey","woman"),('Click the City field in Survey then type "Oslo"',"man")]:
                    assert stamp==api.GetLastInputInfo(),"Input active"
                    result=turn(presence.Conversation(text=cmd,person=person))
                    print(cmd,result["reply"],flush=True)
                    assert result.get("verified"),result
                # GetWindowText cannot read another process's edit controls.
                # Use WM_GETTEXT for an independent check of these fixture handles.
                import ctypes
                def read(control):
                    assert win32process.GetWindowThreadProcessId(control)[1]==child
                    buf=ctypes.create_unicode_buffer(100)
                    ctypes.windll.user32.SendMessageW(ctypes.c_void_p(control),con.WM_GETTEXT,100,buf)
                    return buf.value
                assert read(city)=="Oslo" and read(other)=="Protected",(read(city),read(other))
                print("PASS targeted real mouse and keyboard, second field intact",flush=True)
            finally:
                pythoncom.CoUninitialize()
        future=pool.submit(exercise)
        timer=QTimer()
        timer.timeout.connect(lambda:app.quit() if future.done() else None)
        timer.start(150)
        app.exec()
        server.shutdown()
        if proc.poll() is None and gui.IsWindow(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1]==child:
            gui.PostMessage(hwnd,con.WM_CLOSE,0,0)
        future.result()

if __name__=="__main__" and sys.argv[1:]==["--temporary-form"]:
    run()
