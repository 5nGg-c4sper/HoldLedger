FROM node:22-alpine AS build

ARG NPM_REGISTRY=https://registry.npmmirror.com

RUN npm install --global pnpm@11.25.0 --registry=${NPM_REGISTRY}
WORKDIR /app

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile --registry=${NPM_REGISTRY}

COPY . .
RUN pnpm build

FROM nginx:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

