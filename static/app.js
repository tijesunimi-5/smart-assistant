let CATEGORIES = [
  "Food & Groceries",
  "Clothing & Shoes",
  "Toiletries & Hygiene",
  "School Supplies & Books",
  "Medical & Health",
  "Cash / Financial",
  "Household & Bedding",
  "Toys & Recreation",
  "Other",
];

let CURRENT_LETTER_TYPE = "appreciation";
let ALL_DONATIONS = [];
let LAST_LOADED_DONATIONS = [];
let EDITING_DONATION_ID = null;
let EDITING_THANK_YOU_SENT = false;
let CURRENT_PROFILE = {};
let LETTERHEAD_IMG = null;
let MEDIA_RECORDER = null;
let AUDIO_CHUNKS = [];
let ACTIVE_RECORD_TARGET = null;
let SEARCH_TIMER = null;
let DEFERRED_PWA_PROMPT = null;
let PROGRESS_TIMER = null;
let PROGRESS_HIDE_TIMER = null;

// --- Horizontal Loading Progress Bar ---

function startProgress(label, estimatedSeconds = 20) {
  clearInterval(PROGRESS_TIMER);
  clearTimeout(PROGRESS_HIDE_TIMER);

  const bar = document.getElementById("globalProgressBar");
  const labelEl = document.getElementById("globalProgressLabel");
  const pctEl = document.getElementById("globalProgressPct");
  const fillEl = document.getElementById("globalProgressFill");
  if (!bar || !fillEl) return;

  const startedAt = Date.now();
  bar.classList.add("active");
  fillEl.classList.remove("done");
  fillEl.style.width = "6%";
  labelEl.textContent = label;
  pctEl.textContent = "6% (0s)";

  PROGRESS_TIMER = setInterval(() => {
    const elapsed = (Date.now() - startedAt) / 1000;
    // Smooth asymptotic curve up to 94% so the user always sees steady live motion
    const pct = Math.min(94, Math.round(6 + 88 * (1 - Math.exp(-elapsed / Math.max(4, estimatedSeconds * 0.55)))));
    fillEl.style.width = `${pct}%`;
    pctEl.textContent = `${pct}% (${Math.floor(elapsed)}s)`;
  }, 300);
}

function finishProgress(doneLabel = "Done!", failed = false) {
  clearInterval(PROGRESS_TIMER);
  const bar = document.getElementById("globalProgressBar");
  const labelEl = document.getElementById("globalProgressLabel");
  const pctEl = document.getElementById("globalProgressPct");
  const fillEl = document.getElementById("globalProgressFill");
  if (!bar || !fillEl) return;

  if (failed) {
    bar.classList.remove("active");
    fillEl.style.width = "0%";
    return;
  }

  fillEl.classList.add("done");
  fillEl.style.width = "100%";
  labelEl.textContent = doneLabel;
  pctEl.textContent = "100%";

  PROGRESS_HIDE_TIMER = setTimeout(() => {
    bar.classList.remove("active");
    fillEl.classList.remove("done");
    fillEl.style.width = "0%";
  }, 1100);
}

async function fetchWithTimeout(url, options = {}, timeoutMs = 10000) {
  const controller = new AbortController();
  const id = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { cache: "no-store", ...options, signal: controller.signal });
  } finally {
    clearTimeout(id);
  }
}

// --- Helpers ---

function showToast(msg, type = "info") {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = `toast show ${type}`;
  clearTimeout(el._t);
  el._t = setTimeout(() => {
    el.className = "toast";
  }, 4200);
}

function todayISO() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtQty(q) {
  const n = Number(q);
  if (Number.isNaN(n)) return String(q);
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

function switchTab(name) {
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === name);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `tab-${name}`);
  });
  const drawer = document.getElementById("letterTweakDrawer");
  if (drawer) {
    drawer.classList.toggle("visible", name === "letters");
    if (name !== "letters") {
      drawer.classList.remove("expanded");
      document.getElementById("tab-letters")?.classList.remove("drawer-open");
      updateTweakDrawerButton();
    }
  }
  if (name === "records") loadDonations();
  if (name === "letters") {
    loadDonationsForSelect();
    loadLettersHistory();
    renderLetterImagePreview();
  }
  if (name === "settings") {
    refreshStatus();
    loadSamples();
  }
}

// --- Init & Status ---

async function retryConnectionNow() {
  showToast("Reconnecting to your PC...", "info");
  const ok = await checkAuthAndBoot();
  if (ok) await refreshStatus();
}

async function refreshStatus() {
  const offlineBanner = document.getElementById("serverOfflineBanner");
  const pill = document.getElementById("ollamaPill");
  const pillText = document.getElementById("ollamaPillText");
  const phonePill = document.getElementById("phoneLinkPill");

  try {
    const res = await fetchWithTimeout("/api/status", {}, 10000);
    if (res.status === 401) {
      await checkAuthAndBoot();
      return;
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    if (offlineBanner) offlineBanner.style.display = "none";

    if (data.categories) {
      CATEGORIES = data.categories;
      populateCategoryFilter();
    }
    const profile = data.profile || {};
    CURRENT_PROFILE = profile;
    fillProfileForm(profile);
    updateCloudStatusUI(data.cloud_backup || {});
    applyLetterheadConfig(profile.letterhead_config);
    if (data.has_letterhead) {
      loadLetterheadImageFromServer();
    } else {
      LETTERHEAD_IMG = null;
      updateLetterheadStatusUI(false);
      renderLetterImagePreview();
    }

    document.getElementById("headerHomeName").textContent = profile.home_name || "Home Helper";
    document.getElementById("headerSubtitle").textContent =
      `Offline AI Assistant for ${profile.kids_count || "230+"} Children`;

    const isTailscale = window.location.hostname.endsWith(".ts.net");
    phonePill.textContent = isTailscale
      ? "Connected via Private Tailscale"
      : `Phone Wi-Fi: http://${data.local_ip}:8000`;

    const ollama = data.ollama || {};
    const banner = document.getElementById("ollamaBanner");

    const datalist = document.getElementById("ollamaModelList");
    datalist.innerHTML = "";
    const suggested = new Set(["qwen2.5:3b", "llama3.2:3b", "gemma3:4b", ...(ollama.models || [])]);
    suggested.forEach((m) => {
      const opt = document.createElement("option");
      opt.value = m;
      datalist.appendChild(opt);
    });

    if (ollama.online && (ollama.models || []).length > 0) {
      pill.className = "pill online";
      pillText.textContent = `Ollama Ready (${profile.ollama_model || ollama.models[0]})`;
      banner.style.display = "none";
    } else if (ollama.online) {
      pill.className = "pill offline";
      pillText.textContent = "Ollama Online (No Model Yet)";
      banner.style.display = "block";
    } else {
      pill.className = "pill offline";
      pillText.textContent = "Ollama Offline — Click Setup";
      banner.style.display = "block";
    }
  } catch (err) {
    console.error("Status check failed:", err);
    if (offlineBanner) offlineBanner.style.display = "block";
    if (phonePill) phonePill.textContent = "PC Server Offline — Tap Retry";
    if (pill && pillText) {
      pill.className = "pill offline";
      pillText.textContent = "Server Unreachable";
    }
  }
}

function populateCategoryFilter() {
  const sel = document.getElementById("fltCategory");
  const prev = sel.value;
  sel.innerHTML = '<option value="">All Categories</option>';
  CATEGORIES.forEach((c) => {
    const opt = document.createElement("option");
    opt.value = c;
    opt.textContent = c;
    sel.appendChild(opt);
  });
  sel.value = prev;
}

// --- Voice Upload & Mic Recording ---

async function uploadAndTranscribe(file, target) {
  const statusEl = document.getElementById(
    target === "donation" ? "donationAudioStatus" : "letterAudioStatus"
  );
  const textEl = document.getElementById(
    target === "donation" ? "donationTranscript" : "letterPromptNotes"
  );
  statusEl.textContent = "Transcribing voice note offline...";
  startProgress("Transcribing voice note with offline Whisper...", 12);

  const fd = new FormData();
  fd.append("audio", file, file.name || "voice.webm");

  try {
    const res = await fetch("/api/transcribe", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Transcription failed");

    const prev = textEl.value.trim();
    textEl.value = prev ? `${prev}\n${data.transcript}` : data.transcript;
    statusEl.textContent = `Transcribed (${data.duration_seconds}s audio)`;
    finishProgress("Voice note transcribed!");
    showToast("Voice note transcribed!", "success");
  } catch (err) {
    statusEl.textContent = "";
    finishProgress("", true);
    showToast(err.message, "error");
  }
}

function handleDonationAudioUpload(input) {
  if (input.files && input.files[0]) {
    uploadAndTranscribe(input.files[0], "donation");
    input.value = "";
  }
}

function handleLetterAudioUpload(input) {
  if (input.files && input.files[0]) {
    uploadAndTranscribe(input.files[0], "letter");
    input.value = "";
  }
}

async function toggleRecording(target) {
  const btn = document.getElementById(
    target === "donation" ? "donationRecordBtn" : "letterRecordBtn"
  );
  const statusEl = document.getElementById(
    target === "donation" ? "donationAudioStatus" : "letterAudioStatus"
  );

  if (MEDIA_RECORDER && MEDIA_RECORDER.state === "recording") {
    MEDIA_RECORDER.stop();
    return;
  }

  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    showToast("Mic recording needs localhost or HTTPS. You can upload a WhatsApp voice note instead!", "error");
    return;
  }

  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    AUDIO_CHUNKS = [];
    ACTIVE_RECORD_TARGET = target;
    MEDIA_RECORDER = new MediaRecorder(stream);

    MEDIA_RECORDER.ondataavailable = (e) => {
      if (e.data && e.data.size > 0) AUDIO_CHUNKS.push(e.data);
    };

    MEDIA_RECORDER.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      btn.classList.remove("recording");
      btn.textContent = "Record Mic";
      const blob = new Blob(AUDIO_CHUNKS, { type: "audio/webm" });
      const file = new File([blob], "recording.webm", { type: "audio/webm" });
      uploadAndTranscribe(file, ACTIVE_RECORD_TARGET);
    };

    MEDIA_RECORDER.start();
    btn.classList.add("recording");
    btn.textContent = "Stop Recording";
    statusEl.textContent = "Listening... speak clearly, then click Stop.";
  } catch (err) {
    showToast("Could not access microphone: " + err.message, "error");
  }
}

