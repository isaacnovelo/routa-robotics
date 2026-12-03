"""
ROUTA Robotics - CHARTS (everything visual: maps, simulator animation, curves and costs).
"""
from __future__ import annotations

from bisect import bisect_right

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from modelos import ESTADOS, camino, ESC_MANUAL, ESC_CONSOL, ESC_RENTA, ESC_COMPRA

AZUL = "#1f4e79"
AZUL_CLARO = "#2f80c9"
NARANJA = "#e07b00"
GRIS = "#8d99a6"
VERDE = "#2a9d8f"
ROJO = "#d62728"

COL_ESC = {
    ESC_MANUAL: GRIS,
    ESC_CONSOL: VERDE,
    ESC_RENTA: "#e9a23b",
    ESC_COMPRA: AZUL,
}
# Line breaks for the axis labels of the cost chart
ETIQ_ESC = {
    ESC_MANUAL: "Manual<br>(today)",
    ESC_CONSOL: "Consolidation<br>only",
    ESC_RENTA: "Consolidation<br>+ subscription",
    ESC_COMPRA: "Consolidation<br>+ purchase",
}
PALETA = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf", "#e377c2", "#8c564b",
          "#bcbd22", "#0b6e4f", "#7f3c8d", "#c44536"]
# Station colours by type (English first; the Spanish names are kept for older files)
COL_TIPO = {"warehouse": "#1f4e79", "line": "#4a6fa5", "containers": "#7a8b99", "shipping": "#7a8b99",
            "quality": "#9b6b9e", "charging": "#2ca02c",
            "almacén": "#1f4e79", "línea": "#4a6fa5", "envases": "#7a8b99", "expedición": "#7a8b99",
            "calidad": "#9b6b9e", "carga": "#2ca02c"}


def _rango(est):
    xs, ys = est["x_m"], est["y_m"]
    px_, py_ = (xs.max() - xs.min()) * 0.10 + 8, (ys.max() - ys.min()) * 0.14 + 8
    return [xs.min() - px_, xs.max() + px_], [ys.min() - py_, ys.max() + py_]


def _estaciones_trace(est):
    cols = [COL_TIPO.get(str(t).lower(), "#4a6fa5") for t in est["tipo"]]
    simb = ["diamond-wide" if str(t).lower() in ("charging", "carga") else "square" for t in est["tipo"]]
    return go.Scatter(
        x=est["x_m"], y=est["y_m"], mode="markers+text", text=est["estacion"], textposition="bottom center",
        textfont=dict(size=11, color="#1b2a3a"), marker=dict(size=15, symbol=simb, color=cols,
                                                             line=dict(color="white", width=1.5)),
        hovertemplate="<b>%{text}</b><br>x=%{x} m, y=%{y} m<extra></extra>", showlegend=False)


def _layout(fig, est, titulo=None, altura=460):
    xr, yr = _rango(est)
    fig.update_layout(
        title=dict(text=titulo, x=0.01, font=dict(size=15)) if titulo else None,
        height=altura, margin=dict(l=8, r=8, t=44 if titulo else 8, b=8),
        xaxis=dict(range=xr, visible=False), yaxis=dict(range=yr, visible=False, scaleanchor="x", scaleratio=1),
        plot_bgcolor="#f7f9fb", paper_bgcolor="white", legend=dict(orientation="h", y=-0.02, x=0),
        font=dict(family="Inter, Segoe UI, Arial, sans-serif"))
    return fig


def _rgba(hexcolor, a):
    h = hexcolor.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{a})"


def _puntos_circuito(estaciones, coords, d=0.0):
    """Polyline of a closed circuit (visits the stations in order and returns to the start).
    Returns (xs, ys, stop_indices). 'd' shifts the drawing a few metres so that
    parallel lines do not hide each other."""
    ruta = estaciones + [estaciones[0]]
    xs, ys, idx = [coords[ruta[0]][0]], [coords[ruta[0]][1]], []
    for a, b in zip(ruta[:-1], ruta[1:]):
        if a == b:
            continue
        pts = camino(coords, a, b)
        for (x, y) in pts[1:]:
            xs.append(x)
            ys.append(y)
        idx.append(len(xs) - 1)
    return [x + d for x in xs], [y + d for y in ys], idx


