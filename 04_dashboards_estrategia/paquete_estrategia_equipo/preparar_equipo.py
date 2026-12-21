# -*- coding: utf-8 -*-
"""
preparar_equipo.py - deja la PC lista para la estrategia diaria del equipo (TAREA-075, 2026-11-04).

Lo llama INSTALAR.bat (despues de crear .venv e instalar requirements). Se puede volver a correr cuantas
veces quieras: no borra nada y respeta lo que ya existe.

  1. Crea la carpeta de datos (por defecto C:\\EMPRESA_EQUIPO) con <cartera>\\ESTRATEGIA_DIARIA de cada cartera.
  2. Busca en tu OneDrive la carpeta de Analista "BD_HISTORICO_Cartera_C" (TAREA-077: la base de telefonos de Cartera_R la arma
     ahi su noche, en ESTRATEGIA_DIARIA\\<AAAA-MM>\\_base_telefonos; solo se lee).
  3. Arma o actualiza el .env: EMPRESA_DATA_ROOT y EMPRESA_DIR_BASE_TELEFONOS; pide los datos de la BD si faltan
     (la clave no se ve al escribirla); desactiva cualquier otra ruta a las carpetas de Analista (BD_HISTORICO_*).
  4. Revisa: version de Python y pandas, conexion a la BD y la base de Cartera_R.
  5. Crea en el escritorio los accesos "Estrategia diaria" y "Control Strategy - GO".

No escribe nada en OneDrive ni en las carpetas de Analista.
"""
import ast
import getpass
import os
import shutil
import subprocess
import sys
from datetime import datetime

AQUI = os.path.dirname(os.path.abspath(__file__))
ENV = os.path.join(AQUI, ".env")
ENV_EJEMPLO = os.path.join(AQUI, ".env.example")
RAIZ_DEFECTO = r"C:\EMPRESA_EQUIPO"
NOMBRE_BASES = "BD_HISTORICO_Cartera_C"      # TAREA-077: carpeta de Analista con la base de Cartera_R (solo lectura)
SUB_BASES = "ESTRATEGIA_DIARIA"         # EMPRESA_DIR_BASE_TELEFONOS apunta aqui; el mes lo elige telefonos1.py
PREFIJO_Analista = "BD_HISTORICO_"
PANDAS_ESPERADO = "2.3.3"

avisos = []


def titulo(t):
    print("\n" + "=" * 70 + f"\n {t}\n" + "=" * 70)


def preguntar(texto, defecto=""):
    try:
        r = input(f"{texto}" + (f" [{defecto}]" if defecto else "") + ": ").strip().strip('"')
    except EOFError:
        r = ""
    return r or defecto


# ----------------------------------------------------------------------------- carteras (sin importar nada)
def carpetas_de_carteras():
    """Lee CATALOGO_CARTERAS y CARTERA_G_BD de cartera_config.py sin ejecutarlo (no necesita .env ni BD)."""
    arbol = ast.parse(open(os.path.join(AQUI, "cartera_config.py"), encoding="utf-8").read())
    valores = {}
    for nodo in arbol.body:
        if isinstance(nodo, ast.Assign) and len(nodo.targets) == 1 and isinstance(nodo.targets[0], ast.Name) \
                and nodo.targets[0].id in ("CATALOGO_CARTERAS", "CARTERA_G_BD"):
            valores[nodo.targets[0].id] = ast.literal_eval(nodo.value)
    carpetas = [(f"{cid} {info['nombre']}", info["carpeta"]) for cid, info in valores["CATALOGO_CARTERAS"].items()
                if info.get("menu", True)]
    carpetas.append((f"{valores['CARTERA_G_BD']['nombre']} (BD propia)", valores["CARTERA_G_BD"]["carpeta"]))
    return carpetas


