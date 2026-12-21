"""
app.py — servidor local de la página «Composición de cartera y estrategia».

Uso: doble clic en Iniciar_Composicion.bat, o  python app.py  →  http://127.0.0.1:5002
(5000 es dashboard_masivo y 5001 el dashboard del predictivo).

Qué hace:
- Sirve pagina/composicion.html y las bases de cada cartera (datos/<CARTERA>.json).
- Se actualiza solo: al arrancar y cada 5 minutos revisa si el pipeline dejó una carpeta del día nueva (o si
  cambiaron Alarmas.csv / Pagos.csv) y, si es así, vuelve a armar esa cartera con composicion_datos.py
  (lee el archivo del día y consulta la BD). Mientras arma, la página sigue mostrando la base anterior.
- El botón «Actualizar» de la página la vuelve a armar al momento (y vuelve a consultar la BD).
- El indicador «BD» de la página prueba la conexión con un SELECT 1.

El archivo de estrategia que se carga en la página se lee en el navegador: no llega a este servidor.
Este servidor solo hace SELECT en la BD (ver composicion_datos.SQL_OBLIGACIONES).
"""
import json
import os
import threading
import time
import traceback
from datetime import datetime

from flask import Flask, Response, jsonify, request, send_file

import composicion_datos as cd

PUERTO = 5002
REVISAR_CADA = 300          # segundos entre revisiones de carpetas nuevas
BD_CACHE = 60               # segundos que se reutiliza el resultado del indicador de BD

AQUI = os.path.dirname(os.path.abspath(__file__))
PAGINA = os.path.join(AQUI, "pagina", "composicion.html")

app = Flask(__name__)

_lock = threading.Lock()
_estado = {}                # cartera -> {estado: listo|en_cola|armando|error, mensaje, error, inicio, fin}
_cola, _forzar = [], set()
_hay_trabajo = threading.Event()
_bases = {}                 # cartera -> (mtime, bytes del json, meta)
_bd = {"t": 0.0, "r": None}
_error_config = {"msg": None}


def _set(nombre, **kv):
    with _lock:
        _estado.setdefault(nombre, {}).update(kv)


def _config():
    """cartera_config, o None si falta EMPRESA_DATA_ROOT / .env (se muestra el error en la página)."""
    try:
        cc = cd.config()
        _error_config["msg"] = None
        return cc
    except Exception as e:  # noqa: BLE001
        _error_config["msg"] = f"No se pudo leer cartera_config.py: {e}"
        return None


def encolar(nombre, forzar=False):
    with _lock:
        if nombre not in _cola:
            _cola.append(nombre)
        if forzar:
            _forzar.add(nombre)
        st = _estado.setdefault(nombre, {})
        if st.get("estado") != "armando":
            st.update(estado="en_cola", mensaje="En cola para actualizar")
    _hay_trabajo.set()


def _trabajador():
    """Arma las carteras de la cola, de a una (Cartera_C lee millones de filas)."""
    while True:
        _hay_trabajo.wait()
        with _lock:
            if not _cola:
                _hay_trabajo.clear()
                continue
            nombre = _cola.pop(0)
            forzar = nombre in _forzar
            _forzar.discard(nombre)
        try:
            cc = _config()
            if cc is None:
                raise RuntimeError(_error_config["msg"])
            if not forzar and not cd.necesita_actualizar(nombre, cc):
                _set(nombre, estado="listo", mensaje="Sin cambios")
                continue
            _set(nombre, estado="armando", mensaje="Empezando…", inicio=time.time(), error=None)
            def aviso(msg, n=nombre):
                _set(n, mensaje=msg)
                cd._aviso(f"{n}: {msg}")
            meta = cd.construir(nombre, cc, aviso=aviso)
            _set(nombre, estado="listo", mensaje=f"Actualizada en {meta['segundos']} s", fin=time.time(), error=None)
        except Exception as e:  # noqa: BLE001 — queda la base anterior y el error se ve en la página
            traceback.print_exc()
            _set(nombre, estado="error", mensaje=str(e)[:300], error=str(e)[:300], fin=time.time())


def _vigilante():
    """Al arrancar y cada REVISAR_CADA segundos: encola las carteras con datos nuevos."""
    while True:
        try:
            cc = _config()
            if cc is not None:
                for nombre in cd.carteras(cc):
                    if cd.necesita_actualizar(nombre, cc):
                        encolar(nombre)
                    else:
                        with _lock:
                            _estado.setdefault(nombre, {"estado": "listo", "mensaje": ""})
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        time.sleep(REVISAR_CADA)


