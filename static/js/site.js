'use strict';
const $ = selector => document.querySelector(selector);
const money = paise => '₹' + (paise / 100).toLocaleString('en-IN', {
  minimumFractionDigits: paise % 100 ? 2 : 0, maximumFractionDigits: 2
});
const motionAllowed = window.matchMedia('(prefers-reduced-motion: no-preference)');
const game = $('#game');
const notice = $('#notice');
function message(text, error=false) {
  notice.className = error ? 'feedback error' : 'feedback';
  notice.textContent = text;
  if (error) notice.scrollIntoView({block: 'nearest'});
}
function refreshLink() {
  const link = document.createElement('a');
  link.href = location.href;
  link.textContent = 'Refresh match';
  notice.append(' ',link);
}
// Use server time in India even if a player opens the calendar in another time zone.
function setupMatchCalendar() {
  const start = $('#publish-form #id_starts_at');
  const end = $('#publish-form #id_ends_at');
  const search = $('#filters #id_date');
  if (!start && !search) return;
  const minute = 60000;
  const form = (start || search).form;
  const offset = Date.parse(form.dataset.ist.replace(' ','T')+'Z') - Date.now();
  // Keep local wall times separate from the device's timezone, including at midnight.
  const stamp = ms => new Date(ms).toISOString().slice(0,16);
  const display = new Intl.DateTimeFormat('en-IN', {
    timeZone:'UTC',day:'numeric',month:'short',hour:'numeric',minute:'2-digit',hour12:true
  });
  const update = () => {
    const local = stamp(Date.now()+offset);
    if (search) {
      search.min = local.slice(0,10);
      return;
    }
    const first = Date.parse(local+'Z') + (Number(start.dataset.lead)+1)*minute;
    start.min = stamp(first);
    const selected = start.valueAsNumber;
    const valid = Number.isFinite(selected) && selected >= first;
    const from = (valid ? selected : first) + Number(end.dataset.shortest)*minute;
    end.min = stamp(from);
    const to = selected + Number(end.dataset.longest)*minute;
    if (valid) end.max = stamp(to);
    else end.removeAttribute('max');
    const startHint = $('#start-hint');
    const endHint = $('#end-hint');
    startHint.textContent = 'Earliest start: ' + display.format(first) + ' IST';
    endHint.textContent = valid
      ? 'End between ' + display.format(from) + ' and ' + display.format(to) + ' IST.'
      : 'Choose 30 minutes to 4 hours after the start.';
    startHint.classList.toggle('error', Boolean(start.value) && !valid);
    endHint.classList.toggle('error', Boolean(end.value) && !end.validity.valid);
  };
  form.addEventListener('input', update);
  form.addEventListener('focusin', update);
  window.addEventListener('pageshow', update);
  document.addEventListener('visibilitychange', update);
  update();
  let minuteSeen = Math.floor((Date.now()+offset)/minute);
  setInterval(() => {
    const current = Math.floor((Date.now()+offset)/minute);
    if (current !== minuteSeen) {
      minuteSeen = current;
      update();
    }
  }, 1000);
}
setupMatchCalendar();

if ($('#publish-form')) {
  const calculate = () => {
    const size = $('#id_host_size').valueAsNumber;
    const capacity = $('#id_capacity').valueAsNumber;
    const paise = Math.round($('#id_total_inr').valueAsNumber * 100);
    $('#preview-spots').textContent = size > 0 && capacity > size ?
      (capacity-size) + (capacity-size === 1 ? ' spot' : ' spots') + ' to fill' : 'Check group sizes';
    $('#preview-cost').textContent = paise >= 100 && capacity > size && size > 0 ?
      money(Math.round(paise/capacity)) + ' per player when full. Maximum ' +
      money(Math.ceil(paise/size)) + ' per player.' : 'Enter a valid total and group size to see the share.';
  };
  $('#publish-form').addEventListener('input',calculate);
  calculate();
}
if ($('#join-form')) {
  const form = $('#join-form');
  const quote = () => {
    const size = Number($('#party-size').value);
    if (!size) { $('#quote').textContent = 'Choose a group size to see the new total.'; return; }
    const total = Number(form.dataset.total);
    const count = Number(form.dataset.count);
    const n = count + size;
    const group = Math.floor(total/n) * size + Math.max(0,total%n - count);
    $('#quote').textContent = 'Your group would owe ' + money(group) + ' if nobody else joins or leaves.';
  };
  $('#party-size').addEventListener('change',quote);
  quote();
}
if ($('#copy')) $('#copy').onclick = async () => {
  try {
    await navigator.clipboard.writeText(location.href);
    message('Match link copied.');
  } catch { message('Share this link — ' + location.href); }
};
const texts = {lineup:'Your group’s lineup is updated.', bookings:'Your group is confirmed.', interests:'Request sent. Check My games for updates.',
  withdraw:'Request withdrawn.', invites:'Invitations sent.', leave:'Your group left the match.',
  report:'Report saved for staff review.', emergency:'Game cancelled. Check settlement for refunds.', cancel:'Match cancelled.', lock:'Roster locked.', receipts:'Receipt recorded.', complete:'Match finished.'};
