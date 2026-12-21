let FILES_LOADED = { base: false, correos: false, alarmas: false, pagos: false };
let ARCHIVOS = [];   // TAREA-078 ronda 2: [{archivo, ok, filas, nota}] de la última carga (lo manda el servidor)
let G = { carteras:[], cosechas:[] };
let CS = {};
let CUR_TAB = 'gen';
let currentUniq = {};
let currentStats = {};

// Filtros de pildoras con paginas (ej. Producto). Cambia el numero para mostrar mas o menos por pagina.
const PILLS_POR_PAGINA = { productos: 7, plazos: 7, prioridades: 7, rangosMontoCamp: 8};
let PILL_PAGE = {};   // pagina actual por "canal:filtro", sobrevive al re-render
const fmt = n => Number(n||0).toLocaleString('es-PE');
const esc = s => String(s).replace(/&/g,'&amp;').replace(/'/g,'&#39;').replace(/"/g,'&quot;').replace(/</g,'&lt;').replace(/>/g,'&gt;');

const CHS = [
  { key:'gen',  name:'General (Todo)' },
  { key:'mans', name:'Manual_Crm_Sistema' },
  // Analista 2026-11-26: cambiamos de proveedor y ya no se usa IVR; Predictivo pasa a llamarse Predictivo/IVR
  // y la pestaña IVR deja de mostrarse (su código queda, por si vuelve).
  { key:'pred', name:'Predictivo/IVR' },
  { key:'smsc', name:'SMS corto' },
  { key:'smsl', name:'SMS largo' }
];

function defaultCS() {
  return { 
    tipos:[], planes:[], tipoCtos:[], mecs:[], ranks:[], res_ivr:[],
    anios:[], cods:[], caps:[], segs:[], operadores:[], cuadrantes:[], plazos:[], fechascompra:[], sueldos:[], productos:[],
    inbounds:[], nuevos:[], solicitudes:[], anios_enriq:[], prioridades:[], moras:[], rangosMora:[], rangosMontoCamp:[], dias_sin_gestion:[], cant_telefonos:[],
    ultCods:[],
    gestoresOff:[],   // Manual_Crm_Sistema: Gestor_id desmarcados en el checklist
    smsOff:[],        // SMS corto/largo: asesoras desmarcadas (Persona_id con la BD; su número sin BD). Sus clientes no reciben SMS
    nroModo:'asesoras', // SMS: 'asesoras' = numero de cada asesora | 'asesora_principal' = Asesora_Principal para todos
    fechaDe:'', fechaA:'', nroMin:'', nroMax:'',
    sueldoMin:'', sueldoMax:'', edadMin:'', edadMax:'', cantMin:'', cantMax:'', tenor:'1',
    topN:'',          // Top N clientes por score (TAREA-058): vacio = apagado
    quitarAlarmas:true, // TAREA-095: false = salen los clientes con alarma; solo se quitan los pagos
    tenorCustom:''    // SMS: texto del tenor propio (tenor === 'custom'). Ver EDITOR DE TENOR PROPIO.
  };
}

CHS.forEach(ch => { CS[ch.key] = defaultCS(); });
// El tenor propio se recuerda en este navegador (por pestaña) para no reescribirlo cada dia.
['smsc', 'smsl'].forEach(k => {
  try { if (CS[k]) CS[k].tenorCustom = localStorage.getItem('tenorCustom_' + k) || ''; } catch (e) {}
});
// Pestaña Correos (TAREA-039): solo aparece si la carpeta trae correos.csv. Usa otra
// base (una fila por obligación y correo) y solo los filtros de cliente.
const CH_CORREOS = { key:'correos', name:'Correos' };
CS[CH_CORREOS.key] = defaultCS();
const tabsVisibles = () => !FILES_LOADED.base ? [CH_CORREOS]
  : (FILES_LOADED.correos ? CHS.concat([CH_CORREOS]) : CHS);
const baseDe = k => (k === 'correos') ? 'correos' : 'telefonos';

function onfinput(e){loadFile(e.target.files)}

// Al abrir o recargar la pagina (F5) la pantalla queda vacia, pero el servidor
// seguia con la base y las exclusiones (Alarmas/Pagos) de la carga anterior.
// Se limpia tambien el servidor para que ambos empiecen igual.
// Si el servidor tiene una carga en curso (p. ej. se recargó la página a mitad), /reset no borra
// nada y responde 'ocupado': la página retoma el avance de esa carga (05-11-2026).
fetch('/reset', { method: 'POST' }).then(r => r.json())
  .then(d => { if (d.status === 'ocupado') retomarCarga(); }).catch(() => {});
checkPersonaStatus();   // TAREA-073: el estado de la BD se ve desde la pantalla de carga

// Hacer el drag & drop más robusto para que Firefox/Chrome no abran el archivo
// Prevenir globalmente para que no pase si el usuario falla la zona de drop
['dragenter', 'dragover', 'dragleave', 'drop'].forEach(evtName => {
  window.addEventListener(evtName, e => {
    e.preventDefault();
    e.stopPropagation();
  });
});

const dropZ = document.getElementById('dropZ');
dropZ.addEventListener('dragover', () => dropZ.classList.add('drag'));
dropZ.addEventListener('dragenter', () => dropZ.classList.add('drag'));
dropZ.addEventListener('dragleave', () => dropZ.classList.remove('drag'));
dropZ.addEventListener('drop', e => {
  dropZ.classList.remove('drag');
  loadFile(e.dataTransfer.files);
});

// Reconoce los archivos de Cartera_G (Cartera_G_telefonos_2.py) y los manda a su dashboard
const esArchivoCartera_G = nombre => /^cartera_g_/i.test(nombre || '');

function abrirCartera_G(archivos) {
  // Limpia lo que hubiera de Crm_Sistema/Cartera_G y carga el dashboard Cartera_G (static/js/cartera_g.js)
  const lista = Array.from(archivos);   // copia: crg_resetAll vacia el <input> y su FileList
  document.getElementById('dash').style.display = 'none';
  crg_resetAll();
  crg_loadFile(lista);
}

// ── Barra de avance de la carga (TAREA-073) ─────────────────────────────────
// Fase 1 «Subiendo»: % real (bytes enviados / total), MB, tiempo y lo que falta.
// Fase 2 «Procesando en el servidor»: el servidor no informa avance, así que se muestra
// una barra en movimiento con el tiempo transcurrido. Si algo falla se ve EN QUÉ fase fue.
const PROG = { t0: 0, tFase: 0, timer: null, fase: '' };
const mb = b => (b / 1048576).toLocaleString('es-PE', { maximumFractionDigits: 0 });
const seg = s => s < 60 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${String(Math.round(s % 60)).padStart(2, '0')} s`;

function progMostrar(fase, titulo) {
  const box = document.getElementById('upProg');
  if (!box) return;
  box.style.display = 'block';
  box.className = 'upprog ' + fase;
  PROG.fase = fase; PROG.tFase = Date.now(); PROG.ult = null;
  if (!PROG.t0) PROG.t0 = PROG.tFase;
  document.getElementById('upProgTit').textContent = titulo;
  if (fase === 'proc') {
    document.getElementById('upProgPct').textContent = '';
    document.getElementById('upProgBar').style.width = '100%';
  }
  clearInterval(PROG.timer);
  PROG.timer = setInterval(progReloj, 1000);
  progReloj();
}

function progReloj() {
  if (PROG.fase !== 'proc') return;
  const total = (Date.now() - PROG.t0) / 1000, fase = (Date.now() - PROG.tFase) / 1000;
  const el = document.getElementById('upProgTiempo');
  if (PROG.ult) pintarAvance(PROG.ult.a, (Date.now() - PROG.ult.at) / 1000);   // el reloj sigue aunque el servidor tarde en contestar
  else if (el) el.textContent = `Procesando hace ${seg(fase)} · total ${seg(total)} · no cierres la ventana negra`;
  progAvanceServidor();
}

// Avance REAL del servidor (TAREA-073 ronda 3): /avance dice la etapa; al leer el CSV, el % de bytes leídos;
// al preparar, el paso (de 8). Si el servidor está muy ocupado y tarda en contestar, el reloj sigue corriendo aquí.
const ETAPAS = { abrir: 'Abriendo la carpeta…', recibir: 'Recibiendo el archivo en el servidor…',
                 leer: 'Leyendo la base en el servidor…', preparar: 'Preparando la base…',
                 filtros: 'Armando los filtros…', fin: 'Terminando…' };
let AV_PIDIENDO = false;
async function progAvanceServidor() {
  if (AV_PIDIENDO) return;
  AV_PIDIENDO = true;
  try {
    const a = await (await fetch('/avance')).json();
    if (PROG.fase !== 'proc' || !a.activo) return;
    PROG.ult = { a, at: Date.now() };
    pintarAvance(a, 0);
  } catch (e) { /* si falla la consulta, queda el reloj */ }
  finally { AV_PIDIENDO = false; }
}

function pintarAvance(a, extra) {
  const box = document.getElementById('upProg'), bar = document.getElementById('upProgBar');
  const pct = document.getElementById('upProgPct'), tie = document.getElementById('upProgTiempo');
  const total = seg((Date.now() - PROG.t0) / 1000), enEtapa = a.seg_etapa + extra;
  const ocupado = extra > 3 ? ' · el servidor está ocupado, sigue trabajando' : '';
  document.getElementById('upProgTit').textContent = ETAPAS[a.etapa] || 'Procesando en el servidor…';
  if (a.etapa === 'leer' && a.pct !== null) {
    const p = a.pct, falta = p > 0.03 ? Math.max(a.seg_etapa * (1 - p) / p - extra, 0) : null;
    box.className = 'upprog leer';
    bar.style.width = (100 * p).toFixed(1) + '%';
    pct.textContent = Math.floor(100 * p) + '%';
    tie.textContent = `${fmt(a.filas)} filas · ${seg(enEtapa)}` +
                      (falta !== null ? ` · faltan ~${seg(falta)}` : '') + ` · total ${total}` + ocupado;
  } else if (a.etapa === 'preparar' && a.pct !== null) {
    // Preparar no se mide en bytes: avanza por pasos (8) del servidor
    const paso = Math.round(a.pct * 8);
    box.className = 'upprog leer';
    bar.style.width = (100 * a.pct).toFixed(1) + '%';
    pct.textContent = `${paso}/8`;
    tie.textContent = `paso ${paso} de 8 · hace ${seg(enEtapa)} · total ${total}` + ocupado;
  } else {
    box.className = 'upprog proc';
    bar.style.width = '100%';
    pct.textContent = '';
    tie.textContent = `hace ${seg(enEtapa)} · total ${total} · no cierres la ventana negra` + ocupado;
  }
}

function progSubida(e) {
  if (!e.lengthComputable) return;
  const p = e.loaded / e.total, s = (Date.now() - PROG.tFase) / 1000;
  const falta = p > 0.02 ? s * (1 - p) / p : null;
  document.getElementById('upProgBar').style.width = (100 * p).toFixed(1) + '%';
  document.getElementById('upProgPct').textContent = Math.floor(100 * p) + '%';
  document.getElementById('upProgTiempo').textContent =
    `${mb(e.loaded)} de ${mb(e.total)} MB · ${seg(s)}` + (falta !== null ? ` · faltan ~${seg(falta)}` : '');
  // Firefox no avisa «subida terminada» (upload.onload) hasta que responde el servidor: al llegar
  // al 100 % se pasa aquí a «Procesando» (Analista 4-11 12:19: se quedaba en 100 % «Subiendo…»).
  if (e.loaded >= e.total && PROG.fase === 'sub') progMostrar('proc', 'Procesando en el servidor…');
}

function progFin(error) {
  clearInterval(PROG.timer);
  const box = document.getElementById('upProg');
  if (box && error) {
    box.className = 'upprog err';
    document.getElementById('upProgTit').textContent =
      (PROG.fase === 'sub' ? 'Falló al SUBIR el archivo' : 'Falló mientras el servidor PROCESABA') +
      ` (a los ${seg((Date.now() - PROG.t0) / 1000)})`;
  } else if (box) {
    box.style.display = 'none';
  }
  PROG.t0 = 0;
}

function subirConAvance(fd) {
  // XMLHttpRequest (no fetch) porque es lo único que informa los bytes enviados
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/upload');
    xhr.upload.onprogress = progSubida;
    xhr.upload.onload = () => { if (PROG.fase === 'sub') progMostrar('proc', 'Procesando en el servidor…'); };
    xhr.onload = () => {
      try { resolve(JSON.parse(xhr.responseText)); }
      catch (e) { reject(new Error(`respuesta no válida del servidor (código ${xhr.status})`)); }
    };
    xhr.onerror = () => reject(new Error('se cortó la conexión con el dashboard. Mira la ventana negra: si se cerró o muestra un error, ese es el motivo.'));
    xhr.send(fd);
  });
}

// Carga en segundo plano (05-11-2026): /upload y /load_local responden al instante con un número de
// trabajo y aquí se pregunta /avance cada segundo hasta que el servidor termine. Antes la página esperaba
// la respuesta de /upload con una conexión abierta 2-3 min, y si el navegador la cortaba se perdía
// todo aunque el servidor terminara bien. Ahora son peticiones cortas: si una falla, se reintenta.
async function esperarTrabajo(jid) {
  if (PROG.fase !== 'proc') progMostrar('proc', 'Procesando en el servidor…');
  let fallos = 0;
  for (;;) {
    await new Promise(r => setTimeout(r, 1000));
    let t;
    try {
      t = (await (await fetch('/avance')).json()).trabajo || {};
      fallos = 0;
    } catch (e) {
      if (++fallos >= 30) throw new Error('el servidor no responde hace 30 s. Mira la ventana negra: si se cerró o muestra un error, ese es el motivo.');
      continue;
    }
    if (jid && t.id !== jid) throw new Error('el servidor se reinició o empezó otra carga; vuelve a cargar los archivos.');
    if (t.estado === 'procesando') continue;
    return t.resultado || { error: 'el servidor terminó sin devolver resultado' };
  }
}

// Al abrir/recargar la página con una carga en curso en el servidor: mostrar su avance y, al terminar, el dashboard.
async function retomarCarga() {
  document.getElementById('upTitle').textContent = 'Hay una carga en curso en el servidor… mira el avance abajo';
  document.getElementById('errBox').style.display = 'none';
  try {
    PROG.t0 = 0;
    progMostrar('proc', 'Procesando en el servidor…');
    const data = await esperarTrabajo(null);
    progFin(!!data.error);
    if (data.error) throw new Error(data.error);
    FILES_LOADED = data.files_loaded;
    ARCHIVOS = data.archivos || [];   // TAREA-078 ronda 2
    updateLoadedStatus();
    if (FILES_LOADED.base || FILES_LOADED.correos) {
      if (!FILES_LOADED.base) CUR_TAB = 'correos';
      document.getElementById('upSec').style.display = 'none';
      document.getElementById('dash').style.display = 'block';
      await updateFilters();
      checkPersonaStatus();
    } else {
      document.getElementById('upTitle').textContent = 'Arrastra tus archivos CSV aqui';
    }
  } catch (err) {
    if (PROG.t0) progFin(true);
    showErr('Error en la carga: ' + err.message);
    document.getElementById('upTitle').textContent = 'Arrastra tus archivos CSV aqui';
  }
}

async function loadFile(files) {
  if (!files || files.length === 0) return;
  if (Array.from(files).some(f => esArchivoCartera_G(f.name))) { abrirCartera_G(files); return; }
  document.getElementById('upTitle').textContent = 'Cargando… mira el avance abajo';
  document.getElementById('errBox').style.display = 'none';
  
  const fd = new FormData();
  for (let i = 0; i < files.length; i++) {
    fd.append('files[]', files[i]);
  }
  
  try {
    PROG.t0 = 0;
    progMostrar('sub', 'Subiendo archivos al dashboard…');
    let data = await subirConAvance(fd);
    if (data.trabajo) data = await esperarTrabajo(data.trabajo);   // la carga sigue en segundo plano
    progFin(!!data.error);
    if (data.error) throw new Error(data.error);
    
    FILES_LOADED = data.files_loaded;
    ARCHIVOS = data.archivos || [];   // TAREA-078 ronda 2
    updateLoadedStatus();
    
    if (FILES_LOADED.base || FILES_LOADED.correos) {
      if (!FILES_LOADED.base) CUR_TAB = 'correos';   // solo correos.csv (TAREA-039)
      document.getElementById('upSec').style.display = 'none';
      document.getElementById('crg_dash').style.display = 'none';
      document.getElementById('dash').style.display = 'block';
      await updateFilters();
      checkPersonaStatus();
    } else {
      document.getElementById('upTitle').textContent = 'Falta la base principal (telefono_manejo.csv o correos.csv)';
    }
  } catch(err) {
    if (PROG.t0) progFin(true);
    showErr('Error subiendo: ' + err.message);
    document.getElementById('upTitle').textContent = 'Arrastra tus archivos CSV aqui';
  }
}

async function loadLocal() {
  const path = document.getElementById('localPath').value.trim();
  if (!path) return;
  
  document.getElementById('upTitle').textContent = 'Cargando… mira el avance abajo';
  document.getElementById('errBox').style.display = 'none';
  
  try {
    PROG.t0 = 0;
    progMostrar('proc', 'Leyendo la carpeta desde tu PC…');
    const res = await fetch('/load_local', { 
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({path: path})
    });
    let data = await res.json();
    if (data.trabajo) data = await esperarTrabajo(data.trabajo);   // la carga sigue en segundo plano
    progFin(!!data.error);
    if (data.error) throw new Error(data.error);

    // Carpeta de Cartera_G: el servidor devuelve los CSV y se arma el dashboard Cartera_G
    if (data.tipo === 'cartera_g') { abrirCartera_G(data.archivos); return; }
    
    FILES_LOADED = data.files_loaded;
    ARCHIVOS = data.archivos || [];   // TAREA-078 ronda 2
    updateLoadedStatus();
    
    if (FILES_LOADED.base || FILES_LOADED.correos) {
      if (!FILES_LOADED.base) CUR_TAB = 'correos';   // solo correos.csv (TAREA-039)
      document.getElementById('upSec').style.display = 'none';
      document.getElementById('crg_dash').style.display = 'none';
      document.getElementById('dash').style.display = 'block';
      await updateFilters();
      checkPersonaStatus();
    } else {
      document.getElementById('upTitle').textContent = 'Falta telefono_manejo.csv en esa ruta';
    }
  } catch(err) {
    if (PROG.t0) progFin(true);
    showErr('Error leyendo ruta: ' + err.message);
    document.getElementById('upTitle').textContent = 'Arrastra tus archivos CSV aqui';
  }
}

function updateLoadedStatus() {
  const lbl = [];
  if (FILES_LOADED.base) lbl.push('&#10003; Base cargada');
  if (FILES_LOADED.correos) lbl.push('&#10003; Correos');
  if (FILES_LOADED.alarmas) lbl.push('&#10003; Alarmas');
  if (FILES_LOADED.pagos) lbl.push('&#10003; Pagos');
  document.getElementById('loadedFilesInfo').innerHTML = lbl.join(' &nbsp;&middot;&nbsp; ');
  // TAREA-078 ronda 2 (Analista: «como se si se cargo alarmas y pagos y el archivo de telefonos?»): qué archivos se cargaron y
  // con cuántas filas, arriba del dashboard (el recuadro de carga se oculta al terminar). Correos que falta: en gris
  // (ya no salen a diario); otro archivo que falta o no se pudo leer: en naranja.
  const partes = (ARCHIVOS || []).map(a => a.ok
    ? `<span style="color:var(--ac)">&#10003;</span> ${esc(a.archivo)} (${fmt(a.filas)} filas)`
    : `<span style="color:${/^correos/i.test(a.archivo) ? 'var(--t3)' : '#f08060'}">&#10007; ${esc(a.archivo)}: ${esc(a.nota || 'no se cargó')}</span>`);
  const info = document.getElementById('archivosInfo');   // no existe si la página es de antes de la ronda 2
  if (info) info.innerHTML = partes.length ? 'Archivos cargados: ' + partes.join(' &nbsp;&middot;&nbsp; ') : '';
}

