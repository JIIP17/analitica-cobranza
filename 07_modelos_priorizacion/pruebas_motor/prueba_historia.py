# test_motor\prueba_historia.py - TAREA-041, opcion B (Equipo, 2026-10-07)
# Corre el motor de Cartera_C con TODAS las fotos corregidas (historia y hoy): montos una sola vez y en moneda
# de origen, como los deja telefonos1.py con MAX. No toca produccion: lee las carpetas de siempre y escribe todo
# dentro de test_motor (salida_hist y cache_hist).
import os, sys, importlib.util

RAIZ     = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(RAIZ, "motor_priorizacion_v1")
PRUEBA  = os.path.join(RAIZ, "pruebas_motor")
CACHE   = os.path.join(PRUEBA, "cache_hist")

# El motor lee estas variables al importarse: van antes del import
os.environ["MOTOR_OUT_DIR"] = os.path.join(PRUEBA, "salida_hist")
os.environ["MOTOR_CACHE_DIR"] = CACHE
os.environ["MOTOR_SIN_TELEFONOS"] = "1"
os.environ.pop("MOTOR_HASTA", None)
sys.dont_write_bytecode = True
if os.path.isdir(CACHE) and os.listdir(CACHE):
    sys.exit("test_motor\\cache_hist tiene archivos: borralo o vacialo. Si no, el motor usaria fotos sin corregir.")
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, PRUEBA)
from correccion_montos import cargar_k, corregir_montos

K = cargar_k(os.path.join(PRUEBA, "k_real_CARTERA_C.csv"))
spec = importlib.util.spec_from_file_location("motor", os.path.join(SCRIPTS, "00_motor_priorizacion.py"))
motor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(motor)  # no corre main(): esta bajo if __name__ == "__main__"

_lotes_original = motor._lotes
_vistos = set()

def _lotes(path, need=None, modo="auto"):
    """Mismo _lotes del motor, pero con los montos corregidos en cada lote."""
    if need is None or not ({"TotalCapital", "TotalDeuda"} & set(need)):
        yield from _lotes_original(path, need, modo)
        return
    extra = {"nrooperacion", "moneda"} - set(need)
    for df in _lotes_original(path, set(need) | extra, modo):
        if {"nrooperacion", "moneda", "TotalCapital", "TotalDeuda"} <= set(df.columns):
            df, st = corregir_montos(df, K)
            if path not in _vistos:
                _vistos.add(path)
                carpeta = os.path.basename(os.path.dirname(path))
                print(f"    [CORRECCION] {carpeta}: x k {'si' if st['frac_k'] > 0.5 else 'no'} ({st['frac_k']:.0%}) | "
                      f"dolares x3.4 {'si' if st['frac_34'] > 0.5 else 'no'} ({st['frac_34']:.0%}) | "
                      f"con referencia {st['con_referencia']:,} de {st['filas']:,} filas del primer lote")
        elif path not in _vistos:
            _vistos.add(path)
            print(f"    [AVISO] {path}: sin nrooperacion o moneda, montos sin corregir")
        yield df.drop(columns=[c for c in extra if c in df.columns])

motor._lotes = _lotes
motor.correr_cartera("CARTERA_C")
