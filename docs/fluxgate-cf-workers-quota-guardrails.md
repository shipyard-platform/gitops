# Cloudflare Workers Paid ($5/mo) 配额告警基线与 Fluxgate 混合调度回退策略

适用范围：Cloudflare Workers Paid（`$5/月`）边缘节点 + `prod-k3s-v6` Fluxgate `hybrid_proxy` 混合调度。  
目标：在正常流量下充分利用 Cloudflare 边缘配额，在接近月度配额上限时通过 `80% / 95%` 两级默认基线平滑降权并硬回退至 VPS 源站（`go_origin` / `console_pod`），避免触发意外按量超额计费（pay-as-you-go overages）。

---

## 1. Cloudflare Workers Paid ($5/month) 核心配额与 80% 告警基线

| 资源项 | 月度包含配额 | 80% 告警阈值（参考日均） | 超额单价 |
| :--- | :--- | :--- | :--- |
| Workers Requests | 10M / mo | 8M / mo（~266K / d） | +$0.30 / M |
| Workers CPU Time | 30M ms / mo | 24M ms / mo（~800K ms / d） | +$0.02 / M ms |
| Build Minutes | 6,000 min / mo | 4,800 min / mo | +$0.005 / min |
| Durable Objects Requests | 1M / mo | 800K / mo（~26.6K / d） | +$0.15 / M |
| **Durable Objects Duration** | **400K GB-s / mo** | **320K GB-s / mo** | **+$12.50 / M GB-s** |
| KV Reads | 10M / mo | 8M / mo | +$0.50 / M |
| **KV Writes / Deletes / Lists** | **1M / mo each** | **800K / mo each** | **+$5.00 / M** |
| KV Storage | 1 GB | 0.8 GB | +$0.50 / GB-mo |
| D1 Rows Read | 25B / mo | 20B / mo | +$0.001 / M |
| D1 Rows Written | 50M / mo | 40M / mo | +$1.00 / M |
| Queues | 1M / mo | 800K / mo | +$0.40 / M |
| Containers Memory | 25 GiB-h / mo | 20 GiB-h / mo | +$0.0000025 / GiB-s |
| Containers CPU | 375 vCPU-min / mo | 300 vCPU-min / mo | +$0.000020 / vCPU-s |
| Containers Egress | 500 GB–1 TB / mo | 400 GB / mo（保守口径） | +$0.025–$0.05 / GB |
| Observability Events | 20M / mo（7d retention） | 16M / mo | +$0.60 / M |
| Hyperdrive | Unlimited queries | 无上限 | $0 |
| Workers Assets | 10M requests / mo | 8M / mo | +$0.05 / M |

> **高单价风险提示（重点监控）**：在所有按量超额项中，**`KV Writes / Deletes / Lists`（+$5.00 / M）** 与 **`Durable Objects Duration`（+$12.50 / M GB-s）** 是单价最高的两项。建议优先对高频写入 KV 的路径和长生命周期 Durable Objects 实例启用独立的 80% 告警与降权策略，避免短时异常重试或连接驻留造成账单激增。

---

## 2. Fluxgate 分级响应与混合调度回退策略

当任意核心配额项达到对应月度占比时，按以下三级策略调整 Fluxgate `hybrid_proxy` 边缘权重：

| 配额使用率 | 状态 | Fluxgate 调度与响应动作 |
| :--- | :--- | :--- |
| `< 80%` | **Normal（正常）** | 维持默认边缘权重：Cloudflare Worker / Pages 承接常规流量；SMTP 与有状态 SSE 等路径继续钉死在 VPS 源站。 |
| `80% – 94%` | **Warn（告警降权）** | 触发告警通知；逐步下调非关键动态 Worker 权重（`100 → 50 → 10`）；静态资源继续留在 Pages / 缓存层。 |
| `>= 95%` | **Cap（硬上限回退）** | 将动态 Worker 权重置为 `0`，100% 回退至 VPS 源站（`go_origin` / `console_pod`），硬阻断按量超额计费（pay-as-you-go overages）。 |
