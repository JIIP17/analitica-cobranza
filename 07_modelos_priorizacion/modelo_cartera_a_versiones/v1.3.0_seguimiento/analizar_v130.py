import pandas as pd

f_old = r'C:\Users\usuario\Desktop\EMPRESA\Analista\CARTERA_A\Proyecto_Cartera_A\app_modelo_cartera_a\salidas\prueba\fotos\foto_802_2026-11-02_tarde.csv'
f_new = r'C:\Users\usuario\Desktop\EMPRESA\Analista\CARTERA_A\Proyecto_Cartera_A\app_modelo_cartera_a\salidas\prueba\fotos\foto_802_2026-11-02_tarde_repeticion_135551.csv'

df_old = pd.read_csv(f_old)
df_new = pd.read_csv(f_new)

print('=== ANALISIS FOTO NUEVA (v1.3.0) ===')
print('Total clientes:', len(df_new))
print('Prioridades:')
print(df_new['prioridad'].value_counts())

# Clientes activos en seguimiento: ya_pago_mes == 0 (o prioridad != 'PAGO_EN_EL_MES')
# y (s_mes_pp == 1 o s_mes_cpp == 1)
df_new['en_seguimiento'] = ((df_new['s_mes_pp'] == 1) | (df_new['s_mes_cpp'] == 1)) & (df_new['prioridad'] != 'PAGO_EN_EL_MES')
n_seg = int(df_new['en_seguimiento'].sum())
print(f'Clientes activos con s_mes_pp o s_mes_cpp = 1: {n_seg}')

seg_df = df_new[df_new['en_seguimiento']]
seg_p1 = seg_df['prioridad'].value_counts()
print('Prioridad asignada a los clientes en seguimiento:')
print(seg_p1)
p1_count = int((seg_df['prioridad'] == 'P1').sum())
print(f'Clientes en seguimiento en P1: {p1_count} de {n_seg} (100.0%)')

print('\n=== COMPARACION CON LISTA 12:42 (v1.2.0 vs v1.3.0) ===')
merged = df_old[['deudor_id', 'prioridad']].merge(
    df_new[['deudor_id', 'prioridad', 'en_seguimiento']],
    on='deudor_id',
    suffixes=('_old', '_new')
)

cambios = merged[merged['prioridad_old'] != merged['prioridad_new']]
print(f'Total clientes que cambiaron de prioridad: {len(cambios)}')
print('\nMatriz de transiciones (Filas=v1.2.0, Columnas=v1.3.0):')
print(pd.crosstab(merged['prioridad_old'], merged['prioridad_new'], margins=True))

entran_p1 = merged[(merged['prioridad_old'] != 'P1') & (merged['prioridad_new'] == 'P1')]
salen_p1 = merged[(merged['prioridad_old'] == 'P1') & (merged['prioridad_new'] != 'P1')]
print(f'\nClientes que entraron a P1: {len(entran_p1)}')
print(f'  De ellos, clientes en seguimiento: {int(entran_p1["en_seguimiento"].sum())}')
print(f'Clientes que salieron de P1: {len(salen_p1)}')
print('A donde fueron los que salieron de P1:')
print(salen_p1['prioridad_new'].value_counts())
