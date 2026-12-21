"""Página local «Evolución de pagos por cuadrante» (Equipo, 2-nov-2026, pedido de Analista).

Se elige la cartera (Cartera_A, Cartera_C o CARTERA_B Castigo) y la campaña (el mes sale de la campaña); «Actualizar» consulta los pagos en la BD en ese momento
y muestra:
  - pestaña «Evolución de pagos por cuadrante»: el mismo tablero de OneDrive (trayectoria de cada cliente que pagó, tasa
    por cuadrante, cambios y tabla con DNI);
  - pestaña «Desempeño del Modelo» (Cartera_A, Cartera_C y CARTERA_B Castigo): informe técnico con dictamen y criterios, AUC,
    matriz de confusión, ganancia, pago por decil, pago por rango de capital e importancia de variables.
Solo lee (SELECT). Corre en esta PC: 127.0.0.1:5004 (5002 composición, 5003 informe de gestiones). Se abre sin ventana
con Abrir_Evolucion.vbs o con la ventana a la vista con Lanzar_Evolucion.bat, y se apaga sola al cerrar la pestaña
(misma lógica que el informe de gestiones). Muestra DNI: no se comparte la carpeta.
"""
import argparse
import html
import json
import re
import secrets
import socket
import sys
import threading
import time
import traceback
import webbrowser
from datetime import date
from pathlib import Path

from flask import Flask, Response, request
from werkzeug.serving import WSGIRequestHandler, make_server

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evolucion_datos as ed  # noqa: E402
import desempeno_modelo as dmod  # noqa: E402

HOST, PUERTO = "127.0.0.1", 5004
URL = f"http://{HOST}:{PUERTO}/"
LATIDO_S = 10
INSTANCIA = secrets.token_hex(8)
app = Flask(__name__)
ULTIMO = {}   # lo último que se mostró, para «Exportar» (la página es de un solo usuario)
SALIDA = Path(__file__).resolve().parent / "salida"


# --------------------------------------------------------------------------- #
# Apagado al cerrar la pestaña (igual que el informe de gestiones, ANALISIS-031)
# --------------------------------------------------------------------------- #
class Vida:
    GRACIA = 15
    VENCE = 300
    ESPERA_INICIAL = 120
    SALTO = 30

    def __init__(self, ahora: float):
        self.pestanas = {}
        self.en_curso = 0
        self.ultima = self.revision = ahora
        self.vista = False

    def latido(self, pestana, ahora):
        self.pestanas[pestana] = ahora
        self.vista = True

    def adios(self, pestana):
        self.pestanas.pop(pestana, None)

    def apagar(self, ahora) -> bool:
        if ahora - self.revision > self.SALTO:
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


def vigilar(srv, cada=2.0):
    while True:
        time.sleep(cada)
        with CANDADO:
            apagar = VIDA.apagar(time.monotonic())
        if apagar:
            print("No quedan pestañas abiertas: se apaga la página.", flush=True)
            srv.shutdown()
            return


class SinRuidoDeLatidos(WSGIRequestHandler):
    timeout = 10

    def log_request(self, code="-", size="-"):
        if not self.path.startswith(("/latido", "/adios", "/estado")):
            super().log_request(code, size)