def _traza_flechas(xs, ys, idx, color, ancho, opac, nombre, hover, dash=None, mostrar_leyenda=False):
    tam = [0] * len(xs)
    for i in idx:
        tam[i] = 11
    return go.Scatter(
        x=xs, y=ys, mode="lines+markers", name=nombre, showlegend=mostrar_leyenda,
        line=dict(color=_rgba(color, opac), width=ancho, dash=dash),
        marker=dict(symbol="arrow", size=tam, angleref="previous", color=_rgba(color, min(1.0, opac + 0.15))),
        hovertext=hover, hoverinfo="text")


# =============================================================================
# CONSOLIDATION MAPS
# =============================================================================
def mapa_antes(est, res, titulo="BEFORE: each route follows its own path"):
    coords, info = res["coords"], res["info"]
    fig = go.Figure()
    vistos = set()
    for i, (rid, r) in enumerate(info.items()):
        d = ((i % 6) - 2.5) * 1.7           # small offset so parallel routes can be seen
        pts = camino(coords, r["o"], r["d"])      # outbound only (the return repeats the same path)
        xs, ys = [p[0] + d for p in pts], [p[1] + d for p in pts]
        tam = [0] * (len(xs) - 1) + [11]
        color = AZUL_CLARO if r["eleg"] else NARANJA
        nombre = "Automatable (robot)" if r["eleg"] else "Needs a person"
        fig.add_trace(go.Scatter(
            x=xs, y=ys, mode="lines+markers", name=nombre, legendgroup=nombre,
            showlegend=nombre not in vistos, line=dict(color=_rgba(color, 0.55), width=2.6),
            marker=dict(symbol="arrow", size=tam, angleref="previous", color=color),
            hovertext=f"<b>{rid}</b>: {r['o']} → {r['d']}<br>{r['q']:.0f} kg · {r['f']:.0f} trips/shift",
            hoverinfo="text"))
        vistos.add(nombre)
    fig.add_trace(_estaciones_trace(est))
    return _layout(fig, est, titulo)


def mapa_despues(est, res, titulo="AFTER: circuits that combine routes", resaltar=None):
    coords, info, det = res["coords"], res["info"], res["detalle"]
    fig = go.Figure()
    k = 0
    j = 0
    for cid, d in det.items():
        multi = len(d["reqs"]) > 1
        estaciones = [info[r]["o"] if kk == "P" else info[r]["d"] for r, kk in d["seq"]]
        if multi:
            color = PALETA[k % len(PALETA)]
            xs, ys, idx = _puntos_circuito(estaciones, coords, ((k % 6) - 2.5) * 2.0)
            k += 1
        else:
            color = GRIS
            xs, ys, idx = _puntos_circuito(estaciones, coords, ((j % 4) - 1.5) * 1.5)
            j += 1
        activo = resaltar is None or resaltar == cid
        fig.add_trace(_traza_flechas(
            xs, ys, idx, color, 4 if multi else 3, (0.85 if activo else 0.15) if multi else (0.45 if activo else 0.12),
            f"{cid} ({' + '.join(d['reqs'])})" if multi else None,
            f"<b>{cid}</b>: {' + '.join(d['reqs'])}<br>{' → '.join(estaciones + [estaciones[0]])}",
            dash=None if multi else "dot", mostrar_leyenda=multi))
    fig.add_trace(_estaciones_trace(est))
    fig = _layout(fig, est, titulo)
    fig.update_layout(legend=dict(orientation="h", x=0, y=-0.02, yanchor="top", font=dict(size=10)),
                      margin=dict(l=8, r=8, t=44, b=70), height=500)
    return fig


