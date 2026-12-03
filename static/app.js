/* Etikettendrucker – Frontend-Logik */

(() => {
  "use strict";

  const MAX_BESTANDTEILE = 14;
  const PX_PER_MM = 96 / 25.4;

  let CONFIG = null;
  let isTeacher = false;
  let currentTemplates = [];
  let selectedTemplateId = null; // im Editor gerade geladene Vorlage (null = neu)
  let printing = false;

  const $ = (id) => document.getElementById(id);

  async function api(path, options) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      ...options,
    });
    let data = null;
    try { data = await res.json(); } catch (e) { /* ignore */ }
    if (!res.ok) {
      const err = new Error((data && (data.error || data.message)) || "Fehler");
      err.status = res.status;
      err.data = data;
      if (res.status === 403 && isTeacher) handleTeacherExpired();
      throw err;
    }
    return data;
  }

  function showNotice(text) {
    const bar = $("noticeBar");
    if (!text) { bar.classList.add("hidden"); return; }
    bar.textContent = text;
    bar.classList.remove("hidden");
  }

  // Kein Kopieren/Einfuegen/Ziehen in den Eingabefeldern (auch nicht ueber
  // das Kontextmenue oder die Einfuegen-Leiste von Android-Tastaturen).
  function preventClipboard(el) {
    if (el._clipboardBlocked) return;
    el._clipboardBlocked = true;
    ["paste", "copy", "cut", "drop", "dragstart"].forEach((evt) => {
      el.addEventListener(evt, (e) => e.preventDefault());
    });
    el.addEventListener("beforeinput", (e) => {
      if (e.inputType === "insertFromPaste" || e.inputType === "insertFromDrop" ||
          e.inputType === "insertFromPasteAsQuotation") {
        e.preventDefault();
      }
    });
    el.addEventListener("contextmenu", (e) => e.preventDefault());
  }

  // ---------------------------------------------------------------
  // Groesse / Skalierung
  // ---------------------------------------------------------------

  function baseScale() {
    return (CONFIG.layout && CONFIG.layout.scale) || 2.0;
  }

  // Skalierung so waehlen, dass das Etikett in die verfuegbare Breite passt
  // (wichtig auf Tablets im Hochformat), aber nie groesser als vorgesehen.
  function fitScale(availableWidthPx, factor) {
    const labelPx = (CONFIG.label.width_mm || 100) * PX_PER_MM;
    const wanted = baseScale() * (factor || 1);
    if (!availableWidthPx || availableWidthPx <= 0) return wanted;
    return Math.max(0.5, Math.min(wanted, availableWidthPx / labelPx));
  }

  function applyScales() {
    if (!CONFIG) return;
    const root = document.documentElement.style;
    const stage = document.querySelector("#studentView .label-stage");
    const avail = (stage && stage.clientWidth) ? stage.clientWidth - 8 : window.innerWidth - 32;
    root.setProperty("--scale", fitScale(avail));

    const modalW = Math.min(window.innerWidth * 0.92, 900) - 60;
    $("previewStage").style.setProperty("--scale", fitScale(modalW));

    const live = document.querySelector(".live-preview-stage");
    if (live) {
      const w = live.clientWidth ? live.clientWidth - 24 : modalW;
      live.style.setProperty("--scale", fitScale(w, 0.8));
    }
  }

  let dynamicStyleTag = null;

  function injectDynamicStyles() {
    Etikett.applyLabelVars(CONFIG);
    if (!dynamicStyleTag) {
      dynamicStyleTag = document.createElement("style");
      document.head.appendChild(dynamicStyleTag);
    }
    const { width_mm: w, height_mm: h } = CONFIG.label;
    dynamicStyleTag.textContent = `@page { size: ${w}mm ${h}mm; margin: 0; }`;
    applyScales();
  }

  window.addEventListener("resize", () => applyScales());

  function applyStationInfo() {
    const st = CONFIG.station || {};
    const badge = $("stationBadge");
    if (st.name) {
      badge.textContent = st.name;
      badge.classList.remove("hidden");
      document.title = `Etikettendrucker – ${st.name}`;
    }
    $("teacherStationName").textContent = st.name ? `– ${st.name}` : "";
    document.querySelectorAll(".station-name-inline").forEach((el) => {
      el.textContent = st.name ? `„${st.name}“` : "diesen Raum";
    });
    $("printerBox").classList.toggle("hidden", st.print_mode !== "server");
    $("versionText").textContent = CONFIG.version || "unbekannt";
  }

  // ---------------------------------------------------------------
  // Bestandteile-Zeilen (Schueler-Formular, editierbar)
  // ---------------------------------------------------------------

  function makeBestandteilRow(row, locked) {
    const wrap = document.createElement("div");
    wrap.className = "bestandteil-row";

    const mkInput = (cls, value) => {
      const i = document.createElement("input");
      i.type = "text";
      i.className = "f-input " + cls;
      i.autocomplete = "off";
      i.spellcheck = false;
      i.setAttribute("autocorrect", "off");
      i.value = value || "";
      return i;
    };
    const name = mkInput("f-name", row && row.name);
    const menge = mkInput("f-menge", row && row.menge);

    if (locked) {
      [name, menge].forEach((i) => { i.readOnly = true; i.tabIndex = -1; i.classList.add("is-locked"); });
    } else {
      preventClipboard(name);
      preventClipboard(menge);
    }
    wrap.appendChild(name);
    wrap.appendChild(menge);
    return wrap;
  }

  function updateBestandteileScale(listEl) {
    const rows = listEl.querySelectorAll(".bestandteil-row");
    const scale = Etikett.rowScale(CONFIG, rows.length);
    rows.forEach((r) => {
      r.style.fontSize = (Etikett.rowFontPt(CONFIG) * scale).toFixed(2) + "pt";
    });
  }

  // ---------------------------------------------------------------
  // Schueler-Formular: Aufbau & Reset
  // ---------------------------------------------------------------

  function setFieldValueAndLock(inputEl, fieldData) {
    inputEl.value = (fieldData && fieldData.value) || "";
    const locked = !!(fieldData && fieldData.locked);
    inputEl.readOnly = locked;
    if (locked) {
      inputEl.tabIndex = -1;
      inputEl.classList.add("is-locked");
    } else {
      inputEl.tabIndex = 0;
      inputEl.classList.remove("is-locked");
      preventClipboard(inputEl);
    }
  }

  function renderStudentForm(data) {
    const f = data.fields || {};
    setFieldValueAndLock($("f_patientName"), f.patientName);
    setFieldValueAndLock($("f_abgabehinweise"), f.abgabehinweise);
    setFieldValueAndLock($("f_ueberschrift"), f.ueberschrift);
    setFieldValueAndLock($("f_freitextUnten"), f.freitextUnten);

    const list = $("bestandteileList");
    list.innerHTML = "";
    const rows = (data.bestandteile && data.bestandteile.length)
      ? data.bestandteile
      : Array.from({ length: CONFIG.bestandteile_rows_default || 4 }, () => ({ name: "", menge: "", locked: false }));
    rows.forEach((r) => list.appendChild(makeBestandteilRow(r, !!r.locked)));
    updateBestandteileScale(list);

    $("statusText").textContent = data.template_name
      ? `Aktive Vorlage: ${data.template_name}`
      : "Freie Eingabe (keine Vorlage aktiv)";
    applyScales();
  }

  $("addRowBtn").addEventListener("click", () => {
    const list = $("bestandteileList");
    if (list.querySelectorAll(".bestandteil-row").length >= MAX_BESTANDTEILE) return;
    list.appendChild(makeBestandteilRow(null, false));
    updateBestandteileScale(list);
  });

  async function resetStudentForm() {
    // Auch die Raum-Einstellungen neu holen: Hat die Lehrkraft inzwischen
    // die Etikettengroesse umgestellt, gilt sie ab dem naechsten Etikett.
    try {
      const fresh = await api("/api/config");
      if (fresh.active_label_profile_id !== CONFIG.active_label_profile_id) {
        CONFIG = fresh;
        injectDynamicStyles();
      } else {
        CONFIG = fresh;
      }
    } catch (e) { /* alte Einstellungen weiterverwenden */ }
    const data = await api("/api/active-form");
    renderStudentForm(data);
  }

  function collectCurrentLabelData() {
    const bestandteile = Array.from($("bestandteileList").querySelectorAll(".bestandteil-row")).map((row) => {
      const [nameEl, mengeEl] = row.querySelectorAll("input");
      return { name: nameEl.value, menge: mengeEl.value };
    });
    return {
      patientName: $("f_patientName").value,
      abgabehinweise: $("f_abgabehinweise").value,
      ueberschrift: $("f_ueberschrift").value,
      freitextUnten: $("f_freitextUnten").value,
      bestandteile,
    };
  }

  function wrapScaled(labelEl) {
    const wrap = document.createElement("div");
    wrap.className = "label-scale-wrap";
    wrap.appendChild(labelEl);
    return wrap;
  }

  // ---------------------------------------------------------------
  // Druckvorschau & Drucken (Once-and-gone)
  // ---------------------------------------------------------------

  $("openPreviewBtn").addEventListener("click", () => {
    const stage = $("previewStage");
    stage.innerHTML = "";
    stage.appendChild(wrapScaled(Etikett.buildStaticLabel(collectCurrentLabelData(), CONFIG)));
    $("previewModal").classList.remove("hidden");
    applyScales();
  });

  $("cancelPrintBtn").addEventListener("click", () => {
    $("previewModal").classList.add("hidden");
  });

  function showStatus(state, message) {
    // state: "busy" | "ok" | "wait" | "error"
    $("statusModal").classList.remove("hidden");
    $("statusSpinner").classList.toggle("hidden", state !== "busy");
    const icon = $("statusIcon");
    icon.classList.toggle("hidden", state === "busy");
    icon.textContent = state === "ok" ? "✅" : state === "wait" ? "⏳" : "⚠️";
    $("statusMessage").textContent = message;
    $("statusOkBtn").classList.toggle("hidden", state === "busy");
  }

  $("statusOkBtn").addEventListener("click", () => $("statusModal").classList.add("hidden"));

  async function serverPrint(data) {
    showStatus("busy", "Etikett wird gedruckt …");
    try {
      const res = await api("/api/print", { method: "POST", body: JSON.stringify(data) });
      // Once-and-gone: Der Server hat den Auftrag angenommen -> Eingaben weg.
      await resetStudentForm();
      if (res.printed) showStatus("ok", res.message || "Etikett wurde gedruckt.");
      else showStatus("wait", res.message || "Auftrag angenommen.");
    } catch (e) {
      // Nicht gedruckt: Eingaben bleiben erhalten, damit erneut versucht werden kann.
      showStatus("error", (e.data && e.data.message) || "Das Etikett konnte nicht gedruckt werden. Bitte die Lehrkraft informieren.");
    }
  }

  function browserPrint(data) {
    const printArea = $("printArea");
    printArea.innerHTML = "";
    printArea.appendChild(Etikett.buildStaticLabel(data, CONFIG));
    window.print();
  }

  $("confirmPrintBtn").addEventListener("click", async () => {
    if (printing) return;
    printing = true;
    $("confirmPrintBtn").disabled = true;
    try {
      const data = collectCurrentLabelData();
      $("previewModal").classList.add("hidden");
      if (CONFIG.station && CONFIG.station.print_mode === "server") {
        await serverPrint(data);
      } else {
        browserPrint(data);
        // Once-and-gone: Eingaben unmittelbar nach dem Druck loeschen.
        await resetStudentForm();
        $("printArea").innerHTML = "";
      }
    } finally {
      printing = false;
      $("confirmPrintBtn").disabled = false;
    }
  });

  // ---------------------------------------------------------------
  // Login / Logout / Modusumschaltung
  // ---------------------------------------------------------------

  $("lockBtn").addEventListener("click", () => {
    if (isTeacher) return;
    $("passwordInput").value = "";
    $("loginError").classList.add("hidden");
    $("loginModal").classList.remove("hidden");
    $("passwordInput").focus();
  });

  $("cancelLoginBtn").addEventListener("click", () => $("loginModal").classList.add("hidden"));

  async function doLogin() {
    try {
      await api("/api/login", { method: "POST", body: JSON.stringify({ password: $("passwordInput").value }) });
      $("loginModal").classList.add("hidden");
      isTeacher = true;
      showNotice("");
      await enterTeacherView();
    } catch (e) {
      $("loginError").classList.remove("hidden");
    }
  }

  $("submitLoginBtn").addEventListener("click", doLogin);
  $("passwordInput").addEventListener("keydown", (e) => { if (e.key === "Enter") doLogin(); });

  async function leaveTeacherView(notice) {
    isTeacher = false;
    stopIdleTimer();
    $("teacherView").classList.add("hidden");
    $("studentView").classList.remove("hidden");
    showNotice(notice || "");
    await resetStudentForm();
  }

  $("logoutBtn").addEventListener("click", async () => {
    try { await api("/api/logout", { method: "POST" }); } catch (e) { /* egal */ }
    await leaveTeacherView();
  });

  let expiredHandled = false;
  function handleTeacherExpired() {
    if (expiredHandled) return;
    expiredHandled = true;
    leaveTeacherView("Der Lehrpersonen-Modus wurde wegen Inaktivität automatisch beendet.").finally(() => {
      expiredHandled = false;
    });
  }

  // Automatische Abmeldung, wenn im Lehrpersonen-Modus nichts passiert
  // (damit ein vergessener Lehrpersonen-Modus auf einem Schueler-Tablet
  // nicht offen bleibt).
  let idleTimer = null;
  function idleMs() {
    const m = Number(CONFIG.teacher_idle_timeout_minutes);
    return m > 0 ? m * 60 * 1000 : null;
  }
  function resetIdleTimer() {
    if (!isTeacher) return;
    const ms = idleMs();
    if (!ms) return;
    clearTimeout(idleTimer);
    idleTimer = setTimeout(async () => {
      try { await api("/api/logout", { method: "POST" }); } catch (e) { /* egal */ }
      leaveTeacherView("Der Lehrpersonen-Modus wurde wegen Inaktivität automatisch beendet.");
    }, ms);
  }
  function stopIdleTimer() { clearTimeout(idleTimer); idleTimer = null; }
  ["pointerdown", "keydown", "input", "scroll"].forEach((evt) =>
    $("teacherView").addEventListener(evt, resetIdleTimer, { passive: true, capture: true }));

  // ---------------------------------------------------------------
  // Lehrpersonen-Ansicht: Vorlagenverwaltung
  // ---------------------------------------------------------------

  function emptyEditorFields() {
    return {
      patientName: { value: "", locked: false },
      abgabehinweise: { value: "", locked: false },
      ueberschrift: { value: "", locked: false },
      freitextUnten: { value: "", locked: false },
    };
  }

  function loadEditorFields(fields) {
    const f = fields || emptyEditorFields();
    const set = (key, inputId, lockId) => {
      $(inputId).value = (f[key] && f[key].value) || "";
      $(lockId).checked = !!(f[key] && f[key].locked);
    };
    set("patientName", "e_patientName", "l_patientName");
    set("abgabehinweise", "e_abgabehinweise", "l_abgabehinweise");
    set("ueberschrift", "e_ueberschrift", "l_ueberschrift");
    set("freitextUnten", "e_freitextUnten", "l_freitextUnten");
  }

  function readEditorFields() {
    const get = (inputId, lockId) => ({ value: $(inputId).value, locked: $(lockId).checked });
    return {
      patientName: get("e_patientName", "l_patientName"),
      abgabehinweise: get("e_abgabehinweise", "l_abgabehinweise"),
      ueberschrift: get("e_ueberschrift", "l_ueberschrift"),
      freitextUnten: get("e_freitextUnten", "l_freitextUnten"),
    };
  }

  function makeEditorBestandteilRow(row) {
    const wrap = document.createElement("div");
    wrap.className = "bestandteil-row-normal";

    const name = document.createElement("input");
    name.type = "text";
    name.className = "normal-input";
    name.placeholder = "Bezeichnung";
    name.value = (row && row.name) || "";

    const menge = document.createElement("input");
    menge.type = "text";
    menge.className = "normal-input";
    menge.placeholder = "Menge";
    menge.value = (row && row.menge) || "";

    const lock = document.createElement("label");
    lock.className = "lock-toggle-normal";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = !!(row && row.locked);
    lock.appendChild(cb);
    lock.appendChild(document.createTextNode(" gesperrt"));

    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "remove-row-btn";
    removeBtn.textContent = "✕";
    removeBtn.addEventListener("click", () => { wrap.remove(); updateEditorPreview(); });

    wrap.appendChild(name);
    wrap.appendChild(menge);
    wrap.appendChild(lock);
    wrap.appendChild(removeBtn);
    wrap._lockCheckbox = cb;
    return wrap;
  }

  function loadEditorBestandteile(rows) {
    const list = $("editorBestandteileList");
    list.innerHTML = "";
    const data = (rows && rows.length) ? rows : Array.from({ length: CONFIG.bestandteile_rows_default || 4 }, () => ({ name: "", menge: "", locked: false }));
    data.forEach((r) => list.appendChild(makeEditorBestandteilRow(r)));
  }

  $("editorAddRowBtn").addEventListener("click", () => {
    const list = $("editorBestandteileList");
    if (list.querySelectorAll(".bestandteil-row-normal").length >= MAX_BESTANDTEILE) return;
    list.appendChild(makeEditorBestandteilRow(null));
    updateEditorPreview();
  });

  function readEditorBestandteile() {
    return Array.from($("editorBestandteileList").querySelectorAll(".bestandteil-row-normal")).map((row) => {
      const [nameEl, mengeEl] = row.querySelectorAll("input[type=text]");
      const cb = row._lockCheckbox;
      return { name: nameEl.value, menge: mengeEl.value, locked: !!(cb && cb.checked) };
    });
  }

  function updateEditorPreview() {
    const data = {
      patientName: $("e_patientName").value,
      abgabehinweise: $("e_abgabehinweise").value,
      ueberschrift: $("e_ueberschrift").value,
      freitextUnten: $("e_freitextUnten").value,
      bestandteile: readEditorBestandteile(),
    };
    const preview = $("editorPreview");
    preview.innerHTML = "";
    preview.appendChild(wrapScaled(Etikett.buildStaticLabel(data, CONFIG)));
  }

  $("teacherView").addEventListener("input", (e) => {
    if (e.target.closest(".editor-form")) updateEditorPreview();
  });
  $("teacherView").addEventListener("change", (e) => {
    if (e.target.closest(".editor-form")) updateEditorPreview();
  });

  function deselectTemplateList() {
    $("templateList").querySelectorAll("li").forEach((li) => li.classList.remove("selected"));
  }

  function clearEditor() {
    selectedTemplateId = null;
    $("editorTemplateName").value = "";
    loadEditorFields(emptyEditorFields());
    loadEditorBestandteile([]);
    deselectTemplateList();
    updateEditorPreview();
  }

  async function refreshTemplateList() {
    currentTemplates = await api("/api/templates");
    const list = $("templateList");
    list.innerHTML = "";
    currentTemplates.forEach((t) => {
      const li = document.createElement("li");
      li.textContent = t.name;
      li.dataset.id = t.id;
      if (t.id === selectedTemplateId) li.classList.add("selected");
      li.addEventListener("click", () => loadTemplateIntoEditor(t.id));
      list.appendChild(li);
    });

    const select = $("activeTemplateSelect");
    select.innerHTML = "";
    const noneOpt = document.createElement("option");
    noneOpt.value = "";
    noneOpt.textContent = "– keine Vorlage (freie Eingabe) –";
    select.appendChild(noneOpt);
    currentTemplates.forEach((t) => {
      const opt = document.createElement("option");
      opt.value = t.id;
      opt.textContent = t.name;
      select.appendChild(opt);
    });
  }

  async function loadTemplateIntoEditor(id) {
    const t = await api("/api/templates/" + id);
    selectedTemplateId = t.id;
    $("editorTemplateName").value = t.name;
    loadEditorFields(t.fields);
    loadEditorBestandteile(t.bestandteile);
    updateEditorPreview();
    deselectTemplateList();
    const li = $("templateList").querySelector(`li[data-id="${t.id}"]`);
    if (li) li.classList.add("selected");
  }

  $("newTemplateBtn").addEventListener("click", clearEditor);

  $("saveTemplateBtn").addEventListener("click", async () => {
    const name = $("editorTemplateName").value.trim();
    if (!name) { alert("Bitte einen Namen für die Vorlage angeben."); return; }
    const payload = {
      id: selectedTemplateId,
      name,
      fields: readEditorFields(),
      bestandteile: readEditorBestandteile(),
    };
    const saved = await api("/api/templates", { method: "POST", body: JSON.stringify(payload) });
    selectedTemplateId = saved.id;
    await refreshTemplateList();
    await refreshActiveSelectValue();
  });

  $("deleteTemplateBtn").addEventListener("click", async () => {
    if (!selectedTemplateId) { alert("Keine Vorlage ausgewählt."); return; }
    if (!confirm("Diese Vorlage wirklich löschen? Sie verschwindet in allen Räumen.")) return;
    await api("/api/templates/" + selectedTemplateId, { method: "DELETE" });
    clearEditor();
    await refreshTemplateList();
    await refreshActiveSelectValue();
  });

  $("activeTemplateSelect").addEventListener("change", async (e) => {
    const id = e.target.value || null;
    await api("/api/active-template", { method: "POST", body: JSON.stringify({ template_id: id }) });
  });

  async function refreshActiveSelectValue() {
    const state = await api("/api/active-form");
    const select = $("activeTemplateSelect");
    const match = currentTemplates.find((t) => t.name === state.template_name);
    select.value = match ? match.id : "";
  }

  // Etikettengroesse ------------------------------------------------------

  function populateLabelProfileSelect() {
    const select = $("labelProfileSelect");
    select.innerHTML = "";
    (CONFIG.label_profiles || []).forEach((p) => {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.name;
      select.appendChild(opt);
    });
    select.value = CONFIG.active_label_profile_id || "";
  }

  $("labelProfileSelect").addEventListener("change", async (e) => {
    await api("/api/active-label-profile", { method: "POST", body: JSON.stringify({ profile_id: e.target.value }) });
    CONFIG = await api("/api/config");
    injectDynamicStyles();
    updateEditorPreview();
  });

  // Drucker (nur serverseitiger Druck) -------------------------------------

  function setPrinterOut(text, cls) {
    const out = $("printerStatusOut");
    out.textContent = text;
    out.className = "printer-status-out" + (cls ? " " + cls : "");
  }

  $("printerStatusBtn").addEventListener("click", async () => {
    setPrinterOut("Prüfe Drucker …");
    try {
      const s = await api("/api/printer-status");
      const d = s.device || {};
      const q = s.queue || {};
      const lines = [`Drucker ${s.host || "?"}:${s.port}`];
      if (!d.reachable) lines.push(`❌ Nicht erreichbar${d.error ? " (" + d.error + ")" : ""}`);
      else lines.push((d.ok === false ? "⚠️ " : "✅ ") + (d.bay_text || "erreichbar"));
      if (q.error) lines.push("Warteschlange: " + q.error);
      else {
        lines.push(`Warteschlange: ${q.state || "?"}, offene Aufträge: ${q.pending_jobs || 0}`);
        if (q.reason_text) lines.push(q.reason_text);
      }
      setPrinterOut(lines.join("\n"), d.reachable && d.ok !== false && !q.error ? "ok" : "bad");
    } catch (e) {
      setPrinterOut("Fehler: " + e.message, "bad");
    }
  });

  $("testPrintBtn").addEventListener("click", async () => {
    setPrinterOut("Testetikett wird gedruckt …");
    try {
      const r = await api("/api/test-print", { method: "POST" });
      setPrinterOut(r.message || "Gesendet.", r.printed ? "ok" : "");
    } catch (e) {
      setPrinterOut("Fehler: " + ((e.data && e.data.message) || e.message), "bad");
    }
  });

  async function enterTeacherView() {
    CONFIG = await api("/api/config");
    injectDynamicStyles();
    applyStationInfo();
    $("studentView").classList.add("hidden");
    $("teacherView").classList.remove("hidden");
    clearEditor();
    await refreshTemplateList();
    await refreshActiveSelectValue();
    populateLabelProfileSelect();
    setPrinterOut("");
    applyScales();
    updateEditorPreview();
    resetIdleTimer();
  }

  // ---------------------------------------------------------------
  // Start
  // ---------------------------------------------------------------

  async function init() {
    CONFIG = await api("/api/config");
    injectDynamicStyles();
    applyStationInfo();
    $("addressBlock").textContent = (CONFIG.school_address_lines || []).join("\n");
    Etikett.applyLogo($("addressLogo"));
    ["f_patientName", "f_abgabehinweise", "f_ueberschrift", "f_freitextUnten"].forEach((id) => {
      $(id).setAttribute("autocorrect", "off");
    });

    const sess = await api("/api/session");
    isTeacher = !!sess.teacher;
    if (isTeacher) await enterTeacherView();
    else await resetStudentForm();
  }

  init();
})();
