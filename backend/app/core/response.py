from typing import Any


def ok(data: Any = None, message: str = "ok") -> dict[str, Any]:
    """统一成功返回结构：{code, message, data}。"""
    return {"code": 0, "message": message, "data": data}