def mapa_circuito(est, res, cid):
    """A single circuit with numbered stops."""
    coords, info, d = res["coords"], res["info"], res["detalle"][cid]
    estaciones = [info[r]["o"] if k == "P" else info[r]["d"] for r, k in d["seq"]]
    fig = go.Figure()
    # original routes in the background (faint)
    for r in d["reqs"]:
        pts = camino(coords, info[r]["o"], info[r]["d"])
        fig.add_trace(go.Scatter(x=[p[0] for p in pts], y=[p[1] for p in pts], mode="lines",
                                 line=dict(color=GRIS, width=2, dash="dot"), opacity=0.7, showlegend=False,
                                 hoverinfo="skip"))
    xs, ys, idx = _puntos_circuito(estaciones, coords)
    fig.add_trace(_traza_flechas(xs, ys, idx, AZUL_CLARO, 5, 0.9, None, f"{cid}", mostrar_leyenda=False))
    fig.add_trace(_estaciones_trace(est))
    # stop numbers
    nx, ny, nt = [], [], []
    for i, ((r, k), e) in enumerate(zip(d["seq"], estaciones), 1):
        x, y = coords[e]
        nx.append(x + 7)
        ny.append(y + 7 + 6 * (sum(1 for xx, yy in zip(nx, ny) if abs(xx - (x + 7)) < 1 and abs(yy - (y + 7)) < 14)))
        nt.append(f"{i}")
    fig.add_trace(go.Scatter(x=nx, y=ny, mode="markers+text", text=nt, textfont=dict(color="white", size=12),
                             marker=dict(size=19, color=ROJO, line=dict(color="white", width=1.5)),
                             hoverinfo="skip", showlegend=False))
    return _layout(fig, est, f"Path of circuit {cid} (the numbers show the order of the stops)", 420)


def grafico_horas(totales):
    fig = go.Figure()
    fig.add_bar(name="Automatable work (robot)", x=["Today", "After consolidation"],
                y=[totales["h0a"], totales["h1a"]], marker_color=AZUL_CLARO,
                text=[f"{totales['h0a']:,.0f}", f"{totales['h1a']:,.0f}"], textposition="inside")
    h0m, h1m = totales["h0"] - totales["h0a"], totales["h1m"]
    fig.add_bar(name="Work that needs a person", x=["Today", "After consolidation"], y=[h0m, h1m],
                marker_color=NARANJA, text=[f"{h0m:,.0f}", f"{h1m:,.0f}"], textposition="inside")
    fig.update_layout(barmode="stack", height=380, title=dict(text="Transport hours per year", x=0.01, font=dict(size=15)),
                      margin=dict(l=8, r=8, t=44, b=8), legend=dict(orientation="h", y=-0.15),
                      yaxis_title="hours / year", plot_bgcolor="white")
    fig.add_annotation(x="After consolidation", y=totales["h1"], text=f"<b>−{totales['ahorro_pct'] * 100:.0f}%</b> in total",
                       showarrow=False, yshift=16, font=dict(size=14, color=VERDE))
    return fig


# =============================================================================
# ANIMATED SIMULATOR
# =============================================================================
def _pos_en_polilinea(pts, frac):
    seg = [abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in zip(pts[:-1], pts[1:])]
    total = sum(seg)
    if total <= 0:
        return pts[0]
    d = frac * total
    for (a, b), L in zip(zip(pts[:-1], pts[1:]), seg):
        if d <= L or L == 0:
            f = 0 if L == 0 else d / L
            return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
        d -= L
    return pts[-1]


def _estado_robot(segs, starts, t, coords):
    i = max(0, min(bisect_right(starts, t) - 1, len(segs) - 1))
    s = segs[i]
    dur = s["t1"] - s["t0"]
    f = 0.0 if dur <= 0 else min(1.0, max(0.0, (t - s["t0"]) / dur))
    bat = s["b0"] + (s["b1"] - s["b0"]) * f
    if s["k"] in ("mov_cargado", "mov_vacio"):
        x, y = _pos_en_polilinea(camino(coords, s["a"], s["b"]), f)
    else:
        x, y = coords[s["a"]]
    return x, y, s["k"], bat


def _reloj(minutos, h0=6):
    m = int(h0 * 60 + minutos)
    return f"{(m // 60) % 24:02d}:{m % 60:02d}"