# --------------------------------------------------------------------------- #
# Página
# --------------------------------------------------------------------------- #
ESTILO = """
:root{color-scheme:light;
 --page:#f4f6fa;--surface:#ffffff;--ink:#14213d;--ink2:#4a5672;--muted:#8a94a9;--ring:#e2e7ef;--field:#f7f9fc;
 --acc:#2563eb;--acc2:#1d4ed8;--acc-soft:rgba(37,99,235,.10);--ok:#15803d;--ok-soft:#e7f6ec;--bad:#b42318;--bad-soft:#fdecea;
 --shadow:0 1px 2px rgba(20,33,61,.06),0 6px 20px rgba(20,33,61,.07)}
:root[data-theme="dark"]{color-scheme:dark;
 --page:#0e1320;--surface:#161d2e;--ink:#e8edf7;--ink2:#a9b4cc;--muted:#6f7a93;--ring:#253049;--field:#111827;
 --acc:#5b8ff0;--acc2:#3b74e6;--acc-soft:rgba(91,143,240,.16);--ok:#4ade80;--ok-soft:rgba(74,222,128,.12);--bad:#f87171;--bad-soft:rgba(248,113,113,.12);
 --shadow:0 1px 2px rgba(0,0,0,.35)}
*{box-sizing:border-box}
html,body{margin:0;min-height:100%}
body{background:var(--page);color:var(--ink);font:14px/1.5 "Segoe UI",system-ui,-apple-system,sans-serif;display:flex;flex-direction:column;min-height:100vh}
.carga{position:fixed;top:0;left:0;height:3px;width:0;background:linear-gradient(90deg,var(--acc),#22c55e);z-index:20;transition:width 8s cubic-bezier(.1,.7,.2,1)}
.carga.on{width:85%}
header.top{background:var(--surface);border-bottom:1px solid var(--ring)}
.top .in{max-width:1220px;margin:0 auto;padding:14px 20px;display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}
.marca{display:flex;align-items:center;gap:12px}
.marca .t1{font-size:18px;font-weight:700;letter-spacing:-.01em;line-height:1.2}
.marca .t2{font-size:12.5px;color:var(--ink2)}
.tema{display:inline-flex;background:var(--field);border:1px solid var(--ring);border-radius:999px;padding:3px}
.tema button{font:inherit;font-size:12.5px;border:0;background:transparent;color:var(--ink2);padding:6px 14px;border-radius:999px;cursor:pointer;display:flex;align-items:center;gap:6px}
.tema button[aria-checked="true"]{background:var(--surface);color:var(--ink);box-shadow:0 1px 3px rgba(20,33,61,.15);font-weight:600}
:root[data-theme="dark"] .tema button[aria-checked="true"]{background:#253049}
main{flex:1;width:100%;max-width:1220px;margin:0 auto;padding:18px 20px 30px}
.barra{display:flex;gap:14px;align-items:flex-end;flex-wrap:wrap;padding:14px 16px;background:var(--surface);border:1px solid var(--ring);
       border-radius:16px;box-shadow:var(--shadow)}
.barra label{font-size:11.5px;color:var(--ink2);display:flex;flex-direction:column;gap:5px;text-transform:uppercase;letter-spacing:.05em;font-weight:600}
.barra select,.barra input{font:inherit;font-size:13.5px;text-transform:none;letter-spacing:0;font-weight:400;color:var(--ink);background:var(--field);
       border:1px solid var(--ring);border-radius:10px;padding:8px 10px;min-height:38px}
.barra select:focus,.barra input:focus{outline:2px solid var(--acc-soft);border-color:var(--acc)}
.barra select#campana{min-width:300px;max-width:100%}
.acciones{display:flex;gap:8px;margin-left:auto;flex-wrap:wrap}
.btn{font:inherit;font-size:13.5px;font-weight:600;display:inline-flex;align-items:center;gap:8px;padding:0 16px;height:38px;border-radius:10px;cursor:pointer;
     border:1px solid var(--ring);background:var(--surface);color:var(--ink)}
.btn:hover{border-color:var(--acc);color:var(--acc)}
.btn.pri{background:var(--acc);border-color:var(--acc);color:#fff}
.btn.pri:hover{background:var(--acc2);color:#fff}
.btn:disabled{opacity:.6;cursor:wait}
.btn svg{width:16px;height:16px;flex:none}
.tabs{display:inline-flex;gap:4px;margin:18px 0 0;padding:4px;background:var(--surface);border:1px solid var(--ring);border-radius:12px;box-shadow:var(--shadow)}
.tabs a{padding:8px 18px;font-size:13.5px;font-weight:600;text-decoration:none;color:var(--ink2);border-radius:9px;display:flex;align-items:center;gap:8px}
.tabs a:hover{color:var(--ink)}
.tabs a.on{background:var(--acc);color:#fff}
.tabs a svg{width:16px;height:16px}
.msg{margin:12px 0 0;padding:10px 14px;border-radius:12px;font-size:13px}
.error{background:var(--bad-soft);color:var(--bad);border:1px solid transparent}
.ok{background:var(--ok-soft);color:var(--ok)}
.info{display:flex;flex-wrap:wrap;gap:6px 8px;align-items:center;font-size:12.5px;color:var(--ink2);margin:14px 0 0}
.info b{color:var(--ink)}
details{font-size:12px;color:var(--ink2);margin:8px 0}
pre{white-space:pre-wrap;font-size:11px;background:var(--surface);padding:10px;border:1px solid var(--ring);border-radius:10px}
.marco{margin-top:14px;border-radius:16px;overflow:hidden}
iframe{width:100%;border:0;display:block;min-height:420px;background:var(--page)}
.vacio{margin-top:16px;background:var(--surface);border:1px dashed var(--ring);border-radius:16px;padding:56px 20px;text-align:center;color:var(--ink2)}
.vacio .ic{width:56px;height:56px;margin:0 auto 12px;border-radius:16px;display:grid;place-items:center;background:var(--acc-soft);color:var(--acc)}
.vacio .ic svg{width:28px;height:28px}
.vacio h3{margin:0 0 4px;color:var(--ink);font-size:16px}
.vacio p{margin:0;font-size:13.5px}
/* pie como el de dashboard_masivo (Analista), con los colores de esta página */
footer.pie{text-align:center;padding:12px 0 10px;font-family:'Inter',"Segoe UI",sans-serif;font-size:10px;color:var(--acc);
           text-shadow:0 0 8px var(--acc-soft),0 0 18px var(--acc-soft);letter-spacing:.06em;font-weight:500}
:root[data-theme="dark"] footer.pie{text-shadow:0 0 8px var(--acc),0 0 20px var(--acc-soft)}
@media (max-width:760px){.acciones{margin-left:0}.barra select#campana{min-width:0;width:100%}.barra label{flex:1 1 100%}}
"""

