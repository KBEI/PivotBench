# 评测套件

每个场景使用种子 42–46。开发套件各有 5 个场景，共 25 个实例。其余套件各有 10 个场景，共 50 个实例。

使用下表第一列[加载套件](loading.md)，用第二列核对[报告](../../reports.md)中的标识。

## Easy

| 逻辑路径 | 报告 ID | 步数预算 |
| --- | --- | ---: |
| `easy/train` | `easy_train` | 50 |
| `easy/dev` | `easy_dev` | 50 |
| `easy/test` | `easy_test` | 50 |
| `easy/perturb` | `easy_perturb_test` | 50 |

## Medium

| 逻辑路径 | 报告 ID | 步数预算 |
| --- | --- | ---: |
| `medium/train` | `medium_train` | 75 |
| `medium/dev` | `medium_dev` | 75 |
| `medium/test` | `medium_test` | 75 |
| `medium/perturb` | `medium_perturb_test` | 75 |
| `medium/ood/branch_choice` | `medium_branch_choice_ood_test` | 75 |
| `medium/ood/direct_replan` | `medium_direct_replan_ood_test` | 75 |

## Hard

| 逻辑路径 | 报告 ID | 步数预算 |
| --- | --- | ---: |
| `hard/train` | `hard_train` | 100 |
| `hard/dev` | `hard_dev` | 100 |
| `hard/test` | `hard_test` | 100 |
| `hard/perturb` | `hard_perturb_test` | 100 |
| `hard/ood/branch_choice` | `hard_branch_choice_ood_test` | 100 |
| `hard/ood/branch_credential_proxy` | `hard_branch_credential_proxy_ood_test` | 100 |
| `hard/ood/relay_order_replan` | `hard_relay_order_replan_ood_test` | 100 |
| `hard/ood/shortcut_replan` | `hard_shortcut_replan_ood_test` | 100 |

## 变体与路径后缀

| 变体 | 路径后缀 |
| --- | --- |
| 表面扰动 | `perturb` |
| 分支选择 | `ood/branch_choice` |
| 直接重规划 | `ood/direct_replan` |
| 凭据代理 | `ood/branch_credential_proxy` |
| 中继顺序 | `ood/relay_order_replan` |
| 捷径 | `ood/shortcut_replan` |
