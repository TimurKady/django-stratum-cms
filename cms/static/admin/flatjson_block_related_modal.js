(function () {
  // Эти две кнопки НЕ должны попадать под "related modal"
  const BAD_SELECTORS = [
    '.flat-json-toggle-textarea.related-widget-wrapper-link',
    '.flat-json-add-row.related-widget-wrapper-link',
  ];

  function isBadTarget(node) {
    if (!node) return false;
    const el = node.closest(BAD_SELECTORS.join(','));
    return !!el;
  }

  // Важно: capture=true, чтобы сработать ДО чужих listener'ов
  document.addEventListener('click', function (e) {
    if (!isBadTarget(e.target)) return;

    // Не даём обработчику related modal даже увидеть этот клик
    e.stopPropagation();
    e.stopImmediatePropagation();

    // preventDefault НЕ делаем по умолчанию:
    // FlatJsonWidget может быть на <a href="#"> и сам preventDefault'ит.
    // Но если он на <a> с реальным href, лучше предотвратить.
    const el = e.target.closest(BAD_SELECTORS.join(','));
    if (el && el.tagName === 'A') {
      e.preventDefault();
    }
  }, true);
})();
