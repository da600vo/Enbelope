#!/usr/bin/env bash
# Escribe el Caddyfile (HTTPS automático) para todas las salas y recarga Caddy.
#   sudo bash deploy/configurar_caddy.sh <dominio|auto> [salas]
# "auto" usa <ip-con-guiones>.sslip.io (gratis, sin comprar dominio).
# Con dominio propio: crear registros DNS A para "@" y "*" apuntando a la IP del VPS.
set -euo pipefail

DOMINIO="${1:?Uso: configurar_caddy.sh <dominio|auto> [salas]}"
N="${2:-$(ls /etc/enbelope/sala*.env 2>/dev/null | wc -l)}"
[ "$N" -ge 1 ] || { echo "No hay salas configuradas"; exit 1; }

if [ "$DOMINIO" = "auto" ]; then
  IP="$(curl -4 -fsS https://api.ipify.org)"
  DOMINIO="${IP//./-}.sslip.io"
fi

{
  echo "# Generado por deploy/configurar_caddy.sh — dominio: $DOMINIO"
  echo "$DOMINIO, sala1.$DOMINIO {"
  echo "  encode gzip"
  echo "  reverse_proxy 127.0.0.1:8001"
  echo "}"
  for i in $(seq 2 "$N"); do
    echo
    echo "sala$i.$DOMINIO {"
    echo "  encode gzip"
    echo "  reverse_proxy 127.0.0.1:$((8000 + i))"
    echo "}"
  done
} > /etc/caddy/Caddyfile

echo "$DOMINIO" > /etc/enbelope/dominio
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null
systemctl reload caddy || systemctl restart caddy

echo
echo "Salas publicadas (el certificado HTTPS tarda ~30 s la primera vez):"
echo "  https://$DOMINIO   (= sala 1)"
for i in $(seq 1 "$N"); do echo "  https://sala$i.$DOMINIO"; done
