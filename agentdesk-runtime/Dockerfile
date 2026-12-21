FROM node:22-trixie-slim AS build
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends git cmake ninja-build build-essential ca-certificates && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch b5124 https://github.com/ggml-org/llama.cpp.git /llama && cmake -S /llama -B /llama/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF -DGGML_OPENMP=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=ON -DLLAMA_BUILD_SERVER=OFF && cmake --build /llama/build --target llama-cli -j2
FROM node:22-trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends git gh python3 ca-certificates curl bsdutils util-linux procps openssh-client build-essential clang cmake ninja-build && rm -rf /var/lib/apt/lists/*
COPY --from=build /llama/build/bin/llama-cli /usr/local/bin/llama-cli
COPY --from=build /llama/LICENSE /usr/share/doc/llama.cpp/LICENSE
RUN npm install -g --no-audit --no-fund @openai/codex @google/gemini-cli && npm cache clean --force
RUN mkdir -p /opt/agentdesk /root /tmp && chmod 1777 /tmp && python3 --version && git --version && node --version && codex --version && gemini --version && gh --version && script --version && llama-cli --version
RUN printf '#!/bin/sh\nexec /opt/agentdesk/browser "$@"\n' > /usr/local/bin/xdg-open && chmod 755 /usr/local/bin/xdg-open
RUN rm -rf /root/.npm /root/.cache /usr/share/man /usr/share/doc/*/examples /var/cache/apt/*