def _base(nombre):
    """(bytes, meta) de datos/<CARTERA>.json, leído de disco solo cuando cambia."""
    ruta = cd.ruta_datos(nombre)
    if not os.path.isfile(ruta):
        return None, None
    mt = os.path.getmtime(ruta)
    with _lock:
        c = _bases.get(nombre)
    if c and c[0] == mt:
        return c[1], c[2]
    for _ in range(5):
        try:
            with open(ruta, "rb") as fh:
                raw = fh.read()
            meta = json.loads(raw.decode("utf-8")).get("meta", {})
            break
        except (OSError, ValueError):
            time.sleep(0.3)
    else:
        return None, None
    with _lock:
        _bases[nombre] = (mt, raw, meta)
    return raw, meta


def _estado_bd(forzar=False):
    if forzar or time.time() - _bd["t"] > BD_CACHE or _bd["r"] is None:
        r = cd.estado_bd()
        r["hora"] = datetime.now().strftime("%H:%M:%S")
        _bd.update(t=time.time(), r=r)
    return _bd["r"]


@app.route("/")
def index():
    r = send_file(PAGINA)
    r.headers["Cache-Control"] = "no-store"
    return r


@app.route("/api/estado")
def api_estado():
    cc = _config()
    nombres = []
    if cc is not None:
        try:
            nombres = cd.carteras(cc)
        except Exception as e:  # noqa: BLE001
            _error_config["msg"] = f"No se pudieron listar las carteras: {e}"
    # también las que ya tienen base aunque hoy no salgan (p. ej. sin carpeta reciente)
    if os.path.isdir(cd.DATOS):
        for f in sorted(os.listdir(cd.DATOS)):
            if f.endswith(".json") and f[:-5] not in nombres and cc is not None and f[:-5] in cc.CARTERAS:
                nombres.append(f[:-5])
    carteras = []
    for nombre in nombres:
        _, meta = _base(nombre)
        with _lock:
            st = dict(_estado.get(nombre, {}))
        item = {"clave": nombre, "estado": st.get("estado", "listo" if meta else "sin_datos"),
                "mensaje": st.get("mensaje", ""), "error": st.get("error")}
        if meta:
            item.update({k: meta.get(k) for k in ("etiqueta", "cartera", "campana", "mes", "carpeta", "corte", "hora",
                                                   "n", "nOb", "construido", "montos", "nota", "segundos")})
            item["version"] = meta.get("construido")
        else:
            item["etiqueta"] = cd.ETIQUETAS.get(nombre, nombre.title())
        carteras.append(item)
    return jsonify({"carteras": carteras, "bd": _estado_bd(request.args.get("bd") == "1"),
                    "error": _error_config["msg"], "revisarCada": REVISAR_CADA,
                    "hora": datetime.now().strftime("%H:%M:%S")})


@app.route("/api/base/<nombre>")
def api_base(nombre):
    raw, meta = _base(nombre.upper())
    if raw is None:
        return jsonify({"error": f"Todavía no hay base de {nombre}."}), 404
    r = Response(raw, mimetype="application/json")
    r.headers["Cache-Control"] = "no-store"
    return r


@app.route("/api/actualizar", methods=["POST"])
def api_actualizar():
    datos = request.get_json(silent=True) or {}
    cc = _config()
    if cc is None:
        return jsonify({"error": _error_config["msg"]}), 500
    pedidas = [datos["cartera"].upper()] if datos.get("cartera") else cd.carteras(cc)
    for nombre in pedidas:
        if nombre in cc.CARTERAS:
            encolar(nombre, forzar=True)
    _estado_bd(forzar=True)
    return jsonify({"ok": True, "carteras": pedidas}), 202


def main():
    threading.Thread(target=_trabajador, daemon=True, name="armado").start()
    threading.Thread(target=_vigilante, daemon=True, name="vigilante").start()
    print(f"Composición de cartera y estrategia: http://127.0.0.1:{PUERTO}  (Ctrl+C para cerrar)", flush=True)
    # Solo esta PC (127.0.0.1) y sin modo debug, igual que el dashboard del predictivo.
    app.run(host="127.0.0.1", port=PUERTO, debug=False, threaded=True)


if __name__ == "__main__":
    main()
