"use strict";
// Blocks list: the search updates the list as you type (300 ms after the last key), and the
// Site/Page filters apply without leaving the page. The server filters, searches, sorts and
// paginates; this script only fetches the same changelist URL and swaps the parts that change.
document.addEventListener("DOMContentLoaded", () => {
  const search = document.getElementById("searchbar");
  const results = () => document.getElementById("changelist-form");
  let controller = null, timer = null;

  function filterForm() {
    return document.querySelector("[data-cms-block-filter]")?.closest("form") || null;
  }

  async function refresh(url) {
    controller?.abort();
    controller = new AbortController();
    const current = results();
    current?.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(url, {headers: {"X-Requested-With": "fetch"}, credentials: "same-origin", signal: controller.signal});
      if (!response.ok || response.redirected && new URL(response.url).searchParams.has("e")) {
        // Let the server show its own error page (for example an invalid sort column).
        window.location.assign(url);
        return;
      }
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      // The header carries the "N results (M total)" counter of the current filters.
      for (const [selector, find] of [["#changelist-form", null], ["#cms-block-pagination", null], ["#header-inner h1", null], ["filters", filterForm]]) {
        const old = find ? find() : document.querySelector(selector);
        const fresh = find ? page.querySelector("[data-cms-block-filter]")?.closest("form") : page.querySelector(selector);
        if (old && fresh) old.replaceWith(document.importNode(fresh, true));
      }
      history.replaceState(history.state, "", url);
      showAllLink();
      bindFilters();
      bindActions();
      document.dispatchEvent(new CustomEvent("cms:blocks-refreshed"));
    } catch (error) {
      if (error.name !== "AbortError") window.location.assign(url);
    } finally {
      results()?.removeAttribute("aria-busy");
    }
  }

  function target(changes) {
    const url = new URL(window.location.href);
    url.searchParams.delete("p");
    url.searchParams.delete("e");
    for (const [key, value] of Object.entries(changes)) url.searchParams.set(key, value);
    // Empty values are kept on purpose: a bare URL restores the remembered filters.
    return url;
  }

  function bindFilters() {
    document.querySelectorAll("[data-cms-block-filter]").forEach(select => {
      if (select.dataset.cmsBound) return;
      select.dataset.cmsBound = "1";
      // Runs before the form's own oninput submit, which would keep a stale page number.
      select.addEventListener("input", event => {
        event.stopPropagation();
        const changes = {[select.name]: select.value};
        if (select.name === "site") changes.page = "";
        if (search) changes.q = search.value.trim();
        refresh(target(changes));
      });
    });
  }

  function showAllLink() {
    // "M total" leads to a bare URL, which would restore the remembered filters: clear them explicitly.
    document.querySelectorAll('#header-inner h1 a[href="?"]').forEach(link => {link.href = "?site=&page=&q=";});
  }

  function bindActions() {
    // Unfold binds the action checkboxes once; bind the freshly loaded list again.
    const form = results(), wrapper = form?.closest(".result-list-wrapper");
    const boxes = form ? form.querySelectorAll("tr input.action-select") : [];
    if (wrapper && boxes.length && typeof window.Actions === "function") window.Actions(boxes, {parent: wrapper});
  }

  showAllLink();
  bindFilters();
  if (search) {
    search.setAttribute("autocomplete", "off");
    search.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => refresh(target({q: search.value.trim()})), 300);
    });
    search.closest("form")?.addEventListener("submit", event => {
      event.preventDefault();
      clearTimeout(timer);
      refresh(target({q: search.value.trim()}));
    });
  }
});
