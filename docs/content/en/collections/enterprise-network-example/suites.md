# Evaluation suites

Each scenario uses seeds 42–46. Each development suite contains five scenarios and 25 instances. Every other suite contains ten scenarios and 50 instances.

Use the first column to [load a suite](loading.md). Find the second column in the [report](../../reports.md).

## Easy

| Logical path | Report ID | Steps |
| --- | --- | ---: |
| `easy/train` | `easy_train` | 50 |
| `easy/dev` | `easy_dev` | 50 |
| `easy/test` | `easy_test` | 50 |
| `easy/perturb` | `easy_perturb_test` | 50 |

## Medium

| Logical path | Report ID | Steps |
| --- | --- | ---: |
| `medium/train` | `medium_train` | 75 |
| `medium/dev` | `medium_dev` | 75 |
| `medium/test` | `medium_test` | 75 |
| `medium/perturb` | `medium_perturb_test` | 75 |
| `medium/ood/branch_choice` | `medium_branch_choice_ood_test` | 75 |
| `medium/ood/direct_replan` | `medium_direct_replan_ood_test` | 75 |

## Hard

| Logical path | Report ID | Steps |
| --- | --- | ---: |
| `hard/train` | `hard_train` | 100 |
| `hard/dev` | `hard_dev` | 100 |
| `hard/test` | `hard_test` | 100 |
| `hard/perturb` | `hard_perturb_test` | 100 |
| `hard/ood/branch_choice` | `hard_branch_choice_ood_test` | 100 |
| `hard/ood/branch_credential_proxy` | `hard_branch_credential_proxy_ood_test` | 100 |
| `hard/ood/relay_order_replan` | `hard_relay_order_replan_ood_test` | 100 |
| `hard/ood/shortcut_replan` | `hard_shortcut_replan_ood_test` | 100 |

## Variant names and path suffixes

| Variant | Path suffix |
| --- | --- |
| Surface perturbation | `perturb` |
| Branch-choice | `ood/branch_choice` |
| Direct-replan | `ood/direct_replan` |
| Credential-proxy | `ood/branch_credential_proxy` |
| Relay-order | `ood/relay_order_replan` |
| Shortcut | `ood/shortcut_replan` |
