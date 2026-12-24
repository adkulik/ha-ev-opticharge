/* EV OptiCharge dashboard card. */

// Texts. Hungarian is used for Hungarian, English for every other language.

export const STRINGS = {
  en: {
    title: "EV OptiCharge",
    description: "Phase load, charger limit and charging settings in one place.",
    status_off: "Off",
    status_monitoring: "Following the load",
    status_reducing: "Turning down",
    status_waiting: "Waiting",
    status_paused_overload: "Paused: overload",
    status_paused_target: "Target reached",
    status_no_data: "No meter data",
    status_other: "Unknown state",
    charging: "Charging",
    charging_at: "Charging at {limit} A",
    to_target: ", from {soc} % to {target} %.",
    at_level: ", now at {soc} %.",
    idle: "Car connected, not charging.",
    no_car: "No car connected.",
    reducing_phase: "{phase} is {excess} A over the limit, the charger is turned down.",
    reducing: "The charger is turned down.",
    waiting: "Waiting for the load to settle before raising the limit.",
    paused_overload: "Paused: the house alone leaves no room for charging.",
    paused_target: "Paused: {target} % reached.",
    paused_target_plain: "Paused: target reached.",
    no_data: "No meter data, the charger is at its minimum ({min} A).",
    no_data_plain: "No meter data, the charger is at its minimum.",
    off: "Off. The charger stays at its minimum ({min} A).",
    off_plain: "Off. The charger stays at its minimum.",
    house: "house",
    charger: "charger",
    limit: "{limit} A limit",
    dynamic_limit: "Dynamic limit",
    target_chip: "Target: {target} %",
    target_chip_plain: "Charge to target",
    time_window: "Time window",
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
    status_waiting: "Várakozik",
    status_paused_overload: "Szünetel: túlterhelés",
    status_paused_target: "Cél elérve",
    status_no_data: "Nincs mérőadat",
    status_other: "Ismeretlen állapot",
    charging: "Tölt",
    charging_at: "{limit} A-rel tölt",
    to_target: ", {soc} %-ról {target} %-ig.",
    at_level: ", most {soc} %.",
    idle: "Az autó csatlakoztatva, nem tölt.",
    no_car: "Nincs autó csatlakoztatva.",
    reducing_phase: "Az {phase} fázis {excess} A-rel a korlát fölött van, a töltő visszavesz.",
    reducing: "A töltő visszavesz.",
    waiting: "Megvárja, hogy a terhelés megnyugodjon, utána emel a korláton.",
    paused_overload: "Szünetel: a ház fogyasztása mellett nem marad hely a töltésnek.",
    paused_target: "Szünetel: elérte a {target} %-ot.",
    paused_target_plain: "Szünetel: elérte a célt.",
    no_data: "Nincs mérőadat, a töltő a legkisebb áramon áll ({min} A).",
    no_data_plain: "Nincs mérőadat, a töltő a legkisebb áramon áll.",
    off: "Kikapcsolva. A töltő a legkisebb áramon áll ({min} A).",
    off_plain: "Kikapcsolva. A töltő a legkisebb áramon áll.",
    house: "ház",
    charger: "töltő",
    limit: "{limit} A korlát",
    dynamic_limit: "Dinamikus korlátozás",
    target_chip: "Cél: {target} %",
    target_chip_plain: "Töltés a célig",
    time_window: "Időablak",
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
  reducing: "warn",
  waiting: "warn",
  paused_overload: "bad",
  no_data: "bad",
  off: "off",
};

export function statusTone(status) {
  return TONES[status] ?? "off";
}

// One sentence on what is happening and why. Parts whose values are missing
// are left out.

export function sentence(view, settings, t) {
  const status = view?.status;
  const min = view?.charger_min;
  const target = settings?.target;
  if (status === "off") {
    return isNumber(min) ? fill(t.off, { min: show(min) }) : t.off_plain;
  }
  if (status === "no_data") {
    return isNumber(min) ? fill(t.no_data, { min: show(min) }) : t.no_data_plain;
  }
  if (status === "paused_overload") {
    return t.paused_overload;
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
    return t.waiting;
  }
  if (view?.charging !== true) {
    return view?.connected === true ? t.idle : t.no_car;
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

class EvOptiChargeCard extends HTMLElement {}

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
