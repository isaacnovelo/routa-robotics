"""
ROUTA Robotics - FILES: example data, Excel template, reading what the company uploads
and the downloadable report.

The example data are FICTITIOUS (an invented plant). They are calibrated to resemble the
paper's hypothetical scenario (Figure 2: 30 positions -> 24 with consolidation -> 15 with
automation, 5 robots); they are not measured Bosch data.

Internal DataFrame columns keep their Spanish names (estacion, x_m, ...); the Excel files show the
English headers (station, x_m, ...), and both are accepted when reading (see modelos._ALIAS).
"""
from __future__ import annotations

import io
import re
import unicodedata

import pandas as pd

from modelos import NOMBRE_EN


# =============================================================================
# EXAMPLE DATA
# =============================================================================
def estaciones_ejemplo() -> pd.DataFrame:
    filas = [
        # station,                 x_m, y_m, type
        ("Warehouse",               10,  60, "warehouse"),
        ("Supermarket",             45,  60, "warehouse"),
        ("AMR Charging Station",    30,  45, "charging"),
        ("Quality",                 45, 105, "quality"),
        ("Line 1",                 100, 105, "line"),
        ("Line 2",                 140, 105, "line"),
        ("Line 3",                 180, 105, "line"),
        ("Line 4",                 100,  15, "line"),
        ("Line 5",                 140,  15, "line"),
        ("Line 6",                 180,  15, "line"),
        ("Empty Containers",       225,  80, "containers"),
        ("Shipping (FG)",          225,  35, "shipping"),
    ]
    return pd.DataFrame(filas, columns=["estacion", "x_m", "y_m", "tipo"])


# Trips per shift of each group of routes (calibrated to resemble the paper's scenario)
KITS, LIGERA, PALLET, ENVASES, PT_AUTO, PT_MAN, CAL, DEV = 19, 9, 16, 13, 12, 20, 12, 8


def rutas_ejemplo() -> pd.DataFrame:
    filas = []
    n = 0

    def add(o, d, kg, viajes, vent, cd, esp, auto, desc):
        nonlocal n
        n += 1
        filas.append((f"R{n:02d}", o, d, kg, viajes, vent, cd, esp, "Yes" if auto else "No", desc))

    # A) Component kits from the supermarket to each line (light carts, very frequent)
    for i, kg in enumerate([220, 240, 260, 230, 250, 270], 1):
        add("Supermarket", f"Line {i}", kg, KITS, 45, 3.0, 1.0, True, "Kit cart")
    # B) Raw material from the warehouse: 3 light (robot) and 3 heavy pallets (forklift)
    for i, kg, ok in [(1, 300, True), (2, 320, True), (3, 520, False), (4, 280, True), (5, 480, False), (6, 1250, False)]:
        add("Warehouse", f"Line {i}", kg, LIGERA if ok else PALLET, 60, 4.0 if ok else 7.0, 2.0 if ok else 3.0, ok,
            "Component box" if ok else ("Pallet: needs a forklift" if kg < 1000 else "Heavy pallet: needs a forklift and exceeds the robot capacity"))
    # C) Return of empty containers
    for i, kg in enumerate([100, 120, 110, 130, 110, 90], 1):
        add(f"Line {i}", "Empty Containers", kg, ENVASES, 60, 2.5, 1.0, True, "Empty container return")
    # D) Finished goods to shipping
    for i, kg, ok in [(1, 420, True), (2, 400, True), (3, 450, False), (4, 430, False), (5, 410, False), (6, 440, False)]:
        add(f"Line {i}", "Shipping (FG)", kg, PT_AUTO if ok else PT_MAN, 90, 4.0, 2.0, ok,
            "Finished boxes" if ok else "Load with label check by a person")
    # E) Special routes that need a person
    add("Line 1", "Quality", 25, CAL, 120, 3.0, 2.0, False, "Samples: need visual inspection")
    add("Line 2", "Quality", 25, CAL, 120, 3.0, 2.0, False, "Samples: need visual inspection")
    add("Line 4", "Quality", 25, CAL, 120, 3.0, 2.0, False, "Samples: need visual inspection")
    add("Quality", "Warehouse", 120, DEV, 120, 3.0, 2.0, False, "Returns: need a person's decision")
    return pd.DataFrame(filas, columns=["ruta", "origen", "destino", "carga_kg", "viajes_por_turno", "ventana_min",
                                        "carga_descarga_min", "espera_min", "automatizable", "descripcion"])


