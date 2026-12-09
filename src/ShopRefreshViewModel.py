from datetime import datetime
from time import monotonic
from typing import Optional
from PyQt6.QtCore import QObject, Qt, pyqtSignal
from ShopRefreshService import ShopRefreshService
from CurrencyService import CurrencyService
from RefreshSessionHistory import appendSession

GOLD_COST_PER_COVENANT = 184000
GOLD_COST_PER_MYSTIC = 280000
GOLD_COST_PER_FRIENDSHIP = 18000
EXPECTED_COVENANT_YIELD_PER_SKYSTONE = 0.013207018
EXPECTED_MYSTIC_YIELD_PER_SKYSTONE = 0.003401292
EXPECTED_FRIENDSHIP_YIELD_PER_SKYSTONE = 0.087694452
SKYSTONES_PER_REFRESH = 3


def convertToGoldCost(skystoneAmount: int, friendshipLimit: Optional[int] = None) -> int:
    expectedFriendships = convertToExpectedFriendships(skystoneAmount)
    if friendshipLimit is not None:
        expectedFriendships = min(expectedFriendships, friendshipLimit)
    return (
        convertToExpectedCovenants(skystoneAmount) * GOLD_COST_PER_COVENANT
        + convertToExpectedMystics(skystoneAmount) * GOLD_COST_PER_MYSTIC
        + expectedFriendships * GOLD_COST_PER_FRIENDSHIP
    )


def convertToExpectedCovenants(skystoneAmount: int) -> int:
    return int(round(skystoneAmount * EXPECTED_COVENANT_YIELD_PER_SKYSTONE))


def convertToExpectedMystics(skystoneAmount: int) -> int:
    return int(round(skystoneAmount * EXPECTED_MYSTIC_YIELD_PER_SKYSTONE))


def convertToExpectedFriendships(skystonesAmount: int) -> int:
    return int(round(skystonesAmount * EXPECTED_FRIENDSHIP_YIELD_PER_SKYSTONE))


