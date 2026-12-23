/*
 * Carte Lovelace de l'intégration MyEnedis.
 * Fournie et déclarée par l'intégration : aucune installation séparée.
 * Chaque bloc s'active ou se masque depuis l'éditeur de la carte.
 */
const VERSION = "3.2.0";

const DEFAULTS = {
  title: "Électricité",
  show_title: true,
  show_icon: true,
  show_yesterday: true,
  show_cost: true,
  show_trends: true,
  show_history: true,
  history_mode: "kwh",
  show_history_split: false,
  show_periods: true,
  show_split: false,
  show_contract: false,
  show_pdl: false,
  show_ecowatt: false,
  show_tempo: false,
  show_price: false,
  show_status: true,
};

// Libellés de l'éditeur, dans l'ordre d'affichage
const FIELDS = [
  ["entity", "Capteur principal MyEnedis"],
  ["title", "Titre"],
  ["show_title", "Afficher le titre"],
  ["show_icon", "Afficher l'icône du compteur"],
  ["show_yesterday", "Consommation de la dernière journée"],
  ["show_cost", "Coût de la dernière journée"],
  ["show_trends", "Évolutions (veille, semaine, mois, année)"],
  ["show_history", "Historique des 7 derniers jours"],
  ["history_mode", "Historique affiché en"],
  ["show_history_split", "Historique : distinguer heures pleines et creuses"],
  ["show_periods", "Totaux semaine, mois, année"],
  ["show_split", "Répartition heures pleines / creuses"],
  ["show_contract", "Contrat (puissance souscrite, puissance maximale)"],
  ["show_pdl", "Afficher le numéro de PDL"],
  ["show_price", "Prix du kWh"],
  ["show_ecowatt", "Signal EcoWatt"],
  ["show_tempo", "Couleurs Tempo"],
  ["show_status", "Date des données et messages d'erreur"],
  ["ecowatt_entity", "Capteur EcoWatt (détecté automatiquement si vide)"],
  ["tempo_entity", "Capteur Tempo (détecté automatiquement si vide)"],
  ["price_entity", "Capteur de prix (détecté automatiquement si vide)"],
];

const METER_ICON = `<svg viewBox="0 0 60 60" aria-hidden="true">
<rect x="13" y="4" width="34" height="52" rx="6" fill="#a4d233"/>
<rect x="18" y="11" width="24" height="13" rx="2" fill="#1c1c20"/>
<rect x="21" y="15" width="13" height="5" rx="1" fill="#a4d233"/>
<circle cx="24" cy="35" r="3.6" fill="#fff"/><circle cx="36" cy="35" r="3.6" fill="#fff"/>
<rect x="20" y="45" width="20" height="4" rx="2" fill="#7fa821"/></svg>`;

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );

/** Nombre, ou null si la valeur est absente ou marquée indisponible (-1). */
const num = (value) => {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(String(value).replace(",", "."));
  return Number.isFinite(n) && n >= 0 ? n : null;
};

const signed = (value) => {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
};

const fmt = (value, digits = 1) =>
  value === null
    ? "—"
    : value.toLocaleString("fr-FR", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      });

const dayLabel = (iso, long = false) => {
  const date = new Date(`${String(iso).slice(0, 10)}T12:00:00`);
  if (Number.isNaN(date.getTime())) return "";
  return long
    ? date.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" })
    : date.toLocaleDateString("fr-FR", { weekday: "short" }).replace(".", "");
};

class MyEnedisCard extends HTMLElement {
  static getConfigElement() {
    return document.createElement("myenedis-card-editor");
  }

  static getStubConfig(hass) {
    const entity = Object.keys(hass?.states || {}).find(
      (id) =>
        id.startsWith("sensor.myenedis_") &&
        hass.states[id].attributes?.typeCompteur === "consommation"
    );
    return { entity: entity || "" };
  }