// --- Tab 1: Donation Logging ---

function renumberItemCards() {
  document.querySelectorAll("#itemsTableBody .item-row").forEach((row, idx) => {
    const title = row.querySelector(".item-card-num");
    if (title) title.textContent = `Item #${idx + 1}`;
  });
}

function removeItemRow(btn) {
  btn.closest(".item-row")?.remove();
  renumberItemCards();
}

function addItemRow(item = {}) {
  const container = document.getElementById("itemsTableBody");
  const row = document.createElement("div");
  row.className = "item-row";
  const catOptions = CATEGORIES.map(
    (c) => `<option value="${escapeHtml(c)}" ${c === (item.category || "Food & Groceries") ? "selected" : ""}>${escapeHtml(c)}</option>`
  ).join("");

  row.innerHTML = `
    <div class="item-mobile-header">
      <span class="item-card-num">Item</span>
      <button type="button" class="btn btn-danger-outline btn-sm" onclick="removeItemRow(this)">Remove</button>
    </div>
    <div>
      <span class="mobile-field-label">Item Name</span>
      <input type="text" class="it-name" placeholder="e.g., Bags of Rice, Indomie, Clothes" value="${escapeHtml(item.item_name || "")}" />
    </div>
    <div>
      <span class="mobile-field-label">Category</span>
      <select class="it-cat">${catOptions}</select>
    </div>
    <div class="item-qty-unit-pair">
      <div>
        <span class="mobile-field-label">Quantity</span>
        <input type="number" step="any" min="0" class="it-qty" value="${item.quantity !== undefined ? item.quantity : 1}" />
      </div>
      <div>
        <span class="mobile-field-label">Unit (bags, cartons, pcs, NGN)</span>
        <input type="text" class="it-unit" placeholder="bags/pcs" value="${escapeHtml(item.unit || "pcs")}" />
      </div>
    </div>
    <div>
      <span class="mobile-field-label">Item Note (Optional)</span>
      <input type="text" class="it-notes" placeholder="e.g., 50kg, children's sizes" value="${escapeHtml(item.notes || "")}" />
    </div>
    <button type="button" class="btn btn-danger-outline btn-sm item-remove-desktop" onclick="removeItemRow(this)" title="Remove item">&times;</button>
  `;
  container.appendChild(row);
  renumberItemCards();
}

function setEditDonationUI(donation = null) {
  const banner = document.getElementById("editDonationBanner");
  const label = document.getElementById("editDonationLabel");
  const heading = document.getElementById("donationFormHeading");
  const saveBtn = document.getElementById("saveDonationBtn");
  const cancelBtn = document.getElementById("cancelEditDonationBtn");

  if (donation) {
    EDITING_DONATION_ID = donation.id;
    EDITING_THANK_YOU_SENT = Boolean(donation.thank_you_sent);
    if (banner) banner.classList.add("visible");
    if (label) {
      label.innerHTML = `<strong>Editing Saved Donation #${donation.id}</strong> — ${escapeHtml(donation.donor_name)} (${escapeHtml(donation.received_date)})`;
    }
    if (heading) heading.textContent = `Edit Donation #${donation.id}`;
    if (saveBtn) saveBtn.textContent = "Update Saved Donation";
    if (cancelBtn) cancelBtn.style.display = "inline-flex";
  } else {
    EDITING_DONATION_ID = null;
    EDITING_THANK_YOU_SENT = false;
    if (banner) banner.classList.remove("visible");
    if (heading) heading.textContent = "Step 2: Review & Save to Database";
    if (saveBtn) saveBtn.textContent = "Save Donation Record";
    if (cancelBtn) cancelBtn.style.display = "none";
  }
}

function cancelEditDonation() {
  clearDonationForm();
  showToast("Exited edit mode.", "info");
}

function clearDonationForm() {
  setEditDonationUI(null);
  document.getElementById("donationTranscript").value = "";
  document.getElementById("donationAudioStatus").textContent = "";
  document.getElementById("donDate").value = todayISO();
  document.getElementById("donName").value = "";
  document.getElementById("donOrg").value = "";
  document.getElementById("donPhone").value = "";
  document.getElementById("donEmail").value = "";
  document.getElementById("donNotes").value = "";
  document.getElementById("itemsTableBody").innerHTML = "";
  addItemRow();
}

async function extractDonation() {
  const transcript = document.getElementById("donationTranscript").value.trim();
  if (!transcript) {
    showToast("Please upload/record a voice note or type a note first.", "error");
    return;
  }
  const btn = document.getElementById("extractBtn");
  btn.disabled = true;
  btn.textContent = "Extracting with AI...";
  startProgress("Extracting donor & items with your local Ollama AI...", 18);
  try {
    const res = await fetch("/api/extract-donation", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ transcript }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Extraction failed");

    document.getElementById("donDate").value = data.received_date || todayISO();
    document.getElementById("donName").value = data.donor_name || "";
    document.getElementById("donOrg").value = data.donor_org || "";
    document.getElementById("donPhone").value = data.donor_phone || "";
    document.getElementById("donEmail").value = data.donor_email || "";
    document.getElementById("donNotes").value = data.notes || "";

    const tbody = document.getElementById("itemsTableBody");
    tbody.innerHTML = "";
    if (data.items && data.items.length > 0) {
      data.items.forEach((it) => addItemRow(it));
    } else {
      addItemRow();
    }
    finishProgress("Donation details extracted!");
    showToast("Details extracted! Please review and click Save.", "success");
  } catch (err) {
    finishProgress("", true);
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Extract Details with AI";
  }
}

