# CMS 1.3.0 — Gate 1: аудит v1.2.1, матрица переноса, план миграции

Issue: TimurKady/cms#5. Baseline: тег `v1.2.1` (= `main` 988fdfe). Статус: **Gate 1 — PASS,
GO FOR IMPLEMENTATION (OWNER, 2026-12-16).** Решения OWNER — §9; при расхождении с §§1–8
действует §9. STOP: GitHub Actions, merge в `main`, релиз, production deployment.

Примечание: в репозитории CMS нет `AGENTS.md`. Действую по правилам issue и по прецеденту
issue #3 (ветка `issue-N-*`, PR, документы в `docs/`). Если AGENTS.md должен браться из другого
репозитория — укажите.

## 1. Как устроено сейчас (v1.2.1)

Три источника публичных настроек, склеиваемые на каждом запросе в
`cms/services/site_context.py:context_for_page`:

1. `SiteConfiguration` (singleton pk=1) — поля + JSON `metadata`.
2. `SiteProfile` (OneToOne к корню) — значения-**overrides**: `NULL`/`""` означает «наследовать singleton».
3. `WebPage` — SEO/OG-поля каждой страницы.

Редактирование публичных свойств разбросано: Settings (`site_name`, `languages`, `site_up`, SEO),
Appearance («Public Website»: `site_name`, logo, favicon, темы), Sites (те же поля как overrides),
редактор страницы (SEO/OG), «Advanced site configuration» (сырой JSON). Одно и то же свойство
редактируется в 2–3 местах — это и есть проблема, которую решает 1.3.0.

Попутные находки (влияют на план):

- `og:image` и `meta_keywords` **нигде не выводятся** (ни CMS `website/base.html`, ни Website
  `cortex_site/templates/website/base.html`). `WebPage.og_image` используется только как ссылка
  на медиа (`services/media_library.py`).
- `canonical` и `og:url` уже индивидуальны (путь запроса), но для страниц без canonical host
  строятся от Host запроса, а не от сайта.
- Website Cortex Suite **переопределяет** `website/base.html` и читает напрямую `page.seo_title`,
  `page.meta_description`, `page.og_title`, `page.og_description`, `site_title`, `seo.*`,
  `public_branding`. Это публичный template-контракт: его нельзя сломать в 1.3.0.
- JSON-LD жёстко типизирован как `SoftwareApplication` для всех сайтов (наследие Cortex).
- Заголовок сайта (`_fetch_site_title`) имеет 6-ступенчатый fallback, включая тему
  `django-admin-interface` и `CMS_DEFAULT_SITE_TITLE`.
- Глобальный список языков (`SiteConfiguration.languages`) используется не только сайтом, но и
  workspace переводов / correction / рендер без страницы (`get_active_languages()` без `page`).

## 2. Матрица переноса полей

Обозначения: **P** — SiteProfile; **A** — Appearance (админка); **S** — Settings (глобально);
**H** — host-проект; **D** — deprecated: поле остаётся физически, не редактируется в UI, читается
только миграцией/переходным fallback, удаляется не раньше 1.4 после квалификации.

### 2.1 `SiteConfiguration` — колонки

| Поле | Сейчас редактируется | Владелец 1.3.0 | Перенос |
|---|---|---|---|
| `site_name` | Settings, Appearance, Advanced | P `site_name` | материализация (§4); глобальное → D |
| `languages` | Settings, Advanced | P `languages` | материализация; глобальное → D |
| `light_theme`, `dark_theme` | Appearance, Advanced | P | материализация в фактически отрисовываемый slug; → D |
| `site_up` | Settings (с подтверждением), Advanced | P `site_up` | материализация; → D |
| `translator_api_key_encrypted` | Settings › Translator | S | без изменений |
| `metadata` | Advanced (superuser) | S (только системные ключи) | см. 2.2 |

### 2.2 `SiteConfiguration.metadata` — ключи JSON

