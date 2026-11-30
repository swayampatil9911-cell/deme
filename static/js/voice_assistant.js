let recognition = null;
let isListening = false;
let pendingVoiceAction = null;

const LANG_SPEECH_CODES = {
  mr: 'mr-IN',
  hi: 'hi-IN',
  en: 'en-IN'
};

function getActiveLanguage() {
  const sel = document.getElementById('voiceLangSelect');
  if (sel) return sel.value;
  return document.body.dataset.lang || 'mr';
}

function toggleVoiceModal(forceOpen = null) {
  const modal = document.getElementById('voiceModalBackdrop');
  if (!modal) return;
  if (forceOpen === true) modal.classList.add('open');
  else if (forceOpen === false) modal.classList.remove('open');
  else modal.classList.toggle('open');
}

function initSpeechRecognition() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition) return null;

  const rec = new SpeechRecognition();
  rec.continuous = false;
  rec.interimResults = true;
  rec.maxAlternatives = 1;

  rec.onstart = () => {
    isListening = true;
    document.getElementById('floatingMicBtn')?.classList.add('listening');
    document.getElementById('modalMicBtn')?.classList.add('listening');
    const st = document.getElementById('voiceStatusText');
    if (st) st.innerText = 'Listening... Speak in Marathi, Hindi, or English';
  };

  rec.onresult = (event) => {
    let transcript = '';
    let confidence = 0.95;
    for (let i = event.resultIndex; i < event.results.length; i++) {
      transcript += event.results[i][0].transcript;
      if (event.results[i][0].confidence) {
        confidence = event.results[i][0].confidence;
      }
    }
    const inputEl = document.getElementById('voiceTranscriptInput');
    if (inputEl) inputEl.value = transcript;

    if (event.results[0].isFinal) {
      submitVoiceCommand(transcript, confidence);
    }
  };

  rec.onerror = (event) => {
    isListening = false;
    document.getElementById('floatingMicBtn')?.classList.remove('listening');
    document.getElementById('modalMicBtn')?.classList.remove('listening');
    const st = document.getElementById('voiceStatusText');
    if (st) st.innerText = `Mic notice (${event.error}). You can also type or pick a sample command below.`;
  };

  rec.onend = () => {
    isListening = false;
    document.getElementById('floatingMicBtn')?.classList.remove('listening');
    document.getElementById('modalMicBtn')?.classList.remove('listening');
  };

  return rec;
}

function startListening() {
  toggleVoiceModal(true);
  if (!recognition) recognition = initSpeechRecognition();
  if (!recognition) {
    document.getElementById('voiceStatusText').innerText =
      'Browser Speech API unavailable — type or click a voice preset below.';
    return;
  }
  const lang = getActiveLanguage();
  recognition.lang = LANG_SPEECH_CODES[lang] || 'mr-IN';
  try {
    recognition.start();
  } catch (e) {
    recognition.stop();
  }
}

function speakText(text, lang) {
  if (!('speechSynthesis' in window) || !text) return;
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(text);
  utter.lang = LANG_SPEECH_CODES[lang] || 'mr-IN';
  utter.rate = 0.98;
  window.speechSynthesis.speak(utter);
}

