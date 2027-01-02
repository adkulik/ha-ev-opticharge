/* EV OptiCharge dashboard card. */

// Texts. Hungarian is used for Hungarian, English for every other language.

export const STRINGS = {
  en: {
    title: "EV OptiCharge",
    description: "Phase load, charger limit and charging settings in one place.",
    status_off: "Off",
    status_monitoring: "Following the load",
    status_reducing: "Turning down",
    status_waiting: "Waiting for a car",
    status_paused_overload: "Paused: overload",
    status_paused_target: "Target reached",
    status_paused_surplus: "Waiting for sun",
    status_no_data: "No meter data",
    status_charger_offline: "Charger offline",
    status_other: "Unknown state",
    charging: "Charging",
    charging_at: "Charging at {limit} A",
    limit_only: "The charger's limit is {limit} A.",
    to_target: ", from {soc} % to {target} %.",
    at_level: ", now at {soc} %.",
    idle: "Car connected, not charging.",
    no_car: "No car connected.",
    reducing_phase: "{phase} is {excess} A over the limit, the charger is turned down.",
    reducing: "The charger is turned down.",
    paused_overload: "Paused: the house alone leaves no room for charging.",
    paused_target: "Paused: {target} % reached.",
    paused_target_plain: "Paused: target reached.",
    paused_surplus: "Waiting for sun: {surplus} kW surplus, {needed} kW needed.",
    paused_surplus_assist: "Waiting for sun: {surplus} kW surplus, {needed} kW needed, {assist} kW may come from the grid.",
    paused_surplus_plain: "Waiting for sun. The surplus is not known right now.",
    restart: " Earliest restart: {time}.",
    no_data: "No meter data, the charger is at its minimum ({min} A).",
    no_data_plain: "No meter data, the charger is at its minimum.",
    charger_offline: "The charger cannot be reached, regulation is on hold.",
    off: "Off. The charger stays at its minimum ({min} A).",
    off_plain: "Off. The charger stays at its minimum.",
    house: "house",
    charger: "charger",
    limit: "{limit} A limit",
    dynamic_limit: "Dynamic limit",
    target_chip: "Target: {target} %",
    target_chip_plain: "Charge to target",
    time_window: "Time window",
    surplus_charging: "Solar surplus",
    assist: "From grid",
    assist_label: "Most the grid may add to reach the charger's minimum",
    settings: "Settings",
    target: "Target",
    window: "Window",
    window_start: "Window start",
    window_end: "Window end",
    window_and: "to",
    window_on: "Dynamic limit switches on at {start} and off at {end}.",
    window_off: "The time window is off; you switch dynamic limit yourself.",
    choose_device: "Choose which EV OptiCharge this card shows.",
    no_device: "EV OptiCharge is not set up yet.",
    update_needed: "Update EV OptiCharge to see the phase load here.",
  },
  hu: {
    title: "EV OptiCharge",
    description: "Fázisterhelés, töltőkorlát és töltési beállítások egy helyen.",
    status_off: "Kikapcsolva",
    status_monitoring: "Követi a terhelést",
    status_reducing: "Visszavesz",
    status_waiting: "Autóra vár",
    status_paused_overload: "Szünetel: túlterhelés",
    status_paused_target: "Cél elérve",
    status_paused_surplus: "Napra vár",
    status_no_data: "Nincs mérőadat",
    status_charger_offline: "A töltő nem elérhető",
    status_other: "Ismeretlen állapot",
    charging: "Tölt",
    charging_at: "{limit} A-rel tölt",
    limit_only: "A töltő korlátja {limit} A.",
    to_target: ", {soc} %-ról {target} %-ig.",
    at_level: ", most {soc} %.",
    idle: "Az autó csatlakoztatva, nem tölt.",
    no_car: "Nincs autó csatlakoztatva.",
    reducing_phase: "Az {phase} fázis {excess} A-rel a korlát fölött van, a töltő visszavesz.",
    reducing: "A töltő visszavesz.",
    paused_overload: "Szünetel: a ház fogyasztása mellett nem marad hely a töltésnek.",
    paused_target: "Szünetel: elérte a {target} %-ot.",
    paused_target_plain: "Szünetel: elérte a célt.",
    paused_surplus: "Napra vár: {surplus} kW a többlet, {needed} kW kell.",
    paused_surplus_assist: "Napra vár: {surplus} kW a többlet, {needed} kW kell, ebből {assist} kW jöhet a hálózatból.",
    paused_surplus_plain: "Napra vár. A többlet most nem ismert.",
    restart: " Legkorábbi újraindulás: {time}.",
    no_data: "Nincs mérőadat, a töltő a legkisebb áramon áll ({min} A).",
    no_data_plain: "Nincs mérőadat, a töltő a legkisebb áramon áll.",
    charger_offline: "A töltő nem elérhető, a szabályozás szünetel.",
    off: "Kikapcsolva. A töltő a legkisebb áramon áll ({min} A).",
    off_plain: "Kikapcsolva. A töltő a legkisebb áramon áll.",
    house: "ház",
    charger: "töltő",
    limit: "{limit} A korlát",
    dynamic_limit: "Dinamikus korlátozás",
    target_chip: "Cél: {target} %",
    target_chip_plain: "Töltés a célig",
    time_window: "Időablak",
    surplus_charging: "Napelemes többlet",
    assist: "Hálózatból",
    assist_label: "Legfeljebb ennyit adhat a hálózat a töltő legkisebb áramához",
    settings: "Beállítások",
    target: "Célérték",
    window: "Időablak",
    window_start: "Időablak kezdete",
    window_end: "Időablak vége",
    window_and: "és",
    window_on: "A dinamikus korlátozás {start}-kor bekapcsol, {end}-kor kikapcsol.",
    window_off: "Az időablak ki van kapcsolva, a dinamikus korlátozást kézzel állítod.",
    choose_device: "Válaszd ki, melyik EV OptiCharge-ot mutassa a kártya.",
    no_device: "Az EV OptiCharge még nincs beállítva.",
    update_needed: "Frissítsd az EV OptiCharge-ot, hogy itt látsszon a fázisterhelés.",
  },
};