function showErr(msg) {
  const el = document.getElementById('errBox');
  el.textContent = msg;
  el.style.display = 'block';
}

async function resetAll() {
  await fetch('/reset', {method:'POST'});
  FILES_LOADED = {base:false, correos:false, alarmas:false, pagos:false};
  ARCHIVOS = [];   // TAREA-078 ronda 2
  G = { carteras:[], cosechas:[] };
  CHS.forEach(ch => { CS[ch.key] = defaultCS(); });
  CS[CH_CORREOS.key] = defaultCS();
  CUR_TAB = 'gen';
  crg_resetAll();   // tambien limpia el dashboard Cartera_G si estaba abierto
  
  document.getElementById('dash').style.display = 'none';
  document.getElementById('upSec').style.display = 'block';
  document.getElementById('upTitle').textContent = 'Arrastra tus archivos CSV aqui';
  document.getElementById('loadedFilesInfo').innerHTML = '';
  const info = document.getElementById('archivosInfo');   // TAREA-078 ronda 2
  if (info) info.innerHTML = '';
  document.getElementById('fInput').value = '';
}

let filterTimeout;
function updateFilters() {
  return new Promise((resolve) => {
    clearTimeout(filterTimeout);
    filterTimeout = setTimeout(async () => {
      readTabInputs(CUR_TAB);
      const payload = {
        g_carteras: G.carteras,
        g_cosechas: G.cosechas,
        channel_filters: CS[CUR_TAB],
        base: baseDe(CUR_TAB),
        key: CUR_TAB   // SMS: los contadores descuentan a las asesoras desmarcadas (Analista 2026-11-19)
      };
      
      try {
        const res = await fetch('/filter', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if(data.error) { showErr(data.error); resolve(); return; }
        
        currentUniq = data.uniq;
        currentStats = data.stats;
        
        renderDash();
      } catch(err) {
        console.error(err);
      }
      resolve();
    }, 200);
  });
}

function renderDash() {
  updateTopInfo();
  renderGlobalPills();
  renderTabsBar();
  renderTabContent();
}

function updateTopInfo() {
  const st = currentStats;
  const unidad = CUR_TAB === 'correos' ? 'filas de correos' : 'telefonos';
  let txt = `Universo: ${fmt(st.total_base)} ${unidad} · Global filtrado: ${fmt(st.global_filtered)} disponibles`;
  let html = esc(txt);
  if (st.excluded_docs > 0) {
    html += ` (${fmt(st.excluded_docs)} DNIs de Alarmas/Pagos: ${fmt(st.excl_match || 0)} con match en la base`;
    html += st.excl_sin_match > 0
      ? ` · <span style="color:#f08060" title="Estos DNI no estan en la base cargada. Si deberian estar, revisa el formato del documento.">⚠ ${fmt(st.excl_sin_match)} sin match</span>)`
      : ')';
  }
  document.getElementById('tinfo').innerHTML = html;
}

function renderGlobalPills() {
  const bp = (key, list) => {
    if (!list.length) return `<span class="fhint">Sin datos en base</span>`;
    return list.map(v => {
      const on = G[key].includes(v);
      return `<label class="pill${on?' on':''}" onclick="toggleGPill('${key}','${encodeURIComponent(v)}')">
        <span class="pdot" style="background:var(--ac)"></span>${esc(v)}
      </label>`;
    }).join('');
  };
  document.getElementById('gCarteraPills').innerHTML = bp('carteras', currentUniq.carteras);
  document.getElementById('gCosechaPills').innerHTML = bp('cosechas', currentUniq.cosechas);
}

function toggleGPill(key, val) {
  val = decodeURIComponent(val);
  const idx = G[key].indexOf(val);
  if (idx >= 0) { G[key].splice(idx,1); }
  else          { G[key].push(val);     }
  updateFilters();
}

function clearGlobal() {
  G = { carteras:[], cosechas:[] };
  updateFilters();
}

function renderTabsBar() {
  if (CUR_TAB === 'correos' && !FILES_LOADED.correos) CUR_TAB = 'gen';
  if (!FILES_LOADED.base && FILES_LOADED.correos) CUR_TAB = 'correos';
  const html = tabsVisibles().map(ch => 
    `<div class="tab ${ch.key===CUR_TAB?'active':''}" onclick="selTab('${ch.key}')">${ch.name}</div>`
  ).join('');
  document.getElementById('tabsBar').innerHTML = html;
}

function selTab(k) {
  readTabInputs(CUR_TAB);
  CUR_TAB = k;
  updateFilters();
}

function readTabInputs(k) {
  if (CUR_TAB !== k) return;
  const s = CS[k];
  const v = id => { const e=document.getElementById(id); return e ? e.value : ''; };
  s.fechaDe = v(`i_fd_${k}`);
  s.fechaA  = v(`i_fa_${k}`);
  s.nroMin  = v(`i_nm_${k}`);
  s.nroMax  = v(`i_nx_${k}`);
  s.sueldoMin = v(`i_sm_${k}`);
  s.sueldoMax = v(`i_sx_${k}`);
  s.edadMin = v(`i_em_${k}`);
  s.edadMax = v(`i_ex_${k}`);
  s.cantMin = v(`i_cm_${k}`);
  s.cantMax = v(`i_cx_${k}`);
  s.topN = v(`i_tn_${k}`);
}

// Par de inputs Min/Max (mismo estilo que 'Nro Gestiones')
function rangoInputs(k, idMin, idMax, vMin, vMax) {
  return `<div class="rr">
            <input class="inp inpsm" type="number" min="0" id="${idMin}_${k}" placeholder="Min" value="${esc(vMin)}" onchange="readTabInputs('${k}');updateFilters()"/>
            <span>a</span>
            <input class="inp inpsm" type="number" min="0" id="${idMax}_${k}" placeholder="Max" value="${esc(vMax)}" onchange="readTabInputs('${k}');updateFilters()"/>
          </div>`;
}

// Carteras realmente en juego: las elegidas en el filtro global, o todo el
// universo cargado si no eligio ninguna. `currentUniq.carteras` viene SIN mascara
// a proposito (alimenta el selector global), asi que no sirve por si solo para
// decidir que bloques mostrar. Ver reviews/TAREA-026.md, hallazgo D.
// --- Nombre de la cartera en los archivos exportados -------------------------
// Estrategia_smsc.csv -> Estrategia_smsc (CARTERA_B-Activa).csv
// Usa las carteras elegidas en "Filtros Generales"; si no hay ninguna elegida,
// las que trae la base. Mas de 3 -> "(N carteras)".
function nombreCarteraExport() {
  const sel = (G.carteras && G.carteras.length) ? G.carteras : (currentUniq.carteras || []);
  if (!sel.length) return '';
  return sel.length > 3 ? `${sel.length} carteras` : sel.join(' + ');
}

function conCartera(filename, cartera) {
  const nom = String(cartera ?? nombreCarteraExport())
    .replace(/[\\/:*?"<>|]+/g, '-')   // caracteres que Windows no acepta en nombres
    .trim();
  if (!nom) return filename;
  const i = filename.lastIndexOf('.');
  return i > 0 ? `${filename.slice(0, i)} (${nom})${filename.slice(i)}` : `${filename} (${nom})`;
}

function carterasEfectivas() {
  const sel = (typeof G !== 'undefined' && G.carteras && G.carteras.length)
    ? G.carteras
    : (currentUniq.carteras || []);
  return sel.map(c => String(c).toUpperCase());
}

// =============================================================================
// NOMBRE ESTÁNDAR DE LAS SALIDAS (TAREA-078, Analista 2026-11-05)
// «Estandarización de nombres para herramientas masivas»:
//   obligatorio  FECHA_CODIGOHT_CARTERA                  ej. 20261105_IVR_CRC
//   opcional     FECHA_CODIGOHT_CARTERA_COSECHA_DETALLE  ej. 20261105_SMSL_CRA_CARTERA_E_nuevos
// FECHA = hoy (AAAAmmdd) · CODIGOHT = PRED, IVR, SMSC o SMSL · CARTERA = 3 letras (CODIGO_CARTERA) ·
// COSECHA = hasta 4 letras, se propone sola y se puede cambiar o dejar vacía · DETALLE = hasta 7
// caracteres (letras, números y «-»). COSECHA y DETALLE son opcionales e independientes.
// Solo Predictivo, IVR, SMS corto y SMS largo, aquí y en el dashboard Cartera_G (cartera_g.js usa estas
// funciones). General, Manual_Crm_Sistema y Consolidados bajan con el nombre de siempre.
// =============================================================================
const CODIGO_HT = { pred: 'PRED', ivr: 'IVR', smsc: 'SMSC', smsl: 'SMSL' };
// Si el nombre de la cartera contiene el texto -> ese código; si no, sus 3 primeras letras.
// CARTERA_B Activa y CARTERA_B Castigo son las dos «CARTERA_B»: se distinguen por la cosecha (ACTV / CAST).
const CODIGO_CARTERA = [['CARTERA_C', 'CRC'], ['CARTERA_R', 'CRC'], ['CARTERA_A', 'CRA'], ['CARTERA_O', 'CRO'],
                        ['CARTERA_G', 'CRG'], ['CARTERA_H', 'CRH'], ['CARTERA_B', 'CARTERA_B']];
// Si la cosecha empieza con el texto -> esa abreviatura; si no, sus 4 primeras letras o números.
const CODIGO_COSECHA = [['CARTERA_I', 'COD_II'], ['ACTIVA', 'ACTV'], ['CASTIGO', 'CAST']];
// Valores de cosecha que significan "sin cosecha" (como COSECHA_VACIA de app.py)
const COSECHA_SIN = new Set(['', '0', '-', 'NA', 'N/A', 'NAN', 'NONE', 'SIN COSECHA', 'SIN DATO', 'SIN_COSECHA']);
const NOMBRE_STD = {};   // por pestaña ('ivr'; 'crg_ivr' en Cartera_G): { cosecha: null = la propuesta | texto, detalle }

const sinTildes = t => String(t ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase().trim();
const limpiarCosecha = v => { const c = sinTildes(v).replace(/[^A-Z0-9_]/g, ''); return /^(CARTERA|COD)_/.test(c) ? c.replace(/\d+$/, '') : c.replace(/_/g, '').slice(0, 4); };  // el original tomaba 4 caracteres
const limpiarDetalle = v => String(v ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '')
  .replace(/[^A-Za-z0-9-]/g, '').slice(0, 7);
const nombreStd = id => (NOMBRE_STD[id] = NOMBRE_STD[id] || { cosecha: null, detalle: '' });
const tabDeStd = id => String(id).replace(/^crg_/, '');
const extStd = id => (tabDeStd(id) === 'smsl' ? 'xlsx' : 'csv');

function codigoCartera(nombre) {
  const t = sinTildes(nombre);
  const fila = CODIGO_CARTERA.find(([txt]) => t.includes(txt));
  return fila ? fila[1] : t.replace(/^(CARTERA|COD)_/, '').replace(/[^A-Z0-9]/g, '').slice(0, 3);
}

function codigoCosecha(valor) {
  const t = sinTildes(valor).replace(/^\d+[.)]\s+/, '');   // '4. PREJUDICIAL' (portafolio Cartera_G) -> PREJ
  const fila = CODIGO_COSECHA.find(([txt]) => t.startsWith(txt));
  return fila ? fila[1] : limpiarCosecha(t);
}

function fechaStd(d = new Date()) {
  return `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;
}

// { carteras: nombres en juego, cosechas: cosechas (o portafolios de Cartera_G) en juego }
function ctxNombreStd(id) {
  if (String(id).startsWith('crg_') && typeof crg_ctxNombre === 'function') return crg_ctxNombre();
  return { carteras: carterasEfectivas(),
           cosechas: (G.cosechas && G.cosechas.length) ? G.cosechas : (currentUniq.cosechas || []) };
}

function cosechaPropuesta(ctx) {
  const cods = [...new Set(ctx.carteras.map(codigoCartera))];
  if (cods.length === 1 && cods[0] === 'CARTERA_B') {
    const tipos = [...new Set(ctx.carteras.map(c => sinTildes(c).includes('ACTIVA') ? 'ACTV' : 'CAST'))];
    if (tipos.length === 1) return tipos[0];
  }
  const cos = [...new Set(ctx.cosechas.map(sinTildes).filter(v => !COSECHA_SIN.has(v)))];
  return cos.length === 1 ? codigoCosecha(cos[0]) : '';
}

// Nombre sin extensión, ej. 20261105_IVR_CRC_CARTERA_E_parte1. Varias carteras: CRC-CRA.
function nombreArchivoStd(id, ctx = ctxNombreStd(id)) {
  const st = nombreStd(id);
  const cartera = [...new Set(ctx.carteras.map(codigoCartera).filter(Boolean))].join('-') || 'SIN';
  const cosecha = st.cosecha === null ? cosechaPropuesta(ctx) : st.cosecha;
  return [fechaStd(), CODIGO_HT[tabDeStd(id)], cartera, cosecha, st.detalle].filter(Boolean).join('_');
}

function htmlNombreStd(id) {
  const ctx = ctxNombreStd(id), st = nombreStd(id), prop = cosechaPropuesta(ctx);
  const manual = st.cosecha !== null;
  return `
    <div class="blk">
      <div class="blktit">📝 Nombre del archivo</div>
      <div class="rr" style="flex-wrap:wrap;gap:8px">
        <span class="fhint">Cosecha</span>
        <input class="inp inpsm" id="nco_${id}" maxlength="4" style="width:70px" placeholder="${esc(prop || 'Ej: CARTERA_E')}"
               value="${esc(manual ? st.cosecha : prop)}" oninput="cambiarNombreStd('${id}','cosecha',this)"/>
        <button class="brst" id="nau_${id}" style="display:${manual && prop ? '' : 'none'}" title="Volver a la cosecha propuesta"
                onclick="cambiarNombreStd('${id}','auto')">↺ ${esc(prop)}</button>
        <span class="fhint">Detalle</span>
        <input class="inp inpsm" id="nde_${id}" maxlength="7" style="width:90px" placeholder="Ej: parte1"
               value="${esc(st.detalle)}" oninput="cambiarNombreStd('${id}','detalle',this)"/>
        <span class="fhint">opcionales · cosecha hasta 4 letras · detalle hasta 7 (letras, números y «-»)</span>
      </div>
      <div class="fhint" style="margin-top:6px">Se descarga como <b id="npr_${id}">${esc(nombreArchivoStd(id, ctx))}.${extStd(id)}</b></div>
    </div>`;
}

function cambiarNombreStd(id, campo, el) {
  const st = nombreStd(id), ctx = ctxNombreStd(id), prop = cosechaPropuesta(ctx);
  if (campo === 'auto') {
    st.cosecha = null;
    const inp = document.getElementById(`nco_${id}`);
    if (inp) inp.value = prop;
  } else if (campo === 'cosecha') {
    st.cosecha = limpiarCosecha(el.value);
    if (el.value !== st.cosecha) el.value = st.cosecha;
  } else {
    st.detalle = limpiarDetalle(el.value);
    if (el.value !== st.detalle) el.value = st.detalle;
  }
  const au = document.getElementById(`nau_${id}`);
  if (au) au.style.display = (st.cosecha !== null && prop) ? '' : 'none';
  const pr = document.getElementById(`npr_${id}`);
  if (pr) pr.textContent = `${nombreArchivoStd(id, ctx)}.${extStd(id)}`;
}

function renderTabContent() {
  const k = CUR_TAB;
  const s = CS[k];
  const isC = (k === 'correos');
  const uni = currentStats.uni_doc;
  const uniTel = currentStats.uni_tel;
  const uniCta = currentStats.uni_cta;   // cuentas: idObligacion únicos por Doc_Cartera (null si la base no lo trae)
  const cStats = currentStats.cuad_stats;

  const pill = (arrKey, val, prefix='') => {
    const sv = String(val);
    const on = s[arrKey].includes(sv);
    let lbl = sv;
    if (arrKey === 'segs' && (sv === '0' || sv === '')) lbl = 'Seg 0 (sin seg)';
    if (arrKey === 'rangosMora') lbl = sv === '0' ? '0 (al día o sin dato en BD)' : sv;
    // TAREA-082 ronda 4 (Analista 2026-11-07): el cuadrante se ve como P1-P4; el valor del filtro no cambia
    if (arrKey === 'cuadrantes') lbl = sv.replace(/^\s*PRIORIDAD\s*(\d+)\b.*$/i, 'P$1');
    return `<label class="pill${on?' on':''}" onclick="toggleChPill('${k}','${arrKey}','${encodeURIComponent(sv)}')">
        <span class="pdot" style="background:var(--ac)"></span>${prefix ? prefix + ' ' : ''}${esc(lbl)}
      </label>`;
  };

  const bp = (arrKey, uniqArr, prefix='') => {
    if (!uniqArr || !uniqArr.length) return `<span class="fhint">Sin datos en base</span>`;
    return uniqArr.map(val => pill(arrKey, val, prefix)).join('');
  };

  // Igual que bp, pero con un maximo de pildoras por pagina y flechas que deslizan.
  // Si caben en una sola pagina se ve exactamente igual que bp.
  const bpPag = (arrKey, uniqArr, prefix='') => {
    if (!uniqArr || !uniqArr.length) return `<span class="fhint">Sin datos en base</span>`;
    const porPag = PILLS_POR_PAGINA[arrKey] || 6;
    if (uniqArr.length <= porPag) return `<div class="pills">${bp(arrKey, uniqArr, prefix)}</div>`;

    const paginas = [];
    for (let i = 0; i < uniqArr.length; i += porPag) paginas.push(uniqArr.slice(i, i + porPag));
    const id = `${k}:${arrKey}`;
    const pag = Math.min(PILL_PAGE[id] || 0, paginas.length - 1);
    PILL_PAGE[id] = pag;

    const puntos = paginas.map((items, i) => {
      const conSel = items.some(v => s[arrKey].includes(String(v)));
      return `<span class="ppdot${i===pag?' act':''}${conSel?' sel':''}" onclick="pillPage('${id}', null, ${i})"
        title="Página ${i+1}${conSel?' (tiene seleccionados)':''}"></span>`;
    }).join('');

    // Si excede las 10 páginas, oculta los puntos para no desbordar el modal
    const navDotsHtml = paginas.length <= 10 ? `<span class="ppdots">${puntos}</span>` : '';

    return `<div class="ppag" data-pid="${id}" data-n="${paginas.length}">
      <div class="ppview" style="transition:height .25s ease">
        <div class="pptrack" style="transform:translateX(-${pag*100}%)">
          ${paginas.map(items => `<div class="pills pppage">${items.map(v => pill(arrKey, v, prefix)).join('')}</div>`).join('')}
        </div>
      </div>
      <div class="ppnav">
        <button type="button" class="ppbtn" onclick="pillPage('${id}', null, 0)" ${pag===0?'disabled':''} title="Primera página">&#171;</button>
        <button type="button" class="ppbtn" onclick="pillPage('${id}', -1)" ${pag===0?'disabled':''} title="Anterior">&#8249;</button>
        ${navDotsHtml}
        <span class="ppnum">${pag+1} / ${paginas.length}</span>
        <button type="button" class="ppbtn" onclick="pillPage('${id}', 1)" ${pag===paginas.length-1?'disabled':''} title="Siguiente">&#8250;</button>
        <button type="button" class="ppbtn" onclick="pillPage('${id}', null, ${paginas.length-1})" ${pag===paginas.length-1?'disabled':''} title="Última página">&#187;</button>
      </div>
    </div>`;
  };

  let cuadrantesBlock = '';
  if (k === 'gen' && cStats) {
        const CUAD_CONFIG = [
      { key: 'P1', label: 'P1',  emoji: '⭐', color: '#1D9E75', bg: 'rgba(29,158,117,.13)', accion: 'Contacto Directo · Alto Potencial de Pago' },
      { key: 'P2', label: 'P2',   emoji: '✅', color: '#378ADD', bg: 'rgba(55,138,221,.13)', accion: 'Manual/IVR/Predictivo · Alta Probabilidad'    },
      { key: 'P3', label: 'P3',   emoji: '⚪', color: '#8b90a0', bg: 'rgba(139,144,160,.10)', accion: 'IVR / Predictivo · Ilocalizables o Baja Prob'          },
      { key: 'P4', label: 'P4', emoji: '🔴', color: '#D85A30', bg: 'rgba(216,90,48,.13)', accion: 'NO presionar · Riesgo de empeorar contacto'   },
    ];

    const cards = CUAD_CONFIG.map(c => {
      const stat = cStats[c.key] || {tels:0, rows:0};
      const cnt = stat.tels;
      const rows = stat.rows;
      const total = uniTel || 1;
      const pct = ((cnt/total)*100).toFixed(1);
      const barW = Math.round((cnt/total)*100);
      const isActive = s.cuadrantes.includes(c.key);
      return `
        <div style="flex:1;min-width:200px;background:${c.bg};border:2px solid ${isActive ? c.color : c.color+'44'};border-radius:10px;padding:14px 16px;cursor:pointer;transition:all .2s;${isActive?'box-shadow:0 0 12px '+c.color+'44':''}"
             onclick="toggleChPill('gen','cuadrantes','${encodeURIComponent(c.key)}')">
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px">
            <span style="font-size:18px">${c.emoji}</span>
            <span style="font-size:12px;font-weight:600;color:${c.color}">${c.label}</span>
          </div>
          <div style="font-size:28px;font-weight:700;color:${c.color};line-height:1">${fmt(cnt)}</div>
          <div style="font-size:10px;color:var(--t2);margin-top:2px">${pct}% · <span style="color:var(--t3)">${fmt(rows)} reg</span></div>
          <div style="margin:10px 0 6px;height:4px;background:rgba(255,255,255,.08);border-radius:4px;overflow:hidden">
            <div style="height:100%;width:${barW}%;background:${c.color};transition:width .4s"></div>
          </div>
        </div>`;
    }).join('');

    cuadrantesBlock = `
      <div style="margin-bottom:16px">
        <div class="blktit" style="margin-bottom:12px">📊 Distribución de Cuadrantes <span style="font-size:10px;color:var(--t3);font-weight:400">(teléfonos únicos · clic para filtrar)</span></div>
        <div style="display:flex;gap:10px;flex-wrap:wrap">${cards}</div>
      </div>`;
  }

  const avisoCorreos = isC ? `<div class="fhint" style="margin-bottom:12px">Base: correos.csv (una fila por obligación y correo). Solo filtros de cliente; el export trae cada correo una vez. Los clientes que el motor no puntuó salen como "Sin cuadrante".</div>` : '';
  const html = `
    ${avisoCorreos}
    ${cuadrantesBlock}
    <div class="tst">
      <div>
        <div class="tst-num ${uniTel===0?'dim':''}">${fmt(uniTel)}</div>
        <div class="tst-lb">${isC ? 'Correos únicos' : 'Teléfonos únicos'}</div>
      </div>
      <div class="tst-div"></div>
      <div>
        <div class="tst-num ${uni===0?'dim':''}">${fmt(uni)}</div>
        <div class="tst-lb">Clientes únicos</div>
      </div>
      ${uniCta == null ? '' : `
      <div class="tst-div"></div>
      <div title="Obligaciones (idObligacion) únicas por cliente (Doc_Cartera) con los filtros actuales">
        <div class="tst-num ${uniCta===0?'dim':''}">${fmt(uniCta)}</div>
        <div class="tst-lb">Cuentas</div>
      </div>`}
      <div style="flex:1"></div>
      <div style="display:flex;gap:8px;align-items:center">
        <button class="brst" onclick="resetCh('${k}')">Limpiar filtros</button>
        ${['mans', 'pred', 'ivr'].includes(k) ? `<button class="baply bexp" style="background:#3b5998;border-color:#4a69ad;" onclick="exportConsolidados('${k}')">&#128190; Consolidados (Excel)</button>` : ''}
        <button class="baply bexp" onclick="exportCh('${k}')">&#128190; Exportar ${(k==='smsl'||k==='mans') ? 'Excel' : 'CSV'}</button>
      </div>
    </div>
${k === 'mans' ? `
    <div class="blk">
      <div class="blktit">Asesores para la estrategia manual</div>
      <div id="gestBox">${htmlGestores()}</div>
    </div>` : ''}
${(k === 'smsc' || k === 'smsl') ? `
    <div class="blk">
      <div class="blktit">Asesoras para el SMS</div>
      <div id="smsAsBox">${htmlAsesorasSms(k)}</div>
    </div>` : ''}
${isC ? '' : htmlTopN(k, s)}
${FILES_LOADED.alarmas ? `
    <div class="blk">
      <label class="res-chk" style="font-size:12px" title="Apagado: los clientes con alarma también salen; solo se quitan los que pagaron">
        <input type="checkbox" ${s.quitarAlarmas !== false ? 'checked' : ''} onchange="setQuitarAlarmas('${k}', this.checked)"/>
        Quitar clientes con alarma (los pagos siempre se quitan)</label>
    </div>` : ''}
    <div class="blk">
      <div class="blktit">Filtros de Gestión</div>
      <div class="fgrid">
        <div class="frow">
          <span class="flb">Tipificación (MejorCodigo)</span>
          <div class="pills">${bp('cods', currentUniq.cods)}</div>
        </div>
        <div class="frow">
          <span class="flb">Último Código (UltimoCodigo)</span>
          <div class="pills">${bp('ultCods', currentUniq.ultCods || [])}</div>
        </div>
${isC ? '' : `
        <div class="frow">
          <span class="flb">Mejor Estado Contacto</span>
          <div class="pills">${bp('mecs', currentUniq.mecs)}</div>
        </div>
`}
        <div class="frow">
          <span class="flb">${isC ? 'Nº de correo del cliente' : 'Rank (Mejor Teléfono = 1)'}</span>
          <div class="pills">${bp('ranks', currentUniq.ranks)}</div>
          ${isC ? `<div class="fhint">1 = el correo más reciente de cada cliente, 2 = el anterior… Marca 1 para un envío por cliente; luego 2, y así.</div>` : ''}
        </div>
${isC ? '' : `
        <div class="frow">
          <span class="flb">Resultado IVR (herramientas alternas)</span>
          <div class="pills">${bp('res_ivr', currentUniq.res_ivr)}</div>
          <div class="fhint">Para SMS e IVR: marca IVR CONTESTO y SIN RESULTADO IVR (quedan fuera los números que el IVR ya dio por inválidos).</div>
        </div>
`}
        <div class="frow">
          <span class="flb">Cliente nuevo vs campaña anterior (solo CARTERA_B Castigo)</span>
          <div class="pills">${bp('nuevos', currentUniq.nuevos)}</div>
        </div>
        <div class="frow">
          <span class="flb">Tipo Inicio Gestión</span>
          <div class="pills">${bp('tipos', currentUniq.tipos)}</div>
        </div>
${isC ? '' : `
        <div class="frow">
          <span class="flb">Plan Regulador</span>
          <div class="pills">${bp('planes', currentUniq.planes)}</div>
        </div>
`}
${isC ? '' : `
        <div class="frow">
          <span class="flb">Operador</span>
          <div class="pills">${bp('operadores', currentUniq.operadores)}</div>
        </div>
`}
${isC ? '' : `
        <div class="frow">
          <span class="flb">Cant. Teléfonos por Cliente</span>
          <div class="pills">${bp('cant_telefonos', currentUniq.cant_telefonos)}</div>
          <div style="margin-top:8px">${rangoInputs(k, 'i_cm', 'i_cx', s.cantMin, s.cantMax)}</div>
          <div class="fhint">Números distintos que tiene cada cliente. Rango exacto, ej: 1 a 3 (se suma a las píldoras).</div>
        </div>
`}
        <div class="frow" style="grid-column:1/-1">
          <span class="flb">Exclusión por Fecha Última Gestión</span>
          <div class="rr">
            <input class="inp inpsm" type="date" id="i_fd_${k}" value="${s.fechaDe}" onchange="readTabInputs('${k}');updateFilters()"/>
            <span>a</span>
            <input class="inp inpsm" type="date" id="i_fa_${k}" value="${s.fechaA}" onchange="readTabInputs('${k}');updateFilters()"/>
          </div>
        </div>
        <div class="frow">
          <span class="flb">Días Sin Gestión (Desde HOY)</span>
          <div class="pills">${bp('dias_sin_gestion', currentUniq.dias_sin_gestion)}</div>
        </div>
        <div class="frow">
          <span class="flb">Nro Gestiones</span>
          <div class="rr">
            <input class="inp inpsm" type="number" id="i_nm_${k}" placeholder="Min" value="${s.nroMin}" onchange="readTabInputs('${k}');updateFilters()"/>
            <span>a</span>
            <input class="inp inpsm" type="number" id="i_nx_${k}" placeholder="Max" value="${s.nroMax}" onchange="readTabInputs('${k}');updateFilters()"/>
          </div>
        </div>
      </div>
    </div>

    <div class="blk">
      <div class="blktit">Filtros de Deuda</div>
      <div class="fgrid">
        <div class="frow">
          <span class="flb">Rango de Monto</span>
          <div class="pills">${bp('caps', currentUniq.caps)}</div>
        </div>
        <div class="frow">
          <span class="flb">Año de Castigo</span>
          <div class="pills">${bp('anios', currentUniq.anios)}</div>
        </div>
        <div class="frow">
          <span class="flb" title="Tramos de la columna dias_mora de telefono_manejo. Aplica a todas las carteras. 0 = al día.">Rango Días de Mora</span>
          <div class="pills">${bp('rangosMora', currentUniq.rangosMora || [])}</div>
        </div>
        <div class="frow">
          <span class="flb" title="Columna monto_campania de telefono_manejo: de 500 en 500 hasta 2,000, de 2,000 en 2,000 hasta 20,000 y luego 20,001 a más. Aplica a todas las carteras. Sin monto (vacío o 0) = Sin dato. CARTERA_B Activa no trae este dato.">Rango Monto Campaña</span>
          ${bpPag('rangosMontoCamp', currentUniq.rangosMontoCamp || [])}
        </div>
      </div>
    </div>

    <div class="blk" style="margin-bottom:0">
      <div class="blktit">Filtros de Segmentación</div>
      <div class="fgrid">
        <div class="frow">   <!-- TAREA-082 ronda 6 (Analista: «ocupa mucho espacio raro»): un filtro más, no todo el ancho -->
          <span class="flb">Cuadrante (P1-P4)</span>
          <div class="pills">${bp('cuadrantes', currentUniq.cuadrantes)}</div>
        </div>
        <div class="frow">
          <span class="flb">Segmentos (IdSegmento)</span>
          <div class="pills">${bp('segs', currentUniq.segs)}</div>
        </div>
${isC ? '' : `
        <div class="frow">
          <span class="flb">Tipo Cto Búsqueda</span>
          <div class="pills">${bp('tipoCtos', currentUniq.tipoCtos)}</div>
        </div>
`}
        ${(carterasEfectivas().length > 0 && carterasEfectivas().every(c => c.includes('CARTERA_B'))) ? '' : `
        <div class="frow">
          <span class="flb">Plazo</span>
          ${bpPag('plazos', currentUniq.plazos)}
        </div>`}
        <div class="frow">
          <span class="flb">Producto</span>
          ${bpPag('productos', currentUniq.productos)}
        </div>
        <div class="frow">
          <span class="flb">Sueldo</span>
          <div class="pills">${bp('sueldos', currentUniq.sueldos || [])}</div>
          <div style="margin-top:8px">${rangoInputs(k, 'i_sm', 'i_sx', s.sueldoMin, s.sueldoMax)}</div>
          <div class="fhint">Rango exacto, ej: 1500 a 4000 (se suma a las píldoras). Sin dato cuenta como 0.</div>
        </div>
        <div class="frow">
          <span class="flb">Edad</span>
          ${currentStats.hay_edad ? `${rangoInputs(k, 'i_em', 'i_ex', s.edadMin, s.edadMax)}
          <div class="fhint">Ej: 25 a 55. Con rango activo, los clientes sin edad se excluyen.</div>`
          : `<span class="fhint">La base no trae la columna <b>Edad</b>. El filtro se activa solo al cargarla.</span>`}
        </div>
        <div class="frow">
          <span class="flb">Fecha Compra</span>
          <div class="pills">${bp('fechascompra', currentUniq.fechascompra)}</div>
        </div>
      </div>
    </div>

    <div class="blk" style="margin-bottom:0; margin-top:16px;">
      <div class="blktit">Enriquecimiento y Clasificación</div>
      <div class="fgrid">
${isC ? '' : `
        <div class="frow">
          <span class="flb">Inbound (Llamada/SMS)</span>
          <div class="pills">${bp('inbounds', currentUniq.inbounds, 'Inbound: ')}</div>
        </div>
`}
        <div class="frow">
          <span class="flb" title="Año en que se actualizó el teléfono (FechaUltimaAct). En la otra versión se llama Anio_telf.">Año Actualización Teléfono (Enriquecimiento)</span>
          <div class="pills">${bp('anios_enriq', currentUniq.anios_enriq, 'Año ')}</div>
        </div>
        ${(currentUniq.prioridades || []).length ? `
        <div class="frow">
          <span class="flb" title="Columna 'prioridad' de telefono_manejo (Crm_Sistema). Vacía = X. NO es el Cuadrante PRIORIDAD 1-4 del motor.">Prioridad</span>
          ${bpPag('prioridades', currentUniq.prioridades)}
        </div>` : ''}
        ${carterasEfectivas().some(c => c.includes('ACTIVA')) ? `
        <div class="frow">
          <span class="flb">Solicitud de Crédito</span>
          <div class="pills">${bp('solicitudes', currentUniq.solicitudes, 'Sol. Crédito: ')}</div>
        </div>
        <div class="frow">
          <span class="flb">Días de Mora</span>
          <div class="pills">${bp('moras', currentUniq.moras, '')}</div>
        </div>` : ''}
      </div>
    </div>
    ${(k==='smsc' || k==='smsl') ? `
      <div class="fgrid" style="margin-top:1rem; border-top:1px solid rgba(0,0,0,0.1); padding-top:1rem">
        <div class="frow" style="grid-column:1/-1">
          <span class="flb" style="color:var(--ac)">Elección de Tenor (Solo SMS)</span>
          <select class="inp" style="width:100%; max-width:600px; font-size:12px; margin-top:5px" onchange="updateTenor('${k}', this.value)">
            ${carterasEfectivas().some(c => c.includes('ACTIVA')) ? `
            <option value="1" ${s.tenor==='1'?'selected':''}>Tenor 1: Consulte el saldo pendiente de su [PRODUCTO]...</option>
            <option value="2" ${s.tenor==='2'?'selected':''}>Tenor 2: Descuento por PLANILLA no cubrio el monto...</option>
            <option value="3" ${s.tenor==='3'?'selected':''}>Tenor 3: Tiene saldo pendiente en su [PRODUCTO]...</option>
            <option value="4" ${s.tenor==='4'?'selected':''}>Tenor 4: Ahora puede regularizar su saldo pendiente en AGENCIA...</option>
            <option value="5" ${s.tenor==='5'?'selected':''}>Tenor 5: Su [PRODUCTO] presenta [DIAS_MORA] dias de atraso...</option>
            <option value="6" ${s.tenor==='6'?'selected':''}>Tenor 6: Mantiene saldo pendiente en su [PRODUCTO]...</option>
            <option value="7" ${s.tenor==='7'?'selected':''}>Tenor 7: No registramos el pago de su [PRODUCTO]...</option>
            <option value="8" ${s.tenor==='8'?'selected':''}>Tenor 8: [NOMBRE], ya esta por vencer el pago...</option>
            ` : `
            <option value="1" ${s.tenor==='1'?'selected':''}>Tenor 1: ...aún puedes regularizar tu deuda. Hazlo hoy...</option>
            <option value="2" ${s.tenor==='2'?'selected':''}>Tenor 2: Empieza la semana al día...</option>
            <option value="3" ${s.tenor==='3'?'selected':''}>Tenor 3: ¡Ultima oportunidad! A cierre de mes...</option>
            <option value="4" ${s.tenor==='4'?'selected':''}>Tenor 4: ...cancela tu deuda ahora mismo...</option>
            <option value="5" ${s.tenor==='5'?'selected':''}>Tenor 5: RECORDATORIO para regularizar...</option>
            <option value="6" ${s.tenor==='6'?'selected':''}>Tenor 6: ULTIMA OPORTUNIDAD...</option>
            <option value="7" ${s.tenor==='7'?'selected':''}>Tenor 7: ...usa tu CTS y liquida tu deuda...</option>
            <option value="8" ${s.tenor==='8'?'selected':''}>Tenor 8: ...aprovecha el abono de tu CTS...</option>
            <option value="9" ${s.tenor==='9'?'selected':''}>Tenor 9: ...tu deuda tiene un descuento de hasta...</option>
            <option value="10" ${s.tenor==='10'?'selected':''}>Tenor 10: Últimos días {banco}: {nombre_deudor}...</option>
            ${currentStats.has_descuento ? `<option value="11" ${s.tenor==='11'?'selected':''}>Tenor 11: ...regulariza hoy y ahorra un {descuento}%...</option>` : ''}
            ${currentStats.has_descuento ? `<option value="12" ${s.tenor==='12'?'selected':''}>Tenor 12: ...liquida tu cuenta en {banco}...</option>` : ''}
            ${currentStats.has_descuento ? `<option value="13" ${s.tenor==='13'?'selected':''}>Tenor 13: ...ahorra un {descuento}% pagando tu deuda hoy...</option>` : ''}
            <option value="14" ${s.tenor==='14'?'selected':''}>Tenor 14: Hoy cierre {banco}...</option>
            <option value="15" ${s.tenor==='15'?'selected':''}>Tenor 15: Última oportunidad...</option>
            <option value="16" ${s.tenor==='16'?'selected':''}>Tenor 16: ...estás a un paso de ponerte al día...</option>
            `}
            ${opcionesGuardados(k)}
            <option value="custom" ${s.tenor==='custom'&&!tenorGuardadoDe(s.tenorCustom)?'selected':''}>✏️ Crear tenor propio…</option>
          </select>
          ${s.tenor === 'custom' ? editorTenor(k) : ''}
        </div>
      </div>` : ''}
    ${panelResumen(k)}
  `;
  // El innerHTML destruye y recrea los <input>. Sin esto, al escribir la primera
  // fecha del rango "Exclusión por Fecha Última Gestión" el onchange disparaba el
  // re-render y el foco se perdia antes de poder tipear la segunda: parecia que el
  // filtro "no tomaba" la fecha. Guardamos que campo estaba activo y lo devolvemos.
  const act = document.activeElement;
  const focoId = (act && act.id && (act.tagName === 'INPUT' || act.tagName === 'TEXTAREA')) ? act.id : null;
  let selIni = null;
  if (focoId) { try { selIni = act.selectionStart; } catch (e) { selIni = null; } }

  document.getElementById('tabContent').innerHTML = html;
  ajustarAltosPP();   // TAREA-078 ronda 3

  if (focoId) {
    const nuevo = document.getElementById(focoId);
    if (nuevo) {
      nuevo.focus();
      if (selIni !== null) { try { nuevo.setSelectionRange(selIni, selIni); } catch (e) {} }
    }
  }
  pintarResumen();
  if (k === 'mans') cargarGestores();
  if (k === 'smsc' || k === 'smsl') { cargarAsesorasSms(k); pintarPrevTenor(k); }
}

function pillPage(id, dir, goto) {
  const box = document.querySelector(`.ppag[data-pid="${id}"]`);
  if (!box) return;
  const n = Number(box.dataset.n);
  let pag = (goto !== null && goto !== undefined) ? goto : (PILL_PAGE[id] || 0) + dir;
  pag = Math.max(0, Math.min(n - 1, pag));
  PILL_PAGE[id] = pag;
  box.querySelector('.pptrack').style.transform = `translateX(-${pag*100}%)`;
  box.querySelectorAll('.ppdot').forEach((d, i) => d.classList.toggle('act', i === pag));
  box.querySelector('.ppnum').textContent = `${pag+1} / ${n}`;
  
  const btns = box.querySelectorAll('.ppbtn');
  if (btns.length === 4) {
    btns[0].disabled = pag === 0;
    btns[1].disabled = pag === 0;
    btns[2].disabled = pag === n - 1;
    btns[3].disabled = pag === n - 1;
  }
  ajustarAltoPP(box);   // TAREA-078 ronda 3
}

// TAREA-078 ronda 3 (Analista 2026-11-06: en Producto de Cartera_C «se ve vacios y asi un poco raro»): la lista paginada toma el
// alto de la página que se ve. Antes tomaba el de la página más alta (todas van lado a lado) y quedaba un hueco debajo.
function ajustarAltoPP(box) {
  const view = box.querySelector('.ppview');
  const pagina = box.querySelectorAll('.pppage')[PILL_PAGE[box.dataset.pid] || 0];
  if (view && pagina && pagina.offsetHeight) view.style.height = pagina.offsetHeight + 'px';
}
function ajustarAltosPP() { document.querySelectorAll('.ppag').forEach(ajustarAltoPP); }
window.addEventListener('resize', ajustarAltosPP);

function setQuitarAlarmas(k, on) {   // TAREA-095
  readTabInputs(CUR_TAB);
  CS[k].quitarAlarmas = !!on;
  updateFilters();
}

function toggleChPill(chKey, arrKey, val) {
  readTabInputs(CUR_TAB);
  const s = CS[chKey];
  const sv = decodeURIComponent(String(val));
  const idx = s[arrKey].indexOf(sv);
  if (idx>=0) { s[arrKey].splice(idx,1); }
  else        { s[arrKey].push(sv); }
  updateFilters();
}

function updateTenor(k, val) {
  const antes = CS[k].tenor;
  if (/^g\d+$/.test(val)) {   // TAREA-088: tenor guardado
    const g = tenoresGuardados().find(t => 'g' + t.id === val);
    CS[k].tenor = 'custom';
    if (g) { CS[k].tenorCustom = g.texto; try { localStorage.setItem('tenorCustom_' + k, g.texto); } catch (e) {} }
    renderTabContent(); return;
  }
  if (val === 'custom' && antes === 'custom' && tenorGuardadoDe(CS[k].tenorCustom)) {
    CS[k].tenor = 'custom'; setTenorCustom(k, ''); renderTabContent(); return;
  }
  CS[k].tenor = val;
  // Entrar o salir de 'Crear tenor propio' muestra/oculta el editor.
  if ((antes === 'custom') !== (val === 'custom')) { renderTabContent(); return; }
  pintarResumen();
}

function resetCh(k) {
  const tc = CS[k] ? CS[k].tenorCustom : '';   // 'Limpiar filtros' no borra el tenor escrito
  CS[k] = defaultCS();
  CS[k].tenorCustom = tc || '';
  updateFilters();
}

// TAREA-078 ronda 3 (Analista 2026-11-06: «📝 Nombre del archivo solo deberia aparecer esa opcion, al hacer click en exportar excel
// algo asi, sino requiere rellenar campo q tambien solo te permita exportarlo»): en Predictivo, IVR y SMS el bloque del nombre
// ya no va en la pestaña: sale en una ventanita al exportar. Cosecha y detalle son opcionales: «Descargar» baja sin llenar
// nada (Enter descarga, Esc o clic afuera cierra). General y Manual_Crm_Sistema no tienen nombre estándar: exportan directo.
async function exportCh(key) {
  readTabInputs(CUR_TAB);
  if (CODIGO_HT[key]) { abrirNombreStd(key, () => exportChDirecto(key)); return; }
  exportChDirecto(key);
}

// TAREA-078 ronda 4: la misma ventanita la usa el dashboard Cartera_G (crg_exportCh, con id 'crg_' + pestaña). `accion` es lo que
// hace «Descargar» (el export de cada dashboard).
let NOMBRE_STD_ACCION = null;
function abrirNombreStd(id, accion) {
  cerrarNombreStd();
  NOMBRE_STD_ACCION = accion;
  const fondo = document.createElement('div');
  fondo.id = 'nomStdFondo';
  fondo.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;z-index:9999';
  fondo.innerHTML = `<div role="dialog" aria-modal="true" style="background:var(--bg2);border:1px solid var(--b);border-radius:var(--r);padding:18px 20px;max-width:680px;width:calc(100% - 32px)">
      ${htmlNombreStd(id)}
      <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:12px">
        <button type="button" class="brst" id="nomStdCancelar" onclick="cerrarNombreStd()">Cancelar</button>
        <button type="button" class="baply bexp" id="nomStdDescargar" onclick="descargarNombreStd()">&#128190; Descargar</button>
      </div>
    </div>`;
  fondo.addEventListener('click', e => { if (e.target === fondo) cerrarNombreStd(); });
  fondo.addEventListener('keydown', e => {
    if (e.key === 'Escape') { e.preventDefault(); cerrarNombreStd(); }
    else if (e.key === 'Enter' && !e.target.matches('button')) { e.preventDefault(); descargarNombreStd(); }
  });
  document.body.appendChild(fondo);
  const btn = document.getElementById('nomStdDescargar');
  if (btn) btn.focus();
}

function cerrarNombreStd() {
  const f = document.getElementById('nomStdFondo');
  if (f) f.remove();
}

function descargarNombreStd() {
  const accion = NOMBRE_STD_ACCION;
  cerrarNombreStd();
  if (accion) accion();
}

// Correos (Analista 2026-11-19): el nombre del archivo dice la cosecha cuando la cartera la tiene (la misma
// del «🌾 Cosecha» del resumen; en Cartera_A agrupada: CARTERA_E, COD_DQ...), ej.
// 'Estrategia_correos (CARTERA_A - CARTERA_E) 19-11-2026.csv'. Su reporte y su .txt, igual.
function fechaArchivo(d = new Date()) {
  return `${String(d.getDate()).padStart(2, '0')}-${String(d.getMonth() + 1).padStart(2, '0')}-${d.getFullYear()}`;
}
const etiquetaCorreos = () => [nombreCarteraExport(), cosechaArchivo('correos')].filter(Boolean).join(' - ');
const nombreCorreos = ext => conCartera(`Estrategia_correos.${ext}`, etiquetaCorreos()).replace(/(\.[^.]+)$/, ` ${fechaArchivo()}$1`);

async function exportChDirecto(key) {
  readTabInputs(CUR_TAB);
  const payload = {
    key: key,
    tenor: CS[key].tenor || '1',
    g_carteras: G.carteras,
    g_cosechas: G.cosechas,
    channel_filters: CS[key],
    is_consolidados: false,
    base: baseDe(key)
  };
  const ext = (key === 'smsl' || key === 'mans') ? 'xlsx' : 'csv';
  // Predictivo, IVR y SMS: nombre estándar (TAREA-078), tal cual, sin «(cartera) fecha» al final
  const std = CODIGO_HT[key] ? nombreArchivoStd(key) : '';
  if (std) payload.nombre_archivo = std;
  if (key === 'correos') { triggerExport(payload, nombreCorreos(ext), true); return; }
  triggerExport(payload, std ? `${std}.${ext}` : `Estrategia_${key}.${ext}`, !!std);
}

// ── Estado de la BD Crm_Sistema + boton «Conectar a la base de datos» (TAREA-073) ──
// La caja #bdBox (arriba a la derecha) cambia de clase: ok (verde), err (rojo), busy (ambar).
// «personas» = asesoras distintas de campana_gestor; las filas campaña-asesor van en el globo de ayuda.
function pintarEstadoBD(data, ocupado) {
  const box = document.getElementById('bdBox');
  const txt = document.getElementById('personaBadge');
  const btn = document.getElementById('btnBD');
  if (!box || !txt) return;
  box.classList.remove('ok', 'err', 'busy');
  if (ocupado) {
    box.classList.add('busy');
    txt.textContent = 'BD Crm_Sistema: conectando…';
    if (btn) { btn.disabled = true; btn.textContent = 'Conectando…'; }
    return;
  }
  if (btn) { btn.disabled = false; btn.textContent = 'Conectar a la base de datos'; }
  if (data && data.available && data.count > 0) {
    box.classList.add('ok');
    txt.textContent = `BD Crm_Sistema · ${fmt(data.personas)} personas`;
    box.title = `Conectada. ${fmt(data.personas)} asesoras en campana_gestor (${fmt(data.pares)} filas campaña-asesor).`;
  } else {
    box.classList.add('err');
    txt.textContent = 'BD Crm_Sistema: sin conexión';
    box.title = 'Sin conexión. ' + ((data && data.error) ? data.error : 'No se pudo leer la BD Crm_Sistema.') +
                ' Revisa internet y pulsa «Conectar a la base de datos».';
  }
}

async function checkPersonaStatus() {
  try {
    const res = await fetch('/persona_status');
    pintarEstadoBD(await res.json());
  } catch(e) {
    pintarEstadoBD({ available: false, error: 'El dashboard no responde: revisa la ventana negra.' });
  }
}

async function conectarBD() {
  pintarEstadoBD(null, true);
  try {
    const res = await fetch('/reconectar_bd', { method: 'POST' });
    pintarEstadoBD(await res.json());
    GEST_DATA = null; GEST_FIRMA = null;   // la lista de asesores se vuelve a pedir con la BD nueva
    if (CUR_TAB === 'mans') cargarGestores();
    // Analista 2026-11-19: las asesoras del SMS tambien salen de campana_gestor
    if (CUR_TAB === 'smsc' || CUR_TAB === 'smsl') cargarAsesorasSms(CUR_TAB);
  } catch(e) {
    pintarEstadoBD({ available: false, error: 'El dashboard no responde: revisa la ventana negra.' });
  }
}

async function exportConsolidados(key) {
  readTabInputs(CUR_TAB);
  const payload = {
    key: key,
    tenor: CS[key].tenor || '1',
    g_carteras: G.carteras,
    g_cosechas: G.cosechas,
    channel_filters: CS[key],
    is_consolidados: true,
    base: baseDe(key)
  };
  triggerExport(payload, `Consolidados_${key}.xlsx`);
}

async function exportAll() {
  alert('Exportar Todos pronto estará disponible en esta versión web. Por ahora, exporta por pestaña.');
}

async function triggerExport(payload, filename, exacto) {
  const btn = event.target;
  const originalTxt = btn.innerHTML;
  btn.innerHTML = 'Generando...';
  btn.disabled = true;

  try {
    const res = await fetch('/export', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload)
    });
    
    if (!res.ok) {
      const err = await res.json();
      alert(err.error || 'Error al exportar');
      return;
    }
    
    if ((res.headers.get('Content-Type') || '').includes('application/json')) {
      const err = await res.json();
      alert(err.error || 'Error al exportar');
      return;
    }
    const firmaPedido = firmaResumen(payload.key);
    const blob = await res.blob();
    try {
      const hdr = res.headers.get('X-Resumen');
      if (hdr) RES_CALC[payload.key] = { firma: firmaPedido, data: JSON.parse(hdr) };
    } catch (e) { /* sin resumen: el export sigue igual */ }
    // Analista 2026-11-12: Manual_Crm_Sistema y Predictivo bajan dos archivos: el formato nuevo (_FMT2) y el
    // antiguo (_FMT1), con los mismos clientes y asesores. Correos y demás canales, uno solo.
    const dosFormatos = !payload.is_consolidados && (payload.key === 'mans' || payload.key === 'pred');
    // Analista 2026-11-16: el _FMT2 de Predictivo baja en .xlsx; su _FMT1 sigue en .csv (filename).
    const nombreFmt2 = (dosFormatos && payload.key === 'pred') ? filename.replace(/\.csv$/i, '.xlsx') : filename;
    bajarBlob(blob, nombreFmt2, exacto, dosFormatos ? '_FMT2' : '');
    const altId = res.headers.get('X-Alterno');
    if (dosFormatos && altId) {
      setTimeout(async () => {
        try {
          const r = await fetch(`/reporte/${encodeURIComponent(altId)}`);
          if (r.ok) bajarBlob(await r.blob(), filename, exacto, '_FMT1');
          else alert('No se pudo bajar el formato _FMT1: vuelve a exportar.');
        } catch (e) { alert('No se pudo bajar el formato _FMT1: ' + e.message); }
      }, 300);
    }
    if (payload.key === CUR_TAB) pintarResumen();
    if (!payload.is_consolidados && resOpc(payload.key).txt) {
      setTimeout(() => descargarResumen(payload.key), 400);
    }
    // Reporte en Excel (clientes y teléfonos/mensajes por cartera, asesor, rango capital...)
    // TAREA-082: el reporte ya no baja solo; queda guardado para el botón «📊 Reporte»
    // y baja al exportar solo si está marcada «Bajar reporte al exportar».
    const repId = res.headers.get('X-Reporte');
    if (repId && !payload.is_consolidados) {   // ronda 3: Consolidados nunca lleva reporte
      LAST_REP[repClave(payload.key, payload.is_consolidados)] = { firma: firmaPedido, id: repId, filename, exacto };
      if (resOpc(payload.key).rep) setTimeout(() => descargarReporte(repId, filename, exacto), 900);
    }
  } catch(e) {
    alert('Error al exportar: ' + e.message);
  } finally {
    btn.innerHTML = originalTxt;
    btn.disabled = false;
  }
}

// Baja un archivo con el nombre de siempre: 'Nombre (Cartera) dd-mm-aaaa.ext'.
// exacto = el nombre tal cual (nombre estándar de Predictivo, IVR y SMS, TAREA-078).
// sufijo = '_FMT2' / '_FMT1' al final del nombre, antes de la extensión (Manual_Crm_Sistema y Predictivo).
function bajarBlob(blob, filename, exacto, sufijo) {
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.style.display = 'none';
  a.href = url;
  a.download = exacto ? filename : conCartera(filename).replace(/(\.[^.]+)$/, ` ${fechaArchivo()}$1`);
  if (sufijo) a.download = a.download.replace(/(\.[^.]+)$/, `${sufijo}$1`);
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => window.URL.revokeObjectURL(url), 1000);
}

// TAREA-082 (Analista 2026-11-07: «ese reporte deberia ser opcional»): el reporte se pide con el botón
// «📊 Reporte» de cada pestaña (ronda 2, Analista: sin «Reporte Consolidados»: es el mismo reporte). Si ya se exportó con los mismos filtros, baja el reporte de ese
// export (en Manual_Crm_Sistema el reparto de los clientes sin asesor es al azar: así coincide con
// el archivo); si no, el servidor lo arma con los filtros de ahora (/reporte_actual).
const LAST_REP = {};   // 'clave|consolidados' -> { firma, id, filename, exacto } del último export
const repClave = (k, cons) => `${k}|${cons ? 1 : 0}`;
const nombreReporte = f => 'Reporte_' + f.replace(/\.[^.]+$/, '') + '.xlsx';

async function reporteCh(key, cons, ev) {
  const btn = ev && ev.target, txt = btn ? btn.innerHTML : '';
  if (btn) { btn.innerHTML = 'Armando reporte...'; btn.disabled = true; }
  try {
    readTabInputs(CUR_TAB);
    const ult = LAST_REP[repClave(key, cons)];
    if (ult && ult.firma === firmaResumen(key)) {
      const r = await fetch(`/reporte/${encodeURIComponent(ult.id)}`);
      if (r.ok) { bajarBlob(await r.blob(), nombreReporte(ult.filename), ult.exacto); return; }
    }
    const payload = { key, tenor: CS[key].tenor || '1', g_carteras: G.carteras, g_cosechas: G.cosechas,
                      channel_filters: CS[key], is_consolidados: !!cons, base: baseDe(key) };
    const ext = (key === 'smsl' || key === 'mans') ? 'xlsx' : 'csv';
    const std = (!cons && CODIGO_HT[key]) ? nombreArchivoStd(key) : '';
    if (std) payload.nombre_archivo = std;
    const corr = !cons && key === 'correos';   // Analista 2026-11-19: con la cosecha en el nombre
    const filename = cons ? `Consolidados_${key}.xlsx`
      : (corr ? nombreCorreos(ext) : (std ? `${std}.${ext}` : `Estrategia_${key}.${ext}`));
    const res = await fetch('/reporte_actual', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)
    });
    if ((res.headers.get('Content-Type') || '').includes('application/json')) {
      const err = await res.json();
      alert(err.error || 'No se pudo armar el reporte.');
      return;
    }
    if (!res.ok) { alert('No se pudo armar el reporte.'); return; }
    bajarBlob(await res.blob(), nombreReporte(filename), !!std || corr);
  } catch (e) {
    alert('Error al armar el reporte: ' + e.message);
  } finally {
    if (btn) { btn.innerHTML = txt; btn.disabled = false; }
  }
}

// Reporte de la estrategia (lo arma /export y queda listo en el servidor).
// Si el navegador pregunta "¿Permitir descargar varios archivos?", hay que aceptar una vez.
async function descargarReporte(id, filenameEstrategia, exacto) {
  try {
    const res = await fetch(`/reporte/${encodeURIComponent(id)}`);
    if (!res.ok) return;
    const nombre = 'Reporte_' + filenameEstrategia.replace(/\.[^.]+$/, '') + '.xlsx';
    bajarBlob(await res.blob(), nombre, exacto);
  } catch (e) { /* el export ya bajó; sin reporte no se interrumpe nada */ }
}

// =============================================================================
// EDITOR DE TENOR PROPIO (SMS corto / largo)
// El usuario escribe su texto y arrastra (o hace clic en) los campos. Los campos
// disponibles NO estan escritos aqui: salen de los tenores de app.py (/tenores ->
// 'campos', mas CAMPOS_EXTRA_ACTIVA), asi que solo se ofrecen los que _armar_mensaje()
// sabe llenar. Los de CARTERA_B Activa (producto, moneda, deuda vencida, dias de mora,
// total capital) solo aparecen si hay Activa en la base.
// Si a un cliente le falta un dato que pide el tenor, su mensaje no sale (igual
// que con los tenores fijos).
// =============================================================================

const CAMPO_TENOR = {
  banco:         { lbl: 'Banco / Cartera',  ej: null,       hint: 'CARTERA_B, Cartera_H, Cartera_R… según la cartera del cliente' },
  nombre_deudor: { lbl: 'Nombre deudor',    ej: 'Analista_C',     hint: 'Primer nombre (NombreDeudor)' },
  nro_operador:  { lbl: 'Nº asesora',       ej: null,       hint: 'Número de la asesora del cliente (Asesoras para el SMS)' },
  descuento:     { lbl: 'Descuento %',      ej: '30',       hint: 'El % de desc_campania. Sin % el cliente no recibe el SMS' },
  monto_campania:{ lbl: 'Monto campaña',    ej: '980.00',   hint: 'monto_campania. Escribe la moneda delante: S/ {monto_campania}. Sin monto el cliente no recibe el SMS' },
  total_deuda:   { lbl: 'Total deuda',      ej: '2,450.00', hint: 'TotalDeuda. Escribe la moneda delante: S/ {total_deuda}. Sin monto el cliente no recibe el SMS' },
  producto:      { lbl: 'Producto',         ej: 'TARJETA',  hint: 'Solo CARTERA_B Activa' },
  moneda:        { lbl: 'Moneda (S/ o $)',  ej: 'S/',       hint: 'Solo CARTERA_B Activa. Va pegado al monto: {moneda}{deuda_vencida}' },
  deuda_vencida: { lbl: 'Deuda vencida',    ej: '1,250.00', hint: 'Solo CARTERA_B Activa' },
  dias_mora:     { lbl: 'Días de mora',     ej: '15',       hint: 'Solo CARTERA_B Activa' },
  total_capital: { lbl: 'Total capital',    ej: '3,500.00', hint: 'Solo CARTERA_B Activa. TotalCapital de telefono_manejo. Va con {moneda} delante: {moneda}{total_capital}' },
};

function camposTenorDisponibles() {
  if (!TENORES || !TENORES.campos) return [];
  const soloActiva = new Set(TENORES.campos_activa || []);
  const hayActiva = carterasEfectivas().some(c => c.includes('ACTIVA'));
  const orden = Object.keys(CAMPO_TENOR);   // orden de los chips; un campo nuevo va al final
  const pos = c => { const i = orden.indexOf(c); return i < 0 ? 99 : i; };
  return TENORES.campos.filter(c => hayActiva || !soloActiva.has(c)).sort((a, b) => pos(a) - pos(b));
}

function bancoEjemplo() {
  const carts = carterasEfectivas();
  if (carts.length && carts.every(c => c.includes('CARTERA_B'))) return 'CARTERA_B';
  if (carts.length && carts.every(c => c.includes('CARTERA_H'))) return 'Cartera_H';
  if (carts.length && carts.every(c => c.includes('CARTERA_R') || c.includes('CARTERA_C'))) return 'Cartera_R';
  const co = G.cosechas || [];
  if (co.includes('CARTERA_G01') && co.includes('COD_IB01')) return 'Cartera_G';
  if (co.includes('CARTERA_G01')) return 'Cartera_G';
  if (co.includes('COD_IB01')) return 'Cartera_I';
  return 'Banco';
}

// TAREA-089: el número de Asesora_Principal viene de asesoras_sms.json (servidor), no del código.
let NRO_ASESORA_PRINCIPAL_CFG = '';
fetch('/config_sms').then(r => r.json()).then(d => { NRO_ASESORA_PRINCIPAL_CFG = d.nro_asesora_principal || ''; }).catch(() => {});

function nroEjemplo(k) {
  const d = SMS_AS[k];
  if (CS[k].nroModo === 'asesora_principal') return (d && d.nro_asesora_principal) || NRO_ASESORA_PRINCIPAL_CFG;
  const a = d && (d.asesoras || []).find(x => x.on);
  return a ? a.nro : ((d && d.nro_asesora_principal) || NRO_ASESORA_PRINCIPAL_CFG);
}

function editorTenor(k) {
  const s = CS[k];
  const campos = camposTenorDisponibles();
  const max = (TENORES && TENORES.custom_max) || 480;
  const chips = campos.length ? campos.map(c => {
    const info = CAMPO_TENOR[c] || { lbl: c, hint: '' };
    return `<span class="tc-chip" draggable="true" title="${esc(info.hint || '')} — arrástralo al texto o haz clic"
              ondragstart="event.dataTransfer.setData('text/plain','{${c}}');event.dataTransfer.effectAllowed='copy'"
              onclick="insertarCampo('${k}','${c}')">${esc(info.lbl)} <code>{${c}}</code></span>`;
  }).join('') : `<span class="fhint">Cargando campos…</span>`;
  return `
          <div class="tc-box">
            <span class="flb" style="margin-top:12px">Campos (arrástralos al texto o haz clic)</span>
            <div class="tc-chips">${chips}</div>
            <textarea class="inp tc-txt" id="i_tc_${k}" rows="3" maxlength="${max}"
              placeholder="Ej: {banco}: {nombre_deudor}, tienes un saldo pendiente. Escríbenos al {nro_operador}"
              oninput="setTenorCustom('${k}', this.value)" ondrop="dropCampo(event,'${k}')">${esc(s.tenorCustom || '')}</textarea>
            <div class="tc-acc" id="tc_acc_${k}">${accionesTenor(k)}</div>
            <div class="tc-prev" id="tc_prev_${k}"></div>
          </div>`;
}

function setTenorCustom(k, val) {
  CS[k].tenorCustom = val;
  try { localStorage.setItem('tenorCustom_' + k, val); } catch (e) {}
  if (_tcBorrarArmado[k] === undefined) pintarAccTenor(k);   // TAREA-088
  pintarPrevTenor(k);
  pintarResumen();
}

function insertarCampo(k, campo) {
  const ta = document.getElementById(`i_tc_${k}`);
  if (!ta) return;
  const txt = `{${campo}}`;
  const ini = ta.selectionStart ?? ta.value.length, fin = ta.selectionEnd ?? ta.value.length;
  const antes = ta.value.slice(0, ini), despues = ta.value.slice(fin);
  const pre = (antes && !/\s$/.test(antes)) ? ' ' : '';
  ta.value = antes + pre + txt + despues;
  const pos = (antes + pre + txt).length;
  ta.focus();
  ta.setSelectionRange(pos, pos);
  setTenorCustom(k, ta.value);
}

// Al soltar un campo el navegador lo pega solo donde cae el mouse. Si no lo hizo
// (algunos navegadores no pegan en un textarea), se pega donde esta el cursor.
function dropCampo(ev, k) {
  const ta = ev.target;
  const antes = ta.value;
  const txt = (ev.dataTransfer && ev.dataTransfer.getData('text/plain')) || '';
  setTimeout(() => {
    if (ta.value === antes && /^\{[a-zA-Z_]+\}$/.test(txt)) insertarCampo(k, txt.slice(1, -1));
    else if (ta.value !== antes) setTenorCustom(k, ta.value);
  }, 0);
}

function pintarPrevTenor(k) {
  const el = document.getElementById(`tc_prev_${k}`);
  if (!el || CS[k].tenor !== 'custom') return;
  const txt = (CS[k].tenorCustom || '').replace(/\s+/g, ' ').trim();
  if (!txt) { el.innerHTML = `<span class="fhint">Escribe el mensaje. Aquí verás cómo le llega a un cliente.</span>`; return; }
  const disp = new Set(camposTenorDisponibles());
  const usados = [...new Set([...txt.matchAll(/\{([a-zA-Z_]+)\}/g)].map(m => m[1]))];
  const malos = usados.filter(c => !disp.has(c));
  const ej = { banco: bancoEjemplo(), nro_operador: nroEjemplo(k) };
  const ejemplo = txt.replace(/\{([a-zA-Z_]+)\}/g, (m, c) =>
    disp.has(c) ? (ej[c] ?? (CAMPO_TENOR[c] && CAMPO_TENOR[c].ej) ?? m) : m);
  const n = ejemplo.length;
  const avisos = [];
  if (malos.length) avisos.push(`⚠️ Campos que no existen: ${malos.map(c => `{${esc(c)}}`).join(', ')}. Corrígelos o el export no se genera.`);
  if (!usados.includes('nro_operador')) avisos.push('ℹ️ El mensaje no lleva {nro_operador}: el cliente no sabrá a qué número escribir.');
  if (usados.includes('descuento')) avisos.push('ℹ️ Con {descuento} solo salen los clientes que tienen un % en desc_campania.');
  if (k === 'smsc' && n > 160) avisos.push(`⚠️ El ejemplo tiene ${n} caracteres: pasa de 160 (un SMS corto). Con nombres largos puede ser más.`);
  el.innerHTML = `
    <span class="flb" style="margin-top:10px">Vista previa (datos de ejemplo) · ${n} caracteres</span>
    <div class="tc-ej">${esc(ejemplo)}</div>
    ${avisos.map(a => `<div class="fhint tc-aviso">${a}</div>`).join('')}`;
}


// =============================================================================
// TENORES GUARDADOS (TAREA-088, Analista 2026-11-24)
// «💾 Guardar este tenor» guarda el tenor propio en el servidor (tenores_guardados.json);
// sale en el desplegable bajo «⭐ Tenores guardados». Elegirlo llena el editor (se exporta
// como tenor propio). Borrar pide DOBLE confirmacion: el boton pasa a rojo
// («¿Seguro? clic otra vez», 6 s) y luego un aviso del navegador con el texto.
// =============================================================================
const normTenor = t => String(t || '').replace(/\s+/g, ' ').trim();
const tenoresGuardados = () => (TENORES && TENORES.guardados) || [];
const tenorGuardadoDe = txt => { const n = normTenor(txt); return n ? tenoresGuardados().find(t => t.texto === n) : null; };

function opcionesGuardados(k) {
  const g = tenoresGuardados();
  if (!g.length) return '';
  const s = CS[k];
  const sel = s.tenor === 'custom' ? tenorGuardadoDe(s.tenorCustom) : null;
  return `<optgroup label="⭐ Tenores guardados">` + g.map(t => {
    const corto = t.texto.length > 90 ? t.texto.slice(0, 90) + '…' : t.texto;
    return `<option value="g${t.id}" ${sel && sel.id === t.id ? 'selected' : ''}>⭐ ${esc(corto)}</option>`;
  }).join('') + `</optgroup>`;
}

function accionesTenor(k) {
  const txt = normTenor(CS[k].tenorCustom);
  const g = tenorGuardadoDe(txt);
  if (!txt) return '';
  if (g) return `<span class="fhint">⭐ Guardado${g.creado ? ' el ' + esc(g.creado) : ''}</span>
      <button class="bsm tc-del" id="tc_del_${k}" onclick="borrarTenor('${k}', ${Number(g.id)})">🗑️ Borrar de guardados</button>`;
  return `<button class="bsm" onclick="guardarTenor('${k}')">💾 Guardar este tenor</button>`;
}

function pintarAccTenor(k, msg) {
  const el = document.getElementById(`tc_acc_${k}`);
  if (!el) return;
  el.innerHTML = accionesTenor(k) + (msg ? ` <span class="fhint tc-msg">${esc(msg)}</span>` : '');
}

function guardarTenor(k) {
  const texto = normTenor(CS[k].tenorCustom);
  if (!texto) return;
  fetch('/tenores/guardar', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ texto }) })
    .then(r => r.json().then(d => ({ ok: r.ok, d })))
    .then(({ ok, d }) => {
      if (!ok) { pintarAccTenor(k, '⚠️ ' + (d.error || 'No se pudo guardar.')); return; }
      if (TENORES) TENORES.guardados = d.guardados || [];
      renderTabContent();
      pintarAccTenor(k, d.aviso || '✅ Guardado. Ya sale en la lista de tenores.');
    })
    .catch(() => pintarAccTenor(k, '⚠️ No se pudo guardar (¿el dashboard está abierto?).'));
}

const _tcBorrarArmado = {};
function borrarTenor(k, id) {
  const g = tenoresGuardados().find(t => Number(t.id) === Number(id));
  if (!g) return;
  const btn = document.getElementById(`tc_del_${k}`);
  // 1.ª confirmacion: el boton se pone rojo y hay que volver a hacer clic (6 s).
  if (_tcBorrarArmado[k] !== id) {
    _tcBorrarArmado[k] = id;
    if (btn) { btn.classList.add('tc-del-armado'); btn.textContent = '⚠️ ¿Seguro? Clic otra vez para borrar'; }
    setTimeout(() => {
      if (_tcBorrarArmado[k] === id) { delete _tcBorrarArmado[k]; pintarAccTenor(k); }
    }, 6000);
    return;
  }
  delete _tcBorrarArmado[k];
  // 2.ª confirmacion: aviso del navegador con el texto exacto.
  if (!confirm('¿Borrar este tenor de los guardados?\n\n' + g.texto + '\n\n(Se puede recuperar a mano de tenores_guardados.json)')) {
    pintarAccTenor(k); return;
  }
  fetch('/tenores/borrar', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: Number(id), confirmado: true }) })
    .then(r => r.json().then(d => ({ ok: r.ok, d })))
    .then(({ ok, d }) => {
      if (d.guardados && TENORES) TENORES.guardados = d.guardados;
      if (!ok) { renderTabContent(); pintarAccTenor(k, '⚠️ ' + (d.error || 'No se pudo borrar.')); return; }
      renderTabContent();
      pintarAccTenor(k, '🗑️ Borrado de los guardados (el texto sigue en el editor).');
    })
    .catch(() => pintarAccTenor(k, '⚠️ No se pudo borrar (¿el dashboard está abierto?).'));
}

// =============================================================================
// RESUMEN DE ESTRATEGIA
// Arma el mensaje para avisar al equipo con los filtros de la pestaña. Solo usa
// los campos que importan para el aviso (Producto, Días mora, Clasificación,
// Deudores, Estado contacto, Tipo inicio de gestión, Años castigo, Rango capital,
// Tenor). Plan Regulador, Sueldo, etc. no salen. El nº de mensajes y el operador
// vienen del servidor (lo mismo que se exporta), con el export o con 'Calcular'.
// =============================================================================

let TENORES = null;
fetch('/tenores').then(r => r.json()).then(d => {
  TENORES = d;
  pintarResumen();
  // Si el editor ya estaba abierto antes de que llegaran los campos, redibujarlo.
  if ((CUR_TAB === 'smsc' || CUR_TAB === 'smsl') && CS[CUR_TAB] && CS[CUR_TAB].tenor === 'custom'
      && document.getElementById('tabContent')) renderTabContent();
}).catch(() => {});

const RES_OPC = {};    // por pestaña: hora, saludo, corrección, bajar .txt (no se borra con 'Limpiar filtros')
const RES_CALC = {};   // por pestaña: { firma, data } del ultimo conteo del servidor
const resOpc = k => (RES_OPC[k] = RES_OPC[k] || { hora:'', saludo:true, correccion:false, txt:false, rep:false, clientes:'' });

const CANAL_RES = {
  gen:     { tit:'📌 Base general',              en:'la base general' },
  man:     { tit:'⏰ Manual',                    en:'la estrategia manual' },
  mans:    { tit:'⏰ Manual (Crm_Sistema)',          en:'la estrategia manual' },
  pred:    { tit:'📞 Predictivo/IVR',            en:'el predictivo/IVR' },
  ivr:     { tit:'📌 IVR activo',                en:'el IVR' },
  smsc:    { tit:'📌 Se enviarán → SMS corto',   en:'los mensajes cortos', sms:true },
  smsl:    { tit:'📌 Se enviarán → SMS largo',   en:'los mensajes largos', sms:true },
  correos: { tit:'📌 Se enviarán → Correos',     en:'los correos', hora:true }
};

// El conteo solo vale para los filtros con los que se calculo.
const firmaResumen = k => JSON.stringify([G.carteras, G.cosechas, CS[k]]);
const calcVigente = k => (RES_CALC[k] && RES_CALC[k].firma === firmaResumen(k)) ? RES_CALC[k].data : null;

// '4. ALTO RIESGO' -> 'Alto riesgo' ; 'CONTACTO DIRECTO' -> 'Contacto directo'
function bonito(v) {
  const orig = String(v).trim();
  if (/^-?\d+(?:\.0+)?$/.test(orig)) return String(parseInt(orig, 10));   // '4.0' -> '4'
  let t = orig.replace(/^(?:\d+|X)\s*\.-?\s*/i, '');
  if (!t) t = orig;
  t = t.toLowerCase();
  return t.charAt(0).toUpperCase() + t.slice(1);
}
const clasif = v => /^x$/i.test(String(v).trim()) ? 'Sin clasificación' : bonito(v);
const unir = arr => arr.length <= 1 ? (arr[0] || '') : arr.slice(0, -1).join(', ') + ' y ' + arr[arr.length - 1];
const esTodos = (sel, todos) => !sel.length || (todos.length > 0 && todos.every(v => sel.includes(String(v))));

// Seleccion numerica contigua -> '7 en adelante', 'hasta el día 12', 'del 5 al 10'
function rangoNum(sel, todos, txt) {
  const esNum = v => /^\d+(?:\.0+)?$/.test(String(v).trim());
  if (sel.length < 2 || !sel.every(esNum)) return null;
  const orden = [...new Set(todos.filter(esNum).map(Number))].sort((a, b) => a - b);
  const s = [...new Set(sel.map(Number))].sort((a, b) => a - b);
  const idx = s.map(v => orden.indexOf(v));
  if (idx.some(i => i < 0) || !idx.every((v, i) => i === 0 || v === idx[i - 1] + 1)) return null;
  const lo = s[0], hi = s[s.length - 1];
  if (hi === orden[orden.length - 1]) return txt.desde(lo);
  if (lo === orden[0]) return txt.hasta(hi);
  return txt.entre(lo, hi);
}

// Rango capital: '2.- [251 - 1000]' ... '5.- [+2000]' -> '250 a +2k'
const kfmt = n => n >= 1000 ? `${+(n / 1000).toFixed(1)}k` : String(n);
function tramo(v) {
  const m = String(v).match(/\[\s*(\+)?\s*(\d+)\s*(?:-\s*(\d+))?\s*\]/);
  if (!m) return null;
  const lo = +m[2];
  return m[1] ? { inf: lo, sup: Infinity, lo } : { inf: lo > 0 ? lo - 1 : 0, sup: +m[3], lo };
}
const txtTramo = t => t.sup === Infinity ? `+${kfmt(t.inf)}` : `${kfmt(t.inf)} a ${kfmt(t.sup)}`;
function rangoCapital(sel, todos) {
  const ts = sel.map(tramo);
  if (ts.some(t => !t)) return unir(sel.map(bonito));
  const orden = todos.map(tramo).filter(Boolean).sort((a, b) => a.lo - b.lo).map(t => t.lo);
  ts.sort((a, b) => a.lo - b.lo);
  const idx = ts.map(t => orden.indexOf(t.lo));
  const contiguo = idx.every((v, i) => v >= 0 && (i === 0 || v === idx[i - 1] + 1));
  if (!contiguo || ts.length === 1) return unir(ts.map(txtTramo));
  const a = ts[0], b = ts[ts.length - 1];
  if (b.sup === Infinity) return `${kfmt(a.inf)} a +${kfmt(b.inf)}`;
  return a.inf === 0 ? `hasta ${kfmt(b.sup)}` : `${kfmt(a.inf)} a ${kfmt(b.sup)}`;
}

// ── TAREA-095 (Analista 2026-11-26): líneas 🎯 Clientes, 📞 Teléfonos y 🚫 Excluidos del resumen de SMS ──
// Analista: los códigos van en texto corto y agrupado, nunca la lista de números.
let COD_DESC = {};   // {codigo: desc_abreviado} de la tabla resultado (BD); sin BD queda vacío
fetch('/codigos_desc').then(r => r.json()).then(d => { COD_DESC = d || {}; pintarResumen(); }).catch(() => {});
// Nombre corto de cada gestión y en qué orden se nombran (el de Analista: «en negociación, compromiso,
// recordatorio y dificultad de pago»). Lo que no esté aquí sale con su nombre de la BD en minúscula.
const COD_CORTO = {
  'en negociación': 'en negociación', 'compromiso de pago': 'compromiso', 'recordatorio de pago': 'recordatorio',
  'dificultad de pago': 'dificultad de pago', 'reclamo/descargo': 'reclamo', 'cancelo deuda': 'canceló deuda',
  'pago realizado': 'pago realizado', 'contacto sin compromiso': 'contacto sin compromiso'
};
const COD_ORDEN = ['en negociación', 'compromiso', 'recordatorio', 'dificultad de pago', 'reclamo'];
const codNum = v => { const t = String(v).trim(); return /^\d+(?:\.0+)?$/.test(t) ? String(parseInt(t, 10)) : t; };

function nombresCodigos(sel) {
  const nombres = [];
  let otros = false;
  sel.forEach(v => {
    const d = COD_DESC[codNum(v)];
    if (!d) { otros = true; return; }
    const k = d.trim().toLowerCase();
    const n = COD_CORTO[k] || k;
    if (!nombres.includes(n)) nombres.push(n);
  });
  nombres.sort((a, b) => {
    const ia = COD_ORDEN.indexOf(a), ib = COD_ORDEN.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  });
  if (otros) nombres.push('otras gestiones');
  return nombres;
}

// Analista 26-11: del 1123 en adelante son clientes «sin compromiso», y el 1157 es «sin gestión». Si se marcan todos los
// que trae la base, la línea dice «sin compromiso y sin gestión» (o solo «sin compromiso» si la base no trae el 1157).
// Si solo se marcan algunos, por familia (sin compromiso, mensaje a terceros, fallecido, bajo puerta, sin contacto,
// sin gestión), nunca la lista larga. Los de antes del 1123 (pago, recordatorio, compromiso, negociación,
// dificultad…) se nombran uno por uno, como pidió Analista.
const COD_SIN_COMPROMISO = 1123;
const esSinGestion = c => codNum(c) === '1157' || String(COD_DESC[codNum(c)] || '').trim().toLowerCase() === 'sin gestión';
const FAMILIAS_SIN = [['sin compromiso', (n, c) => n <= 1124], ['mensaje a terceros', (n, c) => n >= 1125 && n <= 1127],
                      ['fallecido', (n, c) => n === 1128], ['bajo puerta', (n, c) => n >= 1129 && n <= 1130],
                      ['sin contacto', (n, c) => n >= 1131 && !esSinGestion(c)], ['sin gestión', (n, c) => esSinGestion(c)]];
const esSinCompromiso = v => { const n = parseInt(codNum(v), 10); return Number.isFinite(n) && n >= COD_SIN_COMPROMISO; };

function familiasSinCompromiso(sel, todos) {
  const enBase = todos.filter(esSinCompromiso).map(codNum), marcados = sel.filter(esSinCompromiso).map(codNum);
  if (!marcados.length) return [];
  if (enBase.length && enBase.every(c => marcados.includes(c)))
    return enBase.some(esSinGestion) ? ['sin compromiso', 'sin gestión'] : ['sin compromiso'];
  return FAMILIAS_SIN.filter(([, f]) => marcados.some(c => f(parseInt(c, 10), c))).map(([nombre]) => nombre);
}

function lineaClientes(k) {
  const propio = (resOpc(k).clientes || '').trim();
  if (propio) return propio;
  const s = CS[k], u = currentUniq || {};
  if (!s.cods.length || esTodos(s.cods, u.cods || [])) return null;
  const conGestion = nombresCodigos(s.cods.filter(v => !esSinCompromiso(v)));
  return unir(conGestion.concat(familiasSinCompromiso(s.cods, u.cods || [])));
}

function lineaTelefonos(s, u) {
  const sel = s.ranks || [];
  if (esTodos(sel, u.ranks || [])) return 'todos';
  const nums = sel.filter(v => /^\d+$/.test(String(v))).map(Number).sort((a, b) => a - b);
  if (nums.length === sel.length && nums[0] === 1 && nums.every((v, i) => v === i + 1))
    return nums.length === 1 ? 'solo el mejor (Rank 1)' : `top ${nums.length} por Rank`;
  return 'Rank ' + unir(sel.map(String));
}

function lineaExcluidos(s) {
  // Revision-095-03: lo cargado y lo que se quita son cosas distintas (Alarmas cargado con la casilla apagada = ninguno).
  const al = FILES_LOADED.alarmas && s.quitarAlarmas !== false, pg = FILES_LOADED.pagos;
  if (al && pg) return 'alarmas y pagos';
  if (pg) return 'solo pagos';
  if (al) return 'solo alarmas';
  if (FILES_LOADED.alarmas) return 'ninguno (las alarmas se dejaron y no se cargó Pagos)';
  return 'ninguno (no se cargaron Alarmas ni Pagos)';
}

function plantillaTenor(k) {
  const t = String(CS[k].tenor || '1');
  if (t === 'custom') return (CS[k].tenorCustom || '').replace(/\s+/g, ' ').trim();
  if (!TENORES) return '';
  const carts = carterasEfectivas();
  if (carts.length && carts.every(c => c.includes('ACTIVA'))) return TENORES.activa[t] || TENORES.cartera_b[t] || '';
  if (carts.length && carts.every(c => c.includes('CARTERA_B'))) return TENORES.cartera_b[t] || '';
  return TENORES.otros[t] || '';
}

function saludoHora() {
  const h = new Date().getHours();
  return h < 12 ? 'Buenos días' : (h < 19 ? 'Buenas tardes' : 'Buenas noches');
}

// Tenor completo del SMS, con el banco puesto cuando se sabe por la cosecha
function lineaTenor(k) {
  const pl = plantillaTenor(k);
  if (!pl) return null;
  let bancoName = '{banco}';
  if (G.cosechas && G.cosechas.length > 0) {
    const hasCartera_G = G.cosechas.includes('CARTERA_G01');
    const hasCod_Ib = G.cosechas.includes('COD_IB01');
    if (hasCartera_G && hasCod_Ib) bancoName = 'Cartera_G/Cartera_I';
    else if (hasCartera_G) bancoName = 'Cartera_G';
    else if (hasCod_Ib) bancoName = 'Cartera_I';
  }
  return `"${pl.replace(/\{banco\}/g, bancoName)}"`;
}

// CARTERA_B Activa: todas las carteras de la estrategia son CARTERA_B Activa
const esActivaSola = () => { const c = carterasEfectivas(); return c.length > 0 && c.every(x => x.includes('ACTIVA')); };

function textoResumen(k) {
  const s = CS[k], u = currentUniq || {}, o = resOpc(k);
  const canal = CANAL_RES[k] || { tit:'📌 ' + k, en:'la estrategia' };
  const activa = carterasEfectivas().some(c => c.includes('ACTIVA'));
  const L = [];

  if (o.saludo) L.push(`${saludoHora()} equipo, se creó la siguiente estrategia:`);
  if (o.correccion) L.push(`Hubo una corrección en ${canal.en}`);

  const sms = !!canal.sms;
  const conHora = sms || !!canal.hora;      // SMS y Correos llevan hora de envío
  L.push(canal.tit + (conHora && o.hora.trim() ? ` (${o.hora.trim()})` : ''));

  const lista = (sel, todos, f = bonito) => esTodos(sel, todos || []) ? 'Todos' : unir(sel.map(f));
  const campo = (etq, val) => L.push(`- ${etq}: ${val}`);

  // Cartera_A: qué cosecha(s) toca la estrategia. Sale del servidor con TODOS los filtros
  // (globales + de la pestaña); si el resumen es de otra pestaña, de la cosecha global elegida.
  const cos = cosechasResumen(k);
  if (cos) campo('🌾 Cosecha', cos);

  if (esActivaSola()) {
    // CARTERA_B Activa (2026-11-23): un solo formato en todas las pestañas. Siempre Producto y Días mora;
    // lo demás solo si se eligió algo. Orden: Producto, Prioridad, Estado contacto, Tipo inicio de
    // gestión, Días mora, (otros filtros elegidos) y, en SMS, el Tenor completo.
    // Días mora = los días exactos del filtro «Días de Mora» de Activa (aún sin los tramos).
    campo('📦 Producto', lista(s.productos, u.productos));
    if (s.prioridades.length && !esTodos(s.prioridades, u.prioridades || [])) campo('🏷️ Prioridad', lista(s.prioridades, u.prioridades, clasif));
    if (s.mecs.length && !esTodos(s.mecs, u.mecs || [])) campo('📞 Estado contacto', lista(s.mecs, u.mecs));
    if (s.tipos.length && !esTodos(s.tipos, u.tipos || [])) campo('🔎 Tipo inicio de gestión', lista(s.tipos, u.tipos));
    campo('📅 Días mora', esTodos(s.moras, u.moras || []) ? 'Todos'
        : (rangoNum(s.moras, u.moras || [], { desde: n => `${n} en adelante`, hasta: n => `hasta el día ${n}`, entre: (a, b) => `del ${a} al ${b}` }) || unir(s.moras.map(bonito))));
    if (s.caps.length) campo('💰 Rango capital', esTodos(s.caps, u.caps || []) ? 'Todos' : rangoCapital(s.caps, u.caps || []));
    if (topNActivo(s) && currentStats.score_col) campo('🏆 Top N', `los ${fmt(topNActivo(s))} clientes de mayor ${nombreScore(currentStats.score_col)}`);
    if (sms) { const ten = lineaTenor(k); if (ten) campo('💬 Tenor', ten); }
  } else if (sms) {
    // Deudores (Nuevos / Antiguos): solo si se eligió uno. Ya no sale «Deudores: Todos» (2026-11-23).
    if ((u.nuevos || []).length && s.nuevos.length && !esTodos(s.nuevos, u.nuevos))
      campo('👥 Deudores', unir(s.nuevos.map(v => v === 'SI' ? 'Nuevos' : 'Antiguos')));
    // CARTERA_B Activa: Producto y Prioridad siempre, igual que en los demás canales (2026-11-23)
    if (activa) {
      campo('📦 Producto', lista(s.productos, u.productos));
      campo('🏷️ Prioridad', lista(s.prioridades, u.prioridades, clasif));
    }
    // Filtros añadidos para SMS (versión de Analista, 5-nov)
    if (s.tipos.length && !esTodos(s.tipos, u.tipos || [])) campo('🔎 Tipo inicio de gestión', lista(s.tipos, u.tipos));
    if (s.caps.length) campo('💰 Rango capital', esTodos(s.caps, u.caps || []) ? 'Todos' : rangoCapital(s.caps, u.caps || []));
    if (!activa && s.prioridades.length) campo('🏷️ Prioridad', lista(s.prioridades, u.prioridades, clasif));
    if (s.moras.length) campo('📅 Días mora', esTodos(s.moras, u.moras || []) ? 'Todos'
        : (rangoNum(s.moras, u.moras || [], { desde: n => `${n} en adelante`, hasta: n => `hasta el día ${n}`, entre: (a, b) => `del ${a} al ${b}` }) || unir(s.moras.map(bonito))));
    if ((s.rangosMora || []).length) campo('⏳ Rango días mora', esTodos(s.rangosMora, u.rangosMora || []) ? 'Todos' : unir(s.rangosMora.map(v => v === '0' ? '0 (al día o sin dato)' : v)));
    if ((s.rangosMontoCamp || []).length) campo('🎯 Monto campaña', esTodos(s.rangosMontoCamp, u.rangosMontoCamp || []) ? 'Todos' : unir(s.rangosMontoCamp));
    if (topNActivo(s) && currentStats.score_col) campo('🏆 Top N', `los ${fmt(topNActivo(s))} clientes de mayor ${nombreScore(currentStats.score_col)}`);

    // TAREA-095 (Analista 2026-11-26): a quién, a qué teléfonos y qué se quitó, en texto corto
    const cli = lineaClientes(k);
    if (cli) campo('🎯 Clientes', cli);
    campo('📞 Teléfonos', lineaTelefonos(s, u));
    const exc = lineaExcluidos(s);
    if (exc) campo('🚫 Excluidos', exc);

    const ten = lineaTenor(k);
    if (ten) campo('💬 Tenor', ten);

  } else {
    // Lógica original conservada para canales No-SMS (Predictivo, IVR, etc.)
    if (activa) {
      campo('📦 Producto', lista(s.productos, u.productos));
      campo('📅 Días mora', esTodos(s.moras, u.moras || []) ? 'Todos'
        : (rangoNum(s.moras, u.moras || [], { desde: n => `${n} en adelante`, hasta: n => `hasta el día ${n}`, entre: (a, b) => `del ${a} al ${b}` }) || unir(s.moras.map(bonito))));
      campo('🏷️ Prioridad', lista(s.prioridades, u.prioridades, clasif));
    } else {
      if ((u.nuevos || []).length) campo('👥 Deudores', lista(s.nuevos, u.nuevos, v => v === 'SI' ? 'Nuevos' : 'Antiguos'));
      if (s.productos.length) campo('📦 Producto', lista(s.productos, u.productos));
      if (s.prioridades.length) campo('🏷️ Prioridad', lista(s.prioridades, u.prioridades, clasif));
    }
    if (s.mecs.length)  campo('📞 Estado contacto', lista(s.mecs, u.mecs));
    if (s.tipos.length && !esTodos(s.tipos, u.tipos || [])) campo('🔎 Tipo inicio de gestión', lista(s.tipos, u.tipos));   // solo con selección explícita
    if ((s.rangosMora || []).length) campo('⏳ Rango días mora', esTodos(s.rangosMora, u.rangosMora || []) ? 'Todos' : unir(s.rangosMora.map(v => v === '0' ? '0 (al día o sin dato)' : v)));
    if ((s.rangosMontoCamp || []).length) campo('🎯 Monto campaña', esTodos(s.rangosMontoCamp, u.rangosMontoCamp || []) ? 'Todos' : unir(s.rangosMontoCamp));
    if (s.anios.length) campo('🗓️ Años castigo', esTodos(s.anios, u.anios || []) ? 'Todos'
        : (rangoNum(s.anios, u.anios || [], { desde: n => `${n} en adelante`, hasta: n => `hasta ${n}`, entre: (a, b) => `${a} a ${b}` }) || unir(s.anios.map(bonito))));
    if (topNActivo(s) && currentStats.score_col) campo('🏆 Top N', `los ${fmt(topNActivo(s))} clientes de mayor ${nombreScore(currentStats.score_col)}`);
    if (s.caps.length)  campo('💰 Rango capital', esTodos(s.caps, u.caps || []) ? 'Todos' : rangoCapital(s.caps, u.caps || []));
  }

  // SMS: asesoras, clientes y mensajes (lo cuenta el servidor)
  const c = sms ? calcVigente(k) : null;
  if (c) {
    const ops = c.operadores || [];
    if (ops.length > 0) {
      L.push('');
      L.push('📱 Operadores:');
      let totClientes = 0;
      let totMsjs = 0;

      ops.forEach(op => {
        const n = op.nombre || '';
        const nro = op.nro || '';
        const cli = op.clientes !== undefined ? op.clientes : 0;
        const pct = op.porcentaje !== undefined ? op.porcentaje : 0;
        const msj = op.mensajes !== undefined ? op.mensajes : 0;
        const asig = op.asignados !== undefined ? op.asignados : 0;
        const bols = op.bolsa !== undefined ? op.bolsa : 0;

        totClientes += cli;
        totMsjs += msj;

        L.push(`- ${n} - ${nro}: ${fmt(cli)} clientes · ${fmt(msj)} SMS`);
        L.push(`   ↳ ${fmt(asig)} asignados + ${fmt(bols)} de la bolsa`);
      });

      totClientes = c.total_clientes || totClientes;
      totMsjs = c.total_mensajes || c.mensajes || totMsjs;
      L.push(`- Total: ${fmt(totClientes)} clientes · ${fmt(totMsjs)} SMS`);
    }
  }

  if (k === 'correos') {
    if (s.ranks.length && !esTodos(s.ranks, u.ranks || []))
      campo('📨 Nº de correo', `${unir(s.ranks)} (1 = el más reciente del cliente)`);
    // Lo que sale en el archivo: el conteo del último export con estos mismos filtros,
    // o el de la pantalla (los filtros de Correos ya cuentan correos únicos).
    const c = calcVigente(k);
    const vivo = CUR_TAB === k && currentStats ? currentStats : null;
    const nCorreos  = c ? c.registros : (vivo ? vivo.uni_tel : null);
    const nClientes = c ? c.clientes  : (vivo ? vivo.uni_doc : null);
    if (nCorreos !== null && nCorreos !== undefined)
      L.push(`- 📧 Total: ${fmt(nClientes || 0)} clientes · ${fmt(nCorreos)} correos`);
  }

  return L.join('\n');
}

const COSECHA_VACIA_JS = new Set(['', '0', '-', 'NA', 'N/A', 'SIN COSECHA', 'SIN DATO', 'SIN_COSECHA']);
const esCosecha = c => !COSECHA_VACIA_JS.has(String(c).trim().toUpperCase());
const esCartera_A = () => { const c = carterasEfectivas(); return c.length > 0 && c.every(x => x.includes('CARTERA_A')); };

// Analista 2026-11-19: en Cartera_A la cosecha se agrupa por banco: CARTERA_E01, CARTERA_E02… -> CARTERA_E y
// COD_DQ01, COD_DQ02… -> COD_DQ (se quita el número del final). El filtro de cosechas no cambia.
const grupoCosecha = c => { const t = String(c).trim().toUpperCase(); return t.replace(/[\s_-]*\d+$/, '') || t; };

// Cosechas que toca la estrategia de la pestaña k: { lista } | { todas: true } | { ninguna: true },
// o null si no aplica. Sale en Cartera_A (todas las pestañas) y, desde el 19-nov, en Correos de
// cualquier cartera que tenga cosecha.
function cosechasEstrategia(k) {
  const cartera_a = esCartera_A();
  if (!cartera_a && k !== 'correos') return null;
  const todas = (currentUniq.cosechas || []).filter(esCosecha);
  if (!todas.length) return null;
  const vivo = (CUR_TAB === k && currentStats && Array.isArray(currentStats.cosechas_estrategia))
    ? currentStats.cosechas_estrategia : null;
  const sel = (vivo || (G.cosechas || [])).filter(esCosecha);
  if (vivo && !sel.length) return { ninguna: true };
  if (esTodos(sel, todas)) return { todas: true };
  return { lista: cartera_a ? [...new Set(sel.map(grupoCosecha))] : sel };
}

// Texto de la línea Cosecha del resumen, o null si no aplica (otra cartera o base sin cosechas).
function cosechasResumen(k) {
  const c = cosechasEstrategia(k);
  if (!c) return null;
  if (c.ninguna) return 'Ninguna (la estrategia no tiene clientes con cosecha)';
  return c.todas ? 'Todas' : unir(c.lista);
}

// Cosecha para el nombre del archivo ('' si no aplica, son todas o ninguna), ej. 'CARTERA_E' o 'CARTERA_E-COD_DQ'.
function cosechaArchivo(k) {
  const c = cosechasEstrategia(k);
  if (!c || !c.lista || !c.lista.length) return '';
  const t = c.lista.join('-').replace(/[\\/:*?"<>|]+/g, '-');
  return t.length <= 40 ? t : '';
}

function panelResumen(k) {
  const o = resOpc(k), sms = !!(CANAL_RES[k] || {}).sms;
  const conHora = sms || !!(CANAL_RES[k] || {}).hora;
  const chk = (campo, txt) =>
    `<label class="res-chk"><input type="checkbox" ${o[campo] ? 'checked' : ''} onchange="setResOpc('${k}','${campo}',this.checked)"/>${txt}</label>`;
  return `
    <div class="blk res-blk">
      <div class="blktit">📝 Resumen de estrategia</div>
      <div class="res-opc">
        ${conHora ? `<label class="res-hora">Hora de envío
          <input class="inp inpsm" id="i_rh_${k}" placeholder="12:30pm" value="${esc(o.hora)}" oninput="setResOpc('${k}','hora',this.value)"/></label>` : ''}
        ${chk('saludo', 'Saludo al equipo')}
        ${chk('correccion', 'Es una corrección')}
        ${chk('txt', 'Bajar .txt al exportar')}
        ${chk('rep', 'Bajar reporte al exportar')}
        ${sms ? `<label class="res-hora">🎯 Clientes (opcional)
          <input class="inp inpsm" id="i_rcli_${k}" placeholder="Vacío = sale de la Tipificación" value="${esc(o.clientes || '')}"
            oninput="setResOpc('${k}','clientes',this.value)"/></label>` : ''}
      </div>
      <pre class="res-pre" id="resumenTxt"></pre>
      <div class="fhint" id="resumenHint"></div>
      <div class="res-btns">
        <button class="brst" onclick="copiarResumen(event)">📋 Copiar</button>
        <button class="brst" onclick="descargarResumen('${k}')">⬇️ Descargar .txt</button>
        <button class="brst" onclick="reporteCh('${k}', false, event)" title="Reporte en Excel con los filtros de ahora (no baja la estrategia)">📊 Reporte</button>
        ${sms ? `<button class="brst" onclick="calcularResumen('${k}', event)">🔄 Calcular mensajes</button>` : ''}
      </div>
    </div>`;
}

function setResOpc(k, campo, val) { resOpc(k)[campo] = val; pintarResumen(); }

function pintarResumen() {
  const el = document.getElementById('resumenTxt');
  if (!el || !CS[CUR_TAB]) return;
  el.textContent = textoResumen(CUR_TAB);
  const hint = document.getElementById('resumenHint');
  if (hint) {
    const falta = (CANAL_RES[CUR_TAB] || {}).sms && !calcVigente(CUR_TAB);
    hint.textContent = falta
      ? 'El nº de mensajes y el operador se agregan al exportar o con «Calcular mensajes» (cuenta solo los mensajes que se pueden armar).'
      : '';
  }
}

async function calcularResumen(k, ev) {
  const btn = ev && ev.target, txt = btn ? btn.innerHTML : '';
  if (btn) { btn.innerHTML = 'Calculando...'; btn.disabled = true; }
  readTabInputs(CUR_TAB);
  const firma = firmaResumen(k);
  try {
    const res = await fetch('/resumen', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ key: k, tenor: CS[k].tenor || '1', g_carteras: G.carteras, g_cosechas: G.cosechas,
                             channel_filters: CS[k], is_consolidados: false, base: baseDe(k) })
    });
    const data = await res.json();
    if (data.error) { alert(data.error); return; }
    RES_CALC[k] = { firma, data };
    pintarResumen();
  } catch (e) {
    alert('Error al calcular: ' + e.message);
  } finally {
    if (btn) { btn.innerHTML = txt; btn.disabled = false; }
  }
}

async function copiarResumen(ev) {
  const texto = textoResumen(CUR_TAB);
  const btn = ev && ev.target, txt = btn ? btn.innerHTML : '';
  try {
    await navigator.clipboard.writeText(texto);
  } catch (e) {
    const ta = document.createElement('textarea');
    ta.value = texto; document.body.appendChild(ta); ta.select();
    document.execCommand('copy'); document.body.removeChild(ta);
  }
  if (btn) { btn.innerHTML = '✅ Copiado'; setTimeout(() => { btn.innerHTML = txt; }, 1500); }
}

function descargarResumen(k) {
  const ch = CHS.concat([CH_CORREOS]).find(c => c.key === k);
  const nombre = (ch ? ch.name : k).replace(/[^A-Za-z0-9]+/g, '_').replace(/^_|_$/g, '');
  const hoy = new Date();
  const f = `${hoy.getFullYear()}-${String(hoy.getMonth() + 1).padStart(2, '0')}-${String(hoy.getDate()).padStart(2, '0')}`;
  const blob = new Blob(['\ufeff' + textoResumen(k).replace(/\n/g, '\r\n')], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  const std = CODIGO_HT[k] ? nombreArchivoStd(k) : '';   // TAREA-078: mismo nombre que la estrategia
  a.href = url; a.download = std ? `Resumen_${std}.txt`
    : conCartera(`Resumen_${nombre}_${f}.txt`, k === 'correos' ? etiquetaCorreos() : undefined);
  document.body.appendChild(a); a.click(); document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

// =============================================================================
// ASESORES MANUAL_CRM_SISTEMA
// Checklist de Gestor_id -> primer nombre. Los desmarcados (CS.mans.gestoresOff)
// pierden sus clientes en el Excel. El reparto es SIEMPRE parejo entre todos los clientes
// (2026-11-24: se quitó «Solo sus clientes»): los clientes sin gestor y el exceso se reparten al
// azar, en partes iguales por documento, entre los marcados (lo hace el servidor). Solo no se
// reparten los clientes de los asesores desmarcados: esos salen.
// Al marcar/desmarcar se recalculan los contadores de arriba y lo que le queda a cada uno.
// =============================================================================

let GEST_DATA = null;   // ultima respuesta de /gestores_manual
let gestSeq = 0;        // descarta respuestas viejas si se cambian filtros rapido

async function cargarGestores() {
  const k = 'mans';
  const my = ++gestSeq;
  const payload = {
    g_carteras: G.carteras,
    g_cosechas: G.cosechas,
    channel_filters: CS[k],
    base: baseDe(k)
  };
  try {
    const res = await fetch('/gestores_manual', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (my !== gestSeq || data.error) return;
    GEST_DATA = data;
    const el = document.getElementById('gestBox');
    if (el) el.innerHTML = htmlGestores();
  } catch (e) { console.error(e); }
}

function htmlGestores() {
  const d = GEST_DATA;
  if (!d) return `<span class="fhint">Cargando asesores…</span>`;
  if (!d.db) return `<span class="fhint" style="color:#f08060;font-weight:600">&#9888;&#65039; Sin conexión a la BD Crm_Sistema: no se puede elegir asesores (salen todos los clientes). Pulsa «Conectar a la base de datos» (arriba a la derecha) antes de exportar.</span>`;
  if (!d.gestores.length) return `<span class="fhint">No hay asesores en campana_gestor para las campañas filtradas: salen todos los clientes.</span>`;

  // Cada marcado muestra con cuántos clientes sale en el Excel (su cupo tras el reparto) y cuántos
  // eran suyos; el desmarcado sale como «fuera».
  const items = d.gestores.map(g => `
      <label class="gest-it${g.on ? ' on' : ''}">
        <input type="checkbox" ${g.on ? 'checked' : ''} onchange="toggleGestor('${esc(g.id)}', this.checked)"/>
        <span class="gest-nom">${esc(g.nombre)}</span>
        <span class="gest-id">ID ${esc(g.id)}<br>${fmt(g.asignados)} propios</span>
        <span class="gest-cnt">${g.on ? `${fmt(g.queda ?? g.asignados)} clientes` : 'fuera'}</span>
      </label>`).join('');

  const n = d.seleccionados;
  let pie;
  if (!n) {
    pie = `<b style="color:#D85A30">Marca al menos un asesor para poder exportar.</b>`;
  } else {
    // Reparto parejo de CLIENTES entre los asesores marcados (2026-11-12): cada uno queda con q o q+1
    const t = d.total_export, q = Math.floor(t / n), r = t % n;
    pie = `Los clientes se reparten parejo entre ${n} asesor${n > 1 ? 'es' : ''}: `
        + `${r ? `${fmt(q)} o ${fmt(q + 1)}` : fmt(q)} clientes a cada uno `
        + `(cada cliente se queda con su asesor mientras no pase ese cupo; el resto, al azar).`;
    pie += ` Se exportarán ${fmt(d.total_export)} clientes.`;
    if (d.quitados) pie += ` Salen ${fmt(d.quitados)} clientes de los asesores desmarcados.`;
  }

  return `
      <div class="gest-acc">
        <button class="bsm" onclick="gestTodos(true)">Marcar todos</button>
        <button class="bsm" onclick="gestTodos(false)">Desmarcar todos</button>
      </div>
      <div class="gest-grid">${items}</div>
      <div class="fhint">${pie} Si desmarcas a un asesor, sus clientes asignados salen del Excel.</div>`;
}

function toggleGestor(id, on) {
  const off = CS.mans.gestoresOff;
  const i = off.indexOf(id);
  if (on && i >= 0) off.splice(i, 1);
  if (!on && i < 0) off.push(id);
  updateFilters();   // 2026-11-20: contadores, lista de asesores y resumen sin los desmarcados
}

function gestTodos(on) {
  CS.mans.gestoresOff = on ? [] : (GEST_DATA ? GEST_DATA.gestores.map(g => g.id) : []);
  updateFilters();
}

// =============================================================================
// ASESORAS PARA SMS (corto y largo)
// Con la BD Crm_Sistema (Analista 2026-11-19), igual que Manual_Crm_Sistema: solo las asesoras ACTIVAS en
// campana_gestor para las campañas de cada cartera. Su número sale de asesoras_sms.json y la
// que no tiene número va con el de Asesora_Principal. Sin BD: las de asesoras_sms.json, como antes.
// Desmarcar a una asesora (ej. no vino) saca a sus clientes del SMS. "Numero en el mensaje":
// el de cada asesora (la bolsa se reparte entre las marcadas) o Asesora_Principal para todos.
// El calculo lo hace el servidor (/asesoras_sms y el export usan plan_sms()).
// =============================================================================
const SMS_Revision = {};     // por pestaña: ultima respuesta de /asesoras_sms
let smsAsSeq = 0;

async function cargarAsesorasSms(k) {
  const my = ++smsAsSeq;
  try {
    const res = await fetch('/asesoras_sms', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ g_carteras: G.carteras, g_cosechas: G.cosechas, channel_filters: CS[k], base: baseDe(k) })
    });
    const data = await res.json();
    if (my !== smsAsSeq || data.error) return;
    SMS_AS[k] = data;
    const el = document.getElementById('smsAsBox');
    if (el && CUR_TAB === k) el.innerHTML = htmlAsesorasSms(k);
    if (CUR_TAB === k) pintarPrevTenor(k);   // el nº de ejemplo sale de las asesoras marcadas
  } catch (e) { console.error(e); }
}

