#!/usr/bin/env bash
# Instala o FLUXO-Studio para o usuário atual (sem root):
#   ambiente .venv (herda PySide6/NumPy/SciPy/matplotlib do sistema; acrescenta shapely),
#   lançador ~/.local/bin/fluxo-studio, entrada de menu e ícone.
# O lançador aponta para ESTE diretório: mover a pasta exige reinstalar.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="${PYTHON:-python3}"
if [ ! -x "$DIR/.venv/bin/python" ]; then
  "$PY" -m venv --system-site-packages "$DIR/.venv"
fi
"$DIR/.venv/bin/python" -m pip install -q "shapely==2.1.2"
# GPU (opcional): transporte de corante do nível N1 ~1000× mais rápido com CuPy
if command -v nvidia-smi >/dev/null 2>&1 && ! "$DIR/.venv/bin/python" -c "import cupy" 2>/dev/null; then
  echo "GPU NVIDIA encontrada: instalando CuPy (CUDA 13) para o nível N1…"
  "$DIR/.venv/bin/python" -m pip install -q "cupy-cuda13x[ctk]==14.1.1" || echo "CuPy não instalou: o N1 roda na CPU (mais lento)."
fi
"$DIR/.venv/bin/python" -c "import PySide6, numpy, scipy, matplotlib, shapely" || {
  echo "Faltam dependências do sistema: PySide6, numpy, scipy, matplotlib (pip install --user ...)"; exit 1; }
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/scalable/apps"
cat > "$HOME/.local/bin/fluxo-studio" <<LAUNCH
#!/usr/bin/env bash
export PYTHONPATH="$DIR\${PYTHONPATH:+:\$PYTHONPATH}"
exec "$DIR/.venv/bin/python" -m fluxo_studio "\$@"
LAUNCH
chmod +x "$HOME/.local/bin/fluxo-studio"
cp "$DIR/recursos/fluxo-studio.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/fluxo-studio.svg"
cat > "$HOME/.local/share/applications/fluxo-studio.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=FLUXO-Studio
GenericName=Simulador de microfluídica
Comment=Projeto, fabricação e simulação de chips microfluídicos — Phareon
Exec=$HOME/.local/bin/fluxo-studio %f
Icon=fluxo-studio
Terminal=false
Categories=Science;Engineering;Education;
MimeType=application/x-fluxo-studio;
StartupWMClass=fluxo-studio
DESK
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
mkdir -p "$HOME/Simulações/fluxo"
echo "FLUXO-Studio instalado: rode 'fluxo-studio' ou procure no menu."
echo "Validação física: fluxo-studio --validar"
