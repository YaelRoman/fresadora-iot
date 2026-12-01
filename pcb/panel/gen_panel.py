#!/usr/bin/python3
"""Genera la placa del panel de operador (ESP32 DevKit de 38 pines) para la SRM-20.

Placa de una sola capa: todo el cobre en B.Cu, sin vias ni puentes, pistas >= 0.5 mm,
separacion >= 0.4 mm, pads THT de broca + 0.9 mm. Todo sale de las constantes de abajo:
se mide el DevKit con el vernier, se cambia ROW_SPACING_MM y se vuelve a generar.

uso (con el python que ve el pcbnew de KiCad 9, es decir /usr/bin/python3):
    /usr/bin/python3 gen_panel.py                 # escribe panel.kicad_pcb/.kicad_pro/.kicad_dru aqui
    /usr/bin/python3 gen_panel.py --row 22.86     # otra separacion entre filas
    /usr/bin/python3 gen_panel.py --out /tmp/x    # en otra carpeta
Para el flujo completo (DRC, esquematico, SVG, G-code y revision) usar build.sh.

Las coordenadas de este archivo son la vista SUPERIOR (lado de componentes), en mm,
con el origen en la esquina superior izquierda de la placa, X a la derecha, Y hacia abajo.
La antena del DevKit queda hacia arriba (Y pequena) y el USB hacia abajo.
"""
import argparse
import json
from pathlib import Path

# ----------------------------------------------------------------------------------------
# PARAMETROS QUE SE MIDEN (ver pcb/README.md, "Como medir")
# ----------------------------------------------------------------------------------------
ROW_SPACING_MM = 25.4     # A: distancia entre los centros de las dos filas de pines del DevKit.
                          #    Valores vistos en placas de 38 pines: 22.86, 25.4 y 27.94.
PIN_PITCH_MM = 2.54       # paso entre pines de una misma fila
PINS_PER_ROW = 19         # 38 pines = 2 x 19
BUZZER_PITCH_MM = 7.6     # B: distancia entre los dos pines del zumbador (admite de 5.0 a 9.0)
BUZZER_DIAMETER_MM = 12.0 # solo para el dibujo de montaje
GY521_DX_MM = 10.16       # C: del centro de la fila derecha del DevKit a la tira del GY-521 (>= 10.16)
GY521_BODY_MM = (20.4, 15.6)   # largo (a lo largo de la tira) y ancho del modulo, solo para el dibujo
LED_PITCH_MM = 6.3        # separacion entre LED (5 mm de diametro caben; 3 mm tambien)
TERMINAL_PITCH_MM = 5.08  # D: paso de la bornera del boton (5.0 o 5.08)
MOUNT_HOLE_MM = 3.2       # barrenos de montaje para tornillo M3
MOUNT_INSET_MM = 3.5      # del borde de la placa al centro del barreno

# ----------------------------------------------------------------------------------------
# REGLAS DE FABRICACION (plan, tarea 13)
# ----------------------------------------------------------------------------------------
TRACK_SIGNAL = 0.6        # mm (minimo permitido 0.5)
TRACK_POWER = 0.8         # mm, +3V3 y GND
MIN_TRACK = 0.5
MIN_CLEARANCE = 0.4
EDGE_CLEARANCE = 0.5
PAD_EXTRA = 0.9           # pad = broca + 0.9
DRILL_HEADER = 1.0        # tiras hembra (pin cuadrado de 0.64 mm)
DRILL_SMALL = 0.8         # resistencias, diodo, transistor
DRILL_LED = 0.9           # pata cuadrada de 0.5 mm (0.71 en diagonal)
DRILL_BUZZER = 1.0
DRILL_TERMINAL = 1.3

# ----------------------------------------------------------------------------------------
# ORDEN DE PINES SUPUESTO (ESP32-DevKitC V4 de Espressif, tablas J2 y J3 de su guia de usuario)
# Pin 1 de cada fila = extremo de la ANTENA. Visto desde arriba con la antena hacia arriba,
# J2 es la fila IZQUIERDA y J3 la DERECHA.  VERIFICAR CONTRA LA SERIGRAFIA DE LA PLACA REAL.
# ----------------------------------------------------------------------------------------
J2_LEFT = ["3V3", "EN", "VP", "VN", "IO34", "IO35", "IO32", "IO33", "IO25", "IO26",
           "IO27", "IO14", "IO12", "GND", "IO13", "D2", "D3", "CMD", "5V"]
J3_RIGHT = ["GND", "IO23", "IO22", "TX", "RX", "IO21", "GND", "IO19", "IO18", "IO5",
            "IO17", "IO16", "IO4", "IO0", "IO2", "IO15", "D1", "D0", "CLK"]
GY521_PINS = ["VCC", "GND", "SCL", "SDA", "XDA", "XCL", "AD0", "INT"]

# senal del DevKit -> red de la placa (lo que usa esp32/main.py); lo demas queda sin conectar
NET_OF = {"3V3": "+3V3", "GND": "GND", "IO21": "/SDA", "IO22": "/SCL", "IO26": "/BTN",
          "IO16": "/LED_G", "IO17": "/LED_A", "IO18": "/LED_R", "IO19": "/BUZ"}
