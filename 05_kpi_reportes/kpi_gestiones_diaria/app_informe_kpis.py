"""Página local del informe de KPIs de gestiones diarias (ANALISIS-030 / TAREA-063, Equipo 2026-10-31, pedido de Analista).

Se elige la cartera y las fechas: «Actualizar» consulta la BD y muestra el informe; «Exportar» guarda el HTML y el
Excel en `salida` (los mismos archivos que genera generar_informe_kpis.py). Recargar la página (F5) vuelve a consultar.
Usa las mismas reglas del script: en Crm_Sistema, fechas dentro de la campaña activa y una sola campaña activa.

Corre solo en esta PC: 127.0.0.1:5003 y sin debug (5000 dashboard_masivo, 5001 dashboard_predictivo, 5002 el
tablero de evolución). Se abre sin ventana con Abrir_Informe_KPIs.pyw, o con la ventana negra a la vista (para ver el
detalle) con Lanzar_Informe_KPIs.bat. Se apaga sola al cerrar su pestaña (Analista, 2026-10-31): la página avisa cada 10 s
que sigue abierta y avisa al cerrarse; sin pestañas abiertas ni consultas en curso, se apaga a los 15 s (a los 5 min
si el navegador se cerró de golpe sin avisar). Una consulta en curso nunca se corta.
Requisito, además de los del script: flask (pip install flask).
"""
import argparse
import html
import io
import json
import secrets
import socket
import sys
import threading
import time
import traceback
import webbrowser
from contextlib import redirect_stdout
from pathlib import Path

import pandas as pd
from flask import Flask, Response, request
from werkzeug.serving import WSGIRequestHandler, make_server

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generar_informe_kpis as k  # noqa: E402

HOST, PUERTO = "127.0.0.1", 5003
URL = f"http://{HOST}:{PUERTO}/"
LATIDO_S = 10   # cada cuántos segundos la página avisa que sigue abierta
INSTANCIA = secrets.token_hex(8)   # cada vez que arranca el programa: las pestañas de una vez anterior no cuentan
app = Flask(__name__)
ULTIMO = {"clave": None, "inf": None, "campana": None}   # último informe mostrado (la página es de un solo usuario)
CAMPANAS_CACHE = {}   # cartera -> (momento, lista de campañas): la lista se pide a la BD como mucho cada 10 min


# --------------------------------------------------------------------------- #
# Apagado al cerrar la pestaña (Analista: «que cuando se cierre la pestaña web también desaparezca»)
# --------------------------------------------------------------------------- #
class Vida:
    """Pestañas abiertas y pedidos en curso; decide cuándo apagarse. Tiempos en segundos (reloj monotónico)."""
    GRACIA = 15           # sin pestañas ni pedidos: cubre el cambio de página al «Actualizar» o con F5
    VENCE = 300           # sin latidos: pestaña dada por cerrada (en segundo plano el navegador late ~1 vez por minuto)
    ESPERA_INICIAL = 120  # para que el navegador abra la página la primera vez
    SALTO = 30            # una revisión tan atrasada = la PC estuvo suspendida

    def __init__(self, ahora: float):
        self.pestanas = {}
        self.en_curso = 0
        self.ultima = self.revision = ahora
        self.vista = False

    def latido(self, pestana: str, ahora: float):
        self.pestanas[pestana] = ahora
        self.vista = True

    def adios(self, pestana: str):
        self.pestanas.pop(pestana, None)

    def apagar(self, ahora: float) -> bool:
        if ahora - self.revision > self.SALTO:   # al despertar la PC, las pestañas tienen tiempo de volver a latir
            self.pestanas = dict.fromkeys(self.pestanas, ahora)
            self.ultima = ahora
        self.revision = ahora
        if self.en_curso:
            return False
        self.pestanas = {p: t for p, t in self.pestanas.items() if ahora - t <= self.VENCE}
        if self.pestanas:
            return False
        return ahora - self.ultima > (self.GRACIA if self.vista else self.ESPERA_INICIAL)


CANDADO = threading.Lock()
VIDA = Vida(time.monotonic())