ICONOS = {
    "actualizar": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 4v5h-5"/></svg>',
    "imprimir": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9V3h12v6"/><rect x="3" y="9" width="18" height="8" rx="2"/><path d="M6 14h12v7H6z"/></svg>',
    "exportar": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 21h16"/></svg>',
    "evolucion": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 20h18"/><path d="M5 16V9"/><path d="M10 16V5"/><path d="M15 16v-4"/><path d="M20 16V8"/></svg>',
    "desempeno": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m3 17 6-6 4 4 8-8"/><path d="M15 7h6v6"/></svg>',
    "sol": '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    "luna": '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>',
}

SCRIPT = """
var TEMA_INICIAL='__TEMA__';
function ponerTemaEn(doc,t){try{if(doc&&doc.documentElement){doc.documentElement.setAttribute('data-theme',t);}}catch(e){}}
function marcos(){return Array.prototype.slice.call(document.querySelectorAll('iframe[data-vista]'));}
function aplicarTema(t){ponerTemaEn(document,t);document.getElementById('tema_in').value=t;
  document.querySelectorAll('.tema button').forEach(function(b){b.setAttribute('aria-checked',b.dataset.tema===t?'true':'false');});
  marcos().forEach(function(f){ponerTemaEn(f.contentDocument,t);});}
// claro siempre al abrir; el oscuro dura mientras se navega en la página (va en el formulario)
function elegirTema(t){aplicarTema(t);}
aplicarTema(TEMA_INICIAL==='dark'?'dark':'light');
document.querySelectorAll('.tema button').forEach(function(b){b.addEventListener('click',function(){elegirTema(b.dataset.tema);});});
function ajustar(f){try{var d=f.contentDocument;if(d){f.style.height=(d.documentElement.scrollHeight+4)+'px';}}catch(e){}}
marcos().forEach(function(f){
  f.addEventListener('load',function(){ponerTemaEn(f.contentDocument,document.documentElement.getAttribute('data-theme')||'light');ajustar(f);
    try{new ResizeObserver(function(){ajustar(f);}).observe(f.contentDocument.body);}catch(e){setInterval(function(){ajustar(f);},700);}});
});
var form=document.getElementById('form');
function cargando(){document.getElementById('carga').classList.add('on');var b=document.getElementById('actualizar');b.disabled=true;
  b.lastChild.textContent=' Consultando…';}
form.addEventListener('submit',cargando);
var selC=document.getElementById('cartera'), selK=document.getElementById('campana'), mes=document.getElementById('mes');
function filtrar(){var c=selC.value, primero=null, ok=false;
  Array.prototype.forEach.call(selK.options,function(o){var v=o.dataset.cartera===c;o.hidden=!v;o.disabled=!v;
    if(v&&!primero){primero=o;} if(v&&o.selected){ok=true;}});
  if(!ok&&primero){primero.selected=true;mesDeCampana();}}
function mesDeCampana(){var o=selK.options[selK.selectedIndex];if(o&&o.dataset.mes){mes.value=o.dataset.mes;}}
if(selC&&selK){selC.addEventListener('change',filtrar);selK.addEventListener('change',mesDeCampana);filtrar();}
document.querySelectorAll('.tabs a').forEach(function(a){a.addEventListener('click',function(e){e.preventDefault();
  document.getElementById('vista').value=a.dataset.v;cargando();form.requestSubmit?form.requestSubmit():form.submit();});});
function aviso(ok,texto){var m=document.getElementById('mensaje');m.className='msg '+(ok?'ok':'error');m.textContent=texto;}
document.getElementById('imprimir').addEventListener('click',function(){var f=marcos()[0];
  if(!f||!f.contentWindow){aviso(false,'Primero pulsa Actualizar: no hay nada que imprimir.');return;}
  var t=document.documentElement.getAttribute('data-theme')||'light', w=f.contentWindow;
  ponerTemaEn(f.contentDocument,'light');   // en papel, siempre claro
  var volver=function(){ponerTemaEn(f.contentDocument,document.documentElement.getAttribute('data-theme')||t);};
  try{w.addEventListener('afterprint',volver,{once:true});}catch(e){}
  setTimeout(function(){try{w.focus();w.print();}catch(e){window.print();}setTimeout(volver,1500);},60);});
document.getElementById('exportar').addEventListener('click',function(){var b=this;b.disabled=true;
  fetch('/exportar',{method:'POST'}).then(function(r){return r.json();}).then(function(j){aviso(j.ok,j.mensaje);})
  .catch(function(e){aviso(false,'No se pudo exportar: '+e);}).finally(function(){b.disabled=false;});});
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
function adios(){try{navigator.sendBeacon('/adios',datosPestana());}catch(e){}try{fetch('/adios',{method:'POST',body:datosPestana(),keepalive:true});}catch(e){}}
window.addEventListener('beforeunload',adios);
window.addEventListener('pagehide',adios);
"""

