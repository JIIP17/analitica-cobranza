
======IMPORTAR Y ACTUALIZAR TELEFONOS, CORREO, CUENTAS.

docker run --rm `
  -v "C:\Users\usuario\Downloads:/data" `
  -v "C:\Users\usuario\Downloads\out:/out" `
  --env-file .\.env.local `
  -e EXCEL_PASSWORD="<OCULTO>" `
  -e CAMPANA_ID=784 `
  -e IVR_PROVEEDOR_IVR1_AUTO=1 `
  cargador-cartera_b:dev python -m app.tools.run_local --type Asignacion --file /data/Activa_20260804.xlsx --out-dir /out

======EXTRAER TELEFONOS LISTAS PARA CARGAR EN IVR, PREDICTIVO, SMS.

docker run --rm `              
  -v "C:\Users\usuario\Downloads\out:/out" `
  --env-file .\.env.local `              
  -e CAMPANA_ID=779 `      
  cargador-cartera_b:dev python -m app.tools.run_local --type IVR_PROVEEDOR_IVR1 --out-dir /out

====== EXTRAER LISTA DE CLIENTES ASIGNADOS

docker run --rm `
  -v "C:\Users\usuario\Downloads\out:/out" `
  --env-file .\.env.local `
  -e CAMPANA_ID=784 `
  cargador-cartera_b:dev python -m app.tools.run_local --type DatasetDeudas --out-dir /out