#!/usr/bin/env python3
"""
Visor Grupo Mundo Maya — procesamiento de datos y generación del HTML.

Lee todos los CSV de data/raw/, los consolida (si un mismo hotel-día aparece en
varios archivos, gana el archivo más reciente por nombre), valida la calidad,
calcula agregados mensuales y escribe:

  data/processed/gmm_consolidado.csv   base limpia, UTF-8
  data/processed/calidad.csv           hallazgos de calidad
  docs/data.json                       datos para el visor
  docs/index.html                      visor autocontenido (GitHub Pages)

Uso:
  python scripts/procesar.py                 # desde la raíz del repo
  python scripts/procesar.py --raiz /ruta    # otra ubicación
"""
from __future__ import annotations

import argparse
import calendar
import json
import sys
import unicodedata
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pandas as pd

# ----------------------------------------------------------------------------
# Esquema
# ----------------------------------------------------------------------------
MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}
MESES_NOMBRE = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
                "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]

# encabezado normalizado (minúsculas, sin acentos, espacios simples) -> nombre interno
COLUMNAS = {
    "estado": "estado",
    "clave": "clave",
    "hotel": "hotel",
    "dia": "dia",
    "mes": "mes",
    "ano": "anio",
    "anio": "anio",
    "cuartos disponibles": "disp",
    "cuartos ocupados totales": "ocu",
    "cuartos ocupados residentes": "ocu_res",
    "cuartos ocupados extranjeros": "ocu_ext",
    "llegada de turistas residentes": "lle_res",
    "llegada de turistas extranjeros": "lle_ext",
    "turista noche residente": "tn_res",
    "turista noche extranjero": "tn_ext",
}
NUMERICAS = ["disp", "ocu", "ocu_res", "ocu_ext", "lle_res", "lle_ext", "tn_res", "tn_ext"]
LLAVE = ["clave", "anio", "mes_num", "dia"]


def normaliza(texto: str) -> str:
    t = unicodedata.normalize("NFKD", str(texto))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(t.lower().split())


def lee_csv(ruta: Path) -> pd.DataFrame:
    """Lee un CSV tolerando UTF-8 / Latin-1, ; o , y encabezados con saltos de línea."""
    ultimo_error = None
    muestra = ruta.read_bytes()[:4000].decode("latin-1")
    sep = ";" if muestra.count(";") > muestra.count(",") else ","
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            df = pd.read_csv(ruta, encoding=enc, sep=sep)
            break
        except (UnicodeDecodeError, pd.errors.ParserError) as e:
            ultimo_error = e
    else:
        raise ValueError(f"No se pudo leer {ruta.name}: {ultimo_error}")

    renombre, faltan = {}, []
    for col in df.columns:
        clave = normaliza(col)
        if clave in COLUMNAS:
            renombre[col] = COLUMNAS[clave]
    df = df.rename(columns=renombre)
    for requerida in set(COLUMNAS.values()):
        if requerida not in df.columns:
            faltan.append(requerida)
    if faltan:
        raise ValueError(f"{ruta.name}: faltan columnas {sorted(faltan)}. "
                         f"Encabezados encontrados: {list(df.columns)}")
    df = df[list(dict.fromkeys(COLUMNAS.values()))].copy()

    # textos
    for c in ("estado", "clave", "hotel"):
        df[c] = df[c].astype(str).str.strip()
    # mes: nombre o número
    def mes_a_num(v):
        s = normaliza(v)
        if s in MESES:
            return MESES[s]
        try:
            n = int(float(s))
            return n if 1 <= n <= 12 else None
        except ValueError:
            return None
    df["mes_num"] = df["mes"].map(mes_a_num)
    malos = df["mes_num"].isna()
    if malos.any():
        raise ValueError(f"{ruta.name}: meses no reconocidos {df.loc[malos, 'mes'].unique().tolist()}")
    df["mes_num"] = df["mes_num"].astype(int)
    df["dia"] = pd.to_numeric(df["dia"], errors="coerce").astype("Int64")
    df["anio"] = pd.to_numeric(df["anio"], errors="coerce").astype("Int64")
    for c in NUMERICAS:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["archivo"] = ruta.name
    return df.drop(columns=["mes"])


