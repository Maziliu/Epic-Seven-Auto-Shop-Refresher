from typing import Callable, Optional
import logging
import threading
from E7X11ShopRefresh import E7X11ShopRefresh


class ShopRefreshService:
    def __init__(self, windowId: int):
        self.windowId = windowId
        self.e7ShopRefresh: Optional[E7X11ShopRefresh] = None
        self.onServiceCompletionCallback: Optional[Callable[[str], None]] = None
        self.observerCallbacks: list[Callable[[dict], None]] = []

    def setOnServiceCompletionCallback(self, callback: Callable[[str], None]) -> None:
        self.onServiceCompletionCallback = callback

    def runRefresh(self, worker: E7X11ShopRefresh, skystoneAmount: int) -> None:
        status = "completed"
        try:
            worker.start(skystoneAmount)
        except Exception:
            logging.exception("Shop refresh failed")
            status = "failed"
        if self.onServiceCompletionCallback:
            self.onServiceCompletionCallback(status)

    def start(self, skystoneAmount: int, friendshipLimit: Optional[int] = None) -> None:
        self.e7ShopRefresh = E7X11ShopRefresh(
            windowId=self.windowId, friendshipLimit=friendshipLimit
        )
        self.e7ShopRefresh.attachObserver(self.onShopRefresh)
        shopRefreshProcess = threading.Thread(
            target=self.runRefresh,
            args=(self.e7ShopRefresh, skystoneAmount),
            daemon=True,
        )
        shopRefreshProcess.start()

    def stop(self) -> None:
        if self.e7ShopRefresh:
            self.e7ShopRefresh.stop()

    def attachObserver(self, callback: Callable[[dict], None]) -> None:
        self.observerCallbacks.append(callback)

    def notifyObservers(self, data: dict) -> None:
        for callback in self.observerCallbacks:
            callback(data)

    def onShopRefresh(self, data: dict) -> None:
        self.notifyObservers(data)
