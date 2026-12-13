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
RUN apk upgrade --no-cache \
    && apk add --no-cache openssl
COPY nginx.principal.conf /etc/nginx/nginx.conf
COPY nginx.sitio.conf.template /etc/nginx/templates/default.conf.template
COPY nginx.aplicacion.conf /etc/nginx/snippets/aplicacion.conf
COPY --chmod=755 certificado.sh /docker-entrypoint.d/15-certificado.sh
COPY --from=construccion /app/dist /usr/share/nginx/html
# Sin privilegios: nginx corre como el usuario "nginx" y escucha en puertos altos.
RUN mkdir -p /etc/nginx/certs \
    && chown -R nginx:nginx /etc/nginx/conf.d /etc/nginx/certs /var/cache/nginx
USER nginx
EXPOSE 8080 8443
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/salud-web"]
