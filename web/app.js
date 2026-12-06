'use strict';
/* =====================================================================
   BloodTek Analytics · frontend (Vanilla JS + Chart.js bajo demanda)
   NUEVO: reescrito para el sistema de diseño Soft UI con tres temas.
   Usa los MISMOS endpoints, parámetros y campos que la versión anterior:
   el backend Python no se ha tocado.
   ===================================================================== */

/* ---------------------------------------------------------------- 1. Constantes */
const API = {
  estado: '/api/estado', eventos: '/api/eventos', analisis: '/api/analisis',
  histograma: '/api/histograma', dispersion: '/api/dispersion', comparativa: '/api/comparativa',
  historial: '/api/historial', salud: '/api/salud', csv: '/api/exportar.csv'
};
// Chart.js fijado a una versión y con hash SRI: el navegador rechaza el archivo si el CDN lo alterara.
const CHART_JS = {
  src: 'https://cdn.jsdelivr.net/npm/chart.js@4.4.9/dist/chart.umd.js',
  integrity: 'sha384-4W8gMhOYqk0FPg9sAMkb3g/P2fXtzbUyDUUgMlA1EEig8z/U/13EYUjErc1H382b'
};
const RESUMEN_MS = 5000;      // solo el Resumen se actualiza solo
const REINTENTO_MS = 5000;    // espera antes de reintentar una pestaña que falló
const MAX_REINTENTOS = 3;     // después se muestra el estado de error con «Reintentar»
const TEMAS = ['light', 'dark', 'pink'];
const COLOR_META = { light: '#F0F4F8', dark: '#0B1120', pink: '#FFF1F2' };
const ESTADOS = ['NORMAL', 'ALERTA', 'CRITICO'];  // 5-dic: un equipo APAGADO no publica en ThingSpeak
const NOMBRE_ESTADO = { NORMAL: 'Normal', ALERTA: 'Alerta', CRITICO: 'Crítico', APAGADO: 'Apagado' };
// 5-dic: Wokwi es un ESP32 simulado que publica directo por Wi-Fi; se llama igual en todo el panel
// (selector, tarjetas, avisos y leyendas). Los textos del Arduino no cambian.
const NOMBRE_WOKWI = 'Wokwi (ESP32 simulado)';
const NOMBRE_FUENTE = { arduino: 'Arduino (Real)', wokwi: NOMBRE_WOKWI, todas: 'Ambas fuentes' };  // NUEVO: NOMBRE_WOKWI
const NOMBRE_CORTO = { arduino: 'Arduino', wokwi: NOMBRE_WOKWI };  // NUEVO: NOMBRE_WOKWI
const LED = { VERDE: 'verde', AMARILLO: 'amarillo', ROJO: 'rojo', APAGADO: 'apagado' };
// Umbrales del firmware (README): solo para colorear cada indicador por separado.
const UMBRAL = {
  glucosa: v => (v >= 70 && v <= 140 ? 'NORMAL' : v >= 60 && v <= 180 ? 'ALERTA' : 'CRITICO'),
  bacterias: v => (v < 40 ? 'NORMAL' : v < 70 ? 'ALERTA' : 'CRITICO')
};  // NUEVO: solo 2 potenciómetros
// Insignias: [clase CSS, texto, ícono]. El estado nunca se comunica solo con color.
const INSIGNIA_ESTADO = {
  NORMAL: ['ok', 'Normal', 'i-check'], ALERTA: ['warn', 'Alerta', 'i-alert'],
  CRITICO: ['crit', 'Crítico', 'i-x-circle'], APAGADO: ['neutral', 'Apagado', 'i-power']
};
const INSIGNIA_CONEXION = {
  EN_LINEA: ['ok', 'En línea', 'i-check'], APAGADO: ['neutral', 'Apagado', 'i-power'],
  SIN_DATOS: ['warn', 'Sin datos recientes', 'i-alert'], NO_VERIFICABLE: ['error', 'Error de red', 'i-x-circle'],
  NO_CONFIGURADO: ['info', 'Sin configurar', 'i-info'], CONSULTANDO: ['neutral', 'Consultando…', 'i-clock']
};
const INSIGNIA_NIVEL = { ERROR: ['error', 'Error', 'i-x-circle'], AVISO: ['warn', 'Aviso', 'i-alert'], INFO: ['info', 'Info', 'i-info'] };
const SIN_DATOS = ['neutral', 'Sin datos', 'i-minus'];
// NUEVO: estado de una tarjeta según la clase de su insignia (el CSS colorea línea, relleno e insignia con él)
const ESTADO_POR_INSIGNIA = { crit: 'critico', error: 'critico', warn: 'alerta', ok: 'normal' };
const ESTADO_DEL_SISTEMA = { CRITICO: 'critico', ALERTA: 'alerta', NORMAL: 'normal' };  // NUEVO

const TABS = {
  resumen: { titulo: 'Resumen', subtitulo: 'Lecturas en vivo, confiabilidad de la conexión y alertas.',
    ayuda: () => `Ambas fuentes: Arduino y, si deja de publicar ${estado.caducidad} s, el respaldo ${NOMBRE_WOKWI}. «Muestras» afecta a «Tiempo en cada estado». Se actualiza cada 5 s.`,  // NUEVO: nombre
    cargar: actualizarResumen },
  histogramas: { titulo: 'Histogramas', subtitulo: 'Cómo se reparten las lecturas de glucosa y bacterias por rangos.',
    ayuda: 'Se analizan las lecturas más recientes de cada fuente. Pulsa «Actualizar» para traer las nuevas.', cargar: dibujarHistogramas },
  dispersion: { titulo: 'Dispersión', subtitulo: 'Relación entre glucosa y bacterias en cada lectura.',
    ayuda: 'Se analizan las lecturas más recientes de cada fuente. Pulsa «Actualizar» para traer las nuevas.', cargar: dibujarDispersion },
  comparativa: { titulo: 'Comparativa', subtitulo: `Arduino (Real) frente a ${NOMBRE_WOKWI} a lo largo del tiempo.`,  // NUEVO: nombre
    ayuda: 'La comparativa siempre usa las dos fuentes; «Muestras» fija cuántas lecturas de cada una.', sinFuente: true, cargar: dibujarComparativa },
  exportar: { titulo: 'Exportar', subtitulo: 'Descarga las lecturas guardadas en la base local.',
    ayuda: '«Muestras» no aplica aquí: el CSV incluye las 1000 lecturas más recientes de la fuente elegida.', sinMuestras: true, cargar: cargarExportar }
};

/* ---------------------------------------------------------------- 2. Estado de la interfaz */
const estado = {
  tab: null, tema: 'light', fuente: 'todas', muestras: 200, variable: 'glucosa', severidad: 'todas',
  datos: null, cabecera: null, recibido: 0, caducidad: 135, version: null, statsClave: null,  // NUEVO: 135 s (M2)
  eventos: [], comparativa: null, controlador: null, intervalo: null, temporizador: null,
  reintentos: 0, errores: new Set(), servidorCaido: false, silenciarCambio: false,
  reconsultando: false, anunciar: false
};
const reducirMovimiento = matchMedia('(prefers-reduced-motion: reduce)');
const escritorio = matchMedia('(min-width: 1024px)');

/* ---------------------------------------------------------------- 3. Utilidades */
const $ = id => document.getElementById(id);
const SVG_NS = 'http://www.w3.org/2000/svg';

