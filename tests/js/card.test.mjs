import assert from "node:assert/strict";
import { test } from "node:test";

import { card } from "./setup.mjs";

const { railGeometry, statusTone, sentence, strings, STRINGS } = card;

const en = STRINGS.en;
const view = (extra = {}) => ({
  status: "monitoring",
  phases: [
    { current: 14, house: 5, charger: 9 },
    { current: 11, house: 2, charger: 9 },
    { current: 16, house: 7, charger: 9 },
  ],
  phase_limit: 16,
  charger_min: 6,
  charger_max: 16,
  limit: 9,
  soc: 64,
  connected: true,
  charging: true,
  has_pause: true,
  has_target: true,
  ...extra,
});
const settings = (extra = {}) => ({ target: 80, toTarget: true, ...extra });

test("a rail puts the limit at four fifths of its width", () => {
  const rail = railGeometry({ current: 14, house: 5, charger: 9 }, 16);
  assert.deepEqual(rail, { housePct: 25, chargerPct: 45, total: 14, over: false });
});

test("a phase above the limit is over and fills the rail", () => {
  const rail = railGeometry({ current: 20, house: 11, charger: 9 }, 16);
  assert.equal(rail.over, true);
  assert.equal(rail.housePct + rail.chargerPct, 100);
});

test("a phase exactly at the limit is not over", () => {
  assert.equal(railGeometry({ current: 16, house: 7, charger: 9 }, 16).over, false);
});

test("a rail never grows past its end", () => {
  const rail = railGeometry({ current: 40, house: 31, charger: 9 }, 16);
  assert.equal(Math.round(rail.housePct + rail.chargerPct), 100);
  assert.ok(rail.housePct <= 100 && rail.chargerPct <= 100);
  assert.equal(rail.total, 40);
});

test("a phase without a reading has no rail", () => {
  assert.equal(railGeometry({ current: null, house: null, charger: null }, 16), null);
  assert.equal(railGeometry(undefined, 16), null);
  assert.equal(railGeometry({ current: 5, house: 5, charger: 0 }, null), null);
});

test("each status has its tone", () => {
  const tones = {
    monitoring: "ok",
    paused_target: "ok",
    reducing: "warn",
    waiting: "off",
    paused_overload: "bad",
    no_data: "bad",
    charger_offline: "warn",
    off: "off",
    something_new: "off",
  };
  for (const [status, tone] of Object.entries(tones)) {
    assert.equal(statusTone(status), tone, status);
  }
});

test("charging towards a target names the current and both levels", () => {
  assert.equal(sentence(view(), settings(), en), "Charging at 9 A, from 64 % to 80 %.");
});

test("charging without a target names the level only", () => {
  const text = sentence(view(), settings({ toTarget: false }), en);
  assert.equal(text, "Charging at 9 A, now at 64 %.");
});

test("charging without a charge level leaves the level out", () => {
  const text = sentence(view({ soc: null, has_target: false }), settings(), en);
  assert.equal(text, "Charging at 9 A.");
});

test("a connected car that is not charging is said to wait", () => {
  const text = sentence(view({ charging: false }), settings(), en);
  assert.equal(text, "Car connected, not charging.");
});

test("no car is said plainly", () => {
  const text = sentence(view({ connected: false, charging: false }), settings(), en);
  assert.equal(text, "No car connected.");
});

test("reducing names the phase and the excess", () => {
  const phases = [
    { current: 14, house: 5, charger: 9 },
    { current: 11, house: 2, charger: 9 },
    { current: 20, house: 11, charger: 9 },
  ];
  const text = sentence(view({ status: "reducing", phases }), settings(), en);
  assert.equal(text, "L3 is 4 A over the limit, the charger is turned down.");
});

test("the other statuses have their own sentence", () => {
  const expected = {
    waiting: "No car connected.",
    paused_overload: "Paused: the house alone leaves no room for charging.",
    paused_target: "Paused: 80 % reached.",
    no_data: "No meter data, the charger is at its minimum (6 A).",
    charger_offline: "The charger cannot be reached, regulation is on hold.",
    off: "Off. The charger stays at its minimum (6 A).",
  };
  for (const [status, text] of Object.entries(expected)) {
    assert.equal(sentence(view({ status }), settings(), en), text, status);
  }
});

