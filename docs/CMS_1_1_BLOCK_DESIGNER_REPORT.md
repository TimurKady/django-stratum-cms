# Block Designer: ограничения шаблонизатора и единый рендеринг — отчёт

Ветка `block-designer-unified-render` (cms). Production не обновлялся. Push не выполнялся.

## 1. Первопричины

Ошибка `Invalid filter: 'striptags'` — только первое из расхождений между двумя окружениями шаблонов.

1. **Узкий профиль DTL.** Пользовательский движок регистрировал 10 фильтров. Встроенные шаблоны используют также `safe`, `striptags`, `slice`, `first`, `last`, `divisibleby`, `resolve_link`, тег `with` и `{% load %}`. Фильтры к источнику цикла были запрещены, поэтому ограничить число карточек было нельзя.
2. **Два контракта данных.** Встроенные шаблоны получают объекты ORM: `block.items.all`, `block.pk`, любые ключи `block.data`, `item.text_html`, а также `MEDIA_URL` из контекста. Пользовательские получали фиксированную JSON-проекцию без этих значений. `sample_values()` и `project()` собирали её независимо: в тестовых данных не было, например, `text_html`.
3. **Клонирование копировало код без преобразования.** CSS обнулялся (`css_source = ""`), а встроенный `<style>` отклонялся HTML-политикой.
4. **HTML-политика** не допускала `id`, `style`, `aria-*`, `data-bs-*`, `tabindex`, `<button>`, `<video>` и `<source>`.
5. **CSS-политика** не допускала `grid-auto-*`, `repeat()`/`minmax()`/`calc()`/`min()`/`max()`/`clamp()`, единицу `fr`, позиционирование, псевдоклассы, `#id` и атрибутные селекторы. Длительность `ms` была ограничена значением 100.
6. **Оболочка предпросмотра** отличалась от публичной страницы: не было `<main class="container-fluid …">` и класса `body`.

## 2. Решение (SIMPLE FIRST)

Новый шаблонизатор, сервисы и фоновые процессы не вводились, модель данных не менялась. Изоляция сохранена: шаблон по-прежнему видит только JSON-примитивы.

- **Профиль DTL (`POLICY_VERSION = 2`).**
  - Теги: `if`, `for … empty` (один уровень, только по карточкам), `with`, `comment`.
  - Фильтры: `escape`, `default`, `default_if_none`, `lower`, `upper`, `capfirst`, `title`, `linebreaksbr`, `linebreaks`, `length`, `truncatechars`, `truncatewords`, `striptags`, `slice`, `first`, `last`, `divisibleby`, `add`, `yesno`, `markdown`, `resolve_link:lang`, `safe`.
  - **`safe` контролируемый:** HTML выводится только после очистки nh3 до разрешённых тегов, атрибутов и CSS. Без `|safe` значение экранируется, как и раньше.
  - Списки (`items`, `block.items`, их копии через `with`) допускаются только в цикле, а также с `|slice`, `|first`, `|last`, `|length`. Число карточек ограничивается так: `{% for item in block.items|slice:":4" %}`.
- **Единый контракт данных.** `assemble()` собирает данные и для тестового набора (`sample_values`), и для реального контента (`project`):
  - `block.title/subtitle/text/pk/id`;
  - `data.<ключ>` = `block.data.<ключ>`: все примитивные значения с идентификаторными ключами; имена методов `dict` исключены;
  - вычисляемые `media_url`, `button*_href`;
  - карточки: поля модели плюс `text_html`, `href`, `media_url`;
  - `page`, `lang`, `MEDIA_URL`.
  
  Тест подтверждает, что для эквивалентных данных результаты совпадают полностью, кроме `pk`.