# ----------------------------------------------------------------------------- 1. carpetas
def preparar_raiz():
    titulo("1. Carpeta de datos del equipo (aqui se crean las estrategias del dia)")
    actual = leer_env().get("EMPRESA_DATA_ROOT", "")
    defecto = actual if actual and PREFIJO_Analista not in actual.upper() else RAIZ_DEFECTO
    while True:
        raiz = os.path.normpath(os.path.expandvars(preguntar("Carpeta (ENTER = la de corchetes)", defecto)))
        if PREFIJO_Analista in raiz.upper():
            print(f"  ✖ Esa es una carpeta de Analista ({PREFIJO_Analista}*). Elige una carpeta tuya, p. ej. {RAIZ_DEFECTO}.")
            continue
        if "onedrive" in raiz.lower():
            print("  ⚠ Esta dentro de OneDrive: funciona, pero cada dia subira cientos de MB a la nube.")
            if preguntar("  ¿Seguir con esa carpeta? (S/N)", "N").upper() != "S":
                continue
        try:
            os.makedirs(raiz, exist_ok=True)
            break
        except OSError as e:
            alterna = os.path.join(os.path.expanduser("~"), "EMPRESA_EQUIPO")
            print(f"  ✖ No se pudo crear '{raiz}' ({e}). Prueba con {alterna}.")
            defecto = alterna
    creadas = 0
    for etiqueta, carpeta in carpetas_de_carteras():
        ruta = os.path.join(raiz, carpeta, "ESTRATEGIA_DIARIA")
        if not os.path.isdir(ruta):
            os.makedirs(ruta)
            creadas += 1
        print(f"  ✔ {etiqueta:<22} {ruta}")
    print(f"  ({creadas} carpetas nuevas; las que ya existian no se tocaron)")
    return raiz


# ----------------------------------------------------------------------------- 2. base de Cartera_R
def buscar_bases():
    """TAREA-077: carpetas ...\\BD_HISTORICO_Cartera_C\\ESTRATEGIA_DIARIA (la base de Cartera_R la arma ahi la noche de Analista, en
    <AAAA-MM>\\_base_telefonos), hasta 3 niveles bajo tu usuario (OneDrive con o sin '(1)')."""
    home = os.path.expanduser("~")
    halladas, nivel = [], [home]
    for _ in range(3):
        siguiente = []
        for d in nivel:
            try:
                hijos = [e for e in os.scandir(d) if e.is_dir(follow_symlinks=False)]
            except OSError:
                continue
            for e in hijos:
                if e.name.startswith(".") or e.name in ("AppData", "Application Data", "node_modules"):
                    continue
                if NOMBRE_BASES.lower() in e.name.lower():
                    sub = os.path.join(e.path, SUB_BASES)
                    if os.path.isdir(sub):
                        halladas.append(sub)
                else:
                    siguiente.append(e.path)
        nivel = siguiente
    return halladas


def preparar_base():
    titulo("2. Base de telefonos de Cartera_R (carpeta BD_HISTORICO_Cartera_C de Analista, solo lectura)")
    actual = leer_env().get("EMPRESA_DIR_BASE_TELEFONOS", "")
    actual_ok = actual and os.path.isdir(os.path.expandvars(actual))
    halladas = buscar_bases()
    if actual_ok and (not halladas or os.path.normcase(os.path.expandvars(actual)) in map(os.path.normcase, halladas)):
        print(f"  ✔ Ya configurada: {actual}")
        return os.path.expandvars(actual)
    if len(halladas) == 1:
        print(f"  ✔ Encontrada: {halladas[0]}")
        return halladas[0]
    if len(halladas) > 1:
        for i, h in enumerate(halladas, 1):
            print(f"  {i}) {h}")
        n = preguntar("  ¿Cual es? (numero)", "1")
        if n.isdigit() and 1 <= int(n) <= len(halladas):
            return halladas[int(n) - 1]
    print(f"  ⚠ No encontre la carpeta {NOMBRE_BASES} en tu OneDrive.")
    print("    Sin ella, Cartera_R (19) no corre con PASOS 2 (las demas carteras si).")
    print("    Pasos para conectarla: LEEME_CARTERA_C.md. Despues vuelve a correr INSTALAR.bat.")
    ruta = preguntar("    Si ya sabes la ruta, pegala aqui (ENTER = despues)", "")
    if ruta and os.path.isdir(os.path.expandvars(ruta)):
        return os.path.expandvars(ruta)
    avisos.append("Falta conectar la base de Cartera_R: ver LEEME_CARTERA_C.md")
    return ""


# ----------------------------------------------------------------------------- 3. .env
def leer_env():
    valores = {}
    if os.path.isfile(ENV):
        for linea in open(ENV, encoding="utf-8-sig"):
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                k, v = linea.split("=", 1)
                valores[k.strip()] = v.split(" #")[0].strip().strip('"')
    return valores


