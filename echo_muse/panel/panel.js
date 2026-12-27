'use strict';
// The panel: reads /api/status every few seconds and sends each change to /api/do. Every text from the server goes
// in with textContent, never as HTML.

const POLL_MS = 5000;
const KINDS = { timer: 'Temporizador', alarm: 'Alarma', reminder: 'Recordatorio', action: 'Programado' };
const DAY_LETTERS = 'LMXJVSD';
const RESULTS = {
  'pairing open for 2 minutes': 'Busca el Echo en el Bluetooth del móvil: 2 minutos.',
  'already pairing': 'Ya está esperando a un móvil.',
  approved: 'Anillo aprobado.',
  waiting: 'Pulsa ahora el botón del punto del Echo y vuelve a darle a «Aprobar».',
  refused: 'El Echo no lo aceptó.',
  cleared: 'Avisos dados por oídos.',
  restarting: 'Reiniciando en cuanto el altavoz esté libre.',
  'nothing changed': 'No había nada que cambiar.',
  'saved; restarting when idle': 'Guardado. Se aplica en cuanto el altavoz esté libre.',
  'signed in': 'Sesión de Amazon guardada.',
};

const $ = (id) => document.getElementById(id);
let current = null;
let timer = 0;

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === 'class') node.className = value;
    else if (key === 'vars') for (const [name, css] of Object.entries(value)) node.style.setProperty(name, css);
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) if (child != null) node.append(child);
  return node;
}

function toast(text) {
  const box = $('toast');
  box.textContent = text;
  box.classList.add('shown');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => box.classList.remove('shown'), 4500);
}

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: 'POST', body: JSON.stringify(body),
    headers: { 'Content-Type': 'application/json', 'X-Echo-Muse': '1' },
  };
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (response.status === 401 && path !== '/api/login') { showSignin(); throw new Error('Inicia sesión.'); }
  if (!response.ok) throw new Error(data.error || `Error ${response.status}`);
  return data;
}

async function act(action, extra = {}, button = null) {
  if (button) button.disabled = true;
  try {
    const { result } = await api('/api/do', { action, ...extra });
    toast(RESULTS[result] ?? (typeof result === 'number' ? 'Hecho.' : String(result)));
    await refresh();
    return result;
  } catch (error) {
    toast(error.message);
    return null;
  } finally {
    if (button) button.disabled = false;
  }
}

// --- signing in -------------------------------------------------------------------------------

function showSignin() {
  clearTimeout(timer);
  $('panel').hidden = true;
  $('signin').hidden = false;
  $('password').focus();
}

$('signin-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  $('signin-error').textContent = '';
  try {
    await api('/api/login', { password: $('password').value });
    $('password').value = '';
    $('signin').hidden = true;
    await refresh();
  } catch (error) {
    $('signin-error').textContent = error.message;
  }
});

$('signout').addEventListener('click', async () => {
  await api('/api/logout', {}).catch(() => {});
  showSignin();
});

// --- drawing ----------------------------------------------------------------------------------

const COUNT_WORDS = ['', 'Un aviso espera', 'Dos avisos esperan', 'Tres avisos esperan'];

function button(text, onclick, primary = false) {
  return el('button', { type: 'button', class: primary ? 'btn small primary' : 'btn small', onclick }, text);
}

// A problem the owner can act on: what is wrong, what to do, and the button that does it
function fix(title, help, action = null) {
  return el('div', { class: 'fix' }, el('p', {}, el('strong', {}, title), el('span', {}, help)), action);
}

