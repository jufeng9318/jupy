"""
Strategy manager user interface.

Provides strategy registration, in place source editing, parameter editing,
backtest configuration and backtest run history browsing.
"""

import ast
import subprocess
import sys
from pathlib import Path
from typing import Any

from vnpy.trader.ui import QtCore, QtGui, QtWidgets
from vnpy.trader.ui.widget import BaseCell
from vnpy.trader.engine import MainEngine
from vnpy.event import EventEngine
from vnpy.trader.constant import Interval
from vnpy.trader.locale import _

from ..engine import StrategyManagerEngine, StrategyError
from .worker import BacktestWorker


PARAM_COLUMNS: list[str] = ["参数名", "类型", "默认值", "当前值"]

RUN_COLUMNS: list[str] = [
    "run_id", "策略", "状态", "开始时间", "总收益率", "年化收益", "最大回撤", "夏普比率", "成交笔数"
]


class StrategyManagerWidget(QtWidgets.QWidget):
    """
    Main widget of the strategy manager.
    """

    def __init__(self, main_engine: MainEngine, event_engine: EventEngine) -> None:
        """
        Constructor.
        """
        super().__init__()

        self.main_engine = main_engine
        self.event_engine = event_engine

        self.engine: StrategyManagerEngine = main_engine.get_engine("strategy_manager")  # type: ignore

        self.current_strategy: str = ""
        self.worker: BacktestWorker | None = None

        self.init_ui()
        self.refresh_strategy_list()
        self.refresh_run_list()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def init_ui(self) -> None:
        """
        Initialize the user interface.
        """
        self.setWindowTitle(_("策略管理"))
        self.resize(1400, 900)

        splitter: QtWidgets.QSplitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)

        splitter.addWidget(self.init_strategy_panel())
        splitter.addWidget(self.init_detail_panel())
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)

        hbox: QtWidgets.QHBoxLayout = QtWidgets.QHBoxLayout()
        hbox.addWidget(splitter)

        self.setLayout(hbox)

    def init_strategy_panel(self) -> QtWidgets.QWidget:
        """
        Build the left hand strategy list panel.
        """
        panel: QtWidgets.QWidget = QtWidgets.QWidget()

        self.strategy_table: QtWidgets.QTableWidget = QtWidgets.QTableWidget()
        self.strategy_table.setColumnCount(2)
        self.strategy_table.setHorizontalHeaderLabels([_("策略名称"), _("策略类")])
        self.strategy_table.verticalHeader().setVisible(False)
        self.strategy_table.setEditTriggers(QtWidgets.QTableWidget.EditTrigger.NoEditTriggers)
        self.strategy_table.setAlternatingRowColors(True)
        self.strategy_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.strategy_table.itemSelectionChanged.connect(self.on_strategy_selected)

        button_new: QtWidgets.QPushButton = QtWidgets.QPushButton(_("新建策略"))
        button_new.clicked.connect(self.on_new_strategy)

        button_import: QtWidgets.QPushButton = QtWidgets.QPushButton(_("导入策略"))
        button_import.clicked.connect(self.on_import_strategy)

        button_delete: QtWidgets.QPushButton = QtWidgets.QPushButton(_("删除策略"))
        button_delete.clicked.connect(self.on_delete_strategy)

        button_refresh: QtWidgets.QPushButton = QtWidgets.QPushButton(_("刷新"))
        button_refresh.clicked.connect(self.refresh_strategy_list)

        hbox: QtWidgets.QHBoxLayout = QtWidgets.QHBoxLayout()
        hbox.addWidget(button_new)
        hbox.addWidget(button_import)
        hbox.addWidget(button_delete)
        hbox.addWidget(button_refresh)

        vbox: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout()
        vbox.addWidget(self.strategy_table)
        vbox.addLayout(hbox)

        panel.setLayout(vbox)
        panel.setMinimumWidth(280)

        return panel

    def init_detail_panel(self) -> QtWidgets.QWidget:
        """
        Build the right hand detail panel with tabs.
        """
        self.tabs: QtWidgets.QTabWidget = QtWidgets.QTabWidget()

        self.tabs.addTab(self.init_editor_tab(), _("源码编辑"))
        self.tabs.addTab(self.init_param_tab(), _("参数设置"))
        self.tabs.addTab(self.init_backtest_tab(), _("回测配置"))
        self.tabs.addTab(self.init_run_tab(), _("回测记录"))

        return self.tabs

    def init_editor_tab(self) -> QtWidgets.QWidget:
        """
        Build the source editor tab.
        """
        self.editor: QtWidgets.QPlainTextEdit = QtWidgets.QPlainTextEdit()
        self.editor.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)

        font: QtGui.QFont = QtGui.QFont("Consolas")
        font.setStyleHint(QtGui.QFont.StyleHint.TypeWriter)
        self.editor.setFont(font)

        self.editor_status: QtWidgets.QLabel = QtWidgets.QLabel()
        self.editor_status.setStyleSheet("color: #888888;")

        button_save: QtWidgets.QPushButton = QtWidgets.QPushButton(_("保存"))
        button_save.clicked.connect(self.on_save_source)

        button_save_reload: QtWidgets.QPushButton = QtWidgets.QPushButton(_("保存并重载"))
        button_save_reload.clicked.connect(self.on_save_and_reload)

        button_check: QtWidgets.QPushButton = QtWidgets.QPushButton(_("语法检查"))
        button_check.clicked.connect(self.on_check_syntax)

        button_reload: QtWidgets.QPushButton = QtWidgets.QPushButton(_("策略重载"))
        button_reload.clicked.connect(self.on_reload_strategy)

        hbox: QtWidgets.QHBoxLayout = QtWidgets.QHBoxLayout()
        hbox.addWidget(button_check)
        hbox.addWidget(button_save)
        hbox.addWidget(button_save_reload)
        hbox.addWidget(button_reload)
        hbox.addStretch()
        hbox.addWidget(self.editor_status)

        vbox: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout()
        vbox.addWidget(self.editor)
        vbox.addLayout(hbox)

        widget: QtWidgets.QWidget = QtWidgets.QWidget()
        widget.setLayout(vbox)

        return widget

    def init_param_tab(self) -> QtWidgets.QWidget:
        """
        Build the parameter editing tab.
        """
        self.param_table: QtWidgets.QTableWidget = QtWidgets.QTableWidget()
        self.param_table.setColumnCount(len(PARAM_COLUMNS))
        self.param_table.setHorizontalHeaderLabels(PARAM_COLUMNS)
        self.param_table.verticalHeader().setVisible(False)
        self.param_table.setAlternatingRowColors(True)

        button_refresh: QtWidgets.QPushButton = QtWidgets.QPushButton(_("刷新参数"))
        button_refresh.clicked.connect(self.on_refresh_params)

        button_apply: QtWidgets.QPushButton = QtWidgets.QPushButton(_("应用为默认值"))
        button_apply.clicked.connect(self.on_apply_params)

        hbox: QtWidgets.QHBoxLayout = QtWidgets.QHBoxLayout()
        hbox.addWidget(button_refresh)
        hbox.addWidget(button_apply)
        hbox.addStretch()

        vbox: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout()
        vbox.addWidget(self.param_table)
        vbox.addLayout(hbox)

        widget: QtWidgets.QWidget = QtWidgets.QWidget()
        widget.setLayout(vbox)

        return widget

    def init_backtest_tab(self) -> QtWidgets.QWidget:
        """
        Build the backtest configuration tab.
        """
        form: QtWidgets.QFormLayout = QtWidgets.QFormLayout()

        self.lab_path_edit: QtWidgets.QLineEdit = QtWidgets.QLineEdit()
        self.lab_path_edit.setPlaceholderText(_("AlphaLab 数据目录路径"))

        self.symbols_edit: QtWidgets.QLineEdit = QtWidgets.QLineEdit()
        self.symbols_edit.setPlaceholderText(_("多个合约用空格分隔，如 600000.SSE 600001.SSE"))

        self.interval_combo: QtWidgets.QComboBox = QtWidgets.QComboBox()
        for interval in [Interval.DAILY, Interval.MINUTE]:
            self.interval_combo.addItem(interval.value, interval)

        self.signal_edit: QtWidgets.QLineEdit = QtWidgets.QLineEdit()
        self.signal_edit.setPlaceholderText(_("信号文件名，可留空"))

        self.start_date: QtWidgets.QDateEdit = QtWidgets.QDateEdit()
        self.start_date.setCalendarPopup(True)
        self.start_date.setDate(QtCore.QDate.currentDate().addYears(-3))

        self.end_date: QtWidgets.QDateEdit = QtWidgets.QDateEdit()
        self.end_date.setCalendarPopup(True)
        self.end_date.setDate(QtCore.QDate.currentDate())

        self.capital_edit: QtWidgets.QLineEdit = QtWidgets.QLineEdit("1000000")
        self.annual_days_edit: QtWidgets.QLineEdit = QtWidgets.QLineEdit("240")
        self.benchmark_edit: QtWidgets.QLineEdit = QtWidgets.QLineEdit()

        form.addRow(_("数据目录"), self.lab_path_edit)
        form.addRow(_("合约列表"), self.symbols_edit)
        form.addRow(_("K线周期"), self.interval_combo)
        form.addRow(_("信号文件"), self.signal_edit)
        form.addRow(_("开始日期"), self.start_date)
        form.addRow(_("结束日期"), self.end_date)
        form.addRow(_("初始资金"), self.capital_edit)
        form.addRow(_("年化天数"), self.annual_days_edit)
        form.addRow(_("基准合约"), self.benchmark_edit)

        self.progress_bar: QtWidgets.QProgressBar = QtWidgets.QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        self.progress_label: QtWidgets.QLabel = QtWidgets.QLabel("")
        self.progress_label.setStyleSheet("color: #888888;")

        self.button_run: QtWidgets.QPushButton = QtWidgets.QPushButton(_("开始回测"))
        self.button_run.clicked.connect(self.on_run_backtest)

        self.button_stop: QtWidgets.QPushButton = QtWidgets.QPushButton(_("取消"))
        self.button_stop.setEnabled(False)
        self.button_stop.clicked.connect(self.on_stop_backtest)

        hbox: QtWidgets.QHBoxLayout = QtWidgets.QHBoxLayout()
        hbox.addWidget(self.button_run)
        hbox.addWidget(self.button_stop)
        hbox.addStretch()
        hbox.addWidget(self.progress_label)

        vbox: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout()
        vbox.addLayout(form)
        vbox.addWidget(self.progress_bar)
        vbox.addLayout(hbox)
        vbox.addStretch()

        widget: QtWidgets.QWidget = QtWidgets.QWidget()
        widget.setLayout(vbox)

        return widget

    def init_run_tab(self) -> QtWidgets.QWidget:
        """
        Build the backtest run history tab.
        """
        self.run_table: QtWidgets.QTableWidget = QtWidgets.QTableWidget()
        self.run_table.setColumnCount(len(RUN_COLUMNS))
        self.run_table.setHorizontalHeaderLabels([_(c) for c in RUN_COLUMNS])
        self.run_table.verticalHeader().setVisible(False)
        self.run_table.setEditTriggers(QtWidgets.QTableWidget.EditTrigger.NoEditTriggers)
        self.run_table.setAlternatingRowColors(True)
        self.run_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)

        self.run_detail: QtWidgets.QPlainTextEdit = QtWidgets.QPlainTextEdit()
        self.run_detail.setReadOnly(True)

        button_refresh: QtWidgets.QPushButton = QtWidgets.QPushButton(_("刷新"))
        button_refresh.clicked.connect(self.refresh_run_list)

        button_detail: QtWidgets.QPushButton = QtWidgets.QPushButton(_("查看详情"))
        button_detail.clicked.connect(self.on_show_run_detail)

        button_delete: QtWidgets.QPushButton = QtWidgets.QPushButton(_("删除记录"))
        button_delete.clicked.connect(self.on_delete_run)

        button_open: QtWidgets.QPushButton = QtWidgets.QPushButton(_("打开目录"))
        button_open.clicked.connect(self.on_open_run_dir)

        hbox: QtWidgets.QHBoxLayout = QtWidgets.QHBoxLayout()
        hbox.addWidget(button_refresh)
        hbox.addWidget(button_detail)
        hbox.addWidget(button_delete)
        hbox.addWidget(button_open)
        hbox.addStretch()

        splitter: QtWidgets.QSplitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        splitter.addWidget(self.run_table)
        splitter.addWidget(self.run_detail)

        vbox: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout()
        vbox.addLayout(hbox)
        vbox.addWidget(splitter)

        widget: QtWidgets.QWidget = QtWidgets.QWidget()
        widget.setLayout(vbox)

        return widget

    # ------------------------------------------------------------------
    # Strategy list
    # ------------------------------------------------------------------

    def refresh_strategy_list(self) -> None:
        """
        Reload the strategy list from the registry.
        """
        self.engine.load_setting()

        names: list[str] = self.engine.get_strategy_names()

        self.strategy_table.setRowCount(len(names))

        for row, name in enumerate(names):
            entry: dict = self.engine.get_strategy(name) or {}

            name_item: QtWidgets.QTableWidgetItem = BaseCell(name, name)
            class_item: QtWidgets.QTableWidgetItem = BaseCell(entry.get("class_name", ""), name)

            self.strategy_table.setItem(row, 0, name_item)
            self.strategy_table.setItem(row, 1, class_item)

        if names and not self.current_strategy:
            self.strategy_table.selectRow(0)

    def on_strategy_selected(self) -> None:
        """
        Load the selected strategy into the editor.
        """
        indexes: list[QtCore.QModelIndex] = self.strategy_table.selectionModel().selectedRows()

        if not indexes:
            return

        name_item: QtWidgets.QTableWidgetItem | None = self.strategy_table.item(indexes[0].row(), 0)

        if not name_item:
            return

        name: str = str(name_item.data(QtCore.Qt.ItemDataRole.UserRole))

        if name == self.current_strategy:
            return

        self.current_strategy = name

        try:
            self.editor.setPlainText(self.engine.read_source(name))
            self.editor_status.setText(_("已加载策略 {name}").format(name=name))
        except StrategyError as e:
            self.editor.setPlainText("")
            self.editor_status.setText(str(e))

        self.on_refresh_params()

    def on_new_strategy(self) -> None:
        """
        Create a new strategy from a template.
        """
        dialog: QtWidgets.QInputDialog = QtWidgets.QInputDialog(self)
        dialog.setWindowTitle(_("新建策略"))
        dialog.setLabelText(_("请输入策略名称"))
        dialog.setTextValue("")

        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return

        name: str = dialog.textValue().strip()

        if not name:
            return

        if name in self.engine.get_strategy_names():
            QtWidgets.QMessageBox.warning(self, _("新建策略"), _("策略{name}已存在").format(name=name))
            return

        source: str = self.template_source(name)

        try:
            path: Path = self.engine.create_strategy_file(name, source)
        except StrategyError as e:
            QtWidgets.QMessageBox.critical(self, _("新建策略"), str(e))
            return

        self.engine.register_strategy(
            name=name,
            module_name=name,
            class_name="".join(part.capitalize() for part in name.split("_")) + "Strategy",
            file_path=str(path)
        )

        self.current_strategy = ""
        self.refresh_strategy_list()

        QtWidgets.QMessageBox.information(
            self,
            _("新建策略"),
            _("策略{name}创建成功").format(name=name),
            QtWidgets.QMessageBox.StandardButton.Ok
        )

    def template_source(self, name: str) -> str:
        """
        Return the source template of a new strategy.
        """
        class_name: str = "".join(part.capitalize() for part in name.split("_")) + "Strategy"

        return f'''"""
Strategy template.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class {class_name}(AlphaStrategy):
    """Template alpha strategy"""

    def on_init(self) -> None:
        """Strategy initialization callback"""
        self.write_log("策略初始化完成")

    def on_trade(self, trade: TradeData) -> None:
        """Trade execution callback"""
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Bar slice callback"""
        pass
'''

    def on_import_strategy(self) -> None:
        """
        Import an existing strategy file.
        """
        path, selected_filter = QtWidgets.QFileDialog.getOpenFileName(
            self,
            _("导入策略"),
            "",
            _("Python文件 (*.py)")
        )

        if not path:
            return

        file_path: Path = Path(path)
        name: str = file_path.stem

        if name in self.engine.get_strategy_names():
            QtWidgets.QMessageBox.warning(self, _("导入策略"), _("策略{name}已存在").format(name=name))
            return

        with open(file_path, encoding="UTF-8") as f:
            source: str = f.read()

        try:
            self.engine.check_syntax(source, file_path.name)
            target: Path = self.engine.strategy_dir.joinpath(file_path.name)
            with open(target, mode="w+", encoding="UTF-8") as f:
                f.write(source)
        except StrategyError as e:
            QtWidgets.QMessageBox.critical(self, _("导入策略"), str(e))
            return

        class_name: str = self.guess_class_name(source)

        if not class_name:
            QtWidgets.QMessageBox.warning(
                self,
                _("导入策略"),
                _("未能识别策略类名，请手动修改注册信息")
            )
            return

        self.engine.register_strategy(
            name=name,
            module_name=name,
            class_name=class_name,
            file_path=str(target)
        )

        self.current_strategy = ""
        self.refresh_strategy_list()

    def guess_class_name(self, source: str) -> str:
        """
        Guess the strategy class name from source code.
        """
        try:
            tree: Any = ast.parse(source)
        except SyntaxError:
            return ""

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for base in node.bases:
                    if isinstance(base, ast.Name) and base.id == "AlphaStrategy":
                        return node.name

        return ""

    def on_delete_strategy(self) -> None:
        """
        Remove the current strategy from the registry.
        """
        if not self.current_strategy:
            return

        reply: Any = QtWidgets.QMessageBox.question(
            self,
            _("删除策略"),
            _("确认删除策略{name}？").format(name=self.current_strategy),
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.No,
        )

        if reply != QtWidgets.QMessageBox.StandardButton.Yes:
            return

        try:
            self.engine.unregister_strategy(self.current_strategy)
        except StrategyError as e:
            QtWidgets.QMessageBox.critical(self, _("删除策略"), str(e))
            return

        self.current_strategy = ""
        self.editor.setPlainText("")
        self.refresh_strategy_list()

    # ------------------------------------------------------------------
    # Editor
    # ------------------------------------------------------------------

    def on_check_syntax(self) -> None:
        """
        Check the syntax of the editor content.
        """
        if not self.current_strategy:
            return

        try:
            self.engine.check_syntax(self.editor.toPlainText(), f"{self.current_strategy}.py")
        except StrategyError as e:
            self.editor_status.setText(str(e))
            QtWidgets.QMessageBox.warning(self, _("语法检查"), str(e))
            return

        self.editor_status.setText(_("语法检查通过"))
        QtWidgets.QMessageBox.information(
            self,
            _("语法检查"),
            _("语法检查通过"),
            QtWidgets.QMessageBox.StandardButton.Ok
        )

    def on_save_source(self) -> None:
        """
        Save the editor content to the strategy file.
        """
        if not self.current_strategy:
            return

        try:
            self.engine.write_source(self.current_strategy, self.editor.toPlainText())
        except StrategyError as e:
            self.editor_status.setText(str(e))
            QtWidgets.QMessageBox.critical(self, _("保存"), str(e))
            return

        self.editor_status.setText(_("已保存"))
        QtWidgets.QMessageBox.information(
            self,
            _("保存"),
            _("保存成功"),
            QtWidgets.QMessageBox.StandardButton.Ok
        )

    def on_save_and_reload(self) -> None:
        """
        Save the editor content and reload the strategy class.
        """
        if not self.current_strategy:
            return

        try:
            self.engine.write_source(self.current_strategy, self.editor.toPlainText())
            self.engine.reload_strategy(self.current_strategy)
        except StrategyError as e:
            self.editor_status.setText(str(e))
            QtWidgets.QMessageBox.critical(self, _("保存并重载"), str(e))
            return

        self.editor_status.setText(_("已保存并重载"))
        self.on_refresh_params()
        QtWidgets.QMessageBox.information(
            self,
            _("保存并重载"),
            _("保存并重载成功"),
            QtWidgets.QMessageBox.StandardButton.Ok
        )

    def on_reload_strategy(self) -> None:
        """
        Reload the strategy class from disk.
        """
        if not self.current_strategy:
            return

        try:
            self.engine.reload_strategy(self.current_strategy)
        except StrategyError as e:
            self.editor_status.setText(str(e))
            QtWidgets.QMessageBox.critical(self, _("策略重载"), str(e))
            return

        self.editor_status.setText(_("重载成功"))
        self.on_refresh_params()

    # ------------------------------------------------------------------
    # Parameters
    # ------------------------------------------------------------------

    def on_refresh_params(self) -> None:
        """
        Reload the parameter table of the current strategy.
        """
        self.param_table.setRowCount(0)

        if not self.current_strategy:
            return

        try:
            params: dict = self.engine.get_strategy_parameters(self.current_strategy)
        except StrategyError as e:
            self.editor_status.setText(str(e))
            return

        default_setting: dict = (self.engine.get_strategy(self.current_strategy) or {}).get("setting", {})

        self.param_table.setRowCount(len(params))

        for row, (key, info) in enumerate(params.items()):
            self.param_table.setItem(row, 0, BaseCell(key, key))
            self.param_table.setItem(row, 1, BaseCell(info["type"], key))

            default_value: Any = info["default"]
            self.param_table.setItem(row, 2, BaseCell(str(default_value), key))

            current_value: Any = default_setting.get(key, default_value)
            edit: QtWidgets.QTableWidgetItem = BaseCell(str(current_value), key)
            edit.setToolTip(_("双击编辑"))
            self.param_table.setItem(row, 3, edit)

        self.param_table.itemDoubleClicked.connect(self.on_param_double_clicked)

    def on_param_double_clicked(self, item: QtWidgets.QTableWidgetItem) -> None:
        """
        Open an inline editor for a parameter value.
        """
        if item.column() != 3:
            return

        key: str = str(item.data(QtCore.Qt.ItemDataRole.UserRole))

        dialog: QtWidgets.QInputDialog = QtWidgets.QInputDialog(self)
        dialog.setWindowTitle(_("编辑参数"))
        dialog.setLabelText(_("请输入 {key} 的值").format(key=key))
        dialog.setTextValue(item.text())

        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return

        item.setText(dialog.textValue())

    def on_apply_params(self) -> None:
        """
        Save the parameter table as the default setting of the strategy.
        """
        if not self.current_strategy:
            return

        try:
            params: dict = self.engine.get_strategy_parameters(self.current_strategy)
        except StrategyError as e:
            QtWidgets.QMessageBox.critical(self, _("应用为默认值"), str(e))
            return

        setting: dict = {}

        for row in range(self.param_table.rowCount()):
            key_item: QtWidgets.QTableWidgetItem | None = self.param_table.item(row, 0)

            if not key_item:
                continue

            key: str = str(key_item.data(QtCore.Qt.ItemDataRole.UserRole))
            value_item: QtWidgets.QTableWidgetItem | None = self.param_table.item(row, 3)

            if not value_item:
                continue

            setting[key] = self.convert_value(value_item.text(), params.get(key, {}).get("type", "str"))

        try:
            self.engine.update_strategy_setting(self.current_strategy, setting)
        except StrategyError as e:
            QtWidgets.QMessageBox.critical(self, _("应用为默认值"), str(e))
            return

        QtWidgets.QMessageBox.information(
            self,
            _("应用为默认值"),
            _("已保存为默认参数"),
            QtWidgets.QMessageBox.StandardButton.Ok
        )

    def convert_value(self, text: str, value_type: str) -> Any:
        """
        Convert a text value into the declared parameter type.
        """
        try:
            if value_type == "int":
                return int(text)
            if value_type == "float":
                return float(text)
            if value_type == "bool":
                return text.strip().lower() in {"true", "1", "yes", "是"}
        except ValueError as e:
            raise StrategyError(f"参数值{text}类型不正确") from e

        return text

    # ------------------------------------------------------------------
    # Backtest
    # ------------------------------------------------------------------

    def on_run_backtest(self) -> None:
        """
        Start a backtest in a background thread.
        """
        if not self.current_strategy:
            QtWidgets.QMessageBox.warning(self, _("开始回测"), _("请先选择策略"))
            return

        if self.worker and self.worker.isRunning():
            QtWidgets.QMessageBox.warning(self, _("开始回测"), _("已有回测任务正在运行"))
            return

        try:
            config: dict = self.collect_backtest_config()
        except StrategyError as e:
            QtWidgets.QMessageBox.critical(self, _("开始回测"), str(e))
            return

        self.progress_bar.setValue(0)
        self.progress_label.setText(_("正在启动..."))
        self.button_run.setEnabled(False)
        self.button_stop.setEnabled(True)

        def task(worker: BacktestWorker) -> dict:
            return self.engine.run_backtest(
                name=self.current_strategy,
                lab_path=config["lab_path"],
                vt_symbols=config["vt_symbols"],
                interval=config["interval"],
                start=config["start"],
                end=config["end"],
                signal_name=config["signal_name"],
                setting=config["setting"],
                capital=config["capital"],
                risk_free=config["risk_free"],
                annual_days=config["annual_days"],
                benchmark_symbol=config["benchmark_symbol"],
                on_progress=lambda percent, message: worker.signal_progress.emit(percent),
                should_stop=worker.is_stop_requested
            )

        self.worker = BacktestWorker(task)
        self.worker.signal_progress.connect(self.on_progress)
        self.worker.signal_finished.connect(self.on_backtest_finished)
        self.worker.signal_failed.connect(self.on_backtest_failed)
        self.worker.start()

    def collect_backtest_config(self) -> dict:
        """
        Collect the backtest configuration from the form.
        """
        lab_path: str = self.lab_path_edit.text().strip()

        if not lab_path:
            raise StrategyError(_("请填写数据目录路径"))

        if not Path(lab_path).exists():
            raise StrategyError(_("数据目录不存在：{path}").format(path=lab_path))

        symbols_text: str = self.symbols_edit.text().strip()
        vt_symbols: list[str] = [s for s in symbols_text.split() if s]

        if not vt_symbols:
            raise StrategyError(_("请填写合约列表"))

        setting: dict = {}
        params: dict = self.engine.get_strategy_parameters(self.current_strategy)

        for row in range(self.param_table.rowCount()):
            key_item: QtWidgets.QTableWidgetItem | None = self.param_table.item(row, 0)
            value_item: QtWidgets.QTableWidgetItem | None = self.param_table.item(row, 3)

            if not key_item or not value_item:
                continue

            key: str = str(key_item.data(QtCore.Qt.ItemDataRole.UserRole))
            setting[key] = self.convert_value(value_item.text(), params.get(key, {}).get("type", "str"))

        return {
            "lab_path": lab_path,
            "vt_symbols": vt_symbols,
            "interval": self.interval_combo.currentData(),
            "start": self.start_date.date().toPython(),
            "end": self.end_date.date().toPython(),
            "signal_name": self.signal_edit.text().strip(),
            "setting": setting,
            "capital": int(self.capital_edit.text() or 0),
            "risk_free": 0,
            "annual_days": int(self.annual_days_edit.text() or 240),
            "benchmark_symbol": self.benchmark_edit.text().strip(),
        }

    def on_progress(self, percent: int) -> None:
        """
        Update the progress bar.
        """
        self.progress_bar.setValue(percent)

    def on_backtest_finished(self, meta: dict) -> None:
        """
        Handle the completion of a backtest.
        """
        self.button_run.setEnabled(True)
        self.button_stop.setEnabled(False)
        self.progress_bar.setValue(100)
        self.progress_label.setText(_("回测完成"))

        self.refresh_run_list()
        self.tabs.setCurrentIndex(3)

        QtWidgets.QMessageBox.information(
            self,
            _("回测完成"),
            _("总收益率：{value}%").format(value=round(meta.get("total_return", 0), 4)),
            QtWidgets.QMessageBox.StandardButton.Ok
        )

    def on_backtest_failed(self, msg: str) -> None:
        """
        Handle the failure of a backtest.
        """
        self.button_run.setEnabled(True)
        self.button_stop.setEnabled(False)
        self.progress_label.setText(_("回测失败"))

        self.refresh_run_list()

        QtWidgets.QMessageBox.critical(self, _("回测失败"), msg)

    def on_stop_backtest(self) -> None:
        """
        Request the running backtest to stop.
        """
        if self.worker:
            self.worker.stop()
            self.progress_label.setText(_("正在取消..."))

    # ------------------------------------------------------------------
    # Run history
    # ------------------------------------------------------------------

    def refresh_run_list(self) -> None:
        """
        Reload the backtest run history.
        """
        runs: list[dict] = self.engine.recorder.load_index()

        self.run_table.setRowCount(len(runs))

        for row, run in enumerate(runs):
            values: list[str] = [
                str(run.get("run_id", "")),
                str(run.get("strategy_name", "")),
                str(run.get("status", "")),
                str(run.get("start_time", "")),
                self.format_number(run.get("total_return")),
                self.format_number(run.get("annual_return")),
                self.format_number(run.get("max_ddpercent")),
                self.format_number(run.get("sharpe_ratio")),
                str(run.get("total_trade_count", 0)),
            ]

            for column, value in enumerate(values):
                self.run_table.setItem(row, column, BaseCell(value, run.get("run_id")))

    def format_number(self, value: Any) -> str:
        """
        Format a numeric value for display.
        """
        if value is None:
            return ""

        try:
            return f"{float(value):.4f}"
        except (TypeError, ValueError):
            return str(value)

    def get_selected_run_id(self) -> str:
        """
        Return the run id of the selected row.
        """
        indexes: list[QtCore.QModelIndex] = self.run_table.selectionModel().selectedRows()

        if not indexes:
            return ""

        item: QtWidgets.QTableWidgetItem | None = self.run_table.item(indexes[0].row(), 0)

        if not item:
            return ""

        return str(item.data(QtCore.Qt.ItemDataRole.UserRole))

    def on_show_run_detail(self) -> None:
        """
        Show the detail of the selected run.
        """
        run_id: str = self.get_selected_run_id()

        if not run_id:
            return

        meta: dict | None = self.engine.recorder.load_run(run_id)
        stats: dict | None = self.engine.recorder.load_stats(run_id)

        lines: list[str] = [f"run_id: {run_id}", ""]

        if meta:
            lines.append("--- 回测配置 ---")
            for key in [
                "strategy_name", "strategy_class", "status",
                "start_time", "end_time", "lab_path", "signal_name",
                "vt_symbols", "interval", "start", "end",
                "capital", "annual_days", "setting"
            ]:
                if key in meta:
                    lines.append(f"{key}: {meta[key]}")

        if stats:
            lines.append("")
            lines.append("--- 统计指标 ---")
            for key, value in stats.items():
                lines.append(f"{key}: {value}")

        self.run_detail.setPlainText("\n".join(lines))

    def on_delete_run(self) -> None:
        """
        Delete the selected run.
        """
        run_id: str = self.get_selected_run_id()

        if not run_id:
            return

        reply: Any = QtWidgets.QMessageBox.question(
            self,
            _("删除记录"),
            _("确认删除回测记录 {run_id}？").format(run_id=run_id),
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.No,
        )

        if reply != QtWidgets.QMessageBox.StandardButton.Yes:
            return

        self.engine.recorder.delete_run(run_id)
        self.refresh_run_list()

    def on_open_run_dir(self) -> None:
        """
        Open the directory of the selected run.
        """
        run_id: str = self.get_selected_run_id()

        if not run_id:
            return

        run_dir: Path = self.engine.recorder.get_run_dir(run_id)

        if not run_dir.exists():
            QtWidgets.QMessageBox.warning(self, _("打开目录"), _("记录目录不存在"))
            return

        if sys.platform == "win32":
            subprocess.Popen(["explorer", str(run_dir)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(run_dir)])
        else:
            subprocess.Popen(["xdg-open", str(run_dir)])

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """
        Stop any running backtest before closing.
        """
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(3000)

        event.accept()
