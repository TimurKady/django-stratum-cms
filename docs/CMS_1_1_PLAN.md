# CMS 1.1 — Editor Workspace и подготовка к Open Source

**PLANNING ONLY · SIMPLE FIRST · 5 декабря 2026 · STOP до GO OWNER.**

> Обновление после OWNER GO: начата реализация **только пакета A**.
> Принятый порядок A/B/C/D, подключение и результаты вынесены в
> [документ пакета A](CMS_1_1_PACKAGE_A.md). Ниже сохранён исходный planning-снимок;
> его оценочная декомпозиция §8 не заменяет новый порядок и STOP после каждого пакета.

Исследован `TimurKady/cms`, `main = 7f5f4dfceceba10663d492f9d901af16a69a2ddb`, версия 1.0.0. Репозиторий приватный. Это план следующей версии, не изменение или квалификация поставки cortex#3181. Здесь только документация и макеты; функциональный код, зависимости и версия не меняются. Тесты приложения, сборка пакета, внешние переводы и production не запускались.

[Макеты десяти разделов, включая Block Designer](cms-1.1-wireframes.html) — самостоятельный HTML без CDN, запросов к CMS и сохранения. Переключаются разделы, тема и ширина preview. Все данные условные; это не работающий Unfold и не результат интеграционной проверки. [PNG](cms-1.1-mockups/).

## 1. Вывод и границы

Трёхпанельный редактор реализуем внутри существующего Django Admin: Unfold, Django templates, ModelForm/inline formsets и небольшой JavaScript. SPA, frontend framework, новые сервисы и новые сущности Page/Block/Media/Translation не нужны. Совместимость Unfold/TreeNode/FlatJson требует первого прикладного spike после GO; сейчас она не проверена запуском.

Новая оболочка не должна скрывать ограничения кода:

- **Нет черновой версии опубликованной страницы.** Сохранение меняет существующие записи; `published=True` — текущий default. Не предлагать autosave или «опубликовать изменения позже». Рядом с Save явно написать о немедленном изменении опубликованного контента. Изменение default требует согласования OWNER.
- **render_rev — ревизия HTML-кеша, не оригинала перевода.** I18n-строки не содержат соответствующего source hash/revision. По updated_at или наличию строки нельзя доказать актуальность перевода.
- **WebPagePlacement не является произвольным меню.** Модель хранит page/area/order/label/icon, UNIQUE(page, area), без собственного URL и вложенности placement. В 1.1 выбор меню — корень сайта + nav/footer/sidebar. Дерево страниц показывается как контекст, nav/footer остаются текущим плоским списком.
- **redirect_to не выполняет HTTP-редирект страницы.** Оно используется при построении ссылок меню; в `cms/views/page.py` HTTP 301/302 по полю не найден. Инспектор объясняет фактический смысл. HTTP redirect management — отдельное согласованное изменение семантики.

## 2. Текущие сценарии и переиспользование

| Сценарий | Существующий код | Что требуется |
|---|---|---|
| Дерево/страница, parent/priority, публикация, visibility/groups | [WebPageAdmin](../cms/admin/webpage.py), [WebPageForm](../cms/forms.py), [WebPage](../cms/models/webpage.py) | Есть tree admin, фильтры, ModelForm. Собрать в Pages, дать понятные подписи. Сохранить slugs/URLs и правила treenode. |
| SEO, Open Graph, ссылка перехода | Те же файлы; [SiteGlobalsBuilder](../cms/services/site_globals.py), [MenuPlacementBuilder](../cms/services/menu_placements.py) | Поля есть. Разделить инспектор на Контент / Доступ / SEO / Дополнительно. |
| Блоки и элементы | [PageBlockAdmin/BlockItemInline](../cms/admin/pageblock.py), [PageBlock](../cms/models/pageblock.py), [BlockItem](../cms/models/blockitem.py) | Есть формы, позиции, Markdown → text_html, link validation. Нет целого workspace и явных clone/move действий. |
| Библиотека шаблонов | [list_templates_in](../cms/templates.py), PageBlockForm, [blocks](../cms/templates/website/blocks/) | Обнаружение `.html` и host overrides уже есть. Нужны подписи/подсказки известных шаблонов без DB-модели. `partners.htm` не попадает в скан `.html`: старые сохранённые пути сохраняются без переименования. |
| Меню | WebPagePlacementInline, PlacementManager.reorder, MenuPlacementBuilder | Отдельного workspace нет. Для sidebar существуют section/placements и fallback; удаление placement не обязательно даст пустой sidebar. |
| Машинный перевод | [services](../cms/translator/services.py), [batch](../cms/translator/batch.py), [I18nMaterializer](../cms/services/i18n_materializer.py), [PageRenderService](../cms/services/render.py) | Есть sync/batch, словарь, locks, защита approved и от позднего batch. Нужны команды и сводная проекция, не новый переводчик. |
| Ручной перевод | [I18n admin](../cms/admin/pageblock.py), [TranslationEntryAdmin](../cms/translator/admin.py), [approval](../cms/translator/approval.py) | Прямое изменение I18n не закрепляет авторитет перевода. Approved read-only в admin. Нужна тонкая координация существующих механизмов, см. §5. |
| Медиа | WebPage.og_image — ImageField; BlockItem.image и PageBlock.data.image — строки | Нет Media-модели или владельца файла. Возможны индекс ссылок и storage picker; не полноценный DAM/массовое удаление. |
| Оформление/настройки | [SiteConfiguration](../cms/models/config.py), [BootswatchThemeCatalog](../cms/themes.py), [config](../cms/services/config.py) | Есть site_name/languages/light_theme/dark_theme/site_up/metadata. Понятные поля поверх имеющихся значений, с сохранением неизвестных host keys. |
| Диагностика | [MaterializationJob](../cms/models/materialization_job.py), его [admin](../cms/admin/materialization_job.py), cache services, tasks | Есть состояния/error. Нужны локальные summaries; данных для общего «вся инфраструктура исправна» нет. |

