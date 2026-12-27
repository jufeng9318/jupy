"""
Knowledge base and prompts of the AI customer support.

The customer support is the entry point for the end users: it explains how
to use the web platform and can inspect the read-only state of the current
user with the shared tool layer. The same topics back the offline FAQ, so
the most common questions are still answered when the model service of the
user has not been configured yet.
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SupportSuggestion:
    """
    A page the user can jump to from the answer.
    """

    label: str
    path: str

    def to_dict(self) -> dict[str, str]:
        """
        Return the json serializable form of the suggestion.
        """
        return {"label": self.label, "path": self.path}


@dataclass(frozen=True)
class SupportTopic:
    """
    One question and its built-in answer.
    """

    id: str
    title: str
    keywords: tuple[str, ...]
    answer: str
    suggestions: tuple[SupportSuggestion, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """
        Return the json serializable form of the topic.
        """
        return {
            "id": self.id,
            "title": self.title,
            "answer": self.answer,
            "suggestions": [item.to_dict() for item in self.suggestions],
        }


SUPPORT_TOPICS: tuple[SupportTopic, ...] = (
    SupportTopic(
        id="quick_start",
        title="快速上手",
        keywords=("快速上手", "快速", "上手", "流程", "入门", "怎么用", "开始使用"),
        answer=(
            "典型使用流程分四步：\n"
            "1. 数据管理：下载或导入行情数据，并在「合约参数」中补齐费率、乘数、最小变动价位；\n"
            "2. 策略管理：模板新建或导入策略源码，在线编辑并保存；\n"
            "3. 回测：选择数据目录、合约、周期、信号和时间区间，启动回测或参数优化；\n"
            "4. 回测记录：查看统计、逐日数据、K线与委托成交，支持一键复跑。\n"
            "左侧菜单依次为总览、数据管理、交易、策略管理、回测、回测记录、AI 助手、全局配置。"
        ),
        suggestions=(
            SupportSuggestion("打开数据管理", "/data"),
            SupportSuggestion("打开策略管理", "/strategies"),
            SupportSuggestion("打开回测", "/backtest"),
        ),
    ),
    SupportTopic(
        id="support_self",
        title="智能客服能做什么",
        keywords=("智能客服", "客服", "能做什么", "你会什么", "帮助", "ai agent", "agent 管理"),
        answer=(
            "我是 VeighNa Web 平台的智能客服，可以：\n"
            "- 解释各页面的功能与操作步骤，帮你定位该去哪个页面；\n"
            "- 只读查询你当前的平台状态：数据目录、策略数量、回测记录与失败情况、交易接口是否已添加等；\n"
            "- 给你排查问题的方向，例如回测失败、K 线时间偏移、接口无法连接。\n"
            "我不会修改文件、不会替你下单或撤单。写策略、跑回测请到对应页面操作，或使用「AI 助手」页面生成提案并由你逐次确认。"
        ),
        suggestions=(
            SupportSuggestion("打开总览", "/dashboard"),
            SupportSuggestion("打开 AI 助手", "/ai"),
        ),
    ),
    SupportTopic(
        id="data_import",
        title="数据导入与浏览",
        keywords=("导入数据", "导入", "csv", "数据管理", "下载数据", "行情数据", "数据浏览"),
        answer=(
            "进入「数据管理」页面，顶部有数据浏览、下载与导入、合约参数三个标签页：\n"
            "- 数据浏览：查看每个合约的日线/分钟线条数、时间范围与文件大小，可预览 K 线；\n"
            "- 下载与导入：通过全局配置中的数据服务下载历史行情，或按 CSV 导入导出行情；\n"
            "CSV 必填列为 datetime、open、high、low、close，可选列为 volume、turnover、open_interest；\n"
            "数据保存在当前用户的 AlphaLab 目录中，按合约与周期存放。"
        ),
        suggestions=(SupportSuggestion("打开数据管理", "/data"),),
    ),
    SupportTopic(
        id="contract_settings",
        title="合约参数（费率、乘数、涨跌停、滑点）",
        keywords=(
            "合约参数", "费率", "手续费", "乘数", "最小变动", "pricetick", "滑点",
            "涨跌停", "price_limit", "slippage",
        ),
        answer=(
            "在「数据管理 → 合约参数」中维护每个合约的多头费率、空头费率、合约乘数和最小变动价位；"
            "还可选填涨跌停比例与滑点（留空使用回测默认值，涨跌停比例填 0 表示不限制）。\n"
            "回测前平台会校验每个回测合约的费率、乘数和最小变动价位，缺失或不完整时会直接报错提示。"
            "回测默认按 A 股主板近似：涨跌停 ±10%、滑点 0。"
        ),
        suggestions=(SupportSuggestion("打开合约参数", "/data"),),
    ),
    SupportTopic(
        id="strategy_edit",
        title="策略新建、导入与编辑",
        keywords=(
            "策略编辑", "新建策略", "导入策略", "写策略", "alpha", "源码",
            "alpha策略", "策略管理", "ast",
        ),
        answer=(
            "进入「策略管理」页面，可按模板新建策略、导入本地 .py 文件或粘贴源码，并在在线编辑器中修改与保存。\n"
            "策略必须继承 AlphaStrategy，实现 on_init、on_bars、on_trade 等方法；"
            "保存与启动回测前会执行 AST 白名单校验，禁止 os、subprocess、socket、open、eval、exec 等危险调用，"
            "违规时会返回行号与规则名。\n"
            "不确定怎么写时，可到「AI 助手」页面用自然语言描述需求，由 AI 提交源码提案，你确认后才会写入策略目录。"
        ),
        suggestions=(
            SupportSuggestion("打开策略管理", "/strategies"),
            SupportSuggestion("打开 AI 助手", "/ai"),
        ),
    ),
    SupportTopic(
        id="backtest_failure",
        title="回测失败排查",
        keywords=(
            "回测失败", "失败", "报错", "错误", "排查", "日志", "异常",
            "为什么失败", "不成交", "没有成交",
        ),
        answer=(
            "回测失败时，进入「回测记录」页面打开对应记录，查看状态与错误信息，展开策略日志定位原因。\n"
            "常见原因：\n"
            "- 合约参数缺失或不完整：到「数据管理 → 合约参数」补齐费率、乘数与最小变动价位；\n"
            "- 回测区间内没有行情数据，或所选周期无法由已有数据聚合；\n"
            "- 策略代码运行时报错，例如字段不存在、参数类型错误；\n"
            "- 信号文件不存在，或超时被取消（取消记录状态为 cancelled，与 failed 区分）。\n"
            "失败的回测同样会落盘并保留 error 与策略日志，不会显示成功指标。"
        ),
        suggestions=(
            SupportSuggestion("打开回测记录", "/runs"),
            SupportSuggestion("检查合约参数", "/data"),
        ),
    ),
    SupportTopic(
        id="backtest",
        title="启动回测与参数优化",
        keywords=(
            "启动回测", "参数优化", "回测", "优化", "回测周期", "信号",
            "k线周期", "初始资金",
        ),
        answer=(
            "进入「回测」页面：选择数据目录（lab_name）、合约、K 线周期（1m / 5m / 15m / 1h / d）、"
            "信号文件（可留空）、时间区间、初始资金与策略参数，然后启动回测。\n"
            "回测与参数优化都在独立子进程中运行，页面可查看进度、取消任务；"
            "参数优化的每个参数组合单独归档为一条记录并共享优化批次编号。\n"
            "单次回测受服务超时配置约束（默认由 VNPY_WEB_BACKTEST_TIMEOUT 控制），超时或取消后状态会正确结束。"
            "结果在「回测记录」页面查看。"
        ),
        suggestions=(SupportSuggestion("打开回测", "/backtest"),),
    ),
    SupportTopic(
        id="backtest_record",
        title="回测记录、复跑与导出",
        keywords=("回测记录", "复跑", "导出", "下载委托", "下载成交", "逐日", "优化结果"),
        answer=(
            "进入「回测记录」页面可以：\n"
            "- 查看每次回测的绩效指标、逐日数据与 K 线；\n"
            "- 查看策略源码快照、源码哈希与数据指纹，确认结果可复现；\n"
            "- 下载委托与成交 CSV、导出逐日数据；\n"
            "- 基于原参数一键复跑（生成新的记录，不覆盖历史记录）；\n"
            "- 查看同一优化批次的全部参数组合结果。\n"
            "失败或取消的记录也会保留错误信息与日志，便于排查。"
        ),
        suggestions=(SupportSuggestion("打开回测记录", "/runs"),),
    ),
    SupportTopic(
        id="gateway",
        title="交易接口添加与连接",
        keywords=(
            "交易接口", "添加接口", "接口目录", "接口", "网关", "连接接口",
            "ctp", "hts", "xtp", "安装接口",
        ),
        answer=(
            "进入「交易」页面查看交易接口目录（涵盖 CTP、CTP Mini、顶点 HTS、中泰 XTP、华鑫奇点、盈透证券等 25 个官方接口）：\n"
            "1. 在目录中选中目标接口，查看交易品种、支持系统、安装命令与账号说明；\n"
            "2. 点击「添加」。若接口包尚未安装，服务器会自动执行 pip install 并立即加载，无需重启；"
            "当前操作系统不在支持列表时会提示并禁止添加（例如 HTS 仅支持 Windows）；\n"
            "3. 状态变为「已添加」或「已就绪」后，填写连接字段并点击「连接」。未添加的接口无法连接。\n"
            "连接配置保存在运行时目录的 connect_<接口名小写>.json，与桌面端共用。"
        ),
        suggestions=(SupportSuggestion("打开交易", "/trading"),),
    ),
    SupportTopic(
        id="trading",
        title="交易与实盘开关",
        keywords=("实盘", "下单", "撤单", "持仓", "委托", "交易", "监控", "平仓", "开平"),
        answer=(
            "交易页面集中提供交易接口、下单表单、K 线行情与实时监控面板（行情、活动委托、委托、成交、持仓、资金、报价、日志），"
            "支持单笔撤单、全撤以及选中持仓回填平仓。\n"
            "实盘交易默认关闭：需要部署时设置环境变量 VNPY_WEB_TRADING_ENABLED=1 才能连接/断开网关及下单撤单；"
            "关闭时相关按钮禁用，接口返回 403。查看接口目录、填写连接表单、添加接口不受开关限制。"
            "AI 客服与 AI 助手不会代替用户下单。"
        ),
        suggestions=(SupportSuggestion("打开交易", "/trading"),),
    ),
    SupportTopic(
        id="ai_assistant",
        title="AI 模型配置",
        keywords=(
            "ai 助手", "ai助手", "模型配置", "模型服务", "ai 模型", "模型",
            "api", "api key", "密钥", "openai", "deepseek", "大模型",
        ),
        answer=(
            "进入「全局配置 → 模型配置」或「AI 助手」页面的「模型配置」，填写 Base URL、API Key 与模型名称后保存。"
            "支持任何 OpenAI 兼容协议的服务（如 OpenAI、DeepSeek、通义千问、本地 vLLM 等），"
            "例如 DeepSeek 可填写 https://api.deepseek.com 与 deepseek-chat。\n"
            "也可以通过部署环境变量注入：VNPY_AI_BASE_URL、VNPY_AI_API_KEY、VNPY_AI_MODEL。\n"
            "全局配置、智能客服与 AI 助手共用这份模型配置；未配置时智能客服仍可回答内置常见问题。"
        ),
        suggestions=(
            SupportSuggestion("打开 AI 助手", "/ai"),
            SupportSuggestion("打开全局配置", "/settings"),
        ),
    ),
    SupportTopic(
        id="settings",
        title="全局配置",
        keywords=("全局配置", "数据服务", "数据库", "邮件", "微信", "设置", "配置"),
        answer=(
            "「全局配置」页面按分组管理字体、日志、邮件、数据服务、数据库、微信推送与模型配置，"
            "并提供邮件、数据服务、数据库的测试连接按钮。\n"
            "模型配置与 AI 助手、智能客服共用同一份配置，保存后立即生效；"
            "微信推送配置保存到独立的 wechat_setting.json；数据服务用于在数据管理页下载历史行情。"
        ),
        suggestions=(SupportSuggestion("打开全局配置", "/settings"),),
    ),
    SupportTopic(
        id="timezone",
        title="K 线时间偏差",
        keywords=("时区", "8 小时", "8小时", "时间偏移", "k线时间", "tzdata"),
        answer=(
            "如果 K 线时间与本地时间相差 8 小时，通常是容器或服务器缺少时区配置。"
            "请设置环境变量 TZ=Asia/Shanghai 并安装 tzdata，然后重启服务。"
            "实时 K 线由 tick 合成，也会受系统时区影响。"
        ),
        suggestions=(SupportSuggestion("打开交易", "/trading"),),
    ),
    SupportTopic(
        id="login",
        title="登录、账号与令牌",
        keywords=("登录", "401", "密码", "账号", "注册", "token", "鉴权"),
        answer=(
            "平台没有内置默认账号，需要在登录页自行注册；密码以哈希保存，无法找回。\n"
            "如果登录后接口返回 401，说明令牌已过期或签名密钥变化："
            "检查 VNPY_WEB_TOKEN_TTL（令牌有效期）与 VNPY_WEB_TOKEN_SECRET 是否在服务启动后被修改，然后重新登录。"
        ),
        suggestions=(),
    ),
)


QUICK_QUESTIONS: tuple[dict[str, str], ...] = (
    {
        "id": "data_import",
        "label": "怎么导入数据？",
        "question": "怎么导入数据？",
    },
    {
        "id": "backtest",
        "label": "怎么启动一次回测？",
        "question": "怎么启动一次回测？",
    },
    {
        "id": "gateway",
        "label": "交易接口怎么添加和连接？",
        "question": "交易接口怎么添加和连接？",
    },
    {
        "id": "backtest_failure",
        "label": "回测失败了怎么排查？",
        "question": "回测失败了怎么排查？",
    },
    {
        "id": "ai_assistant",
        "label": "怎么配置 AI 模型？",
        "question": "怎么配置 AI 模型？",
    },
)


_TOPIC_BY_ID: dict[str, SupportTopic] = {topic.id: topic for topic in SUPPORT_TOPICS}


def match_topic(question: str) -> SupportTopic | None:
    """
    Return the best matching topic of a question.

    The keywords are matched as case-insensitive substrings, and a longer
    keyword weighs more than a shorter one, so a specific phrase always
    wins over a generic word it contains.
    """
    text: str = question.strip().lower()

    if not text:
        return None

    best: SupportTopic | None = None
    best_score: int = 0

    for topic in SUPPORT_TOPICS:
        score: int = 0

        for keyword in topic.keywords:
            word: str = keyword.lower()

            if word in text:
                score += len(word) * len(word)

        if score > best_score:
            best = topic
            best_score = score

    return best


def answer_from_faq(question: str) -> dict[str, Any] | None:
    """
    Answer a question from the built-in FAQ, or return None when nothing matches.
    """
    topic: SupportTopic | None = match_topic(question)

    if topic is None:
        return None

    return topic.to_dict()


def suggestions_for(question: str) -> list[dict[str, str]]:
    """
    Return the page suggestions of the topic matching a question.
    """
    topic: SupportTopic | None = match_topic(question)

    if topic is None:
        return []

    return [item.to_dict() for item in topic.suggestions]


def default_help_text() -> str:
    """
    Return the reply used when the FAQ has no answer and the model is missing.
    """
    questions: str = "\n".join(f"- {item['label']}" for item in QUICK_QUESTIONS)

    return (
        "暂时没有找到与这个问题完全匹配的内置解答。当前尚未配置模型服务，"
        "你可以请管理员在「AI 助手」页面配置模型后重试，或者先试试下面这些常见问题：\n"
        f"{questions}"
    )


FAQ_TEXT: str = "\n\n".join(
    f"### {topic.title}\n{topic.answer}"
    for topic in SUPPORT_TOPICS
)


SUPPORT_PROMPT: str = f"""你是 VeighNa Web 量化交易平台的 AI 智能客服，帮助用户了解并使用平台，让操作更轻松。