function el(tag, attrs = {}, ...hijos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === false || v === null || v === undefined) continue;
    if (k === 'class') e.className = v;
    else if (k === 'text') e.textContent = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const h of hijos) if (h !== null && h !== undefined) e.append(h);
  return e;
}
function icono(id, clase = 'icon') {
  const s = document.createElementNS(SVG_NS, 'svg');
  s.setAttribute('class', clase); s.setAttribute('aria-hidden', 'true'); s.setAttribute('focusable', 'false');
  const u = document.createElementNS(SVG_NS, 'use'); u.setAttribute('href', '#' + id);
  s.append(u); return s;
}
function setText(id, v) {
  const e = $(id); if (!e) return;
  const t = (v === null || v === undefined || v === '') ? '—' : String(v);
  if (e.textContent !== t) e.textContent = t;            // sin cambios no se toca el DOM (ni se reanuncia)
}
// Hora si es de hoy; fecha y hora si es de otro día (una lectura de hace 2 días no debe parecer de hoy)
function fmCuando(v) { const d = fecha(v); if (!d) return '—'; return d.toDateString() === new Date().toDateString() ? fmHora(v) : fmFechaHora(v); }
// Defensas contra JSON incompleto: nunca NaN ni «undefined» en pantalla.
function numero(v) { const n = typeof v === 'string' && v.trim() !== '' ? Number(v) : v; return typeof n === 'number' && Number.isFinite(n) ? n : null; }
function lista(v) { return Array.isArray(v) ? v : []; }
function objeto(v) { return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; }
function fecha(v) { if (v === null || v === undefined || v === '') return null; const d = new Date(v); return Number.isNaN(d.getTime()) ? null : d; }
function fmNum(v, dec = 1) { const n = numero(v); return n === null ? '—' : n.toLocaleString('es-PA', { maximumFractionDigits: dec }); }
function fmHora(v) { const d = fecha(v); return d ? d.toLocaleTimeString('es-PA', { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '—'; }
function fmFechaHora(v) { const d = fecha(v); return d ? d.toLocaleString('es-PA', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—'; }
function fmEdad(seg) {
  const n = numero(seg); if (n === null) return '—';
  const s = Math.max(0, Math.floor(n));
  if (s < 60) return s + ' s';
  if (s < 3600) return Math.floor(s / 60) + ' min ' + (s % 60) + ' s';
  if (s < 86400) return Math.floor(s / 3600) + ' h ' + Math.floor((s % 3600) / 60) + ' min';
  return Math.floor(s / 86400) + ' d ' + Math.floor((s % 86400) / 3600) + ' h';
}
function alfa(color, a) {
  const m = /^#?([\da-f]{2})([\da-f]{2})([\da-f]{2})$/i.exec(String(color).trim());
  return m ? `rgba(${parseInt(m[1], 16)},${parseInt(m[2], 16)},${parseInt(m[3], 16)},${a})` : color;
}
function esAbort(e) { return Boolean(e) && e.name === 'AbortError'; }
function insignia(nodo, def) {
  if (!nodo) return;
  const [tipo, texto, ic] = def || SIN_DATOS;
  const clave = `${tipo}|${texto}|${ic}`;
  if (nodo.dataset.clave === clave) return;              // misma insignia: no se reconstruye
  nodo.dataset.clave = clave;
  nodo.className = 'badge ' + tipo + (nodo.classList.contains('skeleton-target') ? ' skeleton-target' : ''); nodo.textContent = '';
  nodo.append(icono(ic, 'icon icon-sm'), document.createTextNode(texto));
  const tarjeta = nodo.closest('.kpi');                                      // NUEVO: la insignia de un indicador
  if (tarjeta) tarjeta.dataset.estado = ESTADO_POR_INSIGNIA[tipo] || 'nd';   // NUEVO: marca el estado de su tarjeta
}
function cargando(nodo, si) { if (nodo) nodo.setAttribute('aria-busy', si ? 'true' : 'false'); }
function banner(id, texto, reintentar) {
  const b = $(id); if (!b) return;
  if (!texto) { if (!b.hidden) { b.hidden = true; b.textContent = ''; delete b.dataset.texto; } return; }
  if (!b.hidden && b.dataset.texto === texto) return;     // mismo aviso: se conserva (y el foco de su botón)
  b.dataset.texto = texto;
  b.textContent = ''; b.hidden = false;
  const ic = b.classList.contains('banner-warn') ? 'i-alert' : b.classList.contains('banner-info') ? 'i-info' : 'i-x-circle';
  b.append(icono(ic), el('p', { text: texto }));
  if (reintentar) {
    const btn = el('button', { class: 'btn btn-secondary', type: 'button' });
    btn.append(icono('i-refresh'), document.createTextNode('Reintentar'));
    btn.addEventListener('click', reintentar);
    b.append(btn);
  }
}

/* ---------------------------------------------------------------- 4. Peticiones con manejo de errores */
class ErrorHttp extends Error {
  constructor(endpoint, status) { super(`HTTP ${status} en ${endpoint}`); this.name = 'ErrorHttp'; this.status = status; }
}
// Envuelve fetch: errores claros en consola, una notificación por endpoint y aviso al recuperarse.
async function fetchData(endpoint, { signal, cache = 'no-cache' } = {}) {
  const clave = endpoint.split('?')[0];
  try {
    const r = await fetch(endpoint, { signal, cache });    // 'no-cache' revalida con ETag (304 sin cuerpo)
    if (!r.ok) throw new ErrorHttp(clave, r.status);
    const datos = await r.json();
    if (estado.errores.delete(clave) && estado.errores.size === 0) {
      showToast('Conexión restablecida\nEl servidor vuelve a responder con normalidad.', 'success');
    }
    return datos;
  } catch (error) {
    if (esAbort(error)) throw error;                       // cancelada a propósito al cambiar de pestaña
    console.error(`[BloodTek] Falló ${clave}:`, error);
    const primerFallo = estado.errores.size === 0;          // un solo aviso por corte, aunque fallen varios endpoints
    estado.errores.add(clave);
    if (primerFallo) {
      const sinRed = error instanceof TypeError;          // fetch rechaza con TypeError cuando no hay conexión
      showToast(`${sinRed ? 'No se pudo conectar con el servidor' : 'Error al cargar los datos'}. Reintentando en 5s...\n${clave} · ${error.message || error}`, 'error');
    }
    throw error;
  }
}

/* ---------------------------------------------------------------- 5. Notificaciones */
const ICONO_TOAST = { ok: 'i-check', error: 'i-x-circle', warn: 'i-alert', info: 'i-info' };
// Aviso flotante (abajo a la derecha). type: 'success' | 'error' | 'info' (o 'warning').
// La primera línea del mensaje es el título; el resto, el detalle. Entra con slideInRight y sale a los 4 s.
function showToast(message, type = 'info') {
  const tipo = { success: 'ok', error: 'error', info: 'info', warning: 'warn' }[type] || 'info';
  const [titulo, ...resto] = String(message).split('\n');
  toast(tipo, titulo, resto.join(' ') || null);
}
function toast(tipo, titulo, texto) {
  const cont = $('toasts');
  const t = el('div', { class: 'toast toast-' + tipo, role: tipo === 'error' ? 'alert' : null });
  const ic = el('span', { class: 'toast-icon' }); ic.append(icono(ICONO_TOAST[tipo] || 'i-info'));
  const cuerpo = el('div', { class: 'toast-body' }, el('p', { class: 'toast-title', text: titulo }), texto ? el('p', { class: 'toast-text', text: texto }) : null);
  const cerrar = el('button', { class: 'btn btn-ghost btn-icon toast-close', type: 'button', 'aria-label': 'Cerrar notificación' });
  cerrar.append(icono('i-x'));
  t.append(ic, cuerpo, cerrar);
  cont.append(t);                    // la entrada (slideInRight) la hace el CSS al insertarse
  let timer = null;
  const quitar = () => {
    clearTimeout(timer);
    if (!t.isConnected) return;
    t.classList.add('is-leaving');   // slideOutRight (0,3 s)
    setTimeout(() => t.remove(), reducirMovimiento.matches ? 0 : 300);
  };
  const programar = () => { clearTimeout(timer); timer = setTimeout(quitar, 4000); };
  cerrar.addEventListener('click', quitar);
  // Se pausa mientras el usuario la lee (ratón o foco encima)
  t.addEventListener('mouseenter', () => clearTimeout(timer));
  t.addEventListener('mouseleave', programar);
  t.addEventListener('focusin', () => clearTimeout(timer));
  t.addEventListener('focusout', programar);
  programar();
  while (cont.children.length > 3) cont.firstElementChild.remove();
}

/* ---------------------------------------------------------------- 6. Contadores animados */
// Anima un número de «start» a «end» en «duration» ms (requestAnimationFrame, curva easeOutQuart).
function animateValue(element, start, end, duration = 800, decimales = 0) {
  if (!element) return;
  cancelAnimationFrame(element._raf || 0);
  const fmt = v => v.toLocaleString('es-PA', { minimumFractionDigits: decimales, maximumFractionDigits: decimales });
  if (start === end || duration <= 0 || reducirMovimiento.matches || document.hidden) { element.textContent = fmt(end); return; }
  const t0 = performance.now();
  const paso = t => {
    const p = Math.min(1, (t - t0) / duration), e = 1 - Math.pow(1 - p, 4);
    element.textContent = fmt(start + (end - start) * e);
    if (p < 1) element._raf = requestAnimationFrame(paso);
  };
  element._raf = requestAnimationFrame(paso);
}
// Muestra un número animado: la primera vez sube desde 0; después, del valor anterior al nuevo.
function contar(nodo, valor, dec = 0) {
  if (!nodo) return;
  const destino = numero(valor);
  if (destino === null) { cancelAnimationFrame(nodo._raf || 0); nodo.textContent = '—'; delete nodo.dataset.valor; return; }
  const inicio = numero(nodo.dataset.valor);
  nodo.dataset.valor = String(destino);
  animateValue(nodo, inicio === null ? 0 : inicio, destino, 800, dec);
}
// Latido de la tarjeta (scale 1 → 1,05 → 1 con aro de color) si el valor cambia mucho (≥ 10 % de su
// escala) o cambia de estado: verde si mejora o es normal, rojo si empeora o sigue en alerta/crítico.
const ESCALA_KPI = { glucosa: 210, bacterias: 100 };  // NUEVO: rango de cada potenciómetro
const GRAVEDAD = { NORMAL: 0, ALERTA: 1, CRITICO: 2 };
function latidoSiCambia(clave, antes, ahora) {
  const gA = GRAVEDAD[UMBRAL[clave](antes)], gN = GRAVEDAD[UMBRAL[clave](ahora)];
  if (gA === gN && Math.abs(ahora - antes) < 0.1 * ESCALA_KPI[clave]) return;
  latido($('kpi-' + clave), gN > gA || (gN === gA && gN > 0) ? 'pulse-danger' : 'pulse-success');
}
function latido(tarjeta, clase) {
  if (!tarjeta || reducirMovimiento.matches) return;
  tarjeta.classList.remove('pulse-success', 'pulse-danger');
  void tarjeta.offsetWidth;                                    // reinicia la animación si ya estaba
  tarjeta.classList.add(clase);
  clearTimeout(tarjeta._latido);
  tarjeta._latido = setTimeout(() => tarjeta.classList.remove(clase), 700);
}

/* ---------------------------------------------------------------- 7. Temas */
function setTheme(theme) {
  if (!TEMAS.includes(theme)) theme = 'light';
  document.body.setAttribute('data-theme', theme);
  document.documentElement.style.colorScheme = theme === 'dark' ? 'dark' : 'light';
  try { localStorage.setItem('theme', theme); } catch (e) { /* modo privado: el tema dura solo esta sesión */ }
  document.querySelectorAll('[data-theme-option]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.themeOption === theme)));
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', COLOR_META[theme]);
  estado.tema = theme;
  recolorearGraficos();   // Chart.js no lee variables CSS: se regeneran sus colores y se llama a chart.update()
}
// NUEVO: al pulsar un tema, colores, fondos, bordes y sombras se funden en 250 ms en vez de cambiar de golpe.
// La clase «cambiando-tema» activa esas transiciones solo durante el cambio (style.css, sección 13), así que no
// frenan los hover ni bloquean clics. setTheme() no cambia; con «reducir movimiento» el cambio es instantáneo.
let finFundidoTema = 0;                                                          // NUEVO
function cambiarTemaConFundido(theme) {                                          // NUEVO
  if (document.body.getAttribute('data-theme') !== theme && !reducirMovimiento.matches) {  // NUEVO
    document.documentElement.classList.add('cambiando-tema');                    // NUEVO
    clearTimeout(finFundidoTema);                                                // NUEVO
    finFundidoTema = setTimeout(() => document.documentElement.classList.remove('cambiando-tema'), 320);  // NUEVO
  }
  setTheme(theme);                                                               // NUEVO
}

/* ---------------------------------------------------------------- 8. Chart.js bajo demanda */
let promesaChart = null;
function cargarChartJs() {
  if (window.Chart) return Promise.resolve(window.Chart);
  if (!promesaChart) {
    promesaChart = new Promise((resolver, rechazar) => {
      const s = document.createElement('script');
      s.src = CHART_JS.src; s.integrity = CHART_JS.integrity; s.crossOrigin = 'anonymous'; s.async = true;
      s.onload = () => {
        if (!window.Chart) { promesaChart = null; rechazar(new Error('Chart.js no se inicializó')); return; }
        estado.avisoChart = false; aplicarDefaults(); resolver(window.Chart);
      };
      s.onerror = () => {
        promesaChart = null; s.remove();
        if (!estado.avisoChart) { estado.avisoChart = true; toast('error', 'No se pudieron cargar los gráficos', 'Chart.js se descarga de Internet (jsDelivr). Reintentando en 5s...'); }
        rechazar(new Error('No se pudo descargar Chart.js (¿sin Internet?)'));
      };
      document.head.append(s);
    });
  }
  return promesaChart;
}
function colores() {
  const cs = getComputedStyle(document.body), v = n => cs.getPropertyValue(n).trim();
  return {
    texto: v('--text-muted'), titulo: v('--text-main'), rejilla: v('--divider'), tarjeta: v('--bg-card'), borde: v('--border-color'),
    glucosa: v('--color-glucose'), bacterias: v('--color-bacteria'), arduino: v('--serie-arduino'), wokwi: v('--serie-wokwi'),
    zonaNormal: v('--zona-normal'), zonaAlerta: v('--zona-alerta'),
    // NUEVO: claro y oscuro definen --zona-*-texto (texto de estado); el rosado no, y sigue con --ok-fg / --warn-fg
    textoNormal: v('--zona-normal-texto') || v('--ok-fg'), textoAlerta: v('--zona-alerta-texto') || v('--warn-fg'),
    violeta: v('--neon-violeta'),
    fuente: v('--font-ui') || 'system-ui', fondoEtiqueta: alfa(v('--bg-card'), 0.9)
  };
}
function aplicarDefaults() {
  if (!window.Chart) return;
  const c = colores(), d = Chart.defaults;
  d.font.family = c.fuente; d.font.size = 12; d.color = c.texto; d.borderColor = c.rejilla;
  d.maintainAspectRatio = false;
  Object.assign(d.plugins.tooltip, {
    backgroundColor: c.tarjeta, titleColor: c.titulo, bodyColor: c.texto, borderColor: c.borde, borderWidth: 1,
    padding: 12, cornerRadius: 12, boxPadding: 6, usePointStyle: true
  });
  Object.assign(d.plugins.legend.labels, { usePointStyle: true, padding: 16, color: c.titulo });
  d.plugins.tooltip.enabled = false;            // el del canvas no admite desenfoque: se usa uno HTML
  d.plugins.tooltip.external = tooltipCristal;
}
// Tooltip HTML con fondo oscuro translúcido y desenfoque (backdrop-filter), reutilizado por cada gráfico
function tooltipCristal({ chart, tooltip }) {
  const caja = chart.canvas.parentNode;
  let tip = caja.querySelector('.chart-tip');
  if (!tip) { tip = el('div', { class: 'chart-tip', 'aria-hidden': 'true' }); caja.append(tip); }
  if (tooltip.opacity === 0) { tip.classList.remove('is-visible'); return; }
  tip.textContent = '';
  const titulo = (tooltip.title || []).join(' ');
  if (titulo) tip.append(el('p', { class: 'chart-tip-titulo', text: titulo }));
  (tooltip.body || []).forEach((b, i) => {
    const ds = objeto(tooltip.dataPoints && tooltip.dataPoints[i] && tooltip.dataPoints[i].dataset);
    const punto = el('span', { class: 'chart-tip-punto' });
    punto.style.background = [ds.hoverBackgroundColor, ds.borderColor, ds.backgroundColor].find(v => typeof v === 'string') || '#fff';
    tip.append(el('p', { class: 'chart-tip-linea' }, punto, document.createTextNode(lista(b.lines).join(' '))));
  });
  tip.classList.add('is-visible');
  const ancho = tip.offsetWidth, max = caja.clientWidth;      // que no se salga de la tarjeta por los lados
  const x = Math.min(Math.max(chart.canvas.offsetLeft + tooltip.caretX, ancho / 2 + 4), max - ancho / 2 - 4);
  tip.style.left = `${x}px`; tip.style.top = `${chart.canvas.offsetTop + tooltip.caretY}px`;
}

// Registro de gráficos vivos: id del canvas → { chart, construir(colores) }
const graficos = new Map();
function dibujar(id, construir) {
  const config = construir(colores());
  const previo = graficos.get(id);
  if (previo && previo.chart.config.type === config.type) {   // se actualiza en el mismo lienzo
    previo.construir = construir;
    previo.chart.data = config.data; previo.chart.options = config.options;
    previo.chart.update('none');
    return previo.chart;
  }
  if (previo) previo.chart.destroy();
  const chart = new Chart($(id), config);
  graficos.set(id, { chart, construir });
  return chart;
}
function recolorearGraficos() {
  if (!window.Chart || !graficos.size) { aplicarDefaults(); return; }
  aplicarDefaults();
  for (const g of graficos.values()) {
    const c = g.construir(colores());
    g.chart.data = c.data; g.chart.options = c.options;
    g.chart.update('none');
  }
}
function destruirGraficos() {
  for (const g of graficos.values()) g.chart.destroy();
  graficos.clear();
  document.querySelectorAll('.chart-tip').forEach(t => t.classList.remove('is-visible'));
}

// Plugin mínimo: sombrea rangos (NORMAL / ALERTA) detrás de los datos.
function recorrerBandas(chart, opts, pintar) {
  const bandas = (opts && opts.lista) || [];
  if (!bandas.length) return;
  const { ctx, chartArea: a, scales: { x, y } } = chart;
  ctx.save();
  for (const b of bandas) {
    const px0 = b.x0 !== undefined ? x.getPixelForValue(b.x0) : a.left, px1 = b.x1 !== undefined ? x.getPixelForValue(b.x1) : a.right;
    const py0 = b.y0 !== undefined ? y.getPixelForValue(b.y0) : a.bottom, py1 = b.y1 !== undefined ? y.getPixelForValue(b.y1) : a.top;
    const L = Math.max(a.left, Math.min(px0, px1)), R = Math.min(a.right, Math.max(px0, px1));
    const T = Math.max(a.top, Math.min(py0, py1)), B = Math.min(a.bottom, Math.max(py0, py1));
    if (R > L && B > T) pintar(ctx, b, L, T, R, B);
  }
  ctx.restore();
}
const pluginBandas = {
  id: 'bandas',
  beforeDatasetsDraw(chart, args, opts) {          // relleno detrás de barras y líneas
    recorrerBandas(chart, opts, (ctx, b, L, T, R, B) => { ctx.fillStyle = b.color; ctx.fillRect(L, T, R - L, B - T); });
  },
  afterDatasetsDraw(chart, args, opts) {           // etiqueta encima, con fondo: ninguna barra la tapa
    recorrerBandas(chart, opts, (ctx, b, L, T) => {
      if (!b.texto) return;
      ctx.font = '600 12px ' + Chart.defaults.font.family;
      const w = ctx.measureText(b.texto).width + 14, h = 22, px = L + 6, py = T + 6;
      ctx.fillStyle = b.fondoTexto || 'rgba(255,255,255,.9)';
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(px, py, w, h, 6); else ctx.rect(px, py, w, h);
      ctx.fill();
      ctx.fillStyle = b.colorTexto || Chart.defaults.color; ctx.textBaseline = 'middle';
      ctx.fillText(b.texto, px + 7, py + h / 2 + 0.5);
    });
  }
};
// Animación de entrada por gráfico (no se toca Chart.defaults.animation: reemplazarlo rompe sus easings)
function animacion() { return reducirMovimiento.matches ? false : { duration: 1000, easing: 'easeOutQuart' }; }
// Barras con degradado vertical: neón intenso arriba y más tenue en la base (en vez de color plano)
function degradadoBarra(color) {
  return ctx => {
    const { chart } = ctx, area = chart.chartArea;
    if (!area) return color;
    const g = chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
    g.addColorStop(0, color); g.addColorStop(1, alfa(color, 0.45));
    return g;
  };
}
function escala(c, titulo, extra = {}) {
  const { ticks = {}, grid = {}, ...resto } = extra;
  return {
    grid: { color: c.rejilla, drawTicks: false, ...grid },
    border: { display: false },
    ticks: { color: c.texto, padding: 8, font: { size: 12 }, ...ticks },
    title: { display: Boolean(titulo), text: titulo, color: c.texto, font: { size: 12, weight: '500' } },
    ...resto
  };
}
function degradado(color, arriba = 0.2) {      // NUEVO: relleno suave bajo la línea, color al 20 % → transparente (antes 35 %)
  return ctx => {
    const { chart } = ctx, area = chart.chartArea;
    if (!area) return 'transparent';
    const g = chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
    g.addColorStop(0, alfa(color, arriba)); g.addColorStop(1, alfa(color, 0));
    return g;
  };
}

/* ---------------------------------------------------------------- 9. Navegación de pestañas */
function switchTab(tabId) {
  if (!TABS[tabId]) tabId = 'resumen';
  if (tabId === estado.tab) return;
  if (estado.controlador) estado.controlador.abort();     // cancela descargas de la pestaña anterior
  clearTimeout(estado.temporizador); estado.reintentos = 0;
  detenerResumen();
  destruirGraficos();                                     // libera la memoria de Chart.js
  document.querySelectorAll('.tab').forEach(s => { s.hidden = s.id !== 'tab-' + tabId; });   // display:none
  animarEntrada($('tab-' + tabId));
  document.querySelectorAll('.nav-link').forEach(a => {
    if (a.dataset.tab === tabId) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  const t = TABS[tabId];
  setText('tab-title', t.titulo); setText('tab-subtitle', t.subtitulo);
  setText('filtros-ayuda', typeof t.ayuda === 'function' ? t.ayuda() : t.ayuda);
  document.title = `${t.titulo} · BloodTek Analytics`;
  $('filtro-fuente').disabled = Boolean(t.sinFuente);
  $('filtro-muestras').disabled = Boolean(t.sinMuestras);
  estado.tab = tabId;
  if (estado.anunciar) setText('anuncio', `Sección ${t.titulo}`);
  estado.anunciar = true;
  cerrarMenu();
  cargarTab();
  if (tabId === 'resumen') iniciarResumen();
}

// Carga la pestaña visible. Devuelve true si todo fue bien. Si falla, reintenta a los 5 s.
async function cargarTab() {
  if (estado.controlador) estado.controlador.abort();
  estado.controlador = new AbortController();
  clearTimeout(estado.temporizador);
  const tab = estado.tab, signal = estado.controlador.signal;
  if (tab !== 'resumen') refrescarCabecera(signal);       // una sola consulta ligera, sin intervalo
  try {
    await TABS[tab].cargar(signal);
    estado.reintentos = 0;
    return true;
  } catch (error) {
    if (esAbort(error) || signal.aborted) return false;
    if (tab === 'resumen') return false;                  // el Resumen ya vuelve a consultar cada 5 s
    estado.reintentos += 1;
    if (estado.reintentos <= MAX_REINTENTOS) {
      estado.temporizador = setTimeout(() => { if (estado.tab === tab) cargarTab(); }, REINTENTO_MS);
    } else {
      destruirGraficos();
      mostrarEstado(tab, 'error', { causa: error && error.message });
    }
    return false;
  }
}
// Fuera del Resumen la cabecera se actualiza al entrar en la pestaña o al pulsar «Actualizar»
async function refrescarCabecera(signal) {
  try {
    const d = objeto(await fetchData(`${API.estado}?ligero=1`, { signal, cache: 'no-store' })), f = objeto(d.fuentes);
    estado.servidorCaido = false;
    estado.cabecera = { fuentes: { arduino: objeto(f.arduino), wokwi: objeto(f.wokwi) }, ultimo_sondeo_epoch: d.ultimo_sondeo_epoch };
  } catch (e) {
    if (esAbort(e)) return;
    estado.servidorCaido = true;
  }
  pintarConexionGlobal();
}
// Entrada de una pestaña: la sección aparece (.fade-in, 0,3 s) y sus tarjetas, en cascada (.stagger-in,
// 0,1 s de retraso entre una y otra). En el Resumen, además, el anillo entra girando.
function animarEntrada(seccion) {
  if (!seccion || reducirMovimiento.matches) return;
  seccion.classList.remove('fade-in'); void seccion.offsetWidth; seccion.classList.add('fade-in');
  [...seccion.querySelectorAll('.card')].filter(c => c.offsetParent !== null).forEach((c, i) => {
    c.classList.remove('stagger-in'); void c.offsetWidth;
    c.style.animationDelay = `${Math.min(0.1 * (i + 1), 0.6).toFixed(1)}s`;
    c.classList.add('stagger-in');
    clearTimeout(c._entrada);   // se quita al terminar: si no, la animación «congelaría» el hover y el 3D
    c._entrada = setTimeout(() => { c.classList.remove('stagger-in'); c.style.animationDelay = ''; }, 1200);
  });
  if (seccion.id === 'tab-resumen') { const d = $('donut'); d.classList.remove('donut-entra'); void d.offsetWidth; d.classList.add('donut-entra'); }
}
// Inclinación 3D de las tarjetas KPI según el ratón (máx. 5° por eje); solo escritorio con ratón
const conRaton = matchMedia('(min-width: 768px) and (hover: hover) and (pointer: fine)');
function activarTilt() {
  document.querySelectorAll('.kpi').forEach(card => {
    let marco = 0;
    card.addEventListener('mousemove', e => {
      if (!conRaton.matches || reducirMovimiento.matches) return;
      const r = card.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;   // -0,5 … 0,5
      cancelAnimationFrame(marco);
      marco = requestAnimationFrame(() => {
        card.style.transform = `perspective(1000px) rotateX(${(-y * 10).toFixed(2)}deg) rotateY(${(x * 10).toFixed(2)}deg) translateY(-3px)`;
      });
    });
    card.addEventListener('mouseleave', () => { cancelAnimationFrame(marco); card.style.transform = ''; });
  });
}
function iniciarResumen() {
  detenerResumen();
  estado.intervalo = setInterval(() => { if (!document.hidden && estado.tab === 'resumen') cargarTab(); }, RESUMEN_MS);
}
function detenerResumen() { clearInterval(estado.intervalo); estado.intervalo = null; }

// Muestra el esqueleto solo en la primera carga de la pestaña (con gráficos ya dibujados, se actualizan en su sitio)
function prepararCarga(tab) {
  const contenido = $('contenido-' + tab);
  if (!contenido) return;
  if (!graficos.size || contenido.hidden) contenido.querySelectorAll('[data-carga]').forEach(n => cargando(n, true));
}
function terminarCarga(tab) { const c = $('contenido-' + tab); if (c) c.querySelectorAll('[data-carga]').forEach(n => cargando(n, false)); }

// Estado vacío o de error de una pestaña completa
function mostrarEstado(tab, tipo, op = {}) {
  const caja = $('estado-' + tab), contenido = $('contenido-' + tab);
  if (!caja || !contenido) return;
  if (!tipo) { caja.hidden = true; caja.textContent = ''; contenido.hidden = false; return; }
  contenido.hidden = true; caja.hidden = false; caja.textContent = '';
  const err = tipo === 'error', filtrada = estado.fuente !== 'todas' && !TABS[tab].sinFuente && tab !== 'exportar';
  const circulo = el('span', { class: 'icon-circle xl ' + (err ? 'error' : 'blue') });
  circulo.append(icono(err ? 'i-x-circle' : 'i-inbox'));
  const titulo = err ? 'No se pudieron cargar los datos'
    : filtrada ? `Todavía no hay lecturas de ${NOMBRE_CORTO[estado.fuente]}` : 'Todavía no hay lecturas para analizar';
  const texto = err
    ? 'Tras 3 intentos no hubo respuesta. Comprueba que «python inicio.py» siga abierto y que haya Internet (los gráficos se descargan de jsDelivr).'
    : `El panel analiza las lecturas que el servidor recibe de ThingSpeak. Inicia la simulación ${NOMBRE_WOKWI} o conecta el Arduino y espera unos 30 s.`;  // NUEVO: nombre
  const tarjeta = el('div', { class: 'card card-static state' }, circulo, el('h2', { class: 'state-title', text: titulo }), el('p', { class: 'state-text', text: texto }));
  if (err && op.causa) tarjeta.append(el('p', { class: 'state-cause mono', text: op.causa }));
  const acciones = el('div', { class: 'state-actions' });
  if (err) {
    const b = el('button', { class: 'btn btn-primary', type: 'button' });
    b.append(icono('i-refresh'), document.createTextNode('Reintentar'));
    b.addEventListener('click', () => { estado.reintentos = 0; mostrarEstado(tab, null); cargarTab(); });
    acciones.append(b, el('a', { class: 'link', href: API.salud, target: '_blank', rel: 'noopener', text: 'Ver diagnóstico del servidor' }));
  } else if (filtrada) {
    const b = el('button', { class: 'btn btn-primary', type: 'button', text: 'Analizar ambas fuentes' });
    b.addEventListener('click', () => { $('filtro-fuente').value = 'todas'; cambiarFuente('todas'); });
    acciones.append(b);
  } else {
    acciones.append(el('a', { class: 'btn btn-primary', href: '#resumen', text: 'Ver estado de las fuentes' }));
  }
  tarjeta.append(acciones);
  caja.append(tarjeta);
}

/* ---------------------------------------------------------------- 10. Resumen (en vivo cada 5 s) */
async function actualizarResumen(signal) {
  const modo = estado.fuente === 'todas' ? 'auto' : estado.fuente;
  const [rEstado, rEventos] = await Promise.allSettled([
    fetchData(`${API.estado}?modo=${modo}`, { signal, cache: 'no-store' }),
    fetchData(API.eventos, { signal, cache: 'no-store' })
  ]);
  if (signal.aborted) return;
  if (rEstado.status === 'fulfilled') {
    estado.servidorCaido = false;
    banner('resumen-error', null);
    pintarResumen(rEstado.value);
  } else if (!esAbort(rEstado.reason)) {
    estado.servidorCaido = true;
    pintarConexionGlobal();
    banner('resumen-error', 'No hay conexión con el servidor local. Comprueba que «python inicio.py» siga abierto; el panel vuelve a intentarlo cada 5 s.');
    if (!estado.datos) ['glucosa', 'bacterias', 'conexion'].forEach(k => cargando($('kpi-' + k), false));  // NUEVO: las 3 tarjetas que existen
  }
  if (rEventos.status === 'fulfilled') {
    estado.eventos = lista(objeto(rEventos.value).eventos);
    banner('alertas-error', null);
    pintarAlertas();
  } else if (!esAbort(rEventos.reason)) {
    cargando($('alertas-card'), false);
    banner('alertas-error', 'No se pudieron cargar las alertas. El panel vuelve a intentarlo cada 5 s.', () => cargarTab());
  }
  await cargarEstadisticas(signal);
  if (rEstado.status === 'rejected' && !esAbort(rEstado.reason)) throw rEstado.reason;
}

async function cargarEstadisticas(signal) {
  const clave = `${estado.fuente}|${estado.muestras}|${estado.version}`;
  if (clave === estado.statsClave) return;               // sin lecturas nuevas ni filtros nuevos: nada que pedir
  if (estado.statsClave === null) cargando($('estados-card'), true);
  try {
    const [a, s] = await Promise.all([
      fetchData(`${API.analisis}?fuente=${estado.fuente}&limite=${estado.muestras}`, { signal }),
      fetchData(API.salud, { signal, cache: 'no-store' })
    ]);
    if (signal.aborted) return;
    estado.statsClave = clave;
    pintarEstados(objeto(a));
    const conteo = objeto(objeto(s).lecturas);
    contar($('con-total'), Object.values(conteo).reduce((t, v) => t + (numero(v) || 0), 0));
    banner('estados-error', null);
  } catch (e) {
    if (esAbort(e)) return;
    banner('estados-error', 'No se pudieron calcular las estadísticas.', () => { estado.statsClave = null; cargarTab(); });
  } finally {
    if (!signal.aborted) cargando($('estados-card'), false);
  }
}

function pintarResumen(raw) {
  const d = objeto(raw), fuentes = objeto(d.fuentes);
  const a = objeto(fuentes.arduino), w = objeto(fuentes.wokwi), sel = objeto(d.seleccion);
  const anterior = estado.datos ? estado.datos.seleccion.fuente : undefined;
  estado.datos = { ...d, fuentes: { arduino: a, wokwi: w }, seleccion: sel };
  estado.cabecera = estado.datos;
  estado.recibido = Date.now();
  estado.caducidad = numero(d.caducidad_seg) || 135;  // NUEVO: 135 s (M2)
  setText('comp-sub', `La línea se corta si un equipo estuvo más de ${estado.caducidad} s sin publicar (por ejemplo, apagado con el botón)`);
  avisarReloj(objeto(d.reloj));  // NUEVO (M3)
  if (estado.tab === 'resumen') setText('filtros-ayuda', TABS.resumen.ayuda());
  if (d.version !== undefined) estado.version = d.version;
  avisarCambioDeFuente(anterior, sel.fuente);
  pintarConexionGlobal();
  pintarKpis(sel);
  pintarConexion(a, w, sel);
  tic();
}

function avisarCambioDeFuente(antes, ahora) {
  const silenciar = estado.silenciarCambio; estado.silenciarCambio = false;
  if (antes === undefined || antes === ahora || silenciar || estado.fuente !== 'todas') return;
  if (ahora === 'wokwi') toast('warn', `Se muestra el respaldo ${NOMBRE_WOKWI}`, `Arduino lleva más de ${estado.caducidad} s sin publicar.`);  // NUEVO: nombre
  else if (ahora === 'arduino') toast('ok', 'Arduino vuelve a estar en pantalla', 'Llegó una lectura reciente del equipo físico.');
  else toast('warn', 'Sin fuente activa', `Ninguna fuente publicó en los últimos ${estado.caducidad} s.`);
}

function pintarConexionGlobal() {
  const d = estado.cabecera;
  let tipo = 'neutral', texto = 'Conectando…';
  if (estado.servidorCaido) { tipo = 'error'; texto = 'Servidor local sin conexión'; }
  else if (d) {
    const fs = [d.fuentes.arduino, d.fuentes.wokwi];
    const errores = fs.filter(f => f.error).length, configurados = fs.filter(f => f.configurado).length;
    if (d.ultimo_sondeo_epoch === null || d.ultimo_sondeo_epoch === undefined) { tipo = 'neutral'; texto = 'Conectando con ThingSpeak…'; }
    else if (errores && errores >= configurados) { tipo = 'error'; texto = 'ThingSpeak sin respuesta'; }
    else if (errores) { tipo = 'warn'; texto = 'ThingSpeak con errores'; }
    else { tipo = 'ok'; texto = 'ThingSpeak conectado'; }
  }
  $('conn').dataset.estado = tipo;
  setText('conn-text', texto);
  setText('conn-corto', { ok: 'En línea', warn: 'Inestable', error: 'Sin conexión', neutral: 'Conectando' }[tipo]);
  insignia($('conexion-badge'), {
    ok: ['ok', 'Estable', 'i-check'], warn: ['warn', 'Inestable', 'i-alert'],
    error: ['error', 'Sin conexión', 'i-x-circle'], neutral: ['neutral', 'Conectando…', 'i-clock']
  }[tipo]);
}

function pintarKpis(sel) {
  const r = objeto(sel.ultima), hay = Object.keys(r).length > 0;
  const hist = lista(sel.historial);
  const previo = hist.length > 1 && hist[hist.length - 1].entry_id === r.entry_id ? objeto(hist[hist.length - 2]) : {};
  kpiVariable('glucosa', hay ? r.glucosa : null, previo.glucosa, 'mg/dL', r.fecha_utc);
  kpiVariable('bacterias', hay ? r.bacterias : null, previo.bacterias, '%', r.fecha_utc);
  // NUEVO: solo hay tarjetas de glucosa y bacterias (field1 y field2)
  // Conexión con ThingSpeak: el valor (tiempo desde la última lectura) lo actualiza tic() cada segundo
  insignia($('kpi-conexion-badge'), INSIGNIA_CONEXION[sel.estado_conexion] || SIN_DATOS);
  const codigo = numero(r.estado_codigo);
  const nombre = ESTADOS.includes(r.estado) ? r.estado : (codigo !== null ? ESTADOS[codigo] : null);
  const alerta = numero(r.alerta);   // 5-dic: field5 (0/1)
  const est = $('kpi-conexion-estado'), claveEst = `${hay}|${nombre}|${r.led}|${alerta}`;
  if (est.dataset.clave !== claveEst) {
    est.dataset.clave = claveEst; est.textContent = '';
    est.dataset.estado = (hay && ESTADO_DEL_SISTEMA[nombre]) || 'nd';      // NUEVO: color del estado del sistema
    if (hay && nombre) {
      const [, txt, ic] = INSIGNIA_ESTADO[nombre];
      est.append(icono(ic, 'icon icon-sm'), document.createTextNode(
        `Sistema: ${txt}${LED[r.led] ? ' · LED ' + LED[r.led] : ''}${alerta !== null ? ' · alerta ' + (alerta ? 'SÍ' : 'NO') : ''}`));
    } else est.append(icono('i-minus', 'icon icon-sm'), document.createTextNode('Sin lectura en pantalla'));
  }
  const tiempos = hist.map(x => fecha(objeto(x).fecha_utc)).filter(Boolean).map(d => d.getTime() / 1000);
  const intervalos = tiempos.slice(1).map((t, i) => Math.min(Math.max(t - tiempos[i], 0), estado.caducidad * 2));
  const tipico = mediana(intervalos);
  setText('kpi-conexion-detalle', NOMBRE_CORTO[sel.fuente]
    ? `Fuente: ${NOMBRE_CORTO[sel.fuente]}${tipico !== null ? ` · una lectura cada ${Math.round(tipico)} s` : ''}` : 'Sin fuente activa');
  // Minigráficos de fondo con las últimas lecturas de la fuente en pantalla (SVG, sin Chart.js)
  const activas = hist.map(objeto);   // 5-dic: todas; con el botón en APAGADO los equipos no publican
  sparkline('spark-glucosa', activas.map(x => x.glucosa));
  sparkline('spark-bacterias', activas.map(x => x.bacterias));
  sparkline('spark-conexion', intervalos);
  ['glucosa', 'bacterias', 'conexion'].forEach(k => cargando($('kpi-' + k), false));  // NUEVO: las 3 tarjetas
}
function mediana(valores) {
  if (!valores.length) return null;
  const v = [...valores].sort((a, b) => a - b), m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
}
// Minigráfico SVG: curva suave (Catmull-Rom → Bézier, como tension 0.4) con relleno degradado.
// Escala vertical propia de cada tarjeta; solo se redibuja si cambian los valores.
function sparkline(id, valores) {
  const svg = $(id); if (!svg) return;
  const vals = valores.map(numero).filter(v => v !== null).slice(-45);
  const clave = vals.join(',');
  if (svg.dataset.clave === clave) return;
  svg.dataset.clave = clave;
  const linea = svg.querySelector('.sp-line'), area = svg.querySelector('.sp-area');
  if (vals.length < 2) { svg.classList.add('vacia'); linea.setAttribute('d', 'M0 30 L100 30'); area.setAttribute('d', ''); return; }
  svg.classList.remove('vacia');
  let min = Math.min(...vals), max = Math.max(...vals);
  if (max - min < 1e-9) { min -= 1; max += 1; }
  const p = vals.map((v, i) => [(100 * i) / (vals.length - 1), 34 - (28 * (v - min)) / (max - min)]);
  const f = n => n.toFixed(2);
  let d = `M${f(p[0][0])} ${f(p[0][1])}`;
  for (let i = 0; i < p.length - 1; i++) {
    const p0 = p[i - 1] || p[i], p1 = p[i], p2 = p[i + 1], p3 = p[i + 2] || p2, k = 0.2;
    d += ` C${f(p1[0] + (p2[0] - p0[0]) * k)} ${f(p1[1] + (p2[1] - p0[1]) * k)} ${f(p2[0] - (p3[0] - p1[0]) * k)} ${f(p2[1] - (p3[1] - p1[1]) * k)} ${f(p2[0])} ${f(p2[1])}`;
  }
  linea.setAttribute('d', d);
  area.setAttribute('d', `${d} L100 40 L0 40 Z`);
}
function kpiVariable(clave, valor, anterior, unidad, fechaUtc) {
  const v = numero(valor), p = numero(anterior);
  const mostrado = numero($(`kpi-${clave}-valor`).dataset.valor);   // lo que se veía antes de este dato
  contar($(`kpi-${clave}-valor`), v);
  if (mostrado !== null && v !== null) latidoSiCambia(clave, mostrado, v);
  insignia($(`kpi-${clave}-badge`), v === null ? SIN_DATOS : INSIGNIA_ESTADO[UMBRAL[clave](v)]);
  const t = $(`kpi-${clave}-tendencia`); t.textContent = '';
  if (v === null || p === null) {
    t.removeAttribute('data-dir');
    t.append(icono('i-minus', 'icon icon-sm'), document.createTextNode('Sin referencia'));
  } else {
    const dif = v - p;
    t.dataset.dir = dif > 0 ? 'up' : dif < 0 ? 'down' : 'flat';
    t.append(icono(dif > 0 ? 'i-trend-up' : dif < 0 ? 'i-trend-down' : 'i-trend-flat', 'icon icon-sm'),
      document.createTextNode(dif === 0 ? 'Igual que la anterior' : `${dif > 0 ? '+' : '−'}${fmNum(Math.abs(dif))} vs. anterior`),
      el('span', { class: 'sr-only', text: ` ${unidad}` }));
  }
  const h = $(`kpi-${clave}-hora`);
  setText(`kpi-${clave}-hora`, fechaUtc ? fmCuando(fechaUtc) : '—');
  if (fechaUtc) h.setAttribute('datetime', fechaUtc); else h.removeAttribute('datetime');
}

function pintarConexion(a, w, sel) {
  for (const [id, f] of [['arduino', a], ['wokwi', w]]) {
    insignia($(id + '-badge'), f.configurado === null || f.configurado === undefined
      ? INSIGNIA_CONEXION.CONSULTANDO : (INSIGNIA_CONEXION[f.estado_conexion] || SIN_DATOS));
  }
  const nombre = NOMBRE_CORTO[sel.fuente];
  setText('con-fuente', nombre ? (sel.fuente === 'wokwi' && estado.fuente === 'todas' ? `${NOMBRE_WOKWI} · respaldo` : NOMBRE_FUENTE[sel.fuente]) : 'Ninguna');  // NUEVO: nombre
  const ultimas = [a.ultima, w.ultima].map(objeto).filter(u => fecha(u.fecha_utc));
  ultimas.sort((x, y) => fecha(y.fecha_utc) - fecha(x.fecha_utc));
  setText('con-ultimo', ultimas.length ? `${fmFechaHora(ultimas[0].fecha_utc)} · ${NOMBRE_CORTO[ultimas[0].fuente] || ''}`.trim() : '—');
  // El panel lee ThingSpeak, no el cable: si el Arduino no envía nada nuevo, se explica cómo hacerlo llegar
  banner('arduino-pista', a.configurado && !a.error && a.estado_conexion === 'SIN_DATOS'
    ? 'El Arduino no ha enviado lecturas nuevas a ThingSpeak. Este panel no lee el cable USB: arranca el puente («./iniciar.sh --usb»; en Windows, «PUENTE_USB.bat») y escribe la Write API Key del canal Arduino (con Enter solo guarda en el PC). Con Wi-Fi, revisa la red y la clave del sketch.'
    : null);  // NUEVO: el puente guarda en datos/ sin clave; solo publica si se le da la Write API Key
  const fallos = [['Arduino', a], [NOMBRE_WOKWI, w]].filter(([, f]) => f.error);  // NUEVO: nombre
  banner('conexion-aviso', fallos.length
    ? `No se pudo consultar ThingSpeak (${fallos.map(([n, f]) => `${n}: ${f.error}`).join(' · ')}). Revisa la conexión a Internet; el servidor reintenta cada 20 s y los valores pueden venir de la caché.`
    : null);
}

// Cada segundo: anillo de caducidad, barras y «hace X». No pide nada al servidor.
function tic() {
  if (document.hidden || estado.tab !== 'resumen' || !estado.datos) return;
  const extra = (Date.now() - estado.recibido) / 1000, cad = estado.caducidad;
  let vencioActiva = false;
  for (const id of ['arduino', 'wokwi']) {
    const f = estado.datos.fuentes[id], e0 = numero(f.edad_seg), u = objeto(f.ultima);
    if (e0 === null) {
      $(id + '-barra').style.width = '0%';
      setText(id + '-meta', f.configurado === false ? 'Falta el Channel ID en config.local.json' : 'Sin lecturas todavía');
      continue;
    }
    const edad = e0 + extra, resto = cad - edad;
    $(id + '-barra').style.width = `${Math.max(0, Math.min(100, (100 * resto) / cad))}%`;
    setText(id + '-meta', `Entrada #${u.entry_id ?? '—'} · hace ${fmEdad(edad)}`);
    if (f.estado_conexion === 'EN_LINEA' && resto <= 0) vencioActiva = true;
  }
  const e0 = numero(estado.datos.seleccion.edad_seg);
  if (e0 === null) {
    anillo(0, '—', 'Sin fuente activa');
    // NUEVO (F7 y B6): sin fuente en pantalla, Conexión muestra igual la edad REAL de la lectura más reciente
    // NUEVO: de cualquiera de las dos fuentes (antes «—», y a veces «— s» con la unidad vieja).
    // NUEVO: solo las fuentes del filtro (con «Arduino» no se muestra la edad de Wokwi, y al revés).
    const modo = estado.datos.modo, ids = modo === 'arduino' || modo === 'wokwi' ? [modo] : ['arduino', 'wokwi'];  // NUEVO
    const edades = ids.map(id => numero(estado.datos.fuentes[id].edad_seg)).filter(v => v !== null);  // NUEVO
    if (edades.length) { const edad = Math.min(...edades) + extra; setText('con-edad', fmEdad(edad)); edadConexion(edad); }  // NUEVO
    else {  // NUEVO
      setText('con-edad', '—'); setText('kpi-conexion-valor', '—'); setText('kpi-conexion-unidad', 'desde la última lectura');  // NUEVO
      $('kpi-conexion-valor').parentElement.classList.remove('largo');  // NUEVO
    }
  } else {
    const edad = e0 + extra, resto = cad - edad;
    anillo(Math.max(0, resto / cad), resto > 0 ? `${Math.ceil(resto)} s` : '0 s', resto > 0 ? 'para caducar' : 'Lectura caducada');
    setText('con-edad', fmEdad(edad));
    edadConexion(edad);  // NUEVO: funcion compartida
  }
  // Si la fuente en pantalla acaba de caducar, se consulta ya (el cambio a Wokwi se ve al instante)
  if (vencioActiva && !estado.reconsultando && estado.reconsultadoPara !== estado.recibido && Date.now() - estado.recibido > 3000) {
    estado.reconsultando = true; estado.reconsultadoPara = estado.recibido;
    cargarTab().finally(() => { estado.reconsultando = false; });
  }
}
function edadConexion(edad) {  // NUEVO: número grande y unidad pequeña, como el resto de tarjetas
  const seg = Math.floor(edad);
  setText('kpi-conexion-valor', seg < 100 ? seg : fmEdad(edad));
  $('kpi-conexion-valor').parentElement.classList.toggle('largo', seg >= 100);  // NUEVO: «12 min 40 s» (ver style.css)
  setText('kpi-conexion-unidad', seg < 100 ? 's desde la última lectura' : 'desde la última lectura');
}
function avisarReloj(reloj) {  // NUEVO (M3): aviso discreto si el reloj del PC no coincide con el de ThingSpeak
  const d = numero(reloj.desfase_seg);
  banner('aviso-reloj', reloj.fuera_de_hora && d !== null
    ? `El reloj de este PC va ${fmEdad(Math.abs(d))} ${d > 0 ? 'adelantado' : 'atrasado'} respecto a ThingSpeak. Las edades se calculan con la hora de ThingSpeak; conviene poner en hora el PC.`
    : null);
}
function anillo(fraccion, texto, sub) {
  const C = 2 * Math.PI * 50, c = $('ring-value');
  c.style.strokeDasharray = String(C);
  c.style.strokeDashoffset = String(C * (1 - Math.max(0, Math.min(1, fraccion))));
  setText('ring-texto', texto); setText('ring-sub', sub);
  $('ring').setAttribute('aria-label', `Lectura en pantalla: ${texto} ${sub}`);
}

function pintarEstados(a) {
  const est = objeto(a.estados);
  setText('estados-sub', `${NOMBRE_FUENTE[a.fuente] || 'Ambas fuentes'} · últimas ${numero(a.limite) || estado.muestras} por fuente`);
  contar($('donut-total'), numero(a.lecturas) || 0);
  const segs = ESTADOS.map(e => ({ e, p: numero(objeto(est[e]).porcentaje) || 0, s: numero(objeto(est[e]).segundos) || 0 }));
  dibujarDonut(segs);
  const ul = $('leyenda-estados'); ul.textContent = '';
  for (const s of segs) {
    const [, , ic] = INSIGNIA_ESTADO[s.e];
    ul.append(el('li', {}, el('span', { class: 'dot dot-' + s.e.toLowerCase() }), icono(ic, 'icon icon-sm'),
      el('span', { text: NOMBRE_ESTADO[s.e] }), el('span', { class: 'pct', text: `${fmNum(s.p)} %` }), el('span', { class: 'dur', text: fmEdad(s.s) })));
  }
  $('donut').setAttribute('aria-label', 'Tiempo por estado: ' + segs.map(s => `${NOMBRE_ESTADO[s.e]} ${fmNum(s.p)} %`).join(', '));
}
function dibujarDonut(segs) {
  const R = 62, W = 18, C = 2 * Math.PI * R, HUECO = 8;   // hueco = fondo de la tarjeta (como borderWidth 4 + borderColor)
  const visibles = segs.filter(s => s.p > 0).length;
  let inicio = 0;
  for (const s of segs) {
    const c = document.querySelector('.seg-' + s.e.toLowerCase());
    const largo = (C * s.p) / 100;
    if (s.p <= 0) { c.style.opacity = '0'; c.style.strokeDasharray = `0 ${C}`; continue; }
    c.style.opacity = '1';
    if (visibles === 1) { c.style.strokeLinecap = 'butt'; c.style.strokeDasharray = `${C} 0`; c.style.strokeDashoffset = '0'; continue; }
    c.style.strokeLinecap = 'round';     // los extremos redondeados ocupan W/2 a cada lado: se descuentan
    c.style.strokeDasharray = `${Math.max(largo - W - HUECO, 0.001)} ${C}`;
    c.style.strokeDashoffset = String(-(inicio + W / 2 + HUECO / 2));
    inicio += largo;
  }
}

function pintarAlertas() {
  const todos = estado.eventos.map(objeto);
  const cuenta = { todas: todos.length, ERROR: 0, AVISO: 0, INFO: 0 };
  todos.forEach(e => { if (cuenta[e.nivel] !== undefined) cuenta[e.nivel] += 1; });
  Object.entries(cuenta).forEach(([k, v]) => setText('cnt-' + k, v));
  const filtrados = estado.severidad === 'todas' ? todos : todos.filter(e => e.nivel === estado.severidad);
  const claveAlertas = estado.severidad + '|' + todos.map(e => `${e.id}:${e.nivel}`).join(',');
  if (claveAlertas === estado.alertasClave) { cargando($('alertas-card'), false); return; }
  estado.alertasClave = claveAlertas;
  const tb = $('alertas-body'); tb.textContent = '';
  const vacio = $('alertas-vacio'); vacio.textContent = '';
  vacio.hidden = filtrados.length > 0; $('alertas-tabla').hidden = filtrados.length === 0;
  if (!filtrados.length) {
    const circ = el('span', { class: 'icon-circle ok' }); circ.append(icono('i-check'));
    vacio.append(circ, el('strong', { text: estado.severidad === 'todas' ? 'Sin alertas registradas' : 'No hay alertas de este tipo' }),
      el('span', { text: estado.severidad === 'todas' ? 'Las consultas a ThingSpeak funcionan sin incidencias.' : 'Prueba con otra gravedad.' }));
    if (estado.severidad !== 'todas') {
      const b = el('button', { class: 'btn btn-secondary', type: 'button', text: 'Ver todas' });
      b.addEventListener('click', () => elegirSeveridad('todas'));
      vacio.append(b);
    }
  } else {
    for (const ev of filtrados.slice(0, 20)) {
      const badge = el('span'); insignia(badge, INSIGNIA_NIVEL[ev.nivel] || ['neutral', String(ev.nivel || '—'), 'i-info']);
      const hora = el('time', { class: 'mono', text: fmFechaHora(ev.fecha_utc) }); if (ev.fecha_utc) hora.setAttribute('datetime', ev.fecha_utc);
      tb.append(el('tr', {},
        el('td', {}, badge),
        el('td', { text: NOMBRE_CORTO[ev.fuente_id] || 'Sistema' }),
        el('td', { class: 'nowrap' }, hora),
        el('td', { class: 'mono detalle', text: ev.detalle || '—' }),
        el('td', { class: 'num mono', text: ev.id ?? '—' })));
    }
  }
  cargando($('alertas-card'), false);
}
function elegirSeveridad(sev) {
  estado.severidad = sev;
  document.querySelectorAll('[data-severidad]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.severidad === sev)));
  pintarAlertas();
}

/* ---------------------------------------------------------------- 11. Histogramas */
function normalizarHist(h) {
  h = objeto(h);
  return {
    etiquetas: lista(h.etiquetas).map(String), frecuencias: lista(h.frecuencias).map(v => numero(v) || 0),
    minimo: numero(h.minimo) ?? 0, maximo: numero(h.maximo) ?? 100, ancho: numero(h.ancho) || 10,
    total: numero(h.total) || 0, resumen: objeto(h.resumen)
  };
}
async function dibujarHistogramas(signal) {
  prepararCarga('histogramas');
  const [raw] = await Promise.all([
    fetchData(`${API.histograma}?fuente=${estado.fuente}&limite=${estado.muestras}`, { signal }),
    cargarChartJs()
  ]);
  if (signal.aborted) return;
  const d = objeto(raw), g = normalizarHist(d.glucosa), b = normalizarHist(d.bacterias);
  if (!g.total && !b.total) { destruirGraficos(); mostrarEstado('histogramas', 'vacio'); return; }
  mostrarEstado('histogramas', null);
  dibujar('chart-hist-glucosa', c => configHistograma(g, 'Glucosa simulada (mg/dL)', c.violeta, [70, 140], c));
  dibujar('chart-hist-bacterias', c => configHistograma(b, 'Bacterias simuladas (%)', c.violeta, [0, 40], c));
  insignia($('hg-n'), ['info', `n = ${g.total}`, 'i-sigma']);
  insignia($('hb-n'), ['info', `n = ${b.total}`, 'i-sigma']);
  statsInline('hg-stats', g.resumen, 'mg/dL');
  statsInline('hb-stats', b.resumen, '%');
  $('chart-hist-glucosa').setAttribute('aria-label', describirHist('glucosa', g, 'mg/dL'));
  $('chart-hist-bacterias').setAttribute('aria-label', describirHist('bacterias', b, '%'));
  terminarCarga('histogramas');
}
function configHistograma(h, titulo, color, normal, c) {
  const indice = v => (v - h.minimo) / h.ancho - 0.5;   // valor de la variable → posición en el eje de categorías
  return {
    type: 'bar',
    data: { labels: h.etiquetas, datasets: [{
      label: titulo, data: h.frecuencias, backgroundColor: degradadoBarra(color), hoverBackgroundColor: color,
      borderRadius: 6, maxBarThickness: 28, barPercentage: 0.8, categoryPercentage: 0.9
    }] },
    options: {
      animation: animacion(),
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { title: i => `Rango ${i[0].label}`, label: i => `${i.parsed.y} lecturas (${h.total ? Math.round((100 * i.parsed.y) / h.total) : 0} %)` } },
        bandas: { lista: [{ x0: indice(normal[0]), x1: indice(normal[1]), color: c.zonaNormal, texto: 'Rango normal', colorTexto: c.textoNormal, fondoTexto: c.fondoEtiqueta }] }
      },
      scales: { x: escala(c, titulo, { grid: { display: false } }), y: escala(c, 'Frecuencia (n.º de lecturas)', { beginAtZero: true, ticks: { precision: 0 } }) }
    },
    plugins: [pluginBandas]
  };
}
function statsInline(id, r, unidad) {
  const dl = $(id); dl.textContent = '';
  const filas = [['Media', r.media, unidad], ['Mediana', r.mediana, unidad], ['Desviación', r.desviacion, unidad], ['Mínimo', r.minimo, unidad], ['Máximo', r.maximo, unidad]];
  for (const [n, v, u] of filas) dl.append(el('div', {}, el('dt', { text: n }), el('dd', { text: numero(v) === null ? '—' : `${fmNum(v)} ${u}` })));
}
function describirHist(nombre, h, unidad) {
  let max = -1, idx = -1;
  h.frecuencias.forEach((f, i) => { if (f > max) { max = f; idx = i; } });
  return idx < 0 ? `Histograma de ${nombre} sin datos`
    : `Histograma de ${nombre}: ${h.total} lecturas; el rango más frecuente es ${h.etiquetas[idx]} ${unidad} con ${max} lecturas.`;
}

/* ---------------------------------------------------------------- 12. Dispersión */
async function dibujarDispersion(signal) {
  prepararCarga('dispersion');
  const [raw] = await Promise.all([
    fetchData(`${API.dispersion}?fuente=${estado.fuente}&limite=${estado.muestras}`, { signal }),
    cargarChartJs()
  ]);
  if (signal.aborted) return;
  const d = objeto(raw), n = numero(d.n) || 0, puntos = objeto(d.puntos), t = d.tendencia ? objeto(d.tendencia) : null;
  if (!n) { destruirGraficos(); mostrarEstado('dispersion', 'vacio'); return; }
  mostrarEstado('dispersion', null);
  dibujar('chart-dispersion', c => configDispersion(puntos, t, c));
  pintarCorrelacion(n, t);
  $('chart-dispersion').setAttribute('aria-label', `Dispersión de ${n} lecturas de glucosa frente a bacterias` + (t ? `; correlación r = ${fmNum(t.r, 2)}` : ''));
  terminarCarga('dispersion');
}
function configDispersion(puntos, t, c) {
  const radio = ctx => Math.min(4 + Math.sqrt((ctx.raw && ctx.raw.n) || 1) * 1.8, 18);   // más lecturas repetidas = punto mayor
  const serie = f => lista(puntos[f]).map(p => ({ x: numero(p[0]), y: numero(p[1]), n: numero(p[2]) || 1 })).filter(p => p.x !== null && p.y !== null);
  const datasets = [];
  for (const [f, estilo] of [['arduino', 'circle'], ['wokwi', 'triangle']]) {
    const datos = serie(f);
    if (datos.length) datasets.push({ label: NOMBRE_FUENTE[f], data: datos, pointStyle: estilo, backgroundColor: alfa(c[f], 0.5), borderColor: c[f], borderWidth: 1.5, pointRadius: radio, pointHoverRadius: ctx => radio(ctx) + 2, clip: false });
  }
  if (t && lista(t.puntos).length === 2) {
    datasets.push({ type: 'line', label: 'Tendencia', data: t.puntos.map(p => ({ x: numero(p[0]), y: numero(p[1]) })), borderColor: c.titulo, borderDash: [6, 6], borderWidth: 2, pointRadius: 0, pointHoverRadius: 0, pointStyle: 'line', fill: false });
  }
  return {
    type: 'scatter', data: { datasets },
    options: {
      animation: animacion(),
      plugins: {
        legend: { position: 'top', align: 'end' },
        tooltip: { callbacks: { label: i => (i.dataset.type === 'line' ? 'Línea de tendencia' : `${i.dataset.label}: glucosa ${i.raw.x} · bacterias ${i.raw.y} · ${i.raw.n} lectura${i.raw.n > 1 ? 's' : ''}`) } },
        bandas: { lista: [
          { x0: 60, x1: 180, y0: 0, y1: 70, color: c.zonaAlerta, texto: 'ALERTA', colorTexto: c.textoAlerta, fondoTexto: c.fondoEtiqueta },
          { x0: 70, x1: 140, y0: 0, y1: 40, color: c.zonaNormal, texto: 'NORMAL', colorTexto: c.textoNormal, fondoTexto: c.fondoEtiqueta }
        ] }
      },
      scales: { x: escala(c, 'Glucosa simulada (mg/dL)', { type: 'linear', min: 40, max: 250, grid: { display: false } }), y: escala(c, 'Bacterias simuladas (%)', { min: 0, max: 100 }) }
    },
    plugins: [pluginBandas]
  };
}
function pintarCorrelacion(n, t) {
  setText('corr-n', n);
  if (!t) {
    ['corr-r', 'corr-r2', 'corr-pendiente', 'corr-ecuacion'].forEach(id => setText(id, '—'));
    insignia($('corr-fuerza'), ['neutral', 'Sin tendencia', 'i-minus']);
    setText('corr-texto', 'Hacen falta al menos 2 lecturas con glucosas distintas para calcular la tendencia.');
    return;
  }
  const r = numero(t.r) ?? 0, r2 = numero(t.r2) ?? 0, m = numero(t.pendiente) ?? 0, b = numero(t.intercepto) ?? 0;
  setText('corr-r', fmNum(r, 3)); setText('corr-r2', fmNum(r2, 3)); setText('corr-pendiente', fmNum(m, 3));
  setText('corr-ecuacion', `bacterias = ${fmNum(m, 3)} × glucosa ${b < 0 ? '−' : '+'} ${fmNum(Math.abs(b), 2)}`);
  const fuerza = { nula: 'Nula', debil: 'Débil', moderada: 'Moderada', fuerte: 'Fuerte' }[t.fuerza] || 'Sin dato';
  insignia($('corr-fuerza'), [t.fuerza === 'fuerte' ? 'crit' : t.fuerza === 'moderada' ? 'warn' : 'info', `Correlación ${fuerza.toLowerCase()}`, 'i-sigma']);
  const lectura = t.fuerza === 'nula' ? 'las dos perillas se movieron de forma independiente: la glucosa no ayuda a predecir las bacterias.'
    : r > 0 ? 'al subir la perilla de glucosa, la de bacterias también tendió a subir.' : 'al subir la perilla de glucosa, la de bacterias tendió a bajar.';
  setText('corr-texto', `La recta explica el ${fmNum(r2 * 100, 0)} % de la variación. En esta simulación ${lectura} Cada variable sale de un potenciómetro distinto, así que la correlación describe cómo se giraron las perillas, no una relación biológica.`);
}

/* ---------------------------------------------------------------- 13. Comparativa */
async function dibujarComparativa(signal) {
  prepararCarga('comparativa');
  const [raw] = await Promise.all([fetchData(`${API.comparativa}?limite=${estado.muestras}`, { signal }), cargarChartJs()]);
  if (signal.aborted) return;
  const d = objeto(raw);
  estado.comparativa = { series: objeto(d.series), estadisticas: objeto(d.estadisticas) };
  const total = lista(estado.comparativa.series.arduino).length + lista(estado.comparativa.series.wokwi).length;
  if (!total) { destruirGraficos(); mostrarEstado('comparativa', 'vacio'); return; }
  mostrarEstado('comparativa', null);
  pintarComparativa();
  terminarCarga('comparativa');
}
function pintarComparativa() {
  const d = estado.comparativa; if (!d) return;
  if (!lista(d.series.arduino).length && !lista(d.series.wokwi).length) return;
  const v = estado.variable;
  dibujar('chart-comparativa', c => configComparativa(d.series, v, c));
  setText('comp-tabla-sub', v === 'glucosa' ? 'Glucosa (mg/dL)' : 'Bacterias (%)');
  pintarTablaComparativa(d.estadisticas, v);
  $('chart-comparativa').setAttribute('aria-label', `Evolución de ${v} de Arduino (línea continua) y de ${NOMBRE_WOKWI} (línea discontinua)`);  // NUEVO: nombre
}
function configComparativa(series, variable, c) {
  const idx = variable === 'glucosa' ? 1 : 2;
  const eje = variable === 'glucosa' ? { min: 40, max: 250, titulo: 'Glucosa simulada (mg/dL)', y0: 70, y1: 140 } : { min: 0, max: 100, titulo: 'Bacterias simuladas (%)', y0: 0, y1: 40 };
  const serie = f => lista(series[f]).map(p => ({ x: numero(p[0]), y: numero(p[idx]) })).filter(p => p.x !== null);   // y = null corta la línea
  const ard = serie('arduino'), wok = serie('wokwi');
  const tiempos = [...ard, ...wok].map(p => p.x);
  let t0 = Math.min(...tiempos), t1 = Math.max(...tiempos);
  if (!(t1 > t0)) { t0 -= 30000; t1 += 30000; }
  const variosDias = t1 - t0 > 20 * 3600e3;
  // Sin puntos visibles salvo en lecturas aisladas (si no, una lectura suelta entre dos cortes desaparecería)
  const aislado = ctx => {
    const datos = ctx.dataset.data, i = ctx.dataIndex, p = datos[i];
    if (!p || p.y === null) return 0;
    const ant = datos[i - 1], sig = datos[i + 1];
    return (!ant || ant.y === null) && (!sig || sig.y === null) ? 4 : 0;
  };
  const linea = (etiqueta, datos, color, extra) => ({
    label: etiqueta, data: datos, borderColor: color, backgroundColor: color, borderWidth: 3, tension: 0.4,
    pointRadius: aislado, pointHoverRadius: 5, pointBackgroundColor: color, spanGaps: false, ...extra
  });
  return {
    type: 'line',
    data: { datasets: [
      linea('Arduino (Real)', ard, c.arduino, { pointStyle: 'circle', fill: 'start', backgroundColor: degradado(c.arduino) }),
      linea(NOMBRE_WOKWI, wok, c.wokwi, { pointStyle: 'triangle', borderDash: [8, 6], fill: 'start', backgroundColor: degradado(c.wokwi) })
    ] },
    options: {
      parsing: false,   // datos ya en {x, y}: Chart.js se salta el preprocesado (sin 'normalized': toleraría mal marcas repetidas)
      animation: animacion(),
      interaction: { mode: 'nearest', intersect: false },
      plugins: {
        legend: { position: 'top', align: 'end' },
        tooltip: { callbacks: { title: i => fmFechaHora(i[0].parsed.x) } },
        bandas: { lista: [{ y0: eje.y0, y1: eje.y1, color: c.zonaNormal, texto: 'Rango normal', colorTexto: c.textoNormal, fondoTexto: c.fondoEtiqueta }] }
      },
      scales: {
        x: escala(c, 'Hora local', { type: 'linear', min: t0, max: t1, grid: { display: false }, ticks: { maxTicksLimit: 7,
          callback: val => new Date(val).toLocaleString('es-PA', variosDias ? { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' } : { hour: '2-digit', minute: '2-digit' }) } }),
        y: escala(c, eje.titulo, { min: eje.min, max: eje.max })
      }
    },
    plugins: [pluginBandas]
  };
}
function pintarTablaComparativa(est, v) {
  const ea = objeto(est.arduino), ew = objeto(est.wokwi);
  const val = (s, k) => numero(objeto(s[v])[k]);
  const pct = (s, e) => numero(objeto(objeto(s.estados)[e]).porcentaje);
  const filas = [
    ['Media', s => val(s, 'media')], ['Mediana', s => val(s, 'mediana')], ['Desviación estándar', s => val(s, 'desviacion')],
    ['Mínimo', s => val(s, 'minimo')], ['Máximo', s => val(s, 'maximo')], ['Lecturas activas', s => val(s, 'n')],
    ['% tiempo normal', s => pct(s, 'NORMAL')], ['% tiempo crítico', s => pct(s, 'CRITICO')]
  ];
  const tb = $('tabla-comparativa'); tb.textContent = '';
  for (const [nombre, f] of filas) {
    const a = f(ea), w = f(ew), dif = a !== null && w !== null ? w - a : null;
    tb.append(el('tr', {}, el('td', { text: nombre }), el('td', { class: 'num', text: fmNum(a, 2) }), el('td', { class: 'num', text: fmNum(w, 2) }),
      el('td', { class: 'num', text: dif === null ? '—' : (dif > 0 ? '+' : dif < 0 ? '−' : '') + fmNum(Math.abs(dif), 2) })));
  }
}

/* ---------------------------------------------------------------- 14. Exportar */
function enlaceCsv() { return estado.fuente === 'todas' ? API.csv : `${API.csv}?fuente=${estado.fuente}`; }
async function cargarExportar(signal) {
  prepararCarga('exportar');
  $('btn-descargar').setAttribute('href', enlaceCsv());
  const [rS, rH] = await Promise.allSettled([
    fetchData(API.salud, { signal, cache: 'no-store' }),
    fetchData(`${API.historial}?fuente=${estado.fuente}`, { signal, cache: 'no-store' })
  ]);
  if (signal.aborted) return;
  if (rS.status === 'rejected' && rH.status === 'rejected') throw rS.reason;   // fallo total: reintento
  if (rS.status === 'fulfilled') {
    const conteo = objeto(objeto(rS.value).lecturas);
    const ar = numero(conteo.arduino) || 0, wo = numero(conteo.wokwi) || 0;
    if (ar + wo === 0) { mostrarEstado('exportar', 'vacio'); return; }
    setText('export-meta', `${NOMBRE_FUENTE[estado.fuente]} · base local: ${ar} lecturas de Arduino y ${wo} de ${NOMBRE_WOKWI}`);  // NUEVO: nombre
  } else {
    setText('export-meta', 'No se pudo contar las lecturas, pero la descarga sigue disponible.');
  }
  mostrarEstado('exportar', null);
  const tb = $('preview-body'); tb.textContent = '';
  if (rH.status === 'fulfilled') {
    banner('preview-error', null);
    const filas = lista(objeto(rH.value).lecturas).slice(0, 10).map(objeto);
    const vacio = $('preview-vacio'); vacio.textContent = '';
    vacio.hidden = filas.length > 0; $('preview-tabla').hidden = filas.length === 0;
    if (!filas.length) vacio.append(el('strong', { text: `Sin lecturas de ${NOMBRE_FUENTE[estado.fuente]}` }), el('span', { text: 'Elige otra fuente en los filtros.' }));
    for (const r of filas) {
      const cod = numero(r.estado_codigo), badge = el('span');
      insignia(badge, cod !== null ? INSIGNIA_ESTADO[ESTADOS[cod]] : SIN_DATOS);
      tb.append(el('tr', {}, el('td', { text: NOMBRE_CORTO[r.fuente_id] || '—' }), el('td', { class: 'mono', text: fmCuando(r.fecha_utc) }),
        el('td', { class: 'num', text: fmNum(r.glucosa, 0) }), el('td', { class: 'num', text: fmNum(r.bacterias, 0) }),
        el('td', {}, badge), el('td', { class: 'num mono', text: r.entry_id ?? '—' })));
    }
  } else {
    banner('preview-error', 'No se pudo cargar la vista previa.', () => cargarTab());
  }
  terminarCarga('exportar');
}

/* ---------------------------------------------------------------- 15. Filtros, menú y eventos */
function cambiarFuente(valor) {
  estado.fuente = ['todas', 'arduino', 'wokwi'].includes(valor) ? valor : 'todas';
  estado.silenciarCambio = true; estado.statsClave = null; estado.reintentos = 0;
  mostrarEstado(estado.tab, null);
  cargarTab();
}
async function actualizarManual() {
  const b = $('btn-actualizar');
  if (b.getAttribute('aria-busy') === 'true') return;
  b.setAttribute('aria-busy', 'true');
  estado.statsClave = null; estado.reintentos = 0;
  mostrarEstado(estado.tab, null);
  const ok = await cargarTab();
  b.setAttribute('aria-busy', 'false');
  if (ok) showToast(`Datos actualizados\n${TABS[estado.tab].titulo} · ${new Date().toLocaleTimeString('es-PA')}`, 'success');
}
function abrirMenu() {
  $('sidebar').classList.add('is-open'); $('overlay').classList.add('is-visible');
  $('menu-btn').setAttribute('aria-expanded', 'true');
  $('main-col').inert = true;                       // el resto de la página no recibe foco mientras el menú está abierto
  const activo = document.querySelector('.nav-link[aria-current="page"]') || document.querySelector('.nav-link');
  if (activo) activo.focus();
}
function cerrarMenu(devolverFoco = false) {
  if (!$('sidebar').classList.contains('is-open')) return;
  $('sidebar').classList.remove('is-open'); $('overlay').classList.remove('is-visible');
  $('menu-btn').setAttribute('aria-expanded', 'false');
  $('main-col').inert = false;
  if (devolverFoco) $('menu-btn').focus();
}

function enlazarEventos() {
  window.addEventListener('hashchange', () => switchTab(location.hash.slice(1)));
  document.querySelectorAll('[data-theme-option]').forEach(b => b.addEventListener('click', () => cambiarTemaConFundido(b.dataset.themeOption)));  // NUEVO: con fundido
  $('filtro-fuente').addEventListener('change', e => cambiarFuente(e.target.value));
  $('filtro-muestras').addEventListener('change', e => { estado.muestras = numero(e.target.value) || 200; estado.statsClave = null; estado.reintentos = 0; cargarTab(); });
  $('btn-actualizar').addEventListener('click', actualizarManual);
  document.querySelectorAll('[data-severidad]').forEach(b => b.addEventListener('click', () => elegirSeveridad(b.dataset.severidad)));
  document.querySelectorAll('[data-variable]').forEach(b => b.addEventListener('click', () => {
    estado.variable = b.dataset.variable;
    document.querySelectorAll('[data-variable]').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
    pintarComparativa();                              // sin volver a pedir datos
  }));
  $('btn-descargar').addEventListener('click', () => showToast(`Descarga iniciada\nCSV de ${NOMBRE_FUENTE[estado.fuente].toLowerCase()} · hasta 1000 lecturas`, 'success'));
  $('menu-btn').addEventListener('click', () => ($('sidebar').classList.contains('is-open') ? cerrarMenu(true) : abrirMenu()));
  $('overlay').addEventListener('click', () => cerrarMenu(true));
  document.addEventListener('keydown', e => { if (e.key === 'Escape') cerrarMenu(true); });
  escritorio.addEventListener('change', () => cerrarMenu());
  document.addEventListener('visibilitychange', () => { if (!document.hidden && estado.tab === 'resumen') cargarTab(); });
  reducirMovimiento.addEventListener('change', recolorearGraficos);
  // Sombra de la cabecera fija solo cuando hay contenido debajo
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(([e]) => $('topbar').classList.toggle('is-scrolled', !e.isIntersecting)).observe($('sentinel'));
  }
}

/* ---------------------------------------------------------------- 16. Arranque */
function init() {
  setTheme(document.body.getAttribute('data-theme') || 'light');
  enlazarEventos();
  activarTilt();
  switchTab(location.hash.slice(1) || 'resumen');
  setInterval(tic, 1000);
}
init();
