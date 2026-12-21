# =============================================================================
# sms_crm_sistema.py — sube el CSV de «SMS corto» a Crm_Sistema y deja la vista previa lista (TAREA-092, Analista 2026-11-24)
# -----------------------------------------------------------------------------
# Analista: «quiero q sea automatico» · «si normal quiero ver el proceso» (navegador visible y confirmación antes de enviar).
# Hace, en un navegador VISIBLE (Playwright, perfil propio en %LOCALAPPDATA%\EMPRESA\crm_sistema_perfil):
#   1. Abre Digital > Enviar SMS. Si pide iniciar sesión, ESPERA a que Analista entre en esa ventana (el script no
#      guarda ni escribe usuario ni clave; la sesión queda en el perfil para los días siguientes).
#   2. Elige la cartera (Cartera_A, 57) y la campaña del mes («Noviembre 2026»).
#   3. Sube el CSV del día (el que dejó sms_diario.py) directo al recuadro: sin la ventana de Windows.
#   4. Espera la vista previa y la compara con el CSV: total igual, sin advertencias ni errores, <= 5,000 (límite
#      de la página por envío).
#   5. Sin --enviar: se detiene ahí. NO ENVÍA NADA.
#      Con --enviar: recorre las ventanas de Crm_Sistema comprobando cada una («Vista previa · SMS»: N registros y
#      «Sin errores»; «Configurar envío»: PROVEEDOR_SMS1 y Texto normal; «Confirmar envío masivo»: N SMS) y se DETIENE ahí.
#      Solo si Analista escribe ENVIAR en la consola da los dos últimos clics («Sí, enviar N SMS» y «Sí, confirmar») y
#      espera el «¡Envío completado!» de Crm_Sistema. Cualquier otra respuesta vuelve atrás sin enviar.
# Registro sin datos de clientes: sms_crm_sistema_log.txt en la carpeta del día.
#
# Uso (desde C:\EMPRESA_DATA):
#   python sms_crm_sistema.py                    (CSV de hoy de Cartera_A, hasta la vista previa)
#   python sms_crm_sistema.py --enviar           (lo mismo y, con tu ENVIAR, abre la confirmación de Crm_Sistema)
#   python sms_crm_sistema.py --csv "C:\...\20261124_SMSC_CRA.csv" --campana "Noviembre 2026"
# Códigos: 0 vista previa OK (o envío abierto) · 1 error · 2 la vista previa no cuadra · 3 cancelado por Analista
# =============================================================================
import argparse
import csv
import glob
import os
import sys
import time
from datetime import datetime

URL_SMS = "https://empresa.crm_sistema.io/index.php?c=smsApi.SmsApi&a=Index"
RAIZ_CARTERA_A = r"C:\EMPRESA_EQUIPO\CARTERA_A\ESTRATEGIA_DIARIA"
PERFIL = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "EMPRESA", "crm_sistema_perfil")
LIMITE_PAGINA = 5000          # sms.api.js: LIMITE_MAX = 5000 registros por envío
ESPERA_LOGIN_S = 300
MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Setiembre", "Octubre",
         "Noviembre", "Diciembre"]

# [Equipo 2026-11-30] La consola de Windows (cp1252) no acepta emojis: se cambia por UTF-8 para que el log no tumbe el
# envío (el 30-11 el primer intento del #654 se cayó en la vista previa por un «✅»). No cambia nada de los SMS.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def pausa(texto):
    """Espera un Enter (si no hay consola, sigue)."""
    try:
        return input(texto)
    except EOFError:
        return ""


def modal_pide(page, titulo, timeout=30000):
    """Espera la ventana de Crm_Sistema (#smsapi-modal) abierta con ese título."""
    page.wait_for_function(
        "t => { const m = document.getElementById('smsapi-modal'); const h = document.getElementById('smsapi-mtitle');"
        " return m && (m.classList.contains('in') || m.classList.contains('show') || getComputedStyle(m).display === 'block') && h && h.innerText.includes(t); }", arg=titulo, timeout=timeout)
    page.wait_for_timeout(500)                     # la animación del modal de Bootstrap


def boton(page, texto):
    """Botón del pie de la ventana de Crm_Sistema por su texto (habilitado)."""
    b = page.locator("#smsapi-mfooter button", has_text=texto).first
    if b.is_disabled():
        raise RuntimeError(f"El botón «{texto}» de Crm_Sistema está deshabilitado: no se envía nada.")
    return b


def numero_antes(texto, rotulo):
    """El número que va justo antes de un rótulo («1,234 registros cargados»)."""
    import re
    m = re.search(r"([\d.,]+)\s*" + re.escape(rotulo), texto)
    return int(re.sub(r"\D", "", m.group(1))) if m else None