## 3. Информационная архитектура и доступ

Все workspace — URL внутри действующего admin namespace. На каждом GET/POST — admin_view, соответствующие model permissions, проверка целевого объекта, CSRF. Скрытая ссылка не является авторизацией. Публичная visibility и административные permissions различаются; `cms/access.py`, ancestor ACL и cache isolation сохраняются.

| Раздел | Рабочая задача | Основа / доступ |
|---|---|---|
| **Overview** | Неопубликованные страницы, пропущенные переводы, последние ошибки, продолжить работу | Read-only выборки только разрешённых моделей. Без выдуманных traffic/uptime метрик. |
| **Pages** | Дерево → структура страницы → инспектор → preview | Existing view/add/change/delete permissions WebPage/PageBlock/BlockItem; раздельные проверки действий. |
| **Block Designer** | Библиотека встроенных/пользовательских шаблонов, HTML/DTL/CSS, поля, validation и preview | Только явно доверенные администраторы: отдельный grant управления BlockTemplate; не автоматически любой staff/editor. См. §11. |
| **Navigation** | Root + area; добавить страницу, label/icon, порядок и вычисленный href | WebPagePlacement permissions; изменение общего page.redirect_to дополнительно требует change_webpage. |
| **Media** | Найти используемый файл, выбрать для текущего поля | Только ссылки доступных объектов. Upload/assignment требуют change родительского объекта. |
| **Translations** | Языки, матрица page × language, оригинал/перевод, запуск/исправление | View/change I18n и TranslationEntry. Языки — change_siteconfiguration. Исходный LANGUAGE_CODE из host settings не выдаётся за изменяемое DB-поле. |
| **Appearance** | Светлая/тёмная публичные темы и предусмотренные metadata-параметры | Existing SiteConfiguration permissions. Тема редактора независима от темы сайта. |
| **Settings** | Название/SEO, режим обслуживания, ссылка на языки | Existing SiteConfiguration permissions. site_up — явное подтверждённое действие. Canonical/robots/provider credentials — действующая конфигурация host, без нового vault. |
| **Users** | Users/groups и существующие permissions | Штатные UserAdmin/GroupAdmin/get_user_model, прежние проверки привилегий. Новых CMS-пользователей нет. |
| **System** | Кеш, задания/ошибки и наблюдаемое состояние сервисов | Staff + permissions соответствующих технических моделей. Операции — разрешённые POST, без секретов в ответах. |

PageBlockI18n, BlockItemI18n, TranslationEntry, TranslationBatchItem, MaterializationJob убрать из основной редакторской навигации; нужные формы/readonly карточки оставить в System → Технические данные. Сохранить import-export и model admin для интеграторов.

Django model permissions не разделяют поля Appearance/Settings: один change_siteconfiguration позволяет изменить всю запись и через техническую форму. Не обещать publisher/translator-only роль, скрыв поле site_up. На первом этапе использовать имеющиеся доверенные группы/администраторов; если требуется другое разделение, сначала согласовать конкретные permissions, без универсального RBAC.

## 4. Pages: три панели и preview

**Слева:** дерево, поиск, корень/язык, опубликованность/ограничение доступа. Создать, выбрать parent, переместить ↑/↓. Не смешивать язык admin UI, root slug и languages сайта; существующие разные корни сохраняются.

**Центр:** выбранная страница, упорядоченные блоки/элементы, Структура / Просмотр, библиотека шаблонов. Добавить / Дублировать / Удалить / Переместить. Сначала server POST и клавиатурные ↑/↓. Native drag — только небольшое улучшение, без клиентского хранилища истины и сторонней drag-библиотеки.

**Справа:** один выбранный объект. Страница — контент/доступ/SEO/URL; блок — общие поля/шаблон/известные data keys; элемент — существующая форма/Markdown/изображение/ссылка. Неизвестный host-шаблон получает общую форму и существующий FlatJsonWidget в «Дополнительно» с ясным сообщением. Не терять неизвестные значения при смене подписи или шаблона.

Desktop: дерево 200–240 px, центр гибкий, inspector 280–340 px. Узкий экран: дерево сворачивается, панели складываются, inspector под объектом; действия доступны без hover и без общего горизонтального скролла. Стили используют Unfold tokens и обе темы.

### Сохранение и действия

- Без autosave/новой draft модели. При переходе с изменённой формой — сохранить/отменить; invalid form остаётся с ошибками в контексте объекта.
- ModelForm validation, transaction.atomic и имеющиеся save/move методы. На move проверять исходную и целевую страницу. Delete явно показывает зависимые блоки/элементы.
- Тонкий helper для clone/move/reorder, не command framework. Копировать авторские поля PageBlock/BlockItem, не jobs, approvals, кеш или I18n как будто они свежие.
- Не обходить signals через bulk_create/QuerySet.update всего контента. После переноса проверить порядок и invalidation обеих страниц. Учитывать существующие on_commit и короткие dedup locks; не отключать их глобально.
- Конкурирующие правки: под lock сверить snapshot изменяемых полей/порядка, при конфликте показать reload. render_rev не использовать как точную ревизию текста; новый version-control engine не нужен.

### Preview

Минимальный вариант — **сохранённое состояние** страницы/языка через `WebPageCacheBuilder.build_page_html()` и существующие proxies/templates. Desktop/mobile меняют ширину iframe. Несохранённый live preview не обещается; Save опубликованного материала влияет на сайт.

