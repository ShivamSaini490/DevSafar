
# Stage 1: Build React frontend
FROM node:24-bookworm-slim AS builder

WORKDIR /app

# Install dependencies
COPY package.json package-lock.json .npmrc ./
RUN npm ci

# Copy frontend source code
COPY . .

# Use same-origin API requests
ENV VITE_API_BASE_URL=""

# Create production build
RUN npm run build

# Stage 2: Serve frontend with Nginx
FROM nginx:stable-alpine

# Remove default Nginx configuration
RUN rm -f /etc/nginx/conf.d/default.conf

# Copy custom Nginx configuration
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Copy production frontend build
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