VISTAS = {"evolucion": "Evolución de pagos por cuadrante", "desempeno": "Desempeño del Modelo"}


def lista_campanas(conf):
    """(DataFrame de campañas, error). Sin BD, la lista queda vacía y se escribe la campaña a mano."""
    try:
        return ed.campanas(list(conf["carteras"])), ""
    except ed.Aviso as e:
        return None, str(e)
    except Exception as e:
        return None, f"No se pudo leer la lista de campañas: {type(e).__name__}: {e}"


def parametros(args, camp_df, conf):
    carteras = list(conf["carteras"])
    clave = args.get("cartera") or ("57" if "57" in carteras else carteras[0])
    if clave not in carteras:
        clave = carteras[0]
    campana = (args.get("campana") or "").strip()
    if not campana and camp_df is not None:
        sub = camp_df[camp_df["Cartera_id"] == clave]
        viejas = sub[sub["fecha_inicio"] <= date.today().isoformat()]
        campana = (viejas.iloc[0] if not viejas.empty else sub.iloc[0])["idCampana"] if not sub.empty else ""
    mes = (args.get("mes") or "").strip()
    if camp_df is not None and campana:   # el mes sale de la campaña (Analista, 2-nov); a mano solo si no hay BD
        fila = camp_df[camp_df["idCampana"] == campana]
        if not fila.empty:
            mes = fila.iloc[0]["fecha_inicio"][:7]
    if not mes:
        mes = date.today().strftime("%Y-%m")
    vista = args.get("vista") if args.get("vista") in VISTAS else "evolucion"
    return clave, campana, mes, vista