| Ключ | Читает | Владелец 1.3.0 | Перенос |
|---|---|---|---|
| `branding.administration.title/logo/favicon/palette` | `editor/site.py` (Unfold) | A | без изменений |
| `branding.public_website.title` | site_globals, context_for_page | P `title` | материализация; → D |
| `branding.public_website.logo/favicon` | site_globals | P `logo`, `favicon` (+`favicon_mode`) | материализация, пути файлов сохраняются |
| `branding.public_website.use_site_name` | site_globals | — | учитывается при вычислении `title`; → D |
| `seo.brand_name` | services/config | P `brand_name` | материализация; → D |
| `seo.default_description` | services/config | P `default_description` | материализация; → D |
| `seo.x_default_language` | services/config, site_context | P `x_default_language` | материализация с clamp к языкам сайта |
| `maintenance_message` | middleware | P `maintenance_message` (новое) | копия; → D |
| `translator.*` | translator/config | S › Translator | без изменений |
| прочие/неизвестные (напр. `qualification`) | — | S (Advanced) | сохраняются как есть |

### 2.3 `SiteProfile` (сейчас overrides)

| Поле | Семантика 1.2.1 | Семантика 1.3.0 |
|---|---|---|
| `root` | OneToOne к корню | без изменений; смена только superuser при наличии host |
| `canonical_host` | NULL = без домена | без изменений (DNS/TLS/алиасы — H); правка только superuser |
| `site_name` | NULL наследует, `""` подавляет | собственное значение, обязательно |
| `title` | NULL наследует | собственное значение (заголовок в шапке/`<title>`) |
| `light_theme`, `dark_theme` | `""` наследует | собственный slug, `b` = Bootstrap |
| `logo` | NULL наследует, `""` скрыт | путь или `""` (нет логотипа) |
| `favicon` | NULL наследует, `""` скрыт | путь + новое `favicon_mode` = default / custom / none |
| `brand_name`, `default_description` | NULL наследует | собственные (вкладка SEO) |
| `languages` | `""` наследует | собственный CSV, обязательно |
| `x_default_language` | `""` = из metadata/en | обязательно, ∈ `languages` |
| `site_up` | NULL наследует | bool, обязательно; смена — с подтверждением |
| новые | — | `maintenance_message`, `og_image` (путь, ссылка на медиа), `favicon_mode` |

Override/Inherit-флажки и `effective_values` в форме/админке удаляются.

### 2.4 `WebPage`

| Поле | Выводится сейчас | 1.3.0 |
|---|---|---|
| `title`, `slug`, `template`, `priority`, `parent` | да | Content |
| `visibility`, `published`, `allowed_groups` | — | Access |
| `redirect_to`, `assets`, `created_at/updated_at` | — | Advanced |
| `seo_title` | `<title>`, og:title fallback | убрать из редактора; см. конфликт K1 |
| `meta_description` | description, og:description fallback | убрать из редактора; K1 |
| `og_title`, `og_description` | og:* | убрать из редактора; K1 |
| `og_image` | **не выводится**, только media-ссылка | убрать из редактора; ссылка на медиа продолжает учитываться |
| `meta_keywords` | **не выводится** | убрать из редактора; данные сохраняются |

### 2.5 Остаётся у host-проекта (без изменений)

`LANGUAGE_CODE` (исходный язык CMS, показывается в Settings read-only), `ALLOWED_HOSTS`,
`CSRF_TRUSTED_ORIGINS`, `CMS_LEGACY_HOST`, `CMS_RESERVED_HOSTS`, `CMS_PRIVATE_ROOTS`,
`CMS_MAINTENANCE_*`, `CMS_DEFAULT_SITE_TITLE`/`CMS_DEFAULT_BRAND_NAME` (только как начальные значения
нового профиля), DNS/TLS/алиасы/прокси.

## 3. Целевая архитектура и интерфейс

- **Глобальная конфигурация** = Settings (General: исходный язык read-only, системные параметры;
  Translator: провайдер/ключ, superuser) + Appearance (только админка: заголовок, logo, favicon,
  палитра) + Advanced JSON (superuser). Никаких публичных свойств сайта.
- **SiteProfile** — единственный источник публичных свойств корня. Вкладки:
  General (root, site name, canonical host, languages, default language, public site available
  с подтверждением), Appearance (title, светлая/тёмная тема, logo, favicon), SEO (brand name,
  default description, x-default), Open Graph (изображение по умолчанию; og:site_name = site name).
  `maintenance_message` — в General рядом с доступностью.
