#!/bin/bash
# Doble clic para abrir el digitalizador en macOS (o ./iniciar.command en Linux).
cd "$(dirname "$0")"
# Se usa .venv/bin/python directamente (no "activate"), así la carpeta
# sigue funcionando aunque se mueva o se copie a otro lugar.
PY="$PWD/.venv/bin/python"
if ! "$PY" -c "import digitalizador, flask" 2>/dev/null; then
  echo "Preparando el programa (sólo la primera vez o si se movió la carpeta)..."
  rm -rf .venv
  python3 -m venv .venv && "$PY" -m pip install --upgrade pip
fi
# Instala lo que falte tras una actualización (rápido si ya está todo).
"$PY" -m pip install -q --disable-pip-version-check -r requirements.txt
"$PY" -m digitalizador web --pagina interconsultas