function htmlAsesorasSms(k) {
  const d = SMS_AS[k], s = CS[k];
  if (!d) return `<span class="fhint">Cargando asesoras…</span>`;
  const asesora_principal = s.nroModo === 'asesora_principal';
  const items = d.asesoras.map(a => `
      <label class="gest-it${a.on ? ' on' : ''}">
        <input type="checkbox" ${a.on ? 'checked' : ''} onchange="toggleAsesoraSms('${k}','${esc(idAsesoraSms(a))}', this.checked)"/>
        <span class="gest-nom">${esc(a.nombre)}</span>
        <span class="gest-id" title="${esc(idsAsesoraSms(a, d))}">${idsAsesoraSms(a, d) ? esc(idsAsesoraSms(a, d)) + '<br>' : ''}${esc(a.nro_txt || a.nro)}</span>
        <span class="gest-cnt">${fmt(a.asignados)} clientes</span>
      </label>`).join('');
  const pill = (modo, txt) => `<label class="pill${s.nroModo === modo ? ' on' : ''}" onclick="setNroModoSms('${k}','${modo}')"><span class="pdot" style="background:var(--ac)"></span>${txt}</label>`;
  const off = d.asesoras.filter(a => !a.on);
  let pie = off.length ? `No se envía a ${fmt(d.quitados)} clientes de ${off.map(a => esc(a.nombre)).join(', ')}.`
                       : 'Se envía a los clientes de todas las asesoras.';
  if (d.bolsa) pie += asesora_principal ? ` ${fmt(d.bolsa)} clientes sin asesora propia también van con Asesora_Principal.`
                            : ` ${fmt(d.bolsa)} clientes sin asesora propia se reparten entre las marcadas de su cartera, primero a las que tienen menos clientes, hasta emparejarlas (si no queda ninguna: Asesora_Principal).`;
  if (!asesora_principal && d.db && d.asesoras.some(a => /Asesora_Principal/.test(a.nro_txt || '')))
    pie += ' Las asesoras activas sin número en asesoras_sms.json van con el número de Asesora_Principal.';
  if ((d.sin_activas || []).length)
    pie += ` ${esc(unir(d.sin_activas))}: sin asesoras activas en la campaña, sus clientes van con el número por defecto de la cartera (o el de Asesora_Principal).`;
  const aviso = d.db === false
    ? `<div class="fhint" style="color:#f08060;font-weight:600;margin-bottom:8px">&#9888;&#65039; Sin conexión a la BD Crm_Sistema: se muestran las asesoras de asesoras_sms.json, estén o no activas en la campaña. Pulsa «Conectar a la base de datos» (arriba a la derecha) antes de exportar.</div>`
    : '';
  const vacio = d.db
    ? `<span class="fhint">No hay asesoras activas en campana_gestor para las campañas filtradas: los SMS van con el número por defecto de la cartera (o el de Asesora_Principal).</span>`
    : `<span class="fhint">Estas carteras no tienen asesoras con número en asesoras_sms.json.</span>`;
  return `
      ${aviso}${d.asesoras.length ? `<div class="gest-acc">
        <button class="bsm" onclick="asesorasSmsTodas('${k}', true)">Marcar todas</button>
        <button class="bsm" onclick="asesorasSmsTodas('${k}', false)">Desmarcar todas</button>
      </div>
      <div class="gest-grid">${items}</div>` : vacio}
      <div class="frow" style="margin-top:10px">
        <span class="flb">Número que va en el mensaje</span>
        <div class="pills">${pill('asesoras', 'Repartir: el de cada asesora')}${pill('asesora_principal', `Asesora_Principal · ${esc(d.nro_asesora_principal)}`)}</div>
      </div>
      <div class="fhint">${pie} Se enviará a ${fmt(d.clientes)} clientes. Si una asesora no vino, desmárcala: sus clientes no reciben SMS.</div>`;
}