Для unpublished нужен небольшой admin-only endpoint: проверить права, вызвать renderer напрямую, вернуть private/no-store, не трогать public HTML cache и publication flag. На public URL `can_view_page()` остаётся прежним. `RequestContextResolver` разрешает текущую страницу по request.path: adapter должен обеспечить корректные page/root/lang и эффективный публичный путь/относительные ссылки через существующий контекст, а не считать admin URL эквивалентом public URL. Проверить unpublished root, sidebar и host overrides.

CMS допускает HTML/JS. Preview изолировать iframe sandbox без allow-same-origin и top navigation/admin DOM, с ограниченными разрешениями скриптов. Не ослаблять CSP/frame policy всего admin. Private/view-driven host pages проверить отдельно; где обычный preview неприменим, показать объяснение и разрешённый обычный просмотр, не добавлять обход ACL.

## 5. Translations: существующие возможности и необходимые дополнения

**Уже есть:** TranslationEntry(source_text/hash/lang/translated/model); APPROVED_MODEL защищён от provider overwrite и cleanup. Sync/Batch используют одну словарную власть и lock_translation_keys. TranslationBatchItem хранит исходные поля; поздний batch не записывает entity/language после изменения источника. MaterializationJob: pending, in_progress, waiting_batch, completed, completed_with_warnings, failed, failed_partial. Signals и PageContentChangeOrchestrator работают после commit. I18n save запускает HTML rebuild без обязательного повторного машинного перевода.

**Пробелы по коду:**

- Нет единой матрицы и editor-команд запуска/повтора.
- В I18n только updated_at; source revision не сохранена. WebPage.updated_at не отражает все дочерние изменения, render_rev меняется и от перевода/инвалидации.
- Материализуются PageBlock/BlockItem и разрешённые JSON keys. Динамический translate-filter для page.title/SEO/menu label не означает управляемые PageI18n/SeoI18n. Новые модели для них автоматически не вводить; в матрице различать блочный контент и строки словаря.
- Прямой I18n Save может быть перезаписан update_or_create. Approved TranslationEntry в admin read-only. CLI approve_group проверяет manifest и не является готовой web-формой с обновлением всех материализованных мест.

**Минимальный вариант 1.1:**

1. Проекция агрегирует missing I18n, словарь и jobs по реальным page/block/item. Completed job не доказывает свежесть всех языков. Без доказательства — «Требует проверки».
2. Для точного «устарел» рекомендованы **nullable source_fingerprint в двух существующих I18n-моделях**. Это техническое дополнение существующих I18n-моделей; вместе с новой записью BlockTemplate из §11 согласовывается в плане. Модели контента страниц/блоков не заменяются. Новой модели переводов/хранилища ревизий нет. Отпечаток — канонический набор переводимых исходных полей/JSON whitelist. Обход полей вынести из существующего batch/materializer, не писать новый extractor.
3. Метку ставить только после успешной полной материализации/проверенной ручной правки неизменившегося источника. Provider failure и fallback исходного текста не становятся «актуальным переводом». Старые строки — NULL без перезаписи текста и без платного backfill при migrate. NULL → unknown; нет строки → missing; hash отличается → stale; совпадает и нет пропусков → current. Pending/error показывать отдельно. Если OWNER не принимает два поля, оставить честный unknown и явно неполную функцию точной freshness.
4. Запуск ставит существующий MaterializationJob через MaterializationJobQueueService/WebsiteTaskDispatcher с выбранными языками; provider не вызывается внутри render admin. Повтор — новая штатная job, не ручное редактирование её status. Mock/отсутствие реальных настроек показывать как тестовый/ненастроенный режим, не как готовый перевод.
5. Ручная корректировка: оригинал/перевод → существующий ключ (source, lang), source/current-value guards под существующими locks → authoritative TranslationEntry → штатная материализация/HTML. Перед подтверждением показать другие места использования этой фразы. Page-only override при глобальной словарной модели не обещается.
6. Небольшой helper координирует approval/key-lock/materialization и Django LogEntry, без shell CLI из web. approve_group отказывает в произвольной замене уже approved: защиту не обходить. Для такой замены нужен явный подтверждённый revoke + новое принятие с guards; не второй статус или второй авторитет перевода.

## 6. Остальные workspace

**Navigation:** дерево страниц слева; в центре placements root/area с breadcrumb, label/icon, вычисленным href и ↑/↓; справа свойства. Existing reorder и MenuCacheKeyManager. Внешняя ссылка — существующая page.redirect_to с предупреждением об общем для страницы значении. Независимые URL и новая вложенность не входят в план.

**Media:** ссылки разрешённых WebPage.og_image / BlockItem.image / PageBlock.data.image, превью/имя/использование, выбор для поля. Storage и MEDIA_URL существующие. Гарантировать каталог *используемых* файлов; полный listdir не у всех storage поддержан — честно сообщать ограничение. Upload через storage с проверкой права/типа/размера и присвоением имеющегося поля; учесть различие файловой и DB-транзакции. Глобальное delete/rename/удаление «сирот» исключить: нет владельца файла и полного графа ссылок. Не скачивать внешний URL сервером для картинки. Старые строковые пути не переписывать.

**Appearance:** существующие Bootswatch slugs и host overrides, samples и человеческие подписи. Metadata редактировать типизированными полями с merge неизвестных keys. Raw JSON/CSS/JS — Advanced для соответствующего администратора. Admin theme не меняет SiteConfiguration.

**Overview:** фактические счётчики разрешённых published/unpublished страниц, missing/unknown переводов, ошибки jobs и ссылки на исправление. Пустая установка получает onboarding, не демонстрационные метрики.

**System:** фильтры jobs/errors/timestamps, cache/Celery/translator configuration без секретов, состояние конкретного известного page cache key. Ограниченный broker/worker probe с timeout; нет ответа → unknown/error. Без Flower/новых result backend моделей/monitoring service.

