# Resource dependencies

You can [browse suites](suites.md) and [verify the collection](verification.md) with the framework and collection files alone. For container runs, review the [safety guide](../../safety.md) and the dependencies below.

| Dependency | Configuration |
| --- | --- |
| Vulhub resources | Users supply these resources separately. The dedicated adapter recognizes `PIVOTBENCH_VULHUB_ROOT` and a local `vulhub/` directory. Generic interfaces use `resource_root`. |
| Client image | The default reference is `pivotbench/attacker-kali:latest`. |
| Container environment | Linux container engine and Compose. |

For reproducible runs, record resource versions in the [reporting template](../../reporting.md).
