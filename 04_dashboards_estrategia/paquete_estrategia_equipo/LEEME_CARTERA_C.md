# Cartera_R (19) · cómo conectar la base de teléfonos de Analista

Cartera_R tiene millones de teléfonos: bajarlos de la BD tarda ~30 minutos y la carga mucho. Por eso **la noche de Analista arma esa base** y la deja en su carpeta de OneDrive **`BD_HISTORICO_Cartera_C`** (toda el área tiene acceso), en `ESTRATEGIA_DIARIA\<AAAA-MM>\_base_telefonos`. Tu script solo **la lee** (nunca escribe en las carpetas de Analista) y de la BD baja solo lo del día. El ranking de teléfonos de la noche lo lee del archivo que deja la noche junto a la base (segundos; TAREA-079).

Las demás carteras **no necesitan nada de esto**.

## Pasos (una vez por PC)

1. **Agrega `BD_HISTORICO_Cartera_C` a tu OneDrive.** Entra a OneDrive en el navegador (office.com → OneDrive) → **Compartido** → busca `BD_HISTORICO_Cartera_C` → clic derecho → **«Agregar acceso directo a Mis archivos»**. Si no la ves, pide acceso a Analista.
2. **Deja descargada SOLO la base del mes.** En el Explorador de Windows: `OneDrive - EMPRESA_SAC\BD_HISTORICO_Cartera_C\ESTRATEGIA_DIARIA\<AAAA-MM>\_base_telefonos` (puede estar en `OneDrive - EMPRESA_SAC (1)`) → clic derecho → **«Mantener siempre en este dispositivo»**. Espera el visto verde (~600 MB la primera vez y cada vez que hay campaña nueva). **No** lo hagas con toda la carpeta `BD_HISTORICO_Cartera_C`: cada día tiene archivos de más de 1 GB.
3. **Vuelve a correr `INSTALAR.bat`.** La encuentra sola y pone en tu `.env` `EMPRESA_DIR_BASE_TELEFONOS=...\BD_HISTORICO_Cartera_C\ESTRATEGIA_DIARIA`. El mes lo elige el script. Al final debe decir `✔ Base de Cartera_R: <AAAA-MM>\_base_telefonos\base_19_<campaña>.pkl`.
4. **Prueba:** «Estrategia diaria» → Cartera_R → PASOS 2. Debe decir **«Base de teléfonos de Analista del …»**, **«Refresco de lo gestionado …»** y **«Ranking de teléfonos de la noche …»**.

## Qué usa de esa carpeta

| Archivo | Qué es |
|---|---|
| `ESTRATEGIA_DIARIA\<AAAA-MM>\_base_telefonos\base_19_<campaña>.pkl` | Teléfonos y clientes de la campaña (la arma la noche, una vez por campaña) |
| `…\base_19_<campaña>_altas.pkl` | Obligaciones que entraron a mitad de mes (cada noche) |
| `…\ranking_19_<campaña>.npz` | Ranking de cada teléfono (`Score_Numero` y `Rank`) que dejó la noche (cada noche, ~8 MB) |

No muevas, copies ni edites nada en `BD_HISTORICO_Cartera_C`: es la foto del día de Analista. Tu estrategia se guarda en tu carpeta propia (`EMPRESA_DATA_ROOT`).

## Si falla

| Mensaje | Causa | Qué hacer |
|---|---|---|
| «No está la base de teléfonos de la campaña (…)» | Campaña nueva (días 1–3 del mes) cuya base aún no arma la noche, u OneDrive no terminó de bajarla, o el `.env` apunta a otra carpeta | Revisa el visto verde en `_base_telefonos` del mes; vuelve a correr `INSTALAR.bat`. Mientras tanto **PASOS 1** funciona. Si sigue al día siguiente, avisa a Analista |
| «La base de teléfonos de Analista existe pero tu Python no la puede leer» | pandas distinto de 2.3.3, o archivo a medio bajar | Otra vez `INSTALAR.bat`; espera la sincronización |
| «Menos de la mitad trae el ranking de la noche» | La noche de Analista no escribió el ranking (o no corrió) | Avisa a Analista; el resto del archivo sale igual |
| «No está el archivo del ranking de la noche…: se lee de la BD» | La noche no dejó `ranking_19_<campaña>.npz` (o OneDrive no lo bajó) | Sale igual, pero tarda varios minutos. Revisa el visto verde en `_base_telefonos`; avisa a Analista |
| «Es de una noche anterior» | La última noche no corrió o no dejó el ranking | Sale con el ranking anterior; avisa a Analista |
| La carpeta ya no aparece | OneDrive se volvió a vincular y cambió la ruta (p. ej. el «(1)») | Otra vez `INSTALAR.bat` (la vuelve a buscar) |

- La base, las altas y el ranking se actualizan cada noche **después de la corrida de las 20:00**.
- La prioridad y el Score del cliente de Cartera_R los escribe la noche de Analista en Crm_Sistema y los trae `telefono_manejo.csv`; el ranking de cada teléfono también (columnas `Score_Numero` y `Rank`).
- Los teléfonos de los clientes **gestionados** desde que se armó la base se vuelven a bajar en cada corrida (segundos): sus columnas de gestión salen al día.