// Only the explicit second action may submit a protected command.
function inlineCheck(form, trigger) {
  const panel = document.createElement('div');
  panel.className = 'action-check';
  panel.setAttribute('role','group');
  panel.setAttribute('aria-label',trigger.textContent);
  const note = document.createElement('p');
  note.textContent = form.dataset.confirm;
  note.id = 'check-' + form.dataset.command + '-' + (form.elements.booking_id?.value || 'match');
  const choices = document.createElement('div');
  const stay = document.createElement('button');
  stay.type = 'button';
  stay.className = 'soft';
  stay.textContent = form.dataset.keep;
  stay.setAttribute('aria-describedby', note.id);
  const proceed = document.createElement('button');
  proceed.type = 'submit';
  proceed.className = 'proceed ' + (trigger.classList.contains('danger') ? 'danger' : 'dark');
  proceed.textContent = trigger.textContent;
  proceed.setAttribute('aria-describedby', note.id);
  choices.append(stay,proceed);
  panel.append(note,choices);
  panel.hidden = true;
  form.append(panel);
  function close() {
    panel.hidden = true;
    trigger.hidden = false;
    trigger.focus();
  }
  stay.addEventListener('click',close);
  form.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !panel.hidden && !busy) {
      event.preventDefault();
      close();
    }
  });
  return {
    approve(submitter) {
      if (!panel.hidden && submitter === proceed) return true;
      trigger.hidden = true;
      panel.hidden = false;
      stay.focus({preventScroll:true});
      panel.scrollIntoView({block:'nearest'});
      return false;
    },
    close
  };
}

// Slow down background reads independently. Never automatically replay a booking or payment.
function liveReader(interval) {
  let failures = 0;
  let next = 0;
  let pending = false;
  return async url => {
    if (pending || Date.now() < next) return null;
    pending = true;
    let wait = 0;
    try {
      const response = await fetch(url,{cache:'no-store'});
      if (response.status === 429 || response.status >= 500) {
        wait = Number(response.headers.get('Retry-After')) * 1000 || 0;
        throw Error();
      }
      failures = 0;
      return response;
    } catch (err) {
      failures = Math.min(failures + 1, 5);
      const delay = Math.max(wait, Math.min(60000, interval * 2 ** failures));
      next = Date.now() + delay + Math.random() * interval;
      throw err;
    } finally {
      pending = false;
    }
  };
}

