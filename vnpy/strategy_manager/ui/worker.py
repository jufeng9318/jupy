"""
Background worker for backtest execution.
"""

import traceback
from typing import Any

from vnpy.trader.ui import QtCore

from vnpy.alpha.logger import logger


class BacktestWorker(QtCore.QThread):
    """
    Run a backtest task in a background thread.

    Signals:
        signal_log: Emitted with each log message.
        signal_progress: Emitted with the progress percentage.
        signal_finished: Emitted with the run meta when the task succeeds.
        signal_failed: Emitted with the error message when the task fails.
    """

    signal_log: QtCore.Signal = QtCore.Signal(str)
    signal_progress: QtCore.Signal = QtCore.Signal(int)
    signal_finished: QtCore.Signal = QtCore.Signal(object)
    signal_failed: QtCore.Signal = QtCore.Signal(str)

    def __init__(self, task: Any) -> None:
        """
        Constructor.
        """
        super().__init__()

        self.task = task
        self._stop_requested: bool = False

    def stop(self) -> None:
        """
        Request the worker to terminate at the next checkpoint.
        """
        self._stop_requested = True

    def is_stop_requested(self) -> bool:
        """
        Return whether a stop has been requested.
        """
        return self._stop_requested

    def run(self) -> None:
        """
        Execute the backtest task.
        """
        try:
            meta: dict = self.task(self)
            self.signal_finished.emit(meta)
        except Exception:
            msg: str = traceback.format_exc()
            logger.error(msg)
            self.signal_failed.emit(msg)
