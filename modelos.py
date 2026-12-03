"""
ROUTA Robotics - CALCULATION MODELS
===================================
All the "brain" of the tool lives here (no user interface), so it can be
explained and tested separately.

Modules:
  1. validar_datos        -> checks the data uploaded by the company (paper, section 4.3)
  2. consolidar           -> merges compatible routes into circuits (paper, sections 2 and 3)
  3. dimensionar_formula  -> fleet size by formula (paper, section 3)
  4. simular / barrido    -> simulates one shift with simple assignment and charging rules
  5. modelo_financiero    -> manual vs consolidation vs subscription vs purchase (paper, Figure 2)

Internal names (functions, variables, DataFrame columns) are kept in Spanish; everything the
user sees (messages, labels, templates) is in English. All units: metres, minutes, kg, euros.
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations

import numpy as np
import pandas as pd


# =============================================================================
# 0. PARAMETERS
# =============================================================================
@dataclass(frozen=True)
class Params:
    # Shift pattern
    turnos: int = 3
    horas_turno: float = 8.0
    dias: int = 250
    # Vehicle / robot
    capacidad_kg: float = 1000.0
    velocidad_ms: float = 1.0
    autonomia_h: float = 8.0          # hours of continuous work on a full battery
    carga_completa_h: float = 1.2     # hours to charge from 0 to 100 %
    disponibilidad: float = 0.90      # fraction of time the robot is operational
    congestion: float = 0.15          # extra time due to traffic / waiting in aisles
    reserva_bateria: float = 20.0     # minimum battery % that must never be used
    # Consolidation rules
    tol_frecuencia: float = 1.5       # maximum ratio between the frequencies of merged routes
    max_rutas: int = 3                # maximum number of routes per circuit
    uso_ventana: float = 0.70         # the circuit must deliver within this % of the window
    # Service target
    objetivo_puntualidad: float = 0.95
    prob_intervencion: float = 0.02

    @property
    def vel_m_min(self) -> float:
        return self.velocidad_ms * 60.0

    @property
    def pct_carga(self) -> float:
        """Fraction of time a robot that never stops working spends charging.
        Energy balance: (1-f)*consumption = f*recharge  ->  f = T_charge / (T_autonomy + T_charge)."""
        return self.carga_completa_h / (self.autonomia_h + self.carga_completa_h)

    @property
    def turnos_ano(self) -> float:
        return self.turnos * self.dias


# =============================================================================
# 1. DATA VALIDATION
# =============================================================================
COLS_EST = ["estacion", "x_m", "y_m", "tipo"]
COLS_RUT = ["ruta", "origen", "destino", "carga_kg", "viajes_por_turno", "ventana_min",
            "carga_descarga_min", "espera_min", "automatizable", "descripcion"]

# Names shown to the user for each internal column (these are the headers of the Excel template).
NOMBRE_EN = {
    "estacion": "station", "x_m": "x_m", "y_m": "y_m", "tipo": "type",
    "ruta": "route", "origen": "origin", "destino": "destination", "carga_kg": "load_kg",
    "viajes_por_turno": "trips_per_shift", "ventana_min": "window_min",
    "carga_descarga_min": "load_unload_min", "espera_min": "wait_min",
    "automatizable": "automatable", "descripcion": "description",
}

# Accepted header names (English first; the Spanish ones are kept so older files still load).
_ALIAS = {
    "estacion": ["station", "stations", "station_name", "name", "point", "zone",
                 "estacion", "estaciones", "nombre", "punto", "zona"],
    "x_m": ["x_m", "x", "x_coordinate", "coordinate_x", "x_meters", "x_metros", "coordenada_x"],
    "y_m": ["y_m", "y", "y_coordinate", "coordinate_y", "y_meters", "y_metros", "coordenada_y"],
    "tipo": ["type", "category", "tipo", "categoria"],
    "ruta": ["route", "route_id", "id", "code", "ruta", "id_ruta", "codigo"],
    "origen": ["origin", "pickup", "pickup_point", "from", "origen", "recogida", "punto_de_recogida", "desde"],
    "destino": ["destination", "delivery", "delivery_point", "to", "destino", "entrega", "punto_de_entrega", "hasta"],
    "carga_kg": ["load_kg", "load", "weight", "weight_kg", "payload", "payload_kg", "carga_kg", "carga", "peso", "peso_kg"],
    "viajes_por_turno": ["trips_per_shift", "trips", "frequency", "trips_shift", "viajes_por_turno", "viajes",
                         "frecuencia", "viajes_turno"],
    "ventana_min": ["window_min", "window", "delivery_window", "delivery_window_min", "ventana_min", "ventana",
                    "ventana_de_entrega", "ventana_entrega_min"],
    "carga_descarga_min": ["load_unload_min", "load_and_unload_min", "load_unload", "load_unload_time",
                           "carga_descarga_min", "carga_y_descarga_min", "carga_descarga", "tiempo_carga_descarga"],
    "espera_min": ["wait_min", "wait", "waiting_min", "wait_time", "espera_min", "espera", "tiempo_espera"],
    "automatizable": ["automatable", "automatable_yes_no", "robot_ready", "automatizable",
                      "automatizable_si_no", "apto_robot"],
    "descripcion": ["description", "comment", "notes", "descripcion", "comentario", "notas"],
}


def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower().strip()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def _renombrar(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    mapa = {}
    for c in df.columns:
        n = _norm(c)
        for canon in cols:
            if n in _ALIAS[canon] and canon not in mapa.values():
                mapa[c] = canon
                break
    return df.rename(columns=mapa)


def _a_bool(v):
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = _norm(v)
    if s in ("si", "s", "yes", "y", "true", "1", "x"):
        return True
    if s in ("no", "n", "false", "0"):
        return False
    return None


def validar_datos(est_raw: pd.DataFrame, rut_raw: pd.DataFrame):
    """Returns (stations, routes, problems).
    problems = list of (level, text) with level in {'error','aviso','ok'}.
    If there are errors, stations and routes are None."""
    prob: list[tuple[str, str]] = []

    est = _renombrar(est_raw.copy(), COLS_EST)
    rut = _renombrar(rut_raw.copy(), COLS_RUT)

    falt_e = [c for c in ["estacion", "x_m", "y_m"] if c not in est.columns]
    falt_r = [c for c in ["ruta", "origen", "destino", "carga_kg", "viajes_por_turno", "ventana_min",
                          "carga_descarga_min", "espera_min"] if c not in rut.columns]
    if falt_e:
        prob.append(("error", f"The STATIONS sheet/file is missing columns: {', '.join(NOMBRE_EN[c] for c in falt_e)}."))
    if falt_r:
        prob.append(("error", f"The ROUTES sheet/file is missing columns: {', '.join(NOMBRE_EN[c] for c in falt_r)}."))
    if falt_e or falt_r:
        return None, None, prob

    if "tipo" not in est.columns:
        est["tipo"] = "station"
    if "automatizable" not in rut.columns:
        rut["automatizable"] = "Yes"
        prob.append(("aviso", "There is no 'automatable' column: all routes are assumed to be automatable."))
    if "descripcion" not in rut.columns:
        rut["descripcion"] = ""

    est = est[COLS_EST].copy()
    rut = rut[COLS_RUT].copy()
    est = est.dropna(how="all").reset_index(drop=True)
    rut = rut.dropna(how="all").reset_index(drop=True)
    # rows without a name/id = empty rows of the editable table
    est = est[est["estacion"].notna() & (est["estacion"].astype(str).str.strip() != "")].reset_index(drop=True)
    rut = rut[rut["ruta"].notna() & (rut["ruta"].astype(str).str.strip() != "")].reset_index(drop=True)

    est["estacion"] = est["estacion"].astype(str).str.strip()
    est["tipo"] = est["tipo"].fillna("station").astype(str).str.strip()
    for c in ["x_m", "y_m"]:
        est[c] = pd.to_numeric(est[c], errors="coerce")
    rut["ruta"] = rut["ruta"].astype(str).str.strip()
    rut["origen"] = rut["origen"].astype(str).str.strip()
    rut["destino"] = rut["destino"].astype(str).str.strip()
    rut["descripcion"] = rut["descripcion"].fillna("").astype(str)
    for c in ["carga_kg", "viajes_por_turno", "ventana_min", "carga_descarga_min", "espera_min"]:
        rut[c] = pd.to_numeric(rut[c], errors="coerce")

    # --- Stations
    if len(est) < 2:
        prob.append(("error", "At least 2 stations (pickup/delivery points) are needed."))
    if est["estacion"].duplicated().any():
        d = ", ".join(est.loc[est["estacion"].duplicated(), "estacion"].unique())
        prob.append(("error", f"Duplicate station names: {d}."))
    if est[["x_m", "y_m"]].isna().any().any():
        malas = ", ".join(est.loc[est[["x_m", "y_m"]].isna().any(axis=1), "estacion"])
        prob.append(("error", f"Empty or non-numeric x/y coordinates in: {malas}."))

    # --- Routes
    if len(rut) == 0:
        prob.append(("error", "There are no routes. Add at least one row to the Routes sheet."))
    if rut["ruta"].duplicated().any():
        d = ", ".join(rut.loc[rut["ruta"].duplicated(), "ruta"].unique())
        prob.append(("error", f"Duplicate route IDs: {d}."))
    nombres = set(est["estacion"])
    for _, r in rut.iterrows():
        for col in ["origen", "destino"]:
            if r[col] not in nombres:
                prob.append(("error", f"Route {r['ruta']} uses station '{r[col]}' ({NOMBRE_EN[col]}), which is not in the Stations sheet."))
        if r["origen"] == r["destino"]:
            prob.append(("error", f"Route {r['ruta']} has the same origin and destination."))
    for col in ["carga_kg", "viajes_por_turno", "ventana_min"]:
        malas = rut.loc[~(rut[col] > 0), "ruta"].tolist()
        if malas:
            prob.append(("error", f"'{NOMBRE_EN[col]}' must be a number greater than 0 (routes: {', '.join(malas[:8])})."))
    for col in ["carga_descarga_min", "espera_min"]:
        malas = rut.loc[~(rut[col] >= 0), "ruta"].tolist()
        if malas:
            prob.append(("error", f"'{NOMBRE_EN[col]}' must be a number greater than or equal to 0 (routes: {', '.join(malas[:8])})."))

    auto = rut["automatizable"].map(_a_bool)
    vacias = auto.isna()
    if vacias.any():
        prob.append(("aviso", f"'automatable' is empty or not understood in {int(vacias.sum())} route(s): assumed 'Yes'."))
    rut["automatizable"] = auto.fillna(True).astype(bool)

    if any(n == "error" for n, _ in prob):
        return None, None, prob

    if len(rut) > 300:
        prob.append(("aviso", "More than 300 routes: consolidation may take several seconds."))
    prob.insert(0, ("ok", f"{len(est)} stations and {len(rut)} routes read successfully."))
    return est, rut, prob


# =============================================================================
# 2. GEOMETRY, CYCLES AND CONSOLIDATION
# =============================================================================
def dist(coords: dict, a: str, b: str) -> float:
    """Distance along aisles (Manhattan): plant aisles cross at right angles."""
    (x1, y1), (x2, y2) = coords[a], coords[b]
    return abs(x1 - x2) + abs(y1 - y2)


def camino(coords: dict, a: str, b: str):
    """L-shaped path (horizontal first, then vertical) used for drawing and animating."""
    (x1, y1), (x2, y2) = coords[a], coords[b]
    if x1 == x2 or y1 == y2:
        return [(x1, y1), (x2, y2)]
    return [(x1, y1), (x2, y1), (x2, y2)]


@dataclass
class Ctx:
    coords: dict
    info: dict
    p: Params


def info_rutas(rut: pd.DataFrame, p: Params) -> dict:
    info = {}
    for r in rut.itertuples():
        info[r.ruta] = dict(
            o=r.origen, d=r.destino, q=float(r.carga_kg), f=float(r.viajes_por_turno),
            w=float(r.ventana_min),
            # Service per stop: half of (load+unload+wait) at pickup and the other half at delivery
            svc=(float(r.carga_descarga_min) + float(r.espera_min)) / 2.0,
            auto=bool(r.automatizable),
            eleg=bool(r.automatizable) and float(r.carga_kg) <= p.capacidad_kg,
            desc=str(r.descripcion),
        )
    return info


def horas_ano(ciclo_min: float, f: float, p: Params) -> float:
    """Workload = cycle time x number of cycles (paper, section 3)."""
    return ciclo_min * f * p.turnos_ano / 60.0


def evaluar_secuencia(stops, ctx: Ctx, check_cap: bool = True):
    """Evaluates a closed circuit: list of stops [(route,'P'|'D'), ...].
    P = pick up, D = deliver. The robot leaves empty from the first point and returns to it.
    Returns None if the capacity is exceeded at any moment."""
    info, coords, v = ctx.info, ctx.coords, ctx.p.vel_m_min
    t = metros = carga = carga_max = 0.0
    entrega = {}
    prev = None
    primero = None
    for rid, k in stops:
        est = info[rid]["o"] if k == "P" else info[rid]["d"]
        if prev is None:
            primero = est
        else:
            m = dist(coords, prev, est)
            metros += m
            t += m / v
        prev = est
        t += info[rid]["svc"]
        if k == "P":
            carga += info[rid]["q"]
            carga_max = max(carga_max, carga)
            if check_cap and carga > ctx.p.capacidad_kg + 1e-9:
                return None
        else:
            carga -= info[rid]["q"]
            entrega[rid] = t
    m = dist(coords, prev, primero)
    metros += m
    t += m / v
    return dict(ciclo=t, metros=metros, entrega=entrega, carga_max=carga_max)


@lru_cache(maxsize=None)
def _patrones(n: int):
    """All possible orders of 2n stops where every pickup comes before its delivery."""
    paradas = [(i, "P") for i in range(n)] + [(i, "D") for i in range(n)]
    res = []

    def rec(pref, rest):
        if not rest:
            res.append(tuple(pref))
            return
        for i, s in enumerate(rest):
            if s[1] == "D" and (s[0], "P") not in pref:
                continue
            rec(pref + [s], rest[:i] + rest[i + 1:])

    rec([], paradas)
    return tuple(res)


def mejor_circuito(reqs: list[str], ctx: Ctx):
    """Tries every stop order and keeps the fastest one that meets capacity and windows.
    Returns (sequence, evaluation, rejection_reason)."""
    best = None
    viable_cap = False
    for pat in _patrones(len(reqs)):
        seq = [(reqs[i], k) for i, k in pat]
        ev = evaluar_secuencia(seq, ctx, True)
        if ev is None:
            continue
        viable_cap = True
        if any(ev["entrega"][r] > ctx.p.uso_ventana * ctx.info[r]["w"] + 1e-9 for r in reqs):
            continue
        if best is None or ev["ciclo"] < best[1]["ciclo"] - 1e-9:
            best = (seq, ev)
    if best:
        return best[0], best[1], None
    return None, None, ("window" if viable_cap else "capacity")


def consolidar(est: pd.DataFrame, rut: pd.DataFrame, p: Params) -> dict:
    """Consolidation by 'savings' (Clarke & Wright idea, 1964): start with every route
    alone and merge, in pairs, whatever saves the most hours, as long as these hold:
      - load capacity at every moment
      - similar frequencies (ratio <= tol_frecuencia)
      - delivery window (delivery within uso_ventana x window)
      - same type (robot-ready routes are not mixed with manual ones)
    """
    coords = {r.estacion: (r.x_m, r.y_m) for r in est.itertuples()}
    info = info_rutas(rut, p)
    ctx = Ctx(coords, info, p)

    circ = {}
    avisos = []
    for rid, r in info.items():
        seq = [(rid, "P"), (rid, "D")]
        ev = evaluar_secuencia(seq, ctx, check_cap=False)
        circ[(rid,)] = dict(reqs=[rid], seq=seq, ev=ev, ciclo=ev["ciclo"], f=r["f"], eleg=r["eleg"])
        if r["q"] > p.capacidad_kg:
            avisos.append(f"{rid}: the load ({r['q']:.0f} kg) exceeds the capacity ({p.capacidad_kg:.0f} kg): it stays as an individual manual route.")
        if ev["entrega"][rid] > p.uso_ventana * r["w"]:
            avisos.append(f"{rid}: a single trip already takes {ev['entrega'][rid]:.0f} min to deliver; its window is {r['w']:.0f} min.")

    cache = {}
    while True:
        mejor = None
        keys = list(circ)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                ka, kb = keys[i], keys[j]
                A, B = circ[ka], circ[kb]
                if A["eleg"] != B["eleg"]:
                    continue
                if len(A["reqs"]) + len(B["reqs"]) > p.max_rutas:
                    continue
                if max(A["f"], B["f"]) / min(A["f"], B["f"]) > p.tol_frecuencia + 1e-9:
                    continue
                ck = (ka, kb)
                if ck not in cache:
                    seq, ev, _ = mejor_circuito(A["reqs"] + B["reqs"], ctx)
                    if seq is None:
                        cache[ck] = None
                    else:
                        f = max(A["f"], B["f"])
                        ahorro = A["ciclo"] * A["f"] + B["ciclo"] * B["f"] - ev["ciclo"] * f
                        cache[ck] = (ahorro, seq, ev, f)
                res = cache[ck]
                if res and res[0] > 0.5 and (mejor is None or res[0] > mejor[0][0]):
                    mejor = (res, ka, kb)
        if mejor is None:
            break
        (ahorro, seq, ev, f), ka, kb = mejor
        A, B = circ.pop(ka), circ.pop(kb)
        reqs = A["reqs"] + B["reqs"]
        circ[tuple(sorted(reqs))] = dict(reqs=reqs, seq=seq, ev=ev, ciclo=ev["ciclo"], f=f, eleg=A["eleg"])

    # --- Result tables
    orden = sorted(circ.values(), key=lambda c: (not c["eleg"], min(c["reqs"])))
    filas, detalle, ruta_circ = [], {}, {}
    for n, c in enumerate(orden, 1):
        cid = f"C{n:02d}"
        reqs = sorted(c["reqs"])
        antes_min = sum(evaluar_secuencia([(r, "P"), (r, "D")], ctx, False)["ciclo"] * info[r]["f"] for r in reqs)
        despues_min = c["ciclo"] * c["f"]
        h_antes = antes_min * p.turnos_ano / 60
        h_desp = despues_min * p.turnos_ano / 60
        estaciones = [info[r]["o"] if k == "P" else info[r]["d"] for r, k in c["seq"]]
        ruta_txt = [estaciones[0]]
        for e in estaciones[1:] + [estaciones[0]]:       # do not repeat consecutive stations
            if e != ruta_txt[-1]:
                ruta_txt.append(e)
        recorrido = " → ".join(ruta_txt)
        ventana_uso = max(c["ev"]["entrega"][r] / info[r]["w"] for r in reqs)
        filas.append(dict(
            circuito=cid, tipo="🤖 Robot" if c["eleg"] else "👷 Person",
            rutas=" + ".join(reqs), n_rutas=len(reqs), recorrido=recorrido,
            frecuencia=c["f"], ciclo_min=c["ciclo"], metros=c["ev"]["metros"],
            carga_max_kg=c["ev"]["carga_max"], uso_capacidad=c["ev"]["carga_max"] / p.capacidad_kg,
            uso_ventana=ventana_uso,
            antes_min_turno=antes_min, despues_min_turno=despues_min,
            horas_antes=h_antes, horas_despues=h_desp, ahorro_h=h_antes - h_desp,
            ahorro_pct=(h_antes - h_desp) / h_antes if h_antes else 0.0,
        ))
        detalle[cid] = dict(seq=c["seq"], ev=c["ev"], reqs=reqs, eleg=c["eleg"], f=c["f"], ciclo=c["ciclo"])
        for r in reqs:
            ruta_circ[r] = cid
    circuitos = pd.DataFrame(filas)

    filas_r = []
    for rid, r in info.items():
        ev = evaluar_secuencia([(rid, "P"), (rid, "D")], ctx, False)
        filas_r.append(dict(
            ruta=rid, circuito=ruta_circ[rid], origen=r["o"], destino=r["d"], carga_kg=r["q"],
            frecuencia=r["f"], ventana_min=r["w"], metros_ciclo=ev["metros"],
            transporte_min=ev["metros"] / p.vel_m_min, servicio_min=2 * r["svc"],
            ciclo_min=ev["ciclo"], horas_ano=horas_ano(ev["ciclo"], r["f"], p),
            tipo="🤖 Robot" if r["eleg"] else "👷 Person", descripcion=r["desc"],
        ))
    rutas_det = pd.DataFrame(filas_r)

    h0 = float(rutas_det["horas_ano"].sum())
    h1 = float(circuitos["horas_despues"].sum())
    h1a = float(circuitos.loc[circuitos["tipo"] == "🤖 Robot", "horas_despues"].sum())
    totales = dict(
        n_rutas=len(rutas_det), n_circuitos=len(circuitos), h0=h0, h1=h1, h1a=h1a, h1m=h1 - h1a,
        h0a=float(rutas_det.loc[rutas_det["tipo"] == "🤖 Robot", "horas_ano"].sum()),
        ahorro_h=h0 - h1, ahorro_pct=(h0 - h1) / h0 if h0 else 0.0,
        viajes_turno_antes=float(rutas_det["frecuencia"].sum()),
        viajes_turno_despues=float(circuitos["frecuencia"].sum()),
        entregas_ano=float(rutas_det["frecuencia"].sum() * p.turnos_ano),
        n_robot=int((circuitos["tipo"] == "🤖 Robot").sum()),
    )
    return dict(circuitos=circuitos, rutas=rutas_det, detalle=detalle, totales=totales,
                avisos=avisos, info=info, coords=coords)


def evaluar_parejas(est: pd.DataFrame, rut: pd.DataFrame, p: Params, res: dict) -> pd.DataFrame:
    """Evaluates ALL pairs of routes and explains why they can (or cannot) be combined."""
    ctx = Ctx(res["coords"], res["info"], p)
    info = res["info"]
    ruta_circ = dict(zip(res["rutas"]["ruta"], res["rutas"]["circuito"]))
    filas = []
    for a, b in combinations(info, 2):
        A, B = info[a], info[b]
        if A["o"] == B["o"]:
            rel = "Same origin"
        elif A["d"] == B["d"]:
            rel = "Same destination"
        elif A["d"] == B["o"] or B["d"] == A["o"]:
            rel = "Chained (one's destination is the other's origin)"
        else:
            rel = "No point in common"
        ca = evaluar_secuencia([(a, "P"), (a, "D")], ctx, False)["ciclo"]
        cb = evaluar_secuencia([(b, "P"), (b, "D")], ctx, False)["ciclo"]
        best = None
        for pat in _patrones(2):
            seq = [([a, b][i], k) for i, k in pat]
            ev = evaluar_secuencia(seq, ctx, True)
            if ev and (best is None or ev["ciclo"] < best[1]["ciclo"]):
                best = (seq, ev)
        f_m = max(A["f"], B["f"])
        ratio = f_m / min(A["f"], B["f"])
        ahorro_min = (ca * A["f"] + cb * B["f"] - best[1]["ciclo"] * f_m) if best else float("nan")
        if A["eleg"] != B["eleg"]:
            estado, motivo = "❌", "One is automatable and the other is not"
        elif best is None:
            estado, motivo = "❌", "Capacity: their loads do not fit together"
        elif ratio > p.tol_frecuencia + 1e-9:
            estado, motivo = "❌", f"Frequencies too different ({A['f']:.0f} vs {B['f']:.0f} trips/shift)"
        elif any(best[1]["entrega"][r] > p.uso_ventana * info[r]["w"] for r in (a, b)):
            estado, motivo = "❌", "Does not meet the delivery window"
        elif ahorro_min <= 0.5:
            estado, motivo = "❌", "Combining does not save time"
        else:
            estado, motivo = "✅", "Can be combined"
        juntas = ruta_circ[a] == ruta_circ[b]
        if rel == "No point in common" and not (ahorro_min > 0.5 and estado == "✅"):
            continue
        filas.append(dict(
            ruta_a=a, ruta_b=b, relacion=rel, estado=estado, motivo=motivo,
            ahorro_min_turno=None if best is None else ahorro_min,
            ahorro_m_viaje=None if best is None else (
                2 * dist(res["coords"], A["o"], A["d"]) + 2 * dist(res["coords"], B["o"], B["d"]) - best[1]["metros"]),
            quedaron_juntas="Yes" if juntas else "No"))
    df = pd.DataFrame(filas)
    if len(df):
        df = df.sort_values(["estado", "ahorro_min_turno"], ascending=[False, False]).reset_index(drop=True)
    return df


# =============================================================================
# 3. FLEET SIZE (FORMULA)
# =============================================================================
def dimensionar_formula(horas_auto_ano: float, p: Params) -> dict:
    """Robots = automatable workload hours / effective hours of one robot.
    Effective hours = calendar hours x availability x (1 - % charging) / (1 + congestion)."""
    h_robot = p.turnos * p.horas_turno * p.dias
    h_ef = h_robot * p.disponibilidad * (1 - p.pct_carga) / (1 + p.congestion)
    n_teo = horas_auto_ano / h_ef if h_ef > 0 else float("inf")
    n = 0 if horas_auto_ano <= 0 else max(1, math.ceil(n_teo - 1e-9))
    return dict(h_robot=h_robot, h_efectivas=h_ef, n_teorico=n_teo, n=n)


# =============================================================================
# 4. SHIFT SIMULATION
# =============================================================================
ESTADOS = {
    "mov_cargado": ("Delivering (loaded)", "#1f77b4"),
    "mov_vacio": ("Heading to pickup / returning (empty)", "#7f7f7f"),
    "servicio": ("Loading / unloading material", "#ff9f1c"),
    "cargando": ("Charging battery", "#2ca02c"),
    "espera": ("Waiting for orders", "#a9b4c2"),
    "incidente": ("Human intervention", "#d62728"),
    "fuera": ("Out of service (failure / maintenance)", "#8c564b"),
}


@dataclass
class CtxSim:
    coords: dict
    info: dict
    p: Params
    dock: str

    @property
    def vel(self):
        return self.p.vel_m_min

    @property
    def cons(self):          # battery % per minute while working
        return 100.0 / (self.p.autonomia_h * 60.0)

    @property
    def recarga(self):       # battery % per minute while charging
        return 100.0 / (self.p.carga_completa_h * 60.0)


def estacion_carga(est: pd.DataFrame, rut: pd.DataFrame) -> str:
    m = est[est["tipo"].astype(str).str.lower().str.contains("charg|carga")]
    if len(m):
        return m.iloc[0]["estacion"]
    return rut["origen"].value_counts().index[0]


def circuitos_para_sim(res: dict, consolidado: bool, p: Params) -> list[dict]:
    """List of circuits the robots will operate (only the automatable ones)."""
    info, coords = res["info"], res["coords"]
    ctx = Ctx(coords, info, p)
    out = []
    if consolidado:
        for cid, d in res["detalle"].items():
            if d["eleg"]:
                out.append(dict(id=cid, seq=d["seq"], f=d["f"], ciclo=d["ciclo"], reqs=d["reqs"]))
    else:
        for rid, r in info.items():
            if r["eleg"]:
                seq = [(rid, "P"), (rid, "D")]
                ev = evaluar_secuencia(seq, ctx, False)
                out.append(dict(id=rid, seq=seq, f=r["f"], ciclo=ev["ciclo"], reqs=[rid]))
    for c in out:
        r0, k0 = c["seq"][0]
        c["home"] = info[r0]["o"]
    return out


def generar_ordenes(circs: list[dict], T: float, seed: int) -> list[dict]:
    """Transport orders: each circuit is requested 'f' times per shift, spread over the shift."""
    rng = np.random.default_rng(seed)
    ords = []
    for c in circs:
        n = max(1, int(round(c["f"])))
        paso = T / n
        off = rng.uniform(0, paso)
        for k in range(n):
            t = off + k * paso + rng.normal(0, 0.08 * paso)
            ords.append(dict(circ=c["id"], t=float(min(max(t, 0.0), T - 1.0))))
    ords.sort(key=lambda o: o["t"])
    for i, o in enumerate(ords):
        o["oid"] = i
    return ords


class _R:
    """State of one robot during the simulation."""
    __slots__ = ("id", "pos", "t", "bat", "segs", "busy", "carga_t", "carga_n", "metros", "interv",
                 "down", "nd", "fuera_t")

    def __init__(self, rid, pos, down=()):
        self.id, self.pos, self.t, self.bat = rid, pos, 0.0, 100.0
        self.segs, self.busy, self.carga_t, self.carga_n, self.metros, self.interv = [], 0.0, 0.0, 0, 0.0, 0
        self.down, self.nd, self.fuera_t = list(down), 0, 0.0   # down = [(start, duration)] failures/maintenance

    def clone(self):
        c = _R(self.id, self.pos, self.down)
        c.t, c.bat, c.nd = self.t, self.bat, self.nd
        return c


def _seg(s: _R, k, t1, b1, a, b=None, cargado=False, rec=False):
    if rec and t1 > s.t + 1e-9:
        s.segs.append(dict(k=k, t0=s.t, t1=t1, b0=s.bat, b1=b1, a=a, b=b or a, cargado=cargado))
    s.t, s.bat = t1, b1


def _esperar(s, hasta, ctx, rec):
    if hasta > s.t:
        dur = hasta - s.t
        _seg(s, "espera", hasta, max(0.0, s.bat - dur * ctx.cons * 0.2), s.pos, rec=rec)


def _cargar(s, objetivo, ctx, rec, hasta=None):
    if s.bat >= objetivo - 1e-9:
        return
    dur = (objetivo - s.bat) / ctx.recarga
    if hasta is not None:
        dur = min(dur, max(0.0, hasta - s.t))
    if dur <= 1e-9:
        return
    s.carga_t += dur
    s.carga_n += 1
    _seg(s, "cargando", s.t + dur, min(100.0, s.bat + dur * ctx.recarga), s.pos, rec=rec)


def _ir(s, destino, cargado, ctx, rng, esperado, rec):
    if s.pos == destino:
        return
    m = dist(ctx.coords, s.pos, destino)
    f = 1 + ctx.p.congestion / 2 if esperado else 1 + rng.uniform(0, ctx.p.congestion)
    dur = m / ctx.vel * f
    s.busy += dur
    s.metros += m
    _seg(s, "mov_cargado" if cargado else "mov_vacio", s.t + dur,
         max(0.0, s.bat - dur * ctx.cons), s.pos, destino, cargado, rec)
    s.pos = destino


def _servicio(s, dur, ctx, rec, kind="servicio"):
    if dur <= 0:
        return
    s.busy += dur
    consumo = 0.5 if kind == "servicio" else 0.2
    _seg(s, kind, s.t + dur, max(0.0, s.bat - dur * ctx.cons * consumo), s.pos, rec=rec)


def _aplicar_fallas(s: _R, hasta: float, ctx, rec):
    """If the robot is due a failure/maintenance before 'hasta', it takes it as soon as it is free."""
    while s.nd < len(s.down) and s.down[s.nd][0] <= hasta:
        ini, dur = s.down[s.nd]
        s.nd += 1
        _esperar(s, ini, ctx, rec)
        s.fuera_t += dur
        _seg(s, "fuera", s.t + dur, max(0.0, s.bat - dur * ctx.cons * 0.2), s.pos, rec=rec)


def _plan(s: _R, orden, circ, ctx: CtxSim, rng, esperado: bool, rec: bool):
    p, dock, vel = ctx.p, ctx.dock, ctx.vel
    to = orden["t"]
    # 1) While there is no order: failure/maintenance if due, otherwise wait or charge (opportunistic)
    if s.t < to:
        _aplicar_fallas(s, to - 1e-6, ctx, rec)       # failures that happen while the robot was idle
        if s.t < to:
            gap = to - s.t
            if s.bat < 60.0:
                tdock = dist(ctx.coords, s.pos, dock) / vel
                if gap >= tdock + 3:
                    _ir(s, dock, False, ctx, rng, True, rec)
                    _cargar(s, 100.0, ctx, rec, hasta=to)
            _esperar(s, to, ctx, rec)
    else:
        _aplicar_fallas(s, s.t, ctx, rec)             # it was busy: the failure arrives when it finishes
    hub = circ["home"]
    fexp = 1 + p.congestion / 2
    cic = circ["ciclo"] * fexp
    # 2) Is the battery enough to go, run the circuit and return to charge, without touching the reserve?
    need = (dist(ctx.coords, s.pos, hub) / vel * fexp + cic + dist(ctx.coords, hub, dock) / vel * fexp) * ctx.cons + p.reserva_bateria
    if s.bat < need:
        _ir(s, dock, False, ctx, rng, esperado, rec)
        need2 = (dist(ctx.coords, dock, hub) / vel * fexp + cic + dist(ctx.coords, hub, dock) / vel * fexp) * ctx.cons + p.reserva_bateria
        _cargar(s, min(100.0, max(90.0, need2 + 5.0)), ctx, rec)
    # 3) Go to the pickup point and run the circuit
    _ir(s, hub, False, ctx, rng, esperado, rec)
    t_llegada = s.t
    carga = 0.0
    entregas = {}
    seq = circ["seq"]
    inc = -1
    if not esperado and rng.random() < p.prob_intervencion:
        inc = int(rng.integers(len(seq)))
    for i, (rid, k) in enumerate(seq):
        r = ctx.info[rid]
        est = r["o"] if k == "P" else r["d"]
        _ir(s, est, carga > 0, ctx, rng, esperado, rec)
        _servicio(s, r["svc"], ctx, rec)
        if i == inc:
            _servicio(s, float(rng.uniform(4, 10)), ctx, rec, kind="incidente")
            s.interv += 1
        if k == "P":
            carga += r["q"]
        else:
            carga -= r["q"]
            entregas[rid] = s.t
    _ir(s, hub, False, ctx, rng, esperado, rec)
    return dict(llegada=t_llegada, entregas=entregas, fin=s.t)


def simular(circs: list[dict], ordenes: list[dict], ctx: CtxSim, n_robots: int, seed: int = 0,
            registrar: bool = False) -> dict:
    rng = np.random.default_rng(seed + 7919)
    by_id = {c["id"]: c for c in circs}
    T0 = ctx.p.horas_turno * 60.0
    total_down = (1 - ctx.p.disponibilidad) * T0
    robots = []
    for i in range(n_robots):
        bloques = []
        if total_down > 0:
            dur = total_down / 2
            for ini in sorted(rng.uniform(0.05 * T0, 0.95 * T0 - dur, 2)):
                bloques.append((float(ini), dur))
            if bloques[1][0] < bloques[0][0] + dur:       # so that they do not overlap
                bloques[1] = (bloques[0][0] + dur + 1.0, dur)
        robots.append(_R(f"AMR-{i + 1}", ctx.dock, bloques))
    resultados = []
    for o in ordenes:
        circ = by_id[o["circ"]]
        mejor = None
        for rb in robots:
            c = rb.clone()
            r = _plan(c, o, circ, ctx, rng, True, False)
            if mejor is None or r["fin"] < mejor[0] - 1e-9:
                mejor = (r["fin"], rb)
        rb = mejor[1]
        r = _plan(rb, o, circ, ctx, rng, False, registrar)
        resultados.append(dict(oid=o["oid"], circ=o["circ"], t=o["t"], robot=rb.id, llegada=r["llegada"],
                               entregas=r["entregas"], fin=r["fin"]))
    T = ctx.p.horas_turno * 60.0
    H = max([T] + [r["fin"] for r in resultados])
    for rb in robots:     # end of shift: wait or charge opportunistically until the end
        _aplicar_fallas(rb, H - 1.0, ctx, registrar)
        if rb.t < H:
            if rb.bat < 60.0:
                tdock = dist(ctx.coords, rb.pos, ctx.dock) / ctx.vel
                if H - rb.t >= tdock + 3:
                    _ir(rb, ctx.dock, False, ctx, rng, True, registrar)
                    _cargar(rb, 100.0, ctx, registrar, hasta=H)
            _esperar(rb, H, ctx, registrar)

    # --- KPIs (the same ones the paper asks for in the pilot, section 4.4)
    tot = tarde = 0
    retrasos = []
    for r in resultados:
        for rid, te in r["entregas"].items():
            tot += 1
            venc = r["t"] + ctx.info[rid]["w"]
            r.setdefault("vence", {})[rid] = venc
            if te > venc + 1e-9:
                tarde += 1
                retrasos.append(te - venc)
    espera_pick = [r["llegada"] - r["t"] for r in resultados]
    kpis = dict(
        ordenes=len(resultados), entregas=tot,
        puntualidad=(1 - tarde / tot) if tot else 1.0,
        retraso_medio=float(np.mean(retrasos)) if retrasos else 0.0,
        espera_max=float(max(espera_pick)) if espera_pick else 0.0,
        espera_media=float(np.mean(espera_pick)) if espera_pick else 0.0,
        utilizacion=sum(r.busy for r in robots) / (n_robots * H) if n_robots else 0.0,
        tiempo_carga=sum(r.carga_t for r in robots) / (n_robots * H) if n_robots else 0.0,
        cargas=sum(r.carga_n for r in robots),
        disponibilidad=1 - sum(r.fuera_t for r in robots) / (n_robots * H) if n_robots else 1.0,
        intervenciones=sum(r.interv for r in robots),
        metros=sum(r.metros for r in robots),
        horas_robot=sum(r.busy for r in robots) / 60.0,
        horizonte=H,
    )
    return dict(resultados=resultados, robots=robots, kpis=kpis, T=T, H=H)


def barrido_flota(circs: list[dict], ctx: CtxSim, n_min: int, n_max: int, seeds=range(8)) -> pd.DataFrame:
    T = ctx.p.horas_turno * 60.0
    filas = []
    ordenes_por_seed = {s: generar_ordenes(circs, T, s) for s in seeds}
    for n in range(max(1, n_min), n_max + 1):
        ks = [simular(circs, ordenes_por_seed[s], ctx, n, s)["kpis"] for s in seeds]
        filas.append(dict(
            robots=n,
            puntualidad=float(np.mean([k["puntualidad"] for k in ks])),
            puntualidad_peor=float(np.min([k["puntualidad"] for k in ks])),
            utilizacion=float(np.mean([k["utilizacion"] for k in ks])),
            tiempo_carga=float(np.mean([k["tiempo_carga"] for k in ks])),
            espera_media=float(np.mean([k["espera_media"] for k in ks])),
        ))
    return pd.DataFrame(filas)


def flota_recomendada(circs: list[dict], ctx: CtxSim, n_formula: int, seeds=range(8)):
    """Finds the smallest fleet that meets the on-time target in ALL simulated shifts
    (not only on average), starting near the formula."""
    if not circs:
        return 0, pd.DataFrame(columns=["robots", "puntualidad"])
    objetivo = ctx.p.objetivo_puntualidad
    n_min = max(1, n_formula - 2)
    n_max = max(n_formula + 3, n_min + 4)
    df = barrido_flota(circs, ctx, n_min, n_max, seeds)
    while not (df["puntualidad_peor"] >= objetivo).any() and n_max < 40:
        n_max += 3
        df = barrido_flota(circs, ctx, n_min, n_max, seeds)
    ok = df[df["puntualidad_peor"] >= objetivo]
    rec = int(ok["robots"].iloc[0]) if len(ok) else int(df["robots"].iloc[-1])
    return rec, df


# =============================================================================
# 5. FINANCIAL MODEL  (Figure 2 of the paper, generalised)
# =============================================================================
@dataclass(frozen=True)
class SupFin:
    fte0: float = 30                 # paid positions today in internal transport (all shifts)
    coste_puesto: float = 20000.0    # € per position per year
    horas_puesto: float = 1800.0     # paid hours per position per year
    conversion: float = 1.0          # % of the freed hours that really turns into fewer positions
    residual: float = 0.20           # % of the automated work that still needs a person
    precio_robot: float = 60000.0    # € per robot (purchase)
    puesta_marcha: float = 15000.0   # € one-off (commissioning)
    sw_mant_robot: float = 10800.0   # € per robot per year (software + maintenance)  [54,000 / 5 from the paper]
    otros_opex: float = 5000.0       # € per year
    sub_robot: float = 36000.0       # € per robot per year (full-service subscription)  [180,000 / 5 from the paper]
    anos: int = 5
    costo_consolidacion: float = 0.0  # € one-off (the paper leaves it out)


def _redondear(x: float) -> int:
    return int(math.floor(x + 0.5))


# Scenario names (they are dictionary keys used by the UI and the charts)
ESC_MANUAL = "Manual (today)"
ESC_CONSOL = "Consolidation only"
ESC_RENTA = "Consolidation + subscription"
ESC_COMPRA = "Consolidation + purchase"


def modelo_financiero(tot: dict, n_robots: int, f: SupFin, fte_manual: tuple | None = None) -> dict:
    """tot = totals from consolidar(): h0, h1, h1a, h1m, entregas_ano."""
    h0, h1, h1a, h1m = tot["h0"], tot["h1"], tot["h1a"], tot["h1m"]
    # Positions: scaled with the measured workload
    if fte_manual is not None:
        fte0, fte1, fte2 = fte_manual
    else:
        fte0 = f.fte0
        red_consol = (1 - h1 / h0) if h0 else 0.0
        fte1 = _redondear(fte0 * (1 - f.conversion * red_consol))
        humano_tras_auto = (h1m + f.residual * h1a) / h1 if h1 else 1.0
        fte2 = _redondear(fte1 * humano_tras_auto)
    c = f.coste_puesto
    manual = fte0 * c
    consol = fte1 * c
    renta = fte2 * c + n_robots * f.sub_robot + f.otros_opex
    compra = fte2 * c + n_robots * f.sw_mant_robot + f.otros_opex
    capex = n_robots * f.precio_robot + f.puesta_marcha
    ahorro_compra = consol - compra
    ahorro_renta = consol - renta
    payback = capex / ahorro_compra if ahorro_compra > 0 else float("inf")
    evitados = fte1 - fte2
    be_renta = (n_robots * f.sub_robot + f.otros_opex) / evitados if evitados > 0 else float("inf")
    entregas = max(tot.get("entregas_ano", 0), 1)
    anos = list(range(0, f.anos + 1))
    acum = {
        ESC_MANUAL: [manual * t for t in anos],
        ESC_CONSOL: [consol * t + f.costo_consolidacion for t in anos],
        ESC_RENTA: [renta * t + f.costo_consolidacion for t in anos],
        ESC_COMPRA: [capex + compra * t + f.costo_consolidacion for t in anos],
    }
    anual = {ESC_MANUAL: manual, ESC_CONSOL: consol, ESC_RENTA: renta, ESC_COMPRA: compra}
    total_h = {k: v[-1] for k, v in acum.items()}
    mejor = min(total_h, key=total_h.get)
    return dict(
        fte0=fte0, fte1=fte1, fte2=fte2, evitados=evitados, manual=manual, consol=consol, renta=renta, compra=compra,
        capex=capex, ahorro_compra=ahorro_compra, ahorro_renta=ahorro_renta, payback=payback,
        be_renta=be_renta, anual=anual, acum=acum, anos=anos, total_h=total_h, mejor=mejor,
        por_entrega={k: v / entregas for k, v in anual.items()}, entregas=entregas, n_robots=n_robots,
        util_personal=(h0 / (fte0 * f.horas_puesto)) if fte0 else float("nan"),
    )


def sensibilidad_payback(tot: dict, n_robots: int, f: SupFin, fte: tuple, costes) -> list[float]:
    fte0, fte1, fte2 = fte
    capex = n_robots * f.precio_robot + f.puesta_marcha
    out = []
    for c in costes:
        ahorro = (fte1 - fte2) * c - n_robots * f.sw_mant_robot - f.otros_opex
        out.append(capex / ahorro if ahorro > 0 else float("nan"))
    return out