export function strings(language) {
  return String(language ?? "").toLowerCase().startsWith("hu") ? STRINGS.hu : STRINGS.en;
}

function fill(text, values) {
  return text.replace(/\{(\w+)\}/g, (_match, key) => values[key]);
}

function isNumber(value) {
  return typeof value === "number" && Number.isFinite(value);
}

function show(value) {
  return String(Math.round(value * 10) / 10);
}

// Geometry of one phase rail. The limit sits at 80 % of the rail's width,
// so what is beyond it can be seen; the rail never grows past its end.

const LIMIT_AT = 80;

export function railGeometry(phase, phaseLimit) {
  if (!phase || !isNumber(phase.current) || !isNumber(phaseLimit) || phaseLimit <= 0) {
    return null;
  }
  const house = Math.max(isNumber(phase.house) ? phase.house : phase.current, 0);
  const charger = Math.max(isNumber(phase.charger) ? phase.charger : 0, 0);
  const scale = LIMIT_AT / phaseLimit;
  let housePct = house * scale;
  let chargerPct = charger * scale;
  const sum = housePct + chargerPct;
  if (sum > 100) {
    housePct = (housePct / sum) * 100;
    chargerPct = 100 - housePct;
  }
  const round = (value) => Math.round(value * 10) / 10;
  return {
    housePct: round(housePct),
    chargerPct: round(chargerPct),
    total: round(phase.current),
    over: phase.current > phaseLimit,
  };
}

const TONES = {
  monitoring: "ok",
  paused_target: "ok",
  paused_surplus: "off",
  reducing: "warn",
  waiting: "off",
  paused_overload: "bad",
  no_data: "bad",
  charger_offline: "warn",
  off: "off",
};

export function statusTone(status) {
  return Object.hasOwn(TONES, String(status)) ? TONES[status] : "off";
}

// One sentence on what is happening and why. Parts whose values are missing
// are left out.

// The time of the earliest restart, empty once it is not ahead any more.
export function restartNote(view, t, language, now = Date.now()) {
  const at = Date.parse(view?.restart_at ?? "");
  if (!Number.isFinite(at) || at <= now) {
    return "";
  }
  const options = { hour: "2-digit", minute: "2-digit" };
  let time;
  try {
    time = new Date(at).toLocaleTimeString(language, options);
  } catch {
    time = new Date(at).toLocaleTimeString(undefined, options);
  }
  return fill(t.restart, { time });
}

