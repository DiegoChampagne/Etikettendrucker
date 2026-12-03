/* Etikett-Darstellung – gemeinsam genutzt von der Bedienoberflaeche
   (static/app.js: Vorschau, Lehrpersonen-Live-Vorschau, Browserdruck) und
   der Druckseite des Servers (templates/render.html), damit Vorschau und
   gedrucktes Etikett garantiert gleich aussehen. */

(function (global) {
  "use strict";

  function baseFontPt(cfg) {
    return (cfg && cfg.layout && cfg.layout.font_pt) || 12;
  }

  // Schriftgroesse der Bestandteil-Zeilen (eigene Einstellung moeglich,
  // weil die Spalte schmaler ist als die linke)
  function rowFontPt(cfg) {
    return (cfg && cfg.layout && cfg.layout.rows_font_pt) || baseFontPt(cfg);
  }

  // Setzt alle groessen-/layoutabhaengigen CSS-Variablen fuer das aktive
  // Etiketten-Profil (siehe static/style.css).
  function applyLabelVars(cfg, el) {
    const target = (el || document.documentElement).style;
    const label = (cfg && cfg.label) || { width_mm: 101.6, height_mm: 152.4 };
    const layout = (cfg && cfg.layout) || {};
    const v = (x, d) => (x === undefined || x === null ? d : x);
    target.setProperty("--label-w", label.width_mm + "mm");
    target.setProperty("--label-h", label.height_mm + "mm");
    target.setProperty("--label-padding", v(layout.padding_mm, 5) + "mm");
    target.setProperty("--label-gap", v(layout.column_gap_mm, 4) + "mm");
    target.setProperty("--field-gap", v(layout.field_gap_mm, 2.5) + "mm");
    target.setProperty("--label-font", v(layout.font_pt, 12) + "pt");
    target.setProperty("--address-font", v(layout.address_font_pt, 8) + "pt");
    target.setProperty("--logo-size", v(layout.logo_mm, 14) + "mm");
    target.setProperty("--menge-col", v(layout.menge_col_mm, 20) + "mm");
    target.setProperty("--besteil-row-gap", v(layout.row_gap_mm, 0.8) + "mm");
    target.setProperty("--add-row-font", v(layout.add_row_font_pt, 8) + "pt");
    // Spaltenverhaeltnis z. B. "60% 40%": als Anteile (fr) umsetzen, damit
    // Spalten + Spaltenabstand nie breiter als das Etikett werden.
    const cols = String(layout.columns || "60% 40%")
      .replace(/(\d+(?:\.\d+)?)\s*%/g, "minmax(0, $1fr)");
    target.setProperty("--label-columns", cols);
  }

  // Schullogo als schwarz-weisses Bild (static/logo.png)
  function applyLogo(el) {
    if (el.querySelector("img")) return el.querySelector("img");
    const img = document.createElement("img");
    img.src = "/static/logo.png";
    img.alt = "";
    el.appendChild(img);
    return img;
  }

  function rowScale(cfg, count) {
    const max = (cfg && cfg.bestandteile_rows_recommended_max) || 6;
    return count > max ? Math.max(0.62, max / count) : 1;
  }

  // Baut das Etikett als reine Anzeige (keine Eingabefelder) auf.
  function buildStaticLabel(data, cfg) {
    const label = document.createElement("div");
    label.className = "label";

    const mk = (cls, text) => {
      const d = document.createElement("div");
      d.className = "f-static " + (cls || "");
      // "85 %" o. ae. nicht zwischen Zahl und Prozentzeichen umbrechen
      d.textContent = (text || "").replace(/(\d) %/g, "$1\u00A0%");
      return d;
    };

    // linke Spalte: Name / Trennlinie / Abgabehinweise / Adresse
    const left = document.createElement("div");
    left.className = "label-left";
    left.appendChild(mk("", data.patientName));
    const divider = document.createElement("div");
    divider.className = "name-divider";
    left.appendChild(divider);
    left.appendChild(mk("grow", data.abgabehinweise));

    const addressRow = document.createElement("div");
    addressRow.className = "address-row";
    const logo = document.createElement("div");
    logo.className = "address-logo";
    applyLogo(logo);
    const addr = document.createElement("div");
    addr.className = "address-block";
    addr.textContent = ((cfg && cfg.school_address_lines) || []).join("\n");
    addressRow.appendChild(logo);
    addressRow.appendChild(addr);
    left.appendChild(addressRow);

    // rechte Spalte: Ueberschrift / Bestandteile+Menge / Freitext
    const right = document.createElement("div");
    right.className = "label-right";
    right.appendChild(mk("f-ueberschrift", data.ueberschrift));

    const list = document.createElement("div");
    list.className = "bestandteile-list is-static";
    const rows = data.bestandteile || [];
    const scale = rowScale(cfg, rows.length);
    rows.forEach((b) => {
      if (!b.name && !b.menge) return;
      const row = document.createElement("div");
      row.className = "bestandteil-row";
      row.style.fontSize = (rowFontPt(cfg) * scale).toFixed(2) + "pt";
      row.appendChild(mk("f-name", b.name));
      row.appendChild(mk("f-menge", b.menge));
      list.appendChild(row);
    });
    right.appendChild(list);
    right.appendChild(mk("grow", data.freitextUnten));

    label.appendChild(left);
    label.appendChild(right);
    return label;
  }

  global.Etikett = { baseFontPt, rowFontPt, applyLabelVars, applyLogo, rowScale, buildStaticLabel };
})(window);
