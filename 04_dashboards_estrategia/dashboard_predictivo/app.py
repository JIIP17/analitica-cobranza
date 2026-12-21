"""
Dashboard del predictivo (ANALISIS-003 / TAREA-036).

Uso: doble clic en start.bat, o `python app.py` → http://127.0.0.1:5001
Los archivos subidos se procesan en memoria: no se guarda ninguna copia en disco
(tienen DNI, nombres y teléfonos de clientes reales).
"""
from flask import Flask, jsonify, render_template, request

from queries import estado_bd, procesar_dashboard

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB por carga


@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


@app.route("/estado_bd", methods=["GET"])
def ver_estado_bd():
    """Indicador de conexión del tablero: prueba un SELECT 1 contra bd_crm."""
    return jsonify(estado_bd())


@app.route("/upload", methods=["POST"])
def upload():
    archivos = [(f.filename, f.read()) for f in request.files.getlist("files[]") if f and f.filename]
    if not archivos:
        return jsonify({"error": "No llegó ningún archivo."}), 400
    try:
        return jsonify(procesar_dashboard(archivos))
    except ValueError as e:  # formato del archivo: mensaje claro para el usuario
        return jsonify({"error": str(e)}), 400
    except Exception as e:  # noqa: BLE001 — se informa al navegador y queda en la consola
        app.logger.exception("Error al procesar los archivos")
        return jsonify({"error": f"Error al procesar: {e}"}), 500


if __name__ == "__main__":
    # Solo esta PC (127.0.0.1) y sin modo debug: el debug de Flask deja ejecutar código desde el
    # navegador, y 0.0.0.0 publicaba el tablero (con datos de clientes) a toda la red.
    # Puerto 5001 para no pisar dashboard_masivo (5000).
    app.run(host="127.0.0.1", port=5001, debug=False)
