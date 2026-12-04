(function () {
  "use strict";

  var AUTOHIDE_DELAYS_MS = {
    success: 4500,
    info: 4500,
    warning: 7500
  };

  var VALID_LEVELS = ["success", "info", "warning", "danger", "secondary"];
  var DARK_TEXT_LEVELS = ["warning", "info"];

  function normalizeLevel(level) {
    var normalized = (level || "info").toString().toLowerCase().trim();
    if (normalized === "error") {
      normalized = "danger";
    }
    if (VALID_LEVELS.indexOf(normalized) === -1) {
      normalized = "info";
    }
    return normalized;
  }

  function getContainer() {
    return document.getElementById("toast-container");
  }

  function buildToastElement(message, level) {
    var toastEl = document.createElement("div");
    toastEl.className = "toast align-items-center text-bg-" + level + " border-0";
    toastEl.setAttribute("role", level === "danger" ? "alert" : "status");
    toastEl.setAttribute("aria-live", level === "danger" ? "assertive" : "polite");
    toastEl.setAttribute("aria-atomic", "true");

    var flexEl = document.createElement("div");
    flexEl.className = "d-flex";

    var bodyEl = document.createElement("div");
    bodyEl.className = "toast-body";
    bodyEl.textContent = message;

    var closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn-close me-2 m-auto";
    if (DARK_TEXT_LEVELS.indexOf(level) === -1) {
      closeBtn.className += " btn-close-white";
    }
    closeBtn.setAttribute("data-bs-dismiss", "toast");
    closeBtn.setAttribute("aria-label", "Close");

    flexEl.appendChild(bodyEl);
    flexEl.appendChild(closeBtn);
    toastEl.appendChild(flexEl);

    return toastEl;
  }

  function show(message, level) {
    var container = getContainer();
    if (!container || !message) {
      return null;
    }
    if (!window.bootstrap || !window.bootstrap.Toast) {
      return null;
    }

    var normalizedLevel = normalizeLevel(level);
    var toastEl = buildToastElement(String(message), normalizedLevel);
    container.appendChild(toastEl);

    var options = { autohide: normalizedLevel !== "danger" };
    if (options.autohide) {
      options.delay = AUTOHIDE_DELAYS_MS[normalizedLevel] || 4500;
    }

    var toast = window.bootstrap.Toast.getOrCreateInstance(toastEl, options);
    toastEl.addEventListener("hidden.bs.toast", function () {
      toastEl.remove();
    });
    toast.show();

    return toast;
  }

  function showServerMessages() {
    var source = document.getElementById("server-messages");
    if (!source) {
      return;
    }
    var items = source.querySelectorAll(".server-message");
    items.forEach(function (item) {
      show(item.textContent, item.getAttribute("data-level"));
    });
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", showServerMessages);
    } else {
      showServerMessages();
    }
  }

  if (typeof window !== "undefined") {
    window.CortexToast = {
      show: show
    };
  }

  if (typeof module !== "undefined") {
    module.exports = { show: show, normalizeLevel: normalizeLevel };
  }
})();
