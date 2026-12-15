// When a daily check asks. No DOM access. Times are "HH:MM", in the clock of this computer.
export const SNOOZE_MINUTES = 15;

const two = (n) => String(n).padStart(2, "0");
export const clock = (d) => `${two(d.getHours())}:${two(d.getMinutes())}`;
export const dayOf = (d) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;

// asleep: Map of check id -> time in ms until which "not yet" holds
export const dueChecks = (checks, now, asleep) =>
  checks.filter((c) => !c.done && (c.time || "") <= clock(now) && !(asleep.get(c.id) > now.getTime()));

export const snoozeUntil = (check, now) => (check.time ? now.getTime() + SNOOZE_MINUTES * 60000 : Infinity);
