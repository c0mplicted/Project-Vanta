"""Presentation preferences are independent of the encoder's settings file."""
import json
from PySide6.QtCore import QObject, Property, Signal, Slot, QSettings, QTimer, QRect, Qt
from PySide6.QtWidgets import QApplication
from . import __version__

DEFAULT = dict(scale=100, density=1, accent=0, opacity=83, blur=65, brightness=100,
               glow=100, stars=58, background=0, fontSize=100, effects=85,
               speed=100, reduced=False, ambient=True, particles=True,
               parallax=32, intensity=85, quality=0, gpu=True, resolution=100,
               rate=0, pause=True, saver=False, remember=True, notify=True, sound=False)
LIMITS = dict(scale=(75,150),density=(0,2),accent=(0,4),opacity=(65,100),
              brightness=(0,130),glow=(0,150),background=(0,3),fontSize=(90,115),
              speed=(60,150),quality=(0,3),resolution=(50,100),rate=(0,3))

class Preferences(QObject):
    changed = Signal()
    def __init__(self, store=None):
        super().__init__()
        self.store = store or QSettings("Vanta", "Eclipse")
        self.data = DEFAULT.copy()
        self.timer = QTimer(self, singleShot=True, interval=200)
        self.timer.timeout.connect(self.flush)
        try:
            data = json.loads(self.store.value('appearance','{}'))
            for key in DEFAULT:
                if key in data:
                    self.set(key,data[key])
        except (TypeError, ValueError):
            pass

    @Property(str, constant=True)
    def version(self):
        return __version__

    @Property('QVariantMap', notify=changed)
    def values(self):
        return self.data.copy()

    @Slot(str,'QVariant')
    def set(self, key, value):
        if key not in DEFAULT:
            return
        if isinstance(DEFAULT[key],bool):
            value = bool(value)
        else:
            lo,hi=LIMITS.get(key,(0,100))
            value=max(lo,min(hi,round(float(value))))
        if self.data[key] != value:
            self.data[key]=value
            self.changed.emit()
            self.timer.start()

    @Slot()
    def reset(self):
        self.data=DEFAULT.copy()
        self.store.remove("window")
        self.changed.emit()
        self.flush()

    def flush(self):
        self.store.setValue("appearance",json.dumps(self.data))
        if not self.data["remember"]:
            self.store.remove("window")
        self.store.sync()

    def attach(self, window):
        self.window=window
        area=QApplication.primaryScreen().availableGeometry()
        rect=self.store.value("window") if self.data["remember"] else None
        if not isinstance(rect,QRect) or not any(screen.availableGeometry().contains(rect.center()) and
                screen.availableGeometry().contains(rect.topLeft()) for screen in QApplication.screens()):
            rect=QRect(0,0,min(1460,area.width()-40),min(940,area.height()-65))
            rect.moveCenter(area.center())
        else:
            area=QApplication.screenAt(rect.center()).availableGeometry()
            rect.setWidth(min(rect.width(),area.width()-16))
            rect.setHeight(min(rect.height(),area.height()-48))
            rect.moveLeft(min(rect.left(),area.right()-rect.width()))
            rect.moveTop(max(area.top()+32,min(rect.top(),area.bottom()-rect.height())))
        window.setGeometry(rect)
        window.show()

    def finish(self):
        if self.data['remember'] and self.window.windowState()!=Qt.WindowMinimized:
            self.store.setValue("window",self.window.geometry())
        self.flush()

    @Slot()
    def announce(self):
        if self.data['notify'] and not self.window.isActive():
            self.window.alert(5000)
        if self.data['sound']:
            QApplication.beep()

