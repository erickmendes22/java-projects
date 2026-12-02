FROM node:22-trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends git gh python3 ca-certificates curl bsdutils util-linux procps openssh-client && rm -rf /var/lib/apt/lists/*
RUN npm install -g --no-audit --no-fund @openai/codex @google/gemini-cli && npm cache clean --force
RUN mkdir -p /opt/agentdesk /root /tmp && chmod 1777 /tmp && python3 --version && git --version && node --version && codex --version && gemini --version && gh --version && script --version
RUN printf '#!/bin/sh\nexec /opt/agentdesk/browser "$@"\n' > /usr/local/bin/xdg-open && chmod 755 /usr/local/bin/xdg-open
RUN rm -rf /root/.npm /root/.cache /usr/share/man /usr/share/doc/*/examples /var/cache/apt/*