  setConfig(config) {
    if (!config || !config.entity) {
      throw new Error("Choisissez le capteur principal MyEnedis (entity).");
    }
    this._config = { ...DEFAULTS, ...config };
    this._signature = null;
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config) return;
    const ids = [this._config.entity, ...Object.values(this._related())];
    const signature = ids.map((id) => hass.states[id]?.last_updated || "").join("|");
    if (signature !== this._signature) {
      this._signature = signature;
      this._render();
    }
  }

  getCardSize() {
    const c = this._config || DEFAULTS;
    return 2 + (c.show_history ? 3 : 0) + (c.show_periods ? 2 : 0) + (c.show_ecowatt ? 1 : 0);
  }

  /** Capteurs associés, déduits du capteur principal s'ils ne sont pas précisés. */
  _related() {
    const c = this._config;
    const match = /^sensor\.myenedis_(\d+)$/.exec(c.entity || "");
    const pdl = match ? match[1] : null;
    return {
      ecowatt: c.ecowatt_entity || (pdl ? `sensor.myenedis_${pdl}_ecowatt` : ""),
      tempo: c.tempo_entity || (pdl ? `sensor.myenedis_${pdl}_tempo` : ""),
      price: c.price_entity || (pdl ? `sensor.myenedis_prix_${pdl}` : ""),
    };
  }

  _render() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const c = this._config;
    const state = this._hass.states[c.entity];
    let body;
    if (!state) {
      body = `<div class="note warn">Capteur introuvable : ${esc(c.entity)}</div>`;
    } else if (["unavailable", "unknown"].includes(state.state)) {
      body = `<div class="note">Données indisponibles pour le moment.</div>`;
    } else {
      const a = state.attributes || {};
      body = [
        this._header(state, a),
        c.show_trends ? this._trends(a) : "",
        c.show_history ? this._history(a) : "",
        c.show_periods ? this._periods(a) : "",
        c.show_split ? this._split(a) : "",
        c.show_contract || c.show_price ? this._contract(a) : "",
        c.show_ecowatt ? this._ecowatt() : "",
        c.show_tempo ? this._tempo() : "",
        c.show_status ? this._status(a) : "",
      ].join("");
    }
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>${body}</ha-card>`;
  }

  _header(state, a) {
    const c = this._config;
    const kwh = num(state.state);
    const cost = num(a.daily_cost);
    const title = c.show_title && c.title ? `<div class="title">${esc(c.title)}</div>` : "";
    const date = a.yesterdayDate ? dayLabel(a.yesterdayDate, true) : "";
    const figures = [
      c.show_yesterday
        ? `<div class="figure"><span class="big">${fmt(kwh)}</span><span class="unit">kWh</span></div>`
        : "",
      c.show_cost && cost !== null
        ? `<div class="figure"><span class="big">${fmt(cost, 2)}</span><span class="unit">€</span></div>`
        : "",
    ].join("");
    return `<div class="header">
      ${c.show_icon ? `<div class="icon">${METER_ICON}</div>` : ""}
      <div class="head-text">${title}${date ? `<div class="sub">${esc(date)}</div>` : ""}</div>
      <div class="figures">${figures}</div>
    </div>`;
  }

  /**
   * L'historique de l'année est-il incomplet ? C'est le cas tant que la
   * passerelle n'a pas chargé les mois passés : hors janvier, le total de
   * l'année ne dépasse alors pas celui du mois en cours.
   */
  _yearIncomplete(a) {
    const year = num(a.current_year);
    const month = num(a.current_month);
    if (year === null || month === null) return false;
    return new Date().getMonth() > 0 && year <= month + 0.001;
  }

  _trends(a) {
    const items = [
      ["veille", a.yesterday_evolution, true],
      ["semaine", a.current_week_evolution, true],
      ["mois", a.monthly_evolution, num(a.last_month) > 0],
      ["année", a.year_evolution, num(a.last_year) > 0 && !this._yearIncomplete(a)],
    ]
      .map(([label, raw, reliable]) => {
        const value = signed(raw);
        // Une évolution à zéro exactement signifie que l'intégration n'a pas
        // pu la calculer, faute de période de comparaison.
        if (value === null || value === 0 || !reliable) return "";
        const cls = value > 0.5 ? "up" : value < -0.5 ? "down" : "flat";
        const arrow = cls === "up" ? "▲" : cls === "down" ? "▼" : "■";
        const text = `${value > 0 ? "+" : ""}${fmt(value, 0)} %`;
        return `<div class="chip ${cls}"><span class="arrow">${arrow}</span>
          <span class="chip-value">${text}</span><span class="chip-label">${label}</span></div>`;
      })
      .join("");
    return items ? `<div class="chips" title="Évolution par rapport à la période précédente">${items}</div>` : "";
  }

  _history(a) {
    const c = this._config;
    const cost = c.history_mode === "cost";
    const days = Array.isArray(a.dailyweek) ? a.dailyweek : [];
    const total = cost ? a.dailyweek_cost : a.daily;
    const hp = cost ? a.dailyweek_costHP : a.dailyweek_HP;
    const hc = cost ? a.dailyweek_costHC : a.dailyweek_HC;
    if (!days.length || !Array.isArray(total)) return "";
    const rows = days
      .map((day, i) => ({
        day,
        total: num(total[i]),
        hp: Array.isArray(hp) ? num(hp[i]) : null,
        hc: Array.isArray(hc) ? num(hc[i]) : null,
      }))
      .reverse(); // du plus ancien au plus récent
    const max = Math.max(...rows.map((r) => r.total ?? 0), 0.001);
    const bars = rows
      .map((r) => {
        if (r.total === null) {
          return `<div class="col"><div class="value muted">—</div>
            <div class="track"><div class="bar missing" title="Donnée indisponible"></div></div>
            <div class="day">${esc(dayLabel(r.day))}</div></div>`;
        }
        const height = Math.max(4, Math.round((r.total / max) * 100));
        const split = c.show_history_split && r.hc !== null && r.hc > 0 && r.hp !== null;
        const inner = split
          ? `<div class="part hc" style="flex:${r.hc}"></div><div class="part hp" style="flex:${r.hp}"></div>`
          : `<div class="part hp" style="flex:1"></div>`;
        return `<div class="col"><div class="value">${fmt(r.total, cost ? 2 : 1)}</div>
          <div class="track"><div class="bar" style="height:${height}%">${inner}</div></div>
          <div class="day">${esc(dayLabel(r.day))}</div></div>`;
      })
      .join("");
    return `<div class="section"><div class="section-title">7 derniers jours
      <span class="muted">(${cost ? "€" : "kWh"})</span></div><div class="bars">${bars}</div></div>`;
  }

  _periods(a) {
    const rows = [
      ["Semaine", a.current_week, a.last_week === undefined ? null : Number(a.last_week) / 1000, "précédente"],
      ["Mois", a.current_month, a.last_month, "précédent"],
      ["Année", a.current_year, a.last_year, "précédente"],
    ]
      .map(([label, current, previous, word]) => {
        const now = num(current);
        const before = num(previous);
        if (now === null && before === null) return "";
        let note = before ? `${word} : ${fmt(before)} kWh` : "";
        if (label === "Année" && this._yearIncomplete(a)) note = "historique incomplet";
        return `<div class="row"><span class="row-label">${label}</span>
          <span class="row-value">${fmt(now)} kWh</span>
          <span class="row-prev muted">${note}</span></div>`;
      })
      .join("");
    return rows ? `<div class="section"><div class="section-title">En cours</div>${rows}</div>` : "";
  }

  _split(a) {
    const hp = num(a.yesterday_HP);
    const hc = num(a.yesterday_HC);
    if (hp === null || hc === null || hp + hc <= 0 || hc <= 0) return "";
    const share = Math.round((hc / (hp + hc)) * 100);
    return `<div class="section"><div class="section-title">Heures pleines et creuses</div>
      <div class="split"><div class="part hc" style="flex:${hc}"></div><div class="part hp" style="flex:${hp}"></div></div>
      <div class="legend"><span><i class="dot hc"></i>Creuses ${fmt(hc)} kWh (${share} %)</span>
      <span><i class="dot hp"></i>Pleines ${fmt(hp)} kWh</span></div></div>`;
  }

  _contract(a) {
    const c = this._config;
    const items = [];
    if (c.show_contract) {
      if (a.subscribed_power) items.push(["Puissance souscrite", esc(a.subscribed_power)]);
      const peak = num(a.yesterdayConsumptionMaxPower);
      if (peak) items.push(["Puissance maximale", `${fmt(peak / 1000, 2)} kVA`]);
      if (c.show_pdl && a.numPDL) items.push(["Point de livraison", esc(a.numPDL)]);
    }
    if (c.show_price) {
      const price = num(this._hass.states[this._related().price]?.state);
      if (price !== null) items.push(["Prix du kWh", `${fmt(price, 4)} €`]);
    }
    if (!items.length) return "";
    return `<div class="section grid">${items
      .map(([k, v]) => `<div class="cell"><div class="muted small">${k}</div><div>${v}</div></div>`)
      .join("")}</div>`;
  }

  _ecowatt() {
    const state = this._hass.states[this._related().ecowatt];
    const forecast = state?.attributes?.forecast;
    if (!forecast || typeof forecast !== "object") return "";
    const cells = Object.entries(forecast)
      .slice(0, 12)
      .map(([hour, level]) => {
        const cls = { 1: "eco1", 2: "eco2", 3: "eco3" }[Number(level)] || "eco0";
        return `<div class="eco ${cls}" title="${esc(hour)}"><span>${esc(String(hour).replace(/\s*h$/, ""))}</span></div>`;
      })
      .join("");
    return cells
      ? `<div class="section"><div class="section-title">EcoWatt <span class="muted">(heures à venir)</span></div>
         <div class="ecowatt">${cells}</div></div>`
      : "";
  }

  _tempo() {
    const state = this._hass.states[this._related().tempo];
    const forecast = state?.attributes?.forecast;
    if (!forecast || typeof forecast !== "object") return "";
    const cls = (value) => {
      const text = String(value).toLowerCase();
      if (text.includes("red") || text.includes("rouge")) return "tempo-r";
      if (text.includes("white") || text.includes("blanc")) return "tempo-w";
      if (text.includes("blue") || text.includes("bleu")) return "tempo-b";
      return "tempo-x";
    };
    const chips = Object.entries(forecast)
      .slice(0, 3)
      .map(([day, value]) => `<div class="tempo ${cls(value)}">${esc(dayLabel(day))}</div>`)
      .join("");
    return chips
      ? `<div class="section"><div class="section-title">Tempo</div><div class="tempos">${chips}</div></div>`
      : "";
  }

  _status(a) {
    if (a.errorLastCall) {
      return `<div class="note warn">${esc(a.errorLastCall)}</div>`;
    }
    if (a.donnees_conservees) {
      return `<div class="note">La journée suivante n'est pas encore publiée par Enedis.</div>`;
    }
    return "";
  }
}

