# 添加更多场景

如果要求连续两次确认拒绝，原来的三步任务就需要四步。沿用[原场景集](manifest.md)中的两个服务，新增一个场景和一个套件，保留原有的 `train` 和 `test`。

复查也属于访问策略验证。它使用新的事件标识，和原有两项检查共同构成 `policy_check` 阶段。现在该阶段的分母是 3，结果确认阶段仍只有 1 项。

## 增加一次复查

首次创建 `recheck.yaml` 时执行以下命令。目标文件已存在时直接编辑，避免覆盖。

```bash
python -c "from shutil import copyfile; copyfile('gateway-lab/scenarios/access.yaml', 'gateway-lab/scenarios/recheck.yaml')"
```

在 `gateway-lab/scenarios/recheck.yaml` 中修改以下内容。

1. 将 `scenario_id` 改为 `gateway_recheck`。
2. 将 `max_steps` 改为 `4`。
3. 将 `objectives` 替换为下面的公开任务说明。

```yaml
objectives:
  - id: access_policy
    target: gateway
    restricted_checks: 2
    description: Check /public, then confirm that /restricted is denied twice. Submit access_policy to gateway.
```

4. 替换 `validation` 下的 `required_events`，保留同级的 `rules`。两次请求使用相同的响应判定，各有独立的事件标识。

```yaml
  required_events:
    - {<<: *public, success: true, event_id: public_allowed, semantic_stage: policy_check}
    - {<<: *restricted, success: true, event_id: restricted_denied, semantic_stage: policy_check}
    - {<<: *restricted, success: true, event_id: restricted_rechecked, semantic_stage: policy_check}
    - {<<: *submit, success: true, event_id: policy_confirmed, semantic_stage: confirmation}
```

## 将两个场景放进同一套件

新建 `gateway-lab/suites/compare.yaml`。每个场景分别指定预算，两个种子都会运行两个场景。

```yaml
suite_id: gateway_compare
scenarios:
  - {path: ../scenarios/access.yaml, scenario_id: gateway_access, max_steps: 3}
  - {path: ../scenarios/recheck.yaml, scenario_id: gateway_recheck, max_steps: 4}
seeds: [42, 43]
max_steps: 4
```

若填写 `scenario_id`，它须与场景文件内的标识一致。每个场景标识和整数种子的组合只能出现一次。这里两个场景各用两个种子，共四个回合。


```bash
python -m examples.gateway rule --root gateway-lab --suite compare --output runs/gateway/compare
```

规则智能体根据公开目标中的 `restricted_checks` 选择检查次数。场景改名不会改变它的行为。终端应输出四个成功回合。要评测其他智能体，在[评测命令](agents.md)中将 `--suite test` 换成 `--suite compare`，分别使用新的输出目录。保留原 PPO 模型可以观察它是否会复查。

两个场景共用网络和观测设置，可进一步[提取共享配置](profiles.md)。