function surplusSentence(view, settings, t) {
  if (!isNumber(view.surplus_kw) || !isNumber(view.surplus_needed_kw)) {
    return t.paused_surplus_plain;
  }
  const assist = settings?.assist;
  return fill(isNumber(assist) && assist > 0 ? t.paused_surplus_assist : t.paused_surplus, {
    surplus: show(Math.max(view.surplus_kw, 0)),
    needed: show(view.surplus_needed_kw),
    assist: isNumber(assist) ? show(assist) : "",
  });
}

export function sentence(view, settings, t) {
  const status = view?.status;
  const min = view?.charger_min;
  const target = settings?.target;
  if (status === "charger_offline") {
    return t.charger_offline;
  }
  if (status === "off") {
    return isNumber(min) ? fill(t.off, { min: show(min) }) : t.off_plain;
  }
  if (status === "no_data") {
    return isNumber(min) ? fill(t.no_data, { min: show(min) }) : t.no_data_plain;
  }
  if (status === "paused_overload") {
    return t.paused_overload;
  }
  if (status === "paused_surplus") {
    return surplusSentence(view, settings, t);
  }
  if (status === "paused_target") {
    return isNumber(target)
      ? fill(t.paused_target, { target: show(target) })
      : t.paused_target_plain;
  }
  if (view?.connected === false) {
    return t.no_car;
  }
  if (status === "reducing") {
    const limit = view.phase_limit;
    const phases = Array.isArray(view.phases) ? view.phases : [];
    let worst = -1;
    phases.forEach((phase, index) => {
      const over = isNumber(phase?.current) && isNumber(limit) && phase.current > limit;
      if (over && (worst < 0 || phase.current > phases[worst].current)) {
        worst = index;
      }
    });
    if (worst < 0) {
      return t.reducing;
    }
    return fill(t.reducing_phase, {
      phase: `L${worst + 1}`,
      excess: show(phases[worst].current - limit),
    });
  }
  if (status === "waiting") {
    return t.no_car;
  }
  if (view?.charging !== true) {
    if (view?.connected === true) {
      return t.idle;
    }
    // Whether a car charges is not known: say only what is.
    return isNumber(view?.limit) ? fill(t.limit_only, { limit: show(view.limit) }) : "";
  }
  const start = isNumber(view.limit)
    ? fill(t.charging_at, { limit: show(view.limit) })
    : t.charging;
  if (!isNumber(view.soc)) {
    return `${start}.`;
  }
  if (view.has_target && settings?.toTarget && isNumber(target)) {
    return start + fill(t.to_target, { soc: show(view.soc), target: show(target) });
  }
  return start + fill(t.at_level, { soc: show(view.soc) });
}

// Finding the integration's entities. They are matched by what they are
// (platform and translation key), so renaming them changes nothing.

const PLATFORM = "ev_opticharge";
const KEYS = [
  "status",
  "target_current",
  "overload",
  "dynamic_limit",
  "charge_to_target",
  "charge_target",
  "use_window",
  "window_start",
  "window_end",
  "surplus_charging",
  "grid_assist",
];

function ownEntries(hass) {
  return Object.values(hass?.entities ?? {}).filter(
    (entry) => entry?.platform === PLATFORM && KEYS.includes(entry.translation_key),
  );
}

export function findEntities(hass, deviceId) {
  const found = {};
  for (const entry of ownEntries(hass)) {
    if (entry.device_id === deviceId) {
      found[entry.translation_key] = entry.entity_id;
    }
  }
  return found;
}

export function pickDevice(hass, deviceId) {
  const devices = [...new Set(ownEntries(hass).map((entry) => entry.device_id))];
  if (deviceId) {
    return devices.includes(deviceId) ? { deviceId } : { error: "none" };
  }
  if (devices.length === 1) {
    return { deviceId: devices[0] };
  }
  return { error: devices.length ? "several" : "none" };
}

