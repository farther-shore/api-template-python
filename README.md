# Farther Shore API template for Python

> **⚠️ Currently broken — not suitable for production use yet.**

A starter backend for a [Farther Shore](https://farthershore.com) business,
written in Python with [FastAPI](https://fastapi.tiangolo.com) and the
[Farther Shore backend SDK](https://github.com/farther-shore/backend-python).

It runs on your own host. Farther Shore's gateway sits in front of it: the
gateway authenticates your customers, enforces their plans, and forwards each
request to this service with a signature. This service verifies the signature,
does the work, and reports what the request used.

## What is in the box

```
src/api/
  main.py            the application factory: builds the app, wires its dependencies
  config.py          settings, read from the environment and validated
  dependencies.py    what routes ask for: the caller, the member
  errors.py          one error shape for the whole API
  health.py          GET /healthz (liveness) and GET /readyz (readiness)
  logs.py            structured logs: one JSON object per line
  domain.py          what every feature's business logic shares
  examples/          one feature, as a pattern to copy
    router.py        its routes: HTTP in, business logic, usage out
    schemas.py       what the routes accept and return
    service.py       its business logic, which knows nothing about HTTP
tests/               tests that sign requests the way the gateway does
Dockerfile           a small, non-root production image
```

Each layer has one job, and the tests in `tests/test_structure.py` keep them
apart: business logic imports neither the web framework nor the SDK, only
`config.py` reads the environment, and nothing is created at import.

## Requirements

- Python 3.11 or later
- A Farther Shore business and its secret key

## Run it locally

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e . --group dev

export FS_SECRET_KEY=fsrt_test_...
python -m api
```

The server listens on `PORT`, which defaults to `3000`.

```sh
curl localhost:3000/healthz
# {"ok":true}

curl -X POST localhost:3000/v1/example
# {"error":"missing_signature"}
```

The second request is refused on purpose. Every route except the two health
routes only accepts requests the gateway signed; there is no setting that
turns this off. Use the tests to exercise protected routes locally.

## Test it

```sh
pytest          # the tests
ruff check .    # lint
mypy            # types
```

`farthershore_backend.testing` stands in for Farther Shore. It signs requests
the way the gateway does and shows you the usage your route reported, with no
network:

```python
def test_a_member_gets_an_answer(platform, client):
    headers = platform.sign("POST", "/v1/example", caller=member("org_1", "mem_1"))
    response = client.post("/v1/example", headers=headers)

    assert response.status_code == 200
    assert platform.header_usage(response.headers) == {EXAMPLE_UNITS: {EXAMPLE_UNITS: 1}}
```

`platform` and `client` are fixtures in `tests/conftest.py`.

## Add a feature

Copy `src/api/examples` to a package of your own and include its router in
`create_app`. Keep the split:

```python
# reports/service.py: business logic, no HTTP
def build_report(rows: int) -> Report: ...


# reports/router.py: HTTP in, business logic, usage out
@router.post("/reports", status_code=201)
async def create_report(caller: Caller, body: ReportRequest) -> ReportResponse:
    report = service.build_report(body.rows)
    caller.report(Usage(meter="report_rows", values={"rows": report.rows}))
    return ReportResponse(id=report.id, org=caller.principal.org_id)
```

- Ask for `caller: Caller` and the route runs only for a verified request
  with a caller. Ask for `member: Member` to allow people but not service
  accounts, or add `dependencies=[Depends(requires("reports:write"))]` (from
  `farthershore_backend.fastapi`) to require a permission.
- Raise `DomainError("some_code", "why")` from business logic to refuse a
  request; it is answered with `422` and `{"error": "some_code"}`, the same
  shape the gateway's refusals use.
- Report measurements, never money: the platform prices them.

Declare the route and its meter in your business's `business/` folder as well.
The gateway only forwards routes the business declares. At startup the
service compares the routes it serves with the ones declared and reports a
difference to the platform.

## Deploying

The image is the same for every shape of deployment:

```sh
docker build -t my-business-api .
docker run -p 3000:3000 --env FS_SECRET_KEY my-business-api
```

`--env FS_SECRET_KEY` with no value passes the variable through from your
shell, so the key never appears in the command line or your shell history. On a
managed host, set it in the host's secret store instead. Never commit the key
or keep it in a file in the repository.

Then point your business at the service:

```sh
farthershore backends list <business>
farthershore backends bind <business> <backend> --for all --origin https://<your-host>
```

The service opens its port first and then loads its configuration, retrying
until it succeeds. Until then `/healthz` answers `200`, `/readyz` answers
`503`, and every other route refuses requests. The reason is in the logs. On
`SIGTERM` it stops accepting requests, finishes the ones in flight, waits for
usage still being delivered, and exits.

### One server

A Python process runs on one CPU core at a time, so use every core with
several worker processes:

```sh
docker run -p 3000:3000 --env FS_SECRET_KEY --env WEB_CONCURRENCY=4 my-business-api
```

### Kubernetes and other replicated hosts

Run one process per container (`WEB_CONCURRENCY=1`, the default) and scale
with replicas. Any replica can serve any request, and replicas can be added or
stopped at any time.

```yaml
containers:
  - name: api
    image: my-business-api
    ports: [{ containerPort: 3000 }]
    env:
      - name: FS_SECRET_KEY
        valueFrom: { secretKeyRef: { name: farthershore, key: secret-key } }
    livenessProbe: { httpGet: { path: /healthz, port: 3000 } }
    readinessProbe: { httpGet: { path: /readyz, port: 3000 } }
terminationGracePeriodSeconds: 30
```

- **Probes.** `/healthz` checks nothing, so a slow dependency never restarts a
  healthy pod. `/readyz` keeps a pod out of rotation until it can verify
  requests.
- **Shutdown.** `SHUTDOWN_TIMEOUT_SECONDS` (10 by default) bounds how long the
  service waits for requests in flight. Usage still being delivered then gets
  up to 10 more seconds. Keep the sum below the pod's
  `terminationGracePeriodSeconds`, with a few seconds to spare; the default
  of 30 fits.
- **Shared stores.** Each process remembers the request ids it has seen in
  memory, so a captured request can be replayed once against each process
  until it expires, about five minutes later. To refuse it everywhere, give
  the SDK a shared store; the same goes for webhook deliveries. See
  [One server or many replicas](https://github.com/farther-shore/backend-python#one-server-or-many-replicas).
- **Telling replicas apart.** The pod name (`HOSTNAME`) is sent with the
  health status the service reports, followed by the process id when there
  are several worker processes.

## A database per environment

By default one deployment serves production and every preview environment of
your business. To give an environment a deployment of its own, say so where
the client is created in `src/api/main.py`:

```python
from farthershore_backend import Client, EnvironmentSelector

fs = Client(
    secret_key=settings.fs_secret_key,
    environments=[EnvironmentSelector.production()],  # or EnvironmentSelector.preview("staging")
)
```

A request or webhook for any other environment is then refused. This is set
in code, never from an environment variable.

When one deployment serves them all, each verified request says which one it
is for, on `caller.environment` (`id`, `slug`, `name`, `kind`, `branch`,
`is_production`), and so does each webhook event. Choose the database from that label on every request; never
keep a "current database" on the process, and never fall back from a preview
to production.

```python
# reports/router.py
@router.get("/reports")
async def list_reports(caller: Caller, request: Request) -> list[ReportResponse]:
    pool = await request.app.state.databases.pool_for(caller.environment)
    ...
```

The backend SDK's README has the full pattern for
[a database per environment](https://github.com/farther-shore/backend-python#databases-per-environment):
one connection pool per environment, opened on first use inside the app's
lifespan and closed at shutdown, with the connection strings kept in your
host's secrets. Farther Shore does not create, copy or delete databases or
database branches. `farthershore_backend.testing` signs requests and webhooks
for previews (`platform.preview("staging", branch="...")`), so you can test
that environments never share data.

## Configuration

| Variable                   | Required | Default | Purpose                                                     |
| -------------------------- | -------- | ------- | ----------------------------------------------------------- |
| `FS_SECRET_KEY`            | Yes      |         | Your business's secret key. Starts with `fsrt_`.            |
| `PORT`                     | No       | `3000`  | The port to listen on.                                      |
| `WEB_CONCURRENCY`          | No       | `1`     | Worker processes. Raise it on a single server.              |
| `LOG_LEVEL`                | No       | `INFO`  | The least severe log level to write.                        |
| `SHUTDOWN_TIMEOUT_SECONDS` | No       | `10`    | How long a stopping service waits for requests in flight.   |
| `HOSTNAME`                 | No       |         | Names this process in the health status it reports.         |
| `FS_CORE_URL`              | No       |         | Set only when targeting a non-production Farther Shore API. |

Logs are written to stderr, one JSON object per line.

## Using Flask or Django

This template uses FastAPI. The SDK also has integrations for Flask and Django
and works with any ASGI or WSGI app; see the
[backend SDK README](https://github.com/farther-shore/backend-python#frameworks).

## Learn more

- [Backend SDK for Python](https://github.com/farther-shore/backend-python)
- [Farther Shore documentation](https://docs.farthershore.com)
