#!/usr/bin/env bash
# Remove lançador, entrada de menu e ícone (não apaga chips salvos em ~/Simulações/fluxo).
rm -f "$HOME/.local/bin/fluxo-studio" "$HOME/.local/share/applications/fluxo-studio.desktop" \
      "$HOME/.local/share/icons/hicolor/scalable/apps/fluxo-studio.svg"
echo "FLUXO-Studio removido do menu. A pasta do programa e os chips salvos ficaram intactos."
