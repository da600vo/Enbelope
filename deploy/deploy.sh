#!/usr/bin/env bash
# Actualiza el código y reinicia todas las salas. Lo ejecuta GitHub Actions por SSH (usuario enbelope)
# o se puede correr a mano en el VPS:  sudo -u enbelope bash /opt/enbelope/deploy/deploy.sh
set -euo pipefail
# Todo va dentro de { }: bash lo lee completo antes de que git reset reemplace este archivo.
{
cd /opt/enbelope

echo "→ Bajando main"
git fetch --quiet origin main
git reset --quiet --hard origin/main
echo "  $(git log -1 --format='%h %s')"

echo "→ Dependencias"
.venv/bin/pip install --quiet --disable-pip-version-check -r api/requirements.txt

echo "→ Reiniciando salas"
sudo /usr/bin/systemctl restart enbelope.target

echo "→ Verificando"
fallo=0
for env in /etc/enbelope/sala*.env; do
  sala="$(basename "$env" .env)"
  puerto="$(grep '^PUERTO=' "$env" | cut -d= -f2)"
  ok=0
  for _ in $(seq 1 40); do
    if curl -fsS -o /dev/null "http://127.0.0.1:$puerto/demo"; then ok=1; break; fi
    sleep 1
  done
  if [ "$ok" = 1 ]; then echo "  ✔ $sala (:$puerto)"; else echo "  ✘ $sala (:$puerto) no responde"; fallo=1; fi
done

if [ "$fallo" = 1 ]; then
  echo "Alguna sala falló. Logs: journalctl -u 'enbelope@*' -n 80 --no-pager"
  exit 1
fi
echo "Deploy OK"
exit 0
}