class ShopRefreshViewModel(QObject):
    statsUpdated = pyqtSignal()
    statusChanged = pyqtSignal(str, str)
    progressChanged = pyqtSignal(int)
    runningStateChanged = pyqtSignal(bool)
    historySaveFailed = pyqtSignal(str)
    workerStatsReceived = pyqtSignal(dict)
    workerFinished = pyqtSignal(str, object, float)

    def __init__(
        self,
        shopRefreshService: ShopRefreshService,
        currencyService: Optional[CurrencyService] = None,
    ):
        super().__init__()
        self.shopRefreshService = shopRefreshService
        self.workerStatsReceived.connect(self.onShopRefresh, Qt.ConnectionType.QueuedConnection)
        self.workerFinished.connect(self.onServiceCompletion, Qt.ConnectionType.QueuedConnection)
        self.shopRefreshService.attachObserver(self.workerStatsReceived.emit)
        self.shopRefreshService.setOnServiceCompletionCallback(self.reportWorkerCompletion)

        self.currencyService = currencyService

        self.skystonesInput: int = 0
        self.targetCycles: int = 0
        self.currentRefreshCount: int = 0
        self.isRunning: bool = False
        self.sessionStart: Optional[tuple[datetime, float]] = None
        self.sessionStop: Optional[tuple[datetime, float]] = None
        self.sessionFriendshipLimit = 0

        self.expectedGold: int = 0
        self.expectedCovenants: int = 0
        self.expectedMystics: int = 0
        self.expectedFriendships: int = 0
        self.friendshipLimitEnabled: bool = False
        self.customFriendshipLimit: Optional[int] = None

        self.skystonesSpent: int = 0
        self.goldSpent: int = 0
        self.covenantsPurchased: int = 0
        self.mysticsPurchased: int = 0
        self.friendshipsPurchased: int = 0

    def setSkystones(self, amount: int) -> None:
        self.skystonesInput = max(0, amount)
        self.targetCycles = self.skystonesInput // SKYSTONES_PER_REFRESH
        friendshipLimit = self.getFriendshipLimit()
        self.expectedGold = convertToGoldCost(self.skystonesInput, friendshipLimit or 0)
        self.expectedCovenants = convertToExpectedCovenants(self.skystonesInput)
        self.expectedMystics = convertToExpectedMystics(self.skystonesInput)
        self.expectedFriendships = convertToExpectedFriendships(self.skystonesInput)
        if friendshipLimit is not None:
            self.expectedFriendships = min(self.expectedFriendships, friendshipLimit)
        self.statsUpdated.emit()

    def getFriendshipLimit(self) -> Optional[int]:
        if not self.friendshipLimitEnabled:
            return None
        if self.customFriendshipLimit is not None:
            return self.customFriendshipLimit
        return convertToExpectedFriendships(self.skystonesInput)

    def setFriendshipLimitEnabled(self, enabled: bool) -> None:
        self.friendshipLimitEnabled = enabled
        self.customFriendshipLimit = None
        self.setSkystones(self.skystonesInput)

    def setFriendshipLimit(self, limit: int) -> None:
        self.customFriendshipLimit = limit
        self.setSkystones(self.skystonesInput)

    def addSkystones(self, amount: int) -> None:
        self.setSkystones(self.skystonesInput + amount)

    def clearSkystones(self) -> None:
        self.setSkystones(0)

    def getPlannedRefreshesText(self) -> str:
        if self.skystonesInput >= SKYSTONES_PER_REFRESH:
            cycles = self.skystonesInput // SKYSTONES_PER_REFRESH
            return f"{cycles:,} refreshes"
        return "0 refreshes"

    def isValidSkystoneAmount(self) -> bool:
        return self.skystonesInput >= SKYSTONES_PER_REFRESH

    def isSkyStoneAmountEmpty(self) -> bool:
        return self.skystonesInput == 0

    def extractSkystones(self) -> None:
        if not self.currencyService:
            return
        result = self.currencyService.extractCurrencies()
        if not result:
            return
        gold, skystones = result
        friendshipLimit = self.customFriendshipLimit if self.friendshipLimitEnabled else 0
        if convertToGoldCost(skystones, friendshipLimit) <= gold:
            maxSkystones = skystones
        else:
            otherGoldCostPerSkystone = (
                EXPECTED_COVENANT_YIELD_PER_SKYSTONE * GOLD_COST_PER_COVENANT
                + EXPECTED_MYSTIC_YIELD_PER_SKYSTONE * GOLD_COST_PER_MYSTIC
            )
            goldCostPerSkystone = otherGoldCostPerSkystone + (
                EXPECTED_FRIENDSHIP_YIELD_PER_SKYSTONE * GOLD_COST_PER_FRIENDSHIP
            )
            maxSkystones = int(gold / goldCostPerSkystone)
            if friendshipLimit is not None:
                remainingGold = gold - friendshipLimit * GOLD_COST_PER_FRIENDSHIP
                maxSkystones = min(
                    skystones,
                    max(maxSkystones, int(remainingGold / otherGoldCostPerSkystone)),
                )

            while convertToGoldCost(maxSkystones, friendshipLimit) > gold:
                maxSkystones -= SKYSTONES_PER_REFRESH
        self.setSkystones(maxSkystones)

    def startRefresh(self) -> None:
        if self.isRunning:
            return
        startedAt = datetime.now().astimezone()
        startedTick = monotonic()
        if self.isSkyStoneAmountEmpty():
            self.extractSkystones()

        if not self.isValidSkystoneAmount():
            return

        self.isRunning = True
        self.sessionStart = (startedAt, startedTick)
        self.sessionStop = None
        self.targetCycles = self.skystonesInput // SKYSTONES_PER_REFRESH
        self.currentRefreshCount = 0
        self.sessionFriendshipLimit = self.getFriendshipLimit() or 0

        self.skystonesSpent = 0
        self.goldSpent = 0
        self.covenantsPurchased = 0
        self.mysticsPurchased = 0
        self.friendshipsPurchased = 0

        self.statsUpdated.emit()
        self.progressChanged.emit(0)
        self.runningStateChanged.emit(True)
        self.statusChanged.emit(
            f"Running: Refresh 0 / {self.targetCycles:,} (0%)",
            "running",
        )

        try:
            self.shopRefreshService.start(self.skystonesInput, self.sessionFriendshipLimit)
        except RuntimeError:
            self.reportWorkerCompletion("failed")

    def stopRefresh(self) -> None:
        if not self.isRunning or self.sessionStop is not None:
            return
        self.sessionStop = (datetime.now().astimezone(), monotonic())
        self.shopRefreshService.stop()
        self.statusChanged.emit("Stopping refresh…", "stopping")

    def reportWorkerCompletion(self, status: str) -> None:
        self.workerFinished.emit(status, datetime.now().astimezone(), monotonic())

    def onServiceCompletion(
        self, status: str, endedAt: datetime, endedTick: float
    ) -> None:
        if self.sessionStart is None:
            return

        startedAt, startedTick = self.sessionStart
        if self.sessionStop is not None and self.sessionStop[1] <= endedTick:
            endedAt, endedTick = self.sessionStop
            status = "stopped"

        self.sessionStart = None
        self.sessionStop = None
        saveError = None
        try:
            appendSession({
                "started_at": startedAt.isoformat(timespec="milliseconds"),
                "ended_at": endedAt.isoformat(timespec="milliseconds"),
                "duration_seconds": round(endedTick - startedTick, 3),
                "status": status,
                "refreshes": self.currentRefreshCount,
                "skystones_spent": self.skystonesSpent,
                "gold_spent": self.goldSpent,
                "covenant_purchases": self.covenantsPurchased,
                "mystic_purchases": self.mysticsPurchased,
                "friendship_purchases": self.friendshipsPurchased,
                "expected_refreshes": self.skystonesSpent // SKYSTONES_PER_REFRESH,
                "expected_skystones": self.skystonesSpent,
                "expected_gold": convertToGoldCost(self.skystonesSpent, self.sessionFriendshipLimit),
                "expected_covenant_purchases": convertToExpectedCovenants(self.skystonesSpent),
                "expected_mystic_purchases": convertToExpectedMystics(self.skystonesSpent),
                "expected_friendship_purchases": min(
                    convertToExpectedFriendships(self.skystonesSpent),
                    self.sessionFriendshipLimit,
                ),
            })
        except OSError as error:
            saveError = str(error)

        self.isRunning = False
        self.runningStateChanged.emit(False)
        if status == "completed":
            self.progressChanged.emit(100)
        self.statusChanged.emit(
            f"{status.capitalize()} at {self.currentRefreshCount:,} / {self.targetCycles:,} refreshes",
            status,
        )
        if saveError is not None:
            self.historySaveFailed.emit(saveError)

    def onShopRefresh(self, data: dict) -> None:
        covenants = data.get("Covenant", 0)
        mystics = data.get("Mystic", 0)
        friendships = data.get("Friendship", 0)
        refreshCount = data.get("Refresh Count", 0)
        self.currentRefreshCount = refreshCount

        self.covenantsPurchased = covenants
        self.mysticsPurchased = mystics
        self.friendshipsPurchased = friendships
        self.goldSpent = (
            covenants * GOLD_COST_PER_COVENANT
            + mystics * GOLD_COST_PER_MYSTIC
            + friendships * GOLD_COST_PER_FRIENDSHIP
        )
        self.skystonesSpent = refreshCount * SKYSTONES_PER_REFRESH

        if self.targetCycles > 0:
            percent = min(100, int((refreshCount / self.targetCycles) * 100))
            self.progressChanged.emit(percent)
            self.statusChanged.emit(
                f"Running: Refresh {refreshCount:,} / {self.targetCycles:,} ({percent}%)",
                "running",
            )
        else:
            self.statusChanged.emit(f"Running: Refresh {refreshCount:,}", "running")

        self.statsUpdated.emit()
