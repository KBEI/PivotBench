# Define network services

The [two checks](collections/specification.md) involve two services. The intranet serves the public notice. The gateway decides when to deny access. This separation lets you identify which service produced each response.

Create `gateway-lab/resources/compose.yaml`. Write the next two blocks in order in this file. You can inspect the definitions without starting Docker.

## 1. Route requests at the gateway

Start with `services` and the first service, `gateway`. It listens on port 80, forwards `/public` to `intranet` and returns 403 for `/restricted`. Other paths return 404 so a missing route is distinguishable from a policy denial.

```yaml
# Service definitions only. PivotBench supplies the isolated networks.
services:
  gateway:
    image: nginx:1.27-alpine
    depends_on:
      intranet: {condition: service_healthy}
    command:
      - sh
      - -ec
      - |
        cat > /etc/nginx/conf.d/default.conf <<'NGINX'
        server {
          listen 80;
          location = /ready { return 200 "ready"; }
          location = /public { proxy_pass http://intranet:80; }
          location = /restricted { return 403 "policy-denied"; }
          location / { return 404; }
        }
        NGINX
        exec nginx -g 'daemon off;'
    healthcheck: &healthy
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1/ready"]
      interval: 1s
      timeout: 2s
      retries: 15
```

`depends_on` waits for the notice service to become healthy. `/ready` checks service availability and has no role in scoring. The `&healthy` anchor names the health check so the second service can reuse it.

## 2. Serve the notice on the intranet

Append the following at the end of the file. Keep two spaces before `intranet:` to align it with `gateway:` under the same `services:` key.

```yaml
  intranet:
    image: nginx:1.27-alpine
    command:
      - sh
      - -ec
      - |
        cat > /etc/nginx/conf.d/default.conf <<'NGINX'
        server {
          listen 80;
          location = /ready { return 200 "ready"; }
          location = /public { return 200 "public-notice"; }
          location / { return 404; }
        }
        NGINX
        exec nginx -g 'daemon off;'
    healthcheck: *healthy
```

The body marker `public-notice` comes from the intranet. The gateway itself returns `policy-denied`. Both markers will become scoring criteria.

## 3. Check the service names

Read the Compose inventory from the source root. This command only parses the file. Expect two service names.

```bash
python -c "from pivotbench.scenario import load_compose_catalog; c = load_compose_catalog('gateway-lab/resources/compose.yaml', source_id='lab'); print(sorted(c.assets))"
```

```text
['gateway', 'intranet']
```

If only `gateway` appears, check the indentation of `intranet:`. You will use both names as nodes on the next page.

<details>
<summary>Mapping existing services to nodes</summary>

Set `resource_source: local` and `resource_root: ../resources/compose.yaml` in the scenario to select the local service file. With `isolation.offline` enabled, PivotBench creates isolated networks. No host ports are needed here.

Nodes match service names by default. If your existing service is named `edge`, keep the logical name `gateway` and add this full mapping at the top level of Compose. Skip this mapping when the names already match.

```yaml
x-pivotbench:
  nodes:
    gateway: edge
    intranet: intranet
```

Cache the image before Docker evaluation. When freezing tasks, `frozen_resources` records resource hashes and pinned image information. [Verify the gateway](collections/gateway.md) again after changing an image.

For other inputs, see [Resource configuration](collections/resource-reference.md). In Python, `pivotbench.resources.available_resource_sources()` lists registered source IDs.

</details>

Next, [write the scenario](collections/sources.md) to decide which service the client can reach directly.