- **WebPage** — структура и содержание. Корень: Content | Access | Site Profile | Advanced;
  дочерняя: Content | Access | Advanced. Вкладка Site Profile показывает статус профиля, кнопку
  «Создать» (если нет и есть право add) и ссылку на редактирование. Сама форма — одна:
  `SiteProfileAdmin` (`cms/siteprofile_form.py`), из любой точки входа (Sites или страница). Для
  служебных корней (`CMS_PRIVATE_ROOTS`) — пояснение и ограничения как сейчас (без домена).
- **Навигация**: Overview, Sites, Pages, Blocks, Translations, Menus, Media, Block Designer,
  Appearance, Settings (`cms/editor/site.py`). Sites — список профилей + «корни без профиля»
  с действием «Создать профиль», переход к корневой странице.
- **Runtime**: `context_for_page` читает только профиль (1 запрос вместо 2); singleton не
  участвует. Для корня без профиля — переходный fallback (§5), помеченный deprecated.
- **Метаданные страницы** формируются автоматически (сервис `page_meta`, кэшируется вместе с HTML):
  - `<title>`: корень — `profile.title`; дочерняя — `«page.title | profile.title»` (текущий формат);
  - description / og:description: выдержка из первого текстового блока страницы на языке запроса
    (i18n-таблицы), до ~160 символов, иначе `profile.default_description`;
  - canonical = og:url = `public_url(page, lang, absolute=True)` от canonical host профиля,
    без host — от Host запроса (как сейчас);
  - og:title = заголовок страницы; og:site_name, og:locale, og:image = `profile.og_image`.
  - Template-контракт: новый контекст `page_meta`; старые `seo`, `site_title`, `public_branding`
    сохраняются для переопределённых шаблонов (Website), `page.seo_title` и т. п. физически
    остаются (см. K1).
- **Языки CMS-уровня** (workspace переводов, correction, рендер без страницы) = объединение
  языков всех профилей (+ legacy-fallback); отдельной глобальной настройки не вводится.
- **Кэш**: ключи уже содержат `site.revision`; ревизия = root + host + `profile.revision`.
  Сохранение профиля инвалидирует только свой сайт (сигнал `handle_profile_change` существует);
  rewarm, привязанный к сохранению singleton, переносится на сохранение профиля.

## 4. Миграция 1.2.1 → 1.3.0

Ключевое решение: **материализовать значения в существующие колонки профиля**. Материализованное
значение в 1.2.1 — это явный override, поэтому 1.2.1 рендерит такой профиль идентично. Это даёт
простой и проверяемый rollback.

1. `0008_siteprofile_own_values` (schema): добавить `maintenance_message`, `og_image`,
   `favicon_mode` с `db_default` (чтобы код 1.2.1 мог писать в таблицу после code-only rollback).
   Существующие колонки остаются nullable на уровне БД; обязательность — в форме и `clean()`.
   NOT NULL — в 1.4 после квалификации.
2. `0009_materialize_site_profiles` (data, идемпотентная): для каждого существующего профиля
   вычислить эффективные значения **той же логикой, что 1.2.1** (снимок функции в миграции, без
   импорта runtime-кода) и записать их:
   - темы → фактический slug после `_resolve_theme_slug` (глобальный NULL → `b`/`darkly`);
   - title → результат `_fetch_site_title` (включая `use_site_name`, admin_interface, default);
   - logo/favicon → эффективный путь; favicon: глобальный отсутствует → `favicon_mode=default`,
     скрыт → `none`, путь → `custom`;
   - x_default → эффективное значение с clamp к языкам (как в `context_for_page`);
   - `maintenance_message` ← singleton.
   Reverse: noop для значений (они валидны в 1.2.1), откат `0008` удаляет новые колонки.
3. Legacy-инсталляции без профилей (в т. ч. Website Cortex Suite) — см. K2.
4. Ничего не удаляется: колонки и ключи singleton, SEO/OG-поля страниц, файлы branding,
   ссылки на медиа. ID страниц, дерево, блоки, i18n, меню, ACL, URL не трогаются.