test("no sentence shows a missing value", () => {
  const empty = {
    phases: [],
    phase_limit: null,
    charger_min: null,
    limit: null,
    soc: null,
    connected: null,
    charging: null,
  };
  const statuses = [
    "off",
    "monitoring",
    "reducing",
    "waiting",
    "paused_overload",
    "paused_target",
    "no_data",
    "charger_offline",
    "something_new",
    undefined,
  ];
  for (const table of [STRINGS.en, STRINGS.hu]) {
    for (const status of statuses) {
      const text = sentence({ ...empty, status }, { target: null, toTarget: true }, table);
      assert.equal(typeof text, "string");
      assert.doesNotMatch(text, /null|undefined|NaN|unknown|\{/, `${status}: ${text}`);
    }
  }
});

test("Hungarian is used for Hungarian and English for everything else", () => {
  assert.equal(strings("hu"), STRINGS.hu);
  assert.equal(strings("hu-HU"), STRINGS.hu);
  assert.equal(strings("de"), STRINGS.en);
  assert.equal(strings(undefined), STRINGS.en);
});

test("both languages have the same texts", () => {
  assert.deepEqual(Object.keys(STRINGS.hu).sort(), Object.keys(STRINGS.en).sort());
  for (const text of Object.values(STRINGS.hu)) {
    assert.ok(text.length > 0);
  }
});

test("a Hungarian sentence is built from the same parts", () => {
  const text = sentence(view(), settings(), STRINGS.hu);
  assert.equal(text, "9 A-rel tölt, 64 %-ról 80 %-ig.");
});

const { findEntities, pickDevice, shouldUpdate } = card;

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

function registry(deviceId, prefix) {
  const entries = {};
  for (const key of KEYS) {
    const entityId = `sensor.${prefix}_${key}`;
    entries[entityId] = {
      entity_id: entityId,
      device_id: deviceId,
      platform: "ev_opticharge",
      translation_key: key,
    };
  }
  return entries;
}

test("the entities are found by what they are, not by their names", () => {
  const hass = {
    entities: {
      ...registry("dev1", "renamed_by_the_user"),
      ...registry("dev2", "second"),
      "sensor.other_status": {
        entity_id: "sensor.other_status",
        device_id: "dev1",
        platform: "something_else",
        translation_key: "status",
      },
    },
  };
  const found = findEntities(hass, "dev1");
  assert.deepEqual(Object.keys(found).sort(), [...KEYS].sort());
  for (const key of KEYS) {
    assert.equal(found[key], `sensor.renamed_by_the_user_${key}`);
  }
});

test("entities that do not exist are simply absent", () => {
  assert.deepEqual(findEntities({ entities: {} }, "dev1"), {});
  assert.deepEqual(findEntities({}, "dev1"), {});
  assert.deepEqual(findEntities(undefined, "dev1"), {});
});

test("the only device is used without being chosen", () => {
  assert.deepEqual(pickDevice({ entities: registry("dev1", "a") }, undefined), {
    deviceId: "dev1",
  });
});

test("a chosen device is used when it exists", () => {
  const hass = { entities: { ...registry("dev1", "a"), ...registry("dev2", "b") } };
  assert.deepEqual(pickDevice(hass, "dev2"), { deviceId: "dev2" });
});

test("several devices need a choice", () => {
  const hass = { entities: { ...registry("dev1", "a"), ...registry("dev2", "b") } };
  assert.deepEqual(pickDevice(hass, undefined), { error: "several" });
});

test("no device is reported as none", () => {
  assert.deepEqual(pickDevice({ entities: {} }, undefined), { error: "none" });
  assert.deepEqual(pickDevice({ entities: registry("dev1", "a") }, "gone"), {
    error: "none",
  });
});

test("the card redraws only when one of its entities changed", () => {
  const a = { state: "on" };
  const b = { state: "off" };
  const before = { states: { "switch.x": a, "light.y": a }, language: "en" };
  assert.equal(shouldUpdate(before, { ...before, states: { "switch.x": a, "light.y": b } }, ["switch.x"]), false);
  assert.equal(shouldUpdate(before, { ...before, states: { "switch.x": b, "light.y": a } }, ["switch.x"]), true);
  assert.equal(shouldUpdate(undefined, before, ["switch.x"]), true);
  assert.equal(shouldUpdate(before, { ...before, language: "hu" }, ["switch.x"]), true);
});

test("only the limit is named while it is not known whether a car charges", () => {
  const unknown = { connected: null, charging: null };
  assert.equal(sentence(view(unknown), settings(), en), "The charger's limit is 9 A.");
  assert.equal(sentence(view({ ...unknown, limit: null }), settings(), en), "");
});

test("a status that is not a status has the neutral tone", () => {
  assert.equal(statusTone("constructor"), "off");
  assert.equal(statusTone(undefined), "off");
});

const { restartNote } = card;
const waiting = (extra = {}) =>
  view({ status: "paused_surplus", surplus_kw: 1.8, surplus_needed_kw: 4.1, ...extra });

test("waiting for sun tells the surplus and what is needed", () => {
  assert.equal(
    sentence(waiting(), settings({ assist: 0 }), en),
    "Waiting for sun: 1.8 kW surplus, 4.1 kW needed.",
  );
  assert.equal(
    sentence(waiting(), settings({ assist: 2 }), en),
    "Waiting for sun: 1.8 kW surplus, 4.1 kW needed, 2 kW may come from the grid.",
  );
  assert.equal(
    sentence(waiting(), settings({ assist: 2 }), STRINGS.hu),
    "Napra vár: 1.8 kW a többlet, 4.1 kW kell, ebből 2 kW jöhet a hálózatból.",
  );
});

test("a house that imports has no surplus, not a negative one", () => {
  assert.match(sentence(waiting({ surplus_kw: -0.6 }), settings(), en), /: 0 kW surplus/);
});

test("waiting for sun without numbers stays a sentence", () => {
  assert.equal(sentence(waiting({ surplus_kw: null }), settings(), en), "Waiting for sun. The surplus is not known right now.");
});

test("the earliest restart is told only while it is ahead", () => {
  const at = Date.parse("2026-06-15T10:15:00+00:00");
  const held = { restart_at: "2026-06-15T10:15:00+00:00" };
  assert.match(restartNote(held, en, "en", at - 60000), /^ Earliest restart: \d{2}:15.*\.$/);
  assert.equal(restartNote(held, en, "en", at), "");
  for (const none of [{}, { restart_at: null }, { restart_at: "soon" }]) {
    assert.equal(restartNote(none, en, "en", at), "");
  }
  assert.match(restartNote(held, en, "not a language", at - 60000), /:15/);
});

test("waiting for sun is no fault", () => {
  assert.equal(statusTone("paused_surplus"), "off");
});
