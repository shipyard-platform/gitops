# FluxGate + Flagger Canary + Cloud Run（Mode A）临时金丝雀验证手册

> **核心交付闭环**：灰度发布时，金丝雀副本先在 `xworktech-canary` **Cloud Run（Mode A）临时验证**，降低对 `prod-k3s-v6` 单节点 VPS 的瞬时资源压力；验证完成（成功/失败/取消）或达到 **1 小时（60 分钟）无条件上限**后立即强制清理 **Cloud Run + Artifact Registry** 资源；验证通过后由 **`prod-k3s-v6` VPS selfhost Primary 始终承载最新可用版本的核心请求流量**。  
> **可选集成**：第 3 节的观测云（Guance）旁路能力完全**可选（默认关闭，不阻塞灰度）**。

适用集群：`prod-k3s-v6`（单节点 `2 vCPU / 3.8Gi RAM`，可用内存约 `701Mi`，Limit 超卖率 `126.6%`）  
配套模板：`services/prod-k3s-v6/web-saas-prod/guance-bypass-configmap.example.yaml`（可选，默认未挂载，不影响现网）  
相关基线：[Cloudflare Workers Paid ($5/mo) 配额告警与 Fluxgate 回退策略](./fluxgate-cf-workers-quota-guardrails.md)

---

## 1. FluxGate + Flagger Canary + Cloud Run Mode A 端到端流程

1. **不可变镜像分发**：由 `shipyard-kit/distribution`（`catalog/canary-images.yaml` / `mirror-canary-image.yml`）将 `ghcr.io/shipyard-kit/<svc>:sha-...` 同步至 `asia-northeast1-docker.pkg.dev/xworktech-canary/serverless/<svc>`（严禁 `:latest`；默认 tag 前缀 `canary-`）。
2. **Mode A 弹性预晋级实例**：调用 `shipyard-kit/.github/.github/workflows/reusable-canary-offload.yml` 部署 `canary-<svc>-<shortid>`（`minScale=0`, `maxScale=1`, `DB_MAX_OPEN_CONNS=2`, `DB_MAX_IDLE_CONNS=1`）。
   - `billing-service` 使用 `BILLING_INGEST_MODE=disabled`（已原生支持，自动关闭 exporter pull、snapshot push 与后台 FinOps/欠费暂停 syncer）。
3. **无副作用六大链路探测**：运行 `templates/flagger/six-chain-canary-checks.yaml`（仅 `200`/`400`/`401` 只读或 fail-closed 探针）。
4. **双资源强制清理（成功即清 + 1 小时无条件硬上限）**：
   - `reusable-canary-offload.yml` 默认 `cleanup_after_probe: true`、`cleanup_on_failure: true`、`cleanup_artifact_image: true`，无论探针成功、失败或取消，均在 `cleanup` job 中立即删除 **Cloud Run 临时服务** 与 **Artifact Registry 临时镜像** 并执行不存在性二次确认。
   - **1 小时（60 分钟）无条件硬上限**（三重兜底）：
     1. GCP Artifact Registry `serverless` 仓库已启用原生 `3600s` 自动删除策略（`delete-ephemeral-canary-after-1h`，`dryRun=false`，覆盖 `tagState: ANY`）。
     2. `shipyard-kit/.github/.github/workflows/canary-offload-reaper.yml` 每 `*/15` 分钟巡检 **Cloud Run + Artifact Registry**；只要创建时间/更新时间达到 **60m** 即**无条件强制删除**（即使 `ttl-expires-at` 被设为未来时间或缺失）。
     3. 服务级脚本 `shipyard-kit/billing-service/scripts/cloudrun-canary-ttl-reaper.py` 默认目标 `xworktech-canary`、默认硬上限 `60m`（无条件生效）。

### 1.1 `prod-k3s-v6` 源站 VPS 内存保护与主服务持续可用规则

- **先 Mode A、后晋级**：所有镜像必须先通过 `xworktech-canary` Cloud Run Mode A 探测，阻断坏版本进入 `prod-k3s-v6`。
- **串行发布**：同一时间仅允许 1 个 `web-saas-*` 服务处于 Flagger 灰度中，避免多服务并发 Surge 挤占 `~701Mi` 剩余内存。
- **收紧双副本重叠窗（保持 Primary 100% 持续可用）**：4 个 `web-saas-prod` Canary 统一收紧为 `stepWeight: 25`（`25% → 50% → promote`，2 步替代 5 步，双副本驻留时间缩短约 60%）、`threshold: 3`（45s 快速失败回滚释放内存）、`progressDeadlineSeconds: 180`（超时快回收），全程保留 Traefik 渐进路由、`pre-rollout`/`rollout` webhooks 与 Primary 零中断能力。

