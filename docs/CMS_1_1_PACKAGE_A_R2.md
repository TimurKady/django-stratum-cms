# Пакет A — исправления OWNER и Translator

Версия: **1.1.0a2**. Работа ограничена пакетом A. Пакет B не начат.
Предыдущие [отчёт](CMS_1_1_PACKAGE_A_REPORT.md) и изображения сохранены как история;
актуальные скриншоты находятся в `cms-1.1-package-a-r2/`.

## Интерфейс и Appearance

- Фиолетовый default заменён графитово-синим через штатный параметр Unfold
  `COLORS` (primary/base), без перекраски компонентов CSS-селекторами.
  Appearance предлагает Graphite blue и Graphite slate. Явная host-конфигурация
  `UNFOLD['COLORS']` сохраняется, пока администратор не выбрал палитру в Appearance.
- Fieldsets используют штатный класс `tab`, связанные таблицы — `Inline.tab`.
  Вкладки добавлены в формы страниц, блоков и элементов, конфигурации, пользователей,
  групп, словаря, локализованных записей, batch records и заданий. Отдельный компонент
  вкладок и новый редактор страниц не создавались.
- Appearance содержит **Administration** и **Public Website**. Административные
  название, логотип, favicon и палитра отделены от публичных названия, логотипа,
  favicon и прежних Bootswatch-тем. Название сайта остаётся в `site_name`, темы —
  в прежних полях. Остальные значения находятся в `metadata.branding`.
- Изображения: штатные Django ImageField формы, Unfold preview/clear widget и
  `default_storage`. Доступны загрузка, preview, замена и удаление. Принимаются
  форматы, проверяемые Pillow (SVG не принимается), размер до 5 MB. Отдельных
  моделей брендинга и каталога медиа нет.
- Загрузки получают уникальные имена под `cms/branding/`. После успешного сохранения
  заменённые/удалённые управляемые файлы удаляются из storage, если они больше не
  используются четырьмя полями брендинга. Внешние и старые host-файлы не удаляются.
  Эти загрузки предназначены для брендинга, не для повторного использования как
  контентных файлов страниц.

Старые metadata и неизвестные вложенные ключи сохраняются. Без новой настройки
публичного брендинга остаются прежние title/favicon и host template overrides.
Явное сохранение Appearance с полем названия сайта включает использование
`site_name` публичным renderer. Старый POST только с темами сохраняет прежнее
поведение и название. Публичные URL, публикация, ACL и кеш-контракты не менялись.

## Settings → Translator

Вкладка доступна **только Django superuser**, включая прямые GET/POST. Обычные
staff с `change_siteconfiguration` не получают доступа к Translator; расширенная
форма также не открывает им metadata. Appearance/обычные Settings сохраняют
прежние Django model permissions.

Настраиваются реально используемые параметры:

| Параметр | Поведение |
|---|---|
| DEFAULT_TRANSLATION_ENGINE | Прежние `openai` / `mock` для синхронного пути |
| WEBSITE_TRANSLATION_MODE | Прежние `sync` / `batch`; batch по-прежнему использует OpenAI Batch API |
| TRANSLATOR_AUTOMATIC_ENABLED | Новый переключатель включения автоматики; default True сохраняет прежнее поведение |
| OPENAI_TRANSLATION_MODEL | Идентификатор модели, без самостоятельного каталога моделей |
| OPENAI_PROJECT | Существующий проект OpenAI |
| TRANSLATOR_SYSTEM_INSTRUCTION | Существующий системный промпт, с подстановкой `{language}` |
| OPENAI_TRANSLATION_REASONING_EFFORT | Прежний параметр reasoning в Responses payload |
| OPENAI_TRANSLATION_TIMEOUT / MAX_RETRIES | Таймаут и количество повторов |
| OPENAI_TRANSLATION_BATCH_WINDOW | Прежнее окно `24h` |
| API key | Заменить; пустое поле сохраняет ключ; отдельный флаг возвращает серверное значение |

Время работы не зависит от кеша настроек процесса: sync/backend, batch client и
новые задания читают значения из БД. Перезапуск web/worker после изменения этих
параметров не нужен. Серверные Django settings используются для каждого ещё не
переопределённого параметра; при первом сохранении значения фиксируются в metadata.
Существующие записи переводов и approved-приоритет сохраняются. Изменение модели
не переводит заново уже имеющийся словарь. Отключение автоматики не заменяет
локализованные записи оригиналами. Уже отправленные batch продолжают опрашиваться;
их доступность зависит от доступа текущих credentials к прежнему проекту.
Исходный LANGUAGE_CODE остаётся параметром host-проекта.