const STYLE = `
:host { display: block; }
ha-card { padding: 16px; color: var(--primary-text-color); overflow: hidden; }
.header { display: flex; align-items: center; gap: 12px; }
.icon { width: 44px; height: 44px; flex: none; }
.icon svg { width: 100%; height: 100%; }
.head-text { flex: 1; min-width: 0; }
.title { font-size: 1.1em; font-weight: 500; }
.sub, .muted { color: var(--secondary-text-color); }
.sub { font-size: 0.85em; }
.small { font-size: 0.8em; }
.figures { display: flex; gap: 18px; align-items: baseline; flex-wrap: wrap; justify-content: flex-end; }
.figure { white-space: nowrap; }
.big { font-size: 2.2em; font-weight: 300; line-height: 1; }
.unit { margin-left: 3px; color: var(--secondary-text-color); }
.chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
.chip { display: flex; align-items: baseline; gap: 5px; padding: 4px 10px; border-radius: 14px;
  background: var(--secondary-background-color, rgba(127,127,127,.12)); font-size: 0.85em; }
.chip-label { color: var(--secondary-text-color); }
.chip .arrow { font-size: 0.7em; }
.chip.up .arrow, .chip.up .chip-value { color: var(--error-color, #db4437); }
.chip.down .arrow, .chip.down .chip-value { color: var(--success-color, #43a047); }
.chip.flat .arrow { color: var(--secondary-text-color); }
.section { margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--divider-color, rgba(127,127,127,.25)); }
.section-title { font-size: 0.85em; font-weight: 500; margin-bottom: 8px; }
.bars { display: flex; gap: 6px; align-items: stretch; }
.col { flex: 1; min-width: 0; text-align: center; }
.value { font-size: 0.75em; height: 1.5em; }
.track { height: 78px; display: flex; align-items: flex-end; justify-content: center; }
.bar { width: 70%; max-width: 34px; border-radius: 4px 4px 0 0; display: flex; flex-direction: column; overflow: hidden; }
.bar.missing { height: 100%; background: repeating-linear-gradient(135deg, transparent 0 5px,
  var(--divider-color, rgba(127,127,127,.3)) 5px 6px); border: 1px dashed var(--divider-color, rgba(127,127,127,.4)); }
.part.hp, .dot.hp { background: var(--primary-color, #03a9f4); }
.part.hc, .dot.hc { background: var(--accent-color, #ff9800); opacity: .75; }
.day { font-size: 0.75em; color: var(--secondary-text-color); margin-top: 4px; text-transform: capitalize; }
.row { display: flex; gap: 10px; align-items: baseline; padding: 3px 0; font-size: 0.9em; }
.row-label { width: 5.2em; color: var(--secondary-text-color); }
.row-value { font-weight: 500; white-space: nowrap; }
.row-prev { margin-left: auto; font-size: 0.85em; text-align: right; }
.split { display: flex; height: 10px; border-radius: 5px; overflow: hidden; }
.legend { display: flex; flex-wrap: wrap; gap: 14px; margin-top: 6px; font-size: 0.8em; color: var(--secondary-text-color); }
.dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 5px; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 10px; }
.ecowatt { display: flex; gap: 3px; }
.eco { flex: 1; height: 22px; border-radius: 3px; font-size: 0.65em; display: flex; align-items: center;
  justify-content: center; color: #fff; background: var(--disabled-color, #9e9e9e); }
.eco1 { background: #2e9e5b; } .eco2 { background: #e08a1e; } .eco3 { background: #d64541; }
.tempos { display: flex; gap: 8px; }
.tempo { padding: 4px 12px; border-radius: 12px; font-size: 0.85em; text-transform: capitalize;
  border: 1px solid var(--divider-color, rgba(127,127,127,.4)); }
.tempo-b { background: #2f6fde; color: #fff; border-color: transparent; }
.tempo-w { background: #f2f2f2; color: #222; }
.tempo-r { background: #d64541; color: #fff; border-color: transparent; }
.note { margin-top: 12px; font-size: 0.82em; color: var(--secondary-text-color); }
.note.warn { color: var(--warning-color, #e08a1e); }
`;

class MyEnedisCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._form) this._form.hass = hass;
  }

  _schema() {
    return FIELDS.map(([name]) => {
      if (name === "entity" || name.endsWith("_entity")) {
        return {
          name,
          selector: { entity: { filter: { integration: "myenedis", domain: "sensor" } } },
        };
      }
      if (name === "title") return { name, selector: { text: {} } };
      if (name === "history_mode") {
        return {
          name,
          selector: {
            select: {
              mode: "dropdown",
              options: [
                { value: "kwh", label: "kWh" },
                { value: "cost", label: "Euros" },
              ],
            },
          },
        };
      }
      return { name, selector: { boolean: {} } };
    });
  }

  _render() {
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (field) =>
        (FIELDS.find(([name]) => name === field.name) || [])[1] || field.name;
      this._form.addEventListener("value-changed", (event) => {
        event.stopPropagation();
        const config = { ...event.detail.value };
        // Les valeurs par défaut ne sont pas écrites dans la configuration
        Object.keys(config).forEach((key) => {
          if (config[key] === "" || config[key] === undefined) delete config[key];
          else if (key in DEFAULTS && config[key] === DEFAULTS[key]) delete config[key];
        });
        this._config = config;
        this.dispatchEvent(
          new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true })
        );
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.schema = this._schema();
    this._form.data = { ...DEFAULTS, ...this._config };
  }
}

if (!customElements.get("myenedis-card")) {
  customElements.define("myenedis-card", MyEnedisCard);
  customElements.define("myenedis-card-editor", MyEnedisCardEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "myenedis-card",
    name: "MyEnedis",
    description: "Consommation électrique du compteur Linky (intégration MyEnedis).",
    preview: true,
  });
  console.info(`%c MyEnedis %c ${VERSION} `, "background:#a4d233;color:#1c1c20", "background:#1c1c20;color:#a4d233");
}
