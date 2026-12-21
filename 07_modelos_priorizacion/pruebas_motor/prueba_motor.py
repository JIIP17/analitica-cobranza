# test_motor\prueba_motor.py - TAREA-041: motor de Cartera_C BASE vs MAX, sin tocar produccion
import os, sys, importlib.util

MODO = sys.argv[1] if len(sys.argv) > 1 else ""
assert MODO in ("base", "max"), "uso: python prueba_motor.py base|max"

RAIZ     = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS  = os.path.join(RAIZ, "motor_priorizacion_v1")
PRUEBA   = os.path.join(RAIZ, "pruebas_motor")
HOY      = "Estrategia 07-10 (19-Cartera_C Masiva)"
FOTO_MAX = os.path.join(PRUEBA, "telefono_manejo.csv")

# El motor lee estas variables al importarse: van antes del import
os.environ["MOTOR_OUT_DIR"] = os.path.join(PRUEBA, "salida_" + MODO)
os.environ["MOTOR_CACHE_DIR"] = os.path.join(PRUEBA, "cache_" + MODO)
os.environ["MOTOR_SIN_TELEFONOS"] = "1"
os.environ.pop("MOTOR_HASTA", None)
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)

spec = importlib.util.spec_from_file_location("motor", os.path.join(SCRIPTS, "00_motor_priorizacion.py"))
motor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(motor)  # no corre main(): esta bajo if __name__ == "__main__"

if MODO == "max":
    _original = motor._hallar
    def _hallar(folder, prefijos):
        if list(prefijos) == ["telefono_manejo"] and os.path.basename(os.path.normpath(folder)) == HOY:
            print(f"    [PRUEBA] foto de hoy -> {FOTO_MAX}")
            return FOTO_MAX
        return _original(folder, prefijos)
    motor._hallar = _hallar

motor.correr_cartera("CARTERA_C")