def tema_de(args):
    """Claro siempre al abrir; oscuro solo si se eligió con el botón (dura mientras se navega en la página)."""
    return "dark" if args.get("tema") == "dark" else "light"


def con_tema(cuerpo, tema):
    """Pone el tema en el <html> del contenido, para que no parpadee al cargar."""
    m = re.search(r"<html\b[^>]*>", cuerpo, re.I)
    if not m:
        return cuerpo
    etiqueta = re.sub(r'\s+data-theme="[^"]*"', "", m.group(0))
    etiqueta = etiqueta[:-1] + f' data-theme="{tema}">'
    return cuerpo[:m.start()] + etiqueta + cuerpo[m.end():]


def pagina(conf, camp_df, clave, campana, mes, vista, cuerpo="", error="", info="", detalle="", tema="light"):
    esc = html.escape
    op_c = "".join(f'<option value="{esc(c)}"{" selected" if c == clave else ""}>{esc(v["nombre"])}</option>'
                   for c, v in conf["carteras"].items())
    def etiqueta(r):
        nombre = str(r.nombre or "").strip()[:40]
        mes_txt = f"{ed.MESES[int(r.fecha_inicio[5:7])].lower()} {r.fecha_inicio[:4]}"
        partes = [r.idCampana, nombre] + ([] if mes_txt in nombre.lower() else [mes_txt])
        return " · ".join(x for x in partes if x) + (" (activa)" if str(r.activo) == "1" else "")
    con_lista = camp_df is not None and not camp_df.empty
    if con_lista:
        op_k = "".join(
            f'<option value="{esc(r.idCampana)}" data-cartera="{esc(r.Cartera_id)}" data-mes="{esc(r.fecha_inicio[:7])}"'
            f'{" selected" if r.idCampana == campana and r.Cartera_id == clave else ""}>'
            f'{esc(etiqueta(r))}</option>'
            for r in camp_df.itertuples(index=False))
        campo_k = f'<label>Campaña<select name="campana" id="campana">{op_k}</select></label>'
    else:
        campo_k = f'<label>Campaña (número)<input name="campana" id="campana_txt" size="8" value="{esc(campana)}"></label>'
    tabs = "".join(f'<a href="#" data-v="{v}" class="{"on" if v == vista else ""}">{ICONOS[v]}{esc(t)}</a>' for v, t in VISTAS.items())
    if cuerpo:
        contenido = (f'<div class="marco"><iframe data-vista="{vista}" title="{esc(VISTAS[vista])}" '
                     f'srcdoc="{html.escape(con_tema(cuerpo, tema), quote=True)}"></iframe></div>')
    elif not error:
        contenido = (f'<div class="vacio"><div class="ic">{ICONOS[vista]}</div><h3>{esc(VISTAS[vista])}</h3>'
                     '<p>Elige la cartera y la campaña, y pulsa <b>Actualizar</b>.</p></div>')
    else:
        contenido = ""
    partes = [
        f'<!DOCTYPE html><html lang="es" data-theme="{tema}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>Evolución de pagos</title><link rel="preconnect" href="https://fonts.googleapis.com">'
        '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@500&display=swap" rel="stylesheet">'
        f'<style>{ESTILO}</style></head><body>',
        '<div id="carga" class="carga"></div>',
        '<header class="top"><div class="in"><div class="marca"><div>'
        '<div class="t1">Evolución de pagos</div><div class="t2">Pagos por cuadrante y desempeño del modelo</div></div></div>'
        '<div class="tema" role="radiogroup" aria-label="Tema">'
        f'<button type="button" role="radio" data-tema="light" aria-checked="{"true" if tema == "light" else "false"}">{ICONOS["sol"]}Claro</button>'
        f'<button type="button" role="radio" data-tema="dark" aria-checked="{"true" if tema == "dark" else "false"}">{ICONOS["luna"]}Oscuro</button>'
        '</div></div></header><main>',
        '<form id="form" class="barra" method="get" action="/">'
        f'<label>Cartera<select name="cartera" id="cartera">{op_c}</select></label>{campo_k}'
        + (f'<input type="hidden" name="mes" id="mes" value="{esc(mes)}">' if con_lista else
           f'<label>Mes<input type="month" name="mes" id="mes" value="{esc(mes)}"></label>') +
        f'<input type="hidden" name="vista" id="vista" value="{esc(vista)}">'
        f'<input type="hidden" name="tema" id="tema_in" value="{esc(tema)}">'
        '<div class="acciones">'
        f'<button id="actualizar" class="btn pri" type="submit">{ICONOS["actualizar"]}<span> Actualizar</span></button>'
        f'<button id="imprimir" class="btn" type="button" title="Imprime lo que se ve (o guárdalo como PDF)">{ICONOS["imprimir"]}Imprimir</button>'
        f'<button id="exportar" class="btn" type="button" title="Guarda las cifras de lo que se ve en la carpeta salida '
        f'(sin DNI), para pasárselas a Equipo">{ICONOS["exportar"]}Exportar</button>'
        '</div></form>',
        '<div id="mensaje"></div>',
        f'<nav class="tabs">{tabs}</nav>',
        f'<div class="msg error">{esc(error)}</div>' if error else "",
        '<div id="apagada" class="msg error" style="display:none">Esta página ya se cerró. Cierra esta pestaña y vuelve a '
        'abrirla con <b>Abrir_Evolucion</b> o el acceso directo.</div>',
        f'<p class="info">{info}</p>' if info else "",
        f'<details><summary>Detalle</summary><pre>{esc(detalle)}</pre></details>' if detalle else "",
        contenido,
        '</main><footer class="pie">JIIP &copy; 2026</footer>',
    ]
    script = (SCRIPT.replace("__LATIDO_MS__", str(LATIDO_S * 1000)).replace("__INSTANCIA__", INSTANCIA)
              .replace("__TEMA__", tema))
    partes.append(f"<script>{script}</script></body></html>")
    return "\n".join(partes)


