# Visor de hoteles · Grupo Mundo Maya

Visor HTML con ranking de hoteles, evolución mensual, mapa de calor de ocupación,
detalle diario por hotel y revisión automática de la calidad de la información.

## Estructura

```
gmm-visor/
├── data/
│   ├── raw/                  ← CSV originales, uno por entrega: gmm_AAAA_MM.csv
│   └── processed/            ← base consolidada y avisos de calidad (se generan)
├── docs/                     ← visor publicado en GitHub Pages (se genera)
│   ├── index.html
│   └── data.json
├── plantilla/visor.html      ← diseño del visor (HTML + JS)
├── scripts/
│   ├── procesar.py           ← limpieza, validación, agregados y generación del HTML
│   └── verificar_vigencia.py ← revisa si ya se cargó el mes que corresponde
├── notebooks/GMM_visor_colab.ipynb
└── .github/workflows/
    ├── actualizar_visor.yml      ← regenera el visor al subir un CSV
    └── recordatorio_mensual.yml  ← el día 12 abre un aviso si falta el mes
```

## Puesta en marcha (una sola vez)

1. Crear un repositorio en GitHub (p. ej. `gmm-visor`, privado o público).
2. Cargar los archivos de este proyecto. Dos opciones:
   - **Colab:** abrir `notebooks/GMM_visor_colab.ipynb`, correr los pasos 1, 2 y 2b
     (sube `gmm-visor.zip`), luego 4 y 6.
   - **Git local:** `git init && git add -A && git commit -m "Inicio" && git push`.
3. En el repositorio: **Settings → Pages → Source: Deploy from a branch → `main` / `/docs`**.
   El visor quedará en `https://<usuario>.github.io/gmm-visor/`.
   (En repositorios privados, Pages requiere plan GitHub Pro/Team/Enterprise.)
4. **Settings → Actions → General → Workflow permissions → Read and write permissions.**
5. Para usar Colab: crear un token *fine-grained* (Settings → Developer settings →
   Personal access tokens) con **Contents: Read and write** sobre el repo y guardarlo
   en Colab como secreto `GITHUB_TOKEN`.

## Actualización mensual

Hay dos caminos; ambos terminan en el mismo `procesar.py`:

| Camino | Pasos |
|---|---|
| **Colab** | Abrir el notebook → correr pasos 1, 2, 3 (subir CSV), 4, 5 (revisar) y 6 (publicar). |
| **Sólo GitHub** | En `data/raw/` → *Add file → Upload files* → subir `gmm_AAAA_MM.csv`. El flujo *Actualizar visor* regenera `docs/` en ~1 minuto. |

Reglas de carga:

- El CSV puede traer **sólo el mes nuevo o el acumulado**. Si un hotel-día aparece en
  varios archivos, se queda el del archivo más reciente (orden por nombre), así que
  para corregir un mes basta con volver a subirlo.
- Se aceptan UTF-8 o Latin-1, separador `,` o `;`, y encabezados con saltos de línea
  (como los exporta Excel). Los meses pueden venir con nombre (`Enero`) o número.
- Si cambian los nombres de columnas, ajustar el diccionario `COLUMNAS` en `procesar.py`.

**Recordatorio:** el día 12 de cada mes, `recordatorio_mensual.yml` revisa si el visor ya
tiene el mes anterior; si no, abre un *issue* con las instrucciones (GitHub lo notifica
por correo a quien vigile el repositorio).

## Ranking e indicadores

El ranking se ordena por la columna que se elija (por defecto, tasa de ocupación). En la
vista mensual, ▲▼ muestra el cambio de lugar contra el mes anterior con el mismo criterio.

| Indicador | Cálculo |
|---|---|
| Tasa de ocupación | cuartos ocupados ÷ cuartos disponibles |
| Llegadas totales | nacionales + extranjeros |
| Llegadas nacionales | columna «Llegada de turistas residentes» |
| Llegadas extranjeros | columna «Llegada de turistas extranjeros» |
| % extranjeros | llegadas extranjeros ÷ llegadas totales |
| Δ ocupación | último mes del periodo vs. mes anterior (pp) |
| Turistas noche | turista noche residente + extranjero |

La gráfica de evolución mensual permite elegir: tasa de ocupación, llegadas totales,
llegadas nacionales, llegadas extranjeros, % extranjeros y turistas noche.

## Controles de calidad automáticos

Cuartos ocupados ≠ residentes + extranjeros · ocupación > 100 % · valores vacíos o
negativos · días faltantes en el mes · meses con cuartos ocupados y cero llegadas ·
razón llegadas/cuarto ocupado atípica (menos de 0.4× o más de 2.5× la mediana del hotel) ·
cambios de inventario · registros reemplazados por un archivo posterior.

## Correr localmente

```bash
pip install -r requirements.txt
python scripts/procesar.py
# abrir docs/index.html en el navegador
```