export function shouldUpdate(oldHass, newHass, entityIds) {
  if (!oldHass || !newHass) {
    return true;
  }
  if (
    oldHass.language !== newHass.language ||
    oldHass.entities !== newHass.entities ||
    oldHass.themes?.darkMode !== newHass.themes?.darkMode
  ) {
    return true;
  }
  return entityIds.some((id) => oldHass.states?.[id] !== newHass.states?.[id]);
}

// The element.

const OPEN_KEY = "ev-opticharge-card-settings-open";
const PENDING_MS = 5000;
const HATCH = "repeating-linear-gradient(135deg, var(--oc-a) 0 4px, var(--oc-b) 4px 7px)";

const STYLE = `
:host { display: block; }
.wrap {
  --oc-house: #5b6b7a; --oc-chg: #0f8f6f; --oc-chg2: #7fdcb6;
  --oc-bad: #c62f2f; --oc-bad2: #f0a3a3;
  --oc-ok-bg: #dff5ea; --oc-ok-fg: #0b5d47;
  --oc-warn-bg: #fbeacb; --oc-warn-fg: #6b4300;
  --oc-bad-bg: #fbe1e1; --oc-bad-fg: #8a1c1c;
  --oc-off-bg: #e7ecee; --oc-off-fg: #465157;
  --oc-chip-on: #0e5a55; --oc-chip-on-fg: #ffffff;
  --oc-ink: var(--primary-text-color, #1b2428);
  --oc-soft: var(--secondary-text-color, #566269);
  --oc-line: var(--divider-color, #dde3e6);
  --oc-track: var(--secondary-background-color, #e7ecee);
  padding: 16px 16px 12px; display: flex; flex-direction: column; gap: 14px;
  color: var(--oc-ink); font-variant-numeric: tabular-nums;
}
.wrap.dark {
  --oc-house: #8fa0b0; --oc-chg: #3fbf97; --oc-chg2: #17604d;
  --oc-bad: #f0625f; --oc-bad2: #7a2422;
  --oc-ok-bg: #12382e; --oc-ok-fg: #8fe6c4;
  --oc-warn-bg: #3d2e0c; --oc-warn-fg: #f3cf85;
  --oc-bad-bg: #4a1716; --oc-bad-fg: #ffb4b1;
  --oc-off-bg: #2a3337; --oc-off-fg: #b7c2c7;
  --oc-chip-on: #72e6a0; --oc-chip-on-fg: #0b2a22;
  color-scheme: dark;
}
[hidden] { display: none !important; }
.head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.title { margin: 0; font-size: 18px; font-weight: 500; line-height: 1.3; }
.pill { flex: none; font-size: 13px; font-weight: 500; padding: 5px 10px; border-radius: 6px; }
.pill.ok { background: var(--oc-ok-bg); color: var(--oc-ok-fg); }
.pill.warn { background: var(--oc-warn-bg); color: var(--oc-warn-fg); }
.pill.bad { background: var(--oc-bad-bg); color: var(--oc-bad-fg); }
.pill.off { background: var(--oc-off-bg); color: var(--oc-off-fg); }
.sentence, .hint, .message, .window-hint { margin: 0; font-size: 14px; line-height: 1.45; color: var(--oc-soft); }
.sentence { margin-top: -6px; font-size: 15px; }
.rails { display: flex; flex-direction: column; gap: 10px; }
.rail, .legend { display: grid; grid-template-columns: 24px minmax(0, 1fr) 48px; align-items: center; column-gap: 10px; }
.rail .name { font-size: 13px; color: var(--oc-soft); }
.bar { position: relative; height: 16px; background: var(--oc-track); border-radius: 3px; }
.fill { display: flex; height: 100%; border-radius: 3px; overflow: hidden; }
.seg { height: 100%; transition: width 400ms ease; }
.seg.house { background: var(--oc-house); }
.seg.charger { --oc-a: var(--oc-chg); --oc-b: var(--oc-chg2); background: ${HATCH}; }
.rail.over .seg.charger { --oc-a: var(--oc-bad); --oc-b: var(--oc-bad2); }
.mark { position: absolute; left: 80%; top: -4px; bottom: -4px; width: 2px; background: var(--oc-ink); }
.total { text-align: right; font-size: 14px; }
.rail.over .total { color: var(--oc-bad); font-weight: 500; }
.legend { font-size: 12px; color: var(--oc-soft); margin-top: -4px; }
.legend .keys { position: relative; display: flex; gap: 14px; align-items: center; min-height: 16px; }
.legend .key { display: inline-flex; align-items: center; gap: 5px; }
.legend .swatch { width: 12px; height: 8px; border-radius: 2px; background: var(--oc-house); }
.legend .swatch.charger { --oc-a: var(--oc-chg); --oc-b: var(--oc-chg2); background: ${HATCH}; }
.legend .limit { position: absolute; left: 80%; transform: translateX(-100%); padding-right: 6px; white-space: nowrap; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; border-top: 1px solid var(--oc-line); padding-top: 14px; }
.chip {
  min-height: 44px; padding: 0 14px; border-radius: 22px; font: inherit; font-size: 14px; cursor: pointer;
  border: 1px solid var(--oc-line); background: transparent; color: var(--oc-ink);
}
.chip[aria-pressed="true"] { border-color: var(--oc-chip-on); background: var(--oc-chip-on); color: var(--oc-chip-on-fg); }
.chip:disabled, input:disabled { opacity: 0.5; cursor: default; }
.more {
  align-self: flex-start; min-height: 44px; margin: -8px 0 -8px -8px; padding: 0 8px; border: 0; background: none;
  color: var(--oc-soft); font: inherit; font-size: 14px; cursor: pointer; display: inline-flex; align-items: center; gap: 6px;
}
.more svg { transition: transform 150ms ease; }
.more[aria-expanded="true"] svg { transform: rotate(180deg); }
.chip:focus-visible, .more:focus-visible, input:focus-visible { outline: 2px solid var(--oc-chg); outline-offset: 2px; }
.settings { display: flex; flex-direction: column; gap: 12px; font-size: 14px; }
.row { display: grid; align-items: center; column-gap: 10px; }
.row.slider { grid-template-columns: 84px minmax(0, 1fr) 48px; }
.row.window { grid-template-columns: 84px minmax(0, 1fr) auto minmax(0, 1fr); }
.row label, .row .label, .row .and { color: var(--oc-soft); }
.row .value { text-align: right; }
input[type="range"] { width: 100%; height: 44px; margin: 0; accent-color: var(--oc-chg); }
input[type="time"] {
  min-width: 0; height: 44px; box-sizing: border-box; padding: 0 10px; border: 1px solid var(--oc-line);
  border-radius: 8px; background: transparent; color: var(--oc-ink); font: inherit;
}
.window-hint { font-size: 13px; }
@media (prefers-reduced-motion: reduce) { .seg, .more svg { transition: none; } }
`;

