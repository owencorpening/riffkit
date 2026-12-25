// Riffkit's page. Names of songs and messages are only ever put in as text.
'use strict';
const $ = id => document.getElementById(id);
const token = location.hash.slice(1);
let state = null;     // the last answer from Riffkit
let songs = [];       // chosen: { id (once it has arrived), name, problem }
let choosing = false; // "More songs" after a finished run
let logOpen = false;
let gone = false;
let sure = null;      // a Stop or Quit pressed once: { button, text, timer }
let fromMenu = false; // started from the applications menu, not a terminal

async function ask(path, body, isFile) {
  const options = { headers: { 'X-Riffkit-Token': token }, cache: 'no-store' };
  if (body !== undefined) {
    options.method = 'POST';
    options.body = isFile ? body : JSON.stringify(body);
  }
  const answer = await fetch(path, options);
  const value = await answer.json();
  if (!answer.ok) throw Object.assign(new Error(value.error), { told: true });
  return value;
}

function problem(text) {
  $('problem').textContent = text || '';
  $('problem').hidden = !text;
}

function el(tag, text, className) {
  const e = document.createElement(tag);
  if (text) e.textContent = text;
  if (className) e.className = className;
  return e;
}

// ---- Choosing songs ----

function drawSongs() {
  $('songs').replaceChildren(...songs.map(song => {
    const li = el('li', '', song.problem ? 'failed' : '');
    const remove = el('button', 'Remove', 'small');
    remove.type = 'button';
    remove.setAttribute('aria-label', 'Remove ' + song.name);
    remove.addEventListener('click', () => {
      const at = songs.indexOf(song);
      songs.splice(at, 1);
      if (song.id) ask('/api/forget', { id: song.id }).catch(() => {});
      drawSongs();
      const next = $('songs').querySelectorAll('button')[Math.min(at, songs.length - 1)];
      (next || $('files')).focus();
    });
    li.append(el('span', song.name, 'name'));
    if (!song.id && !song.problem) li.append(el('span', 'Adding\u2026', 'state'));
    li.append(remove);
    if (song.problem) li.append(el('span', song.problem, 'more'));
    return li;
  }));
  $('start').disabled = !songs.some(s => s.id) || songs.some(s => !s.id && !s.problem);
}

async function add(files) {
  const fresh = Array.from(files, file => ({ file, name: file.name }));
  songs.push(...fresh);
  drawSongs();
  for (const song of fresh) { // one after the other: they can be large
    if (!songs.includes(song)) continue;
    try {
      const dot = song.name.lastIndexOf('.');
      if (dot < 0 || !state.kinds.includes(song.name.slice(dot).toLowerCase())) {
        throw Object.assign(new Error('This isn\u2019t a kind of song file Riffkit takes here (' + state.kinds.map(k => k.slice(1)).join(', ') + ').'), { told: true });
      }
      const kept = await ask('/api/upload?name=' + encodeURIComponent(song.name), song.file, true);
      song.id = kept.id;
      if (!songs.includes(song)) ask('/api/forget', { id: song.id }).catch(() => {});
    } catch (e) {
      song.problem = e.told ? e.message : 'This couldn\u2019t be read. If it\u2019s a folder, open it and drop the songs in it.';
    }
    song.file = null;
    drawSongs();
  }
}

const canDrop = () => !$('choose').hidden;
document.addEventListener('dragover', e => {
  e.preventDefault(); // a missed drop must not open the song in place of this page
  e.dataTransfer.dropEffect = canDrop() ? 'copy' : 'none';
  $('drop').classList.toggle('over', canDrop());
});
document.addEventListener('dragleave', e => { if (!e.relatedTarget) $('drop').classList.remove('over'); });
document.addEventListener('drop', e => {
  e.preventDefault();
  $('drop').classList.remove('over');
  if (canDrop()) add(e.dataTransfer.files);
});
$('files').addEventListener('change', () => { add($('files').files); $('files').value = ''; });

function fillOptions() {
  $('output').value = state.output;
  const choices = [['none', 'None: play every part'], ...state.parts.map(p => [p, p[0].toUpperCase() + p.slice(1)])];
  if (!choices.some(c => c[0] === state.part)) choices.push([state.part, 'As in my settings: ' + state.part.replaceAll(',', ', ')]);
  $('part').replaceChildren(...choices.map(([value, text]) => new Option(text, value, false, value === state.part)));
  if (state.partError) problem('Your settings file has a mistake, so your part isn\u2019t chosen: ' + state.partError);
}

$('choose').addEventListener('submit', async e => {
  e.preventDefault();
  if ($('start').disabled) return;
  $('start').disabled = true;
  problem('');
  try {
    await ask('/api/start', { songs: songs.filter(s => s.id).map(s => s.id), output: $('output').value, part: $('part').value, lyrics: $('lyrics').checked });
    songs = [];
    choosing = false;
    await look();
    $('run').focus();
  } catch (error) {
    failed(error);
  }
  drawSongs();
});

// ---- A run ----

const STEPS = {
  'Starting': 'Getting ready',
  'Separating stems': 'Separating the instruments (this takes the longest)',
  'Writing the project': 'Writing the REAPER project',
  'Finding and timing the lyrics': 'Finding and timing the lyrics'
};

function time(seconds) {
  return seconds < 60 ? seconds + ' s' : Math.floor(seconds / 60) + ' min ' + (seconds % 60) + ' s';
}

function setText(e, text) { if (e.textContent !== text) e.textContent = text; }

