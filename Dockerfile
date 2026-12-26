FROM python:3.14-slim AS wheels
WORKDIR /build
RUN apt-get update && apt-get install -y --no-install-recommends build-essential libjpeg62-turbo-dev zlib1g-dev libtiff-dev \
    && rm -rf /var/lib/apt/lists/*
RUN apt-get update && apt-get install -y --no-install-recommends libfreetype-dev \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt requirements-dev.txt ./
RUN python -m pip wheel --disable-pip-version-check --wheel-dir=/wheelhouse -r requirements.txt \
    && sha256sum /wheelhouse/pillow-*.whl > pillow-wheel.sha256

FROM python:3.14-slim AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 INVOICE_DATA=/var/invoice
WORKDIR /project
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-por tesseract-ocr-eng tesseract-ocr-osd libjpeg62-turbo libtiff6 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 reviewer \
    && mkdir /var/invoice && chown reviewer:reviewer /var/invoice
RUN --mount=type=bind,from=wheels,source=/wheelhouse,target=/wheelhouse \
    python -m pip install --no-index /wheelhouse/*.whl && python -m pip check
COPY --from=wheels /build/pillow-wheel.sha256 /build-provenance/
COPY --from=wheels /build/requirements.txt /build-provenance/
COPY invoice invoice
COPY reports reports
USER reviewer
EXPOSE 8095
CMD ["python","-m","uvicorn","invoice.api:create_app","--factory","--host","0.0.0.0","--port","8095","--no-access-log"]

FROM runtime AS checks
USER root
COPY tests tests
COPY requirements.txt requirements-dev.txt ./
RUN python -m pip install --disable-pip-version-check pytest==9.2.0 httpx==0.29.0 pip-audit==2.10.1 \
    && python -m pip check
USER reviewer
CMD ["python","-m","pytest","-q","-p","no:cacheprovider"]
