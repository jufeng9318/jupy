"""
验证选项卡是否正确创建
"""
from vnpy.trader.ui import create_qapp
from vnpy.trader.ui.widget import GlobalDialog

qapp = create_qapp()
dialog = GlobalDialog()

# 获取所有子组件
children = dialog.findChildren(object)
print("对话框中的所有组件:")
for child in children:
    class_name = type(child).__name__
    if "Tab" in class_name or "Layout" in class_name:
        print(f"  ✓ {class_name}")
        
# 特别检查 QTabWidget
tab_widgets = dialog.findChildren(type(dialog).QTabWidget if hasattr(type(dialog), 'QTabWidget') else object)
for tw in tab_widgets:
    if hasattr(tw, 'count'):
        print(f"\n找到 QTabWidget:")
        print(f"  选项卡数量: {tw.count()}")
        for i in range(tw.count()):
            print(f"  - 选项卡 {i}: {tw.tabText(i)}")

print("\n✅ 如果看到上面的选项卡列表，说明功能已正确实现！")
print("请关闭这个测试窗口，然后在 VeighNa Trader 中点击'配置'按钮查看实际效果。")

dialog.show()
qapp.exec()
