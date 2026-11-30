export function trapDialogFocus(event: KeyboardEvent) {
  const dialog = event.currentTarget;
  if (event.key !== 'Tab' || !(dialog instanceof HTMLDialogElement)) return;

  const stops = [...dialog.querySelectorAll<HTMLElement>(
    'button, a[href], input, select, textarea, summary, [tabindex]',
  )].filter(element => element.tabIndex >= 0 && !element.matches(':disabled') && element.getClientRects().length);
  const first = stops[0];
  const last = stops.at(-1);
  if (!first || !last) return;

  const active = document.activeElement;
  const target = event.shiftKey && (active === first || !stops.includes(active as HTMLElement))
    ? last
    : !event.shiftKey && active === last ? first : undefined;
  if (!target) return;
  event.preventDefault();
  target.focus();
}