- **HTML.** Добавлены `id`, `style` (по тем же CSS-правилам), `tabindex` (-1/0), `hidden`, `lang`, `dir`, `aria-*`, `data-bs-*` (`data-bs-target` только `#id`), `<button type="button">`, `<video>`/`<source>`, `img decoding/fetchpriority`. Шаблон проверяется строго, с понятной ошибкой. Контент, выводимый через `|safe`, очищается молча.
- **CSS** (tinycss2 и cssselect2, собственного парсера нет).
  - Добавлены свойства Grid и Flex (`grid-auto-rows/columns/flow`, `grid-area`, `place-*`, `align-self`, `order` и т. д.), а также `position` (`static/relative/absolute/sticky`), `inset`, `z-index`, `aspect-ratio`, `overflow`, `transition`.
  - Функции: `calc`, `min`, `max`, `clamp`, `minmax`, `repeat`, `fit-content`; единицы `fr`, `ch`, `vmin/vmax`, `dvh` и подобные.
  - Селекторы: `#id`, `[aria-*]`, `[data-bs-*]`, `[role]`, `[type]`, псевдоклассы `:hover`, `:focus*`, `:nth-*()`, `:not()`, `:first/last-child` и другие.
  - По-прежнему запрещены: `html`, `body`, `:root`, псевдоэлементы, `url()`, `var()`, `@import`/`@font-face`/`@keyframes`, `!important`, `position: fixed`.
  - Все правила по-прежнему ограничены областью `#cms-block-<pk>`.
- **Клонирование встроенного шаблона** — минимальное детерминированное преобразование `convert_builtin()`:
  - `<style>` переносится во вкладку CSS;
  - `{% load … %}` удаляется;
  - `block.items.all` заменяется на `block.items`.
  
  Тестовые данные клона содержат форматированный текст и 4 Markdown-карточки с иконками. Встроенные файлы через интерфейс не меняются.
- **Предпросмотр.** Используется та же оболочка, что у публичной страницы. Validate, Preview и публичный рендер идут через `render_user()` с одинаковыми данными. Предпросмотр ничего не сохраняет и не запускает перевод.
- **Справочник в Designer** формируется из правил движка (`profile_reference()`), поэтому не может разойтись с фактическим контрактом.

## 3. Перечень расхождений встроенных шаблонов (клонирование и Validate)

| Шаблон | Было | Стало | Остаётся |
|---|---|---|---|
| banner, cards, doc, hero-small, image, steps, why, video | `safe`/`striptags`, `block.items.all`, `MEDIA_URL`, `block.pk`, `style`, `<video>` | PASS | — |
| contacts, hero, promo, tabs, two_cols, two_cols_inverce | вдобавок `{% load %}` и `resolve_link`, `with … first/last`, `data-bs-*`, `<button>`, `block.id` | PASS | — |
| four_panels, mosaic, text_cards | вдобавок `slice` в цикле и в `with`, встроенный `<style>` | PASS | — |
| cases | `item.button_text`, `item.button_link` | FAIL | у карточки нет таких полей, встроенный шаблон выводит пустоту |
| gallery | `request.user.is_staff` | FAIL | данные хоста, изоляция запрещает это намеренно |
| footer | цикл по `menu_footer` (меню сайта) | FAIL | данные хоста, не контент блока |
| partners.htm | `.split(",")` | — | невалидный шаблон Django, в каталог не входит |

Итог: 17 из 20 шаблонов каталога клонируются в рабочие пользовательские шаблоны без ручной правки.

## 4. text_cards.html

Встроенный шаблон заменён кодом OWNER из вложения. Импортируемая пользовательская версия: [`cms-1.1-block-designer/text_cards.block-template.json`](cms-1.1-block-designer/text_cards.block-template.json) (импорт проверен).

## 5. Испытания

**Автотесты** (полный регрессионный прогон): `runtests.py` — 136 passed / 29 skipped; `tests.editor_settings` — 165 passed; `django check` без замечаний. До задачи было 103 и 132. Добавлены постоянные контрактные тесты:
- `safe` очищает HTML;
- тестовые и реальные данные дают одинаковую структуру;
- встроенные шаблоны клонируются;
- принимаются CSS Grid, функции, `@media` и селекторы, а расширения CSS остаются закрытыми;
- атрибуты ограничены;
- расширена проверка изоляции: `data.items`/`data.keys`, `with request`, `{% load %}`, список без фильтра.

