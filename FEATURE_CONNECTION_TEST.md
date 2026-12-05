# 全局配置界面改进

## 功能概述

VeighNa Trader 的全局配置对话框已升级为**选项卡式布局**，按照配置的逻辑分组进行组织，并保留了 **datafeed**（数据服务）和 **database**（数据库）的"测试连接"按钮功能。

## 主要改进

### 1. 选项卡式布局

将原来的单一长列表改为5个分类选项卡：

- **字体设置** - 界面字体相关配置
- **日志设置** - 日志输出相关配置
- **邮件设置** - 邮件通知相关配置
- **数据服务** - 外部数据源配置（带测试连接按钮）
- **数据库** - 数据存储配置（带测试连接按钮）

### 2. 优势

- ✅ **更清晰的组织结构**：按功能分组，一目了然
- ✅ **更易查找配置项**：不需要在长列表中滚动查找
- ✅ **更好的用户体验**：每个选项卡内容简洁明了
- ✅ **保持原有功能**：所有测试连接功能完整保留

## 修改内容

### 文件位置
- `vnpy/trader/ui/widget.py` - `GlobalDialog` 类

### 新增功能

#### 1. Datafeed 连接测试
- **触发位置**: `datafeed.name` 字段旁边
- **测试方法**: 
  1. 读取当前界面中的所有 datafeed 相关配置
  2. 临时更新全局 SETTINGS
  3. 重新初始化 datafeed 实例
  4. 调用 `datafeed.init()` 方法测试连接
  5. 显示测试结果（成功/失败/错误）
  6. 恢复原始配置

#### 2. Database 连接测试
- **触发位置**: `database.name` 字段旁边
- **测试方法**:
  1. 读取当前界面中的所有 database 相关配置
  2. 临时更新全局 SETTINGS
  3. 创建 database 实例
  4. 尝试访问数据库连接
  5. 显示测试结果（成功/失败/错误）
  6. 恢复原始配置

### 实现特点

1. **非侵入性测试**: 测试过程中使用临时配置，不会影响当前运行的系统配置
2. **自动清理**: 无论测试成功与否，都会恢复原始配置
3. **友好提示**: 通过消息框清晰显示测试结果
4. **异常处理**: 捕获并显示详细的错误信息

## 使用方法

### 启动 VeighNa Trader
```bash
python examples/veighna_trader/run.py
```

### 打开全局配置
1. 点击菜单栏的 **"配置"** 按钮
2. 或者使用快捷键（如果已设置）

### 测试 Datafeed 连接
1. 在配置对话框中找到 `datafeed.name` 字段
2. 输入数据服务名称（如: `tushare`, `rqdata` 等）
3. 填写相应的用户名和密码
4. 点击右侧的 **"测试连接"** 按钮
5. 查看弹出的测试结果

### 测试 Database 连接
1. 在配置对话框中找到 `database.name` 字段
2. 选择数据库类型（如: `sqlite`, `mysql`, `postgresql` 等）
3. 填写相应的数据库配置（host, port, user, password 等）
4. 点击右侧的 **"测试连接"** 按钮
5. 查看弹出的测试结果

## 支持的配置项

### Datafeed 相关
- `datafeed.name` - 数据服务名称
- `datafeed.username` - 用户名
- `datafeed.password` - 密码

### Database 相关
- `database.timezone` - 时区
- `database.name` - 数据库驱动名称
- `database.database` - 数据库名
- `database.host` - 主机地址
- `database.port` - 端口号
- `database.user` - 用户名
- `database.password` - 密码

## 注意事项

1. **测试连接不会保存配置**: 测试仅用于验证配置是否正确，需要点击"确定"按钮才会保存配置
2. **重启生效**: 配置修改后需要重启 VeighNa Trader 才能生效
3. **网络依赖**: Datafeed 测试需要网络连接
4. **数据库驱动**: 确保已安装相应的数据库驱动包（如 `vnpy-mysql`, `vnpy-postgresql` 等）