Кнопка **Check provider connection** проверяет authentication/project/model access
через штатный `client.models.retrieve()`, не генерирует текст и не сохраняет форму.
Это проверка подключения, не квалификация промпта или полного перевода. Для OpenAI
нужен extra `translator`. Тело ошибки провайдера не показывается и не журналируется.
Ссылка на проверенный контракт: [OpenAI Docs](https://developers.openai.com/api/reference/python/resources/models/methods/retrieve).

## Защита API key и обновление

Одна миграция добавляет в существующий SiteConfiguration поле
`translator_api_key_encrypted`: `editable=False`, `serialize=False`. Ключ не
хранится в metadata, не возвращается в input, LogEntry или `dumpdata`. Пустое
поле при сохранении не стирает сохранённое значение. Provider errors сохраняют
диагностический тип ошибки без секретного тела ответа.

Шифрование — стандартный Fernet из `cryptography`. По умолчанию ключ шифрования
выводится HKDF из существующего серверного Django SECRET_KEY с отдельным context.
Можно явно задать серверный `CMS_TRANSLATOR_ENCRYPTION_KEY` (Fernet key) до первой
записи. Серверный секрет не хранится в БД. При смене ключа шифрования требуется
восстановить прежний ключ либо заново ввести API key; тихой подмены на серверное
значение при ошибке расшифровки нет.

Piicrypt изучен: он использует `cryptography`, но добавил бы зависимость от другого
приватного пакета, PII key-ring и неиспользуемые здесь механизмы. Для самостоятельной
CMS выбран непосредственно `cryptography`; репозиторий piicrypt не изменён.

При обновлении тестового host: установить новый приватный пакет с `editor`
(и `translator`, если используется OpenAI), выполнить `python -m django migrate`,
затем штатно обновить процессы приложения. Это однократное обновление кода/схемы;
последующие изменения Translator применяются без рестартов. Конфигурация и данные
версии a1 сохраняются. Сторонние сайты и production этой работой не обновлялись.

## Проверки и стенд

- **PASS:** 75 SOURCE tests с editor; в прежнем режиме 63 passed и 12 editor-only
  skipped. Новые постоянные проверки защищают права, секреты, сохранность данных
  и контракт применения runtime-параметров. Проверки изображений/вкладок выполнены
  временным браузерным сценарием, без добавления поверхностных unit tests.
- **PASS:** Django check; migration check (`No changes detected`); миграция a1 → a2
  на существующем локальном стенде.
- **PASS:** сборка wheel/sdist `1.1.0a2`; отдельная установка wheel, загрузка
  AdminSite, шести шаблонов, CSS и Django check из установленного пакета.
- **PASS:** загрузка всех четырёх изображений, preview, замена, удаление и повторная
  загрузка через реальные формы. После испытания в storage осталось ровно четыре
  текущих файла; старые управляемые файлы удалены.
- **PASS:** реальные логотипы и favicon в административном и публичном интерфейсах,
  светлая/тёмная темы, HTTP 200 и загруженные изображения с ненулевым naturalWidth.
- **PASS:** fieldset/inline tabs, TreeNode, JSON/Ace, форма пользователя; мобильная
  Appearance 390 px без горизонтального переполнения; JS/HTTP-ошибок нет.
- **PASS:** положительный/отрицательный provider check с контролируемым SDK client;
  ошибку с секретом нельзя увидеть в response/logs; проверка не сохраняет форму.
- **NOT TESTED:** успешное подключение к настоящему OpenAI с действующим API key и
  настоящая генерация. На локальном host такой ключ не предоставлен. Доступен
  существующий тестовый engine; он явно подписан, успешную проверку провайдера
  не имитирует. Production/публичное развёртывание не выполнялось.

Стенд: **http://127.0.0.1:18061/admin/**, публичная страница:
**http://127.0.0.1:18061/en/**. Учётные данные администратора остаются в
`C:\GitHub\secrets\cms-package-a-admin.txt`. Для приёмки оставлены синтетические
логотипы. Реальных API keys или тестовых plaintext secrets в стенде не оставлено.

## Скриншоты работающего стенда

- Administration: [light](cms-1.1-package-a-r2/appearance-administration-light.png),
  [dark](cms-1.1-package-a-r2/appearance-administration-dark.png).
- Public Website settings: [light](cms-1.1-package-a-r2/appearance-website-light.png),
  [dark](cms-1.1-package-a-r2/appearance-website-dark.png).
- Публичный renderer: [light](cms-1.1-package-a-r2/public-light.png),
  [dark](cms-1.1-package-a-r2/public-dark.png).
- [Settings](cms-1.1-package-a-r2/settings.png), [Translator](cms-1.1-package-a-r2/translator.png),
  [промпт](cms-1.1-package-a-r2/translator-prompt.png),
  [параметры](cms-1.1-package-a-r2/translator-parameters.png).
- [Страница](cms-1.1-package-a-r2/page-form.png), [SEO](cms-1.1-package-a-r2/page-seo.png),
  [связанные блоки](cms-1.1-package-a-r2/page-blocks-tab.png).
- [Блок](cms-1.1-package-a-r2/block-form.png), [JSON](cms-1.1-package-a-r2/block-json-tab.png),
  [элементы](cms-1.1-package-a-r2/block-items-tab.png),
  [пользователь](cms-1.1-package-a-r2/user-form.png),
  [мобильная форма](cms-1.1-package-a-r2/appearance-mobile.png).

**STOP до повторной приёмки OWNER. Пакет B не начат.**

Локальные артефакты в `dist/` (без публичной публикации):

- `cms-1.1.0a2-py3-none-any.whl`, SHA-256 `12112175b986ad79b05b3614c8ffc013095446c934b89e48501a14c73665c3f3`.
- `cms-1.1.0a2.tar.gz`, SHA-256 `3dc7aa3dcbbf9494894a4e3592a5313dc8edc872da3c52b84c25ec58063abaee`.
