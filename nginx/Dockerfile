FROM nginx:1.28-alpine

# Image gồm cả cấu hình: sửa default.conf.template thì dựng lại image (docker compose up -d --build nginx).
COPY default.conf.template /etc/nginx/templates/default.conf.template

# Giá trị mặc định; docker-compose.yml ghi đè bằng biến môi trường cùng tên trong .env.
# Filter để envsubst chỉ thay ba biến này, các $biến của nginx (như $remote_addr) giữ nguyên.
ENV AUTH_RPS=5 \
    AI_RPS=10 \
    FILE_RPS=20 \
    NGINX_ENVSUBST_FILTER="^(AUTH_RPS|AI_RPS|FILE_RPS)$"

EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=3 \
  CMD wget -q --spider http://127.0.0.1/nginx-health || exit 1