@app.get("/")
def inicio():
    try:
        conf = ed.config()
    except ed.Aviso as e:
        return f"<p>{html.escape(str(e))}</p>"
    camp_df, error_bd = lista_campanas(conf)
    clave, campana, mes, vista = parametros(request.args, camp_df, conf)
    tema = tema_de(request.args)
    P = dict(tema=tema)
    if "cartera" not in request.args:   # primera vez: solo el formulario
        return pagina(conf, camp_df, clave, campana, mes, vista, error=error_bd, **P)
    try:
        anio, m = int(mes[:4]), int(mes[5:7])
    except ValueError:
        return pagina(conf, camp_df, clave, campana, mes, vista, error="Mes no válido.", **P)
    if not campana.isdigit():
        return pagina(conf, camp_df, clave, campana, mes, vista, error="Elige o escribe el número de la campaña.", **P)
    t = time.monotonic()
    try:
        if vista == "evolucion":
            cuerpo, res = ed.tablero(clave, campana, anio, m, usar_bd=not error_bd)
            ULTIMO.clear(); ULTIMO.update(vista=vista, cartera=clave, campana=campana, mes=mes, datos=res, html=None)
            info = (f"<b>{html.escape(conf['carteras'][clave]['nombre'])}</b> · campaña {html.escape(campana)} · "
                    f"{ed.MESES[m]} {anio} · {res['fotos']} fotos (del {res['desde']} al {res['hasta']}) · {res['deudores']} "
                    f"clientes que pagaron, S/ {res['monto']:,.2f} · pagos: {html.escape(res['fuente'])} · {time.monotonic() - t:.0f} s")
        else:
            if error_bd:
                return pagina(conf, camp_df, clave, campana, mes, vista, error=error_bd + " El desempeño necesita la BD.", **P)
            R = dmod.calcular(clave, campana, anio, m)
            E = R["elegido"]
            cuerpo = dmod.html_desempeno(R, f"{ed.MESES[E['mes']].lower()} {E['anio']}", tema)
            ULTIMO.clear(); ULTIMO.update(vista=vista, cartera=clave, campana=campana, mes=mes, datos=R, html=cuerpo)
            info = (f"<b>Desempeño del modelo · {html.escape(R['cartera'])}</b> · campaña {html.escape(campana)} · "
                    f"{len(E['serie'])} listas evaluadas · {time.monotonic() - t:.0f} s")
        return pagina(conf, camp_df, clave, campana, mes, vista, cuerpo=cuerpo, info=info, error=error_bd, **P)
    except ed.Aviso as e:
        return pagina(conf, camp_df, clave, campana, mes, vista, error=str(e), **P)
    except Exception as e:
        det = traceback.format_exc()
        print(det, flush=True)
        return pagina(conf, camp_df, clave, campana, mes, vista, error=f"Error inesperado: {type(e).__name__}: {e}", detalle=det, **P)


