FROM nginx:stable-alpine@sha256:3bc3836dc0be3b811f238210360bf8e7ca8a2d0effdae46160bf1f3578710051

RUN apk upgrade --no-cache

COPY config/nginx.conf /etc/nginx/nginx.conf
COPY config/nginx.ssl.conf /etc/nginx/nginx.ssl.conf
COPY client/build/ /usr/share/nginx/html/

CMD sh -c 'if [[ -e /config/use_ssl ]] && grep -q "1" /config/use_ssl; then nginx -g "daemon off;" -c /etc/nginx/nginx.ssl.conf; else nginx -g "daemon off;" -c /etc/nginx/nginx.conf; fi'