def numero_despues(texto, rotulo):
    """El número que va justo después de un rótulo («Registros a enviar 1,234»)."""
    import re
    m = re.search(re.escape(rotulo) + r"\s*([\d.,]+)", texto)
    return int(re.sub(r"\D", "", m.group(1))) if m else None


def anotar(ruta, n, cartera, campana, resultado):
    """Una línea en sms_crm_sistema_log.txt, sin datos de clientes: en la carpeta del día (C:\\EMPRESA_EQUIPO) o, para
    archivos de prueba de otra carpeta, en %LOCALAPPDATA%\\EMPRESA."""
    carpeta = (os.path.dirname(ruta) if os.path.abspath(ruta).upper().startswith("C:\\EMPRESA_EQUIPO")
               else os.path.dirname(PERFIL))
    try:
        with open(os.path.join(carpeta, "sms_crm_sistema_log.txt"), "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} · {os.path.basename(ruta)} · {n} filas · cartera {cartera} · "
                     f"{campana} · {resultado}\n")
    except OSError:
        pass


def csv_de_hoy():
    hoy = datetime.now()
    patron = os.path.join(RAIZ_CARTERA_A, f"{hoy:%Y-%m}", f"Estrategia {hoy:%d-%m} (57-*)", f"{hoy:%Y%m%d}_SMSC_CRA.csv")
    hits = sorted(glob.glob(patron))
    return hits[-1] if hits else None


def leer_csv(ruta):
    """(filas, columnas, valores distintos de Cartera_id y Campana_id si vienen en el archivo)."""
    if ruta.lower().endswith((".xlsx", ".xls")):        # la página acepta .xlsx, .xls y .csv
        import pandas as pd
        filas = pd.read_excel(ruta, dtype=str).fillna("").to_dict("records")
    else:
        with open(ruta, encoding="utf-8-sig", newline="") as f:
            filas = list(csv.DictReader(f))
    cols = list(filas[0].keys()) if filas else []
    ids = {c: sorted({str(r.get(c, "")).strip() for r in filas}) for c in ("Cartera_id", "Campana_id") if c in cols}
    return len(filas), cols, ids