def animacion(est, res, circs, sim, ctx, paso_min=2.0, ms=60, hora_inicio=6, mostrar_rutas=True):
    coords, info = res["coords"], res["info"]
    H = sim["H"]
    robots = sim["robots"]
    n_fr = int(np.ceil(H / paso_min)) + 1
    fig = go.Figure()

    # --- 1) background: circuits served by the robots (faint)
    n_fondo = 0
    if mostrar_rutas:
        for k, c in enumerate(circs):
            estaciones = [info[r]["o"] if kk == "P" else info[r]["d"] for r, kk in c["seq"]]
            xs, ys, _ = _puntos_circuito(estaciones, coords)
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=_rgba(PALETA[k % len(PALETA)], 0.28), width=3),
                                     hoverinfo="skip", showlegend=False))
            n_fondo += 1
    # --- 2) stations
    fig.add_trace(_estaciones_trace(est))
    # --- 3) state legend (dummy traces)
    for k, (nombre, color) in ESTADOS.items():
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=nombre,
                                 marker=dict(size=12, color=color, symbol="diamond", line=dict(color="white", width=1))))
    fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name="Orders waiting (red = outside window)",
                             marker=dict(size=12, color="#f4a261", symbol="circle")))

    # --- data for the frames
    hubs = sorted({c["home"] for c in circs})
    hx = [coords[h][0] + 10 for h in hubs]
    hy = [coords[h][1] + 8 for h in hubs]
    ordenes = sim["resultados"]
    ventana_min = {c["id"]: min(info[r]["w"] for r in c["reqs"]) for c in circs}
    circ_home = {c["id"]: c["home"] for c in circs}
    entregas = sorted([(te, te <= o["t"] + info[rid]["w"] + 1e-9) for o in ordenes for rid, te in o["entregas"].items()])
    te_list = [e[0] for e in entregas]
    ok_cum = np.cumsum([1 if e[1] else 0 for e in entregas]) if entregas else np.array([])
    total_entregas = len(entregas)
    inicios = [[s["t0"] for s in rb.segs] for rb in robots]

    off = [(((i % 4) - 1.5) * 9.0, 9.0 + (i // 4) * 8.0) for i in range(len(robots))]
    pos_txt = ["top center" if i % 2 == 0 else "bottom center" for i in range(len(robots))]

    def datos_frame(t):
        xs, ys, cols, txt = [], [], [], []
        for i, rb in enumerate(robots):
            x, y, k, bat = _estado_robot(rb.segs, inicios[i], t, coords)
            quieto = k not in ("mov_cargado", "mov_vacio")      # only robots that are standing still are spread apart
            xs.append(x + (off[i][0] if quieto else 0.0))
            ys.append(y + (off[i][1] if quieto else 0.0))
            cols.append(ESTADOS[k][1])
            txt.append(f"{i + 1}·{bat:.0f}%")
        # pending orders per station
        cnt = {h: 0 for h in hubs}
        venc = {h: False for h in hubs}
        for o in ordenes:
            if o["t"] <= t < o["llegada"]:
                h = circ_home[o["circ"]]
                cnt[h] += 1
                if t > o["t"] + ventana_min[o["circ"]]:
                    venc[h] = True
        psz = [0 if cnt[h] == 0 else min(34, 17 + 4 * cnt[h]) for h in hubs]
        pcol = [ROJO if venc[h] else "#f4a261" for h in hubs]
        ptxt = [str(cnt[h]) if cnt[h] else "" for h in hubs]
        done = bisect_right(te_list, t)
        ok = int(ok_cum[done - 1]) if done else 0
        pct = f"{ok / done * 100:.0f}%" if done else "—"
        pend = sum(cnt.values())
        hud = (f"<b style='font-size:20px'>{_reloj(t, hora_inicio)}</b><br>"
               f"Deliveries: <b>{done}</b> / {total_entregas}<br>On time: <b>{pct}</b><br>Orders waiting: <b>{pend}</b>")
        return xs, ys, cols, txt, hx, hy, psz, pcol, ptxt, hud

    xr, yr = _rango(est)
    base_i = len(fig.data)          # indices of the dynamic traces
    i_pend, i_rob, i_hud = base_i, base_i + 1, base_i + 2
    d0 = datos_frame(0.0)
    fig.add_trace(go.Scatter(x=d0[4], y=d0[5], mode="markers+text", text=d0[8], textfont=dict(color="white", size=12),
                             marker=dict(size=d0[6], color=d0[7], line=dict(color="white", width=1.5)),
                             hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=d0[0], y=d0[1], mode="markers+text", text=d0[3], textposition=pos_txt,
                             textfont=dict(size=10, color="#1b2a3a"),
                             marker=dict(size=17, symbol="diamond", color=d0[2], line=dict(color="white", width=1.5)),
                             hoverinfo="text", showlegend=False))
    fig.add_trace(go.Scatter(x=[xr[0] + 3], y=[yr[1] + 24], mode="text", text=[d0[9]], textposition="bottom right",
                             textfont=dict(size=13, color="#1b2a3a"), hoverinfo="skip", showlegend=False))

    frames, steps = [], []
    for k in range(n_fr):
        t = min(k * paso_min, H)
        d = datos_frame(t)
        frames.append(go.Frame(
            name=str(k), traces=[i_pend, i_rob, i_hud],
            data=[go.Scatter(x=d[4], y=d[5], text=d[8], marker=dict(size=d[6], color=d[7], line=dict(color="white", width=1.5))),
                  go.Scatter(x=d[0], y=d[1], text=d[3], marker=dict(size=17, symbol="diamond", color=d[2],
                                                                     line=dict(color="white", width=1.5))),
                  go.Scatter(text=[d[9]])]))
        etiqueta = _reloj(t, hora_inicio) if (k * paso_min) % 60 == 0 else ""
        steps.append(dict(method="animate", label=etiqueta,
                          args=[[str(k)], dict(mode="immediate", frame=dict(duration=0, redraw=True),
                                               transition=dict(duration=0))]))
    fig.frames = frames
    fig = _layout(fig, est, None, 600)
    fig.update_layout(
        yaxis_range=[yr[0], yr[1] + 26],
        legend=dict(orientation="h", y=-0.28, x=0, font=dict(size=11)),
        margin=dict(l=8, r=8, t=8, b=8),
        updatemenus=[dict(
            type="buttons", direction="left", x=0.0, y=-0.12, xanchor="left", yanchor="top", showactive=False,
            pad=dict(t=0, r=6), bgcolor="#e8f0f8",
            buttons=[
                dict(label="▶ Play", method="animate",
                     args=[None, dict(frame=dict(duration=ms, redraw=True), fromcurrent=True, mode="immediate",
                                      transition=dict(duration=0))]),
                dict(label="⏸ Pause", method="animate",
                     args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate",
                                        transition=dict(duration=0))]),
                dict(label="⏮ Restart", method="animate",
                     args=[["0"], dict(frame=dict(duration=0, redraw=True), mode="immediate",
                                       transition=dict(duration=0))]),
            ])],
        sliders=[dict(active=0, steps=steps, x=0.28, len=0.72, y=-0.115, yanchor="top",
                      currentvalue=dict(visible=False), pad=dict(t=0, b=0), ticklen=0,
                      font=dict(size=10, color="#5b6b7b"), minorticklen=0)])
    return fig


def gantt_robots(sim, hora_inicio=6):
    """Timeline per robot. Trips and loading/unloading are grouped into 'Working'."""
    import plotly.express as px
    grupo = {"mov_cargado": "trabajo", "mov_vacio": "trabajo", "servicio": "trabajo",
             "cargando": "cargando", "incidente": "incidente", "fuera": "fuera"}
    etiquetas = {"trabajo": ("Working (travel + load/unload)", AZUL_CLARO),
                 "cargando": ("Charging battery", ESTADOS["cargando"][1]),
                 "incidente": ("Human intervention", ESTADOS["incidente"][1]),
                 "fuera": ("Out of service (failure / maintenance)", ESTADOS["fuera"][1])}
    base = pd.Timestamp("2026-01-01") + pd.Timedelta(hours=hora_inicio)
    filas = []
    for rb in sim["robots"]:
        cur = None
        for s in rb.segs:
            g = grupo.get(s["k"])
            if g is None:            # waiting: ends the current block
                if cur:
                    filas.append(cur)
                    cur = None
                continue
            if cur and cur["g"] == g and s["t0"] - cur["t1"] < 0.05:
                cur["t1"] = s["t1"]
            else:
                if cur:
                    filas.append(cur)
                cur = dict(robot=rb.id, g=g, t0=s["t0"], t1=s["t1"])
        if cur:
            filas.append(cur)
    df = pd.DataFrame([dict(Robot=f["robot"], Start=base + pd.Timedelta(minutes=f["t0"]),
                            End=base + pd.Timedelta(minutes=f["t1"]), State=etiquetas[f["g"]][0]) for f in filas])
    fig = px.timeline(df, x_start="Start", x_end="End", y="Robot", color="State",
                      color_discrete_map={v[0]: v[1] for v in etiquetas.values()})
    fig.update_yaxes(autorange="reversed", title=None)
    fig.update_xaxes(title=None, tickformat="%H:%M")
    fig.update_layout(height=130 + 46 * len(sim["robots"]), margin=dict(l=8, r=8, t=8, b=8),
                      legend=dict(orientation="h", y=-0.3, font=dict(size=11), title=None), plot_bgcolor="white")
    return fig


def grafico_flota(df, n_formula, n_rec, objetivo, n_turnos=8):
    fig = go.Figure()
    fig.add_bar(x=df["robots"], y=df["puntualidad"] * 100, name="On-time deliveries (average)", marker_color=AZUL_CLARO,
                text=[f"{v * 100:.0f}%" for v in df["puntualidad"]], textposition="outside")
    fig.add_scatter(x=df["robots"], y=df["puntualidad_peor"] * 100, mode="markers", name="Worst simulated shift",
                    marker=dict(symbol="diamond", size=11, color=ROJO))
    fig.add_scatter(x=df["robots"], y=df["utilizacion"] * 100, mode="lines+markers", name="Robot utilisation",
                    line=dict(color=NARANJA, width=3))
    fig.add_hline(y=objetivo * 100, line_dash="dash", line_color=VERDE,
                  annotation_text=f"Target {objetivo * 100:.0f}%", annotation_position="bottom right")
    if n_rec in set(df["robots"]):
        fig.add_vrect(x0=n_rec - 0.45, x1=n_rec + 0.45, fillcolor=VERDE, opacity=0.12, line_width=0,
                      annotation_text="recommended", annotation_position="top")
    fig.update_layout(height=380, title=dict(text=f"How many robots are needed? ({n_turnos} simulated shifts for each fleet size)",
                                             x=0.01, font=dict(size=15)),
                      xaxis=dict(title="Number of robots", dtick=1), yaxis=dict(title="%", range=[0, 118]),
                      legend=dict(orientation="h", y=-0.22), margin=dict(l=8, r=8, t=48, b=8), plot_bgcolor="white")
    return fig


# =============================================================================
# FINANCE
# =============================================================================
def grafico_costos(anual):
    nombres = list(anual)
    etiquetas = [ETIQ_ESC.get(n, n) for n in nombres]
    fig = go.Figure(go.Bar(x=etiquetas, y=[anual[n] for n in nombres], marker_color=[COL_ESC[n] for n in nombres],
                           text=[f"€{anual[n]:,.0f}" for n in nombres], textposition="outside"))
    fig.update_layout(height=380, title=dict(text="Annual operating cost (excluding investment)", x=0.01, font=dict(size=15)),
                      yaxis=dict(title="€ / year", range=[0, max(anual.values()) * 1.18]), margin=dict(l=8, r=8, t=48, b=8),
                      plot_bgcolor="white")
    return fig


def grafico_acumulado(acum, anos, payback=None):
    fig = go.Figure()
    for n, ys in acum.items():
        fig.add_scatter(x=anos, y=ys, mode="lines+markers", name=n, line=dict(color=COL_ESC[n], width=3))
    if payback and np.isfinite(payback) and payback <= anos[-1]:
        fig.add_vline(x=payback, line_dash="dot", line_color=AZUL,
                      annotation_text=f"purchase pays back ≈ {payback:.1f} years", annotation_position="top left")
    fig.update_layout(height=380, title=dict(text="Cumulative cost (includes the initial investment)", x=0.01, font=dict(size=15)),
                      xaxis=dict(title="Years", dtick=1), yaxis=dict(title="€ cumulative"),
                      legend=dict(orientation="h", y=-0.25), margin=dict(l=8, r=8, t=48, b=8), plot_bgcolor="white")
    return fig


def grafico_sensibilidad(costes, paybacks, actual, paybacks_actual):
    fig = go.Figure()
    fig.add_scatter(x=costes, y=paybacks, mode="lines", line=dict(color=AZUL, width=3), name="Purchase payback")
    fig.add_scatter(x=[actual], y=[paybacks_actual], mode="markers+text", text=[f"{paybacks_actual:.1f} years"],
                    textposition="top center", marker=dict(size=13, color=ROJO), name="Your case")
    fig.update_layout(height=380, title=dict(text="What if the cost per position changes? (purchase payback)", x=0.01,
                                             font=dict(size=15)),
                      xaxis=dict(title="Annual cost per position (€)"), yaxis=dict(title="Years", range=[0, 10]),
                      legend=dict(orientation="h", y=-0.25), margin=dict(l=8, r=8, t=48, b=8), plot_bgcolor="white")
    return fig
