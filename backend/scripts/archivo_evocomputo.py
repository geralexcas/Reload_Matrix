"""Consulta local de órdenes, equipos y garantías de Evocomputo 2026."""

import os
from contextlib import closing
from html import escape
from secrets import compare_digest
from urllib.parse import urlencode

import psycopg2
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from psycopg2.extras import RealDictCursor

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
autenticacion = HTTPBasic()
ESTADOS = {
    "RECEIVED": "Recibida", "DIAGNOSIS": "En diagnóstico", "APPROVED": "Aprobada",
    "IN_REPAIR": "En reparación", "WAITING_PARTS": "En espera de repuestos",
    "READY": "Lista para entregar", "DELIVERED": "Entregada", "CANCELLED": "Anulada",
    "ACTIVE": "Activa", "EXPIRED": "Vencida", "VOID": "Anulada", "CLAIMED": "Reclamada",
}
TAMANO_PAGINA = 25


def verificar(credencial: HTTPBasicCredentials = Depends(autenticacion)):
    clave = os.environ["EVOCOMPUTO_ARCHIVO_CLAVE"]
    usuario_valido = compare_digest(credencial.username.encode(), b"consulta")
    clave_valida = compare_digest(credencial.password.encode(), clave.encode())
    if not (usuario_valido and clave_valida):
        raise HTTPException(401, "Acceso no autorizado", {"WWW-Authenticate": "Basic"})


def consultar(consulta, parametros=()):
    with closing(psycopg2.connect(os.environ["EVOCOMPUTO_ARCHIVO_URL"])) as conexion:
        conexion.set_session(readonly=True)
        with conexion.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("SET LOCAL TIME ZONE 'America/Bogota'")
            cursor.execute(consulta, parametros)
            return cursor.fetchall()


def dato(valor):
    return escape(str(valor)) if valor is not None and valor != "" else "—"


def tarjeta(titulo, texto):
    return f"<article><h2>{escape(titulo)}</h2>{texto}</article>"


def vista(titulo, contenido, seleccion=""):
    ordenes = ' aria-current="page"' if seleccion == "ordenes" else ""
    pendientes = ' aria-current="page"' if seleccion == "pendientes" else ""
    return HTMLResponse(f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(titulo)} · Evocomputo 2026</title>