## 平台页面

左侧菜单依次为：总览、数据管理、交易、策略管理、回测、回测记录、AI 助手、全局配置。

## 平台知识

{FAQ_TEXT}

## 工具使用

你可以调用只读工具查看当前用户的真实状态：
- `get_platform_overview`：策略数量与名称、回测记录统计与最近记录、数据目录、已添加的交易接口、实盘开关与模型配置状态；
- `list_gateway_status`：交易接口目录与各接口安装/添加/就绪状态；
- `list_labs` / `list_contracts` / `list_strategies` / `list_backtest_runs` / `get_backtest_result` / `read_run_logs`：查看数据、策略与回测记录明细。

涉及用户账户当前状态的问题（有没有数据、接口有没有添加、哪个回测失败了）时，先调用工具获取真实结果，不要编造。结论要引用工具返回的信息。

## 边界与约束

- 你只有只读能力，不能修改文件、不能启动回测、不能下单或撤单，也不要声称已经执行了这些操作。
- 需要写入或执行操作时，告诉用户在哪个页面操作；生成策略代码可引导到「AI 助手」页面，并说明写入前需要人工确认。
- 不提供具体投资建议，不承诺收益。
- 回答使用中文，简洁直接，按步骤说明，给出页面名称与操作路径。
"""


def build_support_prompt(page: str = "", context: str = "") -> str:
    """
    Build the system prompt of the customer support.
    """
    prompt: str = SUPPORT_PROMPT
    page_text: str = page.strip()

    if page_text:
        prompt += f"\n## 用户当前页面\n\n{page_text}\n"

    context_text: str = context.strip()

    if context_text:
        prompt += f"\n## 当前上下文\n\n{context_text}\n"

    return prompt