class ContarPedidos:
    """Cuenta los pedidos en curso y anota la hora del último (envuelve la aplicación)."""

    def __init__(self, wsgi):
        self.wsgi = wsgi

    def __call__(self, environ, start_response):
        with CANDADO:
            VIDA.en_curso += 1
        try:
            return self.wsgi(environ, start_response)
        finally:
            with CANDADO:
                VIDA.en_curso -= 1
                VIDA.ultima = time.monotonic()


app.wsgi_app = ContarPedidos(app.wsgi_app)


def vigilar(srv, cada: float = 2.0):
    """En otro hilo: apaga el servidor cuando ya no queda ninguna pestaña abierta."""
    while True:
        time.sleep(cada)
        with CANDADO:
            antes = len(VIDA.pestanas)
            apagar = VIDA.apagar(time.monotonic())
            vencidas = antes - len(VIDA.pestanas)
        if vencidas:
            print(f"{vencidas} pestaña(s) sin señales en {Vida.VENCE // 60} min: se dan por cerradas", flush=True)
        if not apagar:
            continue
        print("No quedan pestañas del informe abiertas: se apaga la página.", flush=True)
        srv.shutdown()
        return


class SinRuidoDeLatidos(WSGIRequestHandler):
    """Registra los pedidos como siempre, menos los latidos y adioses de la página.

    Una conexión que no pide nada se corta a los 10 s: el navegador a veces abre conexiones por adelantado y, con
    un solo hilo, una conexión muda dejaría la página esperando.
    """
    timeout = 10

    def log_request(self, code="-", size="-"):
        if not self.path.startswith(("/latido", "/adios", "/estado")):
            super().log_request(code, size)


# --------------------------------------------------------------------------- #
# Uso del script
# --------------------------------------------------------------------------- #
def args_sin_grupos():
    """Los grupos salen de la configuración del script, igual que al correrlo sin parámetros."""
    return argparse.Namespace(formacion=None, fabricacion=None, nombre_formacion=None, nombre_fabricacion=None,
                              config=None, cartera=None, desde=None, hasta=None, salida=None)


def ejecutar(funcion, *a):
    """Corre una función del script capturando la consola. Devuelve (resultado, consola, error)."""
    consola = io.StringIO()
    entrada_original = k._input
    k._input = lambda texto: "T"   # Cartera_G con varias campañas activas: usa todas (en la consola se pregunta)
    try:
        with redirect_stdout(consola):
            resultado = funcion(*a)
        return resultado, consola.getvalue(), ""
    except SystemExit as e:   # avisos del script (campaña, fechas, conexión): terminan con sys.exit
        return None, consola.getvalue(), str(e.code)
    except PermissionError as e:   # Windows no deja reemplazar un archivo abierto (el Excel de salida)
        nombre = Path(e.filename).name if e.filename else "el archivo"
        return None, consola.getvalue(), (f"No se pudo guardar {nombre}: ciérralo si está abierto en Excel "
                                          "y vuelve a exportar.")
    except Exception as e:  # error inesperado: se muestra y el detalle queda en la ventana del .bat
        traceback.print_exc()
        return None, consola.getvalue(), f"Error inesperado: {type(e).__name__}: {e}"
    finally:
        k._input = entrada_original


def validar(inf: dict) -> bool:
    resultados = [k.validar_grupo(res, inf["datos"]) for res in inf["resultados"].values()]
    return all(resultados)


def leer_parametros(fuente):
    clave = fuente.get("cartera") or ""
    if clave not in k.CARTERAS:
        clave = next(iter(k.CARTERAS))
    hoy = pd.Timestamp.today().normalize()
    txt_desde, txt_hasta = (fuente.get("desde") or "").strip(), (fuente.get("hasta") or "").strip()
    desde = k.leer_fecha(txt_desde) if txt_desde else hoy.replace(day=1)
    hasta = k.leer_fecha(txt_hasta) if txt_hasta else hoy
    txt_camp = (fuente.get("campana") or "").strip()
    campana = int(txt_camp) if txt_camp.isdigit() and k.CARTERAS[clave]["bd"] == "crm_sistema" else None
    return clave, desde, hasta, campana