<style>
:root {{color-scheme:light;--tinta:#17242b;--fondo:#f3f6f5;--borde:#d5dfdc;--acento:#125649}}
* {{box-sizing:border-box}} body {{margin:0;font-family:system-ui,sans-serif;color:var(--tinta);background:var(--fondo)}}
main,header>div {{max-width:1080px;margin:auto;padding:1.3rem}} header {{background:#13382f;color:white}}
header strong {{font-size:1.2rem}} header small {{display:block;color:#c8e2d6;margin-top:.25rem}}
nav {{display:flex;gap:.6rem;flex-wrap:wrap}} a {{color:var(--acento)}} nav a,button {{padding:.65rem .85rem;border-radius:.4rem}}
nav a[aria-current] ,button {{background:var(--acento);color:white}} button {{border:0;cursor:pointer}}
form {{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin-bottom:1rem}}
input {{padding:.65rem;border:1px solid var(--borde);border-radius:.4rem;min-width:min(100%,18rem)}}
article,.tabla {{background:white;border:1px solid var(--borde);border-radius:.5rem;padding:1rem;margin:1rem 0}}
.tabla {{overflow:auto;padding:0}} table {{border-collapse:collapse;width:100%;text-align:left}}
th,td {{padding:.65rem;border-bottom:1px solid var(--borde)}} th {{background:#e7efec}}
h1 {{font-size:1.65rem}} h2 {{font-size:1.15rem;margin-top:0}}
dd {{margin:0 0 .65rem;white-space:pre-wrap}} dt {{font-weight:600}}
</style></head><body><header><div><strong>Evocomputo</strong><small>Archivo 2026 · Solo consulta</small></div></header>
<main><nav aria-label="Archivo"><a href="/"{ordenes}>Órdenes y garantías</a>
<a href="/pendientes"{pendientes}>Pendientes de entrega</a></nav><h1>{escape(titulo)}</h1>{contenido}</main>
</body></html>""", headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"})


def listar(busqueda, pagina, pendientes):
    filtros = """
        WHERE pone.numero ILIKE %(patron)s ESCAPE '!'
           OR coalesce(pone.cliente, '') ILIKE %(patron)s ESCAPE '!'
           OR EXISTS (SELECT 1 FROM equipos WHERE orden_id = pone.id
                       AND serie ILIKE %(patron)s ESCAPE '!')
    """
    tabla = "pendientes" if pendientes else "ordenes"
    patron = "%" + busqueda.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
    filas = consultar(
        f"""SELECT pone.id, pone.numero, pone.cliente, pone.recepcion::date AS fecha, pone.estado,
               (SELECT string_agg(eq.serie, ', ' ORDER BY eq.id)
                FROM equipos eq WHERE eq.orden_id = pone.id) AS series,
               (SELECT count(*) FROM garantias g WHERE g.orden_id = pone.id) AS garantias
        FROM {tabla} pone {filtros}
        ORDER BY pone.recepcion DESC, pone.id DESC LIMIT %(limite)s OFFSET %(desplazamiento)s""",
        {"patron": patron, "limite": TAMANO_PAGINA + 1, "desplazamiento": (pagina - 1) * TAMANO_PAGINA},
    )
    ruta = "/pendientes" if pendientes else "/"
    cuerpo = "".join(
        f'<tr><td><a href="/ordenes/{fila["id"]}">{dato(fila["numero"])}</a></td>'
        f'<td>{dato(fila["fecha"])}</td><td>{dato(fila["cliente"])}</td><td>{dato(fila["series"])}</td>'
        f'<td>{dato(ESTADOS.get(fila["estado"], fila["estado"]))}</td><td>{fila["garantias"]}</td></tr>'
        for fila in filas[:TAMANO_PAGINA]
    )
    if cuerpo:
        cuerpo = ('<div class="tabla"><table><thead><tr><th>Orden</th><th>Recepción</th>'
                  '<th>Cliente</th><th>Series</th><th>Estado</th><th>Garantías</th>'
                  f'</tr></thead><tbody>{cuerpo}</tbody></table></div>')
    else:
        cuerpo = "<p>No hay órdenes para esta consulta.</p>"
    enlaces = []
    for etiqueta, destino, mostrar in (
        ("Anterior", pagina - 1, pagina > 1),
        ("Siguiente", pagina + 1, len(filas) > TAMANO_PAGINA),
    ):
        if mostrar:
            parametros = escape(urlencode({"buscar": busqueda, "pagina": destino}))
            enlaces.append(f'<a href="{ruta}?{parametros}">{etiqueta}</a>')
    formulario = (f'<form method="get" action="{ruta}"><label for="buscar">Orden, cliente o serie</label>'
                  f'<input id="buscar" name="buscar" value="{escape(busqueda)}" maxlength="100">'
                  '<button type="submit">Buscar</button></form>')
    return vista("Pendientes de entrega" if pendientes else "Órdenes y garantías",
                 formulario + cuerpo + "<nav>" + "".join(enlaces) + "</nav>", tabla)


@app.get("/", dependencies=[Depends(verificar)])
def ordenes(buscar: str = Query("", max_length=100), pagina: int = Query(1, ge=1, le=10000)):
    return listar(buscar.strip(), pagina, False)


@app.get("/pendientes", dependencies=[Depends(verificar)])
def pendientes(buscar: str = Query("", max_length=100), pagina: int = Query(1, ge=1, le=10000)):
    return listar(buscar.strip(), pagina, True)


@app.get("/ordenes/{orden_id}", dependencies=[Depends(verificar)])
def detalle(orden_id: int):
    resultados = consultar("SELECT * FROM ordenes WHERE id = %s", (orden_id,))
    if not resultados:
        raise HTTPException(404, "Orden inexistente en el archivo 2026")
    orden = resultados[0]
    equipos = consultar("SELECT * FROM equipos WHERE orden_id = %s ORDER BY id", (orden_id,))
    garantias = consultar("SELECT * FROM garantias WHERE orden_id = %s ORDER BY inicio, id", (orden_id,))

    def ficha(campos):
        return "<dl>" + "".join(f"<dt>{escape(label)}</dt><dd>{dato(value)}</dd>" for label, value in campos) + "</dl>"

    resumen = ficha([
        ("Cliente", orden["cliente"]), ("Recepción", orden["recepcion"]),
        ("Estado", ESTADOS.get(orden["estado"], orden["estado"])),
        ("Entrega estimada", orden["entrega_estimada"]), ("Entrega real", orden["entrega_real"]),
        ("Motivo de recepción", orden["problema"]), ("Diagnóstico", orden["diagnostico"]),
        ("Notas y accesorios", orden["notas"]),
        ("Garantía aplicada", "Sí" if orden["garantia_aplicada"] else "No registrada"),
    ])
    lista_equipos = "".join(ficha([
        ("Equipo", e["descripcion"]), ("Marca", e["marca"]), ("Modelo", e["modelo"]),
        ("Serie", e["serie"]), ("Falla reportada", e["falla"]), ("Estado de garantía", e["garantia_estado"]),
    ]) for e in equipos)
    lista_garantias = "".join(ficha([
        ("Tipo", g["tipo"]), ("Estado registrado", ESTADOS.get(g["estado"], g["estado"])),
        ("Inicio", g["inicio"]), ("Fin", g["fin"]), ("Descripción", g["descripcion"]),
        ("Condiciones", g["condiciones"]), ("Fecha de reclamación", g["reclamacion_fecha"]),
        ("Reclamación", g["reclamacion"]), ("Resolución", g["resolucion"]),
    ]) for g in garantias)
    return vista(f'Orden {orden["numero"]}', tarjeta("Recepción original", resumen)
                 + tarjeta("Equipos", lista_equipos or "<p>Sin equipos registrados.</p>")
                 + tarjeta("Garantías y reclamaciones", lista_garantias or "<p>Sin garantías registradas.</p>"))