POWER_NETS = ("+3V3", "GND")

# ----------------------------------------------------------------------------------------
# COLOCACION (fija respecto a cada fila del DevKit: al cambiar ROW_SPACING_MM la mitad
# derecha de la placa se desplaza completa y nada mas cambia)
# ----------------------------------------------------------------------------------------
X_LEFT_ROW = 12.5         # del borde izquierdo a la fila izquierda (J2)
Y_PIN1 = 4.7              # del borde superior al pin 1
X_TERMINAL = 5.0          # bornera del boton
RIGHT_WIDTH = 31.0        # de la fila derecha (J3) al borde derecho
BOTTOM_MARGIN = 4.2       # del pin 19 al borde inferior
ORIGIN = (100.0, 80.0)    # donde cae la esquina superior izquierda en la hoja de KiCad

SHEET = dict(title="Panel de operador ESP32 - fresadora IoT", rev="A", company="")


def layout(row=ROW_SPACING_MM, buzzer_pitch=BUZZER_PITCH_MM, gy_dx=GY521_DX_MM):
    """Calcula toda la geometria. Devuelve un dict con partes, pistas, contorno y barrenos.

    partes: lista de dict(ref, value, kind, pads=[(numero, x, y, broca, red, forma)], dibujo)
    pistas: lista de (red, ancho, [(x, y), ...])
    """
    assert 5.0 <= buzzer_pitch <= 9.0, "BUZZER_PITCH_MM fuera de 5.0-9.0: hay que recolocar a mano"
    assert gy_dx >= 10.16, "GY521_DX_MM menor a 10.16: las pistas de SDA/SCL no caben"
    assert row >= 15.0, "ROW_SPACING_MM demasiado chico"
    P = PIN_PITCH_MM
    XL, XR = X_LEFT_ROW, X_LEFT_ROW + row
    y = lambda pin: Y_PIN1 + (pin - 1) * P            # pin 1..19
    W = XR + RIGHT_WIDTH
    H = y(PINS_PER_ROW) + BOTTOM_MARGIN
    pinl = lambda name: J2_LEFT.index(name) + 1
    pinr = lambda name: J3_RIGHT.index(name) + 1

    parts, tracks = [], []
    net = lambda sig: NET_OF.get(sig, "")
    w = lambda n: TRACK_POWER if n in POWER_NETS else TRACK_SIGNAL
    track = lambda n, *pts: tracks.append((n, w(n), list(pts)))

    # --- U1: dos tiras hembra de 1x19 para el DevKit -------------------------------------
    pads = []
    for i, sig in enumerate(J2_LEFT, 1):
        pads.append((f"L{i}", XL, y(i), DRILL_HEADER, net(sig), "rect" if i == 1 else "circle"))
    for i, sig in enumerate(J3_RIGHT, 1):
        pads.append((f"R{i}", XR, y(i), DRILL_HEADER, net(sig), "circle"))
    parts.append(dict(ref="U1", value="ESP32-DevKit-38 (2 tiras hembra 1x19)", kind="devkit", pads=pads,
                      labels=[(XL + 1.6, y(i), s, "left") for i, s in enumerate(J2_LEFT, 1)] +
                             [(XR - 1.6, y(i), s, "right") for i, s in enumerate(J3_RIGHT, 1)],
                      box=(XL - 1.27, y(1) - 1.27, XR + 1.27, y(PINS_PER_ROW) + 1.27)))

    # --- J1: tira hembra 1x8 del GY-521, VCC arriba, el modulo queda hacia la derecha ------
    XJ = XR + gy_dx
    yj = lambda k: Y_PIN1 + (k - 2) * P               # k 1..8 ; VCC un paso arriba del pin 1
    gy_net = {"VCC": "+3V3", "GND": "GND", "SCL": "/SCL", "SDA": "/SDA"}
    cy = (yj(1) + yj(8)) / 2
    parts.append(dict(ref="J1", value="GY-521 MPU-6050 (tira hembra 1x8)", kind="gy521",
                      pads=[(str(k), XJ, yj(k), DRILL_HEADER, gy_net.get(s, ""), "rect" if k == 1 else "circle")
                            for k, s in enumerate(GY521_PINS, 1)],
                      labels=[(XJ + 1.6, yj(k), s, "left") for k, s in enumerate(GY521_PINS, 1)],
                      box=(XJ - 1.3, cy - GY521_BODY_MM[0] / 2, XJ - 1.3 + GY521_BODY_MM[1], cy + GY521_BODY_MM[0] / 2)))

    # --- J2: bornera de 2 para el boton (GPIO26 y GND) ------------------------------------
    yb1, yb2 = y(pinl("IO26")), y(pinl("IO26")) + TERMINAL_PITCH_MM
    parts.append(dict(ref="J2", value="Bornera 2P boton", kind="terminal",
                      pads=[("1", X_TERMINAL, yb1, DRILL_TERMINAL, "/BTN", "rect"),
                            ("2", X_TERMINAL, yb2, DRILL_TERMINAL, "GND", "circle")],
                      labels=[(X_TERMINAL - 3.4, yb1 - 3.4, "BOTON", "left")],
                      box=(X_TERMINAL - 4.0, yb1 - TERMINAL_PITCH_MM / 2, X_TERMINAL + 4.0, yb2 + TERMINAL_PITCH_MM / 2)))

    # --- resistencias de los LED, acostadas sobre el renglon de su pin ---------------------
    RX1, RX2 = XR + 4.6, XR + 14.76                    # paso 10.16
    X3V = XR + 12.46                                   # +3V3 baja por aqui, entre los pads de las R
    XD = XR + 7.5                                      # GPIO19 baja por aqui
    rows = {"R": y(pinr("IO18")), "A": y(pinr("IO17")), "G": y(pinr("IO16"))}
    for ref, c, color in (("R1", "R", "rojo"), ("R2", "A", "ambar"), ("R3", "G", "verde")):
        parts.append(dict(ref=ref, value="330", kind="resistor", note=f"LED {color}",
                          pads=[("1", RX1, rows[c], DRILL_SMALL, f"/LED_{c}", "circle"),
                                ("2", RX2, rows[c], DRILL_SMALL, f"/LED_{c}_A", "circle")]))
        track(f"/LED_{c}", (XR, rows[c]), (RX1, rows[c]))

    # --- LED en columna (semaforo: rojo arriba), catodos sobre una barra vertical de GND ---
    LA, LK = XR + 19.6, XR + 22.14
    yled = {"A": rows["G"] - 1.94}                     # deja pasar la pista del verde por debajo
    yled["R"] = yled["A"] - LED_PITCH_MM
    yled["G"] = yled["A"] + LED_PITCH_MM
    for ref, c, color in (("D1", "R", "rojo"), ("D2", "A", "ambar"), ("D3", "G", "verde")):
        parts.append(dict(ref=ref, value=f"LED {color} 5 mm", kind="led",
                          pads=[("1", LK, yled[c], DRILL_LED, "GND", "rect"),            # catodo (K)
                                ("2", LA, yled[c], DRILL_LED, f"/LED_{c}_A", "circle")]))  # anodo (A)
    for c in ("R", "A"):                               # pequeno quiebre a 45 grados hasta el anodo
        dy = yled[c] - rows[c]
        xa = LA - 1.5
        track(f"/LED_{c}_A", (RX2, rows[c]), (xa - abs(dy), rows[c]), (xa, yled[c]), (LA, yled[c]))
    track("/LED_G_A", (RX2, rows["G"]), (LA, rows["G"]), (LA, yled["G"]))

    # --- zumbador: R4 (1 k), Q1 (NPN), BZ1 y D4 (diodo opcional en paralelo con BZ1) --------
    YR4 = rows["G"] + 2.76
    YD4 = YR4 + 3.0
    YBZ = YD4 + 1.4 + BUZZER_DIAMETER_MM / 2
    XBN = X3V - buzzer_pitch                           # pin (-) del zumbador = colector
    parts.append(dict(ref="R4", value="1k", kind="resistor", note="base de Q1",
                      pads=[("1", XD, YR4, DRILL_SMALL, "/BUZ", "circle"),
                            ("2", XD + 10.16, YR4, DRILL_SMALL, "/Q_B", "circle")]))
    parts.append(dict(ref="D4", value="1N4148 (opcional)", kind="diode",
                      pads=[("1", X3V, YD4, DRILL_SMALL, "+3V3", "rect"),               # catodo
                            ("2", XBN, YD4, DRILL_SMALL, "/Q_C", "circle")]))
    parts.append(dict(ref="BZ1", value="Zumbador pasivo 12 mm", kind="buzzer",
                      pads=[("1", X3V, YBZ, DRILL_BUZZER, "+3V3", "rect"),               # (+)
                            ("2", XBN, YBZ, DRILL_BUZZER, "/Q_C", "circle")],
                      circle=((X3V + XBN) / 2, YBZ, BUZZER_DIAMETER_MM / 2)))
    XQ, XQB = XR + 19.1, XR + 16.56                    # columna E/C y pad de base
    YQE = yled["G"] + 5.3
    parts.append(dict(ref="Q1", value="2N2222 / BC547 (TO-92)", kind="npn",
                      pads=[("1", XQ, YQE, DRILL_SMALL, "GND", "rect"),                  # emisor
                            ("2", XQB, YQE + P, DRILL_SMALL, "/Q_B", "circle"),          # base
                            ("3", XQ, YQE + 2 * P, DRILL_SMALL, "/Q_C", "circle")],      # colector
                      circle=((XQ + XQB) / 2, YQE + P, 2.4)))
    y8 = y(pinr("IO19"))
    track("/BUZ", (XR, y8), (XD, y8), (XD, YR4))
    track("/Q_B", (XD + 10.16, YR4), (XQB, YR4 + 1.1), (XQB, YQE + P))
    YC = YBZ + 4.2                                     # el colector pasa por debajo del zumbador
    track("/Q_C", (XQ, YQE + 2 * P), (XQ, YC), (XBN, YC), (XBN, YBZ))
    track("/Q_C", (XBN, YBZ), (XBN, YD4))

    # --- +3V3: del pin 1 izquierdo, por arriba de las filas, a VCC del GY-521 y al zumbador
    track("+3V3", (XL, y(1)), (XL, yj(1)), (XJ, yj(1)))
    track("+3V3", (XJ, yj(1)), (X3V, yj(1)), (X3V, YD4))
    track("+3V3", (X3V, YD4), (X3V, YBZ))

    # --- GND: tronco bajo el DevKit, riel inferior y barra de los catodos ------------------
    XT = XR - 3.0
    YRAIL = y(PINS_PER_ROW) + 2.1
    y14 = y(pinl("GND"))
    gnd_r = [i + 1 for i, s in enumerate(J3_RIGHT) if s == "GND"]      # pines 1 y 7
    track("GND", (XT, y(gnd_r[0])), (XT, YRAIL), (LK, YRAIL), (LK, yled["G"]))
    track("GND", (LK, yled["G"]), (LK, yled["A"]))
    track("GND", (LK, yled["A"]), (LK, yled["R"]))
    for g in gnd_r:
        track("GND", (XT, y(g)), (XR, y(g)))
    track("GND", (XL, y14), (XT, y14))
    track("GND", (X_TERMINAL, yb2), (X_TERMINAL, y14), (XL, y14))
    track("GND", (XR, y(gnd_r[0])), (XJ, yj(2)))                       # GND del GY-521 (recta)
    track("GND", (XQ, YQE), (LK, YQE))                                 # emisor

    # --- I2C y boton ---------------------------------------------------------------------
    ys, yd = y(pinr("IO22")), y(pinr("IO21"))
    track("/SCL", (XR, ys), (XR + 2.5, ys), (XR + 2.5 + (ys - yj(3)), yj(3)), (XJ, yj(3)))
    track("/SDA", (XR, yd), (XR + 2.0, yd), (XR + 2.0 + (yd - yj(4)), yj(4)), (XJ, yj(4)))
    track("/BTN", (XL, yb1), (X_TERMINAL, yb1))

    holes = [(MOUNT_INSET_MM, MOUNT_INSET_MM), (W - MOUNT_INSET_MM, MOUNT_INSET_MM),
             (MOUNT_INSET_MM, H - MOUNT_INSET_MM), (W - MOUNT_INSET_MM, H - MOUNT_INSET_MM)]
    return dict(parts=parts, tracks=tracks, size=(W, H), holes=holes, row=row,
                devkit=(XL, XR, y(1), y(PINS_PER_ROW)))


