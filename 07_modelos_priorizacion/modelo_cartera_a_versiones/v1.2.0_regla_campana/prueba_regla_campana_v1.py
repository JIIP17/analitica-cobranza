# Pruebas de la regla de Analista (26-oct-2026): con el cambio de mes no se sobrescribe la campaña anterior. Equipo, 26-oct-2026.
# No toca la base: la lectura de la base, el cálculo y la escritura se reemplazan por dobles.
import sys, os, json, tempfile, importlib
import pandas as pd
# Uso: python prueba_regla_campana.py <app_original> <app_con_el_cambio> <carpeta datos_Agente_Ejecutor> <carpeta temporal>
ORIG, NUEVA, DATOS, G = sys.argv[1:5]

def cargar(app):
    for m in [k for k in list(sys.modules) if k == 'cartera_a' or k.startswith('cartera_a.')]:
        del sys.modules[m]
    sys.path.insert(0, app)
    import cartera_a.extraer as E, cartera_a.main as M, cartera_a.bd as B
    sys.path.pop(0)
    return E, M, B

# 1) La refactorización no cambia la campaña elegida (campanas.csv real + escenarios sintéticos), cada día a las 16:00 y 23:59:59
Eo, _, _ = cargar(ORIG); fo = Eo.campana_de_la_noche
En, Mn, Bn = cargar(NUEVA)
real = pd.read_csv(os.path.join(DATOS, 'campanas.csv'), dtype=str, encoding='utf-8-sig')
def camp(*filas):
    return pd.DataFrame([dict(idCampana=i, Cartera_id='57', fecha_inicio=a, fecha_fin=b, activo=act, eliminado=el)
                         for i, a, b, act, el in filas])
ESC = {
 'S1 sábado 31-oct normal':               (camp(('793', '2026-10-01', '2026-10-31', '1', '0')), '2026-10-31', True),
 'S2 2-nov sin campaña':                  (camp(('793', '2026-10-01', '2026-10-31', '1', '0')), '2026-11-02', True),
 'S3 2-nov solo octubre vigente':         (camp(('793', '2026-10-01', '2026-11-30', '1', '0')), '2026-11-02', True),
 'S4 2-nov solo noviembre':               (camp(('793', '2026-10-01', '2026-10-31', '0', '0'), ('801', '2026-11-01', '2026-11-30', '1', '0')), '2026-11-02', True),
 'S5 2-nov las dos vigentes':             (camp(('793', '2026-10-01', '2026-11-30', '1', '0'), ('801', '2026-11-01', '2026-11-30', '1', '0')), '2026-11-02', True),
 'S6 dom 1-nov tarde recuperada (oct)':   (camp(('793', '2026-10-01', '2026-11-05', '1', '0')), '2026-11-01', True),
 'S7 2-nov solo octubre, SIN escribir':   (camp(('793', '2026-10-01', '2026-11-30', '1', '0')), '2026-11-02', False),
 'S8 2-nov nov eliminada + oct vigente':  (camp(('793', '2026-10-01', '2026-11-30', '1', '0'), ('801', '2026-11-01', '2026-11-30', '1', '1')), '2026-11-02', True),
}
dif = 0
for nombre, df in [('real', real)] + [(k, v[0]) for k, v in ESC.items()]:
    for d in pd.date_range('2026-04-01', '2026-12-31'):
        for corte in (d + pd.Timedelta(hours=16), d + pd.Timedelta(hours=23, minutes=59, seconds=59)):
            dif += fo(df, corte) != En.campana_de_la_noche(df, corte)
print('1) campaña elegida: diferencias entre original y parche =', dif)

# 2) La regla, de punta a punta con main(): la base y el cálculo se reemplazan por dobles (si pasa la regla, llega a calcular)
llamadas = []
def falso_motor(): return None
class Llego(Exception): pass
def falso_variables(f, corte): raise Llego('LLEGO_A_CALCULAR')
import types
Wn = types.ModuleType('cartera_a.escritura')  # doble: registra si alguien intenta escribir
Wn.escribir_obligacion = lambda *a, **k: llamadas.append('escribio') or {}
Wn.escribir_mysql = lambda *a, **k: llamadas.append('escribio_mysql') or ''
sys.modules['cartera_a.escritura'] = Wn
Bn.motor_lectura = falso_motor
Mn.variables_noche = falso_variables
for nombre, (df, dia, escribe) in ESC.items():
    def falso_desde_bd(motor, corte, df=df):
        c = En.campana_de_la_noche(df, corte)
        if c is None:
            return None
        return {'campanas': df, 'campana': c, 'oblig': [], 'gest': [], 'pagos': []}
    Mn.desde_bd = falso_desde_bd
    sal = tempfile.mkdtemp(dir=G)
    args = ['--modo', 'prueba', '--fuente', 'bd', '--turno', 'tarde', '--corte', dia, '--salidas', sal, '--puntaje', 'simple',
            '--modelo', '/no/existe.joblib'] + (['--escribir-obligacion'] if escribe else [])
    cod = Mn.main(args)
    res = json.load(open([os.path.join(r, 'result.json') for r, _, fs in os.walk(sal) if 'result.json' in fs][0], encoding='utf-8'))
    paso = any('LLEGO_A_CALCULAR' in e for e in res.get('errores', []))
    print(f"2) {nombre}: código {cod} · estado {res['estado']} · {'pasa la regla (calcularía y escribiría)' if paso else 'NO escribe'}"
          + ('' if paso or cod == 3 else f" · motivo: {res['errores'][0][:150]}"))
print('   llamadas a escribir_obligacion en todas las pruebas:', len(llamadas))
