"""
CARTERA_B Dashboard Generator
Genera un HTML auto-contenido. Abrelo en Chrome/Edge y arrastra tu CSV.

Uso:  python generar_dashboard.py
"""
import os

HTML = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1.0"/>
<title>Dashboard de Estrategia</title>
<link rel="preconnect" href="https://fonts.googleapis.com"/>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet"/>
<script src="https://cdnjs.cloudflare.com/ajax/libs/PapaParse/5.4.1/papaparse.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js"></script>
<style>
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
:root{
  --bg:#0f1117;--bg2:#181c27;--bg3:#1e2333;--bg4:#242840;
  --b:rgba(255,255,255,.07);--b2:rgba(255,255,255,.13);
  --t:#e8eaf0;--t2:#8b90a0;--t3:#4e5364;
  --ac:#1D9E75;--acb:rgba(29,158,117,.12);
  --r:12px;--rs:8px;--rx:6px;
}
body{font-family:'Inter',sans-serif;background:var(--bg);color:var(--t);margin:0}
.app{width:100%;max-width:1100px;margin:0 auto;padding:2rem 1.25rem 1rem;min-height:100vh;display:flex;flex-direction:column}

/* header */
.hdr{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px;margin-bottom:2rem}
.logo{display:flex;align-items:center;gap:10px}
.ldot{width:10px;height:10px;border-radius:50%;background:var(--ac);box-shadow:0 0 10px var(--ac)}
.ltit{font-size:18px;font-weight:600;letter-spacing:-.02em}
.lsub{font-size:12px;color:var(--t2);margin-top:2px}

/* upload */
.upz{border:2px dashed var(--b2);border-radius:var(--r);padding:4rem 2rem;text-align:center;cursor:pointer;transition:all .2s;background:var(--bg2);margin-bottom:1rem}
.upz:hover,.upz.drag{border-color:var(--ac);background:rgba(29,158,117,.04)}
.upz .ico{font-size:44px;margin-bottom:14px;display:block}
.upz .tit{font-size:15px;font-weight:500;margin-bottom:6px}
.upz .sub{font-size:12px;color:var(--t2)}
.errbox{background:rgba(216,90,48,.1);color:#f08060;border:1px solid rgba(216,90,48,.2);border-radius:var(--rs);padding:10px 14px;font-size:13px;margin-bottom:1rem}

/* topbar */
.tbar{display:flex;align-items:center;justify-content:space-between;margin-bottom:1.25rem;flex-wrap:wrap;gap:8px}
.tinfo{font-size:12px;color:var(--ac);font-weight:500}
.bsm{font-size:11px;padding:5px 14px;border-radius:20px;border:1px solid var(--b2);background:var(--bg3);color:var(--t2);cursor:pointer;transition:all .15s}
.bsm:hover{border-color:var(--b2);color:var(--t);background:var(--bg4)}

/* section title */
.stit{font-size:11px;font-weight:600;color:var(--t2);text-transform:uppercase;letter-spacing:.07em;margin-bottom:10px;display:flex;align-items:center;gap:8px}
.stit::after{content:'';flex:1;height:1px;background:var(--b)}

/* panel */
.panel{background:var(--bg2);border:1px solid var(--b);border-radius:var(--r);margin-bottom:1.25rem;overflow:hidden}
.phdr{display:flex;align-items:center;gap:10px;padding:12px 16px;cursor:pointer;user-select:none;transition:background .15s}
.phdr:hover{background:var(--bg3)}
.ptit{font-size:13px;font-weight:500;flex:1}
.pbody{border-top:1px solid var(--b);padding:16px;display:none}
.pbody.open{display:block}

/* inputs */
.inp{background:var(--bg3);border:1px solid var(--b);border-radius:var(--rx);color:var(--t);font-size:12px;padding:7px 10px;font-family:'Inter',sans-serif;outline:none;transition:border-color .15s;width:100%}
.inp:focus{border-color:var(--ac)}
.inpsm{max-width:110px}
.rr{display:flex;gap:8px;align-items:center}
.flb{font-size:10px;font-weight:600;color:var(--t2);text-transform:uppercase;letter-spacing:.06em;margin-bottom:6px;display:block}
.fhint{font-size:10px;color:var(--t3);margin-top:4px;line-height:1.4}
.frow{margin-bottom:14px}
.frow:last-child{margin-bottom:0}
.fgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:20px}
.fsep{height:1px;background:var(--b);margin:14px 0}

/* pills */
.pills{display:flex;flex-wrap:wrap;gap:6px}
.pill{display:inline-flex;align-items:center;gap:5px;padding:5px 12px;border-radius:20px;border:1px solid var(--b);background:var(--bg3);font-size:11px;color:var(--t2);cursor:pointer;transition:all .15s;user-select:none}
.pill.on{border-color:var(--ac);background:var(--acb);color:var(--ac);font-weight:500}