def netlist(lay):
    """red -> lista ordenada de 'REF.pad' (la referencia para comprobar la placa y el esquematico)."""
    nets = {}
    for part in lay["parts"]:
        for num, _x, _y, _d, netname, _shape in part["pads"]:
            if netname:
                nets.setdefault(netname, []).append(f"{part['ref']}.{num}")
    return {n: sorted(v) for n, v in sorted(nets.items())}


# ----------------------------------------------------------------------------------------
# Escritura con pcbnew
# ----------------------------------------------------------------------------------------
def build_board(lay, path):
    import pcbnew
    mm = pcbnew.FromMM
    pt = lambda x, y: pcbnew.VECTOR2I(mm(ORIGIN[0] + x), mm(ORIGIN[1] + y))
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    ds = board.GetDesignSettings()
    ds.m_TrackMinWidth = mm(MIN_TRACK)
    ds.m_MinClearance = mm(MIN_CLEARANCE)
    ds.m_CopperEdgeClearance = mm(EDGE_CLEARANCE)
    tb = board.GetTitleBlock()
    tb.SetTitle(SHEET["title"])
    tb.SetRevision(SHEET["rev"])
    tb.SetComment(0, f"Separacion entre filas del DevKit: {lay['row']:.2f} mm")
    tb.SetComment(1, "Cobre solo en B.Cu. Generado por gen_panel.py: no editar a mano")

    nets = {"": board.GetNetInfo().GetNetItem(0)}
    for name in netlist(lay):
        nets[name] = pcbnew.NETINFO_ITEM(board, name)
        board.Add(nets[name])

    pin_names = {k: dict(left + right) for k, (left, right) in SCH_PINS.items()}
    cu = pcbnew.LSET()
    for layer in (pcbnew.B_Cu, pcbnew.B_Mask):
        cu.AddLayer(layer)

    def text(parent, s, x, y, size=0.8, layer=pcbnew.F_Fab, justify="center", angle=0):
        t = pcbnew.PCB_TEXT(parent)
        t.SetText(s)
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
        t.SetTextThickness(mm(size * 0.15))
        t.SetHorizJustify({"left": pcbnew.GR_TEXT_H_ALIGN_LEFT, "right": pcbnew.GR_TEXT_H_ALIGN_RIGHT,
                           "center": pcbnew.GR_TEXT_H_ALIGN_CENTER}[justify])
        t.SetPosition(pt(x, y))
        if angle:
            t.SetTextAngle(pcbnew.EDA_ANGLE(angle, pcbnew.DEGREES_T))
        parent.Add(t)

    def shape(parent, kind, a, b, layer=pcbnew.F_Fab, width=0.12):
        s = pcbnew.PCB_SHAPE(parent)
        s.SetShape({"line": pcbnew.SHAPE_T_SEGMENT, "rect": pcbnew.SHAPE_T_RECT, "circle": pcbnew.SHAPE_T_CIRCLE}[kind])
        s.SetLayer(layer)
        s.SetWidth(mm(width))
        s.SetStart(pt(*a))
        s.SetEnd(pt(*b))
        parent.Add(s)

    for part in lay["parts"]:
        fp = pcbnew.FOOTPRINT(board)
        xs = [p[1] for p in part["pads"]]
        ys = [p[2] for p in part["pads"]]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        fp.SetPosition(pt(cx, cy))
        fp.SetReference(part["ref"])
        fp.SetValue(part["value"])
        fp.SetFPID(pcbnew.LIB_ID("panel", "PANEL_" + part["kind"].upper()))
        fp.SetAttributes(pcbnew.FP_THROUGH_HOLE)
        fp.Reference().SetLayer(pcbnew.F_Fab)
        fp.Reference().SetTextSize(pcbnew.VECTOR2I(mm(0.9), mm(0.9)))
        fp.Reference().SetTextThickness(mm(0.14))
        fp.Value().SetLayer(pcbnew.F_Fab)
        fp.Value().SetVisible(False)
        board.Add(fp)
        for num, x, y, drill, netname, pad_shape in part["pads"]:
            pad = pcbnew.PAD(fp)
            pad.SetNumber(num)
            pad.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
            pad.SetShape(pcbnew.PAD_SHAPE_RECT if pad_shape == "rect" else pcbnew.PAD_SHAPE_CIRCLE)
            size = mm(drill + PAD_EXTRA)
            pad.SetSize(pcbnew.VECTOR2I(size, size))
            pad.SetDrillSize(pcbnew.VECTOR2I(mm(drill), mm(drill)))
            pad.SetLayerSet(cu)
            pad.SetPosition(pt(x, y))
            if not netname:      # mismo nombre que KiCad da a un pin con marca de "no conectado"
                netname = f"unconnected-({part['ref']}-{pin_names[part['kind']][num]}-Pad{num})"
                nets[netname] = pcbnew.NETINFO_ITEM(board, netname)
                board.Add(nets[netname])
            pad.SetNet(nets[netname])
            fp.Add(pad)
        # dibujo de montaje (F.Fab): no se fresa, solo documenta
        kind = part["kind"]
        ref_at = (cx, min(ys) - 1.9)
        if kind == "resistor":
            x1, x2 = min(xs), max(xs)
            shape(fp, "rect", (cx - 3.15, cy - 1.25), (cx + 3.15, cy + 1.25))
            shape(fp, "line", (x1, cy), (cx - 3.15, cy))
            shape(fp, "line", (cx + 3.15, cy), (x2, cy))
            text(fp, part["value"], cx + 1.2, cy, 0.8)
            ref_at = (cx - 1.6, cy)
        elif kind == "diode":
            shape(fp, "rect", (cx - 1.9, cy - 0.95), (cx + 1.9, cy + 0.95))
            shape(fp, "line", (cx + 1.3, cy - 0.95), (cx + 1.3, cy + 0.95))     # banda = catodo (pad 1)
            shape(fp, "line", (min(xs), cy), (cx - 1.9, cy))
            shape(fp, "line", (cx + 1.9, cy), (max(xs), cy))
            ref_at = (cx - 0.4, cy)
        elif kind == "led":
            shape(fp, "circle", (cx, cy), (cx + 2.5, cy))
            shape(fp, "line", (cx + 2.3, cy - 1.0), (cx + 2.3, cy + 1.0))       # lado plano = catodo
            text(fp, "K", max(xs) + 2.2, cy - 1.2, 0.7)
            ref_at = (cx, cy - 1.75)
        elif kind in ("buzzer", "npn"):
            ccx, ccy, r = part["circle"]
            shape(fp, "circle", (ccx, ccy), (ccx + r, ccy))
            if kind == "buzzer":
                text(fp, "+", max(xs), cy - 1.9, 1.0)
                ref_at = (ccx, ccy - 3.0)
            else:
                shape(fp, "line", (ccx - 1.7, ccy - 1.7), (ccx - 1.7, ccy + 1.7))   # cara plana (2N2222)
                for (num, x, y, *_), s in zip(part["pads"], "EBC"):
                    text(fp, s, x + (1.5 if num != "2" else -1.5), y, 0.7)
                ref_at = (ccx + 3.9, ccy + 1.3)
        else:
            x1, y1, x2, y2 = part["box"]
            shape(fp, "rect", (x1, y1), (x2, y2))
            for lx, ly, s, just in part["labels"]:
                text(fp, s, lx, ly, 0.7, justify=just)
            if kind == "devkit":
                text(fp, "ANTENA (pin 1)", (x1 + x2) / 2, y1 + 1.4, 1.0)
                text(fp, "USB", (x1 + x2) / 2, y2 - 1.4, 1.0)
                ref_at = ((x1 + x2) / 2, (y1 + y2) / 2)
            elif kind == "gy521":
                text(fp, "GY-521", x2 - 3.2, (y1 + y2) / 2, 0.9, angle=90)
                ref_at = (x2 - 1.4, (y1 + y2) / 2)
            else:
                ref_at = (cx, y2 + 1.0)
        fp.Reference().SetPosition(pt(*ref_at))
        if kind in ("gy521",):
            fp.Reference().SetTextAngle(pcbnew.EDA_ANGLE(90, pcbnew.DEGREES_T))

    for i, (x, y) in enumerate(lay["holes"], 1):
        fp = pcbnew.FOOTPRINT(board)
        fp.SetPosition(pt(x, y))
        fp.SetReference(f"H{i}")
        fp.SetValue("M3")
        fp.SetFPID(pcbnew.LIB_ID("panel", "PANEL_HOLE_M3"))
        fp.SetAttributes(pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_BOARD_ONLY)
        fp.Reference().SetLayer(pcbnew.F_Fab)
        fp.Reference().SetVisible(False)
        fp.Value().SetLayer(pcbnew.F_Fab)
        fp.Value().SetVisible(False)
        board.Add(fp)
        pad = pcbnew.PAD(fp)
        pad.SetNumber("")
        pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
        pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
        pad.SetSize(pcbnew.VECTOR2I(mm(MOUNT_HOLE_MM), mm(MOUNT_HOLE_MM)))
        pad.SetDrillSize(pcbnew.VECTOR2I(mm(MOUNT_HOLE_MM), mm(MOUNT_HOLE_MM)))
        pad.SetLayerSet(pcbnew.PAD.UnplatedHoleMask())
        pad.SetPosition(pt(x, y))
        fp.Add(pad)
        shape(fp, "circle", (x, y), (x + 2.75, y))          # cabeza de tornillo M3

    for netname, width, pts in lay["tracks"]:
        for a, b in zip(pts, pts[1:]):
            if a == b:
                continue
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(pt(*a))
            t.SetEnd(pt(*b))
            t.SetWidth(mm(width))
            t.SetLayer(pcbnew.B_Cu)
            t.SetNet(nets[netname])
            board.Add(t)

    W, H = lay["size"]
    shape(board, "rect", (0, 0), (W, H), pcbnew.Edge_Cuts, 0.1)
    text(board, f"PANEL ESP32 rev {SHEET['rev']}  filas {lay['row']:.2f} mm  (vista superior)",
         W / 2, H + 2.0, 1.2, pcbnew.Cmts_User)
    board.BuildConnectivity()
    pcbnew.SaveBoard(str(path), board)
    return board


