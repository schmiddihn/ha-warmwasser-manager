/**
 * Lovelace-Karte des Warmwasser-Managers.
 * Wird von der Integration ausgeliefert und automatisch geladen.
 */
const TAG = "warmwasser-manager-card";
const DEFAULT_ENTITY = "sensor.warmwasser_manager_status";
// Darstellungsbereich des Speichers in °C
const TANK_MIN = 20;
const TANK_MAX = 70;

const isStatusEntity = (state) =>
  state?.attributes?.boost_bedingungen !== undefined &&
  state.attributes.bereitung_aktiv !== undefined;

const number = (value, digits = 0) =>
  value === null || value === undefined
    ? "–"
    : Number(value).toLocaleString("de-DE", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      });

const quantity = (value, unit) => {
  if (value === null || value === undefined) return "–";
  if (unit === "W") return `${number(value / 1000, 1)} kW`;
  if (unit === "%") return `${number(value)} %`;
  return `${number(value, 1)} ${unit}`;
};

const clock = (value) => {
  if (!value) return null;
  const date = new Date(value);
  const time = date.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  if (date.toDateString() === new Date().toDateString()) return `heute ${time}`;
  const day = date.toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "numeric" });
  return `${day} ${time}`;
};

const el = (tag, className, ...children) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
};

const icon = (name) => {
  const node = document.createElement("ha-icon");
  node.setAttribute("icon", name);
  return node;
};

const STYLE = `
  ha-card { padding: 16px; height: 100%; box-sizing: border-box; container-type: inline-size; }
  .head { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
  .title { flex: 1; font-size: 16px; font-weight: 500; }
  .chip { display: inline-flex; align-items: center; gap: 4px; padding: 2px 10px 2px 8px;
    border-radius: 12px; font-size: 12px; line-height: 20px;
    background: var(--secondary-background-color); color: var(--primary-text-color); }
  .chip ha-icon { --mdc-icon-size: 16px; color: var(--secondary-text-color); }
  .chip.test { box-shadow: inset 0 0 0 1px var(--warning-color); }
  .chip.test ha-icon { color: var(--warning-color); }
  .main { display: flex; gap: 20px; align-items: center; cursor: pointer; border-radius: 8px; }
  .main:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 4px; }
  .tank { position: relative; flex: none; width: 56px; height: 104px; border-radius: 14px;
    border: 2px solid var(--divider-color); box-sizing: border-box; }
  .fill { position: absolute; inset: auto 3px 3px 3px; border-radius: 8px;
    background: var(--info-color); transition: height .6s; }
  .fill.warm { background: var(--state-climate-heat-color, #ff8100); }
  .mark { position: absolute; left: -2px; right: -8px; border-top: 2px dashed var(--secondary-text-color); }
  .mark.goal { border-top: 2px solid var(--primary-text-color); }
  .text { min-width: 0; }
  .temp { font-size: 32px; line-height: 38px; }
  .status { font-size: 14px; line-height: 20px; overflow-wrap: anywhere; }
  .sub { margin-top: 4px; font-size: 12px; line-height: 18px; color: var(--secondary-text-color); }
  .block { margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--divider-color); }
  .label { font-size: 12px; color: var(--secondary-text-color); margin-bottom: 6px; }
  .label.row { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 12px; }
  .check { display: flex; align-items: center; gap: 8px; font-size: 14px; line-height: 26px; }
  .check ha-icon { --mdc-icon-size: 18px; color: var(--secondary-text-color); }
  .check.ok ha-icon { color: var(--success-color); }
  .check .name { flex: 1; }
  .check .limit { color: var(--secondary-text-color); font-size: 12px; }
  .values { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
  @container (max-width: 300px) { .values { grid-template-columns: repeat(2, 1fr); } }
  .values .label { margin: 0; }
  .values .value { font-size: 14px; line-height: 20px; }
  .error { display: flex; gap: 8px; margin-top: 12px; font-size: 14px; }
  .error ha-icon { flex: none; color: var(--error-color); }
`;

