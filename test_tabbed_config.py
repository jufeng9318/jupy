"""
测试选项卡式全局配置界面
"""
import sys
from vnpy.trader.ui import create_qapp
from vnpy.trader.ui.widget import GlobalDialog

def main():
    """测试全局配置对话框的选项卡布局"""
    print("创建 Qt 应用...")
    qapp = create_qapp()
    
    print("创建全局配置对话框...")
    dialog = GlobalDialog()
    
    print("\n✅ 全局配置对话框已创建（选项卡模式）")
    print("\n包含以下选项卡:")
    print("  1. 字体设置 - font.family, font.size")
    print("  2. 日志设置 - log.active, log.level, log.console, log.file")
    print("  3. 邮件设置 - email.server, email.port, email.username, ...")
    print("  4. 数据服务 - datafeed.name (带测试连接按钮), datafeed.username, datafeed.password")
    print("  5. 数据库   - database.name (带测试连接按钮), database.database, ...")
    print("\n你可以运行以下命令启动完整的 VeighNa Trader 来查看效果:")
    print("  python examples/veighna_trader/run.py")
    print("\n然后在菜单栏点击 '配置' 即可看到新的选项卡式配置界面")
    
    # 显示对话框（可选）
    # dialog.show()
    # sys.exit(qapp.exec())

if __name__ == "__main__":
    main()