# ----------------------------------------------------------------------------------------
# Esquematico (.kicad_sch): cada parte es una caja con sus pines y cada pin lleva la
# etiqueta de su red; no hay cables largos. Sale de la misma tabla que la placa.
# ----------------------------------------------------------------------------------------
SCH_GRID = 2.54
SCH_PLACE = {  # ref -> (columna, renglon) en pasos de 2.54 mm sobre una hoja A4
    "U1": (50, 16), "J2": (18, 24), "J1": (75, 14),
    "R1": (75, 30), "D1": (93, 30), "R2": (75, 34), "D2": (93, 34), "R3": (75, 38), "D3": (93, 38),
    "R4": (75, 44), "Q1": (93, 44), "D4": (75, 52), "BZ1": (93, 52)}
SCH_PINS = {   # tipo -> (pines a la izquierda, pines a la derecha) como (numero de pad, nombre)
    "resistor": ([("1", "1")], [("2", "2")]),
    "led": ([("2", "A")], [("1", "K")]),
    "diode": ([("2", "A")], [("1", "K")]),
    "buzzer": ([("1", "+")], [("2", "-")]),
    "npn": ([("2", "B")], [("3", "C"), ("1", "E")]),
    "terminal": ([], [("1", "1"), ("2", "2")]),
    "gy521": ([(str(k), n) for k, n in enumerate(GY521_PINS, 1)], []),
    "devkit": ([(f"L{i}", n) for i, n in enumerate(J2_LEFT, 1)], [(f"R{i}", n) for i, n in enumerate(J3_RIGHT, 1)]),
}
SCH_WIDTH = {"devkit": 10, "gy521": 5}     # ancho de la caja en pasos (6 si no se indica)


