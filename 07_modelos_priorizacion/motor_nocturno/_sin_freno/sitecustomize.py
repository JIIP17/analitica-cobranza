# _sin_freno/sitecustomize.py — TAREA-072 (Analista 2026-11-19: «debes sí o sí incluirla»).
# Windows frena ~4.3x por ahorro de energía (EcoQoS) a los procesos que lanza la tarea «Prioridades noche», aunque la
# laptop esté enchufada y desbloqueada (ANALISIS-064 ronda 2: 7.09 s por vuelta contra 1.64 s «sin freno»). El pedido
# no se hereda, así que cada proceso python de la noche se lo pide a sí mismo al arrancar: correr_prioridades_noche.py
# pone esta carpeta al inicio de PYTHONPATH solo para sus pasos, y Python carga este archivo antes del script
# (también en los hijos de master_strategy.py: alarmas, pagos, telefonos1). Nunca falla: si algo sale mal, no hace nada.
# Apagar sin reinstalar: variable de entorno EMPRESA_NOCHE_SIN_FRENO=no.
import os as _os
if _os.name == "nt" and _os.environ.get("EMPRESA_NOCHE_SIN_FRENO", "si").strip().lower() not in ("no", "0", "false"):
    try:
        import ctypes as _c

        class _Freno(_c.Structure):                  # PROCESS_POWER_THROTTLING_STATE
            _fields_ = [("Version", _c.c_uint32), ("ControlMask", _c.c_uint32), ("StateMask", _c.c_uint32)]

        _k = _c.WinDLL("kernel32", use_last_error=True)
        _k.GetCurrentProcess.restype = _c.c_void_p
        _s = _Freno(1, 0x1, 0x0)                     # EXECUTION_SPEED apagado = no frenar
        _k.SetProcessInformation(_c.c_void_p(_k.GetCurrentProcess()), 4, _c.byref(_s), _c.sizeof(_s))  # ProcessPowerThrottling
    except Exception:
        pass
