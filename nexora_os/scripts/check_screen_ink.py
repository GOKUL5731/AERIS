"""Render Aeris annotations in a virtual Qt display with no desktop access."""
import os
os.environ["QT_QPA_PLATFORM"]="offscreen"
from concurrent.futures import ThreadPoolExecutor
from PySide6.QtWidgets import QApplication,QWidget
from PySide6.QtCore import Qt
from backend import screen_ink as ink

def main():
    app=QApplication([])
    assert app.platformName()=="offscreen"
    owner=QWidget()
    timer=ink.install(owner)
    layer=timer.layer
    assert layer.windowFlags()&Qt.WindowTransparentForInput
    assert layer.windowFlags()&Qt.WindowDoesNotAcceptFocus
    assert layer.testAttribute(Qt.WA_TransparentForMouseEvents)
    with ThreadPoolExecutor(1) as pool:
        def ask(line):
            mark=ink.parse(line)
            future=pool.submit(ink.show,mark,lambda:None)
            while not future.done():
                app.processEvents()
            assert future.result()[0],future.result()
        for shape in ("circle","box","triangle","square","rectangle","arrow","line","check mark","cross"):
            ask("Draw a blue "+shape+" on my screen")
            frame=layer.grab().toImage()
            assert any(frame.pixelColor(x,y).name()==ink.colors["blue"] for x in range(300,500) for y in range(200,400)),shape
            ask("Clear screen ink")
            assert not layer.isVisible() and not layer.marks
        ask('Write "Review" on screen at the top left')
        assert layer.marks[0][0].text=="Review"
        frame=layer.grab().toImage()
        assert any(frame.pixelColor(x,y).name()==ink.colors["orange"] for x in range(100,260) for y in range(80,150))
        ask("Remove screen annotations")
        assert not layer.isVisible()
    print("PASS nine shapes, text, input transparency flags and clearing")

if __name__=="__main__":
    main()
