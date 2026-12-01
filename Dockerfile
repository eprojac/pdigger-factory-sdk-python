# The SDK in a small image, to try it without installing Python packages:
#   docker build -t pdigger-factory-sdk-python .
#   docker run --rm -e PDIGGER_FACTORY_URL=http://192.0.2.20:8120 pdigger-factory-sdk-python   # the unit's IP:
#                                                       .local names do not resolve inside a container
#   docker run --rm pdigger-factory-sdk-python python examples/quickstart_replay.py    # needs internet access
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PIP_ROOT_USER_ACTION=ignore
WORKDIR /src
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY src ./src
RUN pip wheel --wheel-dir /wheels .

FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 \
    PIP_ROOT_USER_ACTION=ignore
COPY --from=build /wheels /wheels
RUN pip install /wheels/*.whl && rm -rf /wheels && useradd --create-home --uid 10001 app
WORKDIR /app
COPY examples ./examples
USER app
CMD ["python", "examples/quickstart_live.py"]
