import sys
import os
import time
from threading import Event
from typing import Callable, Optional, Tuple
import numpy as np
import random

from EpicSeven import Inventory
from X11Utilities import (
    WindowGeometry,
    click,
    findClickPosition,
    getWindowGeometry,
    scroll,
    takeScreenshot,
)

if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    ASSETS_DIRECTORY = os.path.join(sys._MEIPASS, "assets")
else:
    ASSETS_DIRECTORY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")

CONFIRM_BUTTON_X_RATIO: float = 0.58
CONFIRM_BUTTON_Y_RATIO: float = 0.65
CONFIRM_BUY_BUTTON_X_RATIO: float = 0.55
CONFIRM_BUY_BUTTON_Y_RATIO: float = 0.70
BUY_BUTTON_X_OFFSET_RATIO: float = 0.4318
BUY_BUTTON_Y_OFFSET_RATIO: float = 0.025
REFRESH_BUTTON_X_RATIO: float = 0.1625
REFRESH_BUTTON_Y_RATIO: float = 0.9148
BOTTOM_ITEM_SEARCH_START_Y_RATIO: float = 0.60
SHOP_TEMPLATE_REFERENCE_HEIGHT = 1044

DEFAULT_ACTION_DELAY: float = 1

SKYSTONES_PER_REFRESH = 3

def delay(customDelayInSeconds: Optional[float] = None) -> None:
    if customDelayInSeconds:
        time.sleep(customDelayInSeconds + random.randint(0, 100) / 1000)
    else:
        time.sleep(DEFAULT_ACTION_DELAY + random.randint(0, 100) / 1000)

class E7X11ShopRefresh:
    def __init__(self, windowId: int, friendshipLimit: Optional[int] = None):
        self.windowId: int = windowId
        self.friendshipLimit = friendshipLimit
        self.inventory: Inventory = Inventory()
        self.refreshCount: int = 0
        self.loopActive: bool = False
        self.stopRequested = Event()
        self.observerCallbacks: list[Callable[[dict], None]] = []
        self.onCompletionCallbacks: list[Callable[[], None]] = []

    def attachObserver(self, callback: Callable[[dict], None]) -> None:
        self.observerCallbacks.append(callback)

    def attachOnComplete(self, callback: Callable[[], None]) -> None:
        self.onCompletionCallbacks.append(callback)

    def notifyObservers(self) -> None:
        data = {
            "Refresh Count": self.refreshCount,
            **self.inventory.getItems(),
        }
        for callback in self.observerCallbacks:
            callback(data)

    def notifyCompletion(self) -> None:
        for callback in self.onCompletionCallbacks:
            callback()

    def stop(self) -> None:
        self.stopRequested.set()

    def clickConfirmBuyItem(self) -> None:
        geometry: WindowGeometry = getWindowGeometry(self.windowId)
        confirmX = geometry.width * CONFIRM_BUY_BUTTON_X_RATIO
        confirmY = geometry.height * CONFIRM_BUY_BUTTON_Y_RATIO
        click(self.windowId, confirmX, confirmY)

    def clickConfirmRefresh(self) -> None:
        geometry: WindowGeometry = getWindowGeometry(self.windowId)
        confirmX = geometry.width * CONFIRM_BUTTON_X_RATIO
        confirmY = geometry.height * CONFIRM_BUTTON_Y_RATIO
        click(self.windowId, confirmX, confirmY)

    def buyItem(self, key: str, itemPosition: Tuple[int, int]) -> None:
        x, y = itemPosition
        geometry: WindowGeometry = getWindowGeometry(self.windowId)

        correctedX = x + geometry.width * BUY_BUTTON_X_OFFSET_RATIO
        correctedY = y + geometry.height * BUY_BUTTON_Y_OFFSET_RATIO

        click(self.windowId, correctedX, correctedY)
        delay(0.5)
        self.clickConfirmBuyItem()
        self.inventory.incrementItem(key)
        self.notifyObservers()

    def searchBuyItems(self, screenshot: np.ndarray, startYRatio: float = 0.0) -> None:
        height = screenshot.shape[0]
        templateScale = height / SHOP_TEMPLATE_REFERENCE_HEIGHT
        startY = int(round(height * startYRatio))
        searchRegion = screenshot[startY:, :] if startY > 0 else screenshot

        for key in self.inventory.getKeys():
            if self.stopRequested.is_set():
                return
            if (
                key == "Friendship"
                and self.friendshipLimit is not None
                and self.inventory.getItemCount(key) >= self.friendshipLimit
            ):
                continue
            imagePath = os.path.join(ASSETS_DIRECTORY, f"{key.lower()}.png")
            if not os.path.exists(imagePath):
                raise FileNotFoundError()

            itemPosition = findClickPosition(
                searchRegion, imagePath, templateScale=templateScale
            )
            if itemPosition is None:
                continue

            if self.stopRequested.is_set():
                return
            adjustedPosition = (itemPosition[0], itemPosition[1] + startY)
            self.buyItem(key, adjustedPosition)
            delay()

    def refreshShop(self) -> None:
        geometry: WindowGeometry = getWindowGeometry(self.windowId)
        refreshX = geometry.width * REFRESH_BUTTON_X_RATIO
        refreshY = geometry.height * REFRESH_BUTTON_Y_RATIO

        click(self.windowId, refreshX, refreshY)
        delay(0.5)
        self.clickConfirmRefresh()
        self.refreshCount += 1
        self.notifyObservers()

    def scrollShop(self, clicks: int = 5) -> None:
        geometry: WindowGeometry = getWindowGeometry(self.windowId)
        centerX = geometry.width * 0.6
        centerY = geometry.height * 0.5
        scroll(self.windowId, centerX, centerY, clicks=clicks, direction="down")

    def performRefreshCycle(self) -> None:
        screenshotTop = takeScreenshot(self.windowId)
        self.searchBuyItems(screenshotTop)
        if self.stopRequested.is_set():
            return

        self.scrollShop()
        delay()

        screenshotBottom = takeScreenshot(self.windowId)
        self.searchBuyItems(screenshotBottom, startYRatio=BOTTOM_ITEM_SEARCH_START_Y_RATIO)

        delay()
        if not self.stopRequested.is_set():
            self.refreshShop()

    def start(self, skystones) -> None:
        self.loopActive = True
        cycles: int = skystones // SKYSTONES_PER_REFRESH

        while not self.stopRequested.is_set() and self.refreshCount < cycles:
            self.performRefreshCycle()

            if self.refreshCount < cycles:
                self.stopRequested.wait(1.5 + random.randint(0, 100) / 1000)
        self.loopActive = False
        self.notifyCompletion()


if __name__ == "__main__":
    windowId = 18874377
    refresher = E7X11ShopRefresh(windowId)
    refresher.start(9492)