def build_schematic(lay, path, name="panel"):
    import uuid
    uid = lambda *k: str(uuid.uuid5(uuid.NAMESPACE_URL, "fresadora-panel/" + "/".join(map(str, k))))
    G = SCH_GRID
    f = lambda v: f"{v:.2f}".rstrip("0").rstrip(".")
    font = "(effects (font (size 1.27 1.27)))"
    hidden = "(effects (font (size 1.27 1.27)) (hide yes))"
    root = uid("root")
    out = [f'(kicad_sch (version 20250114) (generator "gen_panel") (generator_version "9.0") (uuid "{root}") (paper "A4")',
           f'  (title_block (title "{SHEET["title"]}") (rev "{SHEET["rev"]}") '
           f'(comment 1 "Generado por gen_panel.py. Orden de pines del DevKit: ESP32-DevKitC V4, verificar contra la placa real"))',
           "  (lib_symbols"]

    def pin_xy(kind, side, i):
        """Punto de conexion del pin i (0..) en coordenadas del simbolo (Y hacia arriba)."""
        wbox = SCH_WIDTH.get(kind, 6) * G
        return (-G if side == 0 else wbox + G), -(i + 1) * G

    for kind, sides in SCH_PINS.items():
        sym = "PANEL_" + kind.upper()
        wbox = SCH_WIDTH.get(kind, 6) * G
        hbox = (max(len(sides[0]), len(sides[1])) + 1) * G
        out += [f'    (symbol "panel:{sym}" (pin_names (offset 0.762)) (exclude_from_sim no) (in_bom yes) (on_board yes)',
                f'      (property "Reference" "X" (at 0 1.27 0) (effects (font (size 1.27 1.27)) (justify left)))',
                f'      (property "Value" "{sym}" (at 0 {f(-hbox - 1.27)} 0) (effects (font (size 1.27 1.27)) (justify left)))',
                f'      (property "Footprint" "panel:{sym}" (at 0 0 0) {hidden})',
                f'      (property "Datasheet" "" (at 0 0 0) {hidden})',
                f'      (property "Description" "" (at 0 0 0) {hidden})',
                f'      (symbol "{sym}_0_1" (rectangle (start 0 0) (end {f(wbox)} {f(-hbox)}) '
                f'(stroke (width 0.254) (type default)) (fill (type background))))',
                f'      (symbol "{sym}_1_1"']
        for side in (0, 1):
            for i, (num, pname) in enumerate(sides[side]):
                x, y = pin_xy(kind, side, i)
                out.append(f'        (pin passive line (at {f(x)} {f(y)} {0 if side == 0 else 180}) (length 2.54) '
                           f'(name "{pname}" {font}) (number "{num}" {font}))')
        out += ["      )", "      (embedded_fonts no))"]
    out.append("  )")

    for part in lay["parts"]:
        kind, ref = part["kind"], part["ref"]
        sym = "PANEL_" + kind.upper()
        ox, oy = SCH_PLACE[ref][0] * G, SCH_PLACE[ref][1] * G
        net_of_pad = {p[0]: p[4] for p in part["pads"]}
        hbox = (max(len(SCH_PINS[kind][0]), len(SCH_PINS[kind][1])) + 1) * G
        out += [f'  (symbol (lib_id "panel:{sym}") (at {f(ox)} {f(oy)} 0) (unit 1) (exclude_from_sim no) (in_bom yes) '
                f'(on_board yes) (dnp no) (uuid "{uid(ref)}")',
                f'    (property "Reference" "{ref}" (at {f(ox)} {f(oy - 1.27)} 0) (effects (font (size 1.27 1.27)) (justify left)))',
                f'    (property "Value" "{part["value"]}" (at {f(ox)} {f(oy + hbox + 1.27)} 0) (effects (font (size 1.27 1.27)) (justify left)))',
                f'    (property "Footprint" "panel:{sym}" (at {f(ox)} {f(oy)} 0) {hidden})',
                f'    (property "Datasheet" "" (at {f(ox)} {f(oy)} 0) {hidden})',
                f'    (property "Description" "{part.get("note", "")}" (at {f(ox)} {f(oy)} 0) {hidden})']
        out += [f'    (pin "{num}" (uuid "{uid(ref, "pin", num)}"))' for side in SCH_PINS[kind] for num, _ in side]
        out += [f'    (instances (project "{name}" (path "/{root}" (reference "{ref}") (unit 1)))))']
        for side in (0, 1):
            for i, (num, _pname) in enumerate(SCH_PINS[kind][side]):
                px, py = pin_xy(kind, side, i)
                x, y = ox + px, oy - py
                netname = net_of_pad[num]
                just, ang = ("right", 180) if side == 0 else ("left", 0)
                if netname and netname not in POWER_NETS:      # tramo de cable bajo la etiqueta
                    x2 = x + (-3 * G if side == 0 else 3 * G)
                    out.append(f'  (wire (pts (xy {f(x)} {f(y)}) (xy {f(x2)} {f(y)})) (stroke (width 0) (type default)) '
                               f'(uuid "{uid(ref, "wire", num)}"))')
                if not netname:
                    out.append(f'  (no_connect (at {f(x)} {f(y)}) (uuid "{uid(ref, "nc", num)}"))')
                elif netname in POWER_NETS:
                    out.append(f'  (global_label "{netname}" (shape passive) (at {f(x)} {f(y)} {ang}) '
                               f'(effects (font (size 1.27 1.27)) (justify {just})) (uuid "{uid(ref, "lbl", num)}")\n'
                               f'    (property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at 0 0 0) {hidden}))')
                else:
                    # la etiqueta va en el extremo libre del cable, con el texto sobre el cable
                    back = ("left", 0) if side == 0 else ("right", 180)
                    out.append(f'  (label "{netname.lstrip("/")}" (at {f(x2)} {f(y)} {back[1]}) '
                               f'(effects (font (size 1.27 1.27)) (justify {back[0]} bottom)) (uuid "{uid(ref, "lbl", num)}"))')
    notes = ["Panel de operador: ESP32 DevKit 38 pines, GY-521, 3 LED, zumbador con NPN y bornera del boton.",
             "Las redes se unen por etiqueta. D4 es opcional (protege a Q1 del pico inductivo del zumbador).",
             "U1: L = fila J2 (3V3 ... 5V), R = fila J3 (GND ... CLK); pin 1 = extremo de la antena."]
    for i, line in enumerate(notes):
        out.append(f'  (text "{line}" (exclude_from_sim no) (at {f(18 * G)} {f((60 + i) * G)} 0) '
                   f'(effects (font (size 1.5 1.5)) (justify left bottom)) (uuid "{uid("note", i)}"))')
    out += ['  (sheet_instances (path "/" (page "1")))', "  (embedded_fonts no))", ""]
    Path(path).write_text("\n".join(out))
    return root