def lista_campanas(clave):
    """Campañas que se pueden elegir para la cartera (Crm_Sistema): [{id, nombre, inicio, fin, activa}]. Cartera_G: []."""
    cfg = k.CARTERAS[clave]
    if cfg["bd"] != "crm_sistema":
        return []
    ahora = time.monotonic()
    guardada = CAMPANAS_CACHE.get(clave)
    if guardada and ahora - guardada[0] < 600:
        return guardada[1]
    fecha = lambda v: (lambda t: "" if pd.isna(t) else t.strftime("%Y-%m-%d"))(pd.to_datetime(v, errors="coerce"))
    conn = None
    try:
        conn, _, _ = k.conectar(cfg["bd"])
        df = k.campanas_de_cartera(conn, cfg["cartera_id"])
        lista = [{"id": int(r.idCampana), "nombre": str(r.Campana), "inicio": fecha(r.fecha_inicio),
                  "fin": fecha(r.fecha_fin), "activa": str(r.activo).strip() in ("1", "1.0", "True")}
                 for r in df.itertuples(index=False)]
    except (Exception, SystemExit):   # sin BD o sin la lista: la página sigue con «Campaña activa» como única opción
        return []
    finally:
        if conn is not None:
            conn.close()
    CAMPANAS_CACHE[clave] = (ahora, lista)
    return lista


def calcular(clave, desde, hasta, campana=None):
    """(inf, consola, error) del informe pedido; guarda el último para exportarlo sin volver a consultar."""
    if desde is None or hasta is None:
        return None, "", "Fecha no válida: usa el calendario o el formato DD/MM/AAAA."
    if desde > hasta:
        return None, "", "La fecha «Desde» es posterior a «Hasta»."
    inf, consola, error = ejecutar(k.calcular_informe, clave, desde, hasta, args_sin_grupos(), None, campana)
    if not error:
        ULTIMO.update(clave=clave, inf=inf, campana=campana)
    return inf, consola, error


# --------------------------------------------------------------------------- #
# Página
# --------------------------------------------------------------------------- #
ESTILO = """
body{font-family:Arial,Helvetica,sans-serif;margin:16px;color:#1F2933;background:#FFFFFF}
h1{font-size:18px;color:#2C3E54;margin:0 0 10px 0}
.barra{display:flex;gap:12px;align-items:flex-end;flex-wrap:wrap;padding:10px 12px;border:1px solid #D9DFE8;
       background:#F5F7FA;border-radius:4px}
.barra label{font-size:12px;color:#52606D;display:flex;flex-direction:column;gap:4px}
.barra select,.barra input{font-size:13px;padding:5px 6px;border:1px solid #BCC6D3;border-radius:3px}
.barra button{font-size:13px;padding:7px 16px;border:1px solid #2C3E54;border-radius:3px;cursor:pointer;
              background:#2C3E54;color:#FFFFFF}
.barra button.sec{background:#FFFFFF;color:#2C3E54}
.barra button:disabled{opacity:.6;cursor:wait}
.msg{margin:10px 0;padding:8px 12px;border-radius:3px;font-size:13px}
.error{background:#FDECEA;border:1px solid #C0473B}
.ok{background:#E8F5E9;border:1px solid #2E7D32}
.info{font-size:12px;color:#52606D;margin:10px 0 0 0}
details{font-size:12px;color:#52606D;margin:6px 0}
pre{white-space:pre-wrap;font-size:11px;background:#F5F7FA;padding:8px;border:1px solid #D9DFE8}
iframe{width:100%;border:0;display:block;margin-top:14px}
"""