// Erst nach dem Start der Oberfläche auswerten, siehe unten.
const createCard = () => class WarmwasserManagerCard extends HTMLElement {
  static getStubConfig(hass) {
    const entity = Object.keys(hass.states).find(
      (id) => id.startsWith("sensor.") && isStatusEntity(hass.states[id]),
    );
    return { entity: entity ?? DEFAULT_ENTITY };
  }

  static getConfigForm() {
    const labels = {
      entity: "Statussensor",
      title: "Titel",
      show_conditions: "Boost-Bedingungen anzeigen",
      show_values: "PV-Werte anzeigen",
    };
    return {
      schema: [
        {
          name: "entity",
          required: true,
          selector: { entity: { filter: { integration: "warmwasser_manager" } } },
        },
        { name: "title", selector: { text: {} } },
        { name: "show_conditions", default: true, selector: { boolean: {} } },
        { name: "show_values", default: true, selector: { boolean: {} } },
      ],
      computeLabel: (field) => labels[field.name] ?? field.name,
    };
  }

  setConfig(config) {
    this._config = { entity: DEFAULT_ENTITY, show_conditions: true, show_values: true, ...config };
    this._rendered = undefined;
    if (this._hass) this._update();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._config) this._update();
  }

  getCardSize() {
    return this._config?.show_conditions ? 7 : 4;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  _update() {
    const state = this._hass.states[this._config.entity];
    // Home Assistant liefert bei Änderungen neue Zustandsobjekte.
    if (this._rendered !== undefined && this._rendered === (state ?? null)) return;
    this._rendered = state ?? null;

    const card = document.createElement("ha-card");
    if (isStatusEntity(state)) {
      this._render(card, state);
    } else {
      const text = state
        ? `${this._config.entity} liefert gerade keine Daten.`
        : `${this._config.entity} wurde nicht gefunden.`;
      card.append(el("div", "error", icon("mdi:alert-circle-outline"), text));
    }
    const root = this.shadowRoot ?? this.attachShadow({ mode: "open" });
    const focused = root.activeElement?.classList.contains("main");
    root.replaceChildren(el("style", "", STYLE), card);
    if (focused) root.querySelector(".main")?.focus();
  }

  _render(card, state) {
    const a = state.attributes;
    const winter = a.betriebsmodus === "winter";
    let status = state.state;
    if (a.testbetrieb) {
      status = status.replace(/^Testbetrieb – /, "");
      status = status.charAt(0).toUpperCase() + status.slice(1);
    }

    const head = el("div", "head", el("div", "title", this._config.title || "Warmwasser"));
    if (a.testbetrieb) {
      head.append(el("span", "chip test", icon("mdi:test-tube"), "Testbetrieb: schaltet nichts"));
    }
    if (a.betriebsmodus) {
      head.append(
        el(
          "span",
          "chip",
          icon(winter ? "mdi:snowflake" : "mdi:white-balance-sunny"),
          winter ? "Winter" : "Sommer",
        ),
      );
    }

    const lines = [];
    if (a.aktives_ziel) lines.push(`Ziel ${number(a.aktives_ziel)} °C`);
    else lines.push(`Minimum ${number(a.minimum)} °C`);
    if (a.letzter_start) lines.push(`Letzter Start ${clock(a.letzter_start)}`);

    const main = el(
      "div",
      "main",
      this._tank(a),
      el(
        "div",
        "text",
        el("div", "temp", quantity(a.ww_temperatur, "°C")),
        el("div", "status", status),
        el("div", "sub", lines.join(" · ")),
      ),
    );
    main.tabIndex = 0;
    main.setAttribute("role", "button");
    main.addEventListener("click", () => this._moreInfo());
    main.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        this._moreInfo();
      }
    });
    card.append(head, main);

    if (a.letzter_fehler) {
      card.append(el("div", "error", icon("mdi:alert-circle-outline"), a.letzter_fehler));
    }
    // Die Bedingungen enthalten die PV-Werte schon, daher nie beides.
    if (this._config.show_conditions && a.betriebsmodus === "sommer") {
      card.append(this._conditions(a));
    } else if (this._config.show_values) {
      card.append(this._values(a));
    }
  }

  _tank(a) {
    const position = (value) =>
      Math.min(100, Math.max(0, ((value - TANK_MIN) / (TANK_MAX - TANK_MIN)) * 100));
    const tank = el("div", "tank");
    if (a.ww_temperatur !== null) {
      const fill = el("div", a.ww_temperatur >= a.minimum ? "fill warm" : "fill");
      fill.style.height = `calc(${position(a.ww_temperatur)}% - 3px)`;
      tank.append(fill);
    }
    for (const [value, className] of [
      [a.minimum, "mark"],
      [a.aktives_ziel, "mark goal"],
    ]) {
      if (value === null || value === undefined) continue;
      const mark = el("div", className);
      mark.style.bottom = `${position(value)}%`;
      tank.append(mark);
    }
    return tank;
  }

  _conditions(a) {
    const block = el(
      "div",
      "block",
      el(
        "div",
        "label row",
        el("span", "", `Bedingungen für Boost auf ${number(a.boost_ziel)} °C`),
        el("span", "", `Prognose heute ${quantity(a.prognose_heute_kwh, "kWh")}`),
      ),
    );
    for (const check of a.boost_bedingungen) {
      block.append(
        el(
          "div",
          check.erfuellt ? "check ok" : "check",
          icon(check.erfuellt ? "mdi:check-circle" : "mdi:circle-outline"),
          el("span", "name", check.name),
          el("span", "", quantity(check.wert, check.einheit)),
          el("span", "limit", `ab ${quantity(check.schwelle, check.einheit)}`),
        ),
      );
    }
    return block;
  }

  _values(a) {
    const items = [
      ["Erzeugung", quantity(a.pv_erzeugung_w, "W")],
      ["Überschuss", quantity(a.pv_ueberschuss_w, "W")],
      ["PV-Speicher", quantity(a.pv_speicher_soc, "%")],
      ["Prognose", quantity(a.prognose_heute_kwh, "kWh")],
    ];
    return el(
      "div",
      "block values",
      ...items.map(([label, value]) =>
        el("div", "", el("div", "label", label), el("div", "value", value)),
      ),
    );
  }

  _moreInfo() {
    this.dispatchEvent(
      new CustomEvent("hass-more-info", {
        bubbles: true,
        composed: true,
        detail: { entityId: this._config.entity },
      }),
    );
  }
};

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === TAG)) {
  window.customCards.push({
    type: TAG,
    name: "Warmwasser-Manager",
    description: "Speichertemperatur, Status und Boost-Bedingungen",
    preview: true,
  });
}

// Home Assistant ersetzt beim Start window.customElements und HTMLElement durch
// ein Polyfill. Eine vorher angemeldete Karte ginge dabei verloren. Sobald
// <home-assistant> definiert ist, ist der Austausch abgeschlossen.
customElements.whenDefined("home-assistant").then(() => {
  if (!window.customElements.get(TAG)) {
    window.customElements.define(TAG, createCard());
  }
});