const SKELETON = `
<ha-card>
  <div class="wrap">
    <div class="head"><h2 class="title"></h2><span class="pill"></span></div>
    <p class="sentence"></p>
    <p class="message" hidden></p>
    <div class="rails"></div>
    <div class="legend">
      <span></span>
      <div class="keys">
        <span class="key"><span class="swatch" aria-hidden="true"></span><span class="t-house"></span></span>
        <span class="key"><span class="swatch charger" aria-hidden="true"></span><span class="t-charger"></span></span>
        <span class="limit"></span>
      </div>
      <span></span>
    </div>
    <p class="hint" hidden></p>
    <div class="chips">
      <button type="button" class="chip" data-key="dynamic_limit"></button>
      <button type="button" class="chip" data-key="charge_to_target"></button>
      <button type="button" class="chip" data-key="surplus_charging"></button>
      <button type="button" class="chip" data-key="use_window"></button>
    </div>
    <button type="button" class="more" aria-expanded="false">
      <svg aria-hidden="true" width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 5l4 4 4-4"/></svg>
      <span class="t-settings"></span>
    </button>
    <div class="settings" hidden>
      <div class="row slider target">
        <label for="oc-target" class="t-target"></label>
        <input id="oc-target" type="range">
        <span class="value"></span>
      </div>
      <div class="row slider assist">
        <label for="oc-assist" class="t-assist"></label>
        <input id="oc-assist" type="range">
        <span class="value"></span>
      </div>
      <div class="row window">
        <span class="label t-window"></span>
        <input type="time" data-key="window_start">
        <span class="and"></span>
        <input type="time" data-key="window_end">
      </div>
      <p class="window-hint"></p>
    </div>
  </div>
</ha-card>
`;

