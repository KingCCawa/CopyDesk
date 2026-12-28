# CopyDesk 源码架构

本文跟踪 main 分支。桌面程序在一个进程中运行，Qt 主线程拥有币安调度状态。公开数据源、执行器和调度器都可以在无 Qt 的测试里单独运行。

## 一轮币安同步

```mermaid
flowchart TD
  UI["gui.App / ui.session"] -->|configure, start, stop, fetch_once| RT["core.runtime.TradingRuntime"]
  RT -->|公开参数| Feed["core.lead.LeadFeed"]
  Feed -->|返回成交和统计| Worker["轮询或单次读取线程"]
  Worker -->|LeadBatch| Q["线程安全队列"]
  Q -->|主线程调用 accept| RT
  RT -->|派发一个执行任务| Run["core.dispatch.ExecutionRunner"]
  Run -->|读标记价后进入 monitor.lock| Exec["core.execution.ExecutionMixin"]
  Exec -->|仅公开监控| Public["公开快照"]
  Exec -->|账户模式| Engine["CopyEngine / Broker"]
  Run -->|Snapshot, SyncFailure, ExecutionDone| Q
  Risk["risk.monitor"] -->|AccountPositions| Q
  RT -->|已核对会话的结果| View["gui.App._present_runtime"]
```

- `gui.App` 创建队列，注入数据读取、执行回调、风控锁与退出信号。只有主线程更新控件。交易调度的入口是 `TradingRuntime.accept` 和显式的控制方法。
- `core/lead.py` 管理公开接口、余额缓存和延迟统计。公开读取只接收带单员 ID、模式和监控轮次。余额不可用时，公开监控可以继续展示成交，账户模式跳过本轮。
- `core/messages.py` 定义跨线程消息。外层对象冻结，内部成交列表和字典按所有权移交，发布后生产者不可再改。配置以只读浅拷贝绑定，不随消息入队。
- `core/dispatch.py` 在锁外取标记价。等待账户锁超过 5 秒就丢弃该批价格。在锁内检查会话、调用执行逻辑并按锁顺序发布快照。无论本轮是否成功，任务都会发出完成消息。

## 修改代码时要保留的行为

| 场景 | 处理方式 |
| --- | --- |
| 停止后立刻重启 | 启停都会推进 generation，每次启动有独立的唤醒事件。旧轮询不能借新轮次继续运行。 |
| 再次确认相同配置，或切换带单员 | 每次绑定都推进 revision。读取、进入执行、发布结果和消费结果时核对会话。切换成功在锁内立即更新绑定，不依赖写盘成功。 |
| 执行速度落后于轮询 | 一次只执行一批，等待区只保留最新的一份公开滚动历史。这个策略不能用于增量成交、回执、账户事件或风控消息。历史窗口以外的缺失数据无法通过合并修复。 |
| 旧任务重复完成 | 仅匹配当前任务编号的完成消息才能释放对应槽位。手动操作后的刷新请求可以等当前任务完成。 |
| 请求已经发到交易所 | 失效检查只能阻止后续处理，不能撤回已提交的请求。订单状态仍需通过回执和账户对账确认。 |

## 其他通道

模拟跟单的 `TrialPage` 与 `simulation/paper_sync.py` 独立更新本地账本。切到实盘或隐藏模拟窗口后可以继续运行。OKX 由 `ui/okx_page.py`、`core/okx.py` 和 `network/okx.py` 管理。官网演示只加载 `site/model.js` 中的虚构数据。

当前执行回调 `_run_engine` 仍绑定到 App，部分风控和账户状态也由 App 持有。下一步可把账户执行上下文提取为独立服务，先用相同的离线输入验证快照和订单意图一致，再替换装配方式。

## 验证

在安装项目依赖后，从仓库根目录运行以下命令。第一条只测调度和会话，其余分别检查桌面端、官网数据模型。

```sh
python -B -m unittest discover -s tests -p test_runtime.py
python -B offline_check.py --stress
node --test site/model.test.cjs
```

离线测试不验证真实交易所的成交或撤单。接入测试网前阅读[测试网验收](TESTNET.md)。

## 设计参考

- [vn.py 的 MainEngine](https://github.com/vnpy/vnpy/blob/master/vnpy/trader/engine.py) 把事件引擎和业务引擎分开。CopyDesk 让窗口负责装配，调度状态归运行时管理。
- [QuantConnect LEAN 的 Engine](https://github.com/QuantConnect/Lean/blob/master/Engine/Engine.cs) 通过处理器组织不同环境的依赖。CopyDesk 在调度器中注入数据源、执行器、时钟和线程启动函数，测试可控制完成顺序。
- [NautilusTrader 的执行流程](https://nautilustrader.io/docs/latest/concepts/execution/) 区分命令和事件。CopyDesk 用控制方法表达启动、停止和同步，用有类型的消息传递执行结果。
