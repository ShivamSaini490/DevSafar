
# Stage 1: Build React frontend
FROM node:24-bookworm-slim AS builder

WORKDIR /app

COPY package.json package-lock.json .npmrc ./
RUN npm ci

COPY . .

ENV VITE_API_BASE_URL=""

RUN npm run build

# Stage 2: Serve frontend with Nginx
FROM nginx:stable-alpine

# Install and update trusted CA certificates
RUN apk add --no-cache ca-certificates \
    && update-ca-certificates

RUN rm -f /etc/nginx/conf.d/default.conf

COPY nginx.conf /etc/nginx/conf.d/default.conf

COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
