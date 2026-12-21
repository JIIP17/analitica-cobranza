// =============================================================================
// DASHBOARD CARTERA_G (BD Cartera_G) — vive dentro de index.html, en <div id="crg_dash">
// Se activa solo cuando se carga cartera_g_*.csv (arrastrado o desde la
// carpeta con "Procesar desde PC"). Todo lleva prefijo crg_ (funciones, variables
// e ids) para no chocar con main.js. El filtrado es en el navegador.
// Generado desde cartera_g_dashboard_1_1.html + resumen de estrategia + asesoras SMS.
// =============================================================================
// ═══════════════════════════════════════════
// STATE
// ═══════════════════════════════════════════
let crg_ROWS = [];
let crg_EXCLUDE_DOCS = new Set();
let crg_PAGOS_MAP = new Map(); // Documento -> suma de total_pagado_mn (todas sus filas de pago del mes)
let crg_ALARM_MAP = new Map(); // Documento -> { fecha, asesor, motivo, estado } — NO excluye, solo se cruza
let crg_CORREOS = new Map();  // Documento -> [{correo, orden, principal}] (correos.csv de correos.py)
let crg_FILES_LOADED = { base: false, alarmas: false, pagos: false, correos: false };
let crg_G = { portafolios:[] };
let crg_CS = {};
let crg_CUR_TAB = 'gen';

