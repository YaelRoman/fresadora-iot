#!/usr/bin/env bash
# Regenera TODO a partir de gen_panel.py: placa, esquematico, DRC/ERC, dibujos y G-code revisado.
#   ./build.sh                 # usa las constantes de gen_panel.py
#   ./build.sh --row 22.86     # (o cualquier opcion de gen_panel.py) para probar otra medida
# Variables: PCB_VENV (python con shapely+matplotlib que ve pcbnew), CTRL_PY (python de control/),
#            OUT (carpeta de la placa), JOBS (carpeta del G-code).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
PCB_VENV="${PCB_VENV:-$HOME/fresadora-pcb-venv}"
CTRL_PY="${CTRL_PY:-$HOME/fresadora-venv/bin/python}"
OUT="${OUT:-$here}"
JOBS="${JOBS:-$repo/jobs/panel}"
gen="$repo/reference/pcb_process/scripts/srm20/pcb2srm20.py"   # material del equipo: se usa donde esta, no se copia

if [ ! -x "$PCB_VENV/bin/python" ]; then
  /usr/bin/python3 -m venv --system-site-packages "$PCB_VENV"
  "$PCB_VENV/bin/pip" install -q shapely matplotlib
fi

echo "== 1. placa y esquematico"
/usr/bin/python3 "$here/gen_panel.py" --out "$OUT" "$@"

echo "== 2. ERC y DRC (con paridad placa-esquematico)"
kicad-cli sch erc --severity-all --exit-code-violations -o "$OUT/panel_erc.rpt" "$OUT/panel.kicad_sch"
kicad-cli pcb drc --severity-all --schematic-parity --exit-code-violations -o "$OUT/panel_drc.rpt" "$OUT/panel.kicad_pcb"

echo "== 3. dibujos"
mkdir -p "$OUT/export"
kicad-cli pcb export svg --mode-single -l B.Cu,Edge.Cuts --mirror --black-and-white --page-size-mode 2 \
  --exclude-drawing-sheet -o "$OUT/export/panel_cobre_espejo.svg" "$OUT/panel.kicad_pcb" >/dev/null
kicad-cli pcb export svg --mode-single -l B.Cu,F.Fab,Edge.Cuts --page-size-mode 2 \
  --exclude-drawing-sheet -o "$OUT/export/panel_montaje.svg" "$OUT/panel.kicad_pcb" >/dev/null
kicad-cli sch export svg --exclude-drawing-sheet -o "$OUT/export" "$OUT/panel.kicad_sch" >/dev/null
mv -f "$OUT/export/panel.svg" "$OUT/export/panel_esquematico.svg"

echo "== 4. G-code (pcb2srm20.py)"
mkdir -p "$JOBS"
rm -f "$JOBS"/panel_*.nc "$JOBS"/panel_preview.png
"$PCB_VENV/bin/python" "$gen" "$OUT/panel.kicad_pcb" "$JOBS"

echo "== 5. revision con control/fresadora/gcode.py"
fail=0
for f in "$JOBS"/panel_*.nc; do
  printf '%s: ' "$(basename "$f")"
  (cd "$repo/control" && "$CTRL_PY" -c "
from fresadora import gcode; import sys
c = gcode.check(open(sys.argv[1], 'rb').read())
print(c.ok, c.reason, c.min_mm, c.max_mm, round(c.seconds))
sys.exit(0 if c.ok else 1)" "$f") || fail=1
done
[ "$fail" = 0 ] && echo "TODO BIEN" || { echo "HAY ARCHIVOS RECHAZADOS"; exit 1; }