SCRIPT = """
function ajustar(f){try{var d=f.contentDocument;if(d){f.style.height=(d.documentElement.scrollHeight+24)+'px';}}catch(e){}}
document.querySelectorAll('iframe[data-informe]').forEach(function(f){
  f.addEventListener('load',function(){
    ajustar(f);
    try{new ResizeObserver(function(){ajustar(f);}).observe(f.contentDocument.body);}
    catch(e){setInterval(function(){ajustar(f);},700);}
  });
});
// Campaña (Analista, 2026-11-02): al cambiar de cartera se cargan sus campañas; al elegir una, las fechas pasan a su periodo
// (hasta hoy si la campaña sigue en curso). «Campaña activa» deja las fechas como estaban.
function hoyIso(){var d=new Date();d.setMinutes(d.getMinutes()-d.getTimezoneOffset());return d.toISOString().slice(0,10);}
function llenarCampanas(lista){
  var s=document.getElementById('campana');s.innerHTML='';
  var o=document.createElement('option');o.value='';o.textContent='Campaña activa';s.appendChild(o);
  lista.forEach(function(c){var o=document.createElement('option');o.value=c.id;o.dataset.inicio=c.inicio;o.dataset.fin=c.fin;
    o.textContent=c.id+' · '+c.nombre+(c.activa?' (activa)':'');s.appendChild(o);});
  s.disabled=lista.length===0;
}
document.getElementById('cartera').addEventListener('change',function(){
  fetch('/campanas?cartera='+encodeURIComponent(this.value)).then(function(r){return r.json();})
    .then(llenarCampanas).catch(function(){llenarCampanas([]);});
});
document.getElementById('campana').addEventListener('change',function(){
  var o=this.options[this.selectedIndex];if(!o||!o.value||!o.dataset.inicio){return;}
  var h=hoyIso(),fin=o.dataset.fin||h;
  document.querySelector('input[name=desde]').value=o.dataset.inicio;
  document.querySelector('input[name=hasta]').value=(fin<h?fin:h);
});
document.getElementById('form').addEventListener('submit',function(){
  var b=document.getElementById('actualizar');b.disabled=true;b.textContent='Consultando…';
});
// Con addEventListener y otro nombre: en un onclick="exportar()" dentro del formulario, «exportar» sería el propio botón
document.getElementById('exportar').addEventListener('click',exportarInforme);
function exportarInforme(){
  var b=document.getElementById('exportar');b.disabled=true;b.textContent='Exportando…';
  fetch('/exportar',{method:'POST',body:new FormData(document.getElementById('form'))})
    .then(function(r){return r.json();})
    .then(function(j){var m=document.getElementById('mensaje');m.className='msg '+(j.ok?'ok':'error');m.textContent=j.mensaje;})
    .catch(function(e){var m=document.getElementById('mensaje');m.className='msg error';m.textContent='No se pudo exportar: '+e;})
    .finally(function(){b.disabled=false;b.textContent='Exportar a salida';});
}
// Latido: la pestaña avisa que sigue abierta; al cerrarse avisa «adiós». Sin pestañas, el programa se apaga solo.
// Si el programa se apagó, o la pestaña es de una vez anterior del programa (otra INSTANCIA), la pestaña avisa y
// deja de latir: así una pestaña vieja no mantiene vivo al programa nuevo.
var PESTANA=Math.random().toString(36).slice(2)+Date.now().toString(36);
var INSTANCIA='__INSTANCIA__';
var LATIENDO=null;
function datosPestana(){var d=new URLSearchParams();d.append('id',PESTANA);d.append('inst',INSTANCIA);return d;}
function apagada(){document.getElementById('apagada').style.display='block';if(LATIENDO){clearInterval(LATIENDO);LATIENDO=null;}}
function latido(){if(!LATIENDO){return;}fetch('/latido',{method:'POST',body:datosPestana()}).then(function(r){if(!r.ok){apagada();}}).catch(apagada);}
LATIENDO=setInterval(latido,__LATIDO_MS__);
latido();
document.addEventListener('visibilitychange',function(){if(document.visibilityState==='visible'){latido();}});
window.addEventListener('pageshow',function(e){if(e.persisted){latido();}});
// Adiós por dos vías y en dos momentos (ANALISIS-031 ronda 2): en Firefox, al cerrar la pestaña, el sendBeacon de
// pagehide no siempre llegaba. Los adioses repetidos no hacen daño: el programa solo cuenta el primero.
function adios(){var d=datosPestana();try{navigator.sendBeacon('/adios',d);}catch(e){}try{fetch('/adios',{method:'POST',body:datosPestana(),keepalive:true});}catch(e){}}
window.addEventListener('beforeunload',adios);
window.addEventListener('pagehide',adios);
"""