5. `canonical_host` не заполняется никогда → доменная маршрутизация не активируется.
6. Команда `manage.py cms_site_profiles_report [--json]`: для каждого корня — профиль/legacy,
   материализованные значения, конфликты (§6), сравнение старых и новых метаданных страниц
   (K1). Запускается до и после upgrade; используется в приёмке.

### Rollback

- Основной: backup БД (pg_dump) + медиа до upgrade; restore + переустановка 1.2.1.
- Без restore: `migrate cms 0007` + установка 1.2.1. Материализованные профили отображаются
  1.2.1 идентично; правки, сделанные в 1.3.0 в профилях, сохраняются (они тоже overrides);
  правки singleton не делались. Профили, созданные в 1.3.0 для legacy-корней, работают в 1.2.1
  (host NULL). Проверяется локально в рамках gate 3.

## 5. Переходная совместимость

- Корень без профиля рендерится из legacy-полей singleton ровно как в 1.2.1 (существующая ветка
  `context_for_page`, вынесенная в `legacy_site_context`, deprecated). В Sites и Overview такой
  корень помечается «Настройки сайта не перенесены — создать профиль».
- «Создать профиль» предзаполняет форму эффективными значениями (тот же код, что в миграции).
  После сохранения значения собственные, связь с singleton отсутствует.
- Fallback удаляется в 1.4 вместе с legacy-полями.

## 6. Конфликты и решения для OWNER

**K1. Существующие SEO/OG данные страниц.** Варианты:

- (a) *Рекомендую.* Генератор использует только автоматические метаданные. Поля страниц
  сохраняются в БД, не редактируются и не читаются CMS. Отчёт (§4.6) показывает все страницы с
  непустыми legacy-значениями и разницу старый/новый вывод. Root-страница: непустой
  `meta_description` переносится в `profile.default_description`, если тот пуст; при расхождении —
  в отчёт, без перезаписи.
- (b) Переходно: непустые legacy-значения продолжают выводиться (read-only, видны в Advanced
  с действием «Очистить»), новые страницы — автоматически.
- (c) Как (a), но курированный `meta_description` дочерних страниц продолжает использоваться как
  description (единственное поле, которое генератор не восстановит из содержания).
