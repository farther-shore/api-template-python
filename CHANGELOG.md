# Changelog

## [Unreleased]

## [0.4.4] - 2027-01-01

- A missing `FS_SECRET_KEY` is answered with the command that creates one, `farthershore backends keys create <business> --for all`. A business has no secret key until one is created.

## [0.4.3] - 2026-12-29

- The container image runs Python 3.15, and CI tests it.
- A new service cannot be named `profiling`, a module that Python 3.15 adds.

## [0.4.2] - 2026-12-29

- Use farthershore-backend 0.5.1, and allow OpenTelemetry API 1.46 except 1.46.0,
  on which older FastAPI versions fail every request.

## [0.4.1] - 2026-12-28

- Use farthershore-backend 0.5.0, which can record analytics events with `track`.

## [0.4.0] - 2026-12-25

This version behaves the same as the Node, Go and Rust templates.

- **Breaking:** on a stop signal the last 2 seconds of `SHUTDOWN_TIMEOUT_SECONDS` are kept for usage that is still being delivered. It was half of the time, at most 10 seconds, so requests in flight now get 18 of the default 20 seconds instead of 10.
- `GET /healthz` and `GET /readyz` are no longer written to the server's access log.
- `GET /readyz` says why it is not ready: `503 {"ready":false,"error":"<code>"}`, where the code is `starting`, `key_rejected`, `unavailable` or `stopping`. It was a bare `503 {"ready":false}`. The answer carries nothing else; the reason in full is in the logs. `200 {"ready":true}` is unchanged. Once the process is told to stop, `/readyz` answers `503` with `stopping`; it used to keep answering `200`. `src/api/health.py` holds the four words in `NotReadyCode`.
- `HEAD /healthz` and `HEAD /readyz` are answered like `GET`. They were refused as unsigned requests.
- A missing, empty or blank `FS_SECRET_KEY` is reported as `FS_SECRET_KEY is not set`, followed by what to do about it, in the words the other templates use. It was pydantic's `Field required`.
- `FS_SECRET_KEY` must start with `fsrt_live_` or `fsrt_test_`, as before. The problem is now worded `FS_SECRET_KEY must start with fsrt_live_ or fsrt_test_`, and a key that is only the prefix is left for the SDK to refuse.
- A verified request for a path the service does not serve is answered `404 {"error":"not_found"}`, and one with a method the route does not take `405 {"error":"method_not_allowed"}` with an `Allow` header. This is unchanged.
- Startup compares the routes the service serves with the ones the business declares and logs the result as `routes_in_sync`. This is unchanged.
- A request body may be up to 10 MiB, the SDK's limit; a larger one is answered `413 {"error":"body_too_large"}`. This is unchanged and now tested.
- Add `.env.example` and this changelog.
- A problem with the settings stops the service with one line for each problem on stderr, the service's name and then a sentence such as `PORT must be a whole number from 0 to 65535`, and exit status 1. It was a pydantic traceback. An option only the SDK refuses, such as a wildcard `FS_ENVIRONMENT`, is found before the server starts and reported the same way. `problems` in `src/api/config.py` words each line, and none repeats a value.
- `FS_BACKEND` without `FS_ENVIRONMENT` is reported as `FS_BACKEND is set but FS_ENVIRONMENT is not. Set FS_ENVIRONMENT to production or to the name of a preview environment, or unset FS_BACKEND`, the sentence every template uses.
