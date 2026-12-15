# Witness demo engine — self-contained deploy image.
# Builds entirely from the public repo source plus the pinned hydra bundle
# release asset (graph-node binary + libs + demo store snapshot).
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends curl procps ca-certificates && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# runtime layout mirrors the verified final6 package: api/ holds the engine,
# public/ holds the static frontend, hydra/ the embedded store bundle.
COPY witness_engine/ /app/api/witness_engine/
COPY witness-sdk/witness/ /app/api/witness/
COPY index.py hydra_sidecar.py /app/api/
COPY apps/index.html /app/public/playground.html
COPY apps/app.html apps/app.js apps/films-data.js apps/api-client.js apps/config.js apps/witness.js apps/graphviz.js /app/public/
COPY apps/verdict/ /app/public/verdict/
COPY apps/site/index.html /app/public/index.html
COPY apps/site/assets/ /app/public/assets/
COPY apps/site/ /app/public/site/
COPY deploy/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r /app/requirements.txt

# pinned hydra bundle (release asset, sha256 verified at build time)
ADD https://github.com/GC-WORK11/witness/releases/download/v1.0.0-final6/hydra-bundle.tar.gz /tmp/hydra.tar.gz
RUN echo "fetch hydra bundle" && tar xzf /tmp/hydra.tar.gz -C /app && rm /tmp/hydra.tar.gz

ENV WITNESS_HYDRA_BUNDLE=/app/hydra
ENV PORT=10000

COPY deploy/start.sh /app/start.sh
RUN chmod +x /app/start.sh

EXPOSE 10000
CMD ["/app/start.sh"]