@app.post("/exportar")
def exportar():
    """«Exportar»: guarda en salida\\ las cifras de lo último que se mostró (JSON sin DNI; en Desempeño, también la página)."""
    if not ULTIMO:
        return Response(json.dumps({"ok": False, "mensaje": "Primero pulsa Actualizar."}), mimetype="application/json")
    SALIDA.mkdir(exist_ok=True)
    marca = time.strftime("%Y%m%d_%H%M%S")
    base = SALIDA / f"{ULTIMO['vista']}_{ULTIMO['cartera']}_{ULTIMO['campana']}_{marca}"
    cuerpo = {k: v for k, v in ULTIMO.items() if k != "html"}
    cuerpo["guardado"] = time.strftime("%Y-%m-%d %H:%M:%S")
    base.with_suffix(".json").write_text(json.dumps(cuerpo, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    nombres = [base.with_suffix(".json").name]
    if ULTIMO.get("html"):
        base.with_suffix(".html").write_text(ULTIMO["html"], encoding="utf-8")
        nombres.append(base.with_suffix(".html").name)
    return Response(json.dumps({"ok": True, "mensaje": "Exportado en " + str(SALIDA) + ": " + ", ".join(nombres)
                                + ". Avísale a Equipo."}, ensure_ascii=False), mimetype="application/json")


@app.post("/latido")
def latido():
    if (request.form.get("inst") or "") != INSTANCIA:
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
    with CANDADO:
        ahora = time.monotonic()
        datos = {"instancia": INSTANCIA, "pestanas_abiertas": len(VIDA.pestanas), "pedidos_en_curso": VIDA.en_curso - 1,
                 "segundos_desde_el_ultimo_pedido": round(ahora - VIDA.ultima, 1)}
    return Response(json.dumps(datos, ensure_ascii=False, indent=1), mimetype="application/json")


def ya_abierta() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PUERTO)) == 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Página local de evolución de pagos por cuadrante.")
    ap.add_argument("--sin-navegador", action="store_true")
    args = ap.parse_args(argv)
    if ya_abierta():
        print(f"La página ya está abierta en {URL}", flush=True)
        if not args.sin_navegador:
            webbrowser.open(URL)
        return 0
    srv = make_server(HOST, PUERTO, app, threaded=False, request_handler=SinRuidoDeLatidos)
    print(f"Evolución de pagos por cuadrante: {URL}  (se apaga sola al cerrar la pestaña del navegador)", flush=True)
    threading.Thread(target=vigilar, args=(srv,), daemon=True).start()
    if not args.sin_navegador:
        threading.Timer(1.0, webbrowser.open, args=(URL,)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    print("Página apagada.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