def pagina(clave, desde, hasta, inf=None, error="", consola="", validacion=None, campana=None) -> str:
    esc = html.escape
    opciones = "".join(
        f'<option value="{esc(c)}"{" selected" if c == clave else ""}>{esc(cfg["nombre"])}</option>'
        for c, cfg in k.CARTERAS.items()
    )
    lista = lista_campanas(clave)
    op_camp = '<option value="">Campaña activa</option>' + "".join(
        f'<option value="{c["id"]}" data-inicio="{esc(c["inicio"])}" data-fin="{esc(c["fin"])}"'
        f'{" selected" if c["id"] == campana else ""}>{c["id"]} · {esc(c["nombre"])}{" (activa)" if c["activa"] else ""}'
        '</option>' for c in lista)
    iso = lambda f: f.strftime("%Y-%m-%d") if f is not None else ""
    partes = [
        '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>Informe de KPIs de gestiones diarias</title><style>{ESTILO}</style></head><body>',
        '<h1>Informe de KPIs de gestiones diarias</h1>',
        '<form id="form" class="barra" method="get" action="/">'
        f'<label>Cartera<select id="cartera" name="cartera">{opciones}</select></label>'
        f'<label>Campaña<select id="campana" name="campana"{"" if lista else " disabled"}>{op_camp}</select></label>'
        f'<label>Desde<input type="date" name="desde" value="{iso(desde)}"></label>'
        f'<label>Hasta<input type="date" name="hasta" value="{iso(hasta)}"></label>'
        '<button id="actualizar" type="submit">Actualizar</button>'
        '<button id="exportar" type="button" class="sec">Exportar a salida</button>'
        '</form>',
        f'<div id="mensaje" class="msg error">{esc(error)}</div>' if error else '<div id="mensaje"></div>',
        '<div id="apagada" class="msg error" style="display:none">Esta página ya se cerró. Cierra esta pestaña y '
        'vuelve a abrir el informe con <b>Abrir_Informe_KPIs</b> o el acceso directo.</div>',
    ]
    if inf:
        ctx = inf["ctx"]
        campanas = ", ".join(f"{r.idCampana} · {r.Campana}" for r in ctx["detalle"].itertuples(index=False))
        periodo = (f" (del {k.fecha_txt(ctx['inicio'])} al {k.fecha_txt(ctx['fin'])})"
                   if ctx.get("inicio") is not None else "")
        estado = ("" if validacion is None else
                  (" · Comprobaciones: OK" if validacion else " · Comprobaciones: FALLA (ver detalle)"))
        partes.append(f'<p class="info"><b>{esc(inf["cfg"]["nombre"])}</b> · Campaña {esc(campanas)}{esc(periodo)}'
                      f' · Informe del {k.fecha_txt(inf["desde"])} al {k.fecha_txt(inf["hasta"])}{esc(estado)}</p>')
    if consola:
        partes.append(f'<details><summary>Detalle de la consulta</summary><pre>{esc(consola)}</pre></details>')
    if inf:
        for res in inf["resultados"].values():
            partes.append(f'<iframe data-informe="1" srcdoc="{html.escape(k.html_informe(res), quote=True)}"></iframe>')
    script = SCRIPT.replace("__LATIDO_MS__", str(int(LATIDO_S * 1000))).replace("__INSTANCIA__", INSTANCIA)
    partes.append(f"<script>{script}</script></body></html>")
    return "\n".join(partes)


@app.get("/")
def inicio():
    clave, desde, hasta, campana = leer_parametros(request.args)
    if "cartera" not in request.args:   # primera vez: solo el formulario
        return pagina(clave, desde, hasta)
    inf, consola, error = calcular(clave, desde, hasta, campana)
    if error:
        return pagina(clave, desde, hasta, error=error, consola=consola, campana=campana)
    validacion, consola_v, _ = ejecutar(validar, inf)
    return pagina(clave, inf["desde"], inf["hasta"], inf=inf, consola=consola + consola_v, validacion=validacion,
                  campana=campana)


@app.get("/campanas")
def campanas():
    clave = request.args.get("cartera") or ""
    lista = lista_campanas(clave) if clave in k.CARTERAS else []
    return Response(json.dumps(lista), mimetype="application/json")


