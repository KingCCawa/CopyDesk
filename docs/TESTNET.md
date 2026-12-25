# 币安合约测试网只读验收

这个脚本只对币安 USDⓈ-M 测试网执行 GET 请求。它不加载 CopyDesk 的配置、状态库或项目内的 `.env`，不会启动 GUI、创建委托或改变持仓。公开连通、账户可读、真实撮合是三项独立的验证。脚本只覆盖前两项。

## 先做一分钟检查

在项目根目录使用安装过项目依赖的 Python 运行以下命令。

```powershell
python -B testnet_watch.py --duration 60 --interval 10
```

默认直连，仅查询测试网服务器时间。若当前网络须通过环境代理，在本机正确设置 HTTPS_PROXY 后使用下列命令。

```powershell
python -B testnet_watch.py --env-proxy --duration 60 --interval 10
```

`--env-proxy` 只适用于公开模式。它按当前站点解析环境代理，尊重 NO_PROXY，找不到可用代理就退出。需要受信任的企业根证书时，可指定 REQUESTS_CA_BUNDLE 或 CURL_CA_BUNDLE。两种模式都验证 TLS，禁止跟随重定向，不读取 .netrc。连接和读取超时各为 8 秒。

## 运行 24 小时

```powershell
python -B testnet_watch.py
```

默认每 30 秒采样一次，持续 86,400 秒，计划采样 2,880 次。运行期间保留终端并保持电脑唤醒。网络错误会退避重试，限流会遵循 Retry-After。恢复后不会立即补发错过的请求。中途按 Ctrl+C 时，汇总记录会标记为中断。

如需单独检查测试网账户，先通过本机安全的凭据管理方式向当前进程提供 `COPYDESK_TESTNET_KEY` 和 `COPYDESK_TESTNET_SECRET`。只用独立测试网账户的只读密钥，不要把密钥放进代码、命令行参数、报告或聊天。账户模式只允许直连，不支持 `--env-proxy`，凭据缺失或被拒绝时不会自动切到公开模式或正式环境。

```powershell
python -B testnet_watch.py --account
```

## 读取报告

默认报告位于 `logs/testnet-*.jsonl`，也可用 `--report` 指定新文件。已有文件不会覆盖。第一行记录公开模式 `public_only` 或账户只读模式 `account_read`，后续记录采样结果，最后一行是 `summary`。缺少汇总表示验收未完成。报告没有请求地址参数、密钥、响应原文、余额或持仓详情。

| 记录 | 含义与排查 |
| --- | --- |
| `healthy=true` | 按计划完成全部采样，且没有任何失败。只有持续 86,400 秒的完整报告才能用于 24 小时验收 |
| `network`、`timeout`、`tls` | 检查网络出口、延迟、代理和证书链 |
| `clock_skew` | 服务器时间超出本机请求起止时间的前后 5 秒容差。检查本机时钟和中间缓存 |
| `clock_stalled` | 服务器时间没有超过上次成功返回的时间。检查是否收到陈旧缓存 |
| `rate_limit`、`http_4xx` | 检查采样频率、网络地域、环境及账户权限 |
| `recovered` | 失败后首次恢复正常。此前的失败仍计入汇总 |
| `missed`、`longest_failure_streak` | 错过的计划样本数、最长连续失败次数 |
| `worst_round_ms` | 最慢一轮的耗时。账户模式包含服务器时间和账户信息两次请求 |

退出码 0 表示本次指定时长内检查通过，1 表示出现失败或漏采，2 表示参数或报告文件错误，130 表示人为中断。模拟测试使用虚拟时钟，不计入真实联机时长。测试网连通性也无法证明交易所止损能成功创建、触发和成交。

接口依据见币安开发文档的[测试网地址](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/general-info)、[服务器时间](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data)和[账户信息 V3](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/account)。