// Con la BD el checklist va por Persona_id (una asesora puede tener un número por cartera); sin BD, por número.
const idAsesoraSms = a => String(a.id ?? a.nro);
// Con la BD: «ID <idPersona> · op <operador_id>», para ponerla en asesoras_sms.json
// ('personas' o 'operadores'). Sin BD no hay idPersona: solo se ve el número.
const idsAsesoraSms = (a, d) => (d && d.db)
  ? `ID ${a.id}${(a.ops || []).length ? ' · op ' + a.ops.join(', ') : ''}` : '';

function toggleAsesoraSms(k, id, on) {
  const off = CS[k].smsOff, i = off.indexOf(id);
  if (on && i >= 0) off.splice(i, 1);
  if (!on && i < 0) off.push(id);
  updateFilters();   // Analista 2026-11-19: contadores, lista y resumen sin los clientes de las desmarcadas
}

function asesorasSmsTodas(k, on) {
  CS[k].smsOff = on ? [] : ((SMS_AS[k] || {}).asesoras || []).map(idAsesoraSms);
  updateFilters();
}

function setNroModoSms(k, modo) {
  CS[k].nroModo = modo;
  cargarAsesorasSms(k);
  pintarResumen();
}

// ── Top N clientes por score (TAREA-058) ─────────────────────────────────────
// Se aplica en el servidor al final de todos los filtros de la pestaña: de los
// clientes que quedan, deja los N de mayor score con todos sus teléfonos.
// Score = el Score de Crm_Sistema (obligacion.Score, lo escribe la noche; TAREA-078) si la base lo
// trae; si no, score_modelo (modelo Cartera_A); si no, valor_negociacion del motor de priorización.
// Sin ninguna de esas columnas el bloque no aparece.
function topNActivo(s) { const n = parseInt(s.topN, 10); return Number.isFinite(n) && n > 0 ? n : 0; }
const nombreScore = col => (col === 'score' ? 'Score de Crm_Sistema' : col);