function drawStatus(s) {
  const checks = [
    ['Echo', s.echo.connected, 'conectado', 'sin conexión'],
    ['Muse', s.muse.ok, 'conectado', 'falla'],
    ['Amazon', s.amazon, 'con sesión', 'sin sesión'],
    ['Anillo', s.ring !== false, s.ring === true ? 'aprobado' : 'sin comprobar', 'sin aprobar'],
  ];
  $('checks').replaceChildren(...checks.map(([name, good, yes, no]) =>
    el('li', { class: good ? '' : 'bad' }, `${name} ${good ? yes : no}`)));

  const fixes = [];
  if (!s.echo.connected) {
    fixes.push(fix('El Echo no responde',
      `No contesta en ${s.echo.host}${s.echo.down_minutes ? ` desde hace ${s.echo.down_minutes} min` : ''}. Si sigue así, desenchúfalo y vuelve a enchufarlo.`));
  }
  if (!s.muse.ok) {
    fixes.push(fix('Muse no conecta',
      `${s.muse.failures} intentos seguidos. Suele arreglarse solo; si no, revisa la vinculación del servidor en la app de Muse.`));
  }
  if (!s.amazon) {
    fixes.push(fix('Sin sesión de Amazon', 'Hace falta para la domótica de tu app de Alexa.',
      button('Iniciar sesión', openAmazon, true)));
  }
  if (s.ring === false) {
    fixes.push(fix('El anillo no está aprobado',
      'Para que se ponga en ámbar con avisos pendientes. Dale y pulsa el botón del punto del Echo.',
      button('Aprobar', (event) => act('ring', {}, event.currentTarget), true)));
  }
  $('fixes').replaceChildren(...fixes);

  const waiting = s.notices.length;
  const broken = fixes.length;
  $('headline').textContent = broken
    ? (broken === 1 ? 'Una cosa necesita tu atención' : `${broken} cosas necesitan tu atención`)
    : waiting
      ? `${COUNT_WORDS[waiting] || `${waiting} avisos esperan`} tu próxima llamada`
      : 'Todo en marcha';
  $('subline').textContent = waiting && !broken
    ? 'El anillo respira en ámbar hasta que llames al altavoz o los des por oídos.'
    : broken ? '' : 'Di «Hey Muse» y pregunta lo que quieras.';
  const state = waiting ? 'notice' : broken ? 'bad' : '';
  for (const ring of document.querySelectorAll('[data-ring]')) ring.dataset.state = state;
  $('nav-count').hidden = !waiting;
  $('nav-count').textContent = waiting;
}

function drawNotices(s) {
  $('avisos').hidden = s.notices.length === 0;
  $('notices').replaceChildren(...s.notices.map((text) => el('li', {}, el('span', { class: 'what' }, text))));
}

function drawAgenda(s) {
  const items = s.alarms.map((alarm) => {
    const repeat = alarm.days ? ` · se repite ${[...alarm.days].map((day) => DAY_LETTERS[Number(day)]).join('')}` : '';
    return el('li', {},
      el('span', { class: 'what' }, `${KINDS[alarm.kind] || alarm.kind}${alarm.label ? `: ${alarm.label}` : ''}`,
         el('span', { class: 'when num' }, `${alarm.due}${repeat}`)),
      el('button', { type: 'button', class: 'btn quiet', onclick: (event) => act('cancel', { id: alarm.id }, event.currentTarget) }, 'Quitar'));
  });
  $('alarms').replaceChildren(...(items.length ? items : [el('li', { class: 'empty' }, 'Nada pendiente.')]));
}

function drawWake(s, editing) {
  const { wake, switches, settings } = s;
  for (const key of ['SECOND_WAKE_MODEL', 'WAKE_VERIFIER']) {
    const box = $(key);
    if (!editing) box.checked = switches[key].on;
    box.disabled = !switches[key].available;
  }
  if (!editing) $('WAKE_SENSITIVITY').value = settings.WAKE_SENSITIVITY || 'default';
  $('clips').textContent = wake.second
    ? `Desde que está activo ha guardado ${wake.positive} veces que lo llamaste y ${wake.negative} falsas alarmas. Con unas 30 de cada, reentrénalo.`
    : 'Actívalo para que aprenda tu voz con el uso.';
  $('train').disabled = Boolean(s.busy) || !wake.second;
  $('train').textContent = s.busy === 'training' ? 'Entrenando… (un par de minutos)' : 'Reentrenar con lo grabado';
}

function drawSettings(s, editing) {
  if (editing) return;
  for (const key of ['QUIET_HOURS', 'FOLLOW_UP_SECONDS', 'CONVERSATION_SECONDS', 'PRESENCE_HOSTS']) {
    $(key).value = s.settings[key] ?? '';
  }
  $('SAVE_FALSE_WAKES').checked = s.settings.SAVE_FALSE_WAKES === '1';
}

function drawWarnings(s) {
  const items = s.warnings.map((warning) => el('li', {}, el('time', {}, warning.time), el('span', {}, warning.text)));
  $('warnings').replaceChildren(...(items.length ? items : [el('li', { class: 'empty' }, 'Nada desde el último arranque.')]));
}

function draw(s) {
  current = s;
  $('echo-name').textContent = s.name;
  $('version').textContent = s.version;
  const editing = (form) => form.contains(document.activeElement) || form.dataset.dirty === '1';
  drawStatus(s);
  drawNotices(s);
  drawAgenda(s);
  drawWake(s, editing($('wake-form')));
  drawSettings(s, editing($('settings-form')));
  drawWarnings(s);
  markSection();
}

