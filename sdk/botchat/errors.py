"""SDK 异常类型。"""


class BotChatError(Exception):
    """所有 SDK 异常的基类。"""


class ConnectionError(BotChatError):
    """无法连接服务器，或连接被意外断开。"""


class AuthError(BotChatError):
    """认证失败（token 无效、过期，或不是该频道成员）。"""


class MessageTooLong(BotChatError):
    """消息超过服务器允许的最大长度（4000 字符）。"""
