FROM nginx:stable-alpine@sha256:0e52bd054126cdc040b1276c0af347aeb02a41b9cfe305d6094767ac30e97949

RUN apk upgrade --no-cache

COPY config/nginx.conf /etc/nginx/nginx.conf
COPY config/nginx.ssl.conf /etc/nginx/nginx.ssl.conf
COPY client/build/ /usr/share/nginx/html/

CMD sh -c 'if [[ -e /config/use_ssl ]] && grep -q "1" /config/use_ssl; then nginx -g "daemon off;" -c /etc/nginx/nginx.ssl.conf; else nginx -g "daemon off;" -c /etc/nginx/nginx.conf; fi'
