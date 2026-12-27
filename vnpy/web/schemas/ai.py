"""
Schemas of the AI assistant.
"""

from pydantic import BaseModel, Field


class AiConfigUpdate(BaseModel):
    """
    The update of the configuration of the model service.
    """

    base_url: str = ""
    api_key: str = ""
    model: str = ""
    timeout: int = 0
    max_steps: int = 0
    temperature: float | None = None
    token_budget: int = 0


class AiSessionCreate(BaseModel):
    """
    The request of creating an AI session.
    """

    title: str = ""
    allow_write: bool = Field(
        default=False,
        description="是否允许助手提交策略修改提案，提案仍需人工确认"
    )


class AiChatRequest(BaseModel):
    """
    The request of a single turn of the conversation.
    """

    message: str = Field(description="用户输入的消息")
    allow_write: bool = Field(
        default=False,
        description="是否允许助手提交策略修改提案，提案仍需人工确认"
    )
    context: str = Field(default="", description="附加上下文，例如当前策略或回测配置")


class AiProposalDecision(BaseModel):
    """
    The decision taken on a proposal.
    """

    reason: str = Field(default="", description="拒绝提案的原因")


class SupportChatRequest(BaseModel):
    """
    The request of one turn with the AI customer support.
    """

    message: str = Field(description="用户咨询的问题")
    session_id: str = Field(default="", description="客服会话编号，留空时自动创建")
    page: str = Field(default="", description="用户当前所在页面的路径")
    context: str = Field(default="", description="附加上下文，例如当前关注的数据或记录")
