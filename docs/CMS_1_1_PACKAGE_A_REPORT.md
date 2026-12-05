# Приёмка CMS 1.1 — пакет A

После замечаний OWNER выпущена [ревизия A/R2](CMS_1_1_PACKAGE_A_R2.md).
Этот документ сохраняет результаты первой поставки a1.

Дата: 5 декабря 2026. Основа: `16ac309` в `TimurKady/cms`, ветка `main`.
Результат: частный prerelease `1.1.0a1`, готов к приёмке OWNER.
Инструкция подключения и полный набор скриншотов: [пакет A](CMS_1_1_PACKAGE_A.md).

## Реализовано

Unfold включается явно через extra `editor`, флаг и штатный Django AdminConfig.
Один AdminSite, существующие административные URL, модели и формы. Навигация:
Overview, Pages, Blocks, Appearance, Settings, Users, Groups and permissions,
System. Неразработанных разделов и заглушек в меню нет.

Настройки и оформление редактируют имеющийся SiteConfiguration. SEO имеет
именованные поля вместо обязательного ручного JSON. Неизвестные host-ключи
сохраняются. Смена публичной доступности требует подтверждения; сохранение
записывается в Django LogEntry. Доступ проверяется и на прямых URL/POST,
а не только при отображении sidebar.

Для совместимости добавлены узкие адаптеры TreeNode/Unfold (разметка списка,
селекторы bulk actions) и поля перенаправления штатного Django LoginView.
Исправлена проверка подключения необязательного admin-interface в signals:
его отсутствие больше не мешает самостоятельному запуску.

## SOURCE и локальный стенд

| Проверка | Результат |
|---|---|
| Django check, старый и новый admin | PASS |
| Обычный режим без импорта Unfold | PASS; 63 passed, 7 editor-only skipped |
| Полный suite с Unfold | PASS; 70 passed |
| Прямые GET/POST без прав, view-only, Django Groups, CSRF | PASS |
| Раздельные поля Appearance/Settings, сохранение metadata, подтверждение site_up | PASS |
| makemigrations --check --dry-run | PASS; No changes detected |
| Настоящий браузер: login → Overview | PASS; в том числе прямой /admin/login/ |
| Сохранение настроек и публичной темы, последующее восстановление | PASS |
| TreeNode: expand/collapse, общий и отдельный выбор строк, счётчик | PASS |
| Форма дочерней страницы: сохранение title без изменения заполненного slug | PASS |
| FlatJson/Ace: изменение JSON, submit с inline-формой, чтение сохранённого значения | PASS |
| Переключение тёмной темы через меню пользователя и после reload | PASS |
| 11 административных экранов, загрузка ресурсов | PASS; HTTP 200, JS-ошибок нет |
| Мобильная форма Settings 390 px | PASS; горизонтального переполнения нет |
| Wheel и sdist из исходников | PASS |
| Установка wheel отдельно от source; AdminSite, 6 шаблонов, 2 CSS, Django check | PASS |
| git diff --check | PASS |
| GitHub visibility | private; не менялась |

Среда проверки: Windows, Python 3.12, Django 5.2.20, Unfold 0.110.1,
django-fast-treenode 3.2.10, django-import-export 4.4.6, SQLite, Chromium/Playwright.
В suite остаётся прежнее предупреждение о CheckConstraint.check перед Django 6;
попутная миграция этого API не выполнялась.

Рабочий стенд оставлен для OWNER: **http://127.0.0.1:18061/admin/**.
Учётные данные: `C:\GitHub\secrets\cms-package-a-admin.txt`.
Пароль, SQLite, ключ Django и журналы в Git не включены.
Браузерные проверки возвращают изменённые синтетические поля к исходным значениям.

## Пакет

Артефакты находятся в игнорируемом `dist/`; публичного release/tag/PyPI нет.
Wheel собран из sdist; package smoke действительно импортирует установленную
копию, проверяя пути шаблонов и static внутри неё.

| Файл | SHA-256 |
|---|---|
| cms-1.1.0a1-py3-none-any.whl | `8b1ed83c33ff0be23a34596acf29956509f347f8834ad2098017b5a843032b39` |
| cms-1.1.0a1.tar.gz | `20c69424b9995359d163a734d90589e4621a0a74f43c94b866769e85f123a268` |

## Границы доказательств и STOP

- Production, Cortex Website, Control Plane и Profpark не изменялись.
  Это SOURCE/package/local-browser приёмка, не production qualification.
- Настоящие переводы OpenAI и асинхронная инфраструктура — NOT TESTED в A.
  На отдельном синтетическом стенде выбран существующий mock, что явно видно в System.
- Проект со своим AUTH_USER_MODEL/собственным AdminSite — NOT TESTED runtime;
  пользовательские регистрации не подменяются, интеграция host-проекта остаётся явной.
- Сохранена стандартная семантика admin, включая автозаполнение пустого slug.
  Нового контентного редактора и изменения публикации в A нет.
- Новые постоянные тесты оставлены только для контроля прав и сохранности
  конфигурации; временные браузерные сценарии не включены в репозиторий.
- B, C и D не начаты. Репозиторий остаётся приватным. **STOP до приёмки OWNER.**
