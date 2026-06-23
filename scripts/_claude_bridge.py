"""
Python helper module for calling Claude from MATLAB.
Handles the **kwargs unpacking that MATLAB cannot express natively.
"""

import os
import anthropic

_client = None

# GUI 应用（如 MATLAB）不继承终端 export 的环境变量，
# 所以需要从本地文件读取 API Key
KEY_FILE = os.path.expanduser("~/.anthropic_key")


def _get_api_key():
    """读取 API Key：环境变量 → 本地文件"""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key
    if os.path.isfile(KEY_FILE):
        with open(KEY_FILE) as f:
            return f.read().strip()
    return None


def _get_base_url():
    """读取 API Base URL：环境变量 → 本地文件"""
    url = os.environ.get("ANTHROPIC_BASE_URL")
    if url:
        return url
    # 也尝试从 KEY_FILE 同目录的 .anthropic_base_url 读取
    base_file = os.path.expanduser("~/.anthropic_base_url")
    if os.path.isfile(base_file):
        with open(base_file) as f:
            return f.read().strip()
    return None


def _get_client():
    """Lazy-init the Anthropic client singleton."""
    global _client
    if _client is None:
        key = _get_api_key()
        if not key:
            raise RuntimeError(
                "找不到 ANTHROPIC_API_KEY。请执行以下任一操作：\n"
                "1. 终端 export ANTHROPIC_API_KEY=sk-ant-...\n"
                "2. 创建文件 echo 'sk-ant-...' > ~/.anthropic_key"
            )
        base_url = _get_base_url()
        if base_url:
            _client = anthropic.Anthropic(api_key=key, base_url=base_url)
        else:
            _client = anthropic.Anthropic(api_key=key)
    return _client


def send(messages, model="claude-sonnet-4-6", max_tokens=4096,
         temperature=0.7, system="", extra_body=None):
    """
    Send a request to Claude and return the text reply.

    Parameters are designed to be passed positionally from MATLAB via pyargs.
    """
    client = _get_client()

    kwargs = dict(
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
        messages=messages,
    )
    if system:
        kwargs["system"] = system
    if extra_body is None:
        extra_body = {"thinking": {"type": "disabled"}}
    kwargs["extra_body"] = extra_body

    response = client.messages.create(**kwargs)

    # Collect all TextBlock text
    parts = []
    for block in response.content:
        if hasattr(block, "text"):
            parts.append(block.text)
    return "".join(parts)