# ----------------------------------------------------------------------------
# Consolidación y validación
# ----------------------------------------------------------------------------
def consolida(dir_raw: Path):
    archivos = sorted(p for p in dir_raw.glob("*.csv"))
    if not archivos:
        raise SystemExit(f"No hay archivos CSV en {dir_raw}")
    partes = [lee_csv(p) for p in archivos]
    df = pd.concat(partes, ignore_index=True)

    hallazgos = []
    # filas sin llave válida
    invalidas = df[df[["dia", "anio"]].isna().any(axis=1)]
    for _, r in invalidas.iterrows():
        hallazgos.append(dict(tipo="Fila descartada", severidad="alta", clave=r["clave"],
                              hotel=r["hotel"], periodo="", n=1,
                              detalle=f"Día o año vacío en {r['archivo']}"))
    df = df.dropna(subset=["dia", "anio"]).copy()
    df["dia"] = df["dia"].astype(int)
    df["anio"] = df["anio"].astype(int)

    # duplicados: gana el último archivo (orden alfabético = cronológico si se nombran gmm_AAAA_MM.csv)
    dup = df.duplicated(LLAVE, keep="last")
    if dup.any():
        resumen = df[dup].groupby(["clave", "hotel", "anio", "mes_num"]).size()
        for (cl, ho, a, m), n in resumen.items():
            hallazgos.append(dict(tipo="Registro reemplazado", severidad="info", clave=cl, hotel=ho,
                                  periodo=f"{a}-{m:02d}", n=int(n),
                                  detalle="El día venía en más de un archivo; se conservó el del archivo más reciente"))
    df = df[~dup].copy()

    # fecha válida
    def fecha_ok(r):
        try:
            datetime(r.anio, r.mes_num, r.dia)
            return True
        except ValueError:
            return False
    ok = df.apply(fecha_ok, axis=1)
    for _, r in df[~ok].iterrows():
        hallazgos.append(dict(tipo="Fecha inválida", severidad="alta", clave=r["clave"], hotel=r["hotel"],
                              periodo=f"{r['anio']}-{r['mes_num']:02d}", n=1,
                              detalle=f"Día {r['dia']} no existe; fila descartada"))
    df = df[ok].copy()
    df["periodo"] = df["anio"].astype(str) + "-" + df["mes_num"].map(lambda m: f"{m:02d}")
    df = df.sort_values(["clave", "anio", "mes_num", "dia"]).reset_index(drop=True)

    hallazgos += valida(df)
    return df, hallazgos, [p.name for p in archivos]


def valida(df: pd.DataFrame) -> list[dict]:
    h = []
    g_cols = ["clave", "hotel", "periodo"]

    def agrega(mask, tipo, severidad, detalle):
        if mask.any():
            for (cl, ho, pe), n in df[mask].groupby(g_cols).size().items():
                h.append(dict(tipo=tipo, severidad=severidad, clave=cl, hotel=ho, periodo=pe,
                              n=int(n), detalle=detalle))

    agrega(df[NUMERICAS].isna().any(axis=1), "Valor vacío", "alta",
           "Días con alguna variable numérica vacía (se tratan como 0 en los agregados)")
    agrega(df["ocu"] != df["ocu_res"] + df["ocu_ext"], "Suma de cuartos no cuadra", "media",
           "Días donde cuartos ocupados totales ≠ nacionales + extranjeros")
    agrega(df["ocu"] > df["disp"], "Ocupación > 100%", "alta",
           "Días con más cuartos ocupados que disponibles")
    agrega((df[NUMERICAS] < 0).any(axis=1), "Valor negativo", "alta", "Días con valores negativos")

    # cobertura de días
    cob = df.groupby(g_cols + ["anio", "mes_num"])["dia"].nunique().reset_index()
    for _, r in cob.iterrows():
        dias_mes = calendar.monthrange(int(r.anio), int(r.mes_num))[1]
        if r.dia < dias_mes:
            h.append(dict(tipo="Días faltantes", severidad="media", clave=r.clave, hotel=r.hotel,
                          periodo=r.periodo, n=int(dias_mes - r.dia),
                          detalle=f"Se reportaron {r.dia} de {dias_mes} días"))

    # mensuales: llegadas en cero con cuartos ocupados; razón llegadas/cuarto atípica
    m = df.groupby(g_cols)[NUMERICAS].sum().reset_index()
    m["lle"] = m["lle_res"] + m["lle_ext"]
    for _, r in m[(m["ocu"] > 0) & ((m["lle_res"] == 0) | (m["lle_ext"] == 0))].iterrows():
        cual = "nacionales y extranjeros" if r.lle == 0 else ("nacionales" if r.lle_res == 0 else "extranjeros")
        h.append(dict(tipo="Llegadas en cero", severidad="alta", clave=r.clave, hotel=r.hotel, periodo=r.periodo,
                      n=1, detalle=f"Mes con {int(r.ocu)} cuartos ocupados pero 0 llegadas de {cual}"))
    m["razon"] = m["lle"] / m["ocu"].where(m["ocu"] > 0)
    med = m.groupby("clave")["razon"].transform("median")
    atip = (m["razon"] < 0.4 * med) | (m["razon"] > 2.5 * med)
    for _, r in m[atip & (m["lle"] > 0)].iterrows():
        h.append(dict(tipo="Razón llegadas/cuarto atípica", severidad="media", clave=r.clave, hotel=r.hotel,
                      periodo=r.periodo, n=1,
                      detalle=f"{r.razon:.2f} llegadas por cuarto ocupado vs. mediana del hotel de "
                              f"{med[_]:.2f}"))

    # cambios de inventario
    inv = df.groupby(["clave", "hotel"])["disp"].nunique()
    for (cl, ho), n in inv[inv > 1].items():
        vals = sorted(df.loc[df["clave"] == cl, "disp"].dropna().unique().astype(int).tolist())
        h.append(dict(tipo="Cambio de inventario", severidad="info", clave=cl, hotel=ho, periodo="",
                      n=int(n), detalle=f"Cuartos disponibles reportados: {vals}"))
    return h