function subscribe(refresh) {
  const url = document.body.dataset.live;
  if (!url || !window.WebSocket) return;
  let timer;
  const socket = new WebSocket(url);
  socket.onmessage = () => {
    clearTimeout(timer);
    timer = setTimeout(refresh, 250);
  };
  window.addEventListener('pagehide', () => socket.close(), {once:true});
}
let busy = false;
let edited = false;
if (game) {
  const api = '/api/matches/' + game.dataset.match + '/';
  const storageKey = 'playmerge:' + document.body.dataset.user + api;
  const flash = sessionStorage.getItem(storageKey);
  if (flash) {
    message(flash);
    if (flash === texts.bookings) celebrateBooking(notice);
    sessionStorage.removeItem(storageKey);
  }
  game.addEventListener('input', () => { edited = true; });
  for (const form of game.querySelectorAll('form[data-command]')) {
    const trigger = form.querySelector('button');
    const check = form.dataset.confirm ? inlineCheck(form,trigger) : null;
    form.addEventListener('submit',async event => {
      event.preventDefault();
      if (busy || (check && !check.approve(event.submitter))) return;
      busy = true;
      const buttons = form.querySelectorAll('button');
      for (const button of buttons) button.disabled = true;
      const action = form.dataset.command;
      const payload = {};
      for (const [name,value] of new FormData(form)) {
        payload[name] = name === 'reason' ? value.trim() :
          name === 'interest_ids' ? value.split(',').map(Number) : Number(value);
      }
      const key = storageKey + action + JSON.stringify(payload);
      try {
        payload.request_id = sessionStorage.getItem(key) || crypto.randomUUID();
        sessionStorage.setItem(key,payload.request_id);
        const response = await fetch(api + action + '/', {
          method:'POST', headers:{'Content-Type':'application/json',
            'X-CSRFToken':$('[name=csrfmiddlewaretoken]').value},
          body:JSON.stringify(payload)
        });
        const result = await response.json();
        if (response.status < 500 && response.status !== 429) sessionStorage.removeItem(key);
        if (response.ok) {
          sessionStorage.setItem(storageKey,texts[action]);
          location.reload();
          return;
        }
        message(result.message || 'Unable to save changes.',true);
        refreshLink();
      } catch {
        message('Could not verify the result. Check My games or retry the same request.',true);
        refreshLink();
      }
      busy = false;
      for (const button of buttons) button.disabled = false;
      if (check) check.close();
    });
  }
  const readMatch = liveReader(10000);
  async function checkUpdates() {
    if (busy || document.hidden) return;
    try {
      const response = await readMatch(api);
      if (!response) return;
      if (!response.ok) throw Error();
      const data = await response.json();
      if (busy) return;
      const changed = data.version !== Number(game.dataset.version) ||
        (game.dataset.before === '1' && !data.before);
      if (changed) {
        if (!edited) return location.reload();
        message('Match updated. ' + data.vacancies + ' spots available. Review the latest details.');
        refreshLink();
      }
    } catch {
      if (!busy) message('Live updates paused. Checking again shortly.');
    }
  }
  subscribe(checkUpdates);
  setInterval(checkUpdates,10000);
  document.addEventListener('visibilitychange',checkUpdates);
  window.addEventListener('pageshow',event => { if (event.persisted) checkUpdates(); });
}

const thread = $('#thread');
if (thread) {
  const bottom = () => { thread.scrollTop = thread.scrollHeight; };
  bottom();
  const status = $('#chat-status');
  const readChat = liveReader(5000);
  let fetching = false;
  async function refreshChat() {
    if (document.hidden || fetching) return;
    fetching = true;
    try {
      const response = await readChat(location.href);
      if (!response) return;
      if (response.status===404 && location.pathname.includes('/settlement/')) {
        location.replace($('.back').href);
        return;
      }
      if (response.redirected || [403,404].includes(response.status)) {
        location.replace(location.href);
        return;
      }
      if (!response.ok) throw Error();
      const page = new DOMParser().parseFromString(await response.text(),'text/html');
      const next = page.querySelector('#thread');
      if (!next || page.body.dataset.user !== document.body.dataset.user) {
        location.replace(location.href);
        return;
      }
      if (thread.lastElementChild?.dataset.id !== next.lastElementChild?.dataset.id) {
        const nearEnd = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 80;
        thread.replaceChildren(...Array.from(next.childNodes));
        if (nearEnd) bottom();
      }
      status.textContent = '';
    } catch { status.textContent = 'Waiting for a connection. Retrying shortly.'; }
    finally { fetching = false; }
  }
  subscribe(refreshChat);
  setInterval(refreshChat,5000);
  document.addEventListener('visibilitychange',refreshChat);
}
window.addEventListener('pageshow',event => {
  if (event.persisted && (thread || $('#meetup') || $('#meetup-form'))) location.reload();
});

