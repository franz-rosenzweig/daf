# Calibre by itself, for Daf's work on the Calibre library: calibrewrite.py and the modules that use
# its runner start calibre-debug and ebook-convert here with `docker exec -i -u abc …`. There's no
# web app and nothing listens. The container mounts the library at /calibre-library and a folder of
# Daf's at /config (Calibre's settings in /config/.daf-calibre, the editor's working copies in
# /config/.daf-edit) and just stays up (`sleep infinity`, with `init: true` in compose).
#
#   docker build -t daf-calibre:9.1.0 tools/calibre            (or --build-arg CALIBRE=<version>)
#
# The user `abc` has the uid of whoever owns the library on the host (UID/GID, default 1000).
FROM ubuntu:24.04
ARG CALIBRE=9.1.0
ARG UID=1000
ARG GID=1000
ENV DEBIAN_FRONTEND=noninteractive LANG=en_US.UTF-8 LANGUAGE=en_US.UTF-8 LC_ALL=en_US.UTF-8 \
    QT_QPA_PLATFORM=offscreen HOME=/config/home PATH=/app/calibre:$PATH
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates wget xz-utils locales tzdata \
      libegl1 libopengl0 libgl1 libglx0 libgbm1 libxshmfence1 libdbus-1-3 libnss3 libasound2t64 \
      libfontconfig1 libfreetype6 libxkbcommon0 libxkbcommon-x11-0 libxkbfile1 libxcb-cursor0 libxcb-xinerama0 \
      libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-shape0 \
      libxcomposite1 libxdamage1 libxrandr2 libxtst6 libxi6 \
      fonts-dejavu-core fonts-liberation \
 && sed -i 's/^# *en_US.UTF-8/en_US.UTF-8/' /etc/locale.gen && locale-gen \
 && mkdir -p /app/calibre \
 && wget -nv -O- "https://download.calibre-ebook.com/${CALIBRE}/calibre-${CALIBRE}-x86_64.txz" | tar -xJ -C /app/calibre \
 && rm -rf /var/lib/apt/lists/* /tmp/*
RUN (userdel -r ubuntu 2>/dev/null || true) \
 && (getent group "$GID" >/dev/null || groupadd -g "$GID" abc) \
 && useradd -u "$UID" -g "$GID" -M -d /config/home -s /usr/sbin/nologin abc
CMD ["sleep", "infinity"]
