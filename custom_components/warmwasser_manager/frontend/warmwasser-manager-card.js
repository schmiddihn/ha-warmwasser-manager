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
  state?.attributes?.logikplan !== undefined && state.attributes.bereitung_aktiv !== undefined;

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
  .label { font-size: 12px; color: var(--secondary-text-color); }
  [hidden] { display: none !important; }

  .slider { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; font-size: 14px; }
  .slider input { flex: 1; min-width: 0; height: 24px; margin: 0; accent-color: var(--primary-color); }
  .slider output { min-width: 48px; text-align: right; font-weight: 500; }
  .buttons { display: flex; flex-wrap: wrap; gap: 8px; }
  .buttons button { flex: 1 1 auto; white-space: nowrap; display: flex; align-items: center; justify-content: center; gap: 6px;
    min-height: 40px; padding: 4px 12px; border: 1px solid var(--divider-color); border-radius: 20px;
    background: none; color: var(--primary-text-color); font: inherit; font-size: 14px; cursor: pointer; }
  .buttons button.active { border-color: var(--success-color); box-shadow: inset 0 0 0 1px var(--success-color); }
  .buttons button:disabled { opacity: .5; cursor: default; }
  .buttons button:focus-visible, summary:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .buttons ha-icon { --mdc-icon-size: 18px; }
  .hint { margin-top: 8px; font-size: 12px; line-height: 18px; color: var(--secondary-text-color); }

  summary { font-size: 14px; font-weight: 500; cursor: pointer; }
  .plan { display: grid; grid-template-columns: minmax(0, 1fr) 34px; max-width: 640px; margin-top: 12px; }
  .branch + .branch { margin-top: 14px; }
  .branch .name { font-size: 13px; line-height: 20px; font-weight: 500; }
  .and { display: grid; grid-template-columns: minmax(0, 1fr) 28px 14px; }
  .releases { display: grid; }
  .input { display: flex; align-items: center; gap: 8px; min-height: 24px; font-size: 13px; line-height: 16px; }
  .input .text { flex: 1; }
  .input .value { color: var(--secondary-text-color); white-space: nowrap; }
  /* Leitungen: normal in Textfarbe (dunkles Design: weiß), erfüllt grün und dicker */
  .wire { flex: none; align-self: center; width: 16px; height: 2px; background: var(--primary-text-color); }
  .wire.down { justify-self: center; align-self: stretch; width: 2px; height: 16px; }
  .wire.on { background: var(--success-color); height: 4px; }
  .wire.down.on { width: 4px; height: 16px; }
  .box { display: flex; align-items: center; justify-content: center; box-sizing: border-box;
    border: 2px solid var(--primary-text-color); border-radius: 4px; font-size: 13px; font-weight: 500; }
  .box.on { border-color: var(--success-color); color: var(--success-color); }
  .start { grid-column: 1 / -1; min-height: 40px; padding: 4px 12px; font-size: 14px; }
  .start.on { background: var(--success-color); color: var(--text-primary-color, #fff); }

  .values { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
  @container (max-width: 300px) { .values { grid-template-columns: repeat(2, 1fr); } }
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
      show_controls: "Bedienung anzeigen",
      show_logic: "Logikplan anzeigen",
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
        { name: "show_controls", default: true, selector: { boolean: {} } },
        { name: "show_logic", default: true, selector: { boolean: {} } },
        { name: "show_values", default: true, selector: { boolean: {} } },
      ],
      computeLabel: (field) => labels[field.name] ?? field.name,
    };
  }

  setConfig(config) {
    this._config = {
      entity: DEFAULT_ENTITY,
      show_controls: true,
      // Bis 1.4 hieß die Option show_conditions.
      show_logic: config.show_conditions ?? true,
      show_values: true,
      ...config,
    };
    this._rendered = undefined;
    if (this._hass) this._update();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._config) this._update();
  }

  getCardSize() {
    return this._config?.show_logic ? 14 : 5;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  /** Bleibende Elemente, damit Regler, Fokus und Aufklappen Updates überstehen. */
  _build() {
    const parts = {
      head: el("div", "head"),
      main: el("div", "main"),
      error: el("div", "error"),
      controls: this._buildControls(),
      logic: el("details", "block"),
      plan: el("div", "plan"),
      values: el("div", "block"),
    };
    parts.logic.open = true;
    parts.logic.append(el("summary", "", "Logikplan"), parts.plan);

    parts.main.tabIndex = 0;
    parts.main.setAttribute("role", "button");
    parts.main.addEventListener("click", () => this._moreInfo());
    parts.main.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        this._moreInfo();
      }
    });

    const card = document.createElement("ha-card");
    card.append(parts.head, parts.main, parts.error, parts.controls, parts.logic, parts.values);
    this.attachShadow({ mode: "open" }).append(el("style", "", STYLE), card);
    this._parts = parts;
  }

  _update() {
    const state = this._hass.states[this._config.entity];
    // Home Assistant liefert bei Änderungen neue Zustandsobjekte.
    if (this._rendered !== undefined && this._rendered === (state ?? null)) return;
    this._rendered = state ?? null;
    if (!this._parts) this._build();

    const p = this._parts;
    const valid = isStatusEntity(state);
    for (const part of [p.head, p.main, p.controls, p.logic, p.values]) part.hidden = !valid;
    if (!valid) {
      const text = state
        ? `${this._config.entity} liefert gerade keine Daten.`
        : `${this._config.entity} wurde nicht gefunden.`;
      this._showError(text);
      return;
    }

    const a = state.attributes;
    this._renderHead(a);
    this._renderMain(state);
    this._showError(a.letzter_fehler);
    p.controls.hidden = !this._config.show_controls;
    this._updateControls(a);
    p.logic.hidden = !this._config.show_logic || !a.logikplan.zweige.length;
    p.plan.replaceChildren(...this._plan(a));
    p.values.hidden = !this._config.show_values;
    p.values.replaceChildren(...this._values(a));
  }

  _showError(text) {
    this._parts.error.hidden = !text;
    this._parts.error.replaceChildren(icon("mdi:alert-circle-outline"), text ?? "");
  }

  _renderHead(a) {
    const winter = a.betriebsmodus === "winter";
    const head = this._parts.head;
    head.replaceChildren(el("div", "title", this._config.title || "Warmwasser"));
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
  }

  _renderMain(state) {
    const a = state.attributes;
    let status = state.state;
    if (a.testbetrieb) {
      status = status.replace(/^Testbetrieb – /, "");
      status = status.charAt(0).toUpperCase() + status.slice(1);
    }
    const lines = [];
    if (a.aktives_ziel) lines.push(`Ziel ${number(a.aktives_ziel)} °C`);
    else lines.push(`Minimum ${number(a.minimum)} °C`);
    if (a.letzter_start) lines.push(`Letzter Start ${clock(a.letzter_start)}`);
    this._parts.main.replaceChildren(
      this._tank(a),
      el(
        "div",
        "text",
        el("div", "temp", quantity(a.ww_temperatur, "°C")),
        el("div", "status", status),
        el("div", "sub", lines.join(" · ")),
      ),
    );
  }

  // --- Bedienung ---------------------------------------------------------------

  _buildControls() {
    const input = document.createElement("input");
    input.type = "range";
    input.step = "1";
    input.setAttribute("aria-label", "Solltemperatur von Hand");
    const output = document.createElement("output");
    const show = () => {
      output.textContent = `${input.value} °C`;
      this._target = Number(input.value);
    };
    input.addEventListener("input", show);

    const button = (handler) => {
      const node = document.createElement("button");
      node.type = "button";
      node.addEventListener("click", async () => {
        node.disabled = true;
        try {
          await handler();
        } catch (error) {
          // Die Meldung zeigt Home Assistant selbst an.
          console.debug(TAG, error);
        } finally {
          node.disabled = this._locked;
        }
      });
      return node;
    };
    const call = (service, data = {}) =>
      this._hass.callService("warmwasser_manager", service, data);

    const heat = button(() =>
      this._heating
        ? call("stop_hot_water")
        : call("start_hot_water", { temperature: this._target }),
    );
    const circulate = button(() =>
      call(this._circulating ? "stop_circulation" : "start_circulation"),
    );
    const slider = el("label", "slider", "Solltemperatur", input, output);
    const hint = el("div", "hint");
    this._controls = { slider, input, show, heat, circulate, hint };
    return el("div", "block", slider, el("div", "buttons", heat, circulate), hint);
  }

  _updateControls(a) {
    const c = this._controls;
    this._heating = a.bereitung_aktiv;
    this._circulating = a.zirkulation_bis !== null;
    this._locked = a.testbetrieb;

    c.slider.hidden = this._heating;
    c.input.min = "45";
    c.input.max = String(Math.max(65, a.boost_ziel));
    c.input.value = String(this._target ?? a.handziel);
    c.show();

    c.heat.replaceChildren(
      icon(this._heating ? "mdi:stop" : "mdi:fire"),
      this._heating ? "Warmwasser beenden" : "Warmwasser starten",
    );
    c.heat.classList.toggle("active", this._heating);
    c.heat.disabled = this._locked;

    c.circulate.hidden = !a.zirkulation_verfuegbar && !this._circulating;
    c.circulate.replaceChildren(
      icon("mdi:sync"),
      this._circulating ? "Zirkulation aus" : "Zirkulation an",
    );
    c.circulate.classList.toggle("active", this._circulating);
    c.circulate.disabled = this._locked;

    c.hint.hidden = !this._locked;
    c.hint.textContent = "Im Testbetrieb gesperrt. Ausschalten in den Optionen der Integration.";
  }

  // --- Logikplan ---------------------------------------------------------------

  _plan(a) {
    const { zweige, freigaben } = a.logikplan;
    const on = (ok) => (ok ? " on" : "");
    const input = (condition) =>
      el(
        "div",
        "input",
        el("span", "text", condition.text),
        el("span", "value", condition.wert),
        el("span", `wire${on(condition.erfuellt)}`),
      );
    const branch = (item) =>
      el(
        "div",
        "branch",
        el("div", "name", `${item.name} → ${number(item.ziel)} °C`),
        el(
          "div",
          "and",
          el("div", "", ...item.bedingungen.map(input)),
          el("div", `box${on(item.erfuellt)}`, "&"),
          el("span", `wire${on(item.erfuellt)}`),
        ),
      );

    // Der erste erfüllte Zweig hat Vorrang und bestimmt das Ziel.
    const first = zweige.find((item) => item.erfuellt);
    const released = freigaben.every((item) => item.erfuellt);
    const start = first !== undefined && released;
    let text = "Start";
    if (a.bereitung_aktiv) text = `Läuft bis ${number(a.aktives_ziel)} °C`;
    else if (start) text = `Start auf ${number(first.ziel)} °C`;
    const running = start || a.bereitung_aktiv;

    return [
      el("div", "", ...zweige.map(branch)),
      el("div", `box${on(first)}`, "≥1"),
      el("span"),
      el("span", `wire down${on(first)}`),
      el("div", "releases", ...freigaben.map(input)),
      el("div", `box${on(start)}`, "&"),
      el("span"),
      el("span", `wire down${on(running)}`),
      el("div", `box start${on(running)}`, text),
    ];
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

  _values(a) {
    const items = [
      ["Erzeugung", quantity(a.pv_erzeugung_w, "W")],
      ["Überschuss", quantity(a.pv_ueberschuss_w, "W")],
      ["PV-Speicher", quantity(a.pv_speicher_soc, "%")],
      ["Prognose", quantity(a.prognose_heute_kwh, "kWh")],
    ];
    const grid = el(
      "div",
      "values",
      ...items.map(([label, value]) =>
        el("div", "", el("div", "label", label), el("div", "value", value)),
      ),
    );
    let note = null;
    if (a.abzug_gesperrt) {
      note = "Abzug gesperrt: Der nachrangige Verbraucher hat gerade Vorrang.";
    } else if (a.abzug_w > 0) {
      note = `Nachrangiger Verbraucher (${quantity(a.abzug_w, "W")}) ist nicht mitgerechnet.`;
    }
    return note ? [grid, el("div", "hint", note)] : [grid];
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
    description: "Speichertemperatur, Status, Bedienung und Logikplan",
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
