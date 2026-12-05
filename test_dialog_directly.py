"""
直接测试 GlobalDialog 的选项卡功能
"""
import sys
from vnpy.trader.ui import create_qapp
from vnpy.trader.ui.widget import GlobalDialog

def main():
    """测试全局配置对话框"""
    print("创建 Qt 应用...")
    qapp = create_qapp()
    
    print("创建全局配置对话框...")
    dialog = GlobalDialog()
    
    # 检查是否有 tab_widget
    print("\n检查对话框的子组件:")
    for child in dialog.children():
        print(f"  - {type(child).__name__}")
        if hasattr(child, 'count'):
            print(f"    数量: {child.count()}")
            if hasattr(child, 'tabText'):
                for i in range(child.count()):
                    print(f"    选项卡 {i}: {child.tabText(i)}")
    
    print("\n显示对话框...")
    dialog.show()
    
    print("进入事件循环...")
    sys.exit(qapp.exec())

if __name__ == "__main__":
    main()