## 界面布局示意

### 选项卡结构

```
┌──────────────────────────────────────────────┐
│  全局配置                                     │
├──────────────────────────────────────────────┤
│ [字体设置] [日志设置] [邮件设置] [数据服务] [数据库] │
├──────────────────────────────────────────────┤
│                                              │
│  （当前选中的选项卡内容显示在这里）            │
│                                              │
│                                              │
│                                              │
│                                              │
│                                              │
│                                    [确定]    │
└──────────────────────────────────────────────┘
```

### 各选项卡内容

#### 1. 字体设置
- `font.family <str>` - 字体族（如：微软雅黑）
- `font.size <int>` - 字体大小（如：12）

#### 2. 日志设置
- `log.active <bool>` - 是否启用日志
- `log.level <int>` - 日志级别
- `log.console <bool>` - 是否输出到控制台
- `log.file <bool>` - 是否输出到文件

#### 3. 邮件设置
- `email.server <str>` - SMTP 服务器地址
- `email.port <int>` - SMTP 端口
- `email.username <str>` - 邮箱用户名
- `email.password <str>` - 邮箱密码
- `email.sender <str>` - 发件人地址
- `email.receiver <str>` - 收件人地址

#### 4. 数据服务 ⭐
- `datafeed.name <str>` **[测试连接]** - 数据服务名称
- `datafeed.username <str>` - 用户名
- `datafeed.password <str>` - 密码

#### 5. 数据库 ⭐
- `database.timezone <str>` - 时区
- `database.name <str>` **[测试连接]** - 数据库驱动名称
- `database.database <str>` - 数据库名
- `database.host <str>` - 主机地址
- `database.port <int>` - 端口号
- `database.user <str>` - 用户名
- `database.password <str>` - 密码

⭐ 标记的选项卡包含"测试连接"按钮

## 技术实现

### 关键改进

1. **分组逻辑**: 根据配置项的前缀（`font.`, `log.`, `email.`, `datafeed.`, `database.`）自动分组
2. **选项卡创建**: 为每个分组创建一个独立的选项卡页面
3. **滚动区域**: 每个选项卡内都包含可滚动区域，适应不同数量的配置项
4. **布局优化**: 使用 `QTabWidget` + `QScrollArea` + `QFormLayout` 的组合

### 代码结构

```python
def init_ui(self) -> None:
    # 1. 按前缀分组配置项
    groups = {
        "字体设置": {},
        "日志设置": {},
        "邮件设置": {},
        "数据服务": {},
        "数据库": {},
    }
    
    for field_name, field_value in settings.items():
        if field_name.startswith("font."):
            groups["字体设置"][field_name] = ...
        elif field_name.startswith("log."):
            groups["日志设置"][field_name] = ...
        # ... 其他分组
    
    # 2. 为每个分组创建选项卡
    tab_widget = QtWidgets.QTabWidget()
    for group_name, group_settings in groups.items():
        tab_page = create_tab_page(group_settings)
        tab_widget.addTab(tab_page, group_name)
    
    # 3. 添加确定按钮和主布局
    main_layout.addWidget(tab_widget)
    main_layout.addLayout(button_layout)
```

### 保留的功能

- ✅ `test_datafeed_connection()` - 数据服务连接测试
- ✅ `test_database_connection()` - 数据库连接测试
- ✅ `update_setting()` - 保存配置
- ✅ 所有原有的验证和错误处理逻辑

## 版本信息

- **修改日期**: 2026-11-13
- **修改文件**: `vnpy/trader/ui/widget.py`
- **影响范围**: GlobalDialog 类
- **向后兼容**: ✅ 完全兼容，不影响现有功能
- **新增特性**: 
  - ✨ 选项卡式布局
  - ✨ 配置项自动分组
  - ✨ Datafeed 连接测试按钮
  - ✨ Database 连接测试按钮