function drawRun(run) {
  const done = run.songs.filter(s => s.state === 'done').length, all = run.songs.length;
  const at = run.songs.findIndex(s => s.state === 'working') + 1;
  setText($('run-title'), run.running
    ? run.stopping ? 'Stopping\u2026' : all > 1 && at ? 'Working on song ' + at + ' of ' + all : 'Working'
    : run.stopping ? 'Stopped. ' + done + ' of ' + all + ' finished' : done + ' of ' + all + (all === 1 ? ' song' : ' songs') + ' worked');
  setText($('run-hint'), run.running
    ? 'You can close this page and go on with other things. ' + (fromMenu
      ? 'Riffkit carries on. To get the page back, choose Riffkit in the applications menu again.'
      : 'Riffkit carries on as long as the window you started it from stays open.')
    : (run.error && !run.stopping ? run.error + ' ' : '') + 'Projects are in ' + run.output +
      (run.songs.some(s => s.state === 'failed') ? '. The log says more about what failed.' : ''));
  const list = $('results');
  while (list.children.length > all) list.lastChild.remove();
  run.songs.forEach((song, i) => {
    let li = list.children[i];
    const key = song.state + '|' + song.name + '|' + (song.project || song.why || '') + '|' + state.reaper;
    if (!li || li.dataset.key !== key) { // redrawn only when it changes, so the keyboard stays put
      const fresh = el('li', '', song.state);
      fresh.dataset.key = key;
      fresh.append(el('span', song.name, 'name'), el('span', '', 'state'));
      if (song.state === 'done' && state.reaper) {
        const open = el('button', 'Open in REAPER', 'small');
        open.type = 'button';
        open.setAttribute('aria-label', 'Open ' + song.name + ' in REAPER');
        open.addEventListener('click', () => ask('/api/open', { song: i }).then(() => problem(''), failed));
        fresh.append(open);
      }
      if (song.project || (song.why && song.state === 'failed')) fresh.append(el('span', song.project || song.why, 'more'));
      if (li) li.replaceWith(fresh); else list.append(fresh);
      li = fresh;
    }
    const spent = song.seconds === undefined ? '' : ' \u00b7 ' + time(song.seconds);
    setText(li.querySelector('.state'), {
      waiting: 'Waiting', done: 'Done' + spent, failed: 'Failed', stopped: 'Not finished',
      working: (STEPS[run.step] || run.step) + spent
    }[song.state]);
  });
  $('stop').hidden = !run.running;
  $('stop').disabled = run.stopping;
  $('again').hidden = run.running;
}

function notSure() {
  if (!sure) return;
  clearTimeout(sure.timer);
  sure.button.textContent = sure.text;
  sure = null;
}

// True on the second press; the first one asks.
function isSure(button, question) {
  const second = !!sure && sure.button === button;
  notSure();
  if (second) return true;
  sure = { button, text: button.textContent, timer: setTimeout(notSure, 6000) };
  button.textContent = question;
  return false;
}

$('stop').addEventListener('click', async () => {
  if (!isSure($('stop'), 'Really stop? Finished songs are kept')) return;
  $('stop').disabled = true;
  setText($('run-title'), 'Stopping\u2026');
  try { await ask('/api/stop', {}); } catch (e) { failed(e); }
  await look();
  $('run').focus();
});

$('again').addEventListener('click', () => { choosing = true; problem(''); draw(); $('files').focus(); });

async function drawLog() {
  const box = $('log'), end = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  const { text } = await ask('/api/log');
  setText(box, text.trim() || 'Nothing in the log yet.');
  if (end) box.scrollTop = box.scrollHeight;
}

$('show-log').addEventListener('click', () => {
  logOpen = !logOpen;
  $('log').hidden = !logOpen;
  $('show-log').textContent = logOpen ? 'Hide the log' : 'Show the log';
  $('show-log').setAttribute('aria-expanded', logOpen);
  if (logOpen) drawLog().catch(failed);
});

// ---- The page as a whole ----

function draw() {
  const run = state.run, showRun = !!run && (run.running || !choosing);
  $('notice').hidden = !state.notice || showRun;
  if (state.notice) $('notice-text').textContent = state.notice.text.replace(/\n/g, ' ');
  $('choose').hidden = showRun || !!state.notice;
  $('run').hidden = !showRun;
  fromMenu = state.fromMenu;
  if (showRun) drawRun(run);
}

function failed(error) {
  if (error.told) problem(error.message);
  else lost();
}

function lost() {
  gone = true;
  problem('Riffkit isn\u2019t running any more. To start it again, ' + (fromMenu ? 'choose Riffkit in the applications menu' : 'type riffkit app in a terminal') + '. You can close this page.');
  $('choose').hidden = $('run').hidden = $('notice').hidden = $('quit').hidden = true;
}

async function look() {
  state = await ask('/api/state');
  draw();
  if (logOpen && state.run) await drawLog();
}

$('accept').addEventListener('click', async () => {
  try {
    await ask('/api/accept', { version: state.notice.version });
    problem('');
    await look();
    $('files').focus();
  } catch (e) { failed(e); }
});

$('quit').addEventListener('click', async () => {
  const running = !!state.run && state.run.running;
  if (running && !isSure($('quit'), 'Really quit? This stops the song being made')) return;
  $('quit').disabled = true;
  try {
    await ask('/api/quit', { stop: running });
    gone = true;
    lost();
    problem('Riffkit has stopped. You can close this page.');
  } catch (e) { failed(e); }
  $('quit').disabled = false;
});

(async () => {
  let misses = 0;
  try {
    await look();
    fillOptions();
    drawSongs();
  } catch (e) {
    return e.told ? problem(e.message) : lost();
  }
  while (!gone) {
    await new Promise(r => setTimeout(r, 1000));
    if (gone) break;
    try { await look(); misses = 0; } catch (e) {
      if (++misses >= 3 && !gone) lost();
    }
  }
})();