// Keep the password masked until a player deliberately reveals it.
for (const toggle of document.querySelectorAll('.reveal')) {
  const control = document.getElementById(toggle.getAttribute('aria-controls'));
  toggle.hidden = false;
  toggle.addEventListener('click', () => {
    const reveal = control.type === 'password';
    control.type = reveal ? 'text' : 'password';
    toggle.setAttribute('aria-pressed', String(reveal));
  });
}
const viewSelect = $('.view-select');
if (viewSelect) {
  const choices = viewSelect.querySelectorAll('button');
  const applyLayout = mode => {
    $('#results').classList.toggle('list-layout',mode === 'list');
    for (const choice of choices) choice.setAttribute('aria-pressed',String(choice.dataset.layout === mode));
  };
  try { applyLayout(localStorage.getItem('pm-layout') || 'grid'); } catch { applyLayout('grid'); }
  for (const choice of choices) {
    choice.addEventListener('click', () => {
      if (choice.getAttribute('aria-pressed') === 'true') return;
      applyLayout(choice.dataset.layout);
      if (motionAllowed.matches && Element.prototype.animate) {
        const cards = document.querySelectorAll('#results .card');
        cards.forEach((card,i) => {
          card.animate([{opacity:.4,translate:'0 12px'}, {opacity:1,translate:'0 0'}],
            {duration:330,delay:Math.min(i,6)*36,fill:'backwards',easing:'ease-out'});
        });
      }
      try { localStorage.setItem('pm-layout', choice.dataset.layout); } catch { /* In-memory selection still works. */ }
    });
  }
  viewSelect.hidden = false;
}
const accountMenu = $('.profile');
if (accountMenu) {
  document.addEventListener('click',event => {
    if (!accountMenu.contains(event.target)) accountMenu.open = false;
  });
  accountMenu.addEventListener('keydown',event => {
    if (event.key === 'Escape') {
      accountMenu.open = false;
      accountMenu.querySelector('summary').focus();
    }
  });
}

const upiCopy = document.querySelector('#copy-upi');
if (upiCopy) upiCopy.addEventListener('click', async () => {
  const note = document.querySelector('#upi-status');
  try {
    await navigator.clipboard.writeText(document.querySelector('#payee').textContent);
    note.textContent = 'UPI ID copied.';
  } catch { note.textContent = 'Select and copy the UPI ID above.'; }
});

/* All motion is decorative. The underlying controls stay live while it plays. */
const replay = $('.hero .replay');
if (replay) {
  const arena = replay.closest('.arena');
  // Map the available width into the right-aligned SVG's 380-unit vertical scale.
  const scene = arena.querySelector('.stadium');
  const sizeDelivery = () => {
    if (!scene.clientHeight) return;
    const span = 380 * scene.clientWidth / scene.clientHeight;
    const release = Math.round(660 - .89 * span);
    const bounce = Math.round(release + (415 - release) * .56);
    const path = scene.querySelector('.flight-line');
    scene.style.setProperty('--release', release + 'px');
    scene.style.setProperty('--bounce', bounce + 'px');
    path.setAttribute('d', 'M'+release+' 57 Q'+(release+bounce)/2+' 118 '+bounce+
      ' 258 Q'+(bounce+415)/2+' 126 415 145');
    scene.querySelector('.pitch-mark').setAttribute('transform','translate('+bounce+' 301)');
  };
  sizeDelivery();
  if ('ResizeObserver' in window) new ResizeObserver(sizeDelivery).observe(scene);
  else window.addEventListener('resize',sizeDelivery);
  const syncReplay = () => { replay.hidden = !motionAllowed.matches; };
  syncReplay();
  motionAllowed.addEventListener('change',syncReplay);
  replay.addEventListener('click', () => {
    arena.classList.add('reset-delivery');
    void arena.offsetWidth; // Commit the reset before replaying the SVG timeline.
    arena.classList.remove('reset-delivery');
  });
}