def main():
    ap = argparse.ArgumentParser(description="Sube el CSV de SMS corto a Crm_Sistema (sin enviar, salvo --enviar)")
    ap.add_argument("--csv", default=None)
    ap.add_argument("--cartera", default="57", help="valor de la cartera en Crm_Sistema (57 = Cartera_A)")
    ap.add_argument("--campana", default=None, help='por defecto el mes actual, p. ej. "Noviembre 2026"')
    ap.add_argument("--enviar", action="store_true", help="recorre las ventanas de envío y pide ENVIAR antes de mandar")
    ap.add_argument("--confirmar", default=None,
                    help="ENVIAR = la confirmación de Analista va en la orden (sin preguntar en la consola); solo con --enviar")
    a = ap.parse_args()

    ruta = a.csv or csv_de_hoy()
    if not ruta or not os.path.isfile(ruta):
        log("❌ No encuentro el CSV de hoy (…_SMSC_CRA.csv). Corre primero: python sms_diario.py")
        return 1
    n_csv, columnas, ids_csv = leer_csv(ruta)
    hoy = datetime.now()
    campana = a.campana or f"{MESES[hoy.month - 1]} {hoy.year}"
    log(f"CSV: {ruta}")
    log(f"   {n_csv:,} filas · columnas {columnas}")
    if not {"documento", "telefono", "speech"} <= {c.lower() for c in columnas}:
        log("❌ Al archivo le faltan las columnas Documento, Telefono o Speech (la plantilla de Crm_Sistema).")
        return 1
    if not 0 < n_csv <= LIMITE_PAGINA:
        log(f"❌ {n_csv:,} filas: la página de Crm_Sistema acepta de 1 a {LIMITE_PAGINA:,} por envío.")
        return 2

    from playwright.sync_api import sync_playwright
    os.makedirs(PERFIL, exist_ok=True)
    resultado, codigo, anotado = "error", 1, False
    with sync_playwright() as p:
        try:
            ctx = p.chromium.launch_persistent_context(PERFIL, channel="chrome", headless=False, slow_mo=250,
                                                       viewport={"width": 1280, "height": 860})
        except Exception:
            ctx = p.chromium.launch_persistent_context(PERFIL, headless=False, slow_mo=250,
                                                       viewport={"width": 1280, "height": 860})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            # 1. Página de SMS (y sesión)
            log("1/5 Abriendo Crm_Sistema · Digital > Enviar SMS…")
            page.goto(URL_SMS, wait_until="domcontentloaded")
            if "login" in page.url.lower():
                log(f"   Crm_Sistema pide iniciar sesión: entra TÚ en la ventana que se abrió (espero hasta "
                    f"{ESPERA_LOGIN_S // 60} min). No guardo ni escribo tu clave.")
                fin = time.time() + ESPERA_LOGIN_S
                while "login" in page.url.lower() and time.time() < fin:
                    page.wait_for_timeout(1000)
                if "login" in page.url.lower():
                    log("❌ No se inició sesión a tiempo.")
                    return 1
                page.goto(URL_SMS, wait_until="domcontentloaded")
            page.wait_for_selector("#sel-cartera", timeout=30000)

            # 2. Cartera y campaña
            log("2/5 Eligiendo cartera y campaña…")
            page.select_option("#sel-cartera", a.cartera)
            log(f"   cartera: {page.eval_on_selector('#sel-cartera', 'e => e.selectedOptions[0].text')}")
            page.wait_for_function("document.querySelectorAll('#sel-campana option[value]:not([value=\"\"])').length > 0",
                                   timeout=30000)
            opciones = page.eval_on_selector_all("#sel-campana option", "os => os.map(o => [o.value, o.text.trim()])")
            elegida = [v for v, t in opciones if v and t.lower() == campana.lower()]
            if not elegida:
                log(f"❌ No está la campaña «{campana}». Hay: {[t for v, t in opciones if v]}")
                return 1
            page.select_option("#sel-campana", elegida[0])
            log(f"   campaña: {campana} (id {elegida[0]})")
            # Si el CSV trae Cartera_id / Campana_id, tienen que ser los mismos que se eligieron en la página
            esperado = {"Cartera_id": [str(a.cartera)], "Campana_id": [str(elegida[0])]}
            distinto = {c: v for c, v in ids_csv.items() if v != esperado[c]}
            if distinto:
                log(f"❌ El CSV es de otra cartera o campaña: {distinto} (en la página: cartera {a.cartera}, "
                    f"campaña {elegida[0]}). No se sube.")
                return 2

            # 3. Archivo
            log("3/5 Subiendo el CSV al recuadro…")
            page.set_input_files("#fileInput", ruta)

            # 4. Vista previa
            log("4/5 Esperando la vista previa de Crm_Sistema…")
            page.wait_for_function(
                "getComputedStyle(document.getElementById('estado-cargado')).display !== 'none'"
                " || (document.getElementById('sms-alerta')?.innerText || '').trim().length > 0"
                " || !!document.getElementById('smsapi-toast')", timeout=90000)
            page.wait_for_timeout(800)
            info = page.evaluate("""() => {
                const t = id => (document.getElementById(id)?.innerText || '').trim();
                const cargado = getComputedStyle(document.getElementById('estado-cargado')).display !== 'none';
                const adv = [...document.querySelectorAll('#estado-cargado *')]
                              .find(e => /Advertencias en algunos registros/i.test(e.childNodes[0]?.textContent || ''));
                const lista = adv ? adv.parentElement.querySelectorAll('li').length : 0;
                const visible = adv ? getComputedStyle(adv.parentElement).display !== 'none'
                                      && adv.parentElement.offsetParent !== null : false;
                return {cargado, total: t('total-registros'), alerta: t('sms-alerta'),
                        toast: t('smsapi-toast'), advertencias: visible ? lista : 0};
            }""")
            total = int("".join(ch for ch in info["total"] if ch.isdigit()) or 0)
            log(f"   vista previa: {info['total'] or '—'} · advertencias {info['advertencias']}"
                + (f" · alerta: {info['alerta'][:200]}" if info["alerta"] else "")
                + (f" · aviso: {info['toast'][:200]}" if info["toast"] else ""))
            ok = info["cargado"] and total == n_csv and not info["advertencias"] and not info["alerta"]
            if not ok:
                log(f"⚠️  La vista previa NO cuadra con el CSV ({total:,} en Crm_Sistema contra {n_csv:,} en el CSV, "
                    f"advertencias {info['advertencias']}). No se envía nada; revisa la ventana.")
                resultado, codigo = "no cuadra", 2
            else:
                nom_cartera = page.eval_on_selector("#sel-cartera", "e => e.selectedOptions[0].text")
                log(f"✅ Vista previa OK: {total:,} SMS · {nom_cartera} · {campana} · sin advertencias.")
                resultado, codigo = "vista previa OK", 0

            # 5. Envío (solo con --enviar, todo OK y el ENVIAR de Analista). Las ventanas de Crm_Sistema (sms.api.js), en orden:
            #    «Vista previa · SMS» (Continuar) -> «Configurar envío» (PROVEEDOR_SMS1, Texto normal; Continuar)
            #    -> «Confirmar envío masivo» (Sí, enviar N SMS) -> «¿Confirmas el envío?» (Sí, confirmar) -> resultado.
            #    El script recorre y COMPRUEBA las 3 primeras; se detiene en «Confirmar envío masivo» y solo con el
            #    ENVIAR de Analista da los dos últimos clics. Nada se envía antes de «Sí, confirmar».
            if codigo == 0 and a.enviar:
                log("5/5 Abriendo el envío de Crm_Sistema (todavía no se envía nada)…")
                page.click("#btnEnviarSms")
                modal_pide(page, "Vista previa")
                cuerpo = page.inner_text("#smsapi-mbody")
                n1 = numero_antes(cuerpo, "registros cargados")
                if n1 != n_csv or "Sin errores" not in cuerpo:
                    raise RuntimeError(f"«Vista previa · SMS» no cuadra ({n1} registros; ¿«Sin errores»? "
                                       f"{'Sin errores' in cuerpo}). No se envía nada.")
                log(f"   Vista previa · SMS: {n1:,} registros · Sin errores ✓")
                boton(page, "Continuar").click()
                modal_pide(page, "Configurar envío")
                boton(page, "Continuar").click()
                modal_pide(page, "Confirmar envío masivo")
                cuerpo = page.inner_text("#smsapi-mbody")
                n3 = numero_despues(cuerpo, "Registros a enviar")
                if n3 != n_csv or "PROVEEDOR_SMS1" not in cuerpo or "NORMAL" not in cuerpo.upper():
                    raise RuntimeError(f"«Confirmar envío masivo» no cuadra ({n3} registros, PROVEEDOR_SMS1 "
                                       f"{'PROVEEDOR_SMS1' in cuerpo}, NORMAL {'NORMAL' in cuerpo.upper()}). No se envía nada.")
                log(f"   Confirmar envío masivo: {n3:,} SMS · PROVEEDOR_SMS1 · Texto normal (NORMAL) ✓")
                if a.confirmar is not None:
                    resp = a.confirmar.strip()
                    log(f"   Confirmación en la orden: {resp!r}")
                else:
                    resp = pausa(f"\n   Escribe ENVIAR para mandar {n3:,} SMS de verdad (no se puede deshacer; "
                                 f"cualquier otra cosa cancela): ").strip()
                if resp != "ENVIAR":
                    boton(page, "Atrás").click()
                    log("   Cancelado: no se envió nada (volví atrás en la ventana de Crm_Sistema).")
                    resultado, codigo = "cancelado", 3
                else:
                    boton(page, f"Sí, enviar").click()
                    modal_pide(page, "Confirmas el envío")
                    boton(page, "Sí, confirmar").click()
                    log("   Enviando… (no cierres la ventana)")
                    page.wait_for_function(
                        "(() => { const t = document.getElementById('smsapi-mtitle');"
                        " const m = document.getElementById('smsapi-modal');"
                        " return m && (m.classList.contains('in') || m.classList.contains('show') || getComputedStyle(m).display === 'block') && t && !/Confirmas/.test(t.innerText); })()",
                        timeout=600000)
                    page.wait_for_timeout(800)
                    fin = page.inner_text("#smsapi-mbody")
                    exito = "Envío completado" in fin
                    log(("✅ Crm_Sistema: ¡Envío completado!" if exito else "❌ Crm_Sistema no confirmó el envío: revisa la "
                         "ventana.") + f" ({' '.join(fin.split())[:200]})")
                    resultado, codigo = ("ENVIADO" if exito else "envío con error"), (0 if exito else 1)
            elif codigo == 0:
                log("5/5 NO SE ENVIÓ NADA (sin --enviar). Para enviar: python sms_crm_sistema.py --enviar")
            anotar(ruta, n_csv, a.cartera, campana, resultado)     # antes de la pausa: si cierran la ventana, queda
            anotado = True
            pausa("\nEnter para cerrar el navegador… ")
        except Exception as e:
            log(f"❌ {type(e).__name__}: {e}")
            resultado = f"error: {type(e).__name__}" if resultado != "ENVIADO" else resultado
            anotar(ruta, n_csv, a.cartera, campana, resultado)
            anotado = True
            pausa("\nEnter para cerrar el navegador… ")
        finally:
            if not anotado:
                anotar(ruta, n_csv, a.cartera, campana, resultado)
            ctx.close()
    return codigo


if __name__ == "__main__":
    sys.exit(main())