# =============================================================================
# EXCEL TEMPLATE
# =============================================================================
TEXTO_LEEME = [
    ("ROUTA Robotics - Data template", "titulo"),
    ("Fill in the 'Stations' and 'Routes' sheets with your plant's data and upload the file in Step 0 of the tool.", None),
    ("", None),
    ("WHAT DATA IS REQUESTED (and why)", "sub"),
    ("Floor plan  ->  Stations sheet: every point where material is picked up or delivered, with its (x, y) position in metres.", None),
    ("Pickup and delivery points  ->  Routes sheet: columns origin and destination (they must exist in Stations).", None),
    ("Payload weights  ->  load_kg: typical weight per trip.", None),
    ("Trip frequency  ->  trips_per_shift: how many times that route is run in one shift.", None),
    ("Delivery windows  ->  window_min: maximum minutes between the material being requested and arriving at the line.", None),
    ("Timestamps (measured times)  ->  load_unload_min and wait_min: timed average per trip.", None),
    ("Shift pattern  ->  entered in the left-hand panel of the tool (shifts per day, hours, days per year).", None),
    ("", None),
    ("HOW TO FILL IN THE STATIONS SHEET", "sub"),
    ("station: name of the point (unique). x_m, y_m: coordinates in metres taken from the floor plan (bottom-left corner = 0,0).", None),
    ("type (optional): warehouse, line, containers, shipping... A station of type 'charging' is where the battery charger is.", None),
    ("", None),
    ("HOW TO FILL IN THE ROUTES SHEET", "sub"),
    ("route: unique identifier (R01, R02...). origin / destination: exact names from the Stations sheet.", None),
    ("load_kg: kg per trip.  trips_per_shift: trips in one shift.  window_min: minutes allowed for delivery.", None),
    ("load_unload_min: total minutes of loading + unloading in one trip.  wait_min: minutes of waiting per trip.", None),
    ("automatable: Yes / No. Enter No if the route needs a person (forklift, visual inspection, decisions).", None),
    ("description (optional): free comment.", None),
    ("", None),
    ("IMPORTANT", "sub"),
    ("Delete the example rows before uploading your data.", None),
    ("Do not include operator names or any personal data: the tool only needs route data (data minimisation, GDPR Arts. 5 and 25).", None),
]


def _estilo_hoja(ws, anchos):
    from openpyxl.styles import Alignment, Font, PatternFill
    azul = PatternFill("solid", fgColor="1F4E79")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = azul
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    for col, w in anchos.items():
        ws.column_dimensions[col].width = w
    ws.row_dimensions[1].height = 30