async function saveDonation() {
  const items = [];
  document.querySelectorAll("#itemsTableBody .item-row").forEach((tr) => {
    const item_name = tr.querySelector(".it-name").value.trim();
    if (!item_name) return;
    items.push({
      item_name,
      category: tr.querySelector(".it-cat").value,
      quantity: parseFloat(tr.querySelector(".it-qty").value) || 1,
      unit: tr.querySelector(".it-unit").value.trim() || "pcs",
      notes: tr.querySelector(".it-notes").value.trim(),
    });
  });

  const payload = {
    received_date: document.getElementById("donDate").value || todayISO(),
    donor_name: document.getElementById("donName").value.trim() || "Anonymous Visitor",
    donor_org: document.getElementById("donOrg").value.trim(),
    donor_phone: document.getElementById("donPhone").value.trim(),
    donor_email: document.getElementById("donEmail").value.trim(),
    notes: document.getElementById("donNotes").value.trim(),
    raw_transcript: document.getElementById("donationTranscript").value.trim(),
    items,
  };

  if (items.length === 0 && !payload.notes) {
    showToast("Please add at least one donated item or a visit note.", "error");
    return;
  }

  const btn = document.getElementById("saveDonationBtn");
  btn.disabled = true;
  const isEditing = EDITING_DONATION_ID !== null;
  if (isEditing) {
    payload.thank_you_sent = EDITING_THANK_YOU_SENT;
  }
  const url = isEditing ? `/api/donations/${EDITING_DONATION_ID}` : "/api/donations";
  const method = isEditing ? "PUT" : "POST";

  try {
    const res = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to save donation");
    showToast(
      isEditing ? `Updated donation from ${data.donor_name}!` : `Saved donation from ${data.donor_name}!`,
      "success"
    );
    clearDonationForm();
    if (isEditing) {
      switchTab("records");
    }
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
}

// --- Tab 2: Records & Reports ---

function getFilterQuery() {
  const params = new URLSearchParams();
  const s = document.getElementById("fltSearch").value.trim();
  const c = document.getElementById("fltCategory").value;
  const f = document.getElementById("fltFrom").value;
  const t = document.getElementById("fltTo").value;
  const ty = document.getElementById("fltThankYou").value;
  if (s) params.set("search", s);
  if (c) params.set("category", c);
  if (f) params.set("date_from", f);
  if (t) params.set("date_to", t);
  if (ty) params.set("thank_you", ty);
  return params;
}

function debounceLoadDonations() {
  clearTimeout(SEARCH_TIMER);
  SEARCH_TIMER = setTimeout(loadDonations, 250);
}

async function loadDonations() {
  const params = getFilterQuery();
  try {
    const res = await fetch(`/api/donations?${params.toString()}`);
    const data = await res.json();
    const stats = data.stats || {};
    document.getElementById("statVisits").textContent = stats.total_visits || 0;
    document.getElementById("statDonors").textContent = stats.unique_donors || 0;
    document.getElementById("statItems").textContent = stats.total_item_entries || 0;
    document.getElementById("statPending").textContent = stats.pending_thank_you || 0;

    const list = document.getElementById("donationsList");
    const donations = data.donations || [];
    LAST_LOADED_DONATIONS = donations;
    if (donations.length === 0) {
      list.innerHTML = '<div class="empty-state">No donation records match your filters yet.</div>';
      return;
    }

    list.innerHTML = donations
      .map((d) => {
        const org = d.donor_org ? ` — ${escapeHtml(d.donor_org)}` : "";
        const contact = [d.donor_phone, d.donor_email].filter(Boolean).map(escapeHtml).join(" | ");
        const itemsHtml = (d.items || [])
          .map(
            (i) =>
              `<span class="badge">${fmtQty(i.quantity)} ${escapeHtml(i.unit)} ${escapeHtml(i.item_name)} <small>(${escapeHtml(i.category)})</small></span>`
          )
          .join("");
        const statusBadge = d.thank_you_sent
          ? '<span class="badge badge-sent">Thank-You Sent</span>'
          : '<span class="badge badge-pending">Thank-You Pending</span>';

        return `
          <div class="record-card">
            <div class="record-header">
              <div>
                <div class="record-title">${escapeHtml(d.donor_name)}${org}</div>
                <div class="record-meta">${escapeHtml(d.received_date)}${contact ? " &bull; " + contact : ""}</div>
              </div>
              <div>${statusBadge}</div>
            </div>
            <div style="margin:6px 0;">${itemsHtml || '<span class="record-meta">No itemized entries</span>'}</div>
            ${d.notes ? `<div class="record-meta" style="margin-top:4px;">Note: ${escapeHtml(d.notes)}</div>` : ""}
            <div class="btn-row" style="margin-top:10px;">
              <button type="button" class="btn btn-outline btn-sm" onclick="viewDonationDetails(${d.id})">
                View Details
              </button>
              <button type="button" class="btn btn-accent btn-sm" onclick="editSavedDonation(${d.id})">
                Edit
              </button>
              <button type="button" class="btn btn-primary btn-sm" onclick="startThankYouLetter(${d.id})">
                Write Thank-You
              </button>
              <button type="button" class="btn btn-outline btn-sm" onclick="toggleThankYou(${d.id}, ${!d.thank_you_sent})">
                ${d.thank_you_sent ? "Mark Pending" : "Mark Sent"}
              </button>
              <button type="button" class="btn btn-danger-outline btn-sm" onclick="deleteDonation(${d.id})">
                Delete
              </button>
            </div>
          </div>
        `;
      })
      .join("");
  } catch (err) {
    showToast("Failed to load records: " + err.message, "error");
  }
}

async function fetchDonationById(id) {
  const local = LAST_LOADED_DONATIONS.find((x) => x.id === id);
  try {
    const res = await fetchWithTimeout(`/api/donations/${id}`, {}, 8000);
    if (res.ok) return await res.json();
  } catch (e) {
    console.warn("Fallback to cached donation:", e);
  }
  return local || null;
}

async function viewDonationDetails(id) {
  const d = await fetchDonationById(id);
  if (!d) {
    showToast("Could not load donation details.", "error");
    return;
  }

  document.getElementById("viewModalTitle").textContent =
    d.donor_org ? `${d.donor_name} — ${d.donor_org}` : d.donor_name;
  const statusText = d.thank_you_sent ? "Thank-You Sent" : "Thank-You Pending";
  document.getElementById("viewModalMeta").textContent =
    `Donation #${d.id}  •  Received: ${d.received_date}  •  ${statusText}`;

  const contactLines = [];
  if (d.donor_phone) contactLines.push(`<strong>Phone:</strong> ${escapeHtml(d.donor_phone)}`);
  if (d.donor_email) contactLines.push(`<strong>Email:</strong> ${escapeHtml(d.donor_email)}`);

  const itemsListHtml = (d.items || []).length
    ? `<div class="detail-list">` +
      d.items
        .map(
          (i, idx) => `
          <div class="detail-item-card">
            <div><strong>${idx + 1}. ${fmtQty(i.quantity)} ${escapeHtml(i.unit)} — ${escapeHtml(i.item_name)}</strong></div>
            <div class="record-meta">Category: ${escapeHtml(i.category)}${i.notes ? " &bull; Note: " + escapeHtml(i.notes) : ""}</div>
          </div>`
        )
        .join("") +
      `</div>`
    : `<div class="hint">No itemized gifts recorded.</div>`;

  const bodyHtml = `
    ${contactLines.length ? `<div style="margin-bottom:10px; font-size:0.9rem;">${contactLines.join(" &nbsp;|&nbsp; ")}</div>` : ""}
    <h3 style="margin:8px 0 6px;">Items Received (${(d.items || []).length})</h3>
    ${itemsListHtml}
    ${d.notes ? `<div style="margin-top:10px;"><strong>Visit Notes:</strong><div class="summary-output" style="margin-top:4px;">${escapeHtml(d.notes)}</div></div>` : ""}
    ${d.raw_transcript ? `<div style="margin-top:10px;"><strong>Original Voice Note / Transcript:</strong><div class="summary-output" style="margin-top:4px;">${escapeHtml(d.raw_transcript)}</div></div>` : ""}
  `;

  document.getElementById("viewModalBody").innerHTML = bodyHtml;
  document.getElementById("viewModalEditBtn").onclick = () => {
    closeDonationModal();
    editSavedDonation(d.id);
  };
  document.getElementById("viewModalLetterBtn").onclick = () => {
    closeDonationModal();
    startThankYouLetter(d.id);
  };
  document.getElementById("donationViewModal").classList.add("visible");
}

function closeDonationModal() {
  document.getElementById("donationViewModal")?.classList.remove("visible");
}

async function editSavedDonation(id) {
  const d = await fetchDonationById(id);
  if (!d) {
    showToast("Could not load donation for editing.", "error");
    return;
  }

  switchTab("log");
  setEditDonationUI(d);

  document.getElementById("donationTranscript").value = d.raw_transcript || "";
  document.getElementById("donationAudioStatus").textContent = "";
  document.getElementById("donDate").value = d.received_date || todayISO();
  document.getElementById("donName").value = d.donor_name || "";
  document.getElementById("donOrg").value = d.donor_org || "";
  document.getElementById("donPhone").value = d.donor_phone || "";
  document.getElementById("donEmail").value = d.donor_email || "";
  document.getElementById("donNotes").value = d.notes || "";

  const container = document.getElementById("itemsTableBody");
  container.innerHTML = "";
  if (d.items && d.items.length > 0) {
    d.items.forEach((it) => addItemRow(it));
  } else {
    addItemRow();
  }

  document.getElementById("donationFormCard")?.scrollIntoView({ behavior: "smooth", block: "start" });
  showToast(`Loaded Donation #${d.id} for editing. Make changes and click Update Saved Donation.`, "info");
}

async function toggleThankYou(id, sent) {
  try {
    const res = await fetch(`/api/donations/${id}/thank-you`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sent }),
    });
    if (!res.ok) throw new Error("Update failed");
    loadDonations();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function deleteDonation(id) {
  if (!confirm("Delete this donation record permanently?")) return;
  try {
    const res = await fetch(`/api/donations/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error("Delete failed");
    showToast("Record deleted.", "success");
    loadDonations();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function downloadReport(fmt) {
  const params = getFilterQuery();
  params.set("fmt", fmt);
  window.location.href = `/api/reports/export?${params.toString()}`;
}

async function generateNarrativeReport() {
  const btn = document.getElementById("aiSummaryBtn");
  btn.disabled = true;
  btn.textContent = "Generating Summary...";
  startProgress("Writing AI Donation Summary Report...", 22);
  try {
    const res = await fetch("/api/reports/summary", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        search: document.getElementById("fltSearch").value.trim(),
        category: document.getElementById("fltCategory").value,
        date_from: document.getElementById("fltFrom").value,
        date_to: document.getElementById("fltTo").value,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to generate summary");
    document.getElementById("aiSummaryText").textContent = data.summary;
    document.getElementById("aiSummaryBox").style.display = "block";
    finishProgress("Summary report ready!");
  } catch (err) {
    finishProgress("", true);
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Generate AI Summary Report";
  }
}

// --- Tab 3: Letter Writer ---

function selectLetterType(type) {
  CURRENT_LETTER_TYPE = type;
  document.querySelectorAll("#letterTypePills .type-pill").forEach((b) => {
    b.classList.toggle("active", b.dataset.type === type);
  });
}

async function loadDonationsForSelect(preselectId = null) {
  try {
    const res = await fetch("/api/donations");
    const data = await res.json();
    ALL_DONATIONS = data.donations || [];
    const sel = document.getElementById("letterDonationSelect");
    const prev = preselectId !== null ? String(preselectId) : sel.value;
    sel.innerHTML = '<option value="">-- None --</option>';
    ALL_DONATIONS.forEach((d) => {
      const summary = (d.items || []).slice(0, 2).map((i) => i.item_name).join(", ");
      const opt = document.createElement("option");
      opt.value = d.id;
      opt.textContent = `${d.received_date} — ${d.donor_name}${summary ? " (" + summary + ")" : ""}`;
      sel.appendChild(opt);
    });
    if (prev) {
      sel.value = prev;
      onSelectLinkedDonation();
    }
  } catch (err) {
    console.error(err);
  }
}

function onSelectLinkedDonation() {
  const id = Number(document.getElementById("letterDonationSelect").value);
  const found = ALL_DONATIONS.find((d) => d.id === id);
  if (found) {
    document.getElementById("letterRecipientName").value = found.donor_name || "";
    document.getElementById("letterRecipientOrg").value = found.donor_org || "";
  }
}

async function startThankYouLetter(donationId) {
  switchTab("letters");
  selectLetterType("appreciation");
  await loadDonationsForSelect(donationId);
  document.getElementById("letterPromptNotes").focus();
  showToast("Donation linked! Add a short note or click Draft Letter with AI.", "info");
}

async function draftLetter() {
  const prompt_notes = document.getElementById("letterPromptNotes").value.trim();
  const donationVal = document.getElementById("letterDonationSelect").value;
  const donation_id = donationVal ? Number(donationVal) : null;

  if (!prompt_notes && !donation_id) {
    showToast("Please record/type a few words or link a donation first.", "error");
    return;
  }

  const btn = document.getElementById("draftLetterBtn");
  btn.disabled = true;
  btn.textContent = "Writing Draft with AI...";
  startProgress("Drafting official letter with your local Ollama AI...", 24);
  try {
    const res = await fetch("/api/letters/draft", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        letter_type: CURRENT_LETTER_TYPE,
        prompt_notes,
        recipient_name: document.getElementById("letterRecipientName").value.trim(),
        recipient_org: document.getElementById("letterRecipientOrg").value.trim(),
        donation_id,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to draft letter");

    document.getElementById("draftSubject").value = data.subject || "";
    document.getElementById("draftBody").value = data.body || "";
    renderLetterImagePreview();
    finishProgress("Official letter draft ready!");
    showToast("Draft ready! Review, check the image preview below, and download PNG / PDF / DOCX.", "success");
  } catch (err) {
    finishProgress("", true);
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Draft Letter with AI";
  }
}

async function saveLetter() {
  const body = document.getElementById("draftBody").value.trim();
  if (!body) {
    showToast("Draft body is empty.", "error");
    return;
  }
  const donationVal = document.getElementById("letterDonationSelect").value;
  try {
    const res = await fetch("/api/letters", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        letter_type: CURRENT_LETTER_TYPE,
        recipient_name: document.getElementById("letterRecipientName").value.trim(),
        recipient_org: document.getElementById("letterRecipientOrg").value.trim(),
        donation_id: donationVal ? Number(donationVal) : null,
        prompt_notes: document.getElementById("letterPromptNotes").value.trim(),
        subject: document.getElementById("draftSubject").value.trim(),
        body,
        mark_thank_you_sent: document.getElementById("markThankYouCheck").checked,
      }),
    });
    if (!res.ok) throw new Error("Could not save letter");
    showToast("Letter saved to history!", "success");
    loadLettersHistory();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function downloadCurrentLetterDocx() {
  const body = document.getElementById("draftBody").value.trim();
  if (!body) {
    showToast("Write or draft a letter first before downloading.", "error");
    return;
  }
  try {
    const res = await fetch("/api/letters/export-docx", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        letter_type: CURRENT_LETTER_TYPE,
        recipient_name: document.getElementById("letterRecipientName").value.trim(),
        recipient_org: document.getElementById("letterRecipientOrg").value.trim(),
        subject: document.getElementById("draftSubject").value.trim(),
        body,
      }),
    });
    if (!res.ok) throw new Error("Export failed");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${CURRENT_LETTER_TYPE}_${todayISO()}.docx`;
    a.click();
    URL.revokeObjectURL(url);
  } catch (err) {
    showToast(err.message, "error");
  }
}

function copyLetter() {
  const subj = document.getElementById("draftSubject").value.trim();
  const body = document.getElementById("draftBody").value.trim();
  const full = subj ? `${subj}\n\n${body}` : body;
  navigator.clipboard.writeText(full).then(
    () => showToast("Letter copied to clipboard!", "success"),
    () => showToast("Could not copy automatically.", "error")
  );
}

function copyText(elementId) {
  const txt = document.getElementById(elementId).textContent;
  navigator.clipboard.writeText(txt).then(
    () => showToast("Copied to clipboard!", "success"),
    () => showToast("Could not copy automatically.", "error")
  );
}

async function loadLettersHistory() {
  try {
    const res = await fetch("/api/letters");
    const data = await res.json();
    const list = document.getElementById("lettersHistoryList");
    const letters = data.letters || [];
    if (letters.length === 0) {
      list.innerHTML = '<div class="empty-state">No saved letters yet.</div>';
      return;
    }
    list.innerHTML = letters
      .map(
        (l) => `
      <div class="record-card">
        <div class="record-header">
          <div>
            <div class="record-title">${escapeHtml(l.subject || "(No subject)")}</div>
            <div class="record-meta">
              <span class="badge">${escapeHtml(l.letter_type)}</span>
              ${l.recipient_name ? "To: " + escapeHtml(l.recipient_name) + " &bull; " : ""}
              ${escapeHtml((l.created_at || "").replace("T", " "))}
            </div>
          </div>
          <div class="btn-row" style="margin:0;">
            <button type="button" class="btn btn-outline btn-sm" onclick='loadLetterIntoEditor(${JSON.stringify(l).replace(/'/g, "&#39;")})'>Open</button>
            <a class="btn btn-primary btn-sm" style="text-decoration:none;" href="/api/letters/${l.id}/docx">Word (.docx)</a>
            <button type="button" class="btn btn-danger-outline btn-sm" onclick="deleteSavedLetter(${l.id})">Delete</button>
          </div>
        </div>
      </div>
    `
      )
      .join("");
  } catch (err) {
    console.error(err);
  }
}

function loadLetterIntoEditor(l) {
  selectLetterType(l.letter_type || "appreciation");
  document.getElementById("letterRecipientName").value = l.recipient_name || "";
  document.getElementById("letterRecipientOrg").value = l.recipient_org || "";
  document.getElementById("letterPromptNotes").value = l.prompt_notes || "";
  document.getElementById("draftSubject").value = l.subject || "";
  document.getElementById("draftBody").value = l.body || "";
  renderLetterImagePreview();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

// --- Letterhead Image Upload & Canvas Renderer (WhatsApp-Ready PNG/JPG) ---

function updateTweakDrawerButton() {
  const drawer = document.getElementById("letterTweakDrawer");
  const btn = document.getElementById("tweakDrawerToggleBtn");
  if (!drawer || !btn) return;
  const isOpen = drawer.classList.contains("expanded");
  btn.innerHTML = isOpen
    ? "&#9660; Hide Layout Tweaks"
    : "&#9650; Tweak Letterhead Layout &amp; Width";
}

function toggleTweakDrawer(forceState = null) {
  const drawer = document.getElementById("letterTweakDrawer");
  const tab = document.getElementById("tab-letters");
  if (!drawer) return;
  const next = forceState !== null ? forceState : !drawer.classList.contains("expanded");
  drawer.classList.toggle("expanded", next);
  if (tab) tab.classList.toggle("drawer-open", next);
  updateTweakDrawerButton();
  if (next) {
    // Scroll smoothly so the preview image stays visible right above the expanded drawer
    const card = document.getElementById("letterPreviewCard");
    if (card) card.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function getLetterheadConfigFromUI() {
  const boxWidth = Number(document.getElementById("cfgWidth")?.value || 92);
  const centerBox = Boolean(document.getElementById("cfgCenterBox")?.checked);
  let left = centerBox ? (100 - boxWidth) / 2 : Number(document.getElementById("cfgLeft")?.value || 4);
  if (left + boxWidth > 99) left = Math.max(1, 99 - boxWidth);

  return {
    top: Number(document.getElementById("cfgTop")?.value || 22),
    bottom: Number(document.getElementById("cfgBottom")?.value || 26),
    boxWidth,
    centerBox,
    left,
    fontSize: Number(document.getElementById("cfgFontSize")?.value || 27),
    lineHeight: Number(document.getElementById("cfgLineHeight")?.value || 1.45),
    fontFamily: document.getElementById("cfgFontFamily")?.value || "'Times New Roman', Times, serif",
    textColor: document.getElementById("cfgTextColor")?.value || "#000000",
    autoFit: Boolean(document.getElementById("cfgAutoFit")?.checked),
    showDate: Boolean(document.getElementById("cfgShowDate")?.checked),
    showRecipient: Boolean(document.getElementById("cfgShowRecipient")?.checked),
    showSubject: Boolean(document.getElementById("cfgShowSubject")?.checked),
    showTypedSig: Boolean(document.getElementById("cfgShowTypedSig")?.checked),
  };
}

function updateSliderLabels() {
  const c = getLetterheadConfigFromUI();
  const set = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  };
  set("valTop", `${c.top}%`);
  set("valBottom", `${c.bottom}%`);
  set("valWidth", `${c.boxWidth}%`);
  set("valLeft", `${Math.round(c.left)}%`);
  set("valFontSize", `${c.fontSize}px`);
  set("valLineHeight", c.lineHeight.toFixed(2));

  const leftRow = document.getElementById("leftOffsetRow");
  if (leftRow) {
    leftRow.style.opacity = c.centerBox ? "0.45" : "1";
    const leftInput = document.getElementById("cfgLeft");
    if (leftInput) leftInput.disabled = c.centerBox;
  }
}

function applyLetterheadConfig(rawJson) {
  if (!rawJson) {
    updateSliderLabels();
    return;
  }
  try {
    const c = typeof rawJson === "string" ? JSON.parse(rawJson) : rawJson;
    if (c.top !== undefined) document.getElementById("cfgTop").value = c.top;
    if (c.bottom !== undefined) document.getElementById("cfgBottom").value = c.bottom;
    if (c.boxWidth !== undefined) {
      document.getElementById("cfgWidth").value = c.boxWidth;
    } else if (c.left !== undefined && c.right !== undefined) {
      document.getElementById("cfgWidth").value = Math.max(40, Math.min(98, 100 - c.left - c.right));
    }
    if (c.centerBox !== undefined) document.getElementById("cfgCenterBox").checked = Boolean(c.centerBox);
    if (c.left !== undefined) document.getElementById("cfgLeft").value = Math.round(c.left);
    if (c.fontSize !== undefined) document.getElementById("cfgFontSize").value = c.fontSize;
    if (c.lineHeight !== undefined) document.getElementById("cfgLineHeight").value = c.lineHeight;
    if (c.fontFamily) document.getElementById("cfgFontFamily").value = c.fontFamily;
    if (c.textColor) document.getElementById("cfgTextColor").value = c.textColor;
    if (c.autoFit !== undefined) document.getElementById("cfgAutoFit").checked = Boolean(c.autoFit);
    if (c.showDate !== undefined) document.getElementById("cfgShowDate").checked = Boolean(c.showDate);
    if (c.showRecipient !== undefined) document.getElementById("cfgShowRecipient").checked = Boolean(c.showRecipient);
    if (c.showSubject !== undefined) document.getElementById("cfgShowSubject").checked = Boolean(c.showSubject);
    if (c.showTypedSig !== undefined) document.getElementById("cfgShowTypedSig").checked = Boolean(c.showTypedSig);
  } catch (e) {
    console.warn("Invalid letterhead config:", e);
  }
  updateSliderLabels();
}

function onLetterheadControlChange() {
  updateSliderLabels();
  renderLetterImagePreview();
}

function updateLetterheadStatusUI(hasCustom) {
  const txt = document.getElementById("letterheadStatusText");
  const rmBtn = document.getElementById("removeLetterheadBtn");
  if (!txt || !rmBtn) return;
  if (hasCustom) {
    txt.textContent = "Custom official letterhead loaded! Adjust margins so text sits neatly between logo & signature.";
    rmBtn.style.display = "inline-flex";
  } else {
    txt.textContent = "Using default built-in letterhead (upload your official letterhead image anytime).";
    rmBtn.style.display = "none";
  }
}

function loadLetterheadImageFromServer() {
  const img = new Image();
  img.crossOrigin = "anonymous";
  img.onload = () => {
    LETTERHEAD_IMG = img;
    updateLetterheadStatusUI(true);
    renderLetterImagePreview();
  };
  img.onerror = () => {
    LETTERHEAD_IMG = null;
    updateLetterheadStatusUI(false);
    renderLetterImagePreview();
  };
  img.src = `/api/letterhead?t=${Date.now()}`;
}

async function uploadLetterheadImage(input) {
  if (!input.files || !input.files[0]) return;
  const fd = new FormData();
  fd.append("image", input.files[0]);
  try {
    const res = await fetch("/api/letterhead", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Upload failed");
    showToast("Official letterhead saved! Adjust margins if needed, then click Save Layout Defaults.", "success");
    loadLetterheadImageFromServer();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    input.value = "";
  }
}

async function removeLetterheadImage() {
  if (!confirm("Remove the uploaded custom letterhead image?")) return;
  try {
    await fetch("/api/letterhead", { method: "DELETE" });
    LETTERHEAD_IMG = null;
    updateLetterheadStatusUI(false);
    renderLetterImagePreview();
    showToast("Removed custom letterhead.", "info");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function saveLetterheadLayout() {
  const cfg = getLetterheadConfigFromUI();
  try {
    const res = await fetch("/api/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ letterhead_config: JSON.stringify(cfg) }),
    });
    if (!res.ok) throw new Error("Failed to save layout");
    showToast("Letterhead margin & font defaults saved!", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

function _formatOfficialDate() {
  const d = new Date();
  const months = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
  ];
  return `${d.getDate()} ${months[d.getMonth()]} ${d.getFullYear()}`;
}

function _buildLetterBlocks(cfg) {
  const blocks = [];

  if (cfg.showDate) {
    // Official right-aligned bold date (e.g., 8 December 2026)
    blocks.push({ text: _formatOfficialDate(), bold: true, align: "right", spaceAfter: 0.45 });
  }

  const recOrg = (document.getElementById("letterRecipientOrg")?.value || "").trim();
  const recName = (document.getElementById("letterRecipientName")?.value || "").trim();
  if (cfg.showRecipient && (recOrg || recName)) {
    if (recOrg) {
      const orgLines = recOrg.split("\n").map((s) => s.trim()).filter(Boolean);
      orgLines.forEach((ln, idx) => {
        blocks.push({
          text: ln,
          bold: true,
          align: "left",
          spaceAfter: idx === orgLines.length - 1 ? 0.4 : 0.25,
        });
      });
    }
    if (recName) {
      const sal = recName.endsWith(",") ? recName : `${recName},`;
      blocks.push({ text: sal, bold: false, align: "left", spaceAfter: 1.0 });
    }
  }

  const subject = (document.getElementById("draftSubject")?.value || "").trim();
  if (cfg.showSubject && subject) {
    // Centered, ALL CAPS, Bold, Underlined heading
    blocks.push({
      text: subject.toUpperCase(),
      bold: true,
      underline: true,
      align: "center",
      sizeMult: 1.04,
      spaceAfter: 0.75,
    });
  }

  const body = (document.getElementById("draftBody")?.value || "").trim();
  const homeLabel = CURRENT_PROFILE.home_name || "Our Children's Home";
  const bodyToRender =
    body ||
    `On behalf of the Management, Staff, and Beneficiaries of ${homeLabel}, your drafted letter will appear right here on your official letterhead.\n\nUse the expandable bar at the bottom to adjust width, top/bottom margins, and font size while watching the live preview.`;

  const paragraphs = bodyToRender.split(/\n\s*\n/);
  paragraphs.forEach((p, idx) => {
    const lines = p.split("\n");
    lines.forEach((ln, lIdx) => {
      const cleaned = ln.trim();
      if (!cleaned) return;
      const isLastLineInPara = lIdx === lines.length - 1;
      blocks.push({
        text: cleaned,
        richInline: true,
        bold: false,
        align: "left",
        spaceAfter: isLastLineInPara ? (idx === paragraphs.length - 1 ? 0.6 : 0.55) : 0.15,
      });
    });
  });

  if (cfg.showTypedSig && CURRENT_PROFILE.founder_name) {
    const lowerTail = bodyToRender.toLowerCase().slice(-220);
    if (!lowerTail.includes(CURRENT_PROFILE.founder_name.toLowerCase())) {
      blocks.push({
        text: CURRENT_PROFILE.sign_off || "Best regards,",
        bold: false,
        align: "left",
        spaceAfter: 1.2,
      });
      blocks.push({ text: CURRENT_PROFILE.founder_name, bold: true, align: "left", spaceAfter: 0.12 });
      if (CURRENT_PROFILE.founder_title) {
        blocks.push({ text: CURRENT_PROFILE.founder_title, bold: true, align: "left", spaceAfter: 0.12 });
      }
      if (CURRENT_PROFILE.home_name) {
        blocks.push({ text: CURRENT_PROFILE.home_name, bold: true, align: "left", spaceAfter: 0.1 });
      }
    }
  }

  return blocks;
}

function _parseInlineBoldWords(text, defaultBold) {
  // Turns "bless **Your Excellency** abundantly" into [{word, bold}, ...]
  const tokens = [];
  const parts = String(text || "").split(/(\*\*.*?\*\*)/g);
  for (const part of parts) {
    if (!part) continue;
    const isBold = defaultBold || (part.startsWith("**") && part.endsWith("**") && part.length > 4);
    const clean = part.startsWith("**") && part.endsWith("**") && part.length > 4 ? part.slice(2, -2) : part;
    const words = clean.split(/\s+/).filter(Boolean);
    for (const w of words) {
      tokens.push({ word: w, bold: isBold });
    }
  }
  return tokens;
}

function _wrapRichTokens(ctx, tokens, maxWidth, fontSize, fontFamily) {
  const lines = [];
  let current = [];
  let currentW = 0;

  const measureToken = (tok, hasPrefixSpace) => {
    ctx.font = `${tok.bold ? "bold " : ""}${fontSize}px ${fontFamily}`;
    return ctx.measureText((hasPrefixSpace ? " " : "") + tok.word).width;
  };

  for (const tok of tokens) {
    const hasSpace = current.length > 0;
    const w = measureToken(tok, hasSpace);
    if (current.length > 0 && currentW + w > maxWidth) {
      lines.push({ tokens: current, width: currentW });
      current = [tok];
      currentW = measureToken(tok, false);
    } else {
      current.push(tok);
      currentW += w;
    }
  }
  if (current.length > 0) {
    lines.push({ tokens: current, width: currentW });
  }
  return lines;
}

function _layoutLetterBlocks(ctx, blocks, maxWidth, baseFontSize, lineHeight, fontFamily) {
  const rendered = [];
  let totalHeight = 0;

  for (const b of blocks) {
    const fSize = Math.round(baseFontSize * (b.sizeMult || 1));
    const tokens = _parseInlineBoldWords(b.text, Boolean(b.bold));
    const lines = _wrapRichTokens(ctx, tokens, maxWidth, fSize, fontFamily);
    const step = fSize * lineHeight;
    for (const lineObj of lines) {
      rendered.push({
        tokens: lineObj.tokens,
        lineWidth: lineObj.width,
        fontSize: fSize,
        fontFamily,
        align: b.align || "left",
        underline: Boolean(b.underline),
        yOffset: totalHeight + fSize,
      });
      totalHeight += step;
    }
    totalHeight += fSize * (b.spaceAfter || 0);
  }
  return { rendered, totalHeight };
}

function renderLetterToCanvas(canvas, showGuide) {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const cfg = getLetterheadConfigFromUI();

  // Keep high crisp resolution (at least 1240px wide for sharp WhatsApp readability)
  let width = 1240;
  let height = 1754;
  if (LETTERHEAD_IMG && LETTERHEAD_IMG.naturalWidth > 0) {
    const natW = LETTERHEAD_IMG.naturalWidth;
    const natH = LETTERHEAD_IMG.naturalHeight;
    if (natW < 1200) {
      const scale = 1240 / natW;
      width = Math.round(natW * scale);
      height = Math.round(natH * scale);
    } else {
      width = natW;
      height = natH;
    }
  }

  canvas.width = width;
  canvas.height = height;

  // Background
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, width, height);

  if (LETTERHEAD_IMG && LETTERHEAD_IMG.naturalWidth > 0) {
    ctx.drawImage(LETTERHEAD_IMG, 0, 0, width, height);
  } else {
    // Clean built-in default letterhead
    const homeName = (CURRENT_PROFILE.home_name || "OUR CHILDREN'S HOME").toUpperCase();
    const contact = [CURRENT_PROFILE.address, CURRENT_PROFILE.phone, CURRENT_PROFILE.email]
      .filter(Boolean)
      .join("  |  ");

    ctx.fillStyle = "#1e4e5f";
    ctx.fillRect(0, 0, width, 20);
    ctx.textAlign = "center";
    ctx.font = `bold 44px ${cfg.fontFamily}`;
    ctx.fillText(homeName, width / 2, 118);

    if (contact) {
      ctx.fillStyle = "#4b5563";
      ctx.font = `22px 'Segoe UI', Arial, sans-serif`;
      ctx.fillText(contact, width / 2, 160);
    }

    ctx.strokeStyle = "#cbd5e1";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(width * 0.08, 195);
    ctx.lineTo(width * 0.92, 195);
    ctx.stroke();

    ctx.fillStyle = "#1e4e5f";
    ctx.fillRect(0, height - 16, width, 16);
  }

  // Safe text bounding box
  const boxX = Math.round(width * (cfg.left / 100));
  const boxY = Math.round(height * (cfg.top / 100));
  const boxW = Math.max(100, Math.round(width * (cfg.boxWidth / 100)));
  const boxH = Math.max(100, Math.round(height * (1 - (cfg.top + cfg.bottom) / 100)));

  // Scale font proportionally to 1240px reference width
  const widthScale = width / 1240;
  let fontSize = Math.max(12, Math.round(cfg.fontSize * widthScale));
  const minFontSize = Math.max(11, Math.round(13 * widthScale));

  const blocks = _buildLetterBlocks(cfg);
  let layout = _layoutLetterBlocks(ctx, blocks, boxW, fontSize, cfg.lineHeight, cfg.fontFamily);

  if (cfg.autoFit) {
    while (layout.totalHeight > boxH && fontSize > minFontSize) {
      fontSize -= 1;
      layout = _layoutLetterBlocks(ctx, blocks, boxW, fontSize, cfg.lineHeight, cfg.fontFamily);
    }
  }

  // Draw margin guide box ONLY in live preview (never on downloaded image)
  if (showGuide) {
    ctx.save();
    ctx.strokeStyle = "rgba(30, 78, 95, 0.45)";
    ctx.setLineDash([10, 8]);
    ctx.lineWidth = 2;
    ctx.strokeRect(boxX, boxY, boxW, boxH);
    ctx.restore();
  }

  // Draw rich text lines (supporting left/right/center alignment, bold spans, and underline)
  ctx.save();
  ctx.textAlign = "left";
  ctx.fillStyle = cfg.textColor;
  ctx.strokeStyle = cfg.textColor;
  for (const item of layout.rendered) {
    const drawY = boxY + item.yOffset;
    if (drawY > boxY + boxH + fontSize * 0.4) break;

    let startX = boxX;
    if (item.align === "right") {
      startX = boxX + boxW - item.lineWidth;
    } else if (item.align === "center") {
      startX = boxX + (boxW - item.lineWidth) / 2;
    }

    let cursorX = startX;
    item.tokens.forEach((tok, idx) => {
      ctx.font = `${tok.bold ? "bold " : ""}${item.fontSize}px ${item.fontFamily}`;
      const piece = (idx > 0 ? " " : "") + tok.word;
      ctx.fillText(piece, cursorX, drawY);
      cursorX += ctx.measureText(piece).width;
    });

    if (item.underline) {
      ctx.lineWidth = Math.max(1.8, item.fontSize * 0.065);
      ctx.beginPath();
      ctx.moveTo(startX, drawY + Math.max(3, item.fontSize * 0.14));
      ctx.lineTo(startX + item.lineWidth, drawY + Math.max(3, item.fontSize * 0.14));
      ctx.stroke();
    }
  }
  ctx.restore();
}

function renderLetterImagePreview() {
  const canvas = document.getElementById("letterPreviewCanvas");
  const showGuide = Boolean(document.getElementById("cfgShowGuide")?.checked);
  renderLetterToCanvas(canvas, showGuide);
}

function _buildA4PdfFromJpegBytes(jpegBytes, imgW, imgH) {
  // Builds a valid, crisp single-page A4 PDF (595.28 x 841.89 pt) containing the letterhead JPEG
  const pageW = 595.28;
  const pageH = 841.89;
  const scale = Math.min(pageW / imgW, pageH / imgH);
  const drawW = (imgW * scale).toFixed(2);
  const drawH = (imgH * scale).toFixed(2);
  const offsetX = ((pageW - imgW * scale) / 2).toFixed(2);
  const offsetY = ((pageH - imgH * scale) / 2).toFixed(2);

  const enc = new TextEncoder();
  const parts = [];
  const offsets = [0];
  let bytePos = 0;

  const pushStr = (s) => {
    const b = enc.encode(s);
    parts.push(b);
    bytePos += b.length;
  };
  const pushBytes = (b) => {
    parts.push(b);
    bytePos += b.length;
  };

  pushStr("%PDF-1.4\n%\xFF\xFF\xFF\xFF\n");

  // 1: Catalog
  offsets.push(bytePos);
  pushStr("1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n");

  // 2: Pages
  offsets.push(bytePos);
  pushStr("2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n");

  // 3: Page
  offsets.push(bytePos);
  pushStr(
    `3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pageW} ${pageH}] ` +
      `/Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>\nendobj\n`
  );

  // 4: Image XObject (JPEG)
  offsets.push(bytePos);
  pushStr(
    `4 0 obj\n<< /Type /XObject /Subtype /Image /Width ${imgW} /Height ${imgH} ` +
      `/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpegBytes.length} >>\nstream\n`
  );
  pushBytes(jpegBytes);
  pushStr("\nendstream\nendobj\n");

  // 5: Page Content Stream
  const streamContent = `q\n${drawW} 0 0 ${drawH} ${offsetX} ${offsetY} cm\n/Im0 Do\nQ\n`;
  offsets.push(bytePos);
  pushStr(`5 0 obj\n<< /Length ${streamContent.length} >>\nstream\n${streamContent}endstream\nendobj\n`);

  // Cross-reference table
  const xrefPos = bytePos;
  pushStr(`xref\n0 ${offsets.length}\n`);
  pushStr("0000000000 65535 f \n");
  for (let i = 1; i < offsets.length; i++) {
    pushStr(String(offsets[i]).padStart(10, "0") + " 00000 n \n");
  }
  pushStr(
    `trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${xrefPos}\n%%EOF`
  );

  return new Blob(parts, { type: "application/pdf" });
}

function downloadLetterPdf() {
  const body = (document.getElementById("draftBody")?.value || "").trim();
  if (!body) {
    showToast("Draft or type a letter first before downloading the PDF.", "error");
    return;
  }
  const offscreen = document.createElement("canvas");
  renderLetterToCanvas(offscreen, false);

  const dataUrl = offscreen.toDataURL("image/jpeg", 0.94);
  const b64 = dataUrl.split(",")[1];
  const binStr = atob(b64);
  const jpegBytes = new Uint8Array(binStr.length);
  for (let i = 0; i < binStr.length; i++) {
    jpegBytes[i] = binStr.charCodeAt(i);
  }

  const pdfBlob = _buildA4PdfFromJpegBytes(jpegBytes, offscreen.width, offscreen.height);
  const recipientSlug = (document.getElementById("letterRecipientName")?.value || CURRENT_LETTER_TYPE)
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_|_$/g, "")
    .slice(0, 32);

  const url = URL.createObjectURL(pdfBlob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${recipientSlug || "letter"}_${todayISO()}.pdf`;
  a.click();
  URL.revokeObjectURL(url);
  showToast("Downloaded official A4 letterhead PDF (.pdf)!", "success");
}

function downloadLetterImage(format = "png") {
  const body = (document.getElementById("draftBody")?.value || "").trim();
  if (!body) {
    showToast("Draft or type a letter first before downloading the image.", "error");
    return;
  }
  const offscreen = document.createElement("canvas");
  // Always render WITHOUT the dashed preview guide!
  renderLetterToCanvas(offscreen, false);

  const mime = format === "jpeg" ? "image/jpeg" : "image/png";
  const ext = format === "jpeg" ? "jpg" : "png";
  const recipientSlug = (document.getElementById("letterRecipientName")?.value || CURRENT_LETTER_TYPE)
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_|_$/g, "")
    .slice(0, 32);

  offscreen.toBlob(
    (blob) => {
      if (!blob) {
        showToast("Could not generate image.", "error");
        return;
      }
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${recipientSlug || "letter"}_${todayISO()}.${ext}`;
      a.click();
      URL.revokeObjectURL(url);
      showToast(`Downloaded crisp WhatsApp image (.${ext})!`, "success");
    },
    mime,
    0.94
  );
}

async function deleteSavedLetter(id) {
  if (!confirm("Delete this saved letter?")) return;
  await fetch(`/api/letters/${id}`, { method: "DELETE" });
  loadLettersHistory();
}

// --- Tab 4: Profile & Samples ---

function fillProfileForm(p) {
  document.getElementById("profHomeName").value = p.home_name || "";
  document.getElementById("profKidsCount").value = p.kids_count || "230+";
  document.getElementById("profFounderName").value = p.founder_name || "";
  document.getElementById("profFounderTitle").value = p.founder_title || "";
  document.getElementById("profPhone").value = p.phone || "";
  document.getElementById("profEmail").value = p.email || "";
  document.getElementById("profAddress").value = p.address || "";
  document.getElementById("profMission").value = p.mission || "";
  document.getElementById("profSignOff").value = p.sign_off || "";
  document.getElementById("profOllamaUrl").value = p.ollama_url || "http://localhost:11434";
  document.getElementById("profOllamaModel").value = p.ollama_model || "qwen2.5:3b";
  document.getElementById("profWhisperModel").value = p.whisper_model || "base";

  const pinHint = document.getElementById("pinStatusHint");
  const removePinBtn = document.getElementById("removePinBtn");
  if (pinHint && removePinBtn) {
    if (p.pin_enabled) {
      pinHint.textContent = "PIN Lock is ACTIVE. Phones stay signed in for 90 days after entering the PIN once.";
      removePinBtn.style.display = "inline-flex";
    } else {
      pinHint.textContent = "No PIN set yet. Set a 4–8 digit PIN so only you and your uncle can open the app over a tunnel.";
      removePinBtn.style.display = "none";
    }
  }
}

async function updateAccessPin(clearPin) {
  const input = document.getElementById("newPinInput");
  const newPin = clearPin ? "" : (input.value || "").trim();
  if (!clearPin && newPin.length < 4) {
    showToast("Please enter a PIN of at least 4 characters/digits.", "error");
    return;
  }
  try {
    const res = await fetch("/api/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ new_access_pin: newPin }),
    });
    if (!res.ok) throw new Error("Failed to update PIN");
    input.value = "";
    showToast(clearPin ? "PIN lock removed." : "Private PIN lock saved!", "success");
    refreshStatus();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function checkAuthAndBoot() {
  try {
    const res = await fetchWithTimeout("/api/auth/status", {}, 8000);
    const auth = await res.json();
    const overlay = document.getElementById("pinOverlay");
    const titleEl = document.getElementById("pinHomeTitle");
    if (titleEl && auth.home_name) titleEl.textContent = auth.home_name;

    if (auth.pin_enabled && !auth.authenticated) {
      overlay.classList.add("visible");
      document.getElementById("pinUnlockInput")?.focus();
      return false;
    }
    overlay.classList.remove("visible");
    return true;
  } catch (err) {
    console.error("Auth check failed:", err);
    return true;
  }
}

async function submitPinUnlock() {
  const pin = (document.getElementById("pinUnlockInput")?.value || "").trim();
  const errEl = document.getElementById("pinErrorMsg");
  errEl.textContent = "";
  if (!pin) {
    errEl.textContent = "Please enter your PIN.";
    return;
  }
  try {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin }),
    });
    const data = await res.json();
    if (!res.ok) {
      errEl.textContent = data.detail || "Incorrect PIN.";
      return;
    }
    document.getElementById("pinUnlockInput").value = "";
    document.getElementById("pinOverlay").classList.remove("visible");
    refreshStatus();
    showToast("Unlocked!", "success");
  } catch (err) {
    errEl.textContent = "Could not reach server.";
  }
}

// --- PWA Registration & Install Prompt ---

window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  DEFERRED_PWA_PROMPT = e;
  const btn = document.getElementById("installPwaBtn");
  if (btn) btn.style.display = "inline-flex";
});