def project_json(name):
    """Archivo .kicad_pro minimo con las reglas de la placa (KiCad completa lo demas)."""
    cls = dict(bus_width=12, clearance=MIN_CLEARANCE, diff_pair_gap=0.25, diff_pair_via_gap=0.25,
               diff_pair_width=0.2, line_style=0, microvia_diameter=0.3, microvia_drill=0.1,
               pcb_color="rgba(0, 0, 0, 0.000)", schematic_color="rgba(0, 0, 0, 0.000)",
               via_diameter=1.6, via_drill=0.8, wire_width=6)
    return {
        "board": {"design_settings": {
            "defaults": {"track_widths": [0.0, TRACK_SIGNAL, TRACK_POWER]},
            "rules": {"min_clearance": MIN_CLEARANCE, "min_track_width": MIN_TRACK,
                      "min_copper_edge_clearance": EDGE_CLEARANCE, "min_hole_clearance": 0.25,
                      "min_hole_to_hole": 0.5, "min_through_hole_diameter": 0.7,
                      "min_via_annular_width": 0.4, "min_via_diameter": 1.6,
                      "min_connection": 0.0, "min_microvia_diameter": 0.2, "min_microvia_drill": 0.1,
                      "min_silk_clearance": 0.0, "min_text_height": 0.7, "min_text_thickness": 0.08,
                      "solder_mask_to_copper_clearance": 0.0, "use_height_for_length_calcs": True},
            "track_widths": [0.0, TRACK_SIGNAL, TRACK_POWER], "via_dimensions": [],
            "rule_severities": {"lib_footprint_issues": "ignore", "lib_footprint_mismatch": "ignore"}}},
        "boards": [], "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
        "meta": {"filename": f"{name}.kicad_pro", "version": 3},
        "net_settings": {
            "classes": [dict(cls, name="Default", priority=2147483647, track_width=TRACK_SIGNAL),
                        dict(cls, name="Power", priority=0, track_width=TRACK_POWER)],
            "meta": {"version": 4}, "net_colors": None, "netclass_assignments": None,
            "netclass_patterns": [{"netclass": "Power", "pattern": n} for n in POWER_NETS]},
        # los simbolos y huellas van dentro de los archivos (no hay biblioteca "panel" instalada)
        "erc": {"rule_severities": {"lib_symbol_issues": "ignore", "footprint_link_issues": "ignore",
                                    "lib_symbol_mismatch": "ignore"}},
        "pcbnew": {"last_paths": {}, "page_layout_descr_file": ""},
        "sheets": [], "text_variables": {}}


