#!/usr/bin/env bash
# Publica las salas con el Nginx que YA existe en el VPS (convive con otros sitios, p. ej. prestige-motors).
#   sudo bash deploy/configurar_nginx.sh [dominio|auto] [salas]
#
# - Solo crea/edita SU archivo: /etc/nginx/sites-available/zz-enbelope (+ enlace en sites-enabled).
#   El prefijo "zz-" hace que se cargue DESPUÉS de los otros sitios: el sitio por defecto del puerto 80 no cambia.
# - Responde solo a <dominio> y salaN.<dominio>. Cualquier otro nombre o la IP siguen yendo a los sitios de siempre.
# - HTTPS con Let's Encrypt en modo webroot: certbot no toca ningún archivo de Nginx.
# - Antes de cada recarga valida con `nginx -t`; si falla, restaura el estado anterior y no recarga.
set -euo pipefail

DOMINIO="${1:-auto}"
N="${2:-$(ls /etc/enbelope/sala*.env 2>/dev/null | wc -l)}"
[ "$N" -ge 1 ] || { echo "No hay salas configuradas en /etc/enbelope"; exit 1; }
[ "$(id -u)" = 0 ] || { echo "Córrelo como root"; exit 1; }

if [ "$DOMINIO" = "auto" ]; then
  IP="$(curl -4 -fsS https://api.ipify.org)"
  DOMINIO="${IP//./-}.sslip.io"
fi

SITIO=/etc/nginx/sites-available/zz-enbelope
ENLACE=/etc/nginx/sites-enabled/zz-enbelope
ACME=/var/www/acme-enbelope
CERT=enbelope
RESPALDO="$(mktemp)"

NOMBRES="$DOMINIO"
for i in $(seq 1 "$N"); do NOMBRES="$NOMBRES sala$i.$DOMINIO"; done

# Estado de los otros sitios antes de tocar nada (para comprobar después que siguen igual).
antes_ip="$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1/ || true)"

echo "━━ Caddy fuera (no puede convivir con Nginx en los puertos 80/443)"
systemctl disable --now caddy 2>/dev/null || true

echo "━━ Certbot"
command -v certbot >/dev/null || { apt-get update -q; DEBIAN_FRONTEND=noninteractive apt-get install -y -q certbot; }
mkdir -p "$ACME"

[ -f "$SITIO" ] && cp "$SITIO" "$RESPALDO" || : > "$RESPALDO"

aplicar() {  # escribe el sitio, valida y recarga; si nginx -t falla, restaura y aborta
  printf '%s\n' "$1" > "$SITIO"
  ln -sf "$SITIO" "$ENLACE"
  if ! nginx -t 2>/tmp/nginx-t.log; then
    echo "✘ nginx -t falló; se restaura el estado anterior:"; cat /tmp/nginx-t.log
    if [ -s "$RESPALDO" ]; then cp "$RESPALDO" "$SITIO"; else rm -f "$SITIO" "$ENLACE"; fi
    nginx -t >/dev/null 2>&1 && systemctl reload nginx
    exit 1
  fi
  systemctl reload nginx
}

bloque_http() {
  cat <<EOF
# enbelope — generado por deploy/configurar_nginx.sh ($DOMINIO, $N salas). No editar a mano.
server {
    listen 80;
    server_name $NOMBRES;
    location /.well-known/acme-challenge/ { root $ACME; }
    location / { $1 }
}
EOF
}

echo "━━ Fase 1: HTTP para validar el dominio"
if [ ! -f "/etc/letsencrypt/live/$CERT/fullchain.pem" ]; then
  aplicar "$(bloque_http 'return 404;')"
fi

echo "━━ Certificado HTTPS ($(echo "$NOMBRES" | wc -w) nombres)"
args=()
for nombre in $NOMBRES; do args+=(-d "$nombre"); done
certbot certonly --webroot -w "$ACME" --cert-name "$CERT" "${args[@]}" \
  --non-interactive --agree-tos --register-unsafely-without-email --keep-until-expiring --expand \
  --deploy-hook "systemctl reload nginx"

echo "━━ Fase 2: HTTPS hacia las salas"
proxy() {
  cat <<EOF
    location / {
        proxy_pass http://127.0.0.1:$1;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 60s;
    }
EOF
}
tls() {
  cat <<EOF
    listen 443 ssl http2;
    ssl_certificate /etc/letsencrypt/live/$CERT/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/$CERT/privkey.pem;
    gzip on;
    gzip_types text/css application/javascript application/json image/svg+xml;
EOF
}
conf="$(bloque_http 'return 301 https://$host$request_uri;')"
conf+=$'\n\n'"server {"$'\n'"$(tls)"$'\n'"    server_name $DOMINIO sala1.$DOMINIO;"$'\n'"$(proxy 8001)"$'\n'"}"
for i in $(seq 2 "$N"); do
  conf+=$'\n\n'"server {"$'\n'"$(tls)"$'\n'"    server_name sala$i.$DOMINIO;"$'\n'"$(proxy $((8000 + i)))"$'\n'"}"
done
aplicar "$conf"

echo "$DOMINIO" > /etc/enbelope/dominio
rm -f "$RESPALDO"

despues_ip="$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1/ || true)"
echo
if [ "$antes_ip" = "$despues_ip" ]; then
  echo "✔ Los otros sitios siguen igual (http://<IP>/ respondía $antes_ip y sigue respondiendo $despues_ip)"
else
  echo "⚠ http://<IP>/ respondía $antes_ip y ahora $despues_ip — revisar"
fi
echo
echo "Salas publicadas:"
echo "  https://$DOMINIO   (landing + selector)"
for i in $(seq 1 "$N"); do echo "  https://sala$i.$DOMINIO"; done