`SiteConfigurationCacheOrchestrator.invalidate_page_cache_entries()` при backend без keys вызывает cache.clear(), затрагивая namespace host. Это существующая граница совместимости. Не добавлять global clear action в UI. Для page actions использовать существующий revision bump; перед выпуском проверить config save в изолированном cache namespace. Настройки кеша Control Plane не менять.

## 7. Unfold и новые компоненты

Unfold поддерживает custom admin pages, ModelAdmin/templates/components/sidebar; есть интеграция import-export: [custom pages](https://unfoldadmin.com/docs/configuration/custom-pages/), [settings](https://unfoldadmin.com/docs/configuration/settings/), [import-export](https://unfoldadmin.com/docs/integrations/django-import-export/), [TreeNode admin](https://django-fast-treenode.readthedocs.io/admin/). Это основания проектного решения, не выполненная интеграционная проверка.

- Demo продукта использует Unfold. Существующему Website/headless consumer предложить явный opt-in `cms[editor]` + `CMS_EDITOR_ENABLED=True` на том же admin site. Opt-out сохраняет текущие регистрации. Это явный режим конфигурации, не fallback при runtime error; включение без зависимостей/правильной конфигурации даёт понятную ошибку.
- Unfold — перед django.contrib.admin в INSTALLED_APPS; import-export integration включается явно. django-admin-interface одновременно с Unfold на том же admin не активировать. Optional Unfold не должен импортироваться core при opt-out.
- Spike: TreeNodeModelAdmin/Unfold MRO, templates/media, TreeNodeForm, FlatJson/Ace/related modal, FK widgets, inline formsets, import-export, custom User, обе темы. Если TreeNode changelist adapter несовместим, выбрать простое server-rendered дерево на том же queryset/forms в custom page после анализа, без замены tree engine и без тихого fallback.
- JS — обычный статический модуль: выбор/раскрытие, dirty warning, viewport preview и при необходимости fetch HTML. Основной контракт — server forms/POST/redirect. React/Vue/node build/всеобщий JSON API не нужны.

| Переиспользовать | Добавить |
|---|---|
| WebPageForm/PageBlockForm/BlockItemInline, validators | Workspace views/templates и контекст выбранного объекта |
| Existing models/tree/save/reorder | Тонкие move/clone/reorder actions с permission/transaction/invalidation |
| Dynamic template discovery + FlatJsonWidget | Python-каталог подписей встроенных шаблонов; пользовательские определения отдельно в BlockTemplate (§11) |
| Existing Ace / Django Engine / точка block include | Block Designer, одна BlockTemplate, ограниченный DTL adapter и HTML/CSS validation (§11) |
| Renderer/proxies/template overrides/ACL | Admin preview adapter сохранённого состояния |
| Translator/approval/materializer/jobs/Celery | Матрица, запуск/retry, ручная корректировка; два согласованных fingerprints |
| Existing ImageField/строки/Storage | Проекция используемых медиа и picker, без Media model |
| Django auth/permissions/LogEntry | Sidebar и Overview/System summaries |

Будущие пути, которых нет в этом planning-коммите: `cms/editor/{admin,views,forms,actions,projections}.py`, `cms/templates/admin/cms/editor/*.html`, `cms/static/cms/editor/{editor.css,editor.js}`, editor extra в pyproject. Для согласованной freshness — узкая миграция `cms/models/i18n.py` и общая source fingerprint функция рядом с текущими i18n services. Это пакет представления/координации внутри Django, не новый сервис или frontend framework.

## 8. Этапы, критерии приёмки и оценка

Один разработчик; 1 человеко-день = 6–8 часов. Диапазоны включают целевые проверки и документацию; это оценка после чтения кода, до runtime spike. Последовательные зависимости по строкам; OSS-аудит частично независим, параллельные агенты не требуются.

| Этап после GO | Привязка к коду / результат | Приёмка | Чел.-дни |
|---|---|---|---:|
| A. Shell/совместимость | pyproject editor extra, admin entrypoint, editor admin/base template | Old data/URLs/templates, opt-out без импорта Unfold, enabled config checks; TreeNode/FlatJson/import-export/custom User, темы/клавиатура | 1–2 |
| B. Pages | Existing forms/models/admin + editor views/actions/templates/JS | Create/find/move без изменения slug; access/SEO; clone/move/delete blocks/items, порядок обеих страниц; invalid form/конфликт двух сессий; прежняя publication semantics | 4–6 |
| C. Preview/Navigation | cache_builder/request_context/menu adapters, Placement forms | Unpublished preview только admin/no-store; public ACL прежний; desktop/390px; nav/footer/sidebar/host overrides | 2–3 |
| D. Translations | Existing translator/materializer/jobs + forms/projections; согласованные fingerprints | Missing/unknown/stale/current; поздний batch; failure не current; approved manual текст переживает sync/batch; конфликты и общие фразы | 4–6 |
| E. Media/Appearance/Settings | Storage/config/theme catalogue + editor forms | Выбор без новой Media model; unsupported listing ясен; metadata/paths/темы сохранены; site_up/robots без скрытого launch | 2–3 |
| F. Overview/System/Users | Django admins/jobs/cache projections | Direct URL/POST права; technical models не в editor sidebar; unknown не healthy, секретов и global clear нет | 1–2 |
| G. Block Designer | Новая BlockTemplate, библиотека и Ace modes, ограниченный DTL/CSS adapter, dispatcher в существующем layout | DB persistence после обновления, immutable builtin, реальные preview/public render, schema/import/export; секреты/ORM/JS/CSS escape и limits; см. §11 | 8–12 |
| H. OSS/demo | demo/docs/LICENSE/notices/package metadata | Самостоятельный запуск, exact inventory, install wheel/sdist, Website compatibility fixture | 3–5 |
| **Итого** | **Ориентир 6–9 недель одного разработчика** | **25–39 человеко-дней** | **25–39** |

25–39 человеко-дней — примерно 5–8 рабочих недель. Календарный ориентир 6–9 недель учитывает время review/приёмки; это не срок до получения GO и не обещание без runtime spike.

Обязательные проверки после реализации: текущие `test_page_access.py`, `test_discovery.py`, `test_maintenance_scope.py`, `test_independence.py`; узкие новые контракты preview permissions/cache isolation, ordering/move/clone invalidation, freshness/approved authority ограничения пользовательских шаблонов из §11 и отсутствие host imports. Оформление проверять временными UI сценариями, не зеркальными unit tests. Только синтетический самостоятельный demo, не Control Plane/Profpark. Website compatibility — fixture с host overrides и сохранёнными template/URL/metadata values и встроенными шаблонами, без production DB и без вмешательства в #3181.

HTTP redirect manager, page-only translation overrides, nested menu engine, versioned drafts и DAM — вне оценки, сначала отдельное обоснование и согласование.

## 9. План Open Source выпуска

### Предварительный inventory

Сейчас нет корневого LICENSE и license в project metadata: поставка ещё не Apache-licensed. Проверены upstream документы основных прямых зависимостей и часть заголовков bundled assets; **полный exact-wheel/transitive/history audit не выполнен**. Свои файлы и зависимости сохраняют отдельные лицензии.

| Компонент | Предварительно / источник |
|---|---|
| Django | BSD-3-Clause, [LICENSE](https://github.com/django/django/blob/main/LICENSE) |
| django-fast-treenode | MIT, [metadata автора](https://pypi.org/project/django-fast-treenode/); проверить exact wheel LICENSE |
| django-import-export | BSD-2-Clause, [LICENSE](https://github.com/django-import-export/django-import-export/blob/main/LICENSE); отдельно tablib/extras |
| Python-Markdown | BSD-3-Clause, [LICENSE](https://github.com/Python-Markdown/markdown/blob/master/LICENSE.md) |
| Celery | BSD-3-Clause код; docs отдельно CC BY-SA, [LICENSE](https://github.com/celery/celery/blob/main/LICENSE) |
| OpenAI SDK optional | Apache-2.0, [LICENSE](https://github.com/openai/openai-python/blob/main/LICENSE); не условия внешнего API |
| Unfold предлагаемый extra | MIT, [LICENSE](https://github.com/unfoldadmin/django-unfold/blob/main/LICENSE.md); только OSS components |
| django-admin-interface optional | MIT, [LICENSE](https://github.com/fabiocaccamo/django-admin-interface/blob/main/LICENSE.txt) |
| Bootstrap / Icons | MIT, локальные LICENSE в соответствующих static/vendor каталогах |
| Bootswatch 5.3.8 bundled | MIT, CSS header и [LICENSE](https://github.com/thomaspark/bootswatch/blob/v5/LICENSE); проверить font imports и отдельный notice |
| Ace bundled | BSD-3-Clause, ace.js header и [LICENSE](https://github.com/ajaxorg/ace-builds/blob/master/LICENSE); учесть workers/modes |

В рассмотренных основных компонентах очевидного препятствия для Apache-2.0 собственного кода не найдено. Окончательный вывод — после проверки точных артефактов/транзитивных зависимостей/fonts/maps и происхождения выделенного кода. Подтвердить права OWNER на перепубликацию всех перенесённых Cortex файлов: отсутствие Python import этого не доказывает.

### Порядок подготовки

1. **Независимость:** существующий AST-контракт дополнить проверкой dynamic imports, URL reverse, tags/filters, middleware/context processors, JS globals, assets и env/settings. Запустить чистый demo без monorepo/PYTHONPATH Cortex. Проверить ImageField, Pillow и optional cache/broker extras при установке только заявленных зависимостей. Сейчас runtime не проверялся.
2. **Закрытый код/секреты/история:** redacted scan tracked files и всех reachable branches/tags, wheel/sdist, sourcemaps с sourcesContent, fixture/media/CI/artifacts/remote URLs. Сейчас в fetched refs один исходный commit — это не гарантия безопасности дерева или происхождения. Найденные значения не выводить в issue. При credential — согласованная ротация; private history автоматически не переписывать, force-push не использовать. Если история содержит закрытое — отдельно согласовать чистый public export/repository вместо публикации старых объектов.
3. **Нейтральность:** найдены footer default `© Cortex Team, 2026`, CortexPublicTheme/CortexToast/cortex_public_theme, cortex_toast.js, legacy project-workspace CSS, внутренние ссылки/комментарии, schema name cp_translation. Не все являются runtime dependency, но поставка ещё не нейтральна. Проверить происхождение, убрать фирменный fallback и ненужный закрытый UI из public candidate; не переименовывать сохраняемые paths/keys/hooks без анализа Website overrides. Совместимость нельзя ломать ради косметического удаления слова.
4. **Лицензии:** inventory exact wheels/static files: license/SPDX/origin ref/hash/notices, runtime/build/test/transitive extras. Затем LICENSE Apache-2.0 собственного кода, корректные THIRD_PARTY_NOTICES и при необходимости NOTICE, включённые в wheel/sdist и metadata. Этот planning-коммит их не добавляет и не считается license audit.
5. **Demo:** обычный Django project `demo/`, current renderer/admin, demo overrides отдельно. SQLite quickstart; документировать PostgreSQL и уже используемые Celery/cache/broker для async без новых сервисов CMS. Нейтральный Fieldnotes: Главная/О проекте/Контакты, hero/text/cards, собственные SVG, 2–3 языка с действующими двухбуквенными кодами. Явная идемпотентная seed_demo, не install/migrate hook. Админ через createsuperuser, без встроенного пароля или Cortex данных/оформления.
6. **Перевод demo:** optional реальные env credentials/instruction; без ключа явный ненастроенный режим и подготовленный нейтральный контент. Mock не выдаётся за реальный перевод. Provider test — согласованные синтетические тексты/ресурс; отсутствие ключа означает NOT TESTED функции, не остановку остальных работ.
7. **Документация:** buyer Installation/quickstart, Editor Guide, Configuration Reference, Theme/Block extension, Upgrade/Website Compatibility, SECURITY/CONTRIBUTING/changelog/licenses, live-save/preview/manual-authority ограничения. README «private / never published to PyPI» менять только при готовности к public release. Выбрать доступное distribution name; import/app labels и таблицы cms_* ради имени не менять.
8. **Кандидат:** constraints для demo/qualification, install из wheel и sdist в чистой среде, шаблоны/static/licenses/docs, checksums, миграция синтетических Website-совместимых 1.0 данных. В pyproject sdist include задан явно: новые docs/demo/notices потребуется включить при реализации.
9. **Публикация:** отчёт и отдельное GO OWNER на visibility/channel/public release/PyPI. До этого repository private, без upload/new release или изменения #3181; прежний 1.0.0 SHA/pin/wheel не перевыпускается.

## 10. Решение OWNER и текущий результат

Предлагается согласовать Block Designer с одной новой записью шаблона и ограниченным DTL (§11), IA/макеты, трёхпанельный editor без SPA; прежние live-save/redirect_to/menu areas; preview сохранённого состояния; media по имеющимся ссылкам без global delete; глобальную словарную власть ручного перевода; два nullable fingerprints для достоверной freshness. Если fingerprints не согласованы — только честный unknown, а не фиктивная точная актуальность.

**Сейчас:** SOURCE-анализ, IA, макеты, карта переиспользования/новых компонентов, integration plan, этапы/оценка/приёмка и OSS plan. **Не выполнены:** runtime Unfold compatibility, paid provider tests, полный license/security/history audit, demo install, physical delivery. Functional code и #3181 не меняются. **STOP до GO OWNER.**

## 11. Block Designer — дополнение OWNER

Самостоятельный десятый workspace между Pages и Navigation. Это редактор исходного HTML/DTL и CSS с библиотекой, справочником и preview, **не layout editor и не визуальный HTML-конструктор**. После первоначальной установки версии с этой функцией создавать/редактировать пользовательские шаблоны можно без изменения файлов приложения и без redeploy.

### 11.1. Что существует и почему нужна небольшая новая запись

Сегодня `PageBlock.template` — строка пути; PageBlockForm ищет файловые шаблоны через list_templates_in. `website/layout/standard.html` делает `{% include "website/blocks/"|add:block.template with data=block.data page=page %}`. В cache_builder BlockProxy/ItemProxy передают неизвестные атрибуты исходным Django-моделям через __getattr__, а контекст страницы содержит request/context processors. Ни безопасного редакторского storage, ни ограничения контекста для DB-шаблона здесь нет.

Сохранение пользовательского HTML в source/static/templates каталог контейнера не подходит: обновление уничтожит его, а общий Django loader откроет весь контекст приложения. Нельзя положить templates в metadata SiteConfiguration как большой неструктурированный словарь и считать это полноценным контролируемым объектом.

Минимальное расширение: **одна модель BlockTemplate для определения пользовательского шаблона**: UUID/immutable key, name, html_source, css_source, field_schema JSON, ограниченные synthetic sample_data, revision, updated_at. Это не новая модель контента страницы/блока. Встроенные шаблоны остаются файлами; DB-запись не может затенить их имена. Existing PageBlock/BlockItem/их I18n и данные не переносятся и не заменяются.

`PageBlock.template` по-прежнему CharField: существующие значения идут прежним файловым путём; зарезервированная форма `user:<uuid>` выбирает BlockTemplate по точному ID. Переименование display name не ломает ссылки. Обновления CMS мигрируют таблицу без seed/delete/overwrite пользовательских записей; источник истины — БД, не compiled cache. Необходимость хранения защищённого редактируемого определения прямо следует из нового требования OWNER; данная миграция только предлагается, не выполняется сейчас.

### 11.2. Библиотека и редактор

- Библиотека объединяет найденные встроенные/host-файлы (read-only) и DB-шаблоны. Фильтры Встроенные / Пользовательские, поиск, используется на N страницах. Нет кнопки «перезаписать встроенный», её запрет проверяется также сервером/import.
- Новый: пустой разрешённый HTML/DTL + CSS или «Клонировать в редактор». Копирование не изменяет original path. Встроенные `{% load website_extras %}`, `|safe` и другие расширения могут быть запрещены для пользовательского профиля: копия получает точные диагностики и требует адаптации до Save. Не обещать, что любой доверенный host template безопасно клонируется без изменений; не вырезать неподдерживаемый код молча.
- Слева библиотека; в центре вкладки HTML / CSS / Поля / Тестовые данные; справа переменные/диагностика; снизу или отдельной вкладкой desktop/mobile preview. Есть Validate, Preview, Save and apply, Import/Export. Нет drag layout, WYSIWYG, редактора произвольного Python/JS.
- Переиспользовать уже поставляемый Ace из FlatJsonWidget: добавить HTML/Django и CSS modes из той же библиотеки с notices, не второй редактор/CDN. Простое дополнение widget/form, без собственного frontend framework. Синтаксическая подсветка не считается проверкой безопасности.
- Save применяется к связанным опубликованным страницам сразу, как изменение текущего template definition. До него показать количество использований/ошибки совместимости. Конкурирующие сохранения сверять по revision под lock. Новый слой draft/publish/version-history не вводить; при необходимости сохранить прежний вариант пользователь может явно экспортировать его.

### 11.3. Разрешённые данные и типы полей

Field schema — подписи, виджеты, обязательность/подсказки/совместимые ограничения **имеющихся путей**. Например: block.title/subtitle/text; data.badge_text/image/button1_text/button1_link/section_style и остальные существующие разрешённые keys; items[].title/subtitle/text/link/link_text/image/icon. Core CharField/TextField/position/active остаются прежних типов. Типы UI: строка, многострочный текст/Markdown, media reference, link, выбор допустимого значения. Не добавлять произвольную структуру хранения, повторитель поверх нового JSON или scalar→object преобразование существующего поля.

Текущий PageBlock.clean ограничивает data whitelist, а I18nMaterializer переводит лишь определённые keys. Schema не может обойти эти правила, расширить переводимые поля одним checkbox или уничтожить неизвестные существующие значения. При изменении схемы проверить все связанные блоки и объяснить несовместимость до применения. Дополнительные data keys, если они действительно потребуются, — отдельное обоснованное расширение существующего контракта, не автоматическое свойство Designer.

Справочник генерируется из этого контракта: path/type/пример/переводимость, `block.items` как обычный список вместо ORM `.all()`, безопасные заранее вычисленные href/media_url и минимум page metadata (title/public URL/lang). Не разрешать произвольный доступ к Django полям под видом справочника.

### 11.4. Рендеринг и изоляция

**Обычный Django Template не является sandbox** — [официальное предупреждение Django 5.2](https://docs.djangoproject.com/en/5.2/topics/templates/). Доверенная административная роль нужна, но не заменяет техническое ограничение доступа. Предлагается ограниченный профиль DTL поверх того же Django Engine, не безусловная поддержка всего DTL и не новый язык/движок страниц.

1. Один небольшой block render dispatcher в текущей точке include. Built-in branch сохраняет прежний template/context/proxies; user branch получает только явную рекурсивно проверенную JSON-проекцию примитивов/list/dict из уже локализованных блоков. Никаких WebPage/BlockProxy/ItemProxy/QuerySet/Manager/callable/request/user/settings/csrf_token/context processors в пользовательской ветке.
2. Отдельный Django Engine для user branch: без app/filesystem loaders и host libraries/context processors. **Engine(builtins=[]) само по себе не удаляет стандартные builtins:** на spike проверить фактический default_builtins/Library и настроить именно allowlist до compile. Иначе `{% load %}` может выполниться раньше post-compile проверки. Не использовать Engine.get_default()/обычный render_to_string с исходным контекстом для user HTML.
3. Стартовый профиль: variables, if/else, for/empty по перечисленным спискам и небольшой набор безопасных formatting filters. Для Markdown допустим один явно разрешённый filter поверх существующего render_block_item_markdown с последующей HTML sanitization; произвольного safe и доступа к исходному ORM text_html не предоставлять. Разрешённые paths/loop locals проверяются при compile; обращения к произвольным атрибутам/методам/dunder не допускаются. Запрещены load/include/extends/debug/url/csrf/ssi, произвольные tags/filters, safe/autoescape off, рекурсия и динамические имена шаблонов. Не регистрировать весь website_extras/translator_filters ради одного helper: ссылки вычислять существующей чистой логикой до проекции.
4. HTML — явный whitelist элементов/атрибутов и URL schemes, autoescape включён. Запрет script, inline event handlers, style из HTML, srcdoc, iframe/object/embed/form, активных SVG и опасных URL. Проверять и template structure, и фактический rendered HTML: динамические значения не должны создавать новые опасные sinks. Ошибка даёт диагностику и отказ сохранения/применения, не молчаливое «починили» удалением куска. Доверенные builtin templates этой новой политикой не переписываются.
5. CSS хранится отдельно, не шаблонизируется. Нужен CSS parser, не regex prefix: допустимые selectors AST привязываются к уникальному wrapper данного PageBlock, включая каждую ветку selector list и разрешённые вложенные @media. Запрет глобальных @import/@font-face/@page/@keyframes, escaping selectors/host roots, внешних url()/executable constructs; ограничить свойства, позволяющие overlay/выход из контейнера. Wrapper с containment/paint clipping и isolation. «style scoped» или простой класс без проверки не объявлять изоляцией. Две копии одного шаблона получают разные scopes.
6. Ограничить размер кода/данных/результата, глубину loop/структур и суммарное число итераций. Запрещённые loaders/теги исключают рекурсивные include; bounded JSON lists и allowlist loops позволяют заранее оценить budget. Одного таймера после render недостаточно. Конкретные лимиты зафиксировать на security spike и применять к реальным данным, не только sample preview; превышение — явная ошибка, не усечение данных.
7. Компиляция и validation повторяются на сервере для save/import, а при runtime используется тот же проверенный профиль/policy version. Cache идентифицируется template UUID + revision + policy version. При update политики проверить сохранённые определения; не падать обратно на неограниченный Engine и не подставлять builtin вместо invalid custom template.

Для разбора/проверки HTML/CSS допустимы небольшие поддерживаемые библиотеки вместо самодельного санитайзера; кандидаты: [nh3 (MIT)](https://github.com/messense/nh3/blob/main/LICENSE) и [tinycss2 (BSD-3-Clause)](https://github.com/Kozea/tinycss2/blob/main/LICENSE). Это предложенные зависимости с последующей проверкой возможностей/точных лицензий, **не готовая гарантия безопасности**. CSS selector validation и template AST policy всё равно надо реализовать/проверить. Новые сервисы, контейнеры sandbox и удалённое исполнение не предлагаются; полный произвольный DTL без ограничений не совместим с заявленной защитой в том же процессе.

В `website/layout/standard.html` заменить только место include на общий dispatcher. WebPageCacheBuilder, локализация, cache policy и весь pipeline страниц остаются. Host layout override должен включить этот hook, если consumer хочет DB-шаблоны; проверить совместимость и явно сообщить отсутствие hook, не создавать global DB loader, который передаст custom template весь request. Это одноразовая интеграция версии CMS; дальнейшие изменения DB-шаблона не требуют redeploy.

### 11.5. Перевод, preview, validation и жизненный цикл

- **Автоперевод:** HTML/CSS/schema не отправляются provider. Переводимый текст хранится в прежних PageBlock/BlockItem/allowed data keys; существующий materializer даёт user branch уже локализованные примитивы. Человеческие строки, зашитые прямо в HTML, не переводятся автоматически: Designer предупреждает и предлагает перенести их в поле. Не вызывать translate filter/provider из render. Layout/CSS edit повышает page render revision, но не запускает перевод неизменившегося содержимого.
- **Preview:** synthetic sample_data проверяются той же schema, проходят тот же dispatcher/ограниченный Engine/CSS policy, что и опубликованная страница. Это реальный block renderer CMS в admin-only no-store iframe, а не вторая HTML-имитация. Несохранённый template можно Validate/Preview в памяти, без записи и без изменения связанного PageBlock; в отличие от контентного Pages preview это безопасная отдельная операция на проверяемом коде. Built-in preview использует нынешнюю доверенную ветку. Admin iframe из §4 остаётся изолированным.
- **Проверка до Save:** parse/compile, paths/types/filters/tags, HTML/CSS policy, synthetic render, loop/output budgets; проверка schemas существующих использований. Показать конкретную строку/поле и причину. Те же правила при import и runtime, а не только в JavaScript. Нет миграции в live-применение недопустимой копии builtin.
- **Применение:** transaction/revision guard; затем invalidate/bump revisions всех страниц с точным PageBlock.template=user:<uuid> через существующие механизмы/on_commit и очереди. Не очищать global cache. Разные web workers должны увидеть новую revision; состояние job показывается существующим System. Сам definition остаётся в БД после обновления, даже если compiled cache очищен.
- **Удаление:** запрещено, пока шаблон используется PageBlock; предложить явно переназначить. Никакой автоматической подмены другим шаблоном или удаления контента.
- **Import/export:** один ограниченный UTF-8 JSON с format_version, name, html_source, css_source, field_schema и synthetic sample_data; не ZIP, не Python, не template path для записи на диск. По умолчанию import создаёт новую UUID-запись, не затеняет builtin или существующую запись. Явная замена выбранного custom template требует change permission, revision guard, полной validation и подтверждения использований. Export не включает контент страниц, пользователей, секреты, jobs или compiled cache. Импортированный образец не становится доверенным только из-за происхождения файла.
- **Права:** новая модель даёт отдельные Django add/change/delete/view_blocktemplate permissions; выдавать их только явно доверенной группе/администраторам, не автоматически staff/обычным редакторам. Возможность *выбрать* проверенный template для PageBlock не даёт права менять его код. Django LogEntry фиксирует операции, без содержимого секретов/полного rendered context.

### 11.6. Карта изменений, критерии и оценка

Предложенные новые пути: `cms/models/blocktemplate.py` + узкая миграция; `cms/services/block_templates.py` (catalogue/lookup/revision/import/export), `cms/services/user_block_renderer.py` (Django Engine policy/JSON projection/validation), admin forms/views/templates для Block Designer, дополнительные Ace modes; один dispatcher tag и hook `website/layout/standard.html`. Existing PageBlockForm получает объединённый выбор, не новый content model. Исходники этих компонентов сейчас не создаются.

Обязательная приёмка после GO:

1. Создать template с нуля и из builtin-copy, отредактировать HTML/CSS/fields; встроенный файл неизменен, имя нельзя затенить через POST/import.
2. Выбрать custom template у существующего PageBlock, EN/RU/TR содержимое проходит прежний materializer. Preview и public renderer совпадают на одинаковых данных, в desktop/mobile и двух экземплярах блока.
3. Сохранённая DB-запись и ссылки PageBlock переживают смену CMS image/package и очистку compiled cache; после изменения кода кеши всех использований корректно меняются без redeploy.
4. Незарегистрированные paths, request/settings, связанные ORM-объекты, methods/dunder, load/include/extends, unsafe filters/HTML/URLs/CSS, import payload и resource exhaustion не проходят. Подставить sentinel secret в host settings/context и подтвердить его отсутствие в output/errors/export; не использовать реальные секреты. Preview не исполняет код в admin DOM. Это постоянные критические security contracts, не тесты цвета кнопки.
5. Неавторизованный staff получает отказ на editor, validate, preview, save и import/export endpoints; concurrent revision mismatch даёт конфликт; запрещено удаление используемого template.
6. Import/export roundtrip, неизвестный format_version, size/schema/field-type errors; данные BlockItem/PageBlock не теряются и не преобразуются скрытно.

**Добавка 8–12 человеко-дней**, включая security spike и узкие постоянные контракты; общий план обновлён до **25–39 дней, ориентир 6–9 недель одного разработчика**. Если необходим полный unrestricted DTL, исполняемый JS, произвольные новые data types или встроенный визуальный layout builder, это другой уровень архитектуры/угроз; текущий план этого не обещает. Ограниченный DTL-профиль и одна модель определения — конкретное предложение для согласования OWNER.

### Проверка материалов планирования

Локальный HTML-макет просмотрен браузером: 10 разделов, светлая/тёмная тема, переключение ширины Pages preview и вкладок Block Designer; Pages/Block Designer при 390 px без горизонтального переполнения документа. Подготовлены и визуально просмотрены PNG: [Pages](cms-1.1-mockups/pages-light.png), [Block Designer](cms-1.1-mockups/blockdesigner.png), [mobile](cms-1.1-mockups/blockdesigner-mobile.png), а также Navigation/Translations/dark/CSS. Это проверка документационных макетов, не UI/функциональные испытания CMS.
