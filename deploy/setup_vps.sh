#!/usr/bin/env bash
# Instalación inicial del VPS (Ubuntu). Se corre UNA vez como root; es seguro volver a correrlo.
#
#   curl -fsSL https://raw.githubusercontent.com/da600vo/BeloHackaton/main/deploy/setup_vps.sh | bash -s -- auto 4
#
# Argumentos: <dominio|auto> [salas=4]. "auto" = <ip>.sslip.io (HTTPS gratis sin comprar dominio).
# Deja: PostgreSQL con una base por sala, la app en /opt/enbelope corriendo como servicio, Caddy con HTTPS,
# y una llave SSH (solo-deploy) para GitHub Actions.
set -euo pipefail

DOMINIO="${1:-auto}"
N="${2:-4}"
REPO="https://github.com/da600vo/BeloHackaton.git"
APP=/opt/enbelope
ETC=/etc/enbelope

[ "$(id -u)" = 0 ] || { echo "Córrelo como root"; exit 1; }
export DEBIAN_FRONTEND=noninteractive

echo "━━ 1/7 Paquetes"
apt-get update -q
apt-get install -y -q git curl openssl python3-venv python3-pip postgresql \
  debian-keyring debian-archive-keyring apt-transport-https gnupg
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q
  apt-get install -y -q caddy
fi

echo "━━ 2/7 Usuario y código"
id enbelope >/dev/null 2>&1 || useradd --system --create-home --shell /bin/bash enbelope
if [ ! -d "$APP/.git" ]; then git clone -q "$REPO" "$APP"; fi
chown -R enbelope:enbelope "$APP"
sudo -u enbelope git -C "$APP" pull -q --ff-only || true
[ -x "$APP/.venv/bin/python" ] || sudo -u enbelope python3 -m venv "$APP/.venv"
sudo -u enbelope "$APP/.venv/bin/pip" install -q --disable-pip-version-check --upgrade pip
sudo -u enbelope "$APP/.venv/bin/pip" install -q --disable-pip-version-check -r "$APP/api/requirements.txt"

echo "━━ 3/7 PostgreSQL ($N bases)"
mkdir -p "$ETC"
[ -f "$ETC/db_password" ] || openssl rand -hex 24 > "$ETC/db_password"
PW="$(cat "$ETC/db_password")"
if sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='enbelope'" | grep -q 1; then
  sudo -u postgres psql -q -c "ALTER USER enbelope WITH PASSWORD '$PW'"
else
  sudo -u postgres psql -q -c "CREATE USER enbelope WITH PASSWORD '$PW'"
fi
for i in $(seq 1 "$N"); do
  sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='enbelope_$i'" | grep -q 1 \
    || sudo -u postgres createdb -O enbelope "enbelope_$i"
  cat > "$ETC/sala$i.env" <<EOF
DATABASE_URL=postgresql://enbelope:$PW@127.0.0.1:5432/enbelope_$i
PUERTO=$((8000 + i))
EOF
done

echo "━━ 4/7 Configuración común"
if [ ! -f "$ETC/comun.env" ]; then
  cat > "$ETC/comun.env" <<'EOF'
DEMO_MODE=true
CORS_ORIGINS=*
TASAS_MODO=vivas
# Pega aquí la clave para que el asistente use Claude (vacío = respuestas armadas, sin IA):
ANTHROPIC_API_KEY=
# Límites del asistente (por sala). Por IP es generoso: en el evento muchos comparten el mismo wifi.
ASISTENTE_POR_IP_MIN=30
ASISTENTE_POR_IP_HORA=300
IA_MAX_POR_MINUTO=20
IA_MAX_POR_DIA=800
EOF
fi
chown -R root:enbelope "$ETC"
chmod 750 "$ETC"
chmod 640 "$ETC"/*

echo "━━ 5/7 Servicios"
cp "$APP/deploy/enbelope@.service" "$APP/deploy/enbelope.target" /etc/systemd/system/
systemctl daemon-reload
for i in $(seq 1 "$N"); do systemctl enable -q "enbelope@sala$i"; done
systemctl enable -q enbelope.target
systemctl restart enbelope.target
cat > /etc/sudoers.d/enbelope <<'EOF'
enbelope ALL=(root) NOPASSWD: /usr/bin/systemctl restart enbelope.target, /bin/systemctl restart enbelope.target
EOF
chmod 440 /etc/sudoers.d/enbelope
visudo -cq

echo "━━ 6/7 Firewall y HTTPS"
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow OpenSSH >/dev/null; ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null
fi
bash "$APP/deploy/configurar_caddy.sh" "$DOMINIO" "$N"

echo "━━ 7/7 Llave de deploy para GitHub Actions"
HOME_E="$(getent passwd enbelope | cut -d: -f6)"
mkdir -p "$HOME_E/.ssh"
if [ ! -f "$ETC/gha_deploy" ]; then
  ssh-keygen -q -t ed25519 -N "" -C "github-actions-deploy" -f "$ETC/gha_deploy"
fi
# La llave SOLO puede ejecutar el deploy (sin shell, sin túneles).
echo "command=\"bash $APP/deploy/deploy.sh\",no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty $(cat "$ETC/gha_deploy.pub")" \
  > "$HOME_E/.ssh/authorized_keys"
chown -R enbelope:enbelope "$HOME_E/.ssh"
chmod 700 "$HOME_E/.ssh"; chmod 600 "$HOME_E/.ssh/authorized_keys"
chmod 600 "$ETC/gha_deploy"; chown root:root "$ETC/gha_deploy"

sleep 3
echo
echo "Estado de las salas:"
for i in $(seq 1 "$N"); do echo "  sala$i: $(systemctl is-active "enbelope@sala$i")"; done
echo
echo "Listo. Para el deploy automático, crea en GitHub (Settings → Secrets and variables → Actions):"
echo "  VPS_HOST     = $(curl -4 -fsS https://api.ipify.org || echo '<IP del VPS>')"
echo "  VPS_SSH_KEY  = el contenido de:  cat $ETC/gha_deploy"