# ----------------------------------------------------------------------------
# Salidas
# ----------------------------------------------------------------------------
def construye_json(df: pd.DataFrame, hallazgos: list[dict], archivos: list[str]) -> dict:
    d = df.copy()
    d[NUMERICAS] = d[NUMERICAS].fillna(0)
    hoteles = (d.sort_values("periodo").groupby("clave")
               .agg(hotel=("hotel", "last"), estado=("estado", "last"), cuartos=("disp", "last"))
               .reset_index().sort_values(["estado", "hotel"]))
    mensual = (d.groupby(["clave", "periodo"])
               .agg(dias=("dia", "nunique"), **{c: (c, "sum") for c in NUMERICAS})
               .reset_index())
    periodos = sorted(d["periodo"].unique().tolist())
    diario = d[["clave", "periodo", "dia"] + NUMERICAS].astype(
        {c: int for c in NUMERICAS}).values.tolist()
    ahora = datetime.now(timezone(timedelta(hours=-6)))
    return {
        "meta": {
            "generado": ahora.strftime("%Y-%m-%d %H:%M"),
            "ultimo_periodo": periodos[-1],
            "primer_periodo": periodos[0],
            "archivos": archivos,
            "registros": int(len(d)),
        },
        "hoteles": [{"clave": r.clave, "hotel": r.hotel, "estado": r.estado, "cuartos": int(r.cuartos)}
                    for r in hoteles.itertuples()],
        "periodos": periodos,
        "mensual": [dict(clave=r["clave"], periodo=r["periodo"], dias=int(r["dias"]),
                         **{c: int(r[c]) for c in NUMERICAS}) for _, r in mensual.iterrows()],
        "diario_campos": ["clave", "periodo", "dia"] + NUMERICAS,
        "diario": diario,
        "calidad": hallazgos,
    }


def escribe(raiz: Path, df, hallazgos, datos):
    proc = raiz / "data" / "processed"
    docs = raiz / "docs"
    proc.mkdir(parents=True, exist_ok=True)
    docs.mkdir(parents=True, exist_ok=True)

    salida = df.rename(columns={"anio": "Año", "mes_num": "Mes_num"}).copy()
    salida["Mes"] = salida["Mes_num"].map(lambda m: MESES_NOMBRE[m])
    salida.to_csv(proc / "gmm_consolidado.csv", index=False, encoding="utf-8")
    pd.DataFrame(hallazgos, columns=["tipo", "severidad", "clave", "hotel", "periodo", "n", "detalle"]) \
        .to_csv(proc / "calidad.csv", index=False, encoding="utf-8")

    texto_json = json.dumps(datos, ensure_ascii=False, separators=(",", ":"))
    (docs / "data.json").write_text(texto_json, encoding="utf-8")

    plantilla = (raiz / "plantilla" / "visor.html").read_text(encoding="utf-8")
    seguro = texto_json.replace("</", "<\\/")
    html = plantilla.replace("__DATOS_JSON__", seguro)
    (docs / "index.html").write_text(html, encoding="utf-8")
    # evita que GitHub Pages procese con Jekyll
    (docs / ".nojekyll").touch()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raiz", default=Path(__file__).resolve().parents[1], type=Path,
                    help="Raíz del repositorio (por defecto, la carpeta padre de scripts/)")
    args = ap.parse_args(argv)
    raiz = args.raiz.resolve()

    df, hallazgos, archivos = consolida(raiz / "data" / "raw")
    datos = construye_json(df, hallazgos, archivos)
    escribe(raiz, df, hallazgos, datos)

    sev = pd.Series([x["severidad"] for x in hallazgos]).value_counts().to_dict() if hallazgos else {}
    print(f"✔ Archivos leídos: {', '.join(archivos)}")
    print(f"✔ Registros: {len(df):,} | Hoteles: {df['clave'].nunique()} | "
          f"Periodo: {datos['meta']['primer_periodo']} a {datos['meta']['ultimo_periodo']}")
    print(f"✔ Hallazgos de calidad: {len(hallazgos)} {sev}")
    print(f"✔ Visor: {raiz / 'docs' / 'index.html'}")
    return datos


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