---

## 2. 三平面发布后清理验收（Tri-Plane Cleanup Check）

晋级完成后（或达到 1 小时上限后），导出集群、Cloud Run 与 Artifact Registry 只读快照并执行 `shipyard-kit/.github/scripts/verify_canary_cleanup.py`：

```bash
kubectl -n web-saas-prod get canary -o json > /tmp/canaries.json
kubectl -n web-saas-prod get deploy -o json > /tmp/deployments.json
gcloud run services list --project=xworktech-canary --region=asia-northeast1 --format=json > /tmp/cloudrun.json
gcloud artifacts docker images list asia-northeast1-docker.pkg.dev/xworktech-canary/serverless --include-tags --format=json > /tmp/ar-images.json

python3 scripts/verify_canary_cleanup.py \
  --canaries-json /tmp/canaries.json \
  --deployments-json /tmp/deployments.json \
  --cloudrun-services-json /tmp/cloudrun.json \
  --artifact-images-json /tmp/ar-images.json \
  --hard-ceiling-minutes 60 \
  --released-service billing \
  --released-sha <shortsha>
```

通过条件（退出码 `0`）：
- `Canary.status.phase == "Succeeded"` 且 `status.canaryWeight == 0`；
- 目标 `Deployment` 的 `spec.replicas == 0` 且 `status.readyReplicas == 0`（确认 `prod-k3s-v6` 无残留 Surge Pod）；
- 目标服务/SHA 对应的 Cloud Run `canary-*`（`managed-by=canary-offloader`）已彻底消失，且无超期或超过 `60m` 无条件硬上限的实例；
- `xworktech-canary/serverless` 中对应镜像已彻底消失，且无超过 `60m` 的 `canary-*` 或无标签镜像。

> **FluxGate Phase 2（Mode B）可选片段（当前不启用）**：若未来在 Hyperdrive/PgBouncer 稳定后启用线上加权灰度，在 `fluxgate-helmrelease.yaml` 中添加 `hybrid_proxy` 上游时必须保持默认 `weight 0`、沿用 `connect_timeout 1500ms` / `read_timeout 5000ms` / `fallback_on_status 429 500 501 502 503 504 522 524`，并继续将 `@agent_origin_only`（SSE/心跳/注册）钉死在集群内 Go 服务。删除临时实例前必须确认边缘权重已归 `0%`。

---

## 3. 【可选】观测云（Guance）旁路验证流程（默认关闭，不阻塞灰度）

`prod-k3s-v6` 当前 `observability-prod/datakit` 为 `0/0`，推荐通过 **Public OpenWay**（`site` + `clientToken` + `applicationId`）以旁路模式接入，不引入强制 npm 依赖，不改动构建镜像：

1. **基线验证（默认关闭）**：确认未设置 `GUANCE_BYPASS_ENABLED=true` 时，浏览器 Network 面板对 `static.guance.com` / DataWay **零请求**，`window.__SHIPYARD_GUANCE_BYPASS__` 为 `undefined`。
2. **注入运行时配置**：
   - 预晋级 Cloud Run：临时注入 `GUANCE_BYPASS_ENABLED=true`、`GUANCE_CANARY_LANE=mode-a-<shortsha>` 及对应 Secret Manager 凭据；
   - `prod-k3s-v6` 集群：将凭据写入 Vault `kv/prod/observability/guance-rum`，参考 `guance-bypass-configmap.example.yaml` 挂载 `envFrom`。
3. **浏览器旁路核验**：
   - 访问非 `/email*` 页面，在 DevTools Console 检查：
     - `window.__SHIPYARD_GUANCE_BYPASS__.status`（仅含脱敏元数据，不含 `clientToken` / `applicationId`）；
     - `await window.__SHIPYARD_GUANCE_BYPASS__.evaluateFlag('<flag_key>', false, { targetingKey: 'smoke-user' })`（返回 `remote_ofrep` 或 `openfeature_bridge`；网络中断时自动 fail-open 返回默认值）。
   - 在观测云 RUM Action Explorer 核对 `gfeature_flag_evaluation` 事件与 `canary_lane` 标签。
4. **回退与关闭**：将 `GUANCE_BYPASS_ENABLED` 置回 `"false"`（或移除 `envFrom`）并重启/清理临时 Cloud Run 实例即可恢复零外部请求状态。
