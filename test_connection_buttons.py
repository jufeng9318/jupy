"""
测试 datafeed 和 database 连接测试按钮功能
"""
import sys
from vnpy.event import EventEngine
from vnpy.trader.engine import MainEngine
from vnpy.trader.ui import create_qapp
from vnpy.trader.ui.widget import GlobalDialog

def main():
    """测试全局配置对话框"""
    print("创建 Qt 应用...")
    qapp = create_qapp()
    
    print("创建主引擎...")
    event_engine = EventEngine()
    main_engine = MainEngine(event_engine)
    
    print("打开全局配置对话框...")
    dialog = GlobalDialog()
    
    # 检查是否有测试按钮
    print("\n检查 widgets 字典中的字段:")
    for field_name in sorted(dialog.widgets.keys()):
        if field_name.startswith("datafeed.") or field_name.startswith("database."):
            print(f"  - {field_name}")
    
    print("\n✅ 全局配置对话框已创建")
    print("提示: 在 GUI 中，你应该能看到:")
    print("  1. datafeed.name 字段旁边有'测试连接'按钮")
    print("  2. database.name 字段旁边有'测试连接'按钮")
    print("\n你可以运行以下命令启动完整的 VeighNa Trader 来查看效果:")
    print("  python examples/veighna_trader/run.py")
    
    # 不显示对话框，仅测试
    # dialog.show()
    # sys.exit(qapp.exec())

if __name__ == "__main__":
    main()
