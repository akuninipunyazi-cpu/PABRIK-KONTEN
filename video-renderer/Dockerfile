FROM node:22-bookworm-slim

ENV NODE_ENV=production
WORKDIR /renderer

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg chromium libnss3 libatk1.0-0 libatk-bridge2.0-0 libx11-xcb1 libxcomposite1 \
    libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2 libpangocairo-1.0-0 \
    libpango-1.0-0 libcairo2 libcups2 libxss1 libgtk-3-0 libdrm2 libxshmfence1 \
    fonts-dejavu-core fonts-liberation ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY package.json ./
RUN npm install --omit=dev
RUN npx remotion browser ensure
COPY src ./src
COPY server.mjs ./server.mjs

EXPOSE 8080
CMD ["npm", "start"]