Нужен выбор. Учтите: Website читает `page.seo_title` и др. в своём шаблоне напрямую, поэтому его
вывод не изменится до обновления consumer-шаблона (отдельный GO по vps-1#76 / следующей задаче).

**K2. Legacy без профилей.** Рекомендую: миграция `0009` автоматически создаёт профиль (host NULL)
**только** при однозначности — ровно один корень, не служебный, профилей нет. Website Cortex Suite
по SOURCE попадает в этот случай (qualification fixture: один корень `slug=None`;
`CMS_PRIVATE_ROOTS` в settings не задан). Фактическая БД не проверялась — подтвердить dry-run
отчётом на копии БД при отдельном GO. Иначе (несколько корней, языковые корни `en/ru/...`,
частичные профили) — ничего не создаётся, работает fallback §5, администратор явно выбирает,
каким корням создать профиль. Альтернатива: никогда не создавать автоматически, только явно.

**K3. Служебные корни.** Им тоже нужны темы/branding (консоль). Рекомендую: профиль для
служебного корня разрешён вручную (без домена, как сейчас), автоматически не создаётся; без
профиля — fallback §5.

**K4. Заголовок vs название.** Сохранить два поля: `site_name` (General; og:site_name, страница
обслуживания, JSON-LD по умолчанию) и `title` (Appearance; шапка и суффикс `<title>`). Отдельное
`brand_name` (SEO) оставить. Альтернатива — свернуть `title` и `brand_name` в `site_name`;
это изменит вывод для профилей, где они различаются.

**K5. Пустые/невалидные материализованные значения.** Если эффективный `site_name` пуст или
x-default вне языков — миграция материализует фактический вывод 1.2.1 (не ломает рендер),
отчёт помечает профиль; форма потребует исправления при следующем сохранении.

**K6. Создание сайта в Sites.** Рекомендую форму «Add site»: выбрать корень без профиля или
создать новый корень (title/slug) в той же транзакции. Альтернатива — только существующие корни.

**K7. JSON-LD `SoftwareApplication`.** Вне scope; оставить как есть (brand name из профиля), либо
вынести тип в SEO-вкладку профиля. Рекомендую оставить и записать в follow-up.

## 7. Точки изменения

`cms/editor/site.py` (навигация, Sites, Settings/Appearance), `cms/editor/forms.py` (удалить
публичные поля), `cms/siteprofile_form.py`, `cms/admin/siteprofile.py`,
`cms/models/siteprofile.py`, `cms/models/config.py` (deprecated), `cms/services/site_context.py`,
`cms/services/branding.py`, `cms/services/config.py`, `cms/services/site_globals.py`,
`cms/services/langs.py`, `cms/middleware.py` (maintenance_message), `cms/admin/webpage.py`,
`cms/forms.py`, `cms/editor/content.py` + шаблоны редактора, `cms/templates/website/base.html`,
`cms/admin/config.py`, `cms/services/config_cache_orchestrator.py`, миграции 0008/0009, команда
отчёта, `docs/CONFIGURATION.md`, `docs/UPGRADE.md`, `docs/EDITOR_GUIDE.md`.

## 8. План gates 2–5 после согласования

2. Реализация по согласованным K1–K7 (миграции → runtime → формы/админка → редактор → шаблон).
3. Локально: полный набор тестов на PostgreSQL; новые контрактные тесты (матрица материализации,
   независимость двух сайтов, ACL вкладки Site Profile, индивидуальные метаданные, rollback
   0009→0007 с рендером 1.2.1); сравнение hot HTML и числа SQL с baseline v1.2.1; браузерная
   проверка светлой/тёмной темы на двух сайтах; backup/restore.
4. Документация.
5. Представление CMS 1.3.0 к квалификации. Без GitHub Actions, релиза, Website, TR-1, Profpark.

## 9. Решения OWNER (Gate 1 — PASS)

| Вопрос | Решение |
|---|---|
| K1 SEO/OG | Вариант (a): только автоматические метаданные страниц. Старые значения сохраняются в БД, исключены из редактирования и рендеринга. Отчёт о различиях. |
| K2 Legacy | Автосоздание профиля только при однозначной идентификации публичного корня. Fallback — исключительно для legacy-инсталляций. |
| K3 Служебные корни | Профиль только вручную, без доменной привязки. |
| K4 Названия | `site_name`, `title`, `brand_name` сохраняются; назначение и места использования объясняются явно. При создании сайта `title` и `brand_name` заполняются из `site_name`, после создания независимы. |
| K5 Невалидные значения | Сохраняются без потерь, фиксируются в отчёте; повторное сохранение через редактор без исправления запрещено. |
| K6 Создание сайта | Sites — основная точка создания сайта; корень и профиль создаются атомарно. |
| K7 JSON-LD | Отдельная задача. |

Дополнительные требования:

1. Legacy fallback — временный механизм, не штатный режим. Администратор видит публичные корни
   без собственного профиля и может завершить переход.
2. Контракт шаблонов Website сохраняется, но SEO/OG в существующем контексте (`seo`,
   `site_title`, `public_branding`, `page.*`) вычисляются новым механизмом.
3. Языки переводчика = объединение языков профилей; для legacy-корней — их действующие языки.
   Глобальной настройки нет.
4. Rollback: основной вариант — code-only откат пакета без обратной миграции, если он проходит
   испытания. Утверждение об идентичности рендеринга 1.2.1 требует доказательства: 1.2.1 не
   учитывает `favicon_mode`, `maintenance_message`, `og_image`; `migrate cms 0007` уничтожит их.
   Последствия документировать.
5. Миграция никогда не открывает автоматически ранее закрытый сайт.
6. Описание страницы из первого текстового блока — без HTML, служебных элементов и
   неопубликованного контента. Никаких дополнительных SQL-запросов на hit горячего HTML-кэша.
7. Advanced JSON не должен позволять редактировать deprecated публичные параметры.
