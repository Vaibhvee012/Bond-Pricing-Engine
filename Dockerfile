FROM python:3.12.8-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements-dev.txt pyproject.toml ./
RUN python -m pip install --no-cache-dir -r requirements-dev.txt

COPY . .
RUN python -m pip install --no-cache-dir --no-deps --no-build-isolation .

CMD ["python", "-m", "bondengine", "demo"]
