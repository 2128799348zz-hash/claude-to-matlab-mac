# Claude-MATLAB 交互项目

本项目通过 MCP Server 连接 Claude Code 与 MATLAB R2025b。

## 如何使用

### 可用 MCP 工具

| 工具 | 功能 | 示例 |
|------|------|------|
| `matlab_eval` | 执行 MATLAB 代码 | `matlab_eval("x = 1:10; y = x.^2; disp(y)")` |
| `matlab_run` | 运行 .m 脚本 | `matlab_run("scripts/my_analysis.m")` |
| `matlab_workspace_list` | 列出所有变量 | `matlab_workspace_list()` |
| `matlab_workspace_get` | 获取变量值 | `matlab_workspace_get("y")` |
| `matlab_workspace_set` | 设置变量值 | `matlab_workspace_set("A", "magic(4)")` |

### 典型工作流

1. **探索性计算** — 用 `matlab_eval` 逐步执行计算，变量在调用间保持
2. **运行脚本** — 将 .m 文件放入 `scripts/` 目录，通过 `matlab_run` 运行
3. **数据传递** — 用 `matlab_workspace_set` 传入数据，`matlab_workspace_get` 取回结果
4. **生成图表** — 在 `matlab_eval` 中执行绘图后用 `saveas` 保存：
   ```matlab
   plot(x, y);
   xlabel('X'); ylabel('Y');
   saveas(gcf, 'output/plot.png');
   ```

### 工作区状态

- MATLAB 引擎在 MCP Server 生命周期内保持运行
- 变量在多次调用间持久存在，直到手动 `clear` 或 Server 重启
- 使用 `matlab_workspace_list` 查看当前所有变量

### 注意事项

- **大矩阵** — `matlab_eval` 和 `matlab_workspace_get` 对大矩阵自动截断（>100 元素只显示摘要）
- **脚本路径** — `matlab_run` 的文件名若不带路径，默认在 `scripts/` 目录查找
- **启动时间** — MCP Server 启动时需要 ~30s 初始化 MATLAB 引擎
- **单引擎** — 不支持并发 MATLAB 调用，请求会自动排队