async function submitVoiceCommand(customText = null, confidence = 0.96) {
  const inputEl = document.getElementById('voiceTranscriptInput');
  const transcript = (customText !== null ? customText : inputEl?.value || '').trim();
  if (!transcript) return;
  if (inputEl) inputEl.value = transcript;

  const lang = getActiveLanguage();
  const st = document.getElementById('voiceStatusText');
  if (st) st.innerText = 'Analyzing intent & querying your store database...';

  const res = await fetch('/api/voice/parse', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ transcript, language: lang, confidence })
  });
  const data = await res.json();
  if (!data.ok) {
    if (st) st.innerText = data.error || 'Could not understand command.';
    return;
  }

  if (st) st.innerText = `Intent: ${data.intent} (Confidence: ${Math.round(data.confidence * 100)}%)`;

  const replyBox = document.getElementById('voiceReplyBox');
  const confirmBox = document.getElementById('voiceConfirmCard');

  if (replyBox) {
    replyBox.style.display = 'block';
    replyBox.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <strong>DEME AI (${lang.toUpperCase()}):</strong>
        <button class="btn btn-outline" style="padding:3px 8px; font-size:11px;" onclick="speakText(${JSON.stringify(data.spoken_reply)}, '${lang}')">🔊 Replay</button>
      </div>
      <p style="margin-top:6px; line-height:1.5;">${data.spoken_reply}</p>
    `;
  }

  speakText(data.spoken_reply, lang);

  if (data.requires_confirmation) {
    pendingVoiceAction = data;
    const ext = data.extracted;
    const uFields = data.uncertain_fields || [];
    confirmBox.style.display = 'block';
    confirmBox.innerHTML = `
      <div style="font-weight:700; margin-bottom:8px; color:#38bdf8;">Confirm Database Action (${data.intent})</div>
      ${data.clarifying_question ? `<div style="color:#fbbf24; font-size:12px; margin-bottom:8px;">⚠️ ${data.clarifying_question}</div>` : ''}
      <div style="display:grid; grid-template-columns:1fr 1fr; gap:8px; font-size:12px;">
        <div><label>Product</label><input id="cfProduct" value="${ext.product_name}"></div>
        <div><label>Quantity</label><input id="cfQty" type="number" class="${uFields.includes('quantity') ? 'uncertain-field' : ''}" value="${ext.quantity}"></div>
        <div><label>Cost Price (₹)</label><input id="cfCost" type="number" step="0.01" value="${ext.cost_price}"></div>
        <div><label>Selling Price (₹)</label><input id="cfSell" type="number" step="0.01" value="${ext.selling_price}"></div>
        <div style="grid-column:span 2;"><label>Expiry Date</label><input id="cfExp" type="date" class="${uFields.includes('expiry_date') ? 'uncertain-field' : ''}" value="${ext.expiry_date}"></div>
      </div>
      <div style="display:flex; gap:8px; margin-top:12px;">
        <button class="btn btn-success" onclick="confirmPendingVoiceAction()">✓ Confirm & Save</button>
        <button class="btn btn-outline" onclick="cancelPendingVoiceAction()">✕ Cancel</button>
      </div>
    `;
  } else {
    confirmBox.style.display = 'none';
    if (data.result && data.result.download_url) {
      window.location.href = data.result.download_url;
    }
  }
}

async function confirmPendingVoiceAction() {
  if (!pendingVoiceAction) return;
  const ext = pendingVoiceAction.extracted;
  ext.product_name = document.getElementById('cfProduct').value;
  ext.quantity = parseInt(document.getElementById('cfQty').value, 10);
  ext.cost_price = parseFloat(document.getElementById('cfCost').value);
  ext.selling_price = parseFloat(document.getElementById('cfSell').value);
  ext.expiry_date = document.getElementById('cfExp').value;

  const lang = getActiveLanguage();
  const res = await fetch('/api/voice/confirm', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      intent: pendingVoiceAction.intent,
      extracted: ext,
      language: lang,
      transcript: pendingVoiceAction.transcript
    })
  });
  const data = await res.json();
  document.getElementById('voiceConfirmCard').style.display = 'none';
  const replyBox = document.getElementById('voiceReplyBox');
  replyBox.style.display = 'block';
  replyBox.innerHTML = `
    <strong>DEME AI (${lang.toUpperCase()}):</strong>
    <p style="margin-top:6px;">${data.spoken_reply}</p>
    ${data.can_undo ? `<button class="btn btn-outline" style="margin-top:8px; font-size:12px;" onclick="undoLastVoiceAction()">↩ Undo Last Voice Entry</button>` : ''}
  `;
  speakText(data.spoken_reply, lang);
  pendingVoiceAction = null;
  setTimeout(() => window.location.reload(), 2400);
}

function cancelPendingVoiceAction() {
  pendingVoiceAction = null;
  document.getElementById('voiceConfirmCard').style.display = 'none';
}

async function undoLastVoiceAction() {
  const res = await fetch('/api/voice/undo-last', { method: 'POST' });
  const data = await res.json();
  alert(data.message || data.error);
  if (data.ok) window.location.reload();
}

document.addEventListener('DOMContentLoaded', () => {
  if (localStorage.getItem('demeTheme') === 'light') {
    document.body.classList.add('light-theme');
  }

  const searchInput = document.getElementById('globalSearchInput');
  const dropdown = document.getElementById('globalSearchDropdown');

  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      searchInput?.focus();
    }
  });

  searchInput?.addEventListener('input', async (e) => {
    const q = e.target.value.trim();
    if (!q) {
      dropdown.style.display = 'none';
      return;
    }
    const resp = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
    const items = await resp.json();
    dropdown.style.display = 'block';
    dropdown.innerHTML = items.length
      ? items.map(i => `<div class="search-item"><span><strong>${i.product_name}</strong> (${i.batch_code})</span><span class="status-badge status-${i.status}">${i.days_left}d | ₹${i.selling_price}</span></div>`).join('')
      : `<div class="search-item">No matching batches found</div>`;
  });
});

function toggleTheme() {
  document.body.classList.toggle('light-theme');
  localStorage.setItem('demeTheme', document.body.classList.contains('light-theme') ? 'light' : 'dark');
}

async function switchSystemLanguage(code) {
  await fetch(`/set-language/${code}`, { method: 'POST', headers: { 'X-Requested-With': 'XMLHttpRequest' } });
  window.location.reload();
}
