function reply = claude_ask(prompt, options)
% CLAUDE_ASK  在 MATLAB 中调用 Claude（通过 Anthropic Python SDK）
%
%   reply = claude_ask(prompt)
%   reply = claude_ask(prompt, Name=Value)
%
% 输入参数：
%   prompt  (string, 必填) — 发给 Claude 的消息
%
% 可选 Name-Value 参数：
%   SystemPrompt  (string)         — 系统提示词，默认 ""
%   Model          (string)         — 模型名，默认 "claude-sonnet-4-6"
%   MaxTokens      (integer)        — 最大输出 token，默认 4096
%   Temperature    (double, 0..1)   — 温度，默认 0.7
%   Messages       (cell)           — 历史消息，格式 {role, content; ...}
%                                      用于多轮对话
%
% 输出：
%   reply (string) — Claude 的文本回复
%
% 示例：
%   % 简单问答
%   r = claude_ask("用三句话解释什么是傅里叶变换")
%
%   % 带系统提示词
%   r = claude_ask("分析这组数据", SystemPrompt="你是MATLAB专家，用中文回答")
%
%   % 多轮对话
%   msgs = {"user", "1+1等于几?", "assistant", "等于2", "user", "那乘以3呢?"};
%   r = claude_ask("那乘以3呢?", Messages=msgs(1:2,:));
%
% 前置条件：
%   1. pip install anthropic
%   2. echo "sk-ant-..." > ~/.anthropic_key   （仅需一次）
%   3. MATLAB Python 环境:
%      pyenv(Version="/Applications/MCP/matlab/.venv/bin/python3")  （仅需一次）

    arguments
        prompt     (1,1) string
        options.SystemPrompt  (1,1) string = ""
        options.Model         (1,1) string = "claude-sonnet-4-6"
        options.MaxTokens     (1,1) int32  = int32(4096)
        options.Temperature   (1,1) double {mustBeInRange(options.Temperature, 0, 1)} = 0.7
        options.Messages      (:,:) cell   = {}
    end

    % -----------------------------------------------------------------
    % 1. 加载 Python bridge（每次重载，确保读到最新代码和配置）
    % -----------------------------------------------------------------
    try
        bridge = py.importlib.import_module('_claude_bridge');
        % 强制重载 — 不依赖缓存，这样修改 _claude_bridge.py 后
        % 无需重启 MATLAB 就能生效
        bridge = py.importlib.reload(bridge);
    catch ME
        error("claude_ask:PythonSetup", ...
              "无法加载 _claude_bridge。\n" + ...
              "请确认:\n" + ...
              "  1. pip install anthropic\n" + ...
              "  2. echo sk-ant-... > ~/.anthropic_key\n" + ...
              "  3. MATLAB 当前目录是 /Applications/MCP/matlab/scripts\n" + ...
              "原始错误: %s", ME.message);
    end

    % -----------------------------------------------------------------
    % 2. 构建消息列表
    % -----------------------------------------------------------------
    if isempty(options.Messages)
        % 单条消息
        messages = py.list({py.dict(pyargs('role', 'user', 'content', prompt))});
    else
        % 历史消息 + 当前消息
        msg_list = py.list();
        for i = 1:size(options.Messages, 1)
            role = options.Messages{i, 1};
            content = options.Messages{i, 2};
            msg_list.append(py.dict(pyargs('role', role, 'content', content)));
        end
        msg_list.append(py.dict(pyargs('role', 'user', 'content', prompt)));
        messages = msg_list;
    end

    % -----------------------------------------------------------------
    % 3. 调用 bridge
    % -----------------------------------------------------------------
    try
        reply = string(bridge.send(messages, pyargs(...
            'model',       options.Model, ...
            'max_tokens',  options.MaxTokens, ...
            'temperature', options.Temperature, ...
            'system',      options.SystemPrompt ...
        )));
    catch ME
        py_err = ME.message;
        error("claude_ask:APIError", ...
              "Claude API 调用失败:\n%s", py_err);
    end
end


% =========================================================================
% 辅助函数：参数验证
% =========================================================================

function mustBeInRange(x, lo, hi)
    if x < lo || x > hi
        error("值必须在 [%g, %g] 范围内，当前值: %g", lo, hi, x);
    end
end
