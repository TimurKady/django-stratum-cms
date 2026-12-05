# CMS 1.1 — пакет A

Актуальное состояние после замечаний OWNER: [пакет A, ревизия 2](CMS_1_1_PACKAGE_A_R2.md),
`1.1.0a2`. Ниже сохранено описание первой поставки `1.1.0a1`.

Пакет A: административная оболочка Unfold, навигация, настройки и технические
разделы. Частный prerelease `1.1.0a1`; это не окончательный релиз CMS 1.1.
Работа ведётся только в самостоятельном репозитории CMS. Установка пакета в
Cortex Website, Control Plane и Profpark в этот этап не входит.

## Что доступно

- **Overview**: число страниц и неопубликованных страниц, доступные рабочие
  разделы, последние пять заданий обработки контента. Выборки зависят от прав.
- **Pages / Blocks**: существующие TreeNode и ModelAdmin формы, JSON/Ace,
  inline-формы и import/export в оболочке Unfold. Новый редактор относится к B.
- **Appearance**: две существующие публичные темы Bootswatch. Тема админки
  независима: переключается в меню пользователя внизу sidebar.
- **Settings**: название, языки, доступность сайта и предусмотренные renderer
  SEO-параметры. Смена доступности требует подтверждения. Неизвестные metadata
  и SEO-ключи сохраняются; некорректная структура JSON вызывает ошибку формы.
- **Users / Groups and permissions**: штатные пользователи, группы и Django
  Permissions. Стандартные UserAdmin/GroupAdmin получают оформление Unfold;
  зарегистрированные проектом пользовательские классы не заменяются.
- **System**: разрешённые технические формы заданий, локализованных блоков,
  словаря, batch records и расширенной конфигурации. Показаны только выбранные
  несекретные параметры переводчика. Статус конфигурации не выдаётся за проверку
  провайдера, очереди или worker. Общей очистки кеша и новых технических команд нет.

Appearance и Settings используют одни права SiteConfiguration. Это не разные
роли публикации. С теми же правами остаётся доступна расширенная форма записи.
Сохранение опубликованного контента по-прежнему немедленно меняет сайт.
Новых моделей, миграций, черновиков или workflow нет.

## Явное подключение в проекте

Установить приватный пакет с extra `editor`; для проверки из checkout:

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -e '.[editor,translator]' Pillow pytest
```

`Pillow` нужен существующему ImageField. OpenAI extra нужен только при выбранном
соответствующем backend; стенд A не вызывает внешнего провайдера.

В настройках host-проекта заменить `django.contrib.admin` на CmsAdminConfig,
сохранив остальные приложения, middleware и context processors из README:

```python
CMS_EDITOR_ENABLED = True
INSTALLED_APPS = [
    "unfold.apps.BasicAppConfig",  # именно Basic: не заменяет выбранный AdminSite
    "unfold.contrib.import_export",
    "cms.editor.apps.CmsAdminConfig",  # вместо django.contrib.admin
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "treenode", "import_export", "cms", "cms.translator", "cms.widgets",
]
UNFOLD = {
    "SITE_TITLE": "CMS",
    "SITE_HEADER": "CMS",
    "SIDEBAR": {"show_search": False, "show_all_applications": False},
}
```

В URLconf сохранить `path("admin/", admin.site.urls)` и обязательные URL виджета
дерева перед catch-all CMS:

```python
path("treenode/", include(("treenode.urls", "treenode"), namespace="treenode")),
```

Не подключать одновременно `django-admin-interface`. Ошибочное сочетание настроек
останавливает запуск с понятной ошибкой; тихого переключения интерфейса нет.
В выключенном режиме (`CMS_EDITOR_ENABLED` отсутствует/False и обычный
`django.contrib.admin`) CMS не импортирует Unfold и сохраняет прежние регистрации.
Проекты с собственным AdminSite должны явно согласовать его интеграцию; эта
поставка не переписывает сторонние регистрации автоматически.

Для собственного UserAdmin host-проект сохраняет своё управление регистрацией и
использует `unfold.admin.ModelAdmin` в наследовании согласно документации Unfold.
CMS определяет модель через `get_user_model()` / `AUTH_USER_MODEL`, не создаёт
собственных пользователей и не выдаёт разрешения автоматически.

## Изолированный стенд для приёмки

Рабочий стенд A: **http://127.0.0.1:18061/admin/** на машине разработки. Он слушает
только loopback; это не новый публичный маршрут и не изменение VPS.
Данные SQLite, media, секрет Django и журналы — в игнорируемом `.local/stand/`.
Учётная запись и пароль — в `C:\GitHub\secrets\cms-package-a-admin.txt`, вне Git.
Синтетические страницы не связаны с данными реальных сайтов.

Настройки стенда — `tests.editor_settings`; это испытательный host, не production
и не обещанный демонстрационный проект пакета D. Здесь один исходный язык `en`,
используется существующий mock backend, обработка задач синхронная. Настоящие
автопереводы этим стендом не квалифицированы.

Повторный запуск подготовленного стенда из корня checkout:

```powershell
$env:DJANGO_SETTINGS_MODULE = 'tests.editor_settings'
$env:CMS_STAND_DIR = Join-Path (Get-Location) '.local/stand'
.venv/Scripts/python -m django runserver 127.0.0.1:18061 --noreload
```

При создании другого пустого испытательного экземпляра сначала создать указанную
директорию и непубличный `django-secret.txt` со случайным ключом, затем выполнить
`python -m django migrate` и `python -m django createsuperuser` с теми же env.
Не использовать тестовые настройки или dev server в production.

## Испытания и скриншоты

Постоянные новые тесты ограничены рисками безопасности и потери host-конфигурации:
прямые GET/POST без прав, права только на чтение, CSRF, ограничение областей записи,
подтверждение доступности и сохранение неизвестных metadata. Временный браузерный
сценарий проверяет реальный login, сохранение форм и работу JS; в Git не включён.

```powershell
.venv/Scripts/python runtests.py
$env:DJANGO_SETTINGS_MODULE = 'tests.editor_settings'
.venv/Scripts/python -m django check
.venv/Scripts/python runtests.py
```

Результаты конкретной поставки и ограничения: [отчёт](CMS_1_1_PACKAGE_A_REPORT.md).
Скриншоты работающего стенда (не прежние wireframes):

- [Overview](cms-1.1-package-a/overview.png), [тёмная тема](cms-1.1-package-a/overview-dark.png).
- [Settings](cms-1.1-package-a/settings.png), [мобильная версия](cms-1.1-package-a/settings-mobile.png).
- [Appearance](cms-1.1-package-a/appearance.png), [System](cms-1.1-package-a/system.png).
- [Дерево](cms-1.1-package-a/pages.png), [форма страницы](cms-1.1-package-a/page-form.png),
  [форма блока](cms-1.1-package-a/block-form.png).
- [Import](cms-1.1-package-a/import.png), [Export](cms-1.1-package-a/export.png),
  [Users](cms-1.1-package-a/users.png), [Groups](cms-1.1-package-a/groups.png).

## Граница следующего этапа

После A — STOP до приёмки OWNER. Порядок принятого GO заменяет старую оценочную
декомпозицию §8 planning-документа:

1. A — текущая оболочка, навигация, настройки и административные разделы.
2. B — редактор страниц, блоков, меню и медиа, Drag & Drop блоков.
3. C — Block Designer.
4. D — переводы, минимальный demo, документация и подготовка Open Source.

Разделы B–D не маскируются пустыми ссылками в текущем интерфейсе. Репозиторий
остаётся приватным, публикации на PyPI или публичного релиза не выполняется.
