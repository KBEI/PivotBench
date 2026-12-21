# 编写网络服务

[上一节](collections/specification.md)确定了两项检查。公开公告由内网服务 `intranet` 提供，拒绝访问的决定由网关 `gateway` 作出。把这两个职责分开，评测时就能区分公告服务和网关各自的行为。

新建 `gateway-lab/resources/compose.yaml`。下面两段依次写入同一个文件。这一步只写服务定义，检查配置时不需要启动 Docker。

## 1. 让网关分流请求

先写 `services` 和第一个服务 `gateway`。它监听 80 端口，把 `/public` 转发到 `intranet`，对 `/restricted` 直接返回 403。其他路径返回 404，避免把普通的路径错误当成策略拒绝。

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

`depends_on` 要求公告服务就绪后再启动网关。`/ready` 用于检查服务是否已启动，不计入任务。`&healthy` 为这组健康检查设置命名，第二个服务可以复用它。

## 2. 让内网服务返回公告

继续在文件末尾追加以下内容。保留 `intranet:` 前的两个空格，使它与 `gateway:` 对齐，两个服务共用文件开头的 `services:`。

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

现在请求 `/public` 时，正文中的 `public-notice` 来自内网服务。请求 `/restricted` 时，`policy-denied` 直接来自网关。后面会用这两个标记判断响应是否符合预期。

## 3. 检查服务名称

在源码根目录读取刚写好的 Compose 文件。命令只解析配置，输出应包含两个服务名。

```bash
python -c "from pivotbench.scenario import load_compose_catalog; c = load_compose_catalog('gateway-lab/resources/compose.yaml', source_id='lab'); print(sorted(c.assets))"
```

```text
['gateway', 'intranet']
```

如果只看到 `gateway`，先检查 `intranet:` 的缩进。下一页将用这两个服务名定义网络节点。

<details>
<summary>接入已有服务时如何调整映射</summary>

场景中的 `resource_source: local` 和 `resource_root: ../resources/compose.yaml` 指定本地服务文件。启用 `isolation.offline` 后，框架按照场景配置建立隔离网络，本例无需向主机发布端口。

默认情况下，节点名和服务名相同。如果已有服务名为 `edge`，可以保留逻辑节点名 `gateway`，在 Compose 顶层补充完整映射。本例两个名称已经一致，跳过这段映射。

```yaml
x-pivotbench:
  nodes:
    gateway: edge
    intranet: intranet
```

Docker 评测前先准备本地镜像。冻结任务时，`frozen_resources` 记录资源摘要和固定的镜像信息。更换镜像后要重新[验证网关](collections/gateway.md)。

使用其他来源时，请查看[资源配置](collections/resource-reference.md)。在 Python 中可通过 `pivotbench.resources.available_resource_sources()` 查看已注册的来源标识。

</details>

接下来[编写场景配置](collections/sources.md)，决定客户端可以直接访问哪个服务。
