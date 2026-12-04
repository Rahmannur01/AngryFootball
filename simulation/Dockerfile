FROM node:22-alpine

WORKDIR /app

COPY simulation/package.json simulation/package-lock.json ./
RUN npm ci --omit=dev

COPY simulation/src ./src
COPY public/game/bus_constructor/scenes_data.json ./data/scenes_data.json
COPY public/game/bus_constructor/Player_ragdoll.json ./data/Player_ragdoll.json

ENV HOST=0.0.0.0
ENV PORT=3000
ENV GAME_DATA_DIR=/app/data

EXPOSE 3000

CMD ["npm", "start"]
