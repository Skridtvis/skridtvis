# The hands in one plain container.
#   bash context.sh /tmp/building && docker build -t building /tmp/building
#   docker run --rm -p 8080:8080 -v drafts:/data building
FROM python:3.14-slim AS parts
# The LDraw parts library, for the pictures. The address always gives the newest release; the sum is the one tested
# (update of 2026-11-09). When LDraw has moved on, the build stops here: look at the new one, then pass its sum.
ARG LDRAW_SHA256=5aa29ab0e89f8956922eb3ccee8bdc98b99c1b51f2766ca3419315b9ad210241
RUN apt-get update && apt-get install -y --no-install-recommends curl unzip ca-certificates \
 && curl -fsSL -o /tmp/complete.zip https://library.ldraw.org/library/updates/complete.zip \
 && echo "$LDRAW_SHA256  /tmp/complete.zip" | sha256sum -c - \
 && unzip -q /tmp/complete.zip -d /opt \
 && rm -rf /opt/ldraw/models /opt/ldraw/parts/textures /opt/ldraw/*.zip /opt/ldraw/*.exe

FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 LDRAW_DIR=/opt/ldraw KIT_CACHE=/opt/pictures \
    MCP_HOST=0.0.0.0 PORT=8080 MCP_STORE=folder:/data/drafts
COPY --from=parts /opt/ldraw /opt/ldraw
WORKDIR /srv
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && pip check
COPY . .
# Compile the renderer and make the shapes of the common parts; the compiler comes and goes in this layer.
# Then one warm-up, as a worker does it: an image whose engine does not run is not finished.
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev \
 && python -m pictures.prepare \
 && apt-get purge -y gcc libc6-dev && apt-get autoremove -y && rm -rf /var/lib/apt/lists/* \
 && python -c "from server import jobs; jobs.warm_up()" \
 && useradd --system --no-create-home server && mkdir -p /data && chown -R server /data /opt/pictures
# The base image comes without Python's compiled files, and nothing writes them later: compile everything once, here,
# or every start of a worker does it again.
RUN python -m compileall -q -j 0 /usr/local/lib/python3.14 /srv || true
USER server
EXPOSE 8080
# Drafts are in /data: give it a volume, or they end with the container.
# MCP_ALLOWED_HOSTS must name the public address (or be *), otherwise only localhost is let in.
CMD ["python", "-m", "server"]