for (const strip of document.querySelectorAll('.strip')) {
  strip.querySelectorAll('.on').forEach((seat,i) => seat.style.setProperty('--seat',i));
}
const results = $('#results');
if (results) {
  results.addEventListener('pointermove',event => {
    if (!motionAllowed.matches || event.pointerType !== 'mouse') return;
    const card = event.target.closest('.card');
    if (!card) return;
    const rect = card.getBoundingClientRect();
    card.style.setProperty('--light-x',(event.clientX - rect.left)+'px');
    card.style.setProperty('--light-y',(event.clientY - rect.top)+'px');
  });
}

function celebrateBooking(box) {
  if (!motionAllowed.matches || !Element.prototype.animate) return;
  const spray = document.createElement('span');
  spray.className = 'celebration';
  spray.setAttribute('aria-hidden','true');
  box.append(spray);
  const colors = ['#ffbd24','#244bf2','#11b78f','#ff684c','#60c7ff'];
  const radius = Math.min(205,box.clientWidth * .39);
  for (let i = 0; i < 28; i++) {
    const chip = document.createElement('i');
    chip.style.background = colors[i % colors.length];
    chip.style.left = i % 2 ? '78%' : '22%';
    spray.append(chip);
    const angle = i * 2.4;
    const dx = radius * Math.cos(angle) * .46;
    const height = 40 + 50 * Math.abs(Math.sin(angle));
    chip.animate([
      {transform:'translate(0,0) scale(0)',opacity:0},
      {transform:'translate('+dx+'px,-'+height+'px) rotate(190deg)',opacity:1,offset:.36},
      {transform:'translate('+dx*1.1+'px,42px) rotate(420deg)',opacity:0}
    ],{duration:910,delay:60+6*i,fill:'both',easing:'ease-out'});
  }
  window.setTimeout(() => spray.remove(),1250);
}

const resendCode = document.querySelector('button[data-wait]');
if (resendCode) {
  const deadline = Date.now() + Number(resendCode.dataset.wait) * 1000;
  function countdown() {
    const remaining = Math.max(0,Math.ceil((deadline - Date.now())/1000));
    resendCode.disabled = remaining > 0;
    resendCode.textContent = remaining ? 'Resend code in ' + remaining + 's' : 'Resend code';
    if (remaining) window.setTimeout(countdown,500);
  }
  countdown();
}

// Optional totals are limited to the booking size. No profile data is used.
for (const block of document.querySelectorAll('.count-fields')) {
  const form = block.closest('form');
  const total = form.querySelector('#party-size, #id_host_size');
  const type = form.querySelector('#id_audience');
  const women = block.querySelector('[name=women]');
  const men = block.querySelector('[name=men]');
  const note = block.querySelector('.remaining-count');
  function refreshCounts() {
    const audience = type ? type.value : block.dataset.audience;
    const size = Number(total ? total.value : block.dataset.size);
    for (const field of [women,men]) {
      const excluded = (field === men && audience === 'WOMEN') || (field === women && audience === 'MEN');
      if (excluded) field.value = '';
      field.readOnly = excluded;
      field.max = Math.max(0,size);
      field.placeholder = '0';
      field.setCustomValidity('');
    }
    const left = size - Number(women.value) - Number(men.value);
    note.textContent = left < 0 ? 'Counts exceed your group size by ' + (-left) + '.' : left + ' of ' + size + ' not shared';
    note.classList.toggle('over-count',left < 0);
    if (left < 0) (women.readOnly ? men : women).setCustomValidity(note.textContent);
  }
  form.addEventListener('input',refreshCounts);
  block.addEventListener('invalid',() => { const details = block.closest('details'); if (details) details.open = true; },true);
  refreshCounts();
}

if ($('#wanted') && $('#waitlist-choice')) {
  const wanted = $('#wanted'), label = $('#waitlist-choice'), box = label.querySelector('input');
  const toggleWaitlist = () => {
    box.disabled = Number(wanted.value) <= Number(wanted.dataset.free);
    label.hidden = box.disabled;
    label.style.display = box.disabled ? 'none' : '';
    if (box.disabled) box.checked = false;
    $('#suggest').textContent = box.checked ? 'Join automatic waitlist' : 'Request invite';
  };
  wanted.addEventListener('change', toggleWaitlist);
  box.addEventListener('change',toggleWaitlist);
  toggleWaitlist();
}
