SELECT 
distinct(idCorreo) as idcorreo,correo.deudor_id,deudor.documento,deudor.razon_social as 'nombre_cliente',deudor.sexo,correo.direccion_correo,correo.solicitud_credito
from correo
inner join obligacion on obligacion.Deudor_id=correo.Deudor_id
inner join deudor on deudor.idDeudor=correo.Deudor_id
WHERE correo.eliminado=0 and correo.activo=1 
    AND obligacion.campana_id=637
    AND obligacion.retirado = 0
    AND obligacion.activo = 1;
    

SELECT idobligacion,deudor_id,nrooperacion,operacion,producto,dias_mora,moneda,deuda_vencida FROM obligacion 
WHERE campana_id=637 AND obligacion.retirado = 0
    AND obligacion.activo = 1;
    
    

SELECT DISTINCT(idTelefono), telefono.deudor_id,deudor.documento,
    deudor.primernombre, deudor.apellidopaterno, deudor.sexo, deudor.fecha_nacimiento,telefono.numero, solicitud_credito,'' as pertenece_titular,telefono.tipoCtobusqueda,
    DATE_FORMAT(telefono.FechaUltimaAct, '%Y%m') AS periodo_actualizado, 
    telefono.validado_regulador,
    telefono.plan_regulador,
    telefono.operador_regulador,
    timbra,
    tienewhatsapp,
    NroGest_CallTel as tienegestion_call
FROM telefono
INNER JOIN obligacion ON obligacion.Deudor_id = telefono.Deudor_id
INNER JOIN deudor ON deudor.idDeudor = telefono.Deudor_id
WHERE telefono.eliminado=0 and telefono.activo=1 
    AND obligacion.campana_id IN (637)
    AND obligacion.retirado = 0
    AND obligacion.activo = 1
	AND tipo='CELULAR';
    








    -------------IVR PROVEEDOR_IVR1 12 a 14 DIAS MORA------------------
SELECT DISTINCT(idTelefono) as idtelefono, telefono.deudor_id,deudor.documento,telefono.numero,obligacion.campana_id
FROM telefono
INNER JOIN obligacion ON obligacion.Deudor_id = telefono.Deudor_id
INNER JOIN deudor ON deudor.idDeudor = telefono.Deudor_id
WHERE telefono.eliminado=0 and telefono.activo=1 
    AND obligacion.campana_id IN (637)
    AND obligacion.retirado = 0
    AND obligacion.activo = 1
    AND Obligacion.dias_mora>=12
	AND tipo='CELULAR' AND telefono.Deudor_id not in(SELECT Deudor_id
FROM pago
WHERE campana_id = 637
  AND fecha_pago >= DATE_SUB(CURDATE(), INTERVAL 5 DAY)
UNION
SELECT Deudor_id
FROM gestion
WHERE Cartera_id = 44
  AND Resultado_id IN (1,2,4,5)
  AND fecha_gestion >= CURDATE());