function htmlTopN(k, s) {
  const col = nombreScore(currentStats.score_col);
  if (!col) return '';
  const N = topNActivo(s), b = currentStats.top_n_base;
  const hint = N && b
    ? `Quedan ${fmt(currentStats.uni_doc)} de ${fmt(b.con_score)} clientes con ${col} que cumplen los demás filtros` +
      (b.sin_score ? ` (${fmt(b.sin_score)} sin ${col} quedan fuera).` : '.')
    : `Vacío = apagado. Ej: 500 → de los clientes que quedan con todos los filtros (y sin alarmas/pagos), deja los 500 de mayor ${col} con sus teléfonos.`;
  return `
    <div class="blk">
      <div class="blktit">🏆 Top N clientes por ${esc(col)} ${N ? '<span style="font-size:9px;background:var(--ac);color:#fff;padding:2px 6px;border-radius:10px;margin-left:6px">ACTIVO</span>' : ''}</div>
      <div class="rr">
        <input class="inp inpsm" type="number" min="1" step="1" id="i_tn_${k}" placeholder="Ej: 500" value="${esc(s.topN)}" onchange="readTabInputs('${k}');updateFilters()"/>
        <span class="fhint">clientes · se aplica al final, sobre los filtros elegidos</span>
      </div>
      <div class="fhint" style="margin-top:6px">${hint}</div>
    </div>`;
}