function readOpen() {
  try {
    return window.localStorage.getItem(OPEN_KEY) === "1";
  } catch {
    return false;
  }
}

function writeOpen(open) {
  try {
    window.localStorage.setItem(OPEN_KEY, open ? "1" : "0");
  } catch {
    // Remembering is a convenience only.
  }
}

function usable(stateObj) {
  return Boolean(stateObj) && stateObj.state !== "unavailable" && stateObj.state !== "unknown";
}

class EvOptiChargeCard extends HTMLElement {
  static getConfigForm() {
    return {
      schema: [{ name: "device_id", selector: { device: { integration: PLATFORM } } }],
      computeLabel: () => "EV OptiCharge",
    };
  }

  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    if (config?.device_id !== undefined && typeof config.device_id !== "string") {
      throw new Error("device_id must be the ID of an EV OptiCharge device");
    }
    this._config = config ?? {};
    this._draw();
  }

  set hass(hass) {
    const old = this._hass;
    this._hass = hass;
    try {
      if (this._built && !shouldUpdate(old, hass, Object.values(this._ids ?? {}))) {
        return;
      }
      this._draw();
    } catch (err) {
      console.error("EV OptiCharge card:", err);
    }
  }

  getCardSize() {
    return this._open ? 7 : 5;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  disconnectedCallback() {
    for (const pending of Object.values(this._pending ?? {})) {
      clearTimeout(pending.timer);
    }
    this._pending = {};
  }

  _build() {
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `<style>${STYLE}</style>${SKELETON}`;
    this._pending = {};
    this._open = readOpen();
    const $ = (selector) => root.querySelector(selector);
    this._el = {
      wrap: $(".wrap"),
      title: $(".title"),
      pill: $(".pill"),
      sentence: $(".sentence"),
      message: $(".message"),
      rails: $(".rails"),
      legend: $(".legend"),
      limit: $(".legend .limit"),
      hint: $(".hint"),
      chips: $(".chips"),
      more: $(".more"),
      settings: $(".settings"),
      sliders: {
        charge_target: { row: $(".row.target"), unit: "%" },
        grid_assist: { row: $(".row.assist"), unit: "kW" },
      },
      windowRow: $(".row.window"),
      windowHint: $(".window-hint"),
    };
    for (const chip of root.querySelectorAll(".chip")) {
      chip.addEventListener("click", () => this._toggle(chip.dataset.key));
    }
    this._el.more.addEventListener("click", () => {
      this._open = !this._open;
      writeOpen(this._open);
      this._draw();
    });
    for (const [key, slider] of Object.entries(this._el.sliders)) {
      this._buildSlider(key, slider);
    }
    for (const input of root.querySelectorAll('input[type="time"]')) {
      input.addEventListener("change", () => {
        if (input.value) {
          this._send(input.dataset.key, "time", "set_value", input.value, {
            time: input.value,
          });
        }
      });
    }
    this._built = true;
  }

  _buildSlider(key, slider) {
    slider.input = slider.row.querySelector("input");
    slider.value = slider.row.querySelector(".value");
    slider.input.addEventListener("input", () => {
      slider.dragging = true;
      slider.value.textContent = `${show(Number(slider.input.value))} ${slider.unit}`;
    });
    // No change event follows a drag that ends where it began.
    for (const type of ["pointerup", "pointercancel", "blur", "keyup"]) {
      slider.input.addEventListener(type, () => {
        // After a change event, if one comes, has taken the new value.
        setTimeout(() => {
          if (slider.dragging) {
            slider.dragging = false;
            this._draw();
          }
        }, 100);
      });
    }
    slider.input.addEventListener("change", () => {
      slider.dragging = false;
      const value = Number(slider.input.value);
      this._send(key, "number", "set_value", value, { value });
    });
  }

  // The value to show for an entity: what the user just set, until the state
  // follows or five seconds have passed, else the state.
  _shown(key, normalise = (value) => value) {
    const stateObj = this._hass?.states?.[this._ids?.[key]];
    const state = usable(stateObj) ? normalise(stateObj.state) : undefined;
    const pending = this._pending[key];
    if (pending) {
      if (state !== undefined && String(state) === String(pending.value)) {
        clearTimeout(pending.timer);
        delete this._pending[key];
      } else {
        return pending.value;
      }
    }
    return state;
  }

  _send(key, domain, service, value, data) {
    const entityId = this._ids?.[key];
    if (!entityId || !this._hass) {
      return;
    }
    clearTimeout(this._pending[key]?.timer);
    const forget = () => {
      if (this._pending[key]?.timer === timer) {
        delete this._pending[key];
        this._draw();
      }
    };
    const timer = setTimeout(forget, PENDING_MS);
    this._pending[key] = { value, timer };
    this._draw();
    Promise.resolve()
      .then(() => this._hass.callService(domain, service, { entity_id: entityId, ...data }))
      .catch(() => {
        // The frontend has shown the error; go back to the entity's state.
        clearTimeout(timer);
        forget();
      });
  }

  _toggle(key) {
    const current = this._shown(key);
    if (current === undefined) {
      return;
    }
    const next = current === "on" ? "off" : "on";
    this._send(key, "switch", next === "on" ? "turn_on" : "turn_off", next, {});
  }

  _draw() {
    const hass = this._hass;
    if (!hass || !this._config) {
      return;
    }
    if (!this._built) {
      this._build();
    }
    const el = this._el;
    const t = strings(hass.language);
    el.wrap.classList.toggle("dark", Boolean(hass.themes?.darkMode));
    el.title.textContent = this._config.title ?? t.title;
    this.shadowRoot.querySelector(".t-house").textContent = t.house;
    this.shadowRoot.querySelector(".t-charger").textContent = t.charger;
    this.shadowRoot.querySelector(".t-settings").textContent = t.settings;
    this.shadowRoot.querySelector(".t-target").textContent = t.target;
    this.shadowRoot.querySelector(".t-assist").textContent = t.assist;
    this._el.sliders.grid_assist.input.setAttribute("aria-label", t.assist_label);
    this.shadowRoot.querySelector(".t-window").textContent = t.window;
    this.shadowRoot.querySelector(".row.window .and").textContent = t.window_and;

    const picked = pickDevice(hass, this._config.device_id);
    this._ids = picked.deviceId ? findEntities(hass, picked.deviceId) : {};
    const ids = this._ids;
    const parts = [el.pill, el.sentence, el.rails, el.legend, el.hint, el.chips, el.more, el.settings];
    if (picked.error) {
      for (const part of parts) {
        part.hidden = true;
      }
      el.message.hidden = false;
      el.message.textContent = picked.error === "several" ? t.choose_device : t.no_device;
      return;
    }
    el.message.hidden = true;

    const statusObj = hass.states?.[ids.status];
    const known = usable(statusObj);
    const view = { ...(statusObj?.attributes ?? {}), status: known ? statusObj.state : undefined };
    const targetShown = this._shown("charge_target", Number);
    const target = isNumber(targetShown) ? targetShown : null;
    const toTarget = this._shown("charge_to_target") === "on";

    el.pill.hidden = !statusObj;
    if (statusObj) {
      const label = known ? t[`status_${statusObj.state}`] : undefined;
      const fallback =
        typeof hass.formatEntityState === "function"
          ? hass.formatEntityState(statusObj)
          : t.status_other;
      el.pill.textContent = label ?? fallback;
      el.pill.className = `pill ${known ? statusTone(statusObj.state) : "off"}`;
    }
    const assistShown = this._shown("grid_assist", Number);
    const assist = isNumber(assistShown) ? assistShown : null;
    const text = known
      ? sentence(view, { target, toTarget, assist }, t) + restartNote(view, t, hass.language)
      : "";
    el.sentence.hidden = text === "";
    el.sentence.textContent = text;

    this._drawRails(view, t);
    this._drawChips(view, target, t);
    this._drawSettings(view, { charge_target: target, grid_assist: assist }, t);
  }

  _drawRails(view, t) {
    const el = this._el;
    const phases = Array.isArray(view.phases) ? view.phases : null;
    el.hint.hidden = phases !== null || view.status === undefined;
    el.hint.textContent = t.update_needed;
    const rails = (phases ?? []).map((phase) => railGeometry(phase, view.phase_limit));
    const any = rails.some((rail) => rail !== null);
    el.rails.hidden = !any;
    el.legend.hidden = !any;
    if (!any) {
      return;
    }
    if (el.rails.children.length !== rails.length) {
      el.rails.innerHTML = rails
        .map(
          (_rail, index) =>
            `<div class="rail"><span class="name">L${index + 1}</span><div class="bar"><div class="fill"><div class="seg house"></div><div class="seg charger"></div></div><div class="mark" aria-hidden="true"></div></div><span class="total"></span></div>`,
        )
        .join("");
    }
    rails.forEach((rail, index) => {
      const row = el.rails.children[index];
      row.classList.toggle("over", Boolean(rail?.over));
      row.querySelector(".house").style.width = `${rail?.housePct ?? 0}%`;
      row.querySelector(".charger").style.width = `${rail?.chargerPct ?? 0}%`;
      row.querySelector(".total").textContent = rail ? `${show(rail.total)} A` : "";
    });
    el.limit.textContent = fill(t.limit, { limit: show(view.phase_limit) });
  }

  _drawChips(view, target, t) {
    const labels = {
      dynamic_limit: t.dynamic_limit,
      charge_to_target:
        target === null ? t.target_chip_plain : fill(t.target_chip, { target: show(target) }),
      surplus_charging: t.surplus_charging,
      use_window: t.time_window,
    };
    let visible = 0;
    for (const chip of this._el.chips.children) {
      const key = chip.dataset.key;
      const exists = Boolean(this._ids[key]);
      const wanted = exists && (key !== "charge_to_target" || view.has_target === true);
      chip.hidden = !wanted;
      if (!wanted) {
        continue;
      }
      visible += 1;
      const state = this._shown(key);
      chip.textContent = labels[key];
      chip.disabled = state === undefined;
      chip.setAttribute("aria-pressed", state === "on" ? "true" : "false");
    }
    this._el.chips.hidden = visible === 0;
  }

  _drawSettings(view, values, t) {
    const el = this._el;
    const ids = this._ids;
    const hasTarget = Boolean(ids.charge_target) && view.has_target === true;
    const hasWindow = Boolean(ids.window_start) && Boolean(ids.window_end);
    const shown = { charge_target: hasTarget, grid_assist: Boolean(ids.grid_assist) };
    el.more.hidden = !hasTarget && !shown.grid_assist && !hasWindow;
    el.more.setAttribute("aria-expanded", this._open ? "true" : "false");
    el.settings.hidden = el.more.hidden || !this._open;

    for (const [key, slider] of Object.entries(el.sliders)) {
      slider.row.hidden = !shown[key];
      if (!shown[key]) {
        continue;
      }
      const attributes = this._hass.states?.[ids[key]]?.attributes ?? {};
      slider.input.min = attributes.min ?? 0;
      slider.input.max = attributes.max ?? 100;
      slider.input.step = attributes.step ?? 1;
      const value = values[key];
      slider.input.disabled = value === null;
      if (!slider.dragging && value !== null) {
        slider.input.value = String(value);
        slider.value.textContent = `${show(value)} ${slider.unit}`;
      }
    }

    el.windowRow.hidden = !hasWindow;
    el.windowHint.hidden = !hasWindow;
    if (!hasWindow) {
      return;
    }
    const times = {};
    for (const input of el.windowRow.querySelectorAll("input")) {
      const key = input.dataset.key;
      const value = this._shown(key, (state) => String(state).slice(0, 5));
      times[key] = value;
      input.setAttribute("aria-label", key === "window_start" ? t.window_start : t.window_end);
      input.disabled = value === undefined;
      if (value !== undefined && this.shadowRoot.activeElement !== input) {
        input.value = value;
      }
    }
    const on = this._shown("use_window") === "on";
    el.windowHint.textContent =
      on && times.window_start && times.window_end
        ? fill(t.window_on, { start: times.window_start, end: times.window_end })
        : t.window_off;
  }
}

if (!customElements.get("ev-opticharge-card")) {
  customElements.define("ev-opticharge-card", EvOptiChargeCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === "ev-opticharge-card")) {
  window.customCards.push({
    type: "ev-opticharge-card",
    name: "EV OptiCharge",
    description: STRINGS.en.description,
    preview: true,
  });
}
