"""
ROUTA Robotics - Internal transport optimiser
=============================================
Demonstration tool for the term paper "Business Value of Internal Transport Automation
through ROUTA Robotics" (CBS International Business School, Group 2).

How it is used (summary):
  Step 0    Load your data (Excel template: stations and routes)
  Module 1  Route consolidation      -> how much work is left over?
  Module 2  Robot simulator          -> how many robots, and how do they operate?
  Module 3  Savings calculator       -> manual vs consolidation vs subscription vs purchase

Run:  streamlit run app.py
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import streamlit as st

import archivos as A
import graficos as G
import modelos as M

st.set_page_config(page_title="ROUTA Robotics · Internal transport optimiser", page_icon="🤖", layout="wide")

CSS = """
<style>
.block-container {padding-top: 1.3rem; max-width: 1450px;}
.hero {background: linear-gradient(135deg,#12395d 0%,#1f4e79 60%,#2f80c9 100%); color:white; padding:18px 26px; border-radius:14px; margin-bottom:10px;}
.hero .t {font-size:29px; font-weight:800; letter-spacing:.2px;}
.hero .s {font-size:15.5px; opacity:.93; margin-top:3px;}
.pasos {display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin:8px 0 12px 0;}
.paso {background:#f0f5fa; border:1px solid #d5e2ef; border-radius:12px; padding:10px 13px;}
.paso .n {display:inline-block; width:26px; height:26px; line-height:26px; text-align:center; border-radius:50%; background:#1f4e79; color:white; font-weight:700; margin-right:8px;}
.paso b {font-size:15.5px; color:#12395d;}
.paso small {display:block; color:#4b5d6f; margin-top:5px; font-size:12.8px; line-height:1.35;}
.explica {background:#f4f9ff; border-left:5px solid #2f80c9; border-radius:8px; padding:12px 18px; margin:6px 0 14px 0;}
.explica .t {font-size:20px; font-weight:800; color:#12395d; margin-bottom:8px;}
.explica .g {display:grid; grid-template-columns:repeat(3,1fr); gap:18px; font-size:14px; line-height:1.5;}
.cadena {display:flex; align-items:stretch; justify-content:space-between; gap:8px; margin:6px 0 14px 0;}
.cadena .c {flex:1; text-align:center; background:#f0f5fa; border:1px solid #d5e2ef; border-radius:12px; padding:12px 8px;}
.cadena .c .v {font-size:40px; font-weight:800; color:#12395d; line-height:1.1;}
.cadena .c .l {font-size:13px; color:#4b5d6f; line-height:1.35;}
.cadena .f {font-size:28px; color:#2f80c9; align-self:center;}
.esc {border:1px solid #d5e2ef; border-radius:12px; padding:12px 14px; background:white; min-height:168px;}
.esc.ganador {border:2px solid #2a9d8f; background:#f2fbf9;}
.esc .n {font-weight:800; color:#12395d; font-size:15px;}
.esc .v {font-size:27px; font-weight:800; color:#1b2a3a; margin:2px 0;}
.esc .d {font-size:12.8px; color:#4b5d6f; line-height:1.45;}
.esc .b {display:inline-block; background:#2a9d8f; color:white; font-size:11.5px; font-weight:700; padding:2px 8px; border-radius:10px; margin-top:6px;}
.nota {font-size:12.8px; color:#5b6b7b;}
div[data-testid="stMetricValue"] {font-size: 1.55rem;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


def h(s: str) -> str:
    """Removes line breaks/indentation so Markdown does not treat the HTML as code."""
    return "".join(line.strip() for line in s.splitlines())


def plural(n, palabra):
    return f"{n} {palabra}" + ("" if n == 1 else "s")


def fn(x, d=0):
    return f"{x:,.{d}f}"


def eur(x):
    return ("−" if x < 0 else "") + f"€{abs(x):,.0f}"


def explica(titulo, que, pregunta, leer):
    st.markdown(h(f"""
    <div class="explica"><div class="t">{titulo}</div><div class="g">
    <div><b>🔧 What does it do?</b><br>{que}</div>
    <div><b>❓ What question does it answer?</b><br>{pregunta}</div>
    <div><b>👀 How to read it</b><br>{leer}</div></div></div>"""), unsafe_allow_html=True)


def cadena(items):
    partes = []
    for i, (v, l, n) in enumerate(items):
        if i:
            partes.append('<div class="f">➜</div>')
        partes.append(f'<div class="c"><div class="v">{v}</div><div class="l"><b>{l}</b><br>{n}</div></div>')
    st.markdown(h('<div class="cadena">' + "".join(partes) + "</div>"), unsafe_allow_html=True)


# Column names of the Excel report (internal names are Spanish; the report is in English)
COLS_CIRC = {"circuito": "circuit", "tipo": "operated_by", "rutas": "routes", "n_rutas": "n_routes", "recorrido": "path",
             "frecuencia": "trips_per_shift", "ciclo_min": "cycle_min", "metros": "metres_per_trip",
             "carga_max_kg": "max_load_kg", "uso_capacidad": "capacity_use", "uso_ventana": "window_use",
             "antes_min_turno": "before_min_per_shift", "despues_min_turno": "after_min_per_shift",
             "horas_antes": "hours_per_year_before", "horas_despues": "hours_per_year_after",
             "ahorro_h": "hours_saved", "ahorro_pct": "saving_pct"}
COLS_RUTAS = {"ruta": "route", "circuito": "circuit", "origen": "origin", "destino": "destination", "carga_kg": "load_kg",
              "frecuencia": "trips_per_shift", "ventana_min": "window_min", "metros_ciclo": "metres_per_cycle",
              "transporte_min": "travel_min", "servicio_min": "service_min", "ciclo_min": "cycle_min",
              "horas_ano": "hours_per_year", "tipo": "operated_by", "descripcion": "description"}
NOMBRES_SUPUESTOS = {
    "turnos": "Shifts per day", "horas_turno": "Hours per shift", "dias": "Operating days per year",
    "capacidad_kg": "Capacity per trip (kg)", "velocidad_ms": "Average speed (m/s)", "autonomia_h": "Battery autonomy (h)",
    "carga_completa_h": "Full charge time (h)", "disponibilidad": "Robot availability (fraction)",
    "congestion": "Aisle congestion (fraction)", "reserva_bateria": "Battery reserve (%)",
    "tol_frecuencia": "Max frequency ratio between merged routes", "max_rutas": "Max routes per circuit",
    "uso_ventana": "Max use of the delivery window (fraction)", "objetivo_puntualidad": "On-time delivery target (fraction)",
    "prob_intervencion": "Human intervention probability per order (fraction)",
    "fte0": "Paid positions today", "coste_puesto": "Annual cost per position (€)",
    "horas_puesto": "Paid hours per position per year", "conversion": "Share of freed hours that cuts payroll",
    "residual": "Share of automated work still done by a person", "precio_robot": "Price per robot (€)",
    "puesta_marcha": "Commissioning, one-off (€)", "sw_mant_robot": "Software + maintenance per robot per year (€)",
    "otros_opex": "Other operating costs per year (€)", "sub_robot": "Subscription per robot per year (€)",
    "anos": "Analysis horizon (years)", "costo_consolidacion": "One-off consolidation cost (€)"}


# =============================================================================
# CACHED CALCULATIONS (so the interface responds quickly when controls are moved)
# =============================================================================
@st.cache_data(show_spinner=False)
def _consolidar(est, rut, p):
    return M.consolidar(est, rut, p)


@st.cache_data(show_spinner=False)
def _parejas(est, rut, p):
    return M.evaluar_parejas(est, rut, p, M.consolidar(est, rut, p))


@st.cache_data(show_spinner="Simulating shifts to size the fleet…")
def _dimensionar(est, rut, p, consolidado: bool):
    res = M.consolidar(est, rut, p)
    ctx = M.CtxSim(res["coords"], res["info"], p, M.estacion_carga(est, rut))
    circs = M.circuitos_para_sim(res, consolidado, p)
    horas = res["totales"]["h1a"] if consolidado else res["totales"]["h0a"]
    f = M.dimensionar_formula(horas, p)
    rec, df = M.flota_recomendada(circs, ctx, f["n"])
    return f, rec, df, len(circs)


def _preparar_sim(est, rut, p, consolidado, n, seed, registrar):
    res = M.consolidar(est, rut, p)
    ctx = M.CtxSim(res["coords"], res["info"], p, M.estacion_carga(est, rut))
    circs = M.circuitos_para_sim(res, consolidado, p)
    ords = M.generar_ordenes(circs, p.horas_turno * 60.0, seed)
    sim = M.simular(circs, ords, ctx, n, seed, registrar=registrar)
    return res, ctx, circs, sim


@st.cache_data(show_spinner="Preparing the animation…", max_entries=6)
def _simulacion(est, rut, p, consolidado: bool, n: int, seed: int, ms: int, mostrar: bool):
    res, ctx, circs, sim = _preparar_sim(est, rut, p, consolidado, n, seed, True)
    return dict(kpis=sim["kpis"], anim=G.animacion(est, res, circs, sim, ctx, 2.0, ms, 6, mostrar),
                gantt=G.gantt_robots(sim), n_circs=len(circs))


@st.cache_data(show_spinner=False)
def _kpis_sim(est, rut, p, consolidado: bool, n: int, seed: int):
    return _preparar_sim(est, rut, p, consolidado, n, seed, False)[3]["kpis"]


R: dict = {}   # results shared between tabs (filled in on every run)


# =============================================================================
# HEADER
# =============================================================================
def cabecera():
    st.markdown(h("""
    <div class="hero"><div class="t">🤖 ROUTA Robotics · Internal transport optimiser</div>
    <div class="s">Upload your plant's routes → consolidate what repeats → simulate the robots → see your potential savings</div></div>
    <div class="pasos">
      <div class="paso"><span class="n">0</span><b>Load your data</b><small>Excel template with your plant's stations and routes.</small></div>
      <div class="paso"><span class="n">1</span><b>Consolidate routes</b><small>How many transport hours are left over just by reorganising?</small></div>
      <div class="paso"><span class="n">2</span><b>Simulate the robots</b><small>How many robots are needed and how do they work during a shift?</small></div>
      <div class="paso"><span class="n">3</span><b>Calculate the savings</b><small>Manual vs. consolidation vs. subscription vs. purchase: which pays off?</small></div>
    </div>"""), unsafe_allow_html=True)


# =============================================================================
# SIDEBAR: ASSUMPTIONS
# =============================================================================
def barra_lateral() -> M.Params:
    with st.sidebar:
        st.header("⚙️ Plant assumptions")
        st.caption("Change any value and everything is recalculated live.")
        with st.expander("🕒 Plant shifts", expanded=True):
            turnos = st.slider("Shifts per day", 1, 3, 3, help="Shift pattern: data requested by the paper (section 4.3).")
            horas = st.slider("Hours per shift", 6, 12, 8)
            dias = st.slider("Operating days per year", 150, 365, 250)
        with st.expander("🤖 Robot and travel", expanded=True):
            cap = st.slider("Load capacity per trip (kg)", 200, 2000, 1000, 50,
                            help="Maximum a single trip can carry. It defines which routes can be combined and which fit on a robot.")
            vel = st.slider("Average travel speed (m/s)", 0.5, 2.0, 1.0, 0.1,
                            help="Real average on the shop floor (includes shared aisles). It is used equally for today's process and for the robots.")
            aut = st.slider("Battery autonomy (hours)", 4.0, 12.0, 8.0, 0.5, help="Hours of continuous work on a full battery.")
            carga_h = st.slider("Full charge time (hours)", 0.5, 3.0, 1.2, 0.1)
            disp = st.slider("Robot availability (%)", 70, 99, 90, help="% of the time the robot is operational (the rest: failures and maintenance).")
            cong = st.slider("Aisle congestion (%)", 0, 40, 15, help="Extra travel time due to traffic and waiting.")
        with st.expander("🔀 Consolidation rules", expanded=False):
            tol = st.slider("Maximum frequency difference between routes", 1.0, 3.0, 1.5, 0.1,
                            help="1.5 = only routes whose frequency differs by no more than 1.5 times are combined.")
            maxr = st.slider("Maximum routes per circuit", 2, 4, 3)
            uso = st.slider("Maximum use of the delivery window (%)", 30, 100, 70,
                            help="The circuit must deliver within this % of the window; the rest is a cushion for waiting and traffic.")
        with st.expander("🎯 Service target", expanded=False):
            obj = st.slider("On-time delivery target (%)", 80, 100, 95)
            pint = st.slider("Human intervention probability per order (%)", 0, 10, 2)
        st.divider()
        st.caption("The default values are reasonable assumptions; in the pilot they are replaced by measurements (paper, section 4.4).")
    return M.Params(turnos=turnos, horas_turno=float(horas), dias=dias, capacidad_kg=float(cap), velocidad_ms=float(vel),
                    autonomia_h=float(aut), carga_completa_h=float(carga_h), disponibilidad=disp / 100, congestion=cong / 100,
                    tol_frecuencia=float(tol), max_rutas=int(maxr), uso_ventana=uso / 100, objetivo_puntualidad=obj / 100,
                    prob_intervencion=pint / 100)


# =============================================================================
# STEP 0 · DATA
# =============================================================================
TABLA_DATOS = """
| Data requested by the paper (section 4.3) | Where it goes in the template | What ROUTA uses it for |
|---|---|---|
| Floor plans | **Stations** sheet: `x_m`, `y_m` (metres) | Calculate distances and draw the map |
| Pickup and delivery points | **Routes** sheet: `origin`, `destination` | Detect routes that look alike |
| Payload weights | `load_kg` | Respect the robot's capacity |
| Trip frequency | `trips_per_shift` | Measure the workload without breaking the frequencies |
| Shift pattern | Left-hand panel of the tool | Convert "trips per shift" into "hours per year" |
| Delivery windows | `window_min` | Keep the material arriving on time |
| Timestamps (loading, unloading, waiting) | `load_unload_min`, `wait_min` | Measure the full cycle of every trip |
"""


def pantalla_datos(p: M.Params):
    explica("📥 Step 0 · Load your plant's data",
            "Reads your company's stations (points on the floor plan) and internal routes and checks that they are complete and consistent.",
            "What data does ROUTA need and how do I hand it over? Download the template here, fill it in and upload it.",
            "If everything shows ✅ you can go to Module 1. If there is a ❌, the message says which row to fix. You can also edit the tables right here.")
    with st.expander("📋 What data does ROUTA ask for? (according to the paper, section 4.3)", expanded=True):
        st.markdown(TABLA_DATOS)
        st.caption("Privacy: no operator names or personal data are requested; only route data "
                   "(data minimisation, GDPR Arts. 5 and 25, cited in the paper).")

    c1, c2 = st.columns([1.15, 1])
    with c1:
        fuente = st.radio("Which data do you want to work with?",
                          ["📦 Example data (fictitious plant)", "📤 Upload my company's data"], key="fuente")
    with c2:
        st.markdown("**Downloads**")
        d1, d2 = st.columns(2)
        d1.download_button("⬇️ Empty template (.xlsx)", A.plantilla_vacia_bytes(), "ROUTA_data_template.xlsx",
                           help="Excel file with instructions and examples. Fill it in and upload it here.", width="stretch")
        d2.download_button("⬇️ Example data (.xlsx)", A.ejemplo_bytes(), "ROUTA_example_data.xlsx",
                           help="The same example the tool uses: handy to show how a file is uploaded.", width="stretch")

    if fuente.startswith("📦"):
        raw_e, raw_r, sig = A.estaciones_ejemplo(), A.rutas_ejemplo(), "ejemplo"
        st.info("You are looking at a **fictitious plant** (12 stations, 28 routes), calibrated to resemble the paper's hypothetical scenario. "
                "These are not measured Bosch data.")
    else:
        files = st.file_uploader("Upload your file: an Excel file with the *Stations* and *Routes* sheets, or two CSV files (one of each)",
                                 type=["xlsx", "xls", "csv"], accept_multiple_files=True)
        if not files:
            st.warning("You have not uploaded any files yet. Download the **template**, fill it in and drag it here. "
                       "In the meantime you can switch to *Example data*.")
            return None, None, None
        raw_e, raw_r, err = A.leer_subidas([(f.name, f.getvalue()) for f in files])
        if err:
            st.error(err)
            return None, None, None
        sig = tuple((f.name, f.size) for f in files)

    # Version of the source data (to reset the editable tables when the file changes)
    if st.session_state.get("sig") != sig:
        st.session_state["sig"] = sig
        st.session_state["ver"] = st.session_state.get("ver", 0) + 1
    ver = st.session_state["ver"]

    est0, rut0, prob0 = M.validar_datos(raw_e, raw_r)
    if est0 is None:
        for nivel, txt in prob0:
            (st.error if nivel == "error" else st.warning)(txt)
        return None, None, None
    base_r = rut0.copy()
    base_r["automatizable"] = np.where(base_r["automatizable"], "Yes", "No")

    st.markdown("#### Review and edit your data")
    st.caption("You can change any cell and add or delete rows: the tool recalculates everything instantly.")
    e1, e2 = st.columns([1, 2.2])
    with e1:
        st.markdown("**Stations** (floor plan)")
        est_ed = st.data_editor(est0, key=f"ed_est_{ver}", num_rows="dynamic", hide_index=True, width="stretch", height=380,
                                column_config={"estacion": st.column_config.TextColumn("Station", required=True),
                                               "x_m": st.column_config.NumberColumn("x (m)", format="%.0f"),
                                               "y_m": st.column_config.NumberColumn("y (m)", format="%.0f"),
                                               "tipo": st.column_config.TextColumn("Type")})
    with e2:
        st.markdown("**Routes** (one row per route)")
        opciones = [str(x) for x in est_ed["estacion"].dropna() if str(x).strip()]
        rut_ed = st.data_editor(base_r, key=f"ed_rut_{ver}", num_rows="dynamic", hide_index=True, width="stretch", height=380,
                                column_config={
                                    "ruta": st.column_config.TextColumn("Route", required=True, width="small"),
                                    "origen": st.column_config.SelectboxColumn("Origin", options=opciones),
                                    "destino": st.column_config.SelectboxColumn("Destination", options=opciones),
                                    "carga_kg": st.column_config.NumberColumn("Load (kg)", format="%.0f"),
                                    "viajes_por_turno": st.column_config.NumberColumn("Trips / shift", format="%.0f"),
                                    "ventana_min": st.column_config.NumberColumn("Window (min)", format="%.0f"),
                                    "carga_descarga_min": st.column_config.NumberColumn("Load+unload (min)", format="%.1f"),
                                    "espera_min": st.column_config.NumberColumn("Wait (min)", format="%.1f"),
                                    "automatizable": st.column_config.SelectboxColumn("Automatable?", options=["Yes", "No"]),
                                    "descripcion": st.column_config.TextColumn("Description")})
    if st.button("↺ Restore the original data"):
        st.session_state["ver"] += 1
        st.rerun()

    est, rut, prob = M.validar_datos(est_ed, rut_ed)
    st.markdown("#### Data quality check")
    for nivel, txt in prob:
        icono = {"ok": "✅", "aviso": "⚠️", "error": "❌"}[nivel]
        st.markdown(f"{icono} {txt}")
    if est is None:
        st.error("Fix the errors marked with ❌ to continue.")
        return None, None, None

    res = _consolidar(est, rut, p)
    for a in res["avisos"]:
        st.markdown(f"⚠️ {a}")
    st.markdown("#### Summary of what was loaded")
    k = st.columns(5)
    k[0].metric("Stations", len(est))
    k[1].metric("Routes", len(rut))
    k[2].metric("Trips per shift", fn(rut["viajes_por_turno"].sum()))
    k[3].metric("Routes that could be robot-run", int(res["rutas"]["tipo"].str.contains("Robot").sum()),
                help="Marked as automatable and with a load within the capacity.")
    k[4].metric("Measured transport work", f"{fn(res['totales']['h0'])} h/year",
                help="Σ (cycle time × trips) × shifts × days. This is the paper's 'workload' (section 3).")
    st.plotly_chart(G.mapa_antes(est, res, "Your plant's floor plan and current routes (blue = automatable, orange = needs a person)"),
                    width="stretch", key="mapa_datos")
    st.caption("Each arrow is a route (only the outbound leg is drawn). Where several lines run together there are repeated paths: that is the opportunity to consolidate.")
    return est, rut, res


# =============================================================================
# MODULE 1 · CONSOLIDATION
# =============================================================================
def pantalla_consolidacion(est, rut, p, res):
    tot = res["totales"]
    explica("🔀 Module 1 · Route consolidation",
            "Looks for routes that can be run in the same trip (same origin, same destination or chained) and merges them into <b>circuits</b>.",
            "How many transport hours are left over just by reorganising, <u>before buying a single robot</u>?",
            "Left: today. Right: the proposal. The parallel stretches on the left become a single path on the right.")
    st.markdown("**Rules every combination must meet** (changed in the left-hand panel): "
                f"① the combined load fits within **{p.capacidad_kg:.0f} kg** at all times · "
                f"② frequencies differ by no more than **{p.tol_frecuencia:.1f}×** · "
                f"③ each delivery arrives within **{p.uso_ventana * 100:.0f}%** of its window · "
                "④ robot routes are not mixed with routes that need a person.")

    k = st.columns(4)
    k[0].metric("Routes → circuits", f"{tot['n_rutas']} → {tot['n_circuitos']}")
    dv = tot["viajes_turno_despues"] / tot["viajes_turno_antes"] - 1
    k[1].metric("Trips per shift", f"{tot['viajes_turno_antes']:.0f} → {tot['viajes_turno_despues']:.0f}", f"{dv * 100:.0f}%",
                delta_color="inverse")
    k[2].metric("Transport hours per year", f"{fn(tot['h0'])} → {fn(tot['h1'])}", f"-{tot['ahorro_pct'] * 100:.1f}%", delta_color="inverse")
    k[3].metric("Hours freed per year", fn(tot["ahorro_h"]), help="Work hours that are no longer needed thanks to consolidation.")

    m1, m2 = st.columns(2)
    m1.plotly_chart(G.mapa_antes(est, res), width="stretch", key="mapa_antes")
    m2.plotly_chart(G.mapa_despues(est, res), width="stretch", key="mapa_despues")
    st.caption("🔎 On the left, parallel lines are different routes that run along the same aisle. "
               "On the right, each colour is a circuit that a single vehicle runs in one trip; the dotted grey lines are routes that stay on their own.")

    st.markdown("### Proposed circuits")
    df = res["circuitos"].copy()
    df["uso_capacidad"] = df["uso_capacidad"] * 100
    df["uso_ventana"] = df["uso_ventana"] * 100
    df["ahorro_pct"] = df["ahorro_pct"] * 100
    st.dataframe(
        df[["circuito", "tipo", "rutas", "recorrido", "frecuencia", "ciclo_min", "uso_capacidad", "uso_ventana",
            "horas_antes", "horas_despues", "ahorro_pct"]],
        hide_index=True, width="stretch",
        column_config={
            "circuito": st.column_config.TextColumn("Circuit", width="small"),
            "tipo": st.column_config.TextColumn("Run by", width="small"),
            "rutas": "Routes combined",
            "recorrido": "Path (the vehicle returns to the start)",
            "frecuencia": st.column_config.NumberColumn("Trips / shift", format="%d"),
            "ciclo_min": st.column_config.NumberColumn("Min per trip", format="%.1f"),
            "uso_capacidad": st.column_config.ProgressColumn("Capacity use", min_value=0, max_value=100, format="%d%%"),
            "uso_ventana": st.column_config.ProgressColumn("Window use", min_value=0, max_value=100, format="%d%%",
                                                           help="How much of the delivery window the circuit's slowest delivery uses."),
            "horas_antes": st.column_config.NumberColumn("Hours/year before", format="%d"),
            "horas_despues": st.column_config.NumberColumn("Hours/year after", format="%d"),
            "ahorro_pct": st.column_config.NumberColumn("Saving", format="%.0f%%"),
        })

    g1, g2 = st.columns([1, 1.3])
    g1.plotly_chart(G.grafico_horas(tot), width="stretch", key="g_horas")
    with g2:
        st.markdown("### Look inside a circuit")
        multi = res["circuitos"].query("n_rutas > 1")
        opciones = list(multi["circuito"]) or list(res["circuitos"]["circuito"])
        cid = st.selectbox("Choose a circuit", opciones,
                           format_func=lambda c: f"{c} · {res['circuitos'].set_index('circuito').loc[c, 'rutas']}", key="sel_circ")
        d = res["detalle"][cid]
        info = res["info"]
        pasos = []
        for i, (rid, kk) in enumerate(d["seq"], 1):
            r = info[rid]
            pasos.append(f"{i}. **Pick up** at {r['o']} the load of **{rid}** ({r['q']:.0f} kg)" if kk == "P"
                         else f"{i}. **Deliver** at {r['d']} the load of **{rid}**")
        home = info[d["seq"][0][0]]["o"]
        pasos.append(f"{len(d['seq']) + 1}. **Return** to {home}")
        st.markdown("\n".join(pasos))
        fila = res["circuitos"].set_index("circuito").loc[cid]
        c = st.columns(3)
        c[0].metric("Separately", f"{fila['antes_min_turno']:.0f} min/shift", help="Σ (cycle of each route × its trips)")
        c[1].metric("Together", f"{fila['despues_min_turno']:.0f} min/shift", f"-{(1 - fila['despues_min_turno'] / fila['antes_min_turno']) * 100:.0f}%" if fila["antes_min_turno"] else None,
                    delta_color="inverse", help="circuit cycle × trips per shift")
        c[2].metric("Path", f"{fila['metros']:.0f} m per trip")
    st.plotly_chart(G.mapa_circuito(est, res, cid), width="stretch", key="mapa_circ")

    with st.expander("🔍 All route pairs evaluated and why they were accepted or rejected"):
        pares = _parejas(est, rut, p)
        if len(pares):
            filtro = st.radio("Show", ["All", "Only combinable", "Only rejected"], horizontal=True, key="filtro_pares")
            if filtro == "Only combinable":
                pares = pares[pares["estado"] == "✅"]
            elif filtro == "Only rejected":
                pares = pares[pares["estado"] == "❌"]
            st.dataframe(pares, hide_index=True, width="stretch", column_config={
                "ruta_a": "Route A", "ruta_b": "Route B", "relacion": "Relationship", "estado": st.column_config.TextColumn("Combine?", width="small"),
                "motivo": "Reason", "ahorro_min_turno": st.column_config.NumberColumn("Saving (min/shift)", format="%.0f"),
                "ahorro_m_viaje": st.column_config.NumberColumn("Metres saved per trip", format="%.0f"),
                "quedaron_juntas": st.column_config.TextColumn("Ended up in the same circuit?", help="A combinable pair can end up in different circuits if there is a better combination.")})
        st.caption("Only pairs that share an origin or destination, are chained, or would save something are listed.")

    with st.expander("🧮 How this was calculated (with the numbers from your data)"):
        explicacion_consolidacion(res, p)


def explicacion_consolidacion(res, p):
    info, det = res["info"], res["detalle"]
    mejores = res["circuitos"].query("n_rutas > 1").sort_values("ahorro_h", ascending=False)
    st.markdown(f"""
**Idea.** On its own, every route is a round trip. If two routes start from the same place (or go to the same place, or one starts where the other ends),
a single vehicle can serve them in one run and metres and trips are saved. This is what the paper calls *route consolidation* (sections 2–3).

**Cycle time of a trip** = path ÷ speed + loading and unloading + waiting.
Current speed: {p.velocidad_ms:.1f} m/s = {p.vel_m_min:.0f} m/min. The path is measured along aisles (L-shaped distance, "Manhattan") using the coordinates of the *Stations* sheet.

**Workload** (paper, section 3) = cycle time × number of trips. In hours per year:
cycle (min) × trips per shift × {p.turnos} shifts × {p.dias} days ÷ 60.

**How the combinations are chosen** (*savings* method, the classic Clarke and Wright idea, 1964, for vehicle routing):
1. Start with every route on its own.
2. Try merging every pair of circuits. For each merge, **every possible stop order is tried** (always pick up before delivering) and the shortest is kept.
3. A merge is only valid if it meets the rules: capacity, frequency, delivery window and type (robot / person).
4. The merge that **saves the most minutes per shift** is applied, and the process repeats until none saves anything.
5. The new circuit is run as many times as its most frequent route (so no route receives fewer deliveries than before).
""")
    if len(mejores):
        cid = mejores.iloc[0]["circuito"]
        d = det[cid]
        fila = res["circuitos"].set_index("circuito").loc[cid]
        st.markdown(f"**Example with circuit {cid} ({fila['rutas']}):**")
        filas = []
        for rid in d["reqs"]:
            r = res["rutas"].set_index("ruta").loc[rid]
            filas.append(dict(Route=rid, Leg=f"{r['origen']} → {r['destino']}", Trips=r["frecuencia"],
                              **{"Round-trip path (m)": r["metros_ciclo"], "Travel (min)": r["transporte_min"],
                                 "Load/unload + wait (min)": r["servicio_min"], "Cycle (min)": r["ciclo_min"],
                                 "Min per shift": r["ciclo_min"] * r["frecuencia"]}))
        dfe = pd.DataFrame(filas)
        st.dataframe(dfe.style.format({"Trips": "{:.0f}", "Round-trip path (m)": "{:.0f}", "Travel (min)": "{:.1f}",
                                       "Load/unload + wait (min)": "{:.1f}", "Cycle (min)": "{:.1f}", "Min per shift": "{:.0f}"}),
                     hide_index=True, width="stretch")
        trasl = fila["metros"] / p.vel_m_min
        serv = fila["ciclo_min"] - trasl
        st.markdown(
            f"- **Separately:** {fila['antes_min_turno']:.0f} min per shift.\n"
            f"- **Together:** a single run of {fila['metros']:.0f} m ({trasl:.1f} min of travel) + {serv:.1f} min of loading/unloading/waiting "
            f"= **{fila['ciclo_min']:.1f} min per trip** × {fila['frecuencia']:.0f} trips = **{fila['despues_min_turno']:.0f} min per shift**.\n"
            f"- **Saving:** {fila['antes_min_turno']:.0f} − {fila['despues_min_turno']:.0f} = {fila['antes_min_turno'] - fila['despues_min_turno']:.0f} min per shift "
            f"→ × {p.turnos_ano:.0f} shifts per year ÷ 60 = **{fila['ahorro_h']:,.0f} hours per year**.\n\n"
            "Note that loading/unloading time is not reduced (the same material is loaded): **the saving comes from travelling fewer metres and making fewer trips**. "
            "This is a conservative assumption.")
    st.markdown("**What this tool does NOT do (limits):** the method is a heuristic (fast and explainable), it does not guarantee the mathematical optimum; "
                "distances are L-shaped along aisles, not the real layout of the plant; and it does not consider safety or infrastructure constraints. "
                "The paper warns about this: overlap alone does not justify cutting a position or buying a robot; real times must be measured (section 2).")


# =============================================================================
# MODULE 2 · SIMULATOR
# =============================================================================
def pantalla_simulador(est, rut, p, res):
    tot = res["totales"]
    explica("🤖 Module 2 · Robot (AMR) simulator",
            "Simulates a full shift: material orders arrive, the <b>fleet management</b> assigns each order to a robot, and the robots go, pick up, deliver and charge.",
            "How many robots are needed so that deliveries do not fail? What does a real shift look like?",
            "Press ▶ Play. Each diamond is a robot (the colour shows what it is doing, the number is its battery %). The orange circles are orders waiting.")
    circs_c = M.circuitos_para_sim(res, True, p)
    if not circs_c:
        st.warning("No route is suitable for a robot with these data (all are marked as manual or exceed the capacity). "
                   "Change the capacity in the left-hand panel or mark routes as automatable in Step 0.")
        R["rec"] = 0
        return

    # ---------------- A) How many robots?
    st.markdown("### A · How many robots do I need?")
    f_c, rec_c, df_c, _ = _dimensionar(est, rut, p, True)
    f_o, rec_o, df_o, _ = _dimensionar(est, rut, p, False)
    R["rec"], R["f_c"], R["rec_o"] = rec_c, f_c, rec_o
    a, b, c = st.columns(3)
    a.metric("1️⃣ Formula estimate", plural(f_c["n"], "robot"), f"{f_c['n_teorico']:.2f} theoretical", delta_color="off",
             help="Automatable work hours ÷ effective hours of one robot, rounded up.")
    b.metric("2️⃣ Validated by simulation", plural(rec_c, "robot"), help=f"Smallest fleet that meets {p.objetivo_puntualidad * 100:.0f}% on-time deliveries in all 8 simulated shifts, even the worst one.")
    c.metric("💡 Consolidating first saves", plural(max(rec_o - rec_c, 0), "robot"),
             f"{rec_o} without consolidating → {rec_c} consolidating", delta_color="off")
    st.plotly_chart(G.grafico_flota(df_c, f_c["n"], rec_c, p.objetivo_puntualidad), width="stretch", key="g_flota")
    st.caption("Bars: % of deliveries within their window (average of 8 simulated shifts). Red diamonds: the worst of those shifts. "
               "Orange line: how busy the robots are. The recommended fleet is the smallest one that reaches the target even in the worst shift.")

    # ---------------- B) The simulation
    st.markdown("### B · Watch a full shift")
    s1, s2, s3, s4 = st.columns([1.4, 1, 1, 1])
    modo = s1.radio("Routes served by the robots", ["Consolidated (ROUTA proposal)", "Original (not consolidated)"], key="sim_modo")
    consolidado = modo.startswith("Consolidated")
    rec_sel = rec_c if consolidado else rec_o
    n = int(s2.number_input("Number of robots", 1, 40, max(rec_sel, 1), key=f"sim_n_{rec_sel}_{consolidado}",
                            help="Starts at the recommended number. Try one fewer to see what breaks."))
    vel_txt = s3.selectbox("Animation speed", ["Normal", "Slow", "Fast"], key="sim_vel")
    seed = int(s4.number_input("Simulated shift (seed)", 0, 999, 0, key="sim_seed", help="Change the seed to see another shift with different orders."))
    ms = {"Slow": 110, "Normal": 55, "Fast": 22}[vel_txt]
    mostrar = st.checkbox("Show the circuit paths in the background", value=True, key="sim_rutas")

    sim = _simulacion(est, rut, p, consolidado, n, seed, ms, mostrar)
    k = sim["kpis"]
    R["kpis_sim"] = k
    st.plotly_chart(sim["anim"], width="stretch", key="g_anim")

    st.markdown("**Results of the simulated shift** (these are the indicators the paper proposes to measure in the pilot, section 4.4)")
    m = st.columns(6)
    ok = k["puntualidad"] >= p.objetivo_puntualidad
    m[0].metric("On-time deliveries", f"{k['puntualidad'] * 100:.1f}%", "meets the target" if ok else "does NOT meet the target",
                delta_color="normal" if ok else "inverse")
    m[1].metric("Robot utilisation", f"{k['utilizacion'] * 100:.0f}%", help="Time working (travelling or loading/unloading material) ÷ shift time.")
    m[2].metric("Availability", f"{k['disponibilidad'] * 100:.0f}%", help="Time the robots were not in failure/maintenance.")
    m[3].metric("Human interventions", int(k["intervenciones"]))
    m[4].metric("Max. wait of an order", f"{k['espera_max']:.0f} min", help="From the moment it is requested until the robot arrives to pick it up.")
    m[5].metric("Battery charges", int(k["cargas"]))
    st.caption(f"{k['ordenes']} transport orders · {k['entregas']} deliveries · {k['metros'] / 1000:.1f} km travelled by the fleet · "
               f"{k['horas_robot']:.1f} robot working hours in the shift.")

    with st.expander("📊 Timeline of each robot during the shift"):
        st.plotly_chart(sim["gantt"], width="stretch", key="g_gantt")
        st.caption("Blank spaces are waiting time. Brown blocks are failures or maintenance; red ones, human interventions; green ones, battery charging.")

    with st.expander("🧮 How this was calculated (with the numbers from your data)"):
        explicacion_simulador(res, p, f_c, rec_c, df_c)


def explicacion_simulador(res, p, f, rec, df):
    tot = res["totales"]
    st.markdown(f"""
**1) Formula estimate** (paper, section 3: the fleet takes into account load, congestion and availability)

- Hours of one robot per year = shifts × hours × days = {p.turnos} × {p.horas_turno:.0f} × {p.dias} = **{f['h_robot']:,.0f} h**
- % of time charging = charge time ÷ (autonomy + charge time) = {p.carga_completa_h:.1f} ÷ ({p.autonomia_h:.1f} + {p.carga_completa_h:.1f}) = **{p.pct_carga * 100:.1f}%**
- Effective hours per robot = {f['h_robot']:,.0f} × availability {p.disponibilidad * 100:.0f}% × (1 − {p.pct_carga * 100:.1f}%) ÷ (1 + congestion {p.congestion * 100:.0f}%) = **{f['h_efectivas']:,.0f} h**
- Robots = automatable work hours ÷ effective hours = {tot['h1a']:,.0f} ÷ {f['h_efectivas']:,.0f} = {f['n_teorico']:.2f} → **{f['n']}** (rounded up)

The formula **does not know** about delivery windows or that orders arrive in waves; that is why it is validated with a simulation.

**2) Simulation of one shift** ({p.horas_turno:.0f} h)

- *Orders:* each circuit is requested as many times per shift as its frequency indicates, spread over the shift with some randomness.
- *Assignment (simple fleet-management rules):* each order goes to the robot that **finishes first**, considering where it is, its battery and whether it is available.
- *Battery:* it uses {100 / p.autonomia_h / 60:.2f}% per minute working and recharges {100 / p.carga_completa_h / 60:.2f}% per minute. If it is not enough to go, run the circuit and return to the charging station without dropping below {p.reserva_bateria:.0f}%, the robot goes to charge first. It also charges while waiting if it is below 60%.
- *Unforeseen events:* trips take between 0 and {p.congestion * 100:.0f}% longer (congestion); each robot has failures/maintenance that add up to {(1 - p.disponibilidad) * 100:.0f}% of the shift; and with a {p.prob_intervencion * 100:.0f}% probability an order needs a person (4–10 min).
- *On-time delivery:* a delivery counts as on time if it happens before (order time + delivery window of that route).

**3) Recommended fleet.** 8 different shifts are simulated with each fleet size, starting near the formula. The **smallest fleet whose worst shift** reaches {p.objetivo_puntualidad * 100:.0f}% on-time deliveries is recommended.
Result: **{rec} robots** (the formula gave {f['n']}).

**Limits:** the simulator is simplified (it does not model collisions or queues at intersections, the exact design of the robot paths, or functional safety). It is useful for sizing and explaining, and does not replace the pilot, which the paper proposes as the next step. Safety: ISO 3691-4:2023 and NOM-006-STPS-2023 (paper, section 4.3).
""")


# =============================================================================
# MODULE 3 · SAVINGS CALCULATOR
# =============================================================================
def pantalla_ahorro(est, rut, p, res):
    tot = res["totales"]
    explica("💶 Module 3 · Savings calculator",
            "Turns the freed hours into euros and compares four ways of operating: <b>manual</b> (today), <b>consolidation only</b>, <b>consolidation + subscription</b> and <b>consolidation + purchase</b> of robots.",
            "Does the solution create financial value for the customer? Is it better to buy or to subscribe? How long does it take to recover the investment?",
            "First look at the chain of positions, then the 4 cards (the green one is the cheapest over the chosen horizon) and the charts.")
    rec = R.get("rec", 0)

    with st.expander("⚙️ Economic assumptions (default = the paper's hypothetical scenario, Figure 2)", expanded=True):
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown("**👥 Staff**")
            fte0 = st.number_input("Paid positions today in internal transport (all shifts)", 1, 1000, 30, key="f_fte0",
                                   help="Company data (payroll). The paper uses 30 positions in its hypothetical scenario.")
            coste = st.number_input("Annual cost per position (€)", 5000, 150000, 20000, 1000, key="f_coste")
            horas_puesto = st.number_input("Paid hours per position per year", 1000, 2600, 1800, 50, key="f_horas")
            conv = st.slider("Of the freed hours, % that really reduces payroll", 0, 100, 100, key="f_conv",
                             help="The paper warns that moving staff does not cut payroll. 100% = all freed positions are eliminated; lower this value if they are reassigned.")
            resid = st.slider("% of the automated work still done by a person", 0, 60, 20, key="f_resid",
                              help="Handling incidents, manual loading/unloading at stations and supervision. Assumption to validate in the pilot.")
        with c2:
            st.markdown("**🛒 Purchase**")
            n_rob = st.number_input("Robots", 0, 80, rec, key=f"f_n_{rec}", help="Starts at the fleet recommended by the simulator (Module 2).")
            precio = st.number_input("Price per robot (€)", 10000, 400000, 60000, 5000, key="f_precio", help="Paper: 5 robots = €300,000 → €60,000 each.")
            puesta = st.number_input("Commissioning, one-off (€)", 0, 300000, 15000, 1000, key="f_puesta")
            sw = st.number_input("Software + maintenance per robot per year (€)", 0, 100000, 10800, 500, key="f_sw",
                                 help="Paper: €54,000 per year for 5 robots → €10,800 per robot.")
            otros = st.number_input("Other operating costs per year (€)", 0, 200000, 5000, 1000, key="f_otros")
        with c3:
            st.markdown("**📅 Subscription and horizon**")
            sub = st.number_input("Full-service subscription per robot per year (€)", 0, 150000, 36000, 1000, key="f_sub",
                                  help="Paper: €180,000 per year for 5 robots → €36,000 per robot.")
            anos = st.slider("Analysis horizon (years)", 3, 10, 5, key="f_anos")
            cons_c = st.number_input("One-off cost of implementing the consolidation (€)", 0, 500000, 0, 1000, key="f_cons",
                                     help="The paper leaves this cost out of its figures. Raise it if consolidating requires works, training or software.")
            manual = st.checkbox("Type the positions by hand (instead of calculating them)", key="f_manual")
    fte_manual = None
    if manual:
        q = st.columns(3)
        a0 = q[0].number_input("Positions today", 1, 1000, int(fte0), key="fm0")
        a1 = q[1].number_input("Positions after consolidation", 0, 1000, int(round(fte0 * 0.8)), key="fm1")
        a2 = q[2].number_input("Positions after automation", 0, 1000, int(round(fte0 * 0.5)), key="fm2")
        fte_manual = (a0, a1, a2)

    f = M.SupFin(fte0=fte0, coste_puesto=coste, horas_puesto=horas_puesto, conversion=conv / 100, residual=resid / 100,
                 precio_robot=precio, puesta_marcha=puesta, sw_mant_robot=sw, otros_opex=otros, sub_robot=sub, anos=anos,
                 costo_consolidacion=cons_c)
    fin = M.modelo_financiero(tot, int(n_rob), f, fte_manual)
    R["fin"], R["fin_s"], R["n_rob"] = fin, f, int(n_rob)

    # ---------------- Chain of positions
    st.markdown("### 1 · From how many people to how many")
    red = 1 - tot["h1"] / tot["h0"]
    hum = (tot["h1m"] + f.residual * tot["h1a"]) / tot["h1"] if tot["h1"] else 1
    cadena([
        (fn(fin["fte0"]), "Today", f"{fn(fin['fte0'] * f.horas_puesto)} paid hours · the measured work takes up {fin['util_personal'] * 100:.0f}% of them" if not manual else "manual entry"),
        (fn(fin["fte1"]), "After consolidation", f"the workload drops {red * 100:.1f}% (−{fn(tot['ahorro_h'])} h/year)" if not manual else "manual entry"),
        (fn(fin["fte2"]), "After automation", f"{(tot['h1a'] / tot['h1']) * 100:.0f}% of the work moves to robots; "
                                              f"people keep {hum * 100:.0f}% of the workload" if not manual else "manual entry"),
    ])
    st.caption(f"Positions avoided by the robots: **{fn(fin['evitados'])}** (from {fn(fin['fte1'])} to {fn(fin['fte2'])}). "
               "Positions are rounded to whole numbers. This is not a one-robot-per-worker rule (the paper makes this clear).")

    # ---------------- Scenario cards
    st.markdown(f"### 2 · Four ways of operating (annual and cumulative cost over {anos} years)")
    cards = st.columns(4)
    detalle = {
        M.ESC_MANUAL: f"{fn(fin['fte0'])} positions × {eur(coste)}",
        M.ESC_CONSOL: f"{fn(fin['fte1'])} positions × {eur(coste)}",
        M.ESC_RENTA: f"{fn(fin['fte2'])} positions × {eur(coste)} + {int(n_rob)} robots × {eur(sub)} + {eur(otros)}",
        M.ESC_COMPRA: f"{fn(fin['fte2'])} positions × {eur(coste)} + {int(n_rob)} robots × {eur(sw)} + {eur(otros)}",
    }
    for col, nombre in zip(cards, fin["anual"]):
        v = fin["anual"][nombre]
        ganador = nombre == fin["mejor"]
        extra = ""
        if nombre == M.ESC_COMPRA:
            extra = f"<br>Initial investment: <b>{eur(fin['capex'])}</b>"
        if nombre == M.ESC_CONSOL and cons_c:
            extra = f"<br>One-off cost: <b>{eur(cons_c)}</b>"
        col.markdown(h(f"""<div class="esc {'ganador' if ganador else ''}"><div class="n">{nombre}</div>
            <div class="v">{eur(v)}<span style="font-size:13px;font-weight:400"> / year</span></div>
            <div class="d">{detalle[nombre]}<br>vs. today: <b>{eur(fin['manual'] - v)}</b> per year
            {'<br>vs. consolidation only: <b>' + eur(fin['consol'] - v) + '</b> per year' if nombre.startswith('Consolidation +') else ''}{extra}</div>
            {'<span class="b">🏆 cheapest over ' + str(anos) + ' years</span>' if ganador else ''}</div>"""), unsafe_allow_html=True)

    g1, g2 = st.columns(2)
    g1.plotly_chart(G.grafico_costos(fin["anual"]), width="stretch", key="g_costos")
    g2.plotly_chart(G.grafico_acumulado(fin["acum"], fin["anos"], fin["payback"]), width="stretch", key="g_acum")

    # ---------------- Indicators
    st.markdown("### 3 · Indicators to decide")
    i = st.columns(4)
    i[0].metric("Purchase investment", eur(fin["capex"]), help=f"{int(n_rob)} robots × {eur(precio)} + {eur(puesta)} of commissioning")
    i[1].metric("Annual saving from purchasing", eur(fin["ahorro_compra"]), help="Cost of consolidation only − annual cost of consolidation + purchase. It is the extra value the robots add.")
    i[2].metric("Pays back in", f"{fin['payback']:.1f} years" if np.isfinite(fin["payback"]) else "Never pays back",
                help="Investment ÷ annual saving (undiscounted, as in the paper).")
    i[3].metric("Subscription vs. consolidation", eur(fin["ahorro_renta"]) + " / year",
                "the subscription costs more" if fin["ahorro_renta"] < 0 else "the subscription saves", delta_color="inverse" if fin["ahorro_renta"] < 0 else "normal")
    be = fin["be_renta"]
    st.info(f"**Subscription break-even:** the subscription only pays off if each avoided position costs more than "
            f"**{eur(be) if np.isfinite(be) else '—'}** per year (today it costs {eur(coste)}). "
            "If the cost per position is lower, buying or consolidating only is better.")

    s1, s2 = st.columns([1, 1])
    with s1:
        costes = list(range(10000, 40001, 1000))
        pb = M.sensibilidad_payback(tot, int(n_rob), f, (fin["fte0"], fin["fte1"], fin["fte2"]), costes)
        st.plotly_chart(G.grafico_sensibilidad(costes, pb, coste, fin["payback"] if np.isfinite(fin["payback"]) else float("nan"),), width="stretch", key="g_sens")
    with s2:
        st.markdown("**Cost per delivery** (annual cost ÷ deliveries per year)")
        pe = pd.DataFrame({"Scenario": list(fin["por_entrega"]), "Cost per delivery (€)": list(fin["por_entrega"].values())})
        st.dataframe(pe.style.format({"Cost per delivery (€)": "€{:.2f}"}), hide_index=True, width="stretch")
        st.caption(f"{fn(fin['entregas'])} deliveries per year ({fn(tot['viajes_turno_antes'])} trips per shift × {p.turnos_ano:.0f} shifts). It is one of the pilot indicators (paper, section 4.4).")
        mejor = fin["mejor"]
        ahorro_h = fin["total_h"][M.ESC_MANUAL] - fin["total_h"][mejor]
        st.success(f"**Reading:** over {anos} years the cheapest option is **{mejor}**, with {eur(ahorro_h)} less than continuing as today "
                   f"({eur(fin['total_h'][mejor])} vs. {eur(fin['total_h'][M.ESC_MANUAL])}).")
    st.caption("Undiscounted figures; they exclude taxes, financing, residual value and replacement costs (same as the paper). "
               "Consolidation costs only count if you enter them above. According to the paper, large plants would tend to buy and SMEs to subscribe.")

    with st.expander("🧮 How this was calculated, step by step (with your numbers)"):
        explicacion_ahorro(tot, fin, f, p, manual)


def explicacion_ahorro(tot, fin, f, p, manual):
    hum_h = tot["h1m"] + f.residual * tot["h1a"]
    st.markdown(f"""
**1. Positions.** Positions are scaled with the work **measured** on your routes (Module 1):
- Today: **{fin['fte0']:.0f}** positions (company data) = {fin['fte0'] * f.horas_puesto:,.0f} paid hours per year. Your routes add up to {tot['h0']:,.0f} h of work → staff are busy {fin['util_personal'] * 100:.0f}% of their paid time.
- After consolidation: the workload falls from {tot['h0']:,.0f} to {tot['h1']:,.0f} h ({(1 - tot['h1'] / tot['h0']) * 100:.1f}%). Positions = {fin['fte0']:.0f} × (1 − {f.conversion * 100:.0f}% × {(1 - tot['h1'] / tot['h0']) * 100:.1f}%) = **{fin['fte1']:.0f}**.
- After automation: of the {tot['h1']:,.0f} h, {tot['h1a']:,.0f} belong to robot-ready routes and {tot['h1m']:,.0f} need a person. People still do
  {tot['h1m']:,.0f} + {f.residual * 100:.0f}% × {tot['h1a']:,.0f} = {hum_h:,.0f} h ({hum_h / tot['h1'] * 100:.1f}% of the workload). Positions = {fin['fte1']:.0f} × {hum_h / tot['h1'] * 100:.1f}% = **{fin['fte2']:.0f}**.

**2. Annual cost of each scenario** (with a cost per position of {eur(f.coste_puesto)}):
- Manual = {fin['fte0']:.0f} × {eur(f.coste_puesto)} = **{eur(fin['manual'])}**
- Consolidation only = {fin['fte1']:.0f} × {eur(f.coste_puesto)} = **{eur(fin['consol'])}**
- Consolidation + purchase = {fin['fte2']:.0f} × {eur(f.coste_puesto)} + {fin['n_robots']} robots × {eur(f.sw_mant_robot)} (software and maintenance) + {eur(f.otros_opex)} = **{eur(fin['compra'])}**
- Consolidation + subscription = {fin['fte2']:.0f} × {eur(f.coste_puesto)} + {fin['n_robots']} robots × {eur(f.sub_robot)} (subscription) + {eur(f.otros_opex)} = **{eur(fin['renta'])}**

**3. Purchase investment** = {fin['n_robots']} × {eur(f.precio_robot)} + {eur(f.puesta_marcha)} = **{eur(fin['capex'])}**.

**4. Saving and payback.** The robots are compared against *consolidation only* (the paper judges consolidation separately):
- Annual saving from purchasing = {eur(fin['consol'])} − {eur(fin['compra'])} = **{eur(fin['ahorro_compra'])}**
- Pays back in = {eur(fin['capex'])} ÷ {eur(fin['ahorro_compra'])} = **{fin['payback']:.1f} years**
- Subscription vs. consolidation = {eur(fin['consol'])} − {eur(fin['renta'])} = **{eur(fin['ahorro_renta'])}** per year
- Subscription break-even = ({fin['n_robots']} × {eur(f.sub_robot)} + {eur(f.otros_opex)}) ÷ {fin['evitados']:.0f} avoided positions = **{eur(fin['be_renta']) if np.isfinite(fin['be_renta']) else '—'}** per position per year.

**5. Cumulative cost** = initial investment + annual cost × years (undiscounted). The purchase "wins" when its line crosses the consolidation-only line.

**Where the assumptions come from:** positions today, cost per position ({eur(f.coste_puesto)}), 1,800 h per position, robot price, software, maintenance and subscription are those of the **hypothetical** scenario in Figure 2 of the paper
(converted to a cost per robot: €300,000 ÷ 5, €54,000 ÷ 5, €180,000 ÷ 5). The % of work still done by a person on automated routes ({f.residual * 100:.0f}%) is **our own assumption** to arrive at the remaining staff; the pilot must measure it.
""")


# =============================================================================
# SUMMARY
# =============================================================================
def pantalla_resumen(est, rut, p, res):
    tot, fin = res["totales"], R.get("fin")
    explica("📊 Summary to present",
            "Brings the results of the three modules together on a single screen.",
            "What would we tell the company after analysing its data?",
            "Three key figures, a concluding sentence and the table of pilot indicators.")
    if fin is None or R.get("rec", 0) == 0:
        st.info("Complete the previous modules to see the summary.")
        return
    f_s = R["fin_s"]
    rec, n_rob = R["rec"], R["n_rob"]
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("#### 🔀 1 · Consolidation")
        st.metric("Transport hours per year", f"{fn(tot['h0'])} → {fn(tot['h1'])}", f"-{tot['ahorro_pct'] * 100:.1f}%", delta_color="inverse")
        st.caption(f"{tot['n_rutas']} routes become {tot['n_circuitos']} circuits; {fn(tot['ahorro_h'])} hours freed per year.")
    with c2:
        st.markdown("#### 🤖 2 · Robot fleet")
        st.metric("Recommended robots", f"{rec}", f"{R['rec_o']} if not consolidated", delta_color="off")
        k = _kpis_sim(est, rut, p, True, rec, 0)
        st.caption(f"{k['puntualidad'] * 100:.1f}% on-time deliveries in the simulated shift; {tot['n_robot']} circuits run by robots.")
    with c3:
        st.markdown("#### 💶 3 · Money")
        st.metric("Annual saving from purchasing (vs. consolidating)", eur(fin["ahorro_compra"]),
                  f"pays back in {fin['payback']:.1f} years" if np.isfinite(fin["payback"]) else "never pays back", delta_color="off")
        st.caption(f"Investment {eur(fin['capex'])}; positions {fn(fin['fte0'])} → {fn(fin['fte1'])} → {fn(fin['fte2'])}.")

    anos = f_s.anos
    mejor = fin["mejor"]
    st.success(
        f"**Conclusion with the loaded data:** consolidating the routes frees {fn(tot['ahorro_h'])} hours per year ({tot['ahorro_pct'] * 100:.0f}%). "
        f"To serve the robot-ready routes, **{rec} robots** are enough (without consolidating, {R['rec_o']} would be needed). "
        f"Over {anos} years the cheapest option is **{mejor}**: {eur(fin['total_h'][mejor])} cumulative versus {eur(fin['total_h'][M.ESC_MANUAL])} if everything stays manual. "
        f"The purchase pays back in {fin['payback']:.1f} years; the subscription " + (f"costs {eur(-fin['ahorro_renta'])} more per year than consolidation only." if fin["ahorro_renta"] < 0 else f"saves {eur(fin['ahorro_renta'])} per year compared with consolidation only.")
        if np.isfinite(fin["payback"]) else "**Conclusion:** with these assumptions the purchase does not pay back.")
    st.warning("Reminder from the paper: this is **a conditional opportunity, not proven savings**. The data are assumptions; "
               "before scaling, a small application must be piloted, the extra benefits measured and prices set.")

    st.markdown("#### Pilot indicators dashboard (paper, section 4.4)")
    k = R.get("kpis_sim") or _kpis_sim(est, rut, p, True, rec, 0)
    hum_h = tot["h1m"] + f_s.residual * tot["h1a"]
    tabla = pd.DataFrame([
        ["On-time deliveries", "Measure in the pilot", f"{k['puntualidad'] * 100:.1f}% (simulated)", f"≥ {p.objetivo_puntualidad * 100:.0f}%"],
        ["Transport hours done by people (h/year)", fn(tot["h0"]), fn(hum_h), "Decrease"],
        ["Robot availability", "—", f"{k['disponibilidad'] * 100:.0f}% (assumed {p.disponibilidad * 100:.0f}%)", "≥ assumption"],
        ["Interventions per shift", "—", f"{k['intervenciones']:.0f} (simulated)", "Few and short"],
        ["Safety events", "Measure in the pilot", "Not simulated", "0 (ISO 3691-4 · NOM-006-STPS-2023)"],
        ["Cost per delivery", f"€{fin['por_entrega'][M.ESC_MANUAL]:.2f}", f"€{fin['por_entrega'][M.ESC_COMPRA]:.2f} (purchase)", "Decrease"],
    ], columns=["Indicator", "Today (baseline)", "With ROUTA (this tool)", "Target"])
    st.dataframe(tabla, hide_index=True, width="stretch")

    # Downloadable report
    cir = res["circuitos"].copy()
    cir["tipo"] = cir["tipo"].str.replace("🤖 ", "").str.replace("👷 ", "")
    rutas = res["rutas"].copy()
    rutas["tipo"] = rutas["tipo"].str.replace("🤖 ", "").str.replace("👷 ", "")
    esc = pd.DataFrame({"Scenario": list(fin["anual"]), "Annual cost (€)": list(fin["anual"].values()),
                        "Cumulative cost (€)": [fin["total_h"][k_] for k_ in fin["anual"]],
                        "Cost per delivery (€)": [fin["por_entrega"][k_] for k_ in fin["anual"]]})
    resumen = pd.DataFrame([
        ["Routes analysed", tot["n_rutas"]], ["Circuits proposed", tot["n_circuitos"]],
        ["Transport hours per year (today)", round(tot["h0"])], ["Transport hours per year (consolidated)", round(tot["h1"])],
        ["Reduction from consolidating (%)", round(tot["ahorro_pct"] * 100, 1)],
        ["Recommended robots (simulation)", rec], ["Robots by formula", R["f_c"]["n"]],
        ["Positions today", fin["fte0"]], ["Positions after consolidation", fin["fte1"]], ["Positions after automation", fin["fte2"]],
        ["Purchase investment (€)", round(fin["capex"])], ["Annual saving from purchasing vs. consolidating (€)", round(fin["ahorro_compra"])],
        ["Purchase payback (years)", round(fin["payback"], 2) if np.isfinite(fin["payback"]) else "n/a"],
        ["Subscription break-even (€ per position per year)", round(fin["be_renta"]) if np.isfinite(fin["be_renta"]) else "n/a"],
    ], columns=["Item", "Value"])
    sup = pd.DataFrame([[NOMBRES_SUPUESTOS.get(k_, k_), v] for k_, v in {**p.__dict__, **f_s.__dict__}.items()],
                       columns=["Assumption", "Value"])
    cir_x = cir.drop(columns=["recorrido"]).assign(recorrido=cir["recorrido"]).rename(columns=COLS_CIRC)
    reporte = A.reporte_excel({"Summary": resumen, "Circuits": cir_x,
                               "Routes": rutas.rename(columns=COLS_RUTAS), "Scenarios": esc, "Assumptions": sup})
    st.download_button("⬇️ Download the full report (Excel)", reporte, "ROUTA_report.xlsx", type="primary")


# =============================================================================
# GUIDE
# =============================================================================
def pantalla_guia():
    st.markdown("""
### How to use the tool in 5 steps
1. **Step 0 · Data.** Download the template (or use the example data), fill it in with your plant's stations and routes and upload it. Check the ✅/⚠️/❌ messages.
2. **Left-hand panel.** Adjust shifts, capacity, speed, battery, consolidation rules and the service target.
3. **Module 1.** See how many hours consolidation frees and which routes are combined (and why).
4. **Module 2.** See how many robots are needed and play back a full shift.
5. **Module 3.** Adjust the costs and compare manual, consolidation, subscription and purchase. Download the report from **Summary**.

### What it is based on
|   Where it shows in the tool 
|---|---|
| Consolidate routes while respecting frequency, capacity, shifts and material flow (section 2) | Module 1 and its 4 rules |
| Workload = cycle time × number of cycles (section 3) | Hours/year of each route and circuit |
| Fleet takes load, congestion and on-time deliveries into account (section 3) | Module 2: formula + simulation |
| Hypothetical cost scenario: 30 → 24 → 15 positions, 5 robots, purchase vs. subscription (Figure 2) | Module 3 (default values) |
| Data the customer must provide (section 4.3) | Step 0 |
| Pilot: on-time deliveries, staff hours, availability, interventions, safety, cost per delivery (section 4.4) | Summary dashboard |

### What is assumed and what is calculated
- **Calculated from your data:** work hours, circuits, saving from consolidating, fleet, positions after consolidation and after automation.
- **Assumed (change it in the tool):** cost per position, robot prices, subscription, % of work still done by a person, availability, congestion, battery.
- **Example data:** invented. Calibrated to resemble the paper's hypothetical scenario; **they are not Bosch data**.

### Limits (important for the presentation)
The tool is a prototype to explain the concept. It does not prove real savings, does not replace the paper's 16-week pilot and does not validate safety (ISO 3691-4, NOM-006-STPS-2023).
The instructions file (INSTRUCTIONS.txt) explains every formula, the assumptions and a demo script in more detail.
""")


# =============================================================================
# MAIN
# =============================================================================
def main():
    p = barra_lateral()
    cabecera()
    t0, t1, t2, t3, t4, t5 = st.tabs(["📥 Step 0 · Your data", "🔀 Module 1 · Consolidation", "🤖 Module 2 · Simulator",
                                      "💶 Module 3 · Savings", "📊 Summary", "📘 Guide"])
    with t0:
        est, rut, res = pantalla_datos(p)
    ok = res is not None
    for t, fn_ in [(t1, lambda: pantalla_consolidacion(est, rut, p, res)),
                   (t2, lambda: pantalla_simulador(est, rut, p, res)),
                   (t3, lambda: pantalla_ahorro(est, rut, p, res)),
                   (t4, lambda: pantalla_resumen(est, rut, p, res))]:
        with t:
            if ok:
                fn_()
            else:
                st.info("👈 First load your data in **Step 0** (or choose the example data).")
    with t5:
        pantalla_guia()
    st.caption("ROUTA Robotics · Term paper prototype (CBS International Business School, Group 2) · Hypothetical scenarios, not measured results.")


main()
