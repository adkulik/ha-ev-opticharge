/* EV OptiCharge dashboard card. */

class EvOptiChargeCard extends HTMLElement {}

if (!customElements.get("ev-opticharge-card")) {
  customElements.define("ev-opticharge-card", EvOptiChargeCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === "ev-opticharge-card")) {
  window.customCards.push({
    type: "ev-opticharge-card",
    name: "EV OptiCharge",
    description: "Phase load, charger limit and charging settings in one place.",
    preview: true,
  });
}