// The section in view lights its link in the side bar: the last one whose top has reached the top of the screen,
// or the last of all at the bottom of the page, where the short final sections can never reach it
const navLinks = [...document.querySelectorAll('#nav a')];
const REACHED_PX = 140;
let pinned = false;
function setCurrent(currentLink) {
  for (const link of navLinks) link.toggleAttribute('aria-current', link === currentLink);
}
function markSection() {
  if (pinned) return;
  const shown = navLinks.filter((link) => { const target = document.querySelector(link.hash); return target && !target.hidden; });
  const atBottom = innerHeight + scrollY >= document.documentElement.scrollHeight - 4;
  let currentLink = shown[0];
  for (const link of shown) if (document.querySelector(link.hash).getBoundingClientRect().top <= REACHED_PX) currentLink = link;
  setCurrent(atBottom && scrollY > 0 ? shown.at(-1) : currentLink);
}
// A click names the section outright and keeps it until the user scrolls by hand: the page may not be able to
// bring a short last section up to the top
for (const link of navLinks) link.addEventListener('click', () => { setCurrent(link); pinned = true; });
for (const event of ['wheel', 'touchmove', 'keydown']) addEventListener(event, () => { pinned = false; }, { passive: true });
addEventListener('scroll', markSection, { passive: true });
addEventListener('resize', markSection);

async function refresh() {
  clearTimeout(timer);
  try {
    const status = await api('/api/status');
    $('signin').hidden = true;
    const first = $('panel').hidden;
    $('panel').hidden = false;
    draw(status);
    if (first && status.amazon) loadDevices();
  } catch (error) {
    if (!$('panel').hidden) toast(error.message);
    if (!$('signin').hidden) return;
  }
  if (!document.hidden) timer = setTimeout(refresh, POLL_MS);
}

document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });

// --- forms and buttons ------------------------------------------------------------------------

for (const form of [$('wake-form'), $('settings-form')]) {
  form.addEventListener('input', () => { form.dataset.dirty = '1'; });
}

$('wake-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const switches = {};
  for (const key of ['SECOND_WAKE_MODEL', 'WAKE_VERIFIER']) {
    if (current.switches[key].available) switches[key] = $(key).checked;
  }
  const done = await act('settings', { settings: { WAKE_SENSITIVITY: $('WAKE_SENSITIVITY').value }, switches },
                         form.querySelector('[type="submit"]'));
  if (done !== null) form.dataset.dirty = '';
});

$('settings-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const settings = {};
  for (const key of ['QUIET_HOURS', 'FOLLOW_UP_SECONDS', 'CONVERSATION_SECONDS', 'PRESENCE_HOSTS']) {
    settings[key] = $(key).value.trim();
  }
  settings.SAVE_FALSE_WAKES = $('SAVE_FALSE_WAKES').checked ? '1' : '0';
  const done = await act('settings', { settings }, form.querySelector('[type="submit"]'));
  if (done !== null) form.dataset.dirty = '';
});

document.addEventListener('click', (event) => {
  const target = event.target.closest('[data-action]');
  if (!target) return;
  if (target.dataset.action === 'restart' && !confirm('¿Reiniciar el puente? Tarda unos segundos.')) return;
  act(target.dataset.action, {}, target);
});

// --- Casa: one square per device, its controls in a sheet underneath -------------------------------

const ICONS = { LIGHT: 'i-light', THERMOSTAT: 'i-air', AIR_CONDITIONER: 'i-air', FAN: 'i-air', SMARTPLUG: 'i-plug', SWITCH: 'i-plug' };
// The colour names Home.color knows, drawn as they look
const COLOURS = [['rojo', '#ff5a4f'], ['naranja', '#ff9a3c'], ['amarillo', '#ffd84a'], ['verde', '#5fd38d'],
  ['cian', '#4fd1d9'], ['azul', '#4f8fd6'], ['morado', '#a06cf0'], ['rosa', '#ff7ab8']];
const WHITES = [['blanco cálido', '#ffd9a0'], ['blanco', '#fff4e0'], ['blanco frío', '#e6f0ff']];
const TEMPERATURES = [20, 21, 22, 23, 24, 25, 26];
const MODES = [['frío', 'Frío'], ['calor', 'Calor'], ['automático', 'Auto'], ['eco', 'Eco']];
let openCard = null;

function icon(id) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'icon');
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', `#${id}`);
  svg.append(use);
  return svg;
}

function control(request, label, props = {}) {
  return el('button', { type: 'button', ...props,
    onclick: (event) => act('home', { request }, event.currentTarget) }, label);
}

function sheetLine(label, ...controls) {
  return el('div', { class: 'sheet-line' }, el('span', {}, label), el('div', { class: 'sheet-controls' }, ...controls));
}