async function installPwaApp() {
  if (!DEFERRED_PWA_PROMPT) return;
  DEFERRED_PWA_PROMPT.prompt();
  await DEFERRED_PWA_PROMPT.userChoice;
  DEFERRED_PWA_PROMPT = null;
  const btn = document.getElementById("installPwaBtn");
  if (btn) btn.style.display = "none";
}

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}

async function saveProfile() {
  const payload = {
    home_name: document.getElementById("profHomeName").value,
    kids_count: document.getElementById("profKidsCount").value,
    founder_name: document.getElementById("profFounderName").value,
    founder_title: document.getElementById("profFounderTitle").value,
    phone: document.getElementById("profPhone").value,
    email: document.getElementById("profEmail").value,
    address: document.getElementById("profAddress").value,
    mission: document.getElementById("profMission").value,
    sign_off: document.getElementById("profSignOff").value,
    ollama_url: document.getElementById("profOllamaUrl").value,
    ollama_model: document.getElementById("profOllamaModel").value,
    whisper_model: document.getElementById("profWhisperModel").value,
  };
  try {
    const res = await fetch("/api/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error("Failed to save settings");
    showToast("Profile & settings saved!", "success");
    refreshStatus();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function loadSamples() {
  try {
    const res = await fetch("/api/letter-samples");
    const data = await res.json();
    const list = document.getElementById("samplesList");
    const samples = data.samples || [];
    if (samples.length === 0) {
      list.innerHTML = '<div class="empty-state">No style samples saved yet. Add 2–3 past letters to match your uncle\'s voice!</div>';
      return;
    }
    list.innerHTML = samples
      .map(
        (s) => `
      <div class="record-card">
        <div class="record-header">
          <div>
            <div class="record-title">${escapeHtml(s.title)}</div>
            <span class="badge">${escapeHtml(s.letter_type)}</span>
          </div>
          <button type="button" class="btn btn-danger-outline btn-sm" onclick="deleteSample(${s.id})">Delete</button>
        </div>
        <div class="record-meta" style="white-space:pre-wrap; max-height:110px; overflow:hidden;">${escapeHtml(s.content)}</div>
      </div>
    `
      )
      .join("");
  } catch (err) {
    console.error(err);
  }
}

async function addSampleLetter() {
  const title = document.getElementById("sampleTitle").value.trim();
  const content = document.getElementById("sampleContent").value.trim();
  const letter_type = document.getElementById("sampleType").value;
  if (!title || !content) {
    showToast("Please provide a title and paste the sample letter text.", "error");
    return;
  }
  try {
    const res = await fetch("/api/letter-samples", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ letter_type, title, content }),
    });
    if (!res.ok) throw new Error("Could not save sample");
    document.getElementById("sampleTitle").value = "";
    document.getElementById("sampleContent").value = "";
    showToast("Style sample saved!", "success");
    loadSamples();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function deleteSample(id) {
  await fetch(`/api/letter-samples/${id}`, { method: "DELETE" });
  loadSamples();
}

async function restoreBackupZip(input) {
  if (!input.files || !input.files[0]) return;
  if (!confirm("Restore from this backup ZIP? Your current data will first be auto-saved in data/backups/ before restoring.")) {
    input.value = "";
    return;
  }
  const fd = new FormData();
  fd.append("backup", input.files[0]);
  try {
    const res = await fetch("/api/backup/restore", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Restore failed");
    showToast("Backup restored cleanly! Reloading your records...", "success");
    await refreshStatus();
    loadSamples();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    input.value = "";
  }
}

// --- Optional Cloud Backup & Restore (Neon PostgreSQL) ---

function updateCloudStatusUI(cfg) {
  const hint = document.getElementById("cloudStatusHint");
  if (!hint) return;
  if (cfg && cfg.configured) {
    const last = cfg.last_sync_at ? ` Last sync: ${cfg.last_sync_at} (${cfg.last_sync_status || "OK"}).` : " Ready to sync whenever you are online.";
    hint.textContent = `Neon configured (${cfg.masked_url}).${last} Everything still runs 100% offline!`;
  } else {
    hint.textContent = "Optional — paste your Neon PostgreSQL URL to enable one-click cloud safety backups. Everything still runs 100% offline!";
  }
}

async function saveNeonUrl() {
  const input = document.getElementById("neonUrlInput");
  const url = (input.value || "").trim();
  if (!url) {
    showToast("Paste your Neon postgresql:// URL first.", "error");
    return;
  }
  try {
    const res = await fetch("/api/cloud/config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ neon_url: url }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not save Neon URL");
    input.value = "";
    updateCloudStatusUI(data);
    showToast("Neon URL saved locally (protected by .gitignore)!", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function testNeonConnection() {
  const url = (document.getElementById("neonUrlInput")?.value || "").trim();
  try {
    const res = await fetch("/api/cloud/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ neon_url: url }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Connection failed");
    showToast(`Neon connected! (${data.snapshots_count} cloud backups stored)`, "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function backupToNeon() {
  const btn = document.getElementById("cloudBackupBtn");
  btn.disabled = true;
  btn.textContent = "Syncing Local + Neon...";
  startProgress("Saving local backup & uploading snapshot to Neon Cloud...", 8);
  try {
    const res = await fetch("/api/cloud/backup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ note: "Manual backup from Home Helper" }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Cloud backup failed");
    updateCloudStatusUI(data.cloud_backup);
    finishProgress("Backup saved locally & synced to Neon!");
    showToast(
      `Saved locally & synced to Neon! (Snapshot #${data.snapshot_id}, ${Math.round(data.size_bytes / 1024)} KB)`,
      "success"
    );
    loadNeonSnapshots();
  } catch (err) {
    finishProgress("", true);
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Backup Locally & to Neon Cloud";
  }
}

async function loadNeonSnapshots() {
  const list = document.getElementById("cloudSnapshotsList");
  list.innerHTML = '<div class="hint">Checking Neon cloud backups...</div>';
  try {
    const res = await fetch("/api/cloud/snapshots");
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not load snapshots");
    const snaps = data.snapshots || [];
    if (snaps.length === 0) {
      list.innerHTML = '<div class="empty-state">No cloud backups in Neon yet. Click "Backup Locally & to Neon Cloud" above!</div>';
      return;
    }
    list.innerHTML = snaps
      .map(
        (s) => `
      <div class="record-card" style="padding:10px 14px;">
        <div class="record-header" style="margin-bottom:0;">
          <div>
            <div class="record-title">Snapshot #${s.id} — ${escapeHtml(s.home_name)}</div>
            <div class="record-meta">${escapeHtml(s.created_at)} &bull; ${s.donations_count} donations, ${s.letters_count} letters &bull; ${s.size_kb} KB</div>
          </div>
          <button type="button" class="btn btn-outline btn-sm" onclick="restoreFromNeon(${s.id})">Restore Offline</button>
        </div>
      </div>
    `
      )
      .join("");
  } catch (err) {
    list.innerHTML = `<div class="alert alert-warn">${escapeHtml(err.message)}</div>`;
  }
}

async function restoreFromNeon(snapshotId) {
  const label = snapshotId ? `Snapshot #${snapshotId}` : "the latest cloud snapshot";
  if (!confirm(`Download ${label} from Neon and restore it for local offline use? (A safety copy of your current local DB is saved first in data/backups/.)`)) {
    return;
  }
  const btn = document.getElementById("cloudRestoreBtn");
  btn.disabled = true;
  try {
    const res = await fetch("/api/cloud/restore", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ snapshot_id: snapshotId }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Cloud restore failed");
    showToast(`Restored Snapshot #${data.snapshot_id} from Neon! You are ready to work 100% offline.`, "success");
    await refreshStatus();
    loadSamples();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
}

// --- Boot & Auto-Reconnect for Phone PWA ---
document.addEventListener("DOMContentLoaded", async () => {
  clearDonationForm();
  const ok = await checkAuthAndBoot();
  if (ok) refreshStatus();
});

window.addEventListener("online", () => {
  refreshStatus();
});

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") {
    refreshStatus();
  }
});