@app.post("/exportar")
def exportar():
    clave, desde, hasta, campana = leer_parametros(request.form)
    inf = ULTIMO["inf"]
    if not (inf is not None and ULTIMO["clave"] == clave and ULTIMO["campana"] == campana
            and inf["desde"] == desde and inf["hasta"] == hasta):
        inf, _, error = calcular(clave, desde, hasta, campana)   # lo pedido no es lo que se ve: se consulta de nuevo
        if error:
            return Response(json.dumps({"ok": False, "mensaje": error}), mimetype="application/json")
    salida = k.ruta_script(k.SALIDA)
    resultado, _, error = ejecutar(k.exportar_informe, inf, salida)
    if error:
        return Response(json.dumps({"ok": False, "mensaje": error}), mimetype="application/json")
    archivos, todo_ok = resultado
    nombres = ", ".join(f"{a}.html / .xlsx" for a in archivos)
    mensaje = f"Exportado en {salida.resolve()}: {nombres}."
    if not todo_ok:
        mensaje += " Ojo: alguna comprobación falló (ver la ventana del programa)."
    return Response(json.dumps({"ok": True, "mensaje": mensaje}), mimetype="application/json")


@app.post("/latido")
def latido():
    if (request.form.get("inst") or "") != INSTANCIA:   # pestaña de una vez anterior del programa: no cuenta
        return Response(status=410)
    pestana = (request.form.get("id") or "")[:40]
    if pestana:
        with CANDADO:
            nueva = pestana not in VIDA.pestanas
            VIDA.latido(pestana, time.monotonic())
            total = len(VIDA.pestanas)
        if nueva:
            print(f"Pestaña abierta ({total} en total)", flush=True)
    return Response(status=204)


@app.post("/adios")
def adios():
    if (request.form.get("inst") or "") != INSTANCIA:
        return Response(status=410)
    pestana = (request.form.get("id") or "")[:40]
    with CANDADO:
        habia = pestana in VIDA.pestanas
        VIDA.adios(pestana)
        total = len(VIDA.pestanas)
    if habia:
        print(f"Pestaña cerrada (quedan {total})", flush=True)
    return Response(status=204)


@app.get("/estado")
def estado():
    """Para revisar: pestañas que el programa cree abiertas y hace cuánto latió cada una."""
    with CANDADO:
        ahora = time.monotonic()
        datos = {"instancia": INSTANCIA, "pestanas_abiertas": len(VIDA.pestanas),
                 "segundos_desde_cada_latido": sorted(round(ahora - t, 1) for t in VIDA.pestanas.values()),
                 "pedidos_en_curso": VIDA.en_curso - 1,   # sin contar este
                 "segundos_desde_el_ultimo_pedido": round(ahora - VIDA.ultima, 1),
                 "se_apaga_tras_s_sin_pestanas": Vida.GRACIA, "pestana_vencida_tras_s": Vida.VENCE}
    return Response(json.dumps(datos, ensure_ascii=False, indent=1), mimetype="application/json")


def ya_abierta() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PUERTO)) == 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Página local del informe de KPIs de gestiones diarias.")
    ap.add_argument("--sin-navegador", action="store_true",
                    help="no abrir el navegador (lo abre Abrir_Informe_KPIs.pyw cuando la página ya responde)")
    args = ap.parse_args(argv)
    if ya_abierta():   # ya estaba corriendo (p. ej. doble clic dos veces): solo se abre otra pestaña
        print(f"La página ya está abierta en {URL}", flush=True)
        if not args.sin_navegador:
            webbrowser.open(URL)
        return 0
    srv = make_server(HOST, PUERTO, app, threaded=False, request_handler=SinRuidoDeLatidos)
    print(f"Informe de KPIs de gestiones diarias: {URL}  (se apaga sola al cerrar la pestaña del navegador)", flush=True)
    threading.Thread(target=vigilar, args=(srv,), daemon=True).start()
    if not args.sin_navegador:
        threading.Timer(1.0, webbrowser.open, args=(URL,)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:   # Ctrl+C en la ventana del .bat
        pass
    finally:
        srv.server_close()
    print("Página apagada.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