def preparar_env(raiz, bases):
    titulo("3. Archivo .env (configuracion de esta PC)")
    if os.path.isfile(ENV):
        respaldo = f"{ENV}.bak_{datetime.now():%Y%m%d_%H%M%S}"
        shutil.copy2(ENV, respaldo)
        lineas = open(ENV, encoding="utf-8-sig").read().splitlines()
        print(f"  Respaldo del .env anterior: {os.path.basename(respaldo)}")
    else:
        lineas = open(ENV_EJEMPLO, encoding="utf-8-sig").read().splitlines()
        print("  Se crea el .env a partir de .env.example")
    # Sin carpeta de bases se deja vacío (no el ejemplo con %OneDriveCommercial%, que confunde)
    nuevos = {"EMPRESA_DATA_ROOT": raiz, "EMPRESA_DIR_BASE_TELEFONOS": bases}
    puestos, salida = set(), []
    for linea in lineas:
        s = linea.strip()
        clave = s.split("=", 1)[0].strip() if "=" in s and not s.startswith("#") else None
        # TAREA-077: EMPRESA_DIR_BASE_TELEFONOS si apunta a BD_HISTORICO_Cartera_C (solo se lee la base); las demas no
        if clave and clave != "EMPRESA_DIR_BASE_TELEFONOS" and PREFIJO_Analista in s.upper():
            salida.append(f"# (desactivada por preparar_equipo: apunta a una carpeta de Analista) {linea}")
            print(f"  ⚠ Desactivada: {clave} (apuntaba a {PREFIJO_Analista}*)")
            continue
        if clave in nuevos:
            salida.append(f"{clave}={nuevos[clave]}")
            puestos.add(clave)
            continue
        salida.append(linea)
    for clave, valor in nuevos.items():
        if clave not in puestos:
            salida.append(f"{clave}={valor}")
    # Datos de la BD: solo se piden si faltan
    texto = "\n".join(salida) + "\n"
    open(ENV, "w", encoding="utf-8").write(texto)
    v = leer_env()
    faltan = [k for k in ("DB_HOST", "DB_USER", "DB_PASSWORD") if not v.get(k)]
    if faltan:
        print("  Faltan los datos de la BD (te los da Analista). ENTER deja el dato vacio para llenarlo despues.")
        datos = {}
        for k in faltan:
            datos[k] = getpass.getpass(f"  {k} (no se ve al escribir): ") if k == "DB_PASSWORD" else preguntar(f"  {k}")
        salida2 = []
        for linea in open(ENV, encoding="utf-8").read().splitlines():
            clave = linea.split("=", 1)[0].strip() if "=" in linea and not linea.strip().startswith("#") else None
            if clave in datos and datos[clave]:
                salida2.append(f"{clave}={datos.pop(clave)}")
            else:
                salida2.append(linea)
        salida2 += [f"{k}={x}" for k, x in datos.items() if x]
        open(ENV, "w", encoding="utf-8").write("\n".join(salida2) + "\n")
    v = leer_env()
    print(f"  ✔ EMPRESA_DATA_ROOT          = {v.get('EMPRESA_DATA_ROOT')}")
    print(f"  {'✔' if v.get('EMPRESA_DIR_BASE_TELEFONOS') else '⚠'} EMPRESA_DIR_BASE_TELEFONOS = {v.get('EMPRESA_DIR_BASE_TELEFONOS') or '(falta)'}")
    for k in ("DB_HOST", "DB_USER", "DB_PASSWORD"):
        if not v.get(k):
            avisos.append(f"Falta {k} en el .env (te lo da Analista; abre .env con el Bloc de notas)")
    print("  El .env es solo de esta PC: no lo compartas ni lo subas a OneDrive.")


