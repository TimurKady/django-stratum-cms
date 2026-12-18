"use strict";
// Templates and the block picker: search as you type (300 ms after the last key, no Enter) and
// filters that apply at once. The server filters, sorts and paginates; this script fetches the
// same URL and swaps only the results. Without JavaScript the form submits normally.
document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("cms-tpl-filters");
  if (!form) return;
  const results = () => document.getElementById(form.dataset.results);
  let controller = null, timer = null;

  function target() {
    const url = new URL(form.action || window.location.href, window.location.href);
    url.search = "";
    for (const [key, value] of new FormData(form)) url.searchParams.set(key, value);
    return url;
  }

  async function refresh() {
    const url = target();
    controller?.abort();
    controller = new AbortController();
    results()?.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(url, {headers: {"X-Requested-With": "fetch"}, credentials: "same-origin", signal: controller.signal});
      if (!response.ok) { window.location.assign(url); return; }
      results().innerHTML = await response.text();
      history.replaceState(history.state, "", url);
    } catch (error) {
      if (error.name !== "AbortError") window.location.assign(url);
    } finally {
      results()?.removeAttribute("aria-busy");
    }
  }

  form.querySelectorAll("select").forEach(select => select.addEventListener("change", () => {
    // A new site changes the list of its pages: reload the whole page for the new choices.
    if (select.dataset.resets) {
      form.querySelector(`[name="${select.dataset.resets}"]`)?.remove();
      form.requestSubmit();
      return;
    }
    clearTimeout(timer);
    refresh();
  }));
  const search = form.querySelector("input[type=search]");
  search?.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(refresh, 300); });
  form.addEventListener("submit", event => {
    if (event.submitter || !search || document.activeElement !== search) return;
    event.preventDefault(); clearTimeout(timer); refresh();
  });
});
