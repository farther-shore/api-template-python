FROM python:3.14-slim AS build

WORKDIR /src
RUN python -m venv /venv

COPY pyproject.toml README.md ./
COPY src ./src
RUN /venv/bin/pip install --no-cache-dir --disable-pip-version-check .

FROM python:3.14-slim

ENV PATH=/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY --from=build /venv /venv

USER 65532:65532
EXPOSE 3000
CMD ["python", "-m", "api"]