const crg_fmt = n => Number(n||0).toLocaleString('es-PE');
const crg_esc = s => String(s).replace(/&/g,'&amp;').replace(/'/g,'&#39;').replace(/"/g,'&quot;').replace(/</g,'&lt;').replace(/>/g,'&gt;');

// CHANNELS
const crg_CHS = [
  { key:'gen',  name:'General (Todo)' },
  { key:'man',  name:'Manual' },
  { key:'pred', name:'Predictivo' },
  { key:'ivr',  name:'IVR' },
  { key:'smsc', name:'SMS corto' },
  { key:'smsl', name:'SMS largo' }
];

// Pestaña Correos: aparece solo si la carpeta trae correos.csv (correos.py).
// Usa los MISMOS filtros que las demás pestañas (portafolio, estado de pago, gestión,
// deuda...) sobre los clientes de la base; después toma los correos de esos clientes.
const crg_CH_CORREOS = { key:'correos', name:'Correos' };
const crg_tabs = () => crg_FILES_LOADED.correos ? crg_CHS.concat([crg_CH_CORREOS]) : crg_CHS;

// Nombre estándar de las salidas (TAREA-078; las funciones están en main.js): cartera ENA y,
// como cosecha, el portafolio en juego (ej. '4. PREJUDICIAL' -> PREJ).
function crg_ctxNombre() {
  const ports = crg_G.portafolios.length ? crg_G.portafolios : ((window._enzUniq || {}).portafolios || []);
  return { carteras: ['CARTERA_G'], cosechas: ports };
}

function crg_defaultCS() {
  return { 
    nrosCorreo:[],      // Correos: Nº de correo del cliente (1 = el más reciente)
    tipos:[], planes:[], tipoCtos:[], mecs:[],
    niveles:[], cods:[], caps:[], cuotas:[], segs:[], gestores:[], cuadrantes:[], reprog:[], estadosPago:[],
    fechaDe:'', fechaA:'', nroMin:'', nroMax:'', tenor:'3',
    tenorCustom:'',     // SMS: texto del tenor propio (tenor === 'custom'). Ver EDITOR DE TENOR PROPIO.
    smsOff:[],          // SMS: Gestor_id de asesoras desmarcadas (no van sus clientes)
    nroModo:'asesoras', // SMS: 'asesoras' = numero de cada asesora | 'asesora_principal' = Asesora_Principal para todos
    fpMin:'', fpMax:'',
    estrategia1:'', estrategia2:'', estrategia3:''
  };
}

// ═══════════════════════════════════════════
// PARSE EXCEL
// ═══════════════════════════════════════════
function crg_normalizeDoc(v) {
  if (v === null || v === undefined) return '';
  let s = String(v).trim();
  if (!s) return '';
  // Quitar espacios invisibles comunes al copiar/pegar de Excel (nbsp, zero-width space)
  s = s.replace(/[\u00A0\u200B\uFEFF]/g, '');
  // Quitar comillas sueltas si vinieran de un CSV mal formado
  s = s.replace(/^["']+|["']+$/g, '');
  // Quitar comas de miles: "1,234,567" -> "1234567"
  s = s.replace(/,/g, '');
  // Quitar espacios internos ("1 234 567" -> "1234567")
  s = s.replace(/\s+/g, '');
  // Quitar ".0" o ".00" final (Excel/pandas exportando como decimal)
  s = s.replace(/\.0+$/, '');
  // Quitar ceros a la izquierda para comparar solo el valor numérico real
  // (si el doc es puramente numérico; si tiene letras lo dejamos tal cual)
  if (/^\d+$/.test(s)) s = s.replace(/^0+(?=\d)/, '');
  return s;
}

function crg_getCol(row, ...candidates) {
  const keys = Object.keys(row);
  for (const c of candidates) {
    const found = keys.find(k => k.trim().toLowerCase() === c.trim().toLowerCase());
    if (found !== undefined) return row[found];
  }
  return '';
}

function crg_capRank(str) {
  const s = String(str || '').trim();
  const m = s.match(/^(\d)/);
  return m ? parseInt(m[1]) : 0;
}

function crg_parseDate(v) {
  if (!v && v !== 0) return null;
  if (typeof v === 'number') {
    const d = new Date(Math.round((v - 25569) * 86400 * 1000));
    return isNaN(d) ? null : d.toISOString().slice(0,10);
  }
  let s = String(v).trim();
  if (!s) return null;
  // Si trae hora pegada (ej. "25/08/2026 00:00:00" o "2026-08-25T00:00:00"),
  // nos quedamos solo con la parte de la fecha antes de parsear.
  s = s.split(/[T ]/)[0].trim();
  if (!s) return null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
  if (/^\d{2}\/\d{2}\/\d{4}$/.test(s)) {
    const [dd,mm,yy] = s.split('/');
    return `${yy}-${mm}-${dd}`;
  }
  if (/^\d{1,2}\/\d{1,2}\/\d{2,4}$/.test(s)) {
    const p = s.split('/');
    const y = p[2].length===2 ? '20'+p[2] : p[2];
    return `${y}-${p[1].padStart(2,'0')}-${p[0].padStart(2,'0')}`;
  }
  const d = new Date(s);
  return isNaN(d) ? null : d.toISOString().slice(0,10);
}

function crg_parseRow(r) {
  const seg = crg_getCol(r,'segmento_mora','Segmento_Mora','SEGMENTO_MORA','segmentomora');
  const cap = crg_getCol(r,'rango_capital_I','rango_capital_i','RANGO_CAPITAL_I','rangocapitali');
  const cuota = crg_getCol(r,'rango_cuota','Rango_Cuota','RANGO_CUOTA','rangocuota');
  const fecha = crg_getCol(r,'MaxFecha','maxfecha','MAX_FECHA','fechaultima gestion','fechaultimagestion','FechaUltimaGestion');
  const diaPagoMin = crg_getCol(r,'Fecha_pago_min','fecha_pago_min','FECHA_PAGO_MIN','FechaPagoMin');
  const doc = crg_getCol(r,'Documento','documento','DOCUMENTO','Doc_Cartera','doc_cartera');
  const cuotasPagadas = Number(crg_getCol(r,'cuotas_pagadas','Cuotas_Pagadas','CUOTAS_PAGADAS','cuotaspagadas')) || 0;
  return {
    _raw:  r,
    id:    crg_getCol(r,'idObligacion','IdObligacion','ID_OBLIGACION','idobligacion'),
    doc:   crg_normalizeDoc(doc),
    tel:   String(crg_getCol(r,'Numero','numero','NUMERO','Telefono','telefono','TELEFONO','nro_telefono','NroTelefono') ?? '').replace(/\.0$/,'').trim(),
    nivel: String(crg_getCol(r,'nivel_descuento','Nivel_Descuento','NIVEL_DESCUENTO','niveldescuento') ?? '').trim(),
    seg:   String(seg).trim(),
    cod:   Number(crg_getCol(r,'MejorCodigo','mejorcodigo','MejorCodigoGestion','mejorcodigogestion','MEJOR_CODIGO_GESTION','codigogestion')) || 0,
    cap:   crg_capRank(cap),
    capRaw: String(cap).trim(),
    rangoCuota: String(cuota).trim(),
    fecha: crg_parseDate(fecha),
    diaPagoMin: (() => { const n = parseInt(diaPagoMin, 10); return (!isNaN(n) && n >= 1 && n <= 31) ? n : null; })(),
    nroG:  Number(crg_getCol(r,'NroGest','nrogest','NRO_GEST','NroGestiones','nro_gestiones')) || 0,
    tipo:  String(crg_getCol(r,'perfil_pago','Perfil_Pago','PERFIL_PAGO','perfilpago') ?? '').trim(),
    plan:  String(crg_getCol(r,'plan_regulador','PLAN_REGULADOR','planregulador','PlanRegulador') ?? '').trim(),
    cartera: String(crg_getCol(r,'portafolio','Portafolio','PORTAFOLIO') ?? '').trim(),
    tipoCto: String(crg_getCol(r,'tipoCtobusqueda','tipoctobusqueda','TIPOCTOBUSQUEDA','tipoCto') ?? '').trim(),
    operador: String(crg_getCol(r,'gestor_id','Gestor_id','GESTOR_ID','gestorid') ?? '').trim().replace(/\.0$/,''),
    asesorNom: String(crg_getCol(r,'Asesor','asesor','ASESOR') ?? '').trim(),
    mec: String(crg_getCol(r,'MejorEstadoContacto','mejorestadocontacto','MEJOR_ESTADO_CONTACTO','MEJORESTADOCONTACTO') ?? '').trim(),
    cuadrante: String(crg_getCol(r,'alerta_abandono','Alerta_Abandono','ALERTA_ABANDONO','alertaabandono') ?? '').trim(),
    cuotasPagadas: cuotasPagadas,
    aplicaReprog: cuotasPagadas >= 12 ? 'Más de 12 cuotas' : 'Menos de 12 cuotas',
    totalCapital: Number(crg_getCol(r,'TotalCapital','totalcapital','TOTAL_CAPITAL','Total_Capital')) || 0,
    totalDeuda: Number(crg_getCol(r,'TotalDeuda','totaldeuda','TOTAL_DEUDA','Total_Deuda')) || 0,
    estadoPago: 'Sin pago' // se recalcula en crg_applyEstadoPago() una vez cargado el archivo de pagos
  };
}

// ═══════════════════════════════════════════
// FILE LOADING
// ═══════════════════════════════════════════
function crg_ondragov(e){e.preventDefault();document.getElementById('dropZ').classList.add('drag')}
function crg_ondraglv(){document.getElementById('dropZ').classList.remove('drag')}
function crg_ondropf(e){e.preventDefault();crg_ondraglv();crg_loadFile(e.dataTransfer.files)}
function crg_onfinput(e){crg_loadFile(e.target.files)}

function crg_loadFile(files) {
  if (!files || files.length === 0) return;
  document.getElementById('upTitle').textContent = 'Procesando CSVs... (puede tardar en bases grandes)';
  document.getElementById('errBox').style.display = 'none';
  let filesProcessed = 0;
  Array.from(files).forEach(file => {
    // file puede ser un File (arrastrado) o {name, text} (carga rapida desde el servidor)
    Papa.parse(file.text !== undefined && !(file instanceof Blob) ? file.text : file, {
      header: true,
      skipEmptyLines: true,
      complete: function(results) {
        try {
          const raw = results.data;
          const fname = file.name.toLowerCase();
          
          if (fname.includes('alarma')) {
            raw.forEach(r => {
              const d = crg_getCol(r,'Documento','documento','doc','Doc_Cartera','doc_cartera');
              if(!d) return;
              const docKey = crg_normalizeDoc(d);
              crg_EXCLUDE_DOCS.add(docKey); // Se descarta: cliente con alarma activa
              // Guardamos tambien la fecha/asesor por si se necesita como referencia/debug
              crg_ALARM_MAP.set(docKey, {
                fecha:  crg_getCol(r,'Fecha_Alarma','fecha_alarma') || '',
                asesor: crg_getCol(r,'Asesor','asesor') || '',
                motivo: crg_getCol(r,'motivo_alarma','Motivo_Alarma') || '',
                estado: crg_getCol(r,'estado_alarma','Estado_Alarma') || ''
              });
            });
            crg_FILES_LOADED.alarmas = true;
          } 
          else if (fname.includes('pago') && !fname.includes('compromiso')) {
            raw.forEach(r => {
              const d = crg_getCol(r,'Documento','documento','doc','Doc_Cartera','doc_cartera');
              if(!d) return;
              const docKey = crg_normalizeDoc(d);
              const monto = Number(crg_getCol(r,'total_pagado_mn','Total_Pagado_Mn','TOTAL_PAGADO_MN','total_pagado_mn ')) || 0;
              crg_PAGOS_MAP.set(docKey, (crg_PAGOS_MAP.get(docKey) || 0) + monto);
            });
            crg_FILES_LOADED.pagos = true;
          }
          else if (fname.includes('correo')) {
            crg_CORREOS = new Map();
            raw.forEach(r => {
              const d = crg_getCol(r,'Documento','documento','Doc_Cartera','doc_cartera');
              const correo = String(crg_getCol(r,'Correo','correo','CORREO') ?? '').trim().toLowerCase();
              if (!d || !correo) return;
              const doc = crg_normalizeDoc(d);
              const lista = crg_CORREOS.get(doc) || [];
              if (lista.some(c => c.correo === correo)) return;   // correos.csv repite el correo por obligación
              lista.push({
                correo,
                orden: parseInt(crg_getCol(r,'Orden_Correo','orden_correo','Nro_Correo'), 10) || (lista.length + 1),
                principal: String(crg_getCol(r,'Correo_Principal','correo_principal') ?? '').trim() || 'No'
              });
              crg_CORREOS.set(doc, lista);
            });
            crg_CORREOS.forEach(l => l.sort((a, b) => a.orden - b.orden));
            crg_FILES_LOADED.correos = crg_CORREOS.size > 0;
            if (!crg_CS.correos) crg_CS.correos = crg_defaultCS();
          }
          else if (fname.includes('compromiso')) {
            // El archivo de compromisos es un reporte aparte (fecha_compromiso, monto_mn, etc.)
            // No se usa para filtrar la base de marcación — se ignora aquí a propósito.
            crg_showErr('El archivo "' + file.name + '" parece ser de Compromisos. No se usa en este dashboard (solo Base, Alarmas y Pagos) — se ignoró.');
          }
          else {
            crg_ROWS = raw.map(crg_parseRow);
            crg_FILES_LOADED.base = true;
            crg_G = { portafolios:[] };
            crg_CS = {};
            crg_CHS.forEach(ch => { crg_CS[ch.key] = crg_defaultCS(); });
            crg_CS.correos = crg_defaultCS();
            crg_cargarTenoresGuardados();
          }
        } catch(err) {
          crg_showErr('Error procesando ' + file.name + ': ' + err.message);
        }
        
        filesProcessed++;
        if (filesProcessed === files.length) {
          crg_updateLoadedStatus();
          if (crg_FILES_LOADED.base) {
            crg_applyEstadoPago();
            if(document.getElementById('crg_dash').style.display === 'block') {
              crg_recalcAll();
            } else {
              crg_renderDash();
            }
          } else {
            document.getElementById('upTitle').textContent = 'Falta la base principal (cartera_g_AAAAMMDD.csv)';
          }
        }
      },
      error: function(err) {
        crg_showErr('Error leyendo el archivo ' + file.name + ': ' + err.message);
        filesProcessed++;
        if (filesProcessed === files.length) crg_updateLoadedStatus();
      }
    });
  });
}

function crg_updateLoadedStatus() {
  const lbl = [];
  if (crg_FILES_LOADED.base) lbl.push('&#10003; Base cargada');
  if (crg_FILES_LOADED.alarmas) lbl.push('&#10003; Alarmas');
  if (crg_FILES_LOADED.pagos) lbl.push('&#10003; Pagos');
  if (crg_FILES_LOADED.correos) lbl.push('&#10003; Correos');
  document.getElementById('loadedFilesInfo').innerHTML = lbl.join(' &nbsp;&middot;&nbsp; ');
}

function crg_getAlarma(doc) {
  const a = crg_ALARM_MAP.get(doc);
  if (!a) return { texto: 'Sin Alarma', fecha: '', asesor: '' };
  return { texto: a.fecha || 'Con Alarma (sin fecha)', fecha: a.fecha || '', asesor: a.asesor || '' };
}

const crg_MARGEN_PAGO_COMPLETO = 10; // soles de tolerancia por decimales/redondeo entre pagado y TotalDeuda

function crg_applyEstadoPago() {
  // Se recalcula sobre TODAS las filas cada vez que termina de cargar un lote de archivos,
  // porque Base y Pagos pueden llegar en momentos distintos (arrastrados por separado).
  crg_ROWS.forEach(r => {
    const pagado = crg_PAGOS_MAP.get(r.doc) || 0;
    if (pagado <= 0) {
      r.estadoPago = 'Sin pago';
    } else if (pagado >= r.totalDeuda - crg_MARGEN_PAGO_COMPLETO) {
      r.estadoPago = 'Pago completo';
    } else {
      r.estadoPago = 'Pago Parcial';
    }
  });
}

function crg_showErr(msg) {
  const el = document.getElementById('errBox');
  el.textContent = msg;
  el.style.display = 'block';
}

function crg_resetAll() {
  crg_ROWS = []; crg_EXCLUDE_DOCS.clear(); crg_ALARM_MAP.clear(); crg_PAGOS_MAP.clear(); crg_CORREOS = new Map();
  crg_FILES_LOADED = {base:false, alarmas:false, pagos:false, correos:false};
  if (crg_CUR_TAB === 'correos') crg_CUR_TAB = 'gen';
  document.getElementById('crg_dash').style.display = 'none';
  document.getElementById('upSec').style.display = 'block';
  document.getElementById('upTitle').textContent = 'Arrastra tus archivos CSV aqui';
  document.getElementById('loadedFilesInfo').innerHTML = '';
  document.getElementById('fInput').value = '';
}

// ═══════════════════════════════════════════
// FILTERING
// ═══════════════════════════════════════════
function crg_applyGlobal(src) {
  return src.filter(r => {
    if (r.doc && crg_EXCLUDE_DOCS.has(r.doc)) return false;
    if (crg_G.portafolios.length > 0 && !crg_G.portafolios.includes(r.cartera)) return false;
    return true;
  });
}

function crg_applyChannel(src, s) {
  return src.filter(r => {
    // Gestion
    if (s.tipos.length > 0 && !s.tipos.includes(r.tipo)) return false;
    if (s.planes.length > 0 && !s.planes.includes(r.plan)) return false;
    if (s.cods.length > 0 && !s.cods.includes(String(r.cod))) return false;
    if (s.mecs.length > 0 && !s.mecs.includes(r.mec)) return false;
    if (s.nroMin !== '' && r.nroG < Number(s.nroMin)) return false;
    if (s.nroMax !== '' && r.nroG > Number(s.nroMax)) return false;
    if (s.fechaDe || s.fechaA) {
      const d = r.fecha;
      if (d) {
        if (s.fechaDe && s.fechaA && d >= s.fechaDe && d <= s.fechaA) return false;
        if (s.fechaDe && !s.fechaA && d >= s.fechaDe) return false;
        if (!s.fechaDe && s.fechaA && d <= s.fechaA) return false;
      }
    }
    // Día de Pago (Fecha_pago_min = día del mes en que le pagan al deudor, 1-31)
    // filtro de INCLUSIÓN: sirve para armar estrategias por ventana de pago del mes.
    if (s.fpMin !== '' || s.fpMax !== '') {
      const dia = r.diaPagoMin;
      if (dia === null || dia === undefined) return false;
      if (s.fpMin !== '' && dia < Number(s.fpMin)) return false;
      if (s.fpMax !== '' && dia > Number(s.fpMax)) return false;
    }
    // Deuda
    if (s.caps.length > 0 && !s.caps.includes(r.capRaw)) return false;
    if (s.cuotas.length > 0 && !s.cuotas.includes(r.rangoCuota)) return false;
    if (s.niveles.length > 0 && !s.niveles.includes(String(r.nivel))) return false;
    // Segmentacion
    if (s.segs.length > 0 && !s.segs.includes(String(r.seg))) return false;
    if (s.tipoCtos.length > 0 && !s.tipoCtos.includes(r.tipoCto)) return false;
    if (s.gestores.length > 0 && !s.gestores.includes(r.operador)) return false;
    if (s.cuadrantes.length > 0 && !s.cuadrantes.includes(r.cuadrante)) return false;
    if (s.reprog.length > 0 && !s.reprog.includes(r.aplicaReprog)) return false;
    if (s.estadosPago.length > 0 && !s.estadosPago.includes(r.estadoPago)) return false;
    // SMS: clientes de asesoras desmarcadas (ej. no vino hoy) no reciben mensaje
    if (s.smsOff && s.smsOff.length > 0 && r.operador && s.smsOff.includes(r.operador)) return false;
    
    return true;
  });
}

// ═══════════════════════════════════════════
// RENDER
// ═══════════════════════════════════════════
function crg_calcUniq() {
  const base = crg_applyGlobal(crg_ROWS);
  window._enzUniq = {
    portafolios: [...new Set(crg_ROWS.map(r=>r.cartera).filter(v=>v!==''))].sort(),
    tipos:    [...new Set(base.map(r=>r.tipo).filter(v=>v!==''))].sort(),
    planes:   [...new Set(base.map(r=>r.plan).filter(v=>v!==''))].sort(),
    cods:     [...new Set(base.map(r=>r.cod).filter(v=>v!==0&&v!==''))].sort((a,b)=>a-b),
    caps:     [...new Set(base.map(r=>r.capRaw).filter(v=>v!==''))].sort(),
    cuotas:   [...new Set(base.map(r=>r.rangoCuota).filter(v=>v!==''))].sort(),
    niveles:  [...new Set(base.map(r=>r.nivel).filter(v=>v!==''))].sort(),
    segs:     [...new Set(base.map(r=>r.seg).filter(v=>v!==''))].sort(),
    tipoCtos: [...new Set(base.map(r=>r.tipoCto).filter(v=>v!==''))].sort(),
    gestores: [...new Set(base.map(r=>r.operador).filter(v=>v!==''))].sort(),
    mecs:     [...new Set(base.map(r=>r.mec))].sort(),
    cuadrantes: [...new Set(base.map(r=>r.cuadrante).filter(v=>v!==''))].sort(),
    reprog: [...new Set(base.map(r=>r.aplicaReprog))].sort().reverse(),
    nrosCorreo: [...new Set([...crg_CORREOS.values()].flat().map(c => String(c.orden)))].sort((a,b)=>a-b),
    estadosPago: [...new Set(base.map(r=>r.estadoPago))].sort((a,b)=>{
      const orden = ['Sin pago', 'Pago Parcial', 'Pago completo'];
      return orden.indexOf(a) - orden.indexOf(b);
    })
  };
}

function crg_updateDebugBox() {
  if (crg_ROWS.length === 0) return;
  const sample = crg_ROWS[0];
  const docsBase = new Set(crg_ROWS.map(r => r.doc).filter(Boolean));
  const excludeMatch = [...crg_EXCLUDE_DOCS].filter(d => docsBase.has(d)).length;
  const excludeNoMatch = crg_EXCLUDE_DOCS.size - excludeMatch;
  const pagosMatch = [...crg_PAGOS_MAP.keys()].filter(d => docsBase.has(d)).length;
  const pagosNoMatch = crg_PAGOS_MAP.size - pagosMatch;
  const cSin = crg_ROWS.filter(r=>r.estadoPago==='Sin pago').length;
  const cParcial = crg_ROWS.filter(r=>r.estadoPago==='Pago Parcial').length;
  const cCompleto = crg_ROWS.filter(r=>r.estadoPago==='Pago completo').length;
  document.getElementById('crg_dbgBox').style.display = 'block';
  document.getElementById('crg_dbgBox').innerHTML = `<strong>Muestra Detección:</strong> Portafolio:"${crg_esc(sample.cartera)}" Tipificacion:${crg_esc(sample.cod)} Capital:"${crg_esc(sample.capRaw)}" MaxFecha:${crg_esc(sample.fecha)} NroGest:${crg_esc(sample.nroG)} PerfilPago:"${crg_esc(sample.tipo)}" PlanRegulador:"${crg_esc(sample.plan)}" SegmentoMora:"${crg_esc(sample.seg)}" tipoCto:"${crg_esc(sample.tipoCto)}" Gestor:"${crg_esc(sample.operador)}" AlertaAbandono:"${crg_esc(sample.cuadrante)}" CuotasPagadas:${crg_esc(sample.cuotasPagadas)} (${crg_esc(sample.aplicaReprog)}) TotalDeuda:${crg_esc(sample.totalDeuda)} TotalCapital:${crg_esc(sample.totalCapital)} EstadoPago:${crg_esc(sample.estadoPago)}<br/>` +
    `<strong>Cruce Alarmas (excluyen del universo):</strong> ${crg_fmt(crg_EXCLUDE_DOCS.size)} documentos a excluir &middot; ${crg_fmt(excludeMatch)} SÍ hicieron match con la base &middot; ${excludeNoMatch > 0 ? `<span style="color:#f08060">${crg_fmt(excludeNoMatch)} NO encontraron match (revisar formato del documento)</span>` : '0 sin match'}<br/>` +
    `<strong>Cruce Pagos (ya NO excluyen, solo clasifican):</strong> ${crg_fmt(crg_PAGOS_MAP.size)} documentos con algún pago registrado &middot; ${crg_fmt(pagosMatch)} SÍ hicieron match con la base ${pagosNoMatch > 0 ? `&middot; <span style="color:#f08060">${crg_fmt(pagosNoMatch)} NO encontraron match</span>` : ''} &middot; Resultado: ${crg_fmt(cSin)} Sin pago, ${crg_fmt(cParcial)} Pago Parcial, ${crg_fmt(cCompleto)} Pago completo`;
}

function crg_renderDash() {
  document.getElementById('upSec').style.display = 'none';
  document.getElementById('dash').style.display = 'none';      // dashboard Crm_Sistema
  document.getElementById('crg_dash').style.display  = 'block';

  crg_updateDebugBox();

  crg_calcUniq();
  crg_renderGlobalPills();
  crg_renderTabsBar();
  crg_renderTabContent();
  crg_updateTopInfo();
}

function crg_updateTopInfo() {
  const base = crg_applyGlobal(crg_ROWS);
  document.getElementById('crg_tinfo').textContent =
    `Universo: ${crg_fmt(crg_ROWS.length)} telefonos · Global filtrado: ${crg_fmt(base.length)} disponibles ${crg_EXCLUDE_DOCS.size > 0 ? `(${crg_fmt(crg_EXCLUDE_DOCS.size)} DNIs excluidos por alarma)` : ''}`;
}

// Global
function crg_renderGlobalPills() {
  const bp = (key, list) => {
    if (!list.length) return `<span class="fhint">Sin datos en base</span>`;
    return list.map(v => {
      const on = crg_G[key].includes(v);
      return `<label class="pill${on?' on':''}" onclick="crg_toggleGPill(this,'${key}','${encodeURIComponent(v)}')">
        <span class="pdot" style="background:var(--ac)"></span>${crg_esc(v)}
      </label>`;
    }).join('');
  };
  document.getElementById('crg_gPortafolioPills').innerHTML = bp('portafolios', window._enzUniq.portafolios);
}

function crg_toggleGPill(el, key, val) {
  val = decodeURIComponent(val);
  const idx = crg_G[key].indexOf(val);
  if (idx >= 0) { crg_G[key].splice(idx,1); }
  else          { crg_G[key].push(val);     }
  crg_renderGlobalPills();
  crg_recalcAll();
}

function crg_clearGlobal() {
  crg_G = { portafolios:[] };
  crg_renderGlobalPills();
  crg_recalcAll();
}

// Tabs
function crg_renderTabsBar() {
  if (crg_CUR_TAB === 'correos' && !crg_FILES_LOADED.correos) crg_CUR_TAB = 'gen';
  const html = crg_tabs().map(ch => 
    `<div class="tab ${ch.key===crg_CUR_TAB?'active':''}" onclick="crg_selTab('${ch.key}')">${ch.name}</div>`
  ).join('');
  document.getElementById('crg_tabsBar').innerHTML = html;
}

function crg_selTab(k) {
  crg_readTabInputs(crg_CUR_TAB); // save inputs before switching
  crg_CUR_TAB = k;
  crg_renderTabsBar();
  crg_renderTabContent();
}

// Recalc all stats
function crg_recalcAll() {
  crg_calcUniq();
  crg_updateTopInfo();
  crg_updateDebugBox();
  crg_renderTabContent(); // Re-render current tab
}

// Read inputs like dates and numbers for the current tab
function crg_readTabInputs(k) {
  if (crg_CUR_TAB !== k) return;
  const s = crg_CS[k];
  const v = id => { const e=document.getElementById(id); return e ? e.value : ''; };
  s.fechaDe = v(`crg_i_fd_${k}`);
  s.fechaA  = v(`crg_i_fa_${k}`);
  s.nroMin  = v(`crg_i_nm_${k}`);
  s.nroMax  = v(`crg_i_nx_${k}`);
  s.fpMin   = v(`crg_i_fpd_${k}`);
  s.fpMax   = v(`crg_i_fpa_${k}`);
  if (k === 'man') {
    s.estrategia1 = v(`crg_i_est1_${k}`);
    s.estrategia2 = v(`crg_i_est2_${k}`);
    s.estrategia3 = v(`crg_i_est3_${k}`);
  }
}

function crg_renderTabContent() {
  const k = crg_CUR_TAB;
  const ch = crg_tabs().find(c=>c.key===k);
  const s = crg_CS[k];
  const esC = k === 'correos';
  
  const base    = crg_applyGlobal(crg_ROWS);
  const filtered = crg_applyChannel(base, s);
  const uni    = new Set(filtered.map(r=>r.doc)).size;
  const uniTel = (() => { const _s=new Set(filtered.map(r=>r.tel).filter(Boolean)); return _s.size>0?_s.size:filtered.length; })();

  const bp = (arrKey, uniqArr, prefix='') => {
    if (!uniqArr || !uniqArr.length) return `<span class="fhint">Sin datos en base</span>`;
    return uniqArr.map(val => {
      const sv = String(val);
      const on = s[arrKey].includes(sv);
      let lbl = sv;
      if (arrKey === 'mecs' && sv === '') lbl = '(Vacío / No Gestionado)';
      return `<label class="pill${on?' on':''}" onclick="crg_toggleChPill('${k}','${arrKey}','${encodeURIComponent(sv)}')">
        <span class="pdot" style="background:var(--ac)"></span>${prefix ? prefix + ' ' : ''}${crg_esc(lbl)}
      </label>`;
    }).join('');
  };

  // ── Bloque de cuadrantes (solo pestaña General) ──────────────────────────
  let cuadrantesBlock = '';
  if (k === 'gen') {
    const CUAD_CONFIG = [
      { key: 'Sin gestión',         label: 'Sin gestión',        emoji: '🔴', color: '#D85A30', bg: 'rgba(216,90,48,.13)',  accion: 'Prioridad máxima · nunca gestionado' },
      { key: 'Sin contacto +15d',   label: 'Sin contacto +15d',  emoji: '⚠️', color: '#D8A030', bg: 'rgba(216,160,48,.13)', accion: 'Urgente · reactivar gestión'          },
      { key: 'Sin contacto +7d',    label: 'Sin contacto +7d',   emoji: '✅', color: '#378ADD', bg: 'rgba(55,138,221,.13)', accion: 'Seguimiento · gestión moderada'       },
      { key: 'Gestionado reciente', label: 'Gestionado reciente',emoji: '⭐', color: '#1D9E75', bg: 'rgba(29,158,117,.13)', accion: 'Al día · gestión reciente'            },
    ];
    // Contar teléfonos ÚNICOS por cuadrante (mismo criterio que el contador de abajo)
    const cuadTels = {};
    const cuadRows = {};
    CUAD_CONFIG.forEach(c => { cuadTels[c.key] = new Set(); cuadRows[c.key] = 0; });
    filtered.forEach(r => {
      const cq = r.cuadrante || '';
      if (cuadTels[cq] !== undefined) {
        cuadRows[cq]++;
        if (r.tel) cuadTels[cq].add(r.tel);
      }
    });
    const totalTels = uniTel || 1;

    const cards = CUAD_CONFIG.map(c => {
      const cnt    = cuadTels[c.key].size;
      const rows   = cuadRows[c.key];
      const pct    = totalTels > 0 ? ((cnt/totalTels)*100).toFixed(1) : '0.0';
      const barW   = Math.round((cnt/totalTels)*100);
      const isActive = s.cuadrantes.includes(c.key);
      return `
        <div style="flex:1;min-width:200px;background:${c.bg};border:2px solid ${isActive ? c.color : c.color+'44'};border-radius:10px;padding:14px 16px;cursor:pointer;transition:all .2s;${isActive?'box-shadow:0 0 12px '+c.color+'44':''}"
             onclick="crg_toggleChPill('gen','cuadrantes','${encodeURIComponent(c.key)}')"
             title="Clic para filtrar por este cuadrante">
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px">
            <span style="font-size:18px">${c.emoji}</span>
            <span style="font-size:12px;font-weight:600;color:${c.color}">${c.label}</span>
            ${isActive ? `<span style="margin-left:auto;font-size:9px;background:${c.color};color:#fff;padding:2px 6px;border-radius:10px">ACTIVO</span>` : ''}
          </div>
          <div style="font-size:28px;font-weight:700;color:${c.color};line-height:1">${crg_fmt(cnt)}</div>
          <div style="font-size:10px;color:var(--t2);margin-top:2px">${pct}% · <span style="color:var(--t3)">${crg_fmt(rows)} registros</span></div>
          <div style="margin:10px 0 6px;height:4px;background:rgba(255,255,255,.08);border-radius:4px;overflow:hidden">
            <div style="height:100%;width:${barW}%;background:${c.color};border-radius:4px;transition:width .4s"></div>
          </div>
          <div style="font-size:10px;color:var(--t3);line-height:1.4">${c.accion}</div>
        </div>`;
    }).join('');

    cuadrantesBlock = `
      <div style="margin-bottom:16px">
        <div class="blktit" style="margin-bottom:12px">📊 Distribución por Alerta de Abandono <span style="font-size:10px;color:var(--t3);font-weight:400">(teléfonos únicos · clic para filtrar)</span></div>
        <div style="display:flex;gap:10px;flex-wrap:wrap">${cards}</div>
      </div>`;
  }

  // ── Bloque de Estrategia (solo pestaña Manual) ────────────────────────────
  let estrategiaBlock = '';
  if (k === 'man') {
    estrategiaBlock = `
      <div class="blk">
        <div class="blktit">Estrategia a aplicar (se rellena igual en todas las filas exportadas)</div>
        <div class="fgrid">
          <div class="frow">
            <span class="flb">Estrategia 1</span>
            <input class="inp" type="text" id="crg_i_est1_${k}" placeholder="Ej: Llamada + SMS descuento" value="${s.estrategia1}" oninput="crg_readTabInputs('${k}');crg_pintarResumen('${k}')"/>
          </div>
          <div class="frow">
            <span class="flb">Estrategia 2</span>
            <input class="inp" type="text" id="crg_i_est2_${k}" placeholder="(opcional)" value="${s.estrategia2}" oninput="crg_readTabInputs('${k}');crg_pintarResumen('${k}')"/>
          </div>
          <div class="frow">
            <span class="flb">Estrategia 3</span>
            <input class="inp" type="text" id="crg_i_est3_${k}" placeholder="(opcional)" value="${s.estrategia3}" oninput="crg_readTabInputs('${k}');crg_pintarResumen('${k}')"/>
          </div>
        </div>
        <div class="fhint" style="margin-top:8px">Deja en blanco las que no necesites. El texto que escribas aquí se copia tal cual en la columna correspondiente (ESTRATEGIA_1/2/3) de cada fila del CSV exportado.</div>
      </div>`;
  }

  const asesorasBlock = (k === 'smsc' || k === 'smsl') ? crg_htmlAsesorasSms(k, base) : '';

  // Correos: los correos de los clientes que pasan los filtros
  const corr = esC ? crg_correosDe(filtered, s) : [];
  const cliCorr = esC ? new Set(corr.map(c => c.r.doc)).size : 0;
  const correosBlock = esC ? `
    <div class="blk">
      <div class="blktit">📧 Correos</div>
      <div class="fgrid">
        <div class="frow" style="grid-column:1/-1">
          <span class="flb">Nº de correo del cliente</span>
          <div class="pills">${bp('nrosCorreo', window._enzUniq.nrosCorreo)}</div>
          <div class="fhint">1 = el correo más reciente de cada cliente, 2 = el anterior… Marca 1 para un envío por cliente; luego 2, y así.</div>
        </div>
      </div>
      <div class="fhint" style="margin-top:8px">De ${crg_fmt(uni)} clientes que cumplen los filtros, ${crg_fmt(cliCorr)} tienen correo. Cada correo sale una sola vez en el archivo.</div>
    </div>` : '';

  const html = `
    ${cuadrantesBlock}
    ${estrategiaBlock}
    <!-- TOP STATS -->
    <div class="tst">
      <div>
        <div class="tst-num ${(esC ? corr.length : uniTel)===0?'dim':''}">  ${crg_fmt(esC ? corr.length : uniTel)}</div>
        <div class="tst-lb">${esC ? 'Correos a enviar' : 'Teléfonos únicos'}</div>
      </div>
      <div class="tst-div"></div>
      <div>
        <div class="tst-num ${(esC ? cliCorr : uni)===0?'dim':''}">${crg_fmt(esC ? cliCorr : uni)}</div>
        <div class="tst-lb">${esC ? 'Clientes con correo' : 'Clientes únicos'}</div>
      </div>
      <div style="flex:1"></div>
      <div style="display:flex;gap:8px;align-items:center">
        <button class="brst" onclick="crg_resetCh('${k}')">Limpiar filtros</button>
        ${['man', 'pred', 'ivr'].includes(k) ? `<button class="baply bexp" style="background:#3b5998;border-color:#4a69ad;" onclick="crg_exportConsolidados('${k}')">&#128190; Consolidados (Excel)</button>` : ''}
        ${k === 'gen' ? `<button class="baply bexp" style="background:#3b5998;border-color:#4a69ad;" onclick="crg_exportChExcel('${k}')">&#128202; Exportar Excel (.xlsx)</button>` : ''}
        <button class="baply bexp" onclick="${esC ? 'crg_exportCorreos()' : `crg_exportCh('${k}')`}">&#128190; Exportar ${(k==='smsl') ? 'Excel' : 'CSV'}</button>
      </div>
    </div>

    ${asesorasBlock}
    ${correosBlock}

    <!-- BLOQUE GESTION -->
    <div class="blk">
      <div class="blktit">Filtros de Gestión</div>
      <div class="fgrid">
        <div class="frow">
          <span class="flb">Tipificación (MejorCodigo)</span>
          <div class="pills">${bp('cods', window._enzUniq.cods)}</div>
        </div>
        <div class="frow">
          <span class="flb">Mejor Estado Contacto</span>
          <div class="pills">${bp('mecs', window._enzUniq.mecs)}</div>
        </div>
        <div class="frow">
          <span class="flb">Perfil de Pago</span>
          <div class="pills">${bp('tipos', window._enzUniq.tipos)}</div>
        </div>
        <div class="frow">
          <span class="flb">Plan Regulador</span>
          <div class="pills">${bp('planes', window._enzUniq.planes)}</div>
        </div>
        <div class="frow">
          <span class="flb">Gestor</span>
          <div class="pills">${bp('gestores', window._enzUniq.gestores)}</div>
        </div>
        <div class="frow">
          <span class="flb">Nro Gestiones (Rango permitido)</span>
          <div class="rr">
            <input class="inp inpsm" type="number" id="crg_i_nm_${k}" placeholder="Min" value="${s.nroMin}" onchange="crg_readTabInputs('${k}');crg_recalcAll()"/>
            <span>a</span>
            <input class="inp inpsm" type="number" id="crg_i_nx_${k}" placeholder="Max" value="${s.nroMax}" onchange="crg_readTabInputs('${k}');crg_recalcAll()"/>
          </div>
        </div>
        <div class="frow" style="grid-column:1/-1">
          <span class="flb">Exclusión por Fecha Última Gestión</span>
          <div class="rr">
            <input class="inp inpsm" type="date" id="crg_i_fd_${k}" value="${s.fechaDe}" onchange="crg_readTabInputs('${k}');crg_recalcAll()"/>
            <span>a</span>
            <input class="inp inpsm" type="date" id="crg_i_fa_${k}" value="${s.fechaA}" onchange="crg_readTabInputs('${k}');crg_recalcAll()"/>
          </div>
          <div class="fhint">Quita teléfonos que tengan última gestión dentro de este rango de fechas.</div>
        </div>
        <div class="frow" style="grid-column:1/-1">
          <span class="flb">Día de Pago (Fecha_pago_min &mdash; rango permitido, 1-31)</span>
          <div class="rr">
            <input class="inp inpsm" type="number" min="1" max="31" placeholder="Día min" id="crg_i_fpd_${k}" value="${s.fpMin}" onchange="crg_readTabInputs('${k}');crg_recalcAll()"/>
            <span>a</span>
            <input class="inp inpsm" type="number" min="1" max="31" placeholder="Día max" id="crg_i_fpa_${k}" value="${s.fpMax}" onchange="crg_readTabInputs('${k}');crg_recalcAll()"/>
          </div>
          <div class="fhint">Incluye solo clientes cuyo día de pago de haberes (1-31) esté dentro de este rango — útil para armar estrategias por ventana de pago del mes.</div>
        </div>
      </div>
    </div>

    <!-- BLOQUE DEUDA -->
    <div class="blk">
      <div class="blktit">Filtros de Deuda</div>
      <div class="fgrid">
        <div class="frow">
          <span class="flb">Rango de Capital</span>
          <div class="pills">${bp('caps', window._enzUniq.caps)}</div>
        </div>
        <div class="frow">
          <span class="flb">Rango de Cuota (Tardía)</span>
          <div class="pills">${bp('cuotas', window._enzUniq.cuotas)}</div>
        </div>
        <div class="frow">
          <span class="flb">Nivel de Descuento</span>
          <div class="pills">${bp('niveles', window._enzUniq.niveles)}</div>
        </div>
        <div class="frow">
          <span class="flb">Reprogramación</span>
          <div class="pills">${bp('reprog', window._enzUniq.reprog)}</div>
        </div>
        <div class="frow">
          <span class="flb">Estado de Pago (Mes Actual)</span>
          <div class="pills">${bp('estadosPago', window._enzUniq.estadosPago)}</div>
        </div>
      </div>
    </div>

    <!-- BLOQUE SEGMENTACION -->
    <div class="blk" style="margin-bottom:0">
      <div class="blktit">Filtros de Segmentación</div>
      <div class="fgrid">
        <div class="frow" style="grid-column:1/-1; background:var(--acb); padding:12px; border-radius:var(--rx); border: 1px solid var(--ac)">
          <span class="flb" style="color:var(--ac); font-size:11px">★ Alerta de Abandono (Gestión)</span>
          <div class="pills">${bp('cuadrantes', window._enzUniq.cuadrantes)}</div>
        </div>
        <div class="frow">
          <span class="flb">Segmento de Mora</span>
          <div class="pills">${bp('segs', window._enzUniq.segs)}</div>
        </div>
        <div class="frow">
          <span class="flb">Tipo Cto Búsqueda</span>
          <div class="pills">${bp('tipoCtos', window._enzUniq.tipoCtos)}</div>
        </div>
      </div>
      </div>
      ${(k==='smsc' || k==='smsl') ? `
      <div class="fgrid" style="margin-top:1rem; border-top:1px solid rgba(0,0,0,0.1); padding-top:1rem">
        <div class="frow" style="grid-column:1/-1">
          <span class="flb" style="color:var(--ac)">Elección de Tenor (Solo SMS) — mismo número para Tardía y Prejudicial</span>
          <select class="inp" style="width:100%; max-width:600px; font-size:12px; margin-top:5px" onchange="crg_updateTenor('${k}', this.value)">
            ${crg_opcionesTenorCartera_G(s.tenor)}
            <option value="custom" ${s.tenor==='custom'?'selected':''}>✏️ Crear tenor propio…</option>
          </select>
          ${s.tenor === 'custom' ? crg_editorTenor(k) : ''}
        </div>
      </div>` : ''}
    </div>
    ${crg_panelResumen(k)}
  `;
  document.getElementById('crg_tabContent').innerHTML = html;
  crg_pintarResumen(k);
  if (k === 'smsc' || k === 'smsl') crg_pintarPrevTenor(k);
}

// Correos de los clientes de 'rows' (ya filtrados). Una entrada por correo:
// si el mismo correo lo tienen dos clientes, sale una vez (el primero).
function crg_correosDe(rows, s) {
  const porDoc = new Map();
  rows.forEach(r => { if (r.doc && !porDoc.has(r.doc)) porDoc.set(r.doc, r); });
  const sel = (s.nrosCorreo || []).map(Number);
  const out = [], vistos = new Set();
  porDoc.forEach((r, doc) => {
    (crg_CORREOS.get(doc) || []).forEach(c => {
      if (sel.length && !sel.includes(c.orden)) return;
      if (vistos.has(c.correo)) return;
      vistos.add(c.correo);
      out.push({ r, correo: c.correo, orden: c.orden, principal: c.principal });
    });
  });
  return out;
}

function crg_exportCorreos() {
  crg_readTabInputs(crg_CUR_TAB);
  const s = crg_CS.correos;
  const lista = crg_correosDe(crg_applyChannel(crg_applyGlobal(crg_ROWS), s), s);
  if (!lista.length) return alert('No hay correos para exportar con estos filtros.');
  // Formato de carga (Analista 2026-11-12): Cartera_id, Campana_id, Documento (del cliente), Correo.
  // Ids de la base si los trae; si no, los mismos de Cartera_G que usa el SMS.
  const data = lista.map(c => ({
    Cartera_id: crg_getCol(c.r._raw, 'idCartera', 'Cartera_id', 'idcartera') || crg_SMS_CARTERA_ID,
    Campana_id: crg_getCol(c.r._raw, 'campana_id', 'Campana_id', 'CAMPANA_ID') || crg_SMS_CAMPANA_ID,
    Documento:  c.r.doc,
    Correo:     c.correo
  }));
  crg_triggerDownloadCSV('Estrategia_correos.csv', Papa.unparse(data));
  crg_triggerDownloadTXT('Resumen_correos.txt', crg_textoResumen('correos'));
}

function crg_toggleChPill(chKey, arrKey, val) {
  crg_readTabInputs(crg_CUR_TAB); // update text inputs before re-render
  const s = crg_CS[chKey];
  const sv = decodeURIComponent(String(val));
  const idx = s[arrKey].indexOf(sv);
  if (idx>=0) { s[arrKey].splice(idx,1); }
  else        { s[arrKey].push(sv); }
  crg_renderTabContent(); // Instant update
  crg_updateTopInfo();
}

function crg_updateTenor(k, val) {
  const antes = crg_CS[k].tenor;
  crg_CS[k].tenor = val;
  // Entrar o salir de 'Crear tenor propio' muestra/oculta el editor.
  if ((antes === 'custom') !== (val === 'custom')) { crg_renderTabContent(); return; }
  crg_pintarResumen(k);
}

function crg_resetCh(k) {
  const tc = crg_CS[k] ? crg_CS[k].tenorCustom : '';   // 'Limpiar filtros' no borra el tenor escrito
  crg_CS[k] = crg_defaultCS();
  crg_CS[k].tenorCustom = tc || '';
  crg_renderTabContent();
  crg_updateTopInfo();
}

// ═══════════════════════════════════════════
// EXPORTS
// ═══════════════════════════════════════════
const crg_TENORES_CARTERA_B = {
  "1": "{banco}: {nombre_deudor}, aún puedes regularizar tu deuda. Hazlo hoy y evita recargos. WhatsApp {nro_operador}.",
  "2": "Hoy es buen día para quedar al día. {nombre_deudor}, pago {banco} pendiente. Regulariza ahora o comunicate al {nro_operador}",
  "3": "{banco}: ¡Ultima oportunidad! A cierre de mes tenemos un descuento especial. Escríbenos al {nro_operador}.",
  "4": "{banco}: {nombre_deudor}, cancela tu deuda ahora mismo y aprovecha el descuento, valido solo hasta hoy. Escríbenos al {nro_operador}.",
  "5": "{banco}: {nombre_deudor}, RECORDATORIO para regularizar tu deuda pendiente esta quincena. Escríbenos hoy al {nro_operador}.",
  "6": "{banco}: ULTIMA OPORTUNIDAD. {nombre_deudor}, regulariza tu deuda ahora para mayores facilidades de pago. Escríbenos al {nro_operador}.",
  "7": "{nombre_deudor}, usa tu CTS y liquida tu deuda en {banco} con descuento especial. Escríbenos hoy al {nro_operador}.",
  "8": "{nombre_deudor}, aprovecha el abono de tu CTS para regularizar tu deuda en {banco} con un descuento especial. Escríbenos: {nro_operador}.",
  "9": "{banco}: {nombre_deudor}, tu deuda tiene un descuento de hasta {descuento}, valido solo este mes. Escríbenos al {nro_operador}.",
  "10": "Últimos días {banco}: {nombre_deudor}, tienes saldo pendiente. Regulariza hoy y evita gestión adicional. Comunicate al {nro_operador}",
  "11": "{banco}: {nombre_deudor}, regulariza hoy y ahorra un {descuento}%. Escribenos al {nro_operador}.",
  "12": "{nombre_deudor}, liquida tu cuenta en {banco}, ahorrate un {descuento}% sin recargos. Info al {nro_operador}.",
  "13": "{banco}: {nombre_deudor}, ahorra un {descuento}% pagando tu deuda hoy. Promocion valida en: {nro_operador}.",
  "14": "Hoy cierre {banco}. {nombre_deudor}, regulariza con un descuento ÚNICO válido solo por este fin de mes. Evita recargos. WhatsApp: {nro_operador}",
  "15": "Última oportunidad, {nombre_deudor}. Aprovecha tu descuento ÚNICO por cierre en {banco}. Esta oferta expira terminando el día. Escríbenos: {nro_operador}",
  "16": "{banco}: {nombre_deudor}, estás a un paso de ponerte al día. Paga hoy y evita gestiones adicionales. Más info al {nro_operador}"
};
const crg_TENORES_OTROS = {
  "1": "{banco}: {nombre_deudor}, aún puedes regularizar tu deuda. Hazlo hoy y evita recargos. Llámanos al {nro_operador}.",
  "2": "Hoy es buen día para quedar al día. {nombre_deudor}, pago {banco} pendiente. Regulariza ahora o llámanos al {nro_operador}.",
  "3": "{banco}: ¡Ultima oportunidad! A cierre de mes tenemos un descuento especial. Llámanos al {nro_operador}.",
  "4": "{banco}: {nombre_deudor}, cancela tu deuda ahora mismo y aprovecha el descuento, valido solo hasta hoy. Llámanos al {nro_operador}.",
  "5": "{banco}: {nombre_deudor}, RECORDATORIO para regularizar tu deuda pendiente esta quincena. Llámanos hoy al {nro_operador}.",
  "6": "{banco}: ULTIMA OPORTUNIDAD. {nombre_deudor}, regulariza tu deuda ahora para mayores facilidades de pago. Llámanos al {nro_operador}.",
  "7": "{nombre_deudor}, usa tu CTS y liquida tu deuda en {banco} con descuento especial. Llámanos hoy al {nro_operador}.",
  "8": "{nombre_deudor}, aprovecha el abono de tu CTS para regularizar tu deuda en {banco} con un descuento especial. Llámanos al {nro_operador}.",
  "9": "{banco}: {nombre_deudor}, tu deuda tiene un descuento de hasta {descuento}, valido solo este mes. Llámanos al {nro_operador}.",
  "10": "Últimos días {banco}: {nombre_deudor}, tienes saldo pendiente. Regulariza hoy y evita gestión adicional. Comunicate al {nro_operador}",
  "11": "{banco}: {nombre_deudor}, regulariza hoy y ahorra un {descuento}%. Escribenos al {nro_operador}.",
  "12": "{nombre_deudor}, liquida tu cuenta en {banco}, ahorrate un {descuento}% sin recargos. Info al {nro_operador}.",
  "13": "{banco}: {nombre_deudor}, ahorra un {descuento}% pagando tu deuda hoy. Promocion valida en: {nro_operador}.",
  "14": "Hoy cierre {banco}. {nombre_deudor}, regulariza con un descuento ÚNICO válido solo por este fin de mes. Evita recargos. WhatsApp: {nro_operador}",
  "15": "Última oportunidad, {nombre_deudor}. Aprovecha tu descuento ÚNICO por cierre en {banco}. Esta oferta expira terminando el día. Escríbenos: {nro_operador}",
  "16": "{banco}: {nombre_deudor}, estás a un paso de ponerte al día. Paga hoy y evita gestiones adicionales. Más info al {nro_operador}"
};

function crg_generarMensaje(r, tenor_id, nro, key) {
  // Igual que gen_mensaje() de SMS_Cartera_G.py: tenor segun portafolio (Tardia /
  // Prejudicial) y canal (gestor de WhatsApp), con {nombre} {nro} {monto} {descuento}.
  const rw = r._raw;
  const plantilla = String(tenor_id) === 'custom'
    ? crg_tenorCustomDe(key)   // key = 'smsc' / 'smsl': cada pestaña tiene su texto
    : crg_tenorCartera_GDe(r.cartera, tenor_id, crg_GESTORES_WA.includes(r.operador));
  if (!plantilla) return '';   // portafolio sin tenor: la fila no sale

  const partes = String(crg_getCol(rw, 'Nombre', 'NombreDeudor') || '').trim().split(/\s+/);
  const nombre = partes[0] ? partes[0].charAt(0).toUpperCase() + partes[0].slice(1).toLowerCase() : 'Cliente';

  let msg = plantilla.replace(/\{nombre\}/g, nombre).replace(/\{nro\}/g, nro);
  // Si el tenor pide un dato que el cliente no tiene, el mensaje NO sale
  // (antes salia "S/ --"): mejor no mandar a mandar un mensaje incompleto.
  if (msg.includes('{monto}')) {
    const m = crg_montoCartera_G(r);
    if (!m) return '';
    msg = msg.replace(/\{monto\}/g, m);
  }
  if (msg.includes('{descuento}')) {
    const d = crg_descuentoCartera_G(rw);
    if (!d) return '';
    msg = msg.replace(/\{descuento\}/g, d);
  }
  return msg;
}

function crg_getIdCarteraFallback(rw) {
  // Cartera_G opera sobre un solo portafolio (CARTERA_E), a diferencia de CARTERA_B que
  // mezclaba varias carteras. Se deja el campo por compatibilidad con el
  // resto del código, pero normalmente no hace falta.
  let id = crg_getCol(rw, 'idCartera');
  if (id) return id;
  let port = String(crg_getCol(rw, 'portafolio') || '').toUpperCase();
  if (port.includes('CARTERA_E')) return 52;
  return '';
}

function crg_buildExportData(filtered, key) {
  if (key === 'smsc' || key === 'smsl') {
    crg_PLAN_SMS = crg_planSms(filtered, crg_CS[key]);
    const campo = key === 'smsc' ? 'Speech' : 'mensaje';
    return crg_buildExportDataBase(filtered, key).filter(x => String(x[campo] || '').trim() !== '');
  }
  return crg_buildExportDataBase(filtered, key);
}

function crg_buildExportDataBase(filtered, key) {
  if (key === 'man') {
    const manCS = crg_CS['man'];
    const est1 = manCS.estrategia1 || '';
    const est2 = manCS.estrategia2 || '';
    const est3 = manCS.estrategia3 || '';
    return filtered.map(r => {
      const rw = r._raw;
      return {
        'IDSOLICITUD': crg_getCol(rw, 'nrooperacion') ?? '',
        'IDCREDITO': crg_getCol(rw, 'operacion') ?? '',
        'ESTADO_CREDITO': '',
        'PORTAFOLIO': '',
        'CONDICION': '',
        'MONEDA': '',
        'CAPITAL': '',
        'DEUDA_MES_ACTUAL': '',
        'MONTO_RECAUDADO': '',
        'MONTO_POR_RECAUDAR': '',
        'DEUDA_VENCIDA': '',
        'FECHA_VENCIMIENTO': '',
        'DIAS_MORA': '',
        'CUOTA': '',
        'NRO_CUOTA': '',
        'NRO_CUOTAS_MORA': '',
        'NRO_CUOTAS_PAGADAS': '',
        'PLAZO': '',
        'DESEMBOLSO': '',
        'FECHA_CREDITO': '',
        'BANCO': '',
        'NOMBRE_PROMOTOR': '',
        'FUENTE_DATO': '',
        'ULT_FECHA_PAGO_HISTORICO': '',
        'RUC_CENTRO_TRABAJO': '',
        'NOMBRE_CENTRO_TRABAJO': '',
        'SITUACION_LABORAL': '',
        'CARGO_LABORAL': '',
        'FECHA_PAGO_HABERES_MIN': '',
        'FECHA_PAGO_HABERES_MAX': '',
        'FLAG_FALLECIDO': '',
        'CAMPANA_LIQUIDACION': '',
        'DESC_CAMPANA': '',
        'NIVEL_REINCIDENCIA': '',
        'PRIORIDAD': '',
        'ESTRATEGIA_1': est1,
        'ESTRATEGIA_2': est2,
        'ESTRATEGIA_3': est3,
        'SEGMENTO_ID': '',
        'CAMPANA_LIQUIDACION_MEJORADA': '',
        'DESC_CAMPANA_MEJORADA': '',
        'TOKENIZACION': '',
        'CANAL_RESPONSABLE_DEBITO': '',
        'TARJETA': '',
        'FECHA_VENCIMIENTO_TARJETA': '',
        'MOTIVO_RECHAZO_TARJETA': '',
        'GESTOR_ID': crg_getCol(rw, 'gestor_id') ?? '',
        'ACTIVO': '',
        'RETIRADO': ''
      };
    });
  } else if (key === 'pred') {
    return filtered.map((r, idx) => {
      const rw = r._raw;
      return {
        'Numero': crg_getCol(rw, 'Numero') ?? '',
        'DOC': crg_getCol(rw, 'Documento') ?? '',
        'Cliente': crg_getCol(rw, 'NombreDeudor') ?? '',
        'idTelefono': idx + 1,
        'CAMPANA_ID': 20
      };
    });
  } else if (key === 'ivr') {
    return filtered.map(r => {
      const rw = r._raw;
      return {
        'Numero': crg_getCol(rw, 'Numero') ?? '',
        'Codigo': crg_getCol(rw, 'idObligacion') ?? '',
        'Cliente': crg_getCol(rw, 'Documento') ?? ''
      };
    });
  } else if (key === 'smsc') {
    // Formato CRM_SISTEMA / Proveedor_Sms1 (opcion 1 de SMS_Cartera_G.py)
    return filtered.map(r => {
      const rw = r._raw;
      const tenor_id = crg_CS[key].tenor || '3';
      return {
        'Cartera_id': crg_SMS_CARTERA_ID,
        'Campana_id': crg_SMS_CAMPANA_ID,
        'Documento': crg_getCol(rw, 'Documento') ?? '',
        'Telefono': String(crg_getCol(rw, 'Numero') ?? '').replace(/^51/, ''),
        'Speech': crg_generarMensaje(r, tenor_id, crg_nroDeFila(r, crg_CS[key], crg_PLAN_SMS), key)
      };
    });
  } else if (key === 'smsl') {
    // Formato PROVEEDOR_SMS2 (opcion 2 de SMS_Cartera_G.py)
    return filtered.map(r => {
      const rw = r._raw;
      const tenor_id = crg_CS[key].tenor || '3';
      let numStr = String(crg_getCol(rw, 'Numero') ?? '').replace(/^51/, '');
      let numVal = Number(numStr);
      return {
        'numero': isNaN(numVal) || numStr==='' ? numStr : numVal,
        'mensaje': crg_generarMensaje(r, tenor_id, crg_nroDeFila(r, crg_CS[key], crg_PLAN_SMS), key),
        'dni': crg_getCol(rw, 'Documento') ?? '',
        ' ': '',
        'portafolio': r.cartera
      };
    });
  } else if (key === 'gen') {
    return filtered.map(r => Object.assign({}, r._raw));
  } else {
    // otros canales exportan tal cual la base por ahora
    return filtered.map(r => Object.assign({}, r._raw));
  }
}

function crg_quitarDuplicados(arr, key) {
  if (key === 'gen') return arr; // En la pestaña general no quitamos duplicados
  const seen = new Set();
  return arr.filter(r => {
    const val = key === 'man' ? r.doc : r.tel;
    if (!val) return true;
    if (seen.has(val)) return false;
    seen.add(val);
    return true;
  });
}

// exacto = el nombre tal cual (nombre estándar de Predictivo, IVR y SMS, TAREA-078); si no, «(Cartera_G)» al final
function crg_triggerDownloadCSV(filename, text, exacto) {
  const blob = new Blob(["\uFEFF" + text], { type: 'text/csv;charset=utf-8;' }); // BOM for Excel
  const link = document.createElement("a");
  const url = URL.createObjectURL(blob);
  link.setAttribute("href", url);
  link.setAttribute("download", exacto ? filename : conCartera(filename, 'Cartera_G'));   // conCartera: main.js
  link.style.visibility = 'hidden';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

function crg_triggerDownloadExcel(filename, data, exacto) {
  const ws = XLSX.utils.json_to_sheet(data);
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, "Hoja1");
  XLSX.writeFile(wb, exacto ? filename : conCartera(filename, 'Cartera_G'));
}

function crg_buildEstrategiaHoyLineas(key) {
  const s = crg_CS[key];
  const ch = crg_CHS.find(c => c.key === key);
  const fechaTxt = (s.fechaDe || s.fechaA) ? `${s.fechaDe || '—'} a ${s.fechaA || '—'}` : 'Ninguna';
  const segTxt = s.segs.length ? s.segs.map(v => (v === '' || v === '0') ? 'Seg 0 (sin seg)' : v).join(', ') : 'Todos';
  const L = [];
  L.push(`${ch.name}:`);
  L.push('');
  L.push(`* Portafolio: ${crg_G.portafolios.length ? crg_G.portafolios.join(', ') : 'Todos'}`);
  L.push(`* Tipificación(MejorCodigo): ${s.cods.length ? s.cods.join(', ') : 'Todas'}`);
  L.push(`* Perfil de Pago: ${s.tipos.length ? s.tipos.join(', ') : 'Todos'}`);
  L.push(`* Plan Regulador: ${s.planes.length ? s.planes.join(', ') : 'Todos'}`);
  L.push(`* Exclusión por Fecha Última Gestión: ${fechaTxt}`);
  L.push(`* Rango de Capital: ${s.caps.length ? s.caps.join(', ') : 'Todos'}`);
  L.push(`* Rango de Cuota (Tardía): ${s.cuotas.length ? s.cuotas.join(', ') : 'Todos'}`);
  L.push(`* Nivel de Descuento: ${s.niveles.length ? s.niveles.join(', ') : 'Todos'}`);
  L.push(`* Segmento de Mora: ${segTxt}`);
  return L;
}

function crg_buildEstrategiaHoyTexto(keys) {
  // Mismo texto que el panel "Resumen de estrategia" de cada pestaña
  return keys.map(k => crg_textoResumen(k)).join('\n\n\n');
}

function crg_triggerDownloadTXT(filename, text, exacto) {
  const blob = new Blob(["\uFEFF" + text], { type: 'text/plain;charset=utf-8;' });
  const link = document.createElement("a");
  const url = URL.createObjectURL(blob);
  link.setAttribute("href", url);
  link.setAttribute("download", exacto ? filename : conCartera(filename, 'Cartera_G'));   // conCartera: main.js
  link.style.visibility = 'hidden';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

function crg_exportConsolidados(key) {
  crg_readTabInputs(crg_CUR_TAB);
  const ch = crg_CHS.find(c=>c.key===key);
  const base = crg_applyGlobal(crg_ROWS);
  const filtered = crg_applyChannel(base, crg_CS[key]);
  if(filtered.length === 0) return alert('No hay datos para exportar.');
  
  const seenDoc = new Set();
  const deduped = filtered.filter(r => {
    if (!r.doc) return true;
    if (seenDoc.has(r.doc)) return false;
    seenDoc.add(r.doc);
    return true;
  });
  if(deduped.length === 0) return alert('No hay datos para exportar tras quitar duplicados.');
  
  const data = deduped.map(r => {
    const rw = r._raw;
    return {
      'id_Cartera': crg_getCol(rw, 'idCartera') ?? '',
      'id_Campana': crg_getCol(rw, 'campana_id') ?? '',
      'Documento': crg_getCol(rw, 'Documento') ?? '',
      'Nombre Estrategia': '',
      'Asesor': crg_getCol(rw, 'gestor_id') ?? '',
      'Fecha Inicio': '',
      'Fecha Fin': ''
    };
  });
  crg_triggerDownloadExcel(`Consolidados_${ch.key}.xlsx`, data);
  crg_triggerDownloadTXT(`Resumen_Consolidados_${ch.key}.txt`, crg_buildEstrategiaHoyTexto([key]));
}

function crg_exportChExcel(key) {
  crg_readTabInputs(crg_CUR_TAB);
  const base = crg_applyGlobal(crg_ROWS);
  const filtered = crg_applyChannel(base, crg_CS[key]);
  if(filtered.length === 0) return alert('No hay datos para exportar.');

  const deduped = crg_quitarDuplicados(filtered, key);
  if(deduped.length === 0) return alert('No hay datos para exportar tras quitar duplicados.');

  // Trae TODAS las columnas de la base (incluye Plazo, ratio_cumplimiento_ciclo,
  // antiguedad_estancamiento y cualquier columna nueva que traiga el CSV).
  const data = crg_buildExportData(deduped, key);

  // .xlsx guarda cada celda con su tipo real (texto vs número), así que los
  // documentos con ceros a la izquierda (ej. "01234567") no se pierden al
  // abrir el archivo en Excel — a diferencia del CSV, que Excel reinterpreta.
  crg_triggerDownloadExcel(`General_Todo_${new Date().toISOString().slice(0,10)}.xlsx`, data);
  crg_triggerDownloadTXT(`Resumen_${key}.txt`, crg_buildEstrategiaHoyTexto([key]));
}

// TAREA-078 ronda 4 (Analista 2026-11-06: «si», la misma ventanita que en el dashboard principal): en Predictivo, IVR y SMS el nombre
// del archivo sale en una ventanita al exportar (abrirNombreStd de main.js); General y Manual exportan directo.
function crg_exportCh(key) {
  crg_readTabInputs(crg_CUR_TAB);
  if (CODIGO_HT[key]) { abrirNombreStd('crg_' + key, () => crg_exportChDirecto(key)); return; }
  crg_exportChDirecto(key);
}

function crg_exportChDirecto(key) {
  crg_readTabInputs(crg_CUR_TAB);
  const ch = crg_CHS.find(c=>c.key===key);
  const base = crg_applyGlobal(crg_ROWS);
  const filtered = crg_applyChannel(base, crg_CS[key]);
  if(filtered.length === 0) return alert('No hay datos para exportar.');
  
  const deduped = crg_quitarDuplicados(filtered, key);
  if(deduped.length === 0) return alert('No hay datos para exportar tras quitar duplicados.');

  const errTenor = crg_errorTenorCustom(key);
  if (errTenor) return alert(errTenor);
  
  const data = crg_buildExportData(deduped, key);
  if ((key === 'smsc' || key === 'smsl') && data.length === 0)
    return alert('Ningún cliente tiene todos los datos que pide el tenor (por ejemplo {monto} o {descuento} vacíos). Revisa el tenor.');
  // Predictivo, IVR y SMS: nombre estándar (TAREA-078), tal cual
  const std = CODIGO_HT[key] ? nombreArchivoStd('crg_' + key) : '';
  if (key === 'smsl') {
    crg_triggerDownloadExcel(std ? `${std}.xlsx` : `Estrategia_${ch.key}.xlsx`, data, !!std);
  } else {
    const csv = Papa.unparse(data);
    crg_triggerDownloadCSV(std ? `${std}.csv` : `Estrategia_${ch.key}.csv`, csv, !!std);
  }
  crg_triggerDownloadTXT(std ? `Resumen_${std}.txt` : `Resumen_${ch.key}.txt`, crg_buildEstrategiaHoyTexto([key]), !!std);
}

function crg_exportAll() {
  crg_readTabInputs(crg_CUR_TAB);
  const base = crg_applyGlobal(crg_ROWS);
  if(base.length === 0) return alert('La base global esta vacia.');
  
  let hasData = false;
  const keysExportados = [];
  crg_CHS.forEach(ch => {
    const filtered = crg_applyChannel(base, crg_CS[ch.key]);
    if (filtered.length > 0) {
      const deduped = crg_quitarDuplicados(filtered, ch.key);
      const errTenor = crg_errorTenorCustom(ch.key);
      if (errTenor) { alert(`${ch.name}: ${errTenor} No se exportó esa pestaña.`); return; }
      if (deduped.length > 0) {
        hasData = true;
        const data = crg_buildExportData(deduped, ch.key);
        const std = CODIGO_HT[ch.key] ? nombreArchivoStd('crg_' + ch.key) : '';   // TAREA-078
        if (ch.key === 'smsl') {
          crg_triggerDownloadExcel(std ? `${std}.xlsx` : `Estrategia_${ch.key}.xlsx`, data, !!std);
        } else {
          const csv = Papa.unparse(data);
          crg_triggerDownloadCSV(std ? `${std}.csv` : `Estrategia_${ch.key}.csv`, csv, !!std);
        }
        keysExportados.push(ch.key);
      }
    }
  });
  if (!hasData) return alert('Ninguna pestaña tiene datos con los filtros actuales.');
  crg_triggerDownloadTXT('Estrategia_de_Hoy.txt', crg_buildEstrategiaHoyTexto(keysExportados));
}


// ═══════════════════════════════════════════
// SMS: ASESORAS, NÚMERO DEL MENSAJE Y TENORES CARTERA_G
// ═══════════════════════════════════════════
// Numero por defecto (Asesora_Principal). Se usa con "Asesora_Principal para todos", para las asesoras
// sin numero configurado y para clientes sin asesora cuando no queda ninguna marcada.
// TAREA-089: los números vienen de asesoras_sms.json (servidor, /config_sms), no del código.
let crg_NRO_ASESORA_PRINCIPAL = '';

// Gestor_id -> asesora de Cartera_G ("cartera_g_asesoras" de asesoras_sms.json). 'nro' es el numero
// que va en el {nro} del SMS. 'nombre' vacio = se toma de la columna Asesor del CSV (o
// "Gestor <id>"). Un gestor que no este aqui sale con el de Asesora_Principal.
// Analista 2026-11-19: Cartera_G pasa a Asesor_17 (195) y Asesor_18 (206). Antes: 28, 17,
// 127 (Asesor_14) y 108 (Asesor_13).
let crg_ASESORAS_CARTERA_G = {};
fetch('/config_sms').then(r => r.json()).then(d => {
  crg_NRO_ASESORA_PRINCIPAL = d.nro_asesora_principal || '';
  crg_ASESORAS_CARTERA_G = d.cartera_g_asesoras || {};
}).catch(() => {});

// Gestores que mandan por WhatsApp: usan la variante WA del tenor ("Escríbenos" en vez de "Llámanos")
const crg_GESTORES_WA = ['35'];

// Export SMS corto (formato CRM_SISTEMA / Proveedor_Sms1): ids fijos, como en SMS_Cartera_G.py
const crg_SMS_CARTERA_ID = 31;
const crg_SMS_CAMPANA_ID = 760;

// Tenores de SMS_Cartera_G.py. El mismo numero de tenor se aplica a los dos portafolios:
// Tardia cobra por cuota ({monto} = cuota) y Prejudicial por capital con descuento
// ({monto} = monto_campania, {descuento} = desc_campania).
const crg_TENORES_TARDIA_SMS = {
  '1': 'CARTERA_G: Hola {nombre}, te recordamos tu compromiso de pago acordado. Aun estás a tiempo. Escribenos ahora al {nro}.',
  '2': 'CARTERA_G: {nombre}, es cierre de mes y mantiene cuotas pendientes con nosotros. Escribenos ahora al {nro}.',
  '3': 'CARTERA_G: {nombre}, intentamos contactar con usted sobre sus cuotas vencidas con nosotros. Estamos atentos. Escribenos ahora al {nro}.',
  '4': 'CARTERA_G: {nombre}, te recordamos que tienes un acuerdo de pago vigente con nosotros. Escribenos al {nro}.',
  '5': 'CARTERA_G: {nombre}, aprovecha tu quincena para pagar tu cuota de S/ {monto}. Llámanos al {nro}.',
};
const crg_TENORES_TARDIA_WA = { ...crg_TENORES_TARDIA_SMS,
  '5': 'CARTERA_G: {nombre}, aprovecha tu quincena para pagar tu cuota de S/ {monto}. Escríbenos al {nro}.',
};
const crg_TENORES_PREJ_SMS = {
  '1': 'CARTERA_G: {nombre}, accede a un {descuento} de descuento para cancelar tu deuda y aprovechar este fin de mes. Escribenos al {nro}.',
  '2': 'CARTERA_G: {nombre}, te recordamos que tienes un acuerdo de pago vigente con nosotros. Escribenos al {nro}.',
  '3': 'CARTERA_G: {nombre}, comuniquese ahora con nosotros. Aproveche este fin de mes para liquidar su deuda. Escribenos al {nro}.',
  '4': 'CARTERA_G: Hola {nombre}, te recordamos tu compromiso de pago acordado. Aun estás a tiempo. Escribenos ahora al {nro}.',
  '5': 'CARTERA_G: {nombre}, OFERTA EXCLUSIVA — regulariza tu deuda por S/ {monto} este mes. Llámanos al {nro}.',
};
const crg_TENORES_PREJ_WA = { ...crg_TENORES_PREJ_SMS,
  '5': 'CARTERA_G: {nombre}, OFERTA EXCLUSIVA — regulariza tu deuda por S/ {monto} este mes. Escríbenos al {nro}.',
};

let crg_PLAN_SMS = null;   // reparto calculado en el ultimo export SMS

function crg_tenorCartera_GDe(portafolio, tenor_id, esWa) {
  const p = String(portafolio || '').toUpperCase();
  let set = null;
  if (p.includes('PREJ')) set = esWa ? crg_TENORES_PREJ_WA : crg_TENORES_PREJ_SMS;
  else if (p.includes('TARD')) set = esWa ? crg_TENORES_TARDIA_WA : crg_TENORES_TARDIA_SMS;
  if (!set) return '';
  return set[String(tenor_id)] || set['1'];
}

function crg_opcionesTenorCartera_G(sel) {
  const corto = s => s.replace(/^CARTERA_G:\s*(Hola\s*)?\{nombre\},?\s*/, '').slice(0, 60);
  return Object.keys(crg_TENORES_TARDIA_SMS).map(id =>
    `<option value="${id}" ${String(sel) === id ? 'selected' : ''}>Tenor ${id} — Tardía: ${crg_esc(corto(crg_TENORES_TARDIA_SMS[id]))}… | Prejudicial: ${crg_esc(corto(crg_TENORES_PREJ_SMS[id]))}…</option>`
  ).join('');
}

// {monto}: Tardia = cuota ; Prejudicial = monto_campania. '' si no hay monto.
function crg_montoCartera_G(r) {
  const col = /PREJ/i.test(r.cartera) ? ['monto_campania', 'Monto_Campania'] : ['cuota', 'Cuota'];
  const v = Number(String(crg_getCol(r._raw, ...col) ?? '').replace(/,/g, ''));
  return isFinite(v) && v > 0 ? v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '';
}

// {descuento}: desc_campania 0.6 -> '60%' ; 60 -> '60%' ; otro texto tal cual ; vacio -> ''
function crg_descuentoCartera_G(rw) {
  const raw = String(crg_getCol(rw, 'desc_campania', 'Desc_Campania') ?? '').trim();
  if (!raw || raw.toLowerCase() === 'nan') return '';
  const v = Number(raw);
  if (!isNaN(v)) return v <= 0 ? '' : (v <= 1 ? `${Math.trunc(v * 100)}%` : `${Math.trunc(v)}%`);
  return raw;
}

function crg_infoAsesora(id, nomCsv) {
  const cfg = crg_ASESORAS_CARTERA_G[id] || {};
  const tit = v => String(v || '').toLowerCase().replace(/(^|\s)\S/g, c => c.toUpperCase());   // MARIA -> Maria
  return { id, nombre: cfg.nombre || tit(nomCsv) || `Gestor ${id}`, nro: String(cfg.nro || '').trim() };
}

// Asesoras de las filas de la pestaña (ANTES de quitar las desmarcadas) con sus clientes
function crg_asesorasDe(rows) {
  const m = new Map(), bolsa = new Set();
  rows.forEach(r => {
    if (!r.operador) { if (r.doc) bolsa.add(r.doc); return; }
    if (!m.has(r.operador)) m.set(r.operador, { ...crg_infoAsesora(r.operador, r.asesorNom), docs: new Set() });
    const a = m.get(r.operador);
    if (a.nombre === `Gestor ${a.id}` && r.asesorNom) a.nombre = crg_infoAsesora(a.id, r.asesorNom).nombre;
    if (r.doc) a.docs.add(r.doc);
  });
  const lista = [...m.values()].sort((a, b) => a.nombre.localeCompare(b.nombre) || a.id.localeCompare(b.id));
  return { lista, bolsa };
}

// Reparto: que numero lleva cada cliente
function crg_planSms(rows, s) {
  const on = crg_asesorasDe(rows).lista.filter(a => !s.smsOff.includes(a.id) && a.nro);
  return { modo: s.nroModo, nrosBolsa: on.map(a => a.nro) };
}

function crg_hashTxt(t) { let h = 0; for (const c of String(t)) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; }

function crg_nroDeFila(r, s, plan) {
  if (s.nroModo === 'asesora_principal') return crg_NRO_ASESORA_PRINCIPAL;
  if (r.operador) return crg_infoAsesora(r.operador, r.asesorNom).nro || crg_NRO_ASESORA_PRINCIPAL;
  // Cliente sin asesora: se reparte por DNI entre las asesoras marcadas con numero
  const nros = (plan && plan.nrosBolsa) || [];
  return nros.length ? nros[crg_hashTxt(r.doc) % nros.length] : crg_NRO_ASESORA_PRINCIPAL;
}

function crg_htmlAsesorasSms(k, base) {
  const s = crg_CS[k];
  const todas = crg_applyChannel(base, { ...s, smsOff: [] });
  const { lista, bolsa } = crg_asesorasDe(todas);
  const asesora_principal = s.nroModo === 'asesora_principal';

  const items = lista.map(a => {
    const on = !s.smsOff.includes(a.id);
    const nroTxt = asesora_principal ? '' : (a.nro ? a.nro : 'sin número → Asesora_Principal');
    return `
      <label class="gest-it${on ? ' on' : ''}">
        <input type="checkbox" ${on ? 'checked' : ''} onchange="crg_toggleAsesoraSms('${k}','${crg_esc(a.id)}',this.checked)"/>
        <span class="gest-nom">${crg_esc(a.nombre)}</span>
        <span class="gest-id">${crg_esc(a.id)}${nroTxt ? ' · ' + crg_esc(nroTxt) : ''}</span>
        <span class="gest-cnt">${crg_fmt(a.docs.size)} clientes</span>
      </label>`;
  }).join('');

  const off = lista.filter(a => s.smsOff.includes(a.id));
  const quitados = off.reduce((t, a) => t + a.docs.size, 0);
  const pill = (modo, txt) => `<label class="pill${s.nroModo === modo ? ' on' : ''}" onclick="crg_setNroModo('${k}','${modo}')"><span class="pdot" style="background:var(--ac)"></span>${txt}</label>`;

  let pie = off.length
    ? `No se envía a ${crg_fmt(quitados)} clientes de ${off.map(a => crg_esc(a.nombre)).join(', ')}.`
    : 'Se envía a los clientes de todas las asesoras.';
  if (bolsa.size) pie += asesora_principal ? ` ${crg_fmt(bolsa.size)} clientes sin asesora también van con Asesora_Principal.`
                               : ` ${crg_fmt(bolsa.size)} clientes sin asesora se reparten entre las marcadas (o Asesora_Principal si no hay ninguna con número).`;

  return `
    <div class="blk">
      <div class="blktit">Asesoras para el SMS</div>
      <div class="gest-acc">
        <button class="bsm" onclick="crg_asesorasTodas('${k}', true)">Marcar todas</button>
        <button class="bsm" onclick="crg_asesorasTodas('${k}', false)">Desmarcar todas</button>
      </div>
      <div class="gest-grid">${items || '<span class="fhint">No hay asesoras en estos clientes.</span>'}</div>
      <div class="frow" style="margin-top:10px">
        <span class="flb">Número que va en el mensaje ({nro})</span>
        <div class="pills">${pill('asesoras', 'Repartir: el de cada asesora')}${pill('asesora_principal', `Asesora_Principal · ${crg_NRO_ASESORA_PRINCIPAL}`)}</div>
      </div>
      <div class="fhint">${pie} Si una asesora no vino, desmárcala: sus clientes no reciben SMS.</div>
    </div>`;
}

function crg_toggleAsesoraSms(k, id, on) {
  crg_readTabInputs(crg_CUR_TAB);
  const off = crg_CS[k].smsOff, i = off.indexOf(id);
  if (on && i >= 0) off.splice(i, 1);
  if (!on && i < 0) off.push(id);
  crg_renderTabContent(); crg_updateTopInfo();
}

function crg_asesorasTodas(k, on) {
  crg_readTabInputs(crg_CUR_TAB);
  crg_CS[k].smsOff = on ? [] : crg_asesorasDe(crg_applyChannel(crg_applyGlobal(crg_ROWS), { ...crg_CS[k], smsOff: [] })).lista.map(a => a.id);
  crg_renderTabContent(); crg_updateTopInfo();
}

function crg_setNroModo(k, modo) {
  crg_readTabInputs(crg_CUR_TAB);
  crg_CS[k].nroModo = modo;
  crg_renderTabContent();
}

// ═══════════════════════════════════════════
// RESUMEN DE ESTRATEGIA (pantalla, copiar y .txt de cada export)
// ═══════════════════════════════════════════
const crg_RES_HORA = {};   // hora de envio por pestaña SMS (no se borra con "Limpiar filtros")
const crg_resHora = k => (crg_RES_HORA[k] !== undefined ? crg_RES_HORA[k] : '11:30 am');

// '3. TARDIA' -> 'Tardía' ; '4. PREJUDICIAL' -> 'Prejudicial'
function crg_portafolioTxt(p) {
  const t = String(p || '').replace(/^\s*\d+\s*\.\s*/, '').trim().toLowerCase();
  if (!t) return '';
  if (t === 'tardia') return 'Tardía';
  return t.charAt(0).toUpperCase() + t.slice(1);
}

function crg_portafoliosEnJuego(rows) {
  if (crg_G.portafolios.length) return [...crg_G.portafolios].sort();
  return [...new Set(rows.map(r => r.cartera).filter(Boolean))].sort();
}

function crg_textoTenor(k, portafolio) {
  if (crg_CS[k].tenor === 'custom') return crg_tenorCustomDe(k);
  return crg_tenorCartera_GDe(portafolio, crg_CS[k].tenor || '3', false);
}

function crg_textoResumen(k) {
  const s = crg_CS[k];
  const rows = crg_applyChannel(crg_applyGlobal(crg_ROWS), s);
  const ports = crg_portafoliosEnJuego(rows);
  const lst = arr => arr.join(', ');
  const mec = v => v === '' ? 'Sin gestión' : v;
  const L = [];

  if (k === 'smsc' || k === 'smsl') {
    const h = new Date().getHours();
    const saludo = h < 12 ? 'Buenos días' : (h < 19 ? 'Buenas tardes' : 'Buenas noches');
    
    L.push(`${saludo} equipo, se creó la siguiente estrategia:`);
    L.push(k === 'smsc' ? `📌 Se enviarán → SMS corto (${crg_resHora(k).trim()})` : `📌 Se enviarán → SMS largo (${crg_resHora(k).trim()})`);
    L.push(`- 👥 Deudores: Todos`);

    let pl = crg_textoTenor(k, ports[0] || '');
    if (pl) {
        pl = pl.replace(/\{banco\}/gi, 'Cartera_G');
        L.push(`- 💬 Tenor: "${pl}"`);
    }

    // Filtros añadidos para SMS (versión de Analista, 5-nov)
    if (s.tipos.length) L.push(`- 🔎 Perfil de pago: ${lst(s.tipos)}`);
    if (ports.some(p => /TARD/i.test(p)) && s.cuotas.length) L.push(`- 💰 Rango de cuota: ${lst(s.cuotas)}`);
    if (s.caps.length) L.push(`- 💰 Rango de capital: ${lst(s.caps)}`);

    const { lista, bolsa } = crg_asesorasDe(rows);
    const on = lista.filter(a => !s.smsOff.includes(a.id));

    if (on.length > 0 || bolsa.size > 0) {
      L.push('');
      L.push('📱 Operadores:');

      const onCount = on.length || 1;
      const bolsaCliPerOp = Math.floor(bolsa.size / onCount);
      let bolsaCliRem = bolsa.size % onCount;

      let rowsAsig = {};
      on.forEach(a => rowsAsig[a.id] = 0);
      let rowsBolsa = 0;
      rows.forEach(r => {
         if (r.operador && rowsAsig[r.operador] !== undefined) {
             rowsAsig[r.operador]++;
         } else {
             rowsBolsa++;
         }
      });

      const bolsaMsjPerOp = Math.floor(rowsBolsa / onCount);
      let bolsaMsjRem = rowsBolsa % onCount;

      let totClientes = 0;
      let totMsjs = 0;
      let opsFinal = [];

      if (on.length > 0) {
          on.forEach(a => {
              let bCli = bolsaCliPerOp + (bolsaCliRem > 0 ? 1 : 0);
              if (bolsaCliRem > 0) bolsaCliRem--;
              let cli = a.docs.size + bCli;

              let bMsj = bolsaMsjPerOp + (bolsaMsjRem > 0 ? 1 : 0);
              if (bolsaMsjRem > 0) bolsaMsjRem--;
              let msj = rowsAsig[a.id] + bMsj;

              totClientes += cli;
              totMsjs += msj;
              opsFinal.push({
                  nombre: a.nombre,
                  nro: s.nroModo === 'asesora_principal' ? crg_NRO_ASESORA_PRINCIPAL : (a.nro || crg_NRO_ASESORA_PRINCIPAL),
                  clientes: cli, msjs: msj, asignados: a.docs.size, bolsa: bCli
              });
          });
      } else {
          totClientes = bolsa.size;
          totMsjs = rowsBolsa;
          opsFinal.push({
              nombre: 'Asesora_Principal',
              nro: crg_NRO_ASESORA_PRINCIPAL,
              clientes: totClientes, msjs: totMsjs, asignados: 0, bolsa: totClientes
          });
      }

      opsFinal.forEach(op => {
          let pct = totClientes > 0 ? Math.round((op.clientes / totClientes) * 100) : 0;
          L.push(`- ${op.nombre} - ${op.nro}: ${crg_fmt(op.clientes)} clientes · ${crg_fmt(op.msjs)} SMS`);
          L.push(`   ↳ ${crg_fmt(op.asignados)} asignados + ${crg_fmt(op.bolsa)} de la bolsa`);
      });
      L.push(`- Total: ${crg_fmt(totClientes)} clientes · ${crg_fmt(totMsjs)} SMS`);
    }
    return L.join('\n');
  }

  if (k === 'correos') {
    const h = new Date().getHours();
    const saludo = h < 12 ? 'Buenos días' : (h < 19 ? 'Buenas tardes' : 'Buenas noches');
    const corr = crg_correosDe(rows, s);
    const hora = crg_resHora(k).trim();
    L.push(`${saludo} equipo, se creó la siguiente estrategia:`);
    L.push(`📌 Se enviarán → Correos${hora ? ` (${hora})` : ''}`);
    L.push(`- 👥 Deudores: Todos`);
    if (crg_G.portafolios.length) L.push(`- 🗂️ Portafolio: ${lst(ports.map(crg_portafolioTxt))}`);
    if (s.estadosPago.length) L.push(`- 💳 Estado de pago: ${lst(s.estadosPago)}`);
    if (s.tipos.length) L.push(`- 🔎 Perfil de pago: ${lst(s.tipos)}`);
    if (s.mecs.length) L.push(`- 📞 Estado contacto: ${lst(s.mecs.map(mec))}`);
    if (s.segs.length) L.push(`- 📅 Segmento de mora: ${lst(s.segs)}`);
    if (s.caps.length) L.push(`- 💰 Rango de capital: ${lst(s.caps)}`);
    if (ports.some(p => /TARD/i.test(p)) && s.cuotas.length) L.push(`- 💰 Rango de cuota: ${lst(s.cuotas)}`);
    if (s.nrosCorreo.length) L.push(`- 📨 Nº de correo: ${lst(s.nrosCorreo)} (1 = el más reciente del cliente)`);
    L.push(`- 📧 Total: ${crg_fmt(new Set(corr.map(c => c.r.doc)).size)} clientes · ${crg_fmt(corr.length)} correos`);
    return L.join('\n');
  }

  // Fallback no SMS (Predictivo, manual, etc.)
  const titulo = { man: '*Estrategia manual*', gen: '*Base general*', pred: '*Predictivo*', ivr: '*IVR*' }[k] || `*${k}*`;
  L.push(titulo, '');
  if (k === 'man') {
    const est = [s.estrategia1, s.estrategia2, s.estrategia3].map(x => String(x || '').trim()).filter(Boolean);
    L.push(`Estrategia: ${est.length ? est.join(' / ') : '(sin nombre)'}`);
  }
  if (s.tipos.length) L.push(`Perfil de pago: ${lst(s.tipos)}`);
  L.push(`Mejor estado contacto: ${s.mecs.length ? lst(s.mecs.map(mec)) : 'Todos'}`);
  if (ports.some(p => /TARD/i.test(p)) && s.cuotas.length) L.push(`Rango de cuota: ${lst(s.cuotas)}`);
  if (s.caps.length) L.push(`Rango de capital: ${lst(s.caps)}`);
  L.push(`Segmento de mora: ${s.segs.length ? lst(s.segs) : 'Todos'}`);
  return L.join('\n');
}

function crg_panelResumen(k) {
  const sms = (k === 'smsc' || k === 'smsl') || k === 'correos';   // SMS y Correos llevan hora de envío
  return `
    <div class="blk res-blk">
      <div class="blktit">📝 Resumen de estrategia</div>
      ${sms ? `<div class="res-opc"><label class="res-hora">Hora de envío
        <input class="inp inpsm" id="crg_i_rh_${k}" value="${crg_esc(crg_resHora(k))}" oninput="crg_setResHora('${k}', this.value)"/></label></div>` : ''}
      <pre class="res-pre" id="crg_resTxt"></pre>
      <div class="res-btns">
        <button class="brst" onclick="crg_copiarResumen('${k}', event)">📋 Copiar</button>
        <button class="brst" onclick="crg_bajarResumen('${k}')">⬇️ Descargar .txt</button>
      </div>
    </div>`;
}

function crg_pintarResumen(k) {
  const el = document.getElementById('crg_resTxt');
  if (el && k === crg_CUR_TAB) el.textContent = crg_textoResumen(k);
}

function crg_setResHora(k, val) { crg_RES_HORA[k] = val; crg_pintarResumen(k); }

async function crg_copiarResumen(k, ev) {
  const texto = crg_textoResumen(k), btn = ev && ev.target, txt = btn ? btn.innerHTML : '';
  try { await navigator.clipboard.writeText(texto); }
  catch (e) {
    const ta = document.createElement('textarea'); ta.value = texto; document.body.appendChild(ta);
    ta.select(); document.execCommand('copy'); document.body.removeChild(ta);
  }
  if (btn) { btn.innerHTML = '✅ Copiado'; setTimeout(() => { btn.innerHTML = txt; }, 1500); }
}

function crg_bajarResumen(k) {
  const std = CODIGO_HT[k] ? nombreArchivoStd('crg_' + k) : '';   // TAREA-078: mismo nombre que la estrategia
  if (std) return crg_triggerDownloadTXT(`Resumen_${std}.txt`, crg_textoResumen(k), true);
  crg_triggerDownloadTXT(`Resumen_${k}_${new Date().toISOString().slice(0,10)}.txt`, crg_textoResumen(k));
}

// =============================================================================
// EDITOR DE TENOR PROPIO (Cartera_G, SMS corto / largo)
// Igual que el del dashboard normal (main.js), pero con los campos de los tenores
// de Cartera_G. Los campos NO estan escritos a mano: salen de crg_TENORES_* (si un
// tenor nuevo usa un campo que crg_generarMensaje() sabe llenar, aparece solo).
// El mismo texto va a Tardía y a Prejudicial. Si a un cliente le falta un dato
// que pide el tenor ({monto}, {descuento}), su mensaje no sale.
// =============================================================================

const crg_CAMPO_TENOR = {
  nombre:    { lbl: 'Nombre deudor', ej: 'Analista_C',      hint: 'Primer nombre del cliente' },
  nro:       { lbl: 'Nº asesora',    ej: null,        hint: 'Número de la asesora del cliente (Asesoras para el SMS)' },
  monto:     { lbl: 'Monto',         ej: '350.00',    hint: 'Tardía: la cuota. Prejudicial: monto_campania. Escribe la moneda delante: S/ {monto}' },
  descuento: { lbl: 'Descuento %',   ej: '60%',       hint: 'desc_campania, ya trae el %: no escribas % después' },
};
const crg_TENOR_CUSTOM_MAX = 480;

function crg_camposTenor() {
  const set = new Set();
  [crg_TENORES_TARDIA_SMS, crg_TENORES_TARDIA_WA, crg_TENORES_PREJ_SMS, crg_TENORES_PREJ_WA].forEach(t =>
    Object.values(t).forEach(pl => [...pl.matchAll(/\{([a-zA-Z_]+)\}/g)].forEach(m => set.add(m[1]))));
  const orden = Object.keys(crg_CAMPO_TENOR);
  const pos = c => { const i = orden.indexOf(c); return i < 0 ? 99 : i; };
  return [...set].sort((a, b) => pos(a) - pos(b));
}

function crg_tenorCustomDe(k) {
  return String((crg_CS[k] && crg_CS[k].tenorCustom) || '').replace(/\s+/g, ' ').trim();
}

// '' si el tenor propio esta bien (o la pestaña no usa tenor propio); si no, el error.
function crg_errorTenorCustom(k) {
  if ((k !== 'smsc' && k !== 'smsl') || crg_CS[k].tenor !== 'custom') return '';
  const t = crg_tenorCustomDe(k);
  if (!t) return 'Escribe el tenor propio (o elige uno de la lista).';
  if (t.length > crg_TENOR_CUSTOM_MAX) return `El tenor propio es muy largo (${t.length} caracteres; máximo ${crg_TENOR_CUSTOM_MAX}).`;
  const ok = new Set(crg_camposTenor());
  const malos = [...new Set([...t.matchAll(/\{([a-zA-Z_]+)\}/g)].map(m => m[1]))].filter(c => !ok.has(c));
  if (malos.length) return `El tenor propio usa campos que no existen: ${malos.map(c => `{${c}}`).join(', ')}. Usa solo: ${[...ok].map(c => `{${c}}`).join(', ')}.`;
  return '';
}

function crg_editorTenor(k) {
  const chips = crg_camposTenor().map(c => {
    const info = crg_CAMPO_TENOR[c] || { lbl: c, hint: '' };
    return `<span class="tc-chip" draggable="true" title="${crg_esc(info.hint || '')} — arrástralo al texto o haz clic"
              ondragstart="event.dataTransfer.setData('text/plain','{${c}}');event.dataTransfer.effectAllowed='copy'"
              onclick="crg_insertarCampo('${k}','${c}')">${crg_esc(info.lbl)} <code>{${c}}</code></span>`;
  }).join('');
  return `
          <div class="tc-box">
            <span class="flb" style="margin-top:12px">Campos (arrástralos al texto o haz clic)</span>
            <div class="tc-chips">${chips}</div>
            <textarea class="inp tc-txt" id="crg_tc_${k}" rows="3" maxlength="${crg_TENOR_CUSTOM_MAX}"
              placeholder="Ej: CARTERA_G: {nombre}, regulariza tu deuda por S/ {monto}. Escríbenos al {nro}."
              oninput="crg_setTenorCustom('${k}', this.value)" ondrop="crg_dropCampo(event,'${k}')">${crg_esc(crg_CS[k].tenorCustom || '')}</textarea>
            <div class="tc-prev" id="crg_tc_prev_${k}"></div>
          </div>`;
}

function crg_setTenorCustom(k, val) {
  crg_CS[k].tenorCustom = val;
  try { localStorage.setItem('crg_tenorCustom_' + k, val); } catch (e) {}
  crg_pintarPrevTenor(k);
  crg_pintarResumen(k);
}

function crg_insertarCampo(k, campo) {
  const ta = document.getElementById(`crg_tc_${k}`);
  if (!ta) return;
  const txt = `{${campo}}`;
  const ini = ta.selectionStart ?? ta.value.length, fin = ta.selectionEnd ?? ta.value.length;
  const antes = ta.value.slice(0, ini), despues = ta.value.slice(fin);
  const pre = (antes && !/\s$/.test(antes)) ? ' ' : '';
  ta.value = antes + pre + txt + despues;
  const pos = (antes + pre + txt).length;
  ta.focus();
  ta.setSelectionRange(pos, pos);
  crg_setTenorCustom(k, ta.value);
}

// Si el navegador no pego el campo al soltarlo, se pega donde esta el cursor.
function crg_dropCampo(ev, k) {
  const ta = ev.target, antes = ta.value;
  const txt = (ev.dataTransfer && ev.dataTransfer.getData('text/plain')) || '';
  setTimeout(() => {
    if (ta.value === antes && /^\{[a-zA-Z_]+\}$/.test(txt)) crg_insertarCampo(k, txt.slice(1, -1));
    else if (ta.value !== antes) crg_setTenorCustom(k, ta.value);
  }, 0);
}

function crg_pintarPrevTenor(k) {
  const el = document.getElementById(`crg_tc_prev_${k}`);
  if (!el || crg_CS[k].tenor !== 'custom') return;
  const txt = crg_tenorCustomDe(k);
  if (!txt) { el.innerHTML = `<span class="fhint">Escribe el mensaje. Aquí verás cómo le llega a un cliente.</span>`; return; }
  const disp = new Set(crg_camposTenor());
  const usados = [...new Set([...txt.matchAll(/\{([a-zA-Z_]+)\}/g)].map(m => m[1]))];
  const malos = usados.filter(c => !disp.has(c));
  let nroEj = crg_NRO_ASESORA_PRINCIPAL;
  try {
    const rows = crg_applyChannel(crg_applyGlobal(crg_ROWS), crg_CS[k]);
    const a = crg_asesorasDe(rows).lista.find(x => !crg_CS[k].smsOff.includes(x.id) && x.nro);
    if (a && crg_CS[k].nroModo !== 'asesora_principal') nroEj = a.nro;
  } catch (e) {}
  const ej = { nro: nroEj };
  const ejemplo = txt.replace(/\{([a-zA-Z_]+)\}/g, (m, c) =>
    disp.has(c) ? (ej[c] ?? (crg_CAMPO_TENOR[c] && crg_CAMPO_TENOR[c].ej) ?? m) : m);
  const n = ejemplo.length;
  const avisos = [];
  if (malos.length) avisos.push(`⚠️ Campos que no existen: ${malos.map(c => `{${crg_esc(c)}}`).join(', ')}. Corrígelos o el export no se genera.`);
  if (!usados.includes('nro')) avisos.push('ℹ️ El mensaje no lleva {nro}: el cliente no sabrá a qué número escribir.');
  if (usados.includes('monto')) avisos.push('ℹ️ {monto} es la cuota en Tardía y el monto_campania en Prejudicial; sin monto el cliente no recibe el SMS.');
  if (usados.includes('descuento')) avisos.push('ℹ️ Con {descuento} solo salen los clientes que tienen desc_campania.');
  if (k === 'smsc' && n > 160) avisos.push(`⚠️ El ejemplo tiene ${n} caracteres: pasa de 160 (un SMS corto). Con nombres largos puede ser más.`);
  el.innerHTML = `
    <span class="flb" style="margin-top:10px">Vista previa (datos de ejemplo) · ${n} caracteres</span>
    <div class="tc-ej">${crg_esc(ejemplo)}</div>
    ${avisos.map(a => `<div class="fhint tc-aviso">${a}</div>`).join('')}`;
}

// El tenor propio se recuerda en este navegador (por pestaña). Se llama cada vez
// que se crea crg_CS (al cargar una base) y al cargar el script.
function crg_cargarTenoresGuardados() {
  ['smsc', 'smsl'].forEach(k => {
    try { if (crg_CS[k]) crg_CS[k].tenorCustom = localStorage.getItem('crg_tenorCustom_' + k) || ''; } catch (e) {}
  });
}
crg_cargarTenoresGuardados();