/* buttons */
.baply{font-size:12px;padding:7px 20px;border-radius:20px;border:none;background:var(--ac);color:#fff;cursor:pointer;font-weight:500;transition:opacity .15s;display:inline-flex;align-items:center;gap:6px}
.baply:hover{opacity:.85}
.bexp{background:#2a5e44;border:1px solid #3c825f;}
.bexp:hover{background:#327151;}
.brst{font-size:12px;padding:7px 14px;border-radius:20px;border:1px solid var(--b2);background:transparent;color:var(--t2);cursor:pointer;transition:all .15s}
.brst:hover{color:var(--t);border-color:var(--t2)}

/* tabs */
.tabs{display:flex;gap:4px;overflow-x:auto;padding-bottom:10px;margin-bottom:10px;border-bottom:1px solid var(--b)}
.tab{padding:10px 20px;border-radius:var(--rx) var(--rx) 0 0;font-size:13px;font-weight:500;color:var(--t2);cursor:pointer;background:var(--bg2);border:1px solid transparent;border-bottom:none;transition:all .2s;white-space:nowrap}
.tab:hover{background:var(--bg3);color:var(--t)}
.tab.active{background:var(--bg3);color:var(--t);border-color:var(--b);position:relative}
.tab.active::after{content:'';position:absolute;bottom:-11px;left:0;right:0;height:1px;background:var(--bg3)}

/* tab content */
.tc{background:var(--bg3);border:1px solid var(--b);border-radius:0 var(--rx) var(--rx) var(--rx);padding:20px;margin-top:-11px}
.tst{display:flex;gap:15px;align-items:center;background:var(--bg2);padding:15px;border-radius:var(--rx);border:1px solid var(--b);margin-bottom:20px;flex-wrap:wrap}
.tst-num{font-size:24px;font-weight:600;line-height:1}
.tst-num.dim{color:var(--t3)}
.tst-lb{font-size:10px;color:var(--t2);text-transform:uppercase;letter-spacing:.05em;margin-top:4px}
.tst-div{width:1px;height:30px;background:var(--b)}

/* section blocks inside tab */
.blk{background:var(--bg2);border:1px solid var(--b);border-radius:var(--rx);padding:16px;margin-bottom:16px}
.blktit{font-size:12px;font-weight:600;color:var(--t);margin-bottom:12px;display:flex;align-items:center;gap:8px}
.blktit::before{content:'';width:4px;height:12px;background:var(--ac);border-radius:2px}

/* debug box */
.dbg{background:rgba(55,138,221,.07);border:1px solid rgba(55,138,221,.2);border-radius:var(--rs);padding:10px 14px;font-size:11px;color:#6aacee;margin-bottom:1rem;line-height:1.8;font-family:monospace}
.footer{text-align:center;padding:12px 0 6px;font-size:8px;color:var(--ac);text-shadow:0 0 8px var(--ac),0 0 20px rgba(29,158,117,.3);letter-spacing:.06em;font-weight:500;margin-top:auto}
</style>
</head>
<body>
<div class="app">

<!-- Header -->
<header class="hdr">
  <div class="logo">
    <div class="ldot"></div>
    <div>
      <div class="ltit">Dashboard de Estrategia</div>
      <div class="lsub">Cobranza &mdash; Filtros individuales por canal</div>
    </div>
  </div>
</header>

<!-- Upload -->
<div id="upSec">
  <div class="upz" id="dropZ"
    onclick="document.getElementById('fInput').click()"
    ondragover="ondragov(event)" ondragleave="ondraglv(event)" ondrop="ondropf(event)">
    <span class="ico">&#128194;</span>
    <div class="tit" id="upTitle">Arrastra tus archivos CSV aqui</div>
    <div class="sub">Puedes seleccionar varios: Base principal, Alarmas.csv y Pagos.csv</div>
    <input style="display:none" id="fInput" type="file" accept=".csv" multiple onchange="onfinput(event)"/>
  </div>
  <div class="errbox" id="errBox" style="display:none"></div>
  <div style="font-size:12px;color:var(--t2);text-align:center" id="loadedFilesInfo"></div>
</div>

<!-- Dashboard -->
<div id="dash" style="display:none">
  <div class="tbar">
    <div class="tinfo" id="tinfo"></div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;">
      <button class="bsm" onclick="exportAll()">&#128190; Exportar Todos (CSV)</button>
      <button class="bsm" onclick="resetAll()">&#8592; Cambiar archivo</button>
    </div>
  </div>

  <!-- Debug info -->
  <div class="dbg" id="dbgBox" style="display:none"></div>

  <!-- GLOBAL FILTERS (Campaña) -->
  <div class="stit">Filtros Generales (Aplicados a todas las pestañas)</div>
  <div class="panel">
    <div class="phdr" onclick="document.getElementById('gbody').classList.toggle('open')">
      <span style="font-size:15px">&#127981;</span>
      <span class="ptit">Campaña y Cosecha</span>
      <span style="font-size:11px;color:var(--ac)">(Clic para expandir/ocultar)</span>
    </div>
    <div class="pbody open" id="gbody">
      <!-- Cartera -->
      <div class="frow">
        <span class="flb">Cartera &mdash; incluir solo estas (vacio = todas)</span>
        <div class="pills" id="gCarteraPills"></div>
      </div>
      <!-- Cosecha -->
      <div class="frow" style="margin-top:14px">
        <span class="flb">Cosecha &mdash; incluir solo estas (vacio = todas)</span>
        <div class="pills" id="gCosechaPills"></div>
      </div>
      <div class="fsep"></div>
      <button class="brst" onclick="clearGlobal()">Limpiar filtros generales</button>
    </div>
  </div>

  <!-- TABS -->
  <div class="stit">Filtros por Canal</div>
  <div class="tabs" id="tabsBar"></div>
  <div class="tc" id="tabContent"></div>
</div>

<footer class="footer">JIIP &copy; 2026</footer>
</div>

<script>
// ═══════════════════════════════════════════
// STATE
// ═══════════════════════════════════════════
let ROWS = [];
let EXCLUDE_DOCS = new Set();
let FILES_LOADED = { base: false, alarmas: false, pagos: false };
let G = { carteras:[], cosechas:[] };
let CS = {};
let CUR_TAB = 'gen';

const fmt = n => Number(n||0).toLocaleString('es-PE');
const esc = s => String(s).replace(/&/g,'&amp;').replace(/'/g,'&#39;').replace(/"/g,'&quot;').replace(/</g,'&lt;').replace(/>/g,'&gt;');

// CHANNELS
const CHS = [
  { key:'gen',  name:'General (Todo)' },
  { key:'man',  name:'Manual' },
  { key:'pred', name:'Predictivo' },
  { key:'ivr',  name:'IVR' },
  { key:'smsc', name:'SMS corto(CRM_SISTEMA-Proveedor_Sms1)' },
  { key:'smsl', name:'SMS largo (PROVEEDOR_SMS2)' }
];

function defaultCS() {
  return { 
    tipos:[], planes:[], tipoCtos:[], mecs:[],
    anios:[], cods:[], caps:[], segs:[], operadores:[], cuadrantes:[],
    fechaDe:'', fechaA:'', nroMin:'', nroMax:'', tenor:'1'
  };
}

// ═══════════════════════════════════════════
// PARSE EXCEL
// ═══════════════════════════════════════════
function getCol(row, ...candidates) {
  const keys = Object.keys(row);
  for (const c of candidates) {
    const found = keys.find(k => k.trim().toLowerCase() === c.trim().toLowerCase());
    if (found !== undefined) return row[found];
  }
  return '';
}

function capRank(str) {
  const s = String(str || '').trim();
  const m = s.match(/^(\d)/);
  return m ? parseInt(m[1]) : 0;
}

function parseDate(v) {
  if (!v && v !== 0) return null;
  if (typeof v === 'number') {
    const d = new Date(Math.round((v - 25569) * 86400 * 1000));
    return isNaN(d) ? null : d.toISOString().slice(0,10);
  }
  const s = String(v).trim();
  if (!s) return null;
  if (/^\d{4}-\d{2}-\d{2}/.test(s)) return s.slice(0,10);
  if (/^\d{2}\/\d{2}\/\d{4}/.test(s)) {
    const [dd,mm,yy] = s.split('/');
    return `${yy}-${mm}-${dd}`;
  }
  if (/^\d{1,2}\/\d{1,2}\/\d{2,4}/.test(s)) {
    const p = s.split('/');
    const y = p[2].length===2 ? '20'+p[2] : p[2];
    return `${y}-${p[1].padStart(2,'0')}-${p[0].padStart(2,'0')}`;
  }
  const d = new Date(s);
  return isNaN(d) ? null : d.toISOString().slice(0,10);
}

function parseRow(r) {
  const seg = getCol(r,'idsegmento','IdSegmento','ID_SEGMENTO','segmento');
  const cap = getCol(r,'rangocapital','RangoCapital','RANGO_CAPITAL','rango_capital');
  const fecha = getCol(r,'fechaultima gestion','fechaultimagestion','FechaUltimaGestion','FECHA_ULTIMA_GESTION','fecha_ultima_gestion','FechaUltima');
  const doc = getCol(r,'Doc_Cartera','doc_cartera','DOC_CARTERA','Documento','documento');
  return {
    _raw:  r,
    id:    getCol(r,'idObligacion','IdObligacion','ID_OBLIGACION','idobligacion'),
    doc:   String(doc).replace(/\.0$/,'').trim(),
    tel:   String(getCol(r,'Numero','numero','NUMERO','Telefono','telefono','TELEFONO','nro_telefono','NroTelefono') ?? '').replace(/\.0$/,'').trim(),
    anio:  Number(getCol(r,'anio_castigo','ANIO_CASTIGO','anioCastigo','anio')) || 0,
    seg:   String(seg).trim(),
    cod:   Number(getCol(r,'MejorCodigo','mejorcodigo','MejorCodigoGestion','mejorcodigogestion','MEJOR_CODIGO_GESTION','codigogestion')) || 0,
    cap:   capRank(cap),
    capRaw: String(cap).trim(),
    fecha: parseDate(fecha),
    nroG:  Number(getCol(r,'NroGestiones','NROGESTIONES','nro_gestiones','nrogestiones')) || 0,
    tipo:  String(getCol(r,'Tipo_InicioGestion','tipo_iniciogestion','TIPO_INICIOGESTION','TipoInicioGestion') ?? '').trim(),
    plan:  String(getCol(r,'plan_regulador','PLAN_REGULADOR','planregulador','PlanRegulador') ?? '').trim(),
    cartera: String(getCol(r,'Cartera','cartera','CARTERA') ?? '').trim(),
    cosecha: String(getCol(r,'cosecha','Cosecha','COSECHA') ?? '').trim(),
    tipoCto: String(getCol(r,'tipoCtobusqueda','tipoctobusqueda','TIPOCTOBUSQUEDA','tipoCto') ?? '').trim(),
    operador: String(getCol(r,'Operador_id','operador_id','OPERADOR_ID','Operador','operador','OPERADOR') ?? '').trim(),
    mec: String(getCol(r,'MejorEstadoContacto','mejorestadocontacto','MEJOR_ESTADO_CONTACTO','MEJORESTADOCONTACTO') ?? '').trim(),
    cuadrante: String(getCol(r,'Cuadrante_Cobranza','cuadrante_cobranza','Cuadrante') ?? '').trim()
  };
}

// ═══════════════════════════════════════════
// FILE LOADING
// ═══════════════════════════════════════════
function ondragov(e){e.preventDefault();document.getElementById('dropZ').classList.add('drag')}
function ondraglv(){document.getElementById('dropZ').classList.remove('drag')}
function ondropf(e){e.preventDefault();ondraglv();loadFile(e.dataTransfer.files)}
function onfinput(e){loadFile(e.target.files)}

function loadFile(files) {
  if (!files || files.length === 0) return;
  document.getElementById('upTitle').textContent = 'Procesando CSVs... (puede tardar en bases grandes)';
  document.getElementById('errBox').style.display = 'none';
  let filesProcessed = 0;
  Array.from(files).forEach(file => {
    Papa.parse(file, {
      header: true,
      skipEmptyLines: true,
      complete: function(results) {
        try {
          const raw = results.data;
          const fname = file.name.toLowerCase();
          
          if (fname.includes('alarma')) {
            raw.forEach(r => {
              const d = getCol(r,'Documento','documento','doc');
              if(d) EXCLUDE_DOCS.add(String(d).replace(/\.0$/,'').trim());
            });
            FILES_LOADED.alarmas = true;
          } 
          else if (fname.includes('pago')) {
            raw.forEach(r => {
              const d = getCol(r,'Documento','documento','doc');
              if(d) EXCLUDE_DOCS.add(String(d).replace(/\.0$/,'').trim());
            });
            FILES_LOADED.pagos = true;
          } 
          else {
            ROWS = raw.map(parseRow);
            FILES_LOADED.base = true;
            G = { carteras:[], cosechas:[] };
            CS = {};
            CHS.forEach(ch => { CS[ch.key] = defaultCS(); });
          }
        } catch(err) {
          showErr('Error procesando ' + file.name + ': ' + err.message);
        }
        
        filesProcessed++;
        if (filesProcessed === files.length) {
          updateLoadedStatus();
          if (FILES_LOADED.base) {
            if(document.getElementById('dash').style.display === 'block') {
              recalcAll();
            } else {
              renderDash();
            }
          } else {
            document.getElementById('upTitle').textContent = 'Falta la base principal (ej. telefono_manejo.csv)';
          }
        }
      },
      error: function(err) {
        showErr('Error leyendo el archivo ' + file.name + ': ' + err.message);
        filesProcessed++;
        if (filesProcessed === files.length) updateLoadedStatus();
      }
    });
  });
}

function updateLoadedStatus() {
  const lbl = [];
  if (FILES_LOADED.base) lbl.push('&#10003; Base cargada');
  if (FILES_LOADED.alarmas) lbl.push('&#10003; Alarmas');
  if (FILES_LOADED.pagos) lbl.push('&#10003; Pagos');
  document.getElementById('loadedFilesInfo').innerHTML = lbl.join(' &nbsp;&middot;&nbsp; ');
}

function showErr(msg) {
  const el = document.getElementById('errBox');
  el.textContent = msg;
  el.style.display = 'block';
}

function resetAll() {
  ROWS = []; EXCLUDE_DOCS.clear(); FILES_LOADED = {base:false, alarmas:false, pagos:false};
  document.getElementById('dash').style.display = 'none';
  document.getElementById('upSec').style.display = 'block';
  document.getElementById('upTitle').textContent = 'Arrastra tus archivos CSV aqui';
  document.getElementById('loadedFilesInfo').innerHTML = '';
  document.getElementById('fInput').value = '';
}

// ═══════════════════════════════════════════
// FILTERING
// ═══════════════════════════════════════════
function applyGlobal(src) {
  return src.filter(r => {
    if (r.doc && EXCLUDE_DOCS.has(r.doc)) return false;
    if (G.carteras.length > 0 && !G.carteras.includes(r.cartera)) return false;
    if (G.cosechas.length > 0 && !G.cosechas.includes(r.cosecha)) return false;
    return true;
  });
}

function applyChannel(src, s) {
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
    // Deuda
    if (s.caps.length > 0 && !s.caps.includes(r.capRaw)) return false;
    if (s.anios.length > 0 && !s.anios.includes(String(r.anio))) return false;
    // Segmentacion
    if (s.segs.length > 0 && !s.segs.includes(String(r.seg))) return false;
    if (s.tipoCtos.length > 0 && !s.tipoCtos.includes(r.tipoCto)) return false;
    if (s.operadores.length > 0 && !s.operadores.includes(r.operador)) return false;
    if (s.cuadrantes.length > 0 && !s.cuadrantes.includes(r.cuadrante)) return false;
    
    return true;
  });
}

// ═══════════════════════════════════════════
// RENDER
// ═══════════════════════════════════════════
function calcUniq() {
  const base = applyGlobal(ROWS);
  window._uniq = {
    carteras: [...new Set(ROWS.map(r=>r.cartera).filter(v=>v!==''))].sort(),
    cosechas: [...new Set(ROWS.map(r=>r.cosecha).filter(v=>v!==''))].sort(),
    tipos:    [...new Set(base.map(r=>r.tipo).filter(v=>v!==''))].sort(),
    planes:   [...new Set(base.map(r=>r.plan).filter(v=>v!==''))].sort(),
    cods:     [...new Set(base.map(r=>r.cod).filter(v=>v!==0&&v!==''))].sort((a,b)=>a-b),
    caps:     [...new Set(base.map(r=>r.capRaw).filter(v=>v!==''))].sort(),
    anios:    [...new Set(base.map(r=>r.anio).filter(v=>v!==0&&v!==''))].sort((a,b)=>a-b),
    segs:     [...new Set(base.map(r=>r.seg).filter(v=>v!==''))].sort((a,b)=>Number(a)-Number(b)),
    tipoCtos: [...new Set(base.map(r=>r.tipoCto).filter(v=>v!==''))].sort(),
    operadores: [...new Set(base.map(r=>r.operador).filter(v=>v!==''))].sort(),
    mecs:     [...new Set(base.map(r=>r.mec).filter(v=>v!==''))].sort(),
    cuadrantes: [...new Set(base.map(r=>r.cuadrante).filter(v=>v!==''))].sort()
  };
}

function renderDash() {
  document.getElementById('upSec').style.display = 'none';
  document.getElementById('dash').style.display  = 'block';

  // Debug info
  if (ROWS.length > 0) {
    const sample = ROWS[0];
    document.getElementById('dbgBox').style.display = 'block';
    document.getElementById('dbgBox').innerHTML = `<strong>Muestra Detección:</strong> Cartera:"${esc(sample.cartera)}" Cosecha:"${esc(sample.cosecha)}" Tipificacion:${esc(sample.cod)} Capital:"${esc(sample.capRaw)}" FechaUltima:${esc(sample.fecha)} NroGest:${esc(sample.nroG)} TipoInicio:"${esc(sample.tipo)}" PlanRegulador:"${esc(sample.plan)}" Segmento:"${esc(sample.seg)}" tipoCto:"${esc(sample.tipoCto)}" Operador:"${esc(sample.operador)}"`;
  }

  calcUniq();
  renderGlobalPills();
  renderTabsBar();
  renderTabContent();
  updateTopInfo();
}

function updateTopInfo() {
  const base = applyGlobal(ROWS);
  document.getElementById('tinfo').textContent =
    `Universo: ${fmt(ROWS.length)} telefonos · Global filtrado: ${fmt(base.length)} disponibles ${EXCLUDE_DOCS.size > 0 ? `(${fmt(EXCLUDE_DOCS.size)} DNIs excluidos)` : ''}`;
}

// Global
function renderGlobalPills() {
  const bp = (key, list) => {
    if (!list.length) return `<span class="fhint">Sin datos en base</span>`;
    return list.map(v => {
      const on = G[key].includes(v);
      return `<label class="pill${on?' on':''}" onclick="toggleGPill(this,'${key}','${encodeURIComponent(v)}')">
        <span class="pdot" style="background:var(--ac)"></span>${esc(v)}
      </label>`;
    }).join('');
  };
  document.getElementById('gCarteraPills').innerHTML = bp('carteras', window._uniq.carteras);
  document.getElementById('gCosechaPills').innerHTML = bp('cosechas', window._uniq.cosechas);
}

function toggleGPill(el, key, val) {
  val = decodeURIComponent(val);
  const idx = G[key].indexOf(val);
  if (idx >= 0) { G[key].splice(idx,1); }
  else          { G[key].push(val);     }
  renderGlobalPills();
  recalcAll();
}

function clearGlobal() {
  G = { carteras:[], cosechas:[] };
  renderGlobalPills();
  recalcAll();
}

// Tabs
function renderTabsBar() {
  const html = CHS.map(ch => 
    `<div class="tab ${ch.key===CUR_TAB?'active':''}" onclick="selTab('${ch.key}')">${ch.name}</div>`
  ).join('');
  document.getElementById('tabsBar').innerHTML = html;
}

function selTab(k) {
  readTabInputs(CUR_TAB); // save inputs before switching
  CUR_TAB = k;
  renderTabsBar();
  renderTabContent();
}

// Recalc all stats
function recalcAll() {
  calcUniq();
  updateTopInfo();
  renderTabContent(); // Re-render current tab
}

// Read inputs like dates and numbers for the current tab
function readTabInputs(k) {
  if (CUR_TAB !== k) return;
  const s = CS[k];
  const v = id => { const e=document.getElementById(id); return e ? e.value : ''; };
  s.fechaDe = v(`i_fd_${k}`);
  s.fechaA  = v(`i_fa_${k}`);
  s.nroMin  = v(`i_nm_${k}`);
  s.nroMax  = v(`i_nx_${k}`);
}

function renderTabContent() {
  const k = CUR_TAB;
  const ch = CHS.find(c=>c.key===k);
  const s = CS[k];
  
  const base    = applyGlobal(ROWS);
  const filtered = applyChannel(base, s);
  const uni    = new Set(filtered.map(r=>r.doc)).size;
  const uniTel = (() => { const _s=new Set(filtered.map(r=>r.tel).filter(Boolean)); return _s.size>0?_s.size:filtered.length; })();

  const bp = (arrKey, uniqArr, prefix='') => {
    if (!uniqArr || !uniqArr.length) return `<span class="fhint">Sin datos en base</span>`;
    return uniqArr.map(val => {
      const sv = String(val);
      const on = s[arrKey].includes(sv);
      let lbl = sv;
      if (arrKey === 'segs' && (sv === '0' || sv === '')) lbl = 'Seg 0 (sin seg)';
      return `<label class="pill${on?' on':''}" onclick="toggleChPill('${k}','${arrKey}','${encodeURIComponent(sv)}')">
        <span class="pdot" style="background:var(--ac)"></span>${prefix ? prefix + ' ' : ''}${esc(lbl)}
      </label>`;
    }).join('');
  };

  // ── Bloque de cuadrantes (solo pestaña General) ──────────────────────────
  let cuadrantesBlock = '';
  if (k === 'gen') {
    const CUAD_CONFIG = [
      { key: 'Prioridad 1: Gestión Manual (Alto Potencial)', label: 'P1: Manual',  emoji: '⭐', color: '#1D9E75', bg: 'rgba(29,158,117,.13)', accion: 'Contacto Directo · Alto Potencial de Pago' },
      { key: 'Prioridad 2: Gestión Mixta (Predictivo/IVR)',    label: 'P2: Mixta',   emoji: '✅', color: '#378ADD', bg: 'rgba(55,138,221,.13)', accion: 'Manual/IVR/Predictivo · Alta Probabilidad'    },
      { key: 'Prioridad 3: Barrido Automático (Solo Automático/IVR)',label: 'P3: Automático',   emoji: '⚪', color: '#8b90a0', bg: 'rgba(139,144,160,.10)', accion: 'IVR / Predictivo · Ilocalizables o Baja Prob'          },
      { key: 'Prioridad 4: No Contactar (Efecto Negativo)',   label: 'P4: Cuarentena', emoji: '🔴', color: '#D85A30', bg: 'rgba(216,90,48,.13)', accion: 'NO presionar · Riesgo de empeorar contacto'   },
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
             onclick="toggleChPill('gen','cuadrantes','${encodeURIComponent(c.key)}')"
             title="Clic para filtrar por este cuadrante">
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px">
            <span style="font-size:18px">${c.emoji}</span>
            <span style="font-size:12px;font-weight:600;color:${c.color}">${c.label}</span>
            ${isActive ? `<span style="margin-left:auto;font-size:9px;background:${c.color};color:#fff;padding:2px 6px;border-radius:10px">ACTIVO</span>` : ''}
          </div>
          <div style="font-size:28px;font-weight:700;color:${c.color};line-height:1">${fmt(cnt)}</div>
          <div style="font-size:10px;color:var(--t2);margin-top:2px">${pct}% · <span style="color:var(--t3)">${fmt(rows)} registros</span></div>
          <div style="margin:10px 0 6px;height:4px;background:rgba(255,255,255,.08);border-radius:4px;overflow:hidden">
            <div style="height:100%;width:${barW}%;background:${c.color};border-radius:4px;transition:width .4s"></div>
          </div>
          <div style="font-size:10px;color:var(--t3);line-height:1.4">${c.accion}</div>
        </div>`;
    }).join('');

    cuadrantesBlock = `
      <div style="margin-bottom:16px">
        <div class="blktit" style="margin-bottom:12px">📊 Modelo Predictivo · Distribución de Cuadrantes <span style="font-size:10px;color:var(--t3);font-weight:400">(teléfonos únicos · clic para filtrar)</span></div>
        <div style="display:flex;gap:10px;flex-wrap:wrap">${cards}</div>
      </div>`;
  }

  const html = `
    ${cuadrantesBlock}
    <!-- TOP STATS -->
    <div class="tst">
      <div>
        <div class="tst-num ${uniTel===0?'dim':''}">  ${fmt(uniTel)}</div>
        <div class="tst-lb">Teléfonos únicos</div>
      </div>
      <div class="tst-div"></div>
      <div>
        <div class="tst-num ${uni===0?'dim':''}">${fmt(uni)}</div>
        <div class="tst-lb">Clientes únicos</div>
      </div>
      <div style="flex:1"></div>
      <div style="display:flex;gap:8px;align-items:center">
        <button class="brst" onclick="resetCh('${k}')">Limpiar filtros</button>
        ${['man', 'pred', 'ivr'].includes(k) ? `<button class="baply bexp" style="background:#3b5998;border-color:#4a69ad;" onclick="exportConsolidados('${k}')">&#128190; Consolidados (Excel)</button>` : ''}
        <button class="baply bexp" onclick="exportCh('${k}')">&#128190; Exportar ${(k==='smsl') ? 'Excel' : 'CSV'}</button>
      </div>
    </div>

    <!-- BLOQUE GESTION -->
    <div class="blk">
      <div class="blktit">Filtros de Gestión</div>
      <div class="fgrid">
        <div class="frow">
          <span class="flb">Tipificación (MejorCodigo)</span>
          <div class="pills">${bp('cods', window._uniq.cods)}</div>
        </div>
        <div class="frow">
          <span class="flb">Mejor Estado Contacto</span>
          <div class="pills">${bp('mecs', window._uniq.mecs)}</div>
        </div>
        <div class="frow">
          <span class="flb">Tipo Inicio Gestión</span>
          <div class="pills">${bp('tipos', window._uniq.tipos)}</div>
        </div>
        <div class="frow">
          <span class="flb">Plan Regulador</span>
          <div class="pills">${bp('planes', window._uniq.planes)}</div>
        </div>
        <div class="frow">
          <span class="flb">Operador</span>
          <div class="pills">${bp('operadores', window._uniq.operadores)}</div>
        </div>
        <div class="frow">
          <span class="flb">Nro Gestiones (Rango permitido)</span>
          <div class="rr">
            <input class="inp inpsm" type="number" id="i_nm_${k}" placeholder="Min" value="${s.nroMin}" onchange="readTabInputs('${k}');recalcAll()"/>
            <span>a</span>
            <input class="inp inpsm" type="number" id="i_nx_${k}" placeholder="Max" value="${s.nroMax}" onchange="readTabInputs('${k}');recalcAll()"/>
          </div>
        </div>
        <div class="frow" style="grid-column:1/-1">
          <span class="flb">Exclusión por Fecha Última Gestión</span>
          <div class="rr">
            <input class="inp inpsm" type="date" id="i_fd_${k}" value="${s.fechaDe}" onchange="readTabInputs('${k}');recalcAll()"/>
            <span>a</span>
            <input class="inp inpsm" type="date" id="i_fa_${k}" value="${s.fechaA}" onchange="readTabInputs('${k}');recalcAll()"/>
          </div>
          <div class="fhint">Quita teléfonos que tengan última gestión dentro de este rango de fechas.</div>
        </div>
      </div>
    </div>

    <!-- BLOQUE DEUDA -->
    <div class="blk">
      <div class="blktit">Filtros de Deuda</div>
      <div class="fgrid">
        <div class="frow">
          <span class="flb">Rango de Capital</span>
          <div class="pills">${bp('caps', window._uniq.caps)}</div>
        </div>
        <div class="frow">
          <span class="flb">Año de Castigo</span>
          <div class="pills">${bp('anios', window._uniq.anios)}</div>
        </div>
      </div>
    </div>

    <!-- BLOQUE SEGMENTACION -->
    <div class="blk" style="margin-bottom:0">
      <div class="blktit">Filtros de Segmentación y Modelo Predictivo</div>
      <div class="fgrid">
        <div class="frow" style="grid-column:1/-1; background:var(--acb); padding:12px; border-radius:var(--rx); border: 1px solid var(--ac)">
          <span class="flb" style="color:var(--ac); font-size:11px">★ Cuadrante Predictivo (Modelo Uplift)</span>
          <div class="pills">${bp('cuadrantes', window._uniq.cuadrantes)}</div>
        </div>
        <div class="frow">
          <span class="flb">Segmentos (IdSegmento)</span>
          <div class="pills">${bp('segs', window._uniq.segs)}</div>
        </div>
        <div class="frow">
          <span class="flb">Tipo Cto Búsqueda</span>
          <div class="pills">${bp('tipoCtos', window._uniq.tipoCtos)}</div>
        </div>
      </div>
      </div>
      ${(k==='smsc' || k==='smsl') ? `
      <div class="fgrid" style="margin-top:1rem; border-top:1px solid rgba(0,0,0,0.1); padding-top:1rem">
        <div class="frow" style="grid-column:1/-1">
          <span class="flb" style="color:var(--ac)">Elección de Tenor (Solo SMS)</span>
          <select class="inp" style="width:100%; max-width:600px; font-size:12px; margin-top:5px" onchange="updateTenor('${k}', this.value)">
            <option value="1" ${s.tenor==='1'?'selected':''}>Tenor 1: ...aún puedes regularizar tu deuda. Hazlo hoy...</option>
            <option value="2" ${s.tenor==='2'?'selected':''}>Tenor 2: Hoy es buen día para quedar al día...</option>
            <option value="3" ${s.tenor==='3'?'selected':''}>Tenor 3: ¡Ultima oportunidad! A cierre de mes...</option>
            <option value="4" ${s.tenor==='4'?'selected':''}>Tenor 4: ...cancela tu deuda ahora mismo...</option>
            <option value="5" ${s.tenor==='5'?'selected':''}>Tenor 5: RECORDATORIO para regularizar...</option>
            <option value="6" ${s.tenor==='6'?'selected':''}>Tenor 6: ULTIMA OPORTUNIDAD...</option>
            <option value="7" ${s.tenor==='7'?'selected':''}>Tenor 7: ...usa tu CTS y liquida tu deuda...</option>
            <option value="8" ${s.tenor==='8'?'selected':''}>Tenor 8: ...aprovecha el abono de tu CTS...</option>
            <option value="9" ${s.tenor==='9'?'selected':''}>Tenor 9: ...tu deuda tiene un descuento de hasta...</option>
            <option value="10" ${s.tenor==='10'?'selected':''}>Tenor 10: Últimos días {banco}: {nombre_deudor}...</option>
            <option value="11" ${s.tenor==='11'?'selected':''}>Tenor 11: ...regulariza hoy y ahorra un {descuento}%...</option>
            <option value="12" ${s.tenor==='12'?'selected':''}>Tenor 12: ...liquida tu cuenta en {banco}...</option>
            <option value="13" ${s.tenor==='13'?'selected':''}>Tenor 13: ...ahorra un {descuento}% pagando tu deuda hoy...</option>
            <option value="14" ${s.tenor==='14'?'selected':''}>Tenor 14: Hoy cierre {banco}...</option>
            <option value="15" ${s.tenor==='15'?'selected':''}>Tenor 15: Última oportunidad, {nombre_deudor}...</option>
          </select>
        </div>
      </div>` : ''}
    </div>
  `;
  document.getElementById('tabContent').innerHTML = html;
}

function toggleChPill(chKey, arrKey, val) {
  readTabInputs(CUR_TAB); // update text inputs before re-render
  const s = CS[chKey];
  const sv = decodeURIComponent(String(val));
  const idx = s[arrKey].indexOf(sv);
  if (idx>=0) { s[arrKey].splice(idx,1); }
  else        { s[arrKey].push(sv); }
  renderTabContent(); // Instant update
  updateTopInfo();
}

function updateTenor(k, val) {
  CS[k].tenor = val;
}

function resetCh(k) {
  CS[k] = defaultCS();
  renderTabContent();
  updateTopInfo();
}

// ═══════════════════════════════════════════
// EXPORTS
// ═══════════════════════════════════════════
const TENORES_CARTERA_B = {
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
  "15": "Última oportunidad, {nombre_deudor}. Aprovecha tu descuento ÚNICO por cierre en {banco}. Esta oferta expira terminando el día. Escríbenos: {nro_operador}"
};
const TENORES_OTROS = {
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
  "15": "Última oportunidad, {nombre_deudor}. Aprovecha tu descuento ÚNICO por cierre en {banco}. Esta oferta expira terminando el día. Escríbenos: {nro_operador}"
};

function generarMensaje(rw, tenor_id) {
  let cartera_str = String(getCol(rw, 'Cartera') || '').toUpperCase();
  let cosecha_str = String(getCol(rw, 'cosecha') || '').toUpperCase();
  let banco = '';
  if (cartera_str.includes('CARTERA_B')) banco = 'CARTERA_B';
  else if (cosecha_str.includes('CARTERA_E')) banco = 'CARTERA_E';
  else if (cosecha_str.includes('CARTERA_F') || cosecha_str.includes('COD_FY') || cosecha_str.includes('COD_FP')) banco = 'Cartera_F';
  else if (cosecha_str.includes('COD_DQ') || cosecha_str.includes('CARTERA_D')) banco = 'Cartera_D';
  else banco = getCol(rw, 'cosecha') || '';
  
  let nombreCompleto = String(getCol(rw, 'Nombre', 'NombreDeudor') || '').trim();
  let nombre = nombreCompleto.split(' ')[0] || 'Cliente';
  
  let desc_campania = String(getCol(rw, 'desc_campania') || '').trim();
  let descuento = '60%';
  if (desc_campania && desc_campania.toLowerCase() !== 'nan') {
    if (desc_campania.toUpperCase().startsWith('OF')) descuento = '0';
    else if (desc_campania.includes('/ ')) descuento = desc_campania.split('/ ')[1].trim();
    else descuento = desc_campania;
  }
  
  let nro_operador = '900000001';
  let op_id = Number(getCol(rw, 'Operador_id', 'operador_id'));
  
  if (cartera_str.includes('CARTERA_H')) {
    if (op_id === 3) nro_operador = '900000002';
    else nro_operador = '900000001';
  } else if (cartera_str.includes('CARTERA_C MASIVA')) {
    if (op_id === 66) nro_operador = '900000003';
    else nro_operador = '900000001';
  } else if (banco !== 'CARTERA_B') {
    nro_operador = '900000001';
  } else {
    if (op_id === 231) nro_operador = '900000004';
    else if (op_id === 235) nro_operador = '900000005';
  }
  
  let plantilla = banco === 'CARTERA_B' ? TENORES_CARTERA_B[tenor_id] : TENORES_OTROS[tenor_id];
  if (!plantilla) return '';
  return plantilla.replace('{banco}', banco).replace('{nombre_deudor}', nombre).replace('{descuento}', descuento).replace('{nro_operador}', nro_operador);
}

function getIdCarteraFallback(rw) {
  let id = getCol(rw, 'idCartera');
  if (id) return id;
  let cart = String(getCol(rw, 'Cartera') || '').toUpperCase();
  if (cart.includes('CARTERA_B')) return 50;
  if (cart.includes('CARTERA_E')) return 52;
  if (cart.includes('CARTERA_F')) return 48;
  if (cart.includes('CARTERA_D') || cart.includes('COD_DQ')) return 41;
  return '';
}

function buildExportData(filtered, key) {
  if (key === 'man') {
    return filtered.map(r => {
      const rw = r._raw;
      return {
        'ID': '',
        'NROOPERACION': getCol(rw, 'nrooperacion') ?? '',
        'OPERACION': getCol(rw, 'operacion') ?? '',
        'PRODUCTO': '', 'MONEDA': '', 'CAPITAL': '', 'DEUDA_TOTAL': '', 'DEUDA_VENCIDA': '',
        'MONTO_CAMPANA': '', 'DESC_CAMPANA': '', 'MONTO_CAMP_MIN': '', 'DESC_CAMP_MIN': '',
        'DIAS_MORA': '', 'FECHA_VENCIMIENTO': '', 'NROCUOTA': '', 'PLAZO': '', 'ORIGEN': '',
        'COSECHA': '', 'SEGMENTO': '', 'SEGMENTO_ID': '', 'PRIORIDAD': '', 'ESTRATEGIA1': '',
        'ESTRATEGIA2': '', 'ESTRATEGIA3': '', 'FECH_ASIGNACION': '',
        'ID_OPERADOR': getCol(rw, 'Operador_id') ?? '',
        'ACTIVO': '', 'RETIRADO': '', 'MONTO_ESTUDIO': '', 'TIENE_PAGO': '', 'FECHA_PAGO': '',
        'MONTO_PAGO': '', 'MONTO_NEGOCIACION': '', 'TIPO_COMISION_ID': ''
      };
    });
  } else if (key === 'pred') {
    return filtered.map(r => {
      const rw = r._raw;
      return {
        'Numero': r.tel,
        'DOC': r.doc,
        'Cliente': getCol(rw, 'NombreDeudor') ?? '',
        'idTelefono': getCol(rw, 'idTelefono') ?? '',
        'CAMPANA_ID': getCol(rw, 'campana_id') ?? ''
      };
    });
  } else if (key === 'ivr') {
    return filtered.map(r => {
      const rw = r._raw;
      return {
        'Numero': r.tel,
        'Codigo': getCol(rw, 'idObligacion') ?? '',
        'Cliente': r.doc
      };
    });
  } else if (key === 'smsc') {
    return filtered.map(r => {
      const rw = r._raw;
      const tenor_id = CS[key].tenor || '1';
      return {
        'Cartera_id': getIdCarteraFallback(rw),
        'Campana_id': getCol(rw, 'campana_id') ?? '',
        'Documento': r.doc,
        'Telefono': r.tel.replace(/^51/, ''),
        'Speech': generarMensaje(rw, tenor_id)
      };
    });
  } else if (key === 'smsl') {
    return filtered.map(r => {
      const rw = r._raw;
      const tenor_id = CS[key].tenor || '1';
      return {
        'numero': r.tel.replace(/^51/, ''),
        'mensaje': generarMensaje(rw, tenor_id),
        'dni': r.doc
      };
    });
  } else if (key === 'gen') {
    return filtered.map(r => {
      let out = Object.assign({}, r._raw);
      // Forzar que los DNI y Teléfonos sean strings limpios sin .0
      out['Doc_Cartera'] = r.doc;
      out['Numero'] = r.tel;
      return out;
    });
  } else {
    return filtered.map(r => Object.assign({}, r._raw));
  }
}

function quitarDuplicados(arr, key) {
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

function triggerDownloadCSV(filename, text) {
  const blob = new Blob(["\uFEFF" + text], { type: 'text/csv;charset=utf-8;' }); // BOM for Excel
  const link = document.createElement("a");
  const url = URL.createObjectURL(blob);
  link.setAttribute("href", url);
  link.setAttribute("download", filename);
  link.style.visibility = 'hidden';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

function triggerDownloadExcel(filename, data) {
  const ws = XLSX.utils.json_to_sheet(data);
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, "Hoja1");
  XLSX.writeFile(wb, filename);
}

function exportConsolidados(key) {
  readTabInputs(CUR_TAB);
  const ch = CHS.find(c=>c.key===key);
  const base = applyGlobal(ROWS);
  const filtered = applyChannel(base, CS[key]);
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
      'id_Cartera': getCol(rw, 'idCartera') ?? '',
      'id_Campana': getCol(rw, 'campana_id') ?? '',
      'Documento': r.doc,
      'Nombre Estrategia': '',
      'Asesor': getCol(rw, 'Operador_id') ?? '',
      'Fecha Inicio': '',
      'Fecha Fin': ''
    };
  });
  triggerDownloadExcel(`Consolidados_${ch.key}.xlsx`, data);
}

function exportCh(key) {
  readTabInputs(CUR_TAB);
  const ch = CHS.find(c=>c.key===key);
  const base = applyGlobal(ROWS);
  const filtered = applyChannel(base, CS[key]);
  if(filtered.length === 0) return alert('No hay datos para exportar.');
  
  const deduped = quitarDuplicados(filtered, key);
  if(deduped.length === 0) return alert('No hay datos para exportar tras quitar duplicados.');
  
  const data = buildExportData(deduped, key);
  if (key === 'smsl') {
    triggerDownloadExcel(`Estrategia_${ch.key}.xlsx`, data);
  } else {
    const csv = Papa.unparse(data);
    triggerDownloadCSV(`Estrategia_${ch.key}.csv`, csv);
  }
}

function exportAll() {
  readTabInputs(CUR_TAB);
  const base = applyGlobal(ROWS);
  if(base.length === 0) return alert('La base global esta vacia.');
  
  let hasData = false;
  CHS.forEach(ch => {
    const filtered = applyChannel(base, CS[ch.key]);
    if (filtered.length > 0) {
      const deduped = quitarDuplicados(filtered, ch.key);
      if (deduped.length > 0) {
        hasData = true;
        const data = buildExportData(deduped, ch.key);
        if (ch.key === 'smsl') {
          triggerDownloadExcel(`Estrategia_${ch.key}.xlsx`, data);
        } else {
          const csv = Papa.unparse(data);
          triggerDownloadCSV(`Estrategia_${ch.key}.csv`, csv);
        }
      }
    }
  });
  if (!hasData) return alert('Ninguna pestaña tiene datos con los filtros actuales.');
}

</script>
</body>
</html>
"""

def main():
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cartera_b_dashboard.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(HTML)
    print(f"\n[OK] Dashboard rediseñado por pestañas generado: {out}")
    print(f"[>>] Abrelo en Chrome/Edge y arrastra tus CSV.\n")

if __name__ == "__main__":
    main()
