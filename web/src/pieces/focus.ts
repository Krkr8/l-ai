/** What had the focus can be gone, after a page has changed or a window closed. Then the keys go on in the page. */
export function keepFocus() {
  requestAnimationFrame(() => {
    if (document.activeElement && document.activeElement !== document.body) return;
    const page = document.querySelector<HTMLElement>("main");
    if (!page) return;
    page.tabIndex = -1;
    page.focus({ preventScroll: true });
  });
}
