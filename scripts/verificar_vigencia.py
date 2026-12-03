#!/usr/bin/env python3
"""
Verifica si el visor ya tiene el mes que corresponde.

Regla: a partir del día de corte (por defecto, el 12) de cada mes, el visor
debería contener el mes anterior. Si no, deja `atrasado=true` en GITHUB_OUTPUT
para que el flujo abra un aviso (issue) en el repositorio.
"""
import json
import os
import sys
from datetime import date
from pathlib import Path

MESES = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]

raiz = Path(__file__).resolve().parents[1]
datos = json.loads((raiz / "docs" / "data.json").read_text(encoding="utf-8"))
ultimo = datos["meta"]["ultimo_periodo"]          # 'AAAA-MM'

hoy = date.today()
a, m = (hoy.year, hoy.month - 1) if hoy.month > 1 else (hoy.year - 1, 12)
esperado = f"{a}-{m:02d}"
atrasado = ultimo < esperado

ua, um = map(int, ultimo.split("-"))
titulo = f"Actualizar visor GMM: falta {MESES[m]} {a}"
cuerpo = (f"El visor tiene información hasta **{MESES[um]} {ua}** y ya debería incluir "
          f"**{MESES[m]} {a}**.\n\n"
          "Para actualizar:\n"
          "1. Abrir el notebook `notebooks/GMM_visor_colab.ipynb` en Colab y seguir los pasos, **o**\n"
          "2. Subir el CSV del mes a `data/raw/` con el nombre `gmm_AAAA_MM.csv` "
          "(Add file → Upload files). El visor se regenera solo.\n")

print(f"Último periodo en el visor: {ultimo} | esperado: {esperado} | atrasado: {atrasado}")
salida = os.environ.get("GITHUB_OUTPUT")
if salida:
    with open(salida, "a", encoding="utf-8") as f:
        f.write(f"atrasado={'true' if atrasado else 'false'}\n")
        f.write(f"titulo={titulo}\n")
        f.write("cuerpo<<FIN\n" + cuerpo + "FIN\n")
sys.exit(0)
