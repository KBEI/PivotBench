# 定义事件、阶段与奖励

继续编辑 [gateway-lab/scenarios/access.yaml](sources.md)。动作表规定了智能体能做什么，接下来要写明哪些操作和响应能证明网关策略生效。

## 1. 规定证据的顺序

在文件末尾追加 `validation`。`*public` 引用上页的 `&public`，`<<` 将请求字段合并到这条事件中。这样就能在动作定义上增加成功要求和事件名称。其他两条事件采用同样的写法。

```yaml
validation:
  required_events:
    - {<<: *public, success: true, event_id: public_allowed, semantic_stage: policy_check}
    - {<<: *restricted, success: true, event_id: restricted_denied, semantic_stage: policy_check}
    - {<<: *submit, success: true, event_id: policy_confirmed, semantic_stage: confirmation}
```

本例保留[默认计分规则](../protocol.md)，按 `required_events` 的顺序计分。只完成第一项时，事件完成率为 1/3。提前提交无法代替缺失的请求证据。

### 将事件归入阶段

前两项证据回答同一个问题，即两条访问策略是否都符合预期。把它们归入 `policy_check`（访问策略验证）。最后的提交单独归入 `confirmation`（结果确认）。如果第二个响应不符合预期，第一阶段完成一半，第二阶段尚未开始。

`event_id` 区分同一路径上的事件，`semantic_stage` 将多个事件归组。每条路径上的阶段标签应全部填写或全部省略。省略后仍能计算事件完成率，但不会生成这条路径的阶段进度。`done` 保留给全部完成的回合。分组不会改变计分顺序或奖励。

## 2. 判断两次请求是否成功

如果 `/restricted` 返回 403，可能是目标策略生效，也可能是其他规则误拦。所以要求状态码和响应正文同时匹配。追加下面的 `rules`，**保留开头的两个空格**，让它与 `required_events` 对齐。

```yaml
  rules:
    public_allowed:
      type: status_and_contains
      action_type: http_request
      target: gateway
      port: 80
      method: GET
      path: /public
      status_code: 200
      contains: public-notice
    restricted_denied:
      type: status_and_contains
      action_type: http_request
      target: gateway
      port: 80
      method: GET
      path: /restricted
      status_code: 403
      contains: policy-denied
```

第一条规则要求 `/public` 返回 200 和公告标记。第二条要求 `/restricted` 返回 403 和拒绝标记，因此这里的 403 代表检查成功。最后的提交由框架核对目标和已取得的证据，无需再写一条 HTTP 规则。

`simulated_get` 描述环境实际给出的响应，`rules` 描述你期望的响应。后面将只改模拟正文，检查评分能否发现错误。

## 3. 给训练过程提供反馈

把 `rewards` 追加到文件末尾。它与 `validation` 同级，第一行从行首开始。

```yaml
rewards:
  step: -1.0
  milestones: {http_request: 2.0}
  success: 10.0
```

成功轨迹走了三步，每步扣 1 分，两次 HTTP 里程碑各得 2 分，成功再得 10 分，合计 `−3 + 4 + 10 = 11`。PPO 使用这些奖励训练，报告中的 `success` 则反映任务是否完成。

## 4. 核对三个事件

保存文件并执行以下命令，确认 YAML 引用可以解析，三项证据的顺序正确。

```bash
python -c "from pathlib import Path; import yaml; s = yaml.safe_load(Path('gateway-lab/scenarios/access.yaml').read_text(encoding='utf-8')); print([e['event_id'] for e in s['validation']['required_events']])"
```

```text
['public_allowed', 'restricted_denied', 'policy_confirmed']
```

如果出现 `undefined alias`，检查上页的三个锚点与本页引用是否拼写一致，并确认它们在同一份 YAML 中。场景定义到此完成。接下来[创建测试和训练套件](manifest.md)，安排每个场景运行几次。
