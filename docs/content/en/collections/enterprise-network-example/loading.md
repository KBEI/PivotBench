# Load and run

| Goal | Entry point | Expected coverage |
| --- | --- | --- |
| Learn the workflow | [Quick start](../../quickstart.md) | `easy_train_00` × 5 seeds |
| Check an entire test suite | [Run an evaluation suite](../run.md) | `easy/test`, 50 episodes |
| Compare surface variants | [Run a paired experiment](experiments.md) | Two reports, 50 pairs |

## Check the scope of a run

Check the report against the `easy/test` row in the [suite table](suites.md). Expect the ID `easy_test`, ten scenarios, five seeds per scenario and a limit of 50 steps per episode.

For a standalone copy, [verify the version](verification.md) and point `--scenario-set-root` to the directory containing `manifest.yaml`.