DRU = f"""(version 1)

# Fresadora SRM-20, una sola capa de cobre (B.Cu), barrenos sin metalizar.
# Reglas de la tarea 13 del plan. Generado por gen_panel.py.

(rule "Una capa: nada de cobre en F.Cu"
	(layer "F.Cu")
	(constraint disallow track zone))

(rule "Sin vias (no hay metalizado)"
	(constraint disallow via))

(rule "Ancho minimo de pista"
	(constraint track_width (min {MIN_TRACK}mm)))

(rule "Pistas de alimentacion"
	(condition "A.NetClass == 'Power'")
	(constraint track_width (min {TRACK_POWER}mm)))

(rule "Separacion minima"
	(constraint clearance (min {MIN_CLEARANCE}mm)))

(rule "Anillo minimo (soldadura a mano, sin metalizar)"
	(constraint annular_width (min 0.4mm)))

(rule "Separacion al borde"
	(constraint edge_clearance (min {EDGE_CLEARANCE}mm)))
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--row", type=float, default=ROW_SPACING_MM, help="separacion entre filas del DevKit (mm)")
    ap.add_argument("--buzzer", type=float, default=BUZZER_PITCH_MM, help="paso entre pines del zumbador (mm)")
    ap.add_argument("--gy-dx", type=float, default=GY521_DX_MM, help="de la fila derecha a la tira del GY-521 (mm)")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent), help="carpeta de salida")
    ap.add_argument("--name", default="panel")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    lay = layout(a.row, a.buzzer, a.gy_dx)
    build_board(lay, out / f"{a.name}.kicad_pcb")
    build_schematic(lay, out / f"{a.name}.kicad_sch", a.name)
    (out / f"{a.name}.kicad_pro").write_text(json.dumps(project_json(a.name), indent=2) + "\n")
    (out / f"{a.name}.kicad_dru").write_text(DRU)
    (out / f"{a.name}_netlist.json").write_text(json.dumps(netlist(lay), indent=1) + "\n")
    W, H = lay["size"]
    n_pads = sum(len(p["pads"]) for p in lay["parts"])
    print(f"{a.name}: placa {W:.2f} x {H:.2f} mm, filas a {a.row:.2f} mm, "
          f"{len(lay['parts'])} partes, {n_pads} pads, {len(netlist(lay))} redes")


if __name__ == "__main__":
    main()
