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
    waiting: "warn",
    paused_overload: "bad",
    no_data: "bad",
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
    waiting: "Waiting for the load to settle before raising the limit.",
    paused_overload: "Paused: the house alone leaves no room for charging.",
    paused_target: "Paused: 80 % reached.",
    no_data: "No meter data, the charger is at its minimum (6 A).",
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
