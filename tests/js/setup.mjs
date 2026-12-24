// The card file is a browser module; give Node the few globals it touches.
globalThis.HTMLElement ??= class {};
globalThis.customElements ??= { get: () => undefined, define: () => {} };
globalThis.window ??= globalThis;

export const card = await import(
  "../../custom_components/ev_opticharge/frontend/ev-opticharge-card.js"
);
