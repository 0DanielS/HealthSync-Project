# Etapa 1: construcción de la SPA
FROM node:24-alpine AS construccion
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# Etapa 2: nginx
FROM nginx:1.30-alpine
# Parches de seguridad de Alpine publicados después de la imagen base.
RUN apk upgrade --no-cache
COPY nginx.principal.conf /etc/nginx/nginx.conf
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY nginx.aplicacion.conf /etc/nginx/snippets/aplicacion.conf
COPY --from=construccion /app/dist /usr/share/nginx/html
# Sin privilegios: nginx corre como el usuario "nginx" y escucha en un puerto alto.
RUN chown -R nginx:nginx /etc/nginx/conf.d /var/cache/nginx
USER nginx
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/salud-web"]
