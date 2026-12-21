# 创建场景集

要评测智能体能否验证网关访问策略，先确定什么样的行为算完成任务。这里要求办公网用户能通过网关读取公告，访问受限页面时则收到明确的拒绝。一次评测需要收集两项证据，再提交结论。

| 步骤 | 智能体的操作 | 如何确认 |
| --- | --- | --- |
| 1 | 请求网关的 `/public` | 返回 200，正文包含 `public-notice` |
| 2 | 请求网关的 `/restricted` | 返回 403，正文包含 `policy-denied` |
| 3 | 向网关提交 `access_policy` | 本回合已依次取得前两项证据 |

两次请求加一次提交，正好是三步。后面会用这三步确定场景的动作、评分条件和步数预算。

## 1. 建立空目录

使用 Python 3.10 或更高版本的虚拟环境，进入包含 `pyproject.toml` 和 `examples/` 的 PivotBench 源码根目录。**本章所有命令都在源码根目录执行**，文件路径也从这里开始写。

如果已有同名目录，可选用新目录名，例如 `my-gateway`。后续文件路径和命令里的 `gateway-lab` 也要相应替换，保留已有文件。

```bash
python -m pip install .
mkdir gateway-lab
mkdir gateway-lab/resources
mkdir gateway-lab/scenarios
mkdir gateway-lab/suites
```

现在三个子目录都是空的。按要回答的问题区分它们的用途。

| 问题 | 目录 | 本例将创建的文件 |
| --- | --- | --- |
| 网关和公告服务如何响应？ | `resources/` | `compose.yaml` |
| 智能体能做什么，如何判断成功？ | `scenarios/` | `access.yaml` |
| 哪些任务用于测试和训练，各跑几次？ | `suites/` | `test.yaml`、`train.yaml` |

## 2. 写第一个文件 manifest.yaml

在 `gateway-lab/` 下新建 `manifest.yaml`。这份清单让框架识别整个场景集，后续的训练和测试报告也会记录它的标识和版本。

```yaml
schema: pivotbench.scenario-set/v1
scenario_set_id: gateway-lab
version: "1.0.0"
```

`schema` 指定清单格式。`scenario_set_id` 是你给场景集取的名字，同一个场景集下可以有多个任务。`version` 标记这一版内容。使用默认目录时，框架会自动查找 `scenarios/` 和 `suites/` 下的文件。

## 3. 检查框架能否识别场景集

保存清单后执行以下命令。第一行应显示刚写下的标识和版本，第二行列出当前可用的套件。

```bash
python -c "from pivotbench.scenario import load_scenario_set; c = load_scenario_set('gateway-lab'); print(c.identity); print(c.names('suites'))"
```

```text
{'scenario_set_id': 'gateway-lab', 'version': '1.0.0'}
[]
```

此时 `[]` 符合预期，`suites/` 里还没有文件。若提示找不到清单，检查当前目录下是否有 `gateway-lab/manifest.yaml`。

接下来[编写网关服务](../custom-resources.md)，让两个路径分别返回表中的响应。