def crear_excel(destino, est: pd.DataFrame, rut: pd.DataFrame) -> None:
    """Writes a workbook with the sheets README, Stations and Routes (English headers)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "README"
    for i, (txt, estilo) in enumerate(TEXTO_LEEME, 1):
        c = ws.cell(row=i, column=1, value=txt)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        if estilo == "titulo":
            c.font = Font(bold=True, size=15, color="1F4E79")
        elif estilo == "sub":
            c.font = Font(bold=True, size=11, color="1F4E79")
    ws.column_dimensions["A"].width = 130

    we = wb.create_sheet("Stations")
    we.append([NOMBRE_EN.get(c, c) for c in est.columns])
    for r in est.itertuples(index=False):
        we.append(list(r))
    _estilo_hoja(we, {"A": 26, "B": 10, "C": 10, "D": 16})

    wr = wb.create_sheet("Routes")
    wr.append([NOMBRE_EN.get(c, c) for c in rut.columns])
    for r in rut.itertuples(index=False):
        wr.append(list(r))
    _estilo_hoja(wr, {"A": 8, "B": 24, "C": 24, "D": 11, "E": 16, "F": 13, "G": 19, "H": 12, "I": 14, "J": 48})
    dv = DataValidation(type="list", formula1='"Yes,No"', allow_blank=True)
    wr.add_data_validation(dv)
    dv.add("I2:I500")
    wb.save(destino)


def plantilla_vacia_bytes() -> bytes:
    est = pd.DataFrame([("Warehouse", 10, 50, "warehouse"), ("Line A", 80, 90, "line"), ("Charging station", 25, 35, "charging")],
                       columns=["estacion", "x_m", "y_m", "tipo"])
    rut = pd.DataFrame([("R01", "Warehouse", "Line A", 250, 12, 45, 3.0, 1.0, "Yes", "EXAMPLE: delete this row")],
                       columns=["ruta", "origen", "destino", "carga_kg", "viajes_por_turno", "ventana_min",
                                "carga_descarga_min", "espera_min", "automatizable", "descripcion"])
    b = io.BytesIO()
    crear_excel(b, est, rut)
    return b.getvalue()


def ejemplo_bytes() -> bytes:
    b = io.BytesIO()
    crear_excel(b, estaciones_ejemplo(), rutas_ejemplo())
    return b.getvalue()


# =============================================================================
# READING UPLOADED FILES
# =============================================================================
def _n(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower().strip()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def _leer_csv(datos: bytes) -> pd.DataFrame:
    for enc in ("utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(io.BytesIO(datos), sep=None, engine="python", encoding=enc)
        except Exception:
            continue
    raise ValueError("The CSV could not be read.")


def leer_subidas(archivos: list[tuple[str, bytes]]):
    """archivos = [(name, bytes)]. Accepts one Excel file with Stations and Routes sheets,
    or two CSV files (one with stations and one with routes). Returns (est_raw, rut_raw, error_message)."""
    est = rut = None
    for nombre, datos in archivos:
        try:
            if nombre.lower().endswith((".xlsx", ".xlsm", ".xls")):
                hojas = pd.read_excel(io.BytesIO(datos), sheet_name=None)
                for h, df in hojas.items():
                    nh = _n(h)
                    if nh.startswith(("station", "estacion")):
                        est = df
                    elif nh.startswith(("route", "ruta")):
                        rut = df
                if est is None or rut is None:
                    for h, df in hojas.items():
                        cols = {_n(c) for c in df.columns}
                        if est is None and {"x_m", "y_m"} & cols or est is None and "x" in cols:
                            est = df
                        elif rut is None and {"origin", "destination", "origen", "destino"} & cols:
                            rut = df
            else:
                df = _leer_csv(datos)
                cols = {_n(c) for c in df.columns}
                if {"x_m", "x"} & cols:
                    est = df
                elif {"origin", "destination", "origen", "destino"} & cols:
                    rut = df
        except Exception as e:  # noqa: BLE001
            return None, None, f"Could not read '{nombre}': {e}"
    if est is None or rut is None:
        return None, None, ("Missing data: upload an Excel file with the 'Stations' and 'Routes' sheets "
                            "(use the template) or two CSV files, one with stations and one with routes.")
    return est, rut, None


# =============================================================================
# DOWNLOADABLE REPORT
# =============================================================================
def reporte_excel(hojas: dict[str, pd.DataFrame]) -> bytes:
    from openpyxl.styles import Font, PatternFill

    b = io.BytesIO()
    with pd.ExcelWriter(b, engine="openpyxl") as xw:
        for nombre, df in hojas.items():
            df.to_excel(xw, sheet_name=nombre[:31], index=False)
            ws = xw.sheets[nombre[:31]]
            for c in ws[1]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="1F4E79")
            for col in ws.columns:
                largo = max(len(str(c.value)) if c.value is not None else 0 for c in col)
                ws.column_dimensions[col[0].column_letter].width = min(max(10, largo + 2), 60)
            ws.freeze_panes = "A2"
    return b.getvalue()