**Браузер** (Chromium через Playwright, локальный временный стенд, синтетические данные). Ширина iframe предпросмотра задавалась равной ширине устройства.

| Испытание | Результат |
|---|---|
| Клонирование `text_cards.html` | PASS: `<style>` перенесён в CSS, `block.items|slice:":4"` |
| Validate (вместе с существующими блоками) | PASS |
| Save and apply | PASS: изменение CSS сразу видно во всех 6 пользовательских блоках, встроенный блок не затронут |
| Desktop 1280: колонки | слева 432 px = сетка 432 px; карточки 2 × 2 по 206 px; интервалы 20/20 px |
| Tablet 820 | текст над сеткой 2 × 2; карточки в ряду одной высоты |
| Mobile 390 | одна колонка, горизонтального переполнения нет |
| Preview и публичная страница | совпадают на всех трёх ширинах (и встроенный шаблон, и клон) |
| Длинный текст | высота адаптируется: 472 = 472, карточки по 226 px |
| 0–4 карточки | компоновка правильная, переполнения нет |
| Иконки и изображения | Bootstrap Icons отображаются; изображения клона `four_panels` загружены (640 px) |
| Локализованный контент | `/fr/` показывает материализованный перевод через пользовательский шаблон |
| Изоляция | автотесты; ORM, request, settings и методы `dict` недоступны |

Сравнительные скриншоты в [`cms-1.1-block-designer/`](cms-1.1-block-designer/):
- `10-preview-desktop.png` ↔ `11-public-user-desktop.png` ↔ `12-public-builtin-desktop.png`;
- `10-preview-tablet.png` ↔ `11-public-user-tablet.png`;
- `10-preview-mobile.png` ↔ `11-public-user-mobile.png`;
- `13-public-page-desktop.png` — все варианты от 0 до 4 карточек и длинный текст;
- `14-public-user-fr.png`;
- `15-preview-images.png`.

## 6. Оставшиеся ограничения

- `cases`, `gallery` и `footer` не клонируются без правки (раздел 3).
- `text_cards` (код OWNER): при 0 карточек на ширине от 992 px правая половина пустая; одна карточка растягивается на всю высоту колонки.
- В Designer нет переключателя ширины предпросмотра: iframe занимает ширину панели.
- Не поддерживаются: вложенные циклы, псевдоэлементы, `var()`, `url()`, произвольные `data-*`.
- Предпросмотр встроенного (только для чтения) шаблона по-прежнему рендерится движком хоста.
- На стенде перевод синтетический (`[translate:fr] …`); реальный провайдер не вызывался.
- Версия пакета cms не повышалась; решение о выпуске за OWNER.

## 7. Изменённые файлы

- `cms/services/user_block_renderer.py` — профиль DTL, контролируемый `safe`, атрибуты, CSS, `assemble()`/`project()`, привязка бюджета рендера к шаблону.
- `cms/services/block_templates.py` — `sample_values()` через `assemble()`, `convert_builtin()`, `BUILTIN_SAMPLE`, `profile_reference()`.
- `cms/editor/designer.py` — клонирование с преобразованием, тестовые данные встроенных шаблонов, справочник.
- `cms/templates/admin/cms/editor/designer.html` — справочник и пояснение к клонированию.
- `cms/templates/admin/cms/editor/block_preview.html` — оболочка публичной страницы.
- `cms/templates/website/blocks/text_cards.html` — код OWNER.
- `tests/test_designer_contracts.py` — новый контракт.
- `docs/EDITOR_GUIDE.md`, этот отчёт, `docs/cms-1.1-block-designer/` — скриншоты и импортируемая версия.