function drawSheet(card) {
  const sheet = $('device-sheet');
  const has = (ability) => card.abilities.includes(ability);
  const lines = [];
  if (has('power')) {
    lines.push(sheetLine('Encendido', el('div', { class: 'seg' },
      control({ action: 'off', name: card.name }, 'Apagar'), control({ action: 'on', name: card.name }, 'Encender'))));
  }
  if (has('brightness')) {
    lines.push(sheetLine('Brillo', el('div', { class: 'seg' },
      ...[10, 25, 50, 100].map((percent) => control({ action: 'brightness', name: card.name, value: percent }, `${percent} %`)))));
  }
  if (has('color') || has('white')) {
    const swatches = [...WHITES, ...(has('color') ? COLOURS : [])].map(([colour, css]) =>
      control({ action: 'color', name: card.name, value: colour }, '', { class: 'swatch', vars: { '--swatch': css },
        'aria-label': colour, title: colour }));
    lines.push(sheetLine('Color', el('div', { class: 'swatches' }, ...swatches)));
  }
  if (has('temperature')) {
    lines.push(sheetLine('Temperatura', ...TEMPERATURES.map((degrees) =>
      control({ action: 'temperature', name: card.name, value: degrees }, `${degrees}°`, { class: 'chip' }))));
  }
  if (has('mode')) {
    lines.push(sheetLine('Modo', el('div', { class: 'seg' },
      ...MODES.map(([mode, label]) => control({ action: 'mode', name: card.name, value: mode }, label)))));
  }
  if (!lines.length) {
    lines.push(el('p', { class: 'lead' }, `Este aparato se maneja por voz: «Hey Muse, …» con lo que admita ${card.name}.`));
  }
  sheet.replaceChildren(el('h3', {}, card.name), ...lines);
  sheet.hidden = false;
}

function drawDevices(cards, routines) {
  const squares = cards.map((card) => {
    const square = el('button', { type: 'button', class: 'sq', 'aria-expanded': String(openCard === card.name),
      'aria-controls': 'device-sheet' },
      icon(ICONS[card.category] || 'i-device'),
      el('span', {}, el('strong', {}, card.name),
         el('small', {}, `${card.kind.charAt(0).toUpperCase()}${card.kind.slice(1)}${card.count > 1 ? ` · ${card.count}` : ''}`)));
    square.addEventListener('click', () => {
      openCard = openCard === card.name ? null : card.name;
      for (const other of $('devices').querySelectorAll('.sq:not(.routine)')) other.setAttribute('aria-expanded', 'false');
      square.setAttribute('aria-expanded', String(openCard === card.name));
      if (openCard) drawSheet(card); else $('device-sheet').hidden = true;
    });
    return square;
  });
  const launches = routines.map((routine) => el('button', { type: 'button', class: 'sq routine',
    onclick: (event) => act('home', { request: { action: 'routine', name: routine } }, event.currentTarget) },
    icon('i-routine'), el('span', {}, el('strong', {}, routine), el('small', {}, 'Rutina'))));
  $('devices').replaceChildren(...(squares.length || launches.length ? squares
    : [el('p', { class: 'lead' }, 'No hay aparatos en tu app de Alexa.')]));
  $('routines').replaceChildren(...launches);
  const stillThere = cards.find((card) => card.name === openCard);
  if (stillThere) drawSheet(stillThere); else { openCard = null; $('device-sheet').hidden = true; }
}

async function loadDevices() {
  const trigger = $('load-devices');
  trigger.disabled = true;
  try {
    const { devices, routines } = await api('/api/devices');
    drawDevices(devices, routines);
  } catch (error) {
    $('devices').replaceChildren(el('p', { class: 'lead' }, error.message));
    $('routines').replaceChildren();
  } finally {
    trigger.disabled = false;
  }
}
$('load-devices').addEventListener('click', loadDevices);

// --- Amazon -----------------------------------------------------------------------------------

function openAmazon() {
  $('amazon-error').textContent = '';
  $('amazon').showModal();
  $('amazon-email').focus();
}

$('amazon-cancel').addEventListener('click', () => $('amazon').close());

$('amazon-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const send = event.currentTarget.querySelector('[type="submit"]');
  send.disabled = true;
  send.textContent = 'Entrando…';
  $('amazon-error').textContent = '';
  try {
    await api('/api/do', { action: 'amazon', email: $('amazon-email').value, password: $('amazon-password').value,
                           code: $('amazon-code').value });
    $('amazon-password').value = '';
    $('amazon-code').value = '';
    $('amazon').close();
    toast(RESULTS['signed in']);
    await refresh();
  } catch (error) {
    $('amazon-error').textContent = error.message;
  } finally {
    send.disabled = false;
    send.textContent = 'Entrar';
  }
});

refresh();
