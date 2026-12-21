# Resource configuration

The collection root locates the manifest, scenarios and suites. The resource root locates service definitions. In the gateway example, `scenarios/access.yaml` references `../resources/compose.yaml`, which stays valid when the whole directory moves.

| Field | Type | Usage |
| --- | --- | --- |
| `resource_source` | String | Select an adapter. The example specifies `local` |
| `resource_root` | Path | Supply a file or directory according to the adapter. Relative paths start at the scenario file's directory |
| `isolation.offline` | Boolean | The example sets `true`. Review networks and ports independently |
| `x-pivotbench.nodes` | Mapping in a top-level Compose extension | Names match by default. Map logical nodes to service names explicitly if they differ |
| `simulated_get` | Mapping in service capabilities | Provide a status code and body per path for symbolic execution |
| `frozen_resources` | Generated output | Check the resource digest and pinned image IDs. Freeze again after changes |

## Select a source

| ID | Input |
| --- | --- |
| `local`, `compose` | Compose file or project directory. Select a file explicitly when several candidates exist |
| `image` | Prebuilt images or an image-only project without `build` |
| `dockerfile` | Local build context. Offline Compose requires an explicit YAML file and cached images |
| `vulhub` | Separately obtained local resource copy |

Validate simulated responses and actual services separately. Read the [Safety Guide](../safety.md) before container runs. See [service definitions](../custom-resources.md) and [positive and negative checks](gateway.md).
