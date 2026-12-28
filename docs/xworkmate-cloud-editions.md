# XWorkmate Cloud 域名与版本规划（共享租户版 / 独享版）

## 1. 域名体系
- **主入口（共享租户版）**：`https://xworkmate-cloud.svc.plus/`
- **历史兼容别名**：`https://xworkmate-remote-desktop.svc.plus/`（过渡期与主入口共用多 SAN 证书，保留 `ALLOWED_ORIGINS` 与 `XWORKMATE_SHARED_TENANT_DOMAINS` 兼容）
- **独享版规划域名**：`https://<tenant>.xworkmate-cloud.svc.plus/`（或 `https://xworkmate-cloud-<tenant>.svc.plus/`）

## 2. 共享租户版 vs 独享版对比

| 维度 | 共享租户版（Shared Multi-Tenant） | 独享版（Dedicated Single-Tenant） |
| --- | --- | --- |
| **入口域名** | `https://xworkmate-cloud.svc.plus/`（共用） | `https://<tenant>.xworkmate-cloud.svc.plus/`（单租户独立） |
| **TLS 证书** | 多 SAN Let's Encrypt 证书（`xworkmate-cloud.svc.plus` + 兼容旧域） | 独立单域证书，或 DNS-01 通配符证书（`*.xworkmate-cloud.svc.plus`） |
| **计算与运行时** | 共用 `xworkmate-web`（`cloud-web` 发行版），租户级逻辑/目录隔离 | 独立 VPS 或容器实例（独享 CPU/RAM、独立 `systemd` 或 K3s namespace） |
| **存储与备份** | 共享 JuiceFS → R2 桶，按 `/mnt/xworkmate/tenants/<tenant_id>/` 前缀隔离 | 独立 R2 桶 / 独立 PG Schema 或数据库 / 独立备份周期 |
| **LLM 网关 (`litellm-rs`)** | 统一 `/_internal/ai-gateway/*` + 租户虚拟 Key（RPM/TPM/预算配额） | 可选独立 `litellm-rs` 实例、BYOK 自带 API Key |
| **MCP 与插件** | `allowNonAdminStdio: false` + 平台白名单 `XWORKMATE_MCP_ALLOWLIST` | 可按租户策略开放自定义 MCP 与专属插件包 |
| **适用对象** | 个人、小团队、试用用户（默认） | 企业客户、数据合规隔离与高并发场景 |

## 3. 切换与回退
- 过渡期 Fluxgate 站点块同时监听 `xworkmate-cloud.svc.plus xworkmate-remote-desktop.svc.plus`；
- `xworkmate-web.service` 同时信任 `--trusted-host xworkmate-cloud.svc.plus --trusted-host xworkmate-remote-desktop.svc.plus`；
- 确认外部访问与 SSO 全量稳定后，可将 `xworkmate-remote-desktop.svc.plus` 改为 Fluxgate v0.2.3 原生 `redir https://xworkmate-cloud.svc.plus 301`。
