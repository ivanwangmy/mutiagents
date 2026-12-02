FROM debian:bookworm-slim

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        libreoffice-impress \
        libreoffice-math \
        poppler-utils \
        fonts-dejavu \
        fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 1000 --create-home renderer

COPY render.sh /usr/local/bin/render-presentation
RUN chmod 0555 /usr/local/bin/render-presentation

USER 1000:1000
ENV HOME=/tmp
ENTRYPOINT ["/usr/local/bin/render-presentation"]