# ----------------------------------------------------------------------------- 4. revision
def revisar():
    titulo("4. Revision")
    ok = sys.version_info[:2] in ((3, 12), (3, 13))
    print(f"  {'✔' if ok else '⚠'} Python {sys.version.split()[0]}" + ("" if ok else " (se recomienda 3.12 o 3.13)"))
    try:
        import pandas
        ok = pandas.__version__ == PANDAS_ESPERADO
        print(f"  {'✔' if ok else '✖'} pandas {pandas.__version__}" + ("" if ok else f" (debe ser {PANDAS_ESPERADO})"))
        if not ok:
            avisos.append(f"pandas debe ser {PANDAS_ESPERADO}: vuelve a correr INSTALAR.bat")
    except ImportError:
        print("  ✖ pandas no instalado")
        avisos.append("pandas no instalado: vuelve a correr INSTALAR.bat")
    # BD
    try:
        from dotenv import load_dotenv
        load_dotenv(ENV, override=True)
        sys.path.insert(0, AQUI)
        from db_config import get_engine
        from sqlalchemy import text
        with get_engine(connect_args={"connect_timeout": 10}).connect() as c:
            c.execute(text("SELECT 1"))
        print("  ✔ Conexion a la BD")
    except Exception as e:
        print(f"  ✖ Conexion a la BD: {type(e).__name__}: {str(e)[:150]}")
        avisos.append("No conecta a la BD: revisa DB_HOST/DB_USER/DB_PASSWORD del .env, internet o VPN, "
                      "y pregunta a Analista si el servidor permite tu red")
    # base de Cartera_R (TAREA-077: BD_HISTORICO_Cartera_C\ESTRATEGIA_DIARIA\<AAAA-MM>\_base_telefonos, solo lectura)
    bases = os.path.expandvars(leer_env().get("EMPRESA_DIR_BASE_TELEFONOS", ""))
    if bases and os.path.isdir(bases):
        try:
            meses = sorted((d for d in os.listdir(bases) if len(d) == 7 and d[4] == "-" and d.replace("-", "").isdigit()),
                           reverse=True)
        except OSError:
            meses = []
        for carpeta in [bases] + [os.path.join(bases, m, "_base_telefonos") for m in meses]:
            try:
                pkl = sorted(f for f in os.listdir(carpeta) if f.startswith("base_19_") and f.endswith(".pkl")
                             and not f.endswith("_altas.pkl"))
            except OSError:
                pkl = []
            if pkl:
                for f in pkl:
                    print(f"  ✔ Base de Cartera_R: {os.path.relpath(os.path.join(carpeta, f), bases)} "
                          f"({os.path.getsize(os.path.join(carpeta, f)) / 1e6:,.0f} MB)")
                break
        else:
            print("  ⚠ No encontre base_19_*.pkl en <mes>\\_base_telefonos (o OneDrive no la bajo)")
            avisos.append("No encontre la base de Cartera_R en BD_HISTORICO_Cartera_C\\ESTRATEGIA_DIARIA: espera a que "
                          "OneDrive sincronice (ver LEEME_CARTERA_C.md)")


# ----------------------------------------------------------------------------- 5. accesos directos
DASH = "Dashboard de Estrategia"   # carpeta del dashboard (Analista 2026-11-07: antes «dashboard_masivo»)


def accesos_directos():
    titulo("5. Accesos directos en el escritorio")
    if os.name != "nt":
        print("  (solo en Windows)")
        return
    items = [("Estrategia diaria", os.path.join(AQUI, "EJECUTAR.bat"), AQUI, "",
              "Correr la estrategia diaria (menu de carteras)"),
             ("Control Strategy - GO", os.path.join(AQUI, DASH, "Lanzar_Dashboard.bat"),
              os.path.join(AQUI, DASH), os.path.join(AQUI, DASH, "static", "GO.ico"),
              "Abrir el dashboard")]
    for nombre, destino, carpeta, icono, desc in items:
        env = dict(os.environ, SC_NOMBRE=nombre, SC_DESTINO=destino, SC_CARPETA=carpeta,
                   SC_ICONO=icono if icono and os.path.isfile(icono) else "", SC_DESC=desc)
        ps = ("$d=[Environment]::GetFolderPath('Desktop');$l=Join-Path $d ($env:SC_NOMBRE+'.lnk');"
              "if(Test-Path -LiteralPath $l){Remove-Item -LiteralPath $l -Force};"
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($l);$s.TargetPath=$env:SC_DESTINO;"
              "$s.WorkingDirectory=$env:SC_CARPETA;$s.Description=$env:SC_DESC;"
              "if($env:SC_ICONO){$s.IconLocation=$env:SC_ICONO+',0'};$s.Save();Write-Output $l")
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                           capture_output=True, text=True, env=env)
        print(f"  {'✔' if r.returncode == 0 else '✖'} {nombre}" + ("" if r.returncode == 0 else f": {r.stderr[:120]}"))


def main():
    print("Preparando esta PC para la estrategia diaria del equipo")
    print(f"Codigo en: {AQUI}")
    raiz = preparar_raiz()
    bases = preparar_base()
    preparar_env(raiz, bases)
    revisar()
    accesos_directos()
    titulo("Listo" if not avisos else "Listo, con pendientes")
    for a in avisos:
        print(f"  • {a}")
    print("\n  Para correr: doble clic en «Estrategia diaria» (escritorio) o en EJECUTAR.bat.")
    print(f"  Tus estrategias quedan en: {raiz}\\<cartera>\\ESTRATEGIA_DIARIA\\AAAA-MM\\Estrategia DD-MM (...)")
    return 1 if avisos else 0


if __name__ == "__main__":
    sys.exit(main())
