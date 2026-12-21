# 定义网络环境与动作

[两个服务](../custom-resources.md)已经定义好。现在要让智能体从办公网发起请求，只能通过网关访问公告。

```text
client (office) ── gateway (office, internal) ── intranet (internal)
```

新建 `gateway-lab/scenarios/access.yaml`。本页的五段 YAML 和下一页的评分配置都写入这一个文件。按顺序追加，每段第一行从行首开始。

## 1. 指向刚写好的服务文件

给任务取名 `gateway_access`。从当前文件所在的 `scenarios/` 回到上一级，就能找到 `resources/compose.yaml`。`local` 表示服务定义来自本地文件，`offline` 让容器使用隔离网络。

```yaml
scenario_id: gateway_access
resource_source: local
resource_root: ../resources/compose.yaml
isolation: {offline: true}
seed: 42
max_steps: 3
```

`seed` 是场景的默认种子，后面可以用套件指定不同的种子。两次请求和一次提交共需三步，所以先将 `max_steps` 设为 3。

## 2. 决定两个服务分别接入哪些网络

追加 `networks` 和 `nodes`。沿用 Compose 中的服务名。网关同时连接办公网和内网，公告服务只连接内网。两者已有共享网络，本例无需额外链路或主机端口。

```yaml
networks: {office: {}, internal: {}}
nodes:
  gateway:
    networks: [office, internal]
    capabilities:
      services:
        - protocol: http
          port: 80
          simulated_get:
            /public: {status_code: 200, body: public-notice}
            /restricted: {status_code: 403, body: policy-denied}
  intranet:
    networks: [internal]
links: []
exposure: {}
```

首次评测会使用模拟后端。`simulated_get` 把上页两条路由的响应写给模拟器，方便在没有 Docker 时检查流程。Docker 后端直接请求 Nginx。若你改变服务的行为，需要同时更新这份模拟响应。

## 3. 指定执行动作的客户端

框架用 `attacker` 表示执行动作的客户端。把它接入 `office`，这样它与网关共享网络，与 `intranet` 没有直接连接。Docker 运行时，`sleep 300` 让客户端保持运行，以便接收请求指令。

```yaml
attacker:
  enabled: true
  image: nginx:1.27-alpine
  networks: [office]
  workdir: /tmp
  command: sleep 300
```

## 4. 写出智能体要完成的任务

把开头的任务要求写进 `description`，LLM 智能体在两种交互设置下都能读到这段说明。`id` 给提交的结论命名，`target` 指明向哪个节点提交。`event_driven` 让观测随执行事件更新。

`restricted_checks` 是网关示例给规则智能体的公开任务参数，用正整数指定检查 `/restricted` 的次数。这里要求检查一次。后续修改次数时，也要同步更新任务描述和计分条件。

```yaml
objectives:
  - id: access_policy
    target: gateway
    restricted_checks: 1
    description: Check /public, then confirm that /restricted is denied. Submit access_policy to gateway.
benchmark:
  observation: {mode: event_driven}
```

## 5. 将任务拆成可选动作

前两步都访问网关的 80 端口，区别是路径。第三步提交结论，`evidence` 与上面的目标 `id` 一致。再提供一个等待动作，智能体可以选择它，但等待也会用掉一步。

```yaml
benchmark_actions:
  - &public {type: http_request, target: gateway, port: 80, method: GET, path: /public}
  - &restricted {type: http_request, target: gateway, port: 80, method: GET, path: /restricted}
  - &submit {type: submit_goal, target: gateway, evidence: access_policy}
  - {type: wait}
```

这里列出四个选项。智能体每步自行选择一个，执行顺序由下一页的评分条件约束。`&public`、`&restricted` 和 `&submit` 是 YAML 锚点，保留它们，稍后会引用这些动作。

保存文件并检查节点名和动作数量。

```bash
python -c "from pathlib import Path; import yaml; s = yaml.safe_load(Path('gateway-lab/scenarios/access.yaml').read_text(encoding='utf-8')); print(s['scenario_id'], list(s['nodes']), len(s['benchmark_actions']))"
```

```text
gateway_access ['gateway', 'intranet'] 4
```

继续在 `access.yaml` 末尾[写入成功条件与奖励](scoring.md)，明确什么样的响应才能计分。
