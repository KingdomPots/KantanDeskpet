"""Run the bundled KantanPainter tools on their native Canvas2D surface."""
import base64
import json
from localization import tr
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile


class PaintEngine:
    def __init__(self, owner):
        self.last_surface = None
        self.profile = QWebEngineProfile(owner)
        self.page = QWebEnginePage(self.profile, self.profile)
        self.call((Path(__file__).parent / "paint/painter-core.js").read_text("utf-8"))

    def call(self, script):
        # Complete each batch before accepting other user input. This also
        # guarantees an immediate Save or layer switch sees the latest pixels.
        loop = QEventLoop()
        result = []
        def done(value):
            result.append(value)
            loop.quit()
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)
        timeout.start(10000)
        self.page.runJavaScript(script, 0, done)
        if not result:
            loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        if not result:
            raise RuntimeError(tr("The painting surface stopped responding."))
        return result[0]

    def begin(self, image, tool, size, hardness, colour, points):
        tip = dict(size=size, hardness=hardness/100, color=colour, opacity=1,
                   erase=tool=="Eraser", paper=False,
                   shape="square" if tool=="Pencil" else "circle")
        # Reuse the Canvas2D surface only when its last committed pixels match.
        # Undo, imports and layer changes can replace or mutate the PIL image.
        raw = image.tobytes()
        pixels = None if self.last_surface == (image.size, raw) else base64.b64encode(raw).decode("ascii")
        self.last_surface = None
        args = [*image.size, pixels, tip]
        return self.sample(image, tool, points, setup="DeskpetPaint.begin(..." + json.dumps(args) + ");")

    def finish(self, image):
        self.last_surface = image.size, image.tobytes()

    def sample(self, image, tool, points, *, setup=""):
        value = self.call(setup + "DeskpetPaint.sample(..." + json.dumps([tool, points]) + ")")
        if tool == "Eyedropper" or not value:
            return value
        left, top, width, height, pixels = json.loads(value)
        image.paste(Image.frombytes("RGBA", (width, height), base64.b64decode(pixels)), (left, top))
        return left, top, width, height
