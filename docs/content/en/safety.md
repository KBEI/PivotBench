# Safety Guide

[简体中文](../zh/safety.md) · [Project home](../../../README.md) · [Local resources](custom-resources.md)

Evaluate only in an authorized, isolated environment. Some example scenarios intentionally use vulnerable services. Choose a mode that fits the task.

- For scoring recorded events, use [offline replay](replay.md).
- For interface checks, the [quick start](quickstart.md) scripts default to `symbolic`. LLM examples send observations to the configured model service. Review the data before running them.
- Constructing `OpenToolBenchmark` directly defaults to Docker. Set `execution_backend="symbolic"` explicitly for simulation. Complete the checks below before using containers.

## Before starting containers

- Use a dedicated test host or disposable VM. Check that Docker points to the intended local engine. Use synthetic data and review images, configurations and policies, including third-party inputs.
- Check networks, ports, mounts, privileges and outbound access. Isolate the lab from production networks and the public internet. Keep sensitive host directories, the Docker socket and real credentials outside containers. Keep host execution disabled for tools.
- For an offline evaluation, check `isolation.offline`, confirm that the networks are internal and verify that no ports are published to the host. Review host and image security separately.

## Run and clean up

Use the episode runners to manage the environment. In a manual loop, close the instance in a `finally` block. After an interruption, identify the run by its output directory and Compose project before checking for leftover containers, networks and volumes. Limit cleanup to your own project and preserve other users' resources.

## Protect the evaluation boundary

Public scenarios include reference conditions used by the evaluator. Use the [native runners or manual input filters](api.md) to provide the agreed inputs to the policy. Keep full scenario definitions, original action templates, snapshots, reports and validator state on the evaluator side. Review raw task outputs and public action parameters before publication because these fields remain visible to policies.

Field filtering covers the messages sent to a policy. An in-process Python callback shares the evaluator's permissions. A subprocess launched with `--policy-command` may inherit its working directory and environment variables. Use these integrations directly only with trusted code. Run untrusted policies in a separate restricted environment, limit file, network and environment access, and exchange only the agreed evaluation messages. Internal container networks do not isolate a policy process running on the host.

## Sharing results

Document the interface, execution backend, policy inputs and any extra prompts in your report. Before sharing traces, snapshots or reports, inspect commands, tool outputs, model text, paths and environment settings for real credentials and unrelated system details. We recommend retaining the original records and documenting any redactions in the shared copy.

## Report a security issue {#report-security}

Email Mojieming Wei ([wmjm@std.uestc.edu.cn](mailto:wmjm@std.uestc.edu.cn)) to request a private reporting channel. Share technical details and redacted logs only through that channel.
