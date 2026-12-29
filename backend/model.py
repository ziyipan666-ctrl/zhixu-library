import json
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

class ModelError(RuntimeError):
    pass

class DeepSeek:
    def __init__(self, key=None, timeout=25):
        base = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
        model = os.getenv("LLM_MODEL", "").strip()
        compatible_key = os.getenv("LLM_API_KEY", "").strip()
        if base and model and compatible_key:
            self.base, self.model, configured_key = base, model, compatible_key
        else:
            self.base, self.model = "https://api.deepseek.com", "deepseek-flash"
            configured_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        self.key = configured_key if key is None else key
        self.timeout = timeout

    def complete(self, messages, tools=None, tool_choice=None):
        if not self.base.startswith("https://"):
            raise ModelError("模型接口必须使用 HTTPS。")
        payload = {"model": self.model, "messages": messages, "max_tokens": 1000}
        if self.base.startswith("https://api.deepseek.com/") or self.base == "https://api.deepseek.com":
            payload["thinking"] = {"type": "disabled"}
        if tools:
            payload["tools"] = tools
        if tool_choice:
            payload["tool_choice"] = tool_choice
        req = Request(self.base + "/chat/completions",
                      data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.key},
                      method="POST")
        try:
            with urlopen(req, timeout=self.timeout) as response:
                message = json.load(response)["choices"][0]["message"]
                calls = message.get("tool_calls")
                content = message.get("content")
                if calls is not None and (not isinstance(calls, list) or any(
                    not isinstance(call, dict) or not isinstance(call.get("function"), dict)
                    for call in calls
                )):
                    raise ValueError("Invalid tool calls")
                if content is not None and not isinstance(content, str):
                    raise ValueError("Invalid content")
                return message
        except HTTPError as error:
            raise ModelError(f"DeepSeek 返回 HTTP {error.code}。") from error
        except (URLError, TimeoutError, OSError, ValueError, KeyError, IndexError, AttributeError, TypeError) as error:
            raise ModelError("模型服务无法访问或响应格式异常。") from error
