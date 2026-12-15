# Fieldnotes: local CMS demonstration

This is an isolated example for trying the editor on a local computer. It is not a production settings file. Python 3.12 or newer is required.

From a source distribution, create and activate a virtual environment, then install the CMS package with the editor extra:

```sh
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -c demo/constraints.txt '.[editor]'
```

Set a local Django secret in your shell, then initialize the database and create your own administrator. Generate a fresh value with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep it private and use the same value when restarting the example.

```sh
export FIELDNOTES_SECRET_KEY='your-generated-value'  # PowerShell: $env:FIELDNOTES_SECRET_KEY='your-generated-value'
python demo/manage.py migrate
python demo/manage.py seed_demo
python demo/manage.py createsuperuser
python demo/manage.py runserver 127.0.0.1:8000
```

Open `http://127.0.0.1:8000/en/` or `http://127.0.0.1:8000/admin/`. The explicit seed command only creates sample pages when the database has no pages; running it again does not replace existing content. It contains synthetic content and no preset password.

The wheel also contains a copy under `cms/demo/`. Copy that directory to a writable location before running it; install the wheel with its `editor` extra instead of installing the source tree. The constraints file records the versions used for local qualification, not a universal lockfile for every platform.

The example uses SQLite, local media storage and eager task execution. Automatic translation is disabled and `mock` is a test mode, not a provider connection. Sample translations are supplied as demonstration data. To use a real provider, install the `translator` extra, configure the existing Settings → Translator screen, and enable automatic translation deliberately. A live provider requires valid credentials and may incur charges.

For deployment, integrate CMS into a properly configured Django project: set `DEBUG=False`, hosts, HTTPS, persistent database and media, static serving, backups, and a configured Celery broker/worker. PostgreSQL can be configured through Django's `DATABASES`; the example does not provision it. Keep the Django secret and translator encryption key stable across restarts and upgrades. Consult the package's integration documentation and Django deployment guidance before exposing a service.
## Dual-host example

After the normal demo setup, run `python manage.py seed_multisite`. It creates two
trees (`a.cms.test`, `b.cms.test`) with identical `/en/about/` paths and different
themes/languages. Set these hosts in demo ALLOWED_HOSTS and set an explicit
`CMS_LEGACY_HOST` for any unbound demo content. Reserve a separate admin host.
Use a local reverse proxy or browser host resolver rules to direct the test names
to loopback; no external DNS is needed. Open each host and switch light/dark mode;
preview from the admin host must keep the selected tree's branding. This command
is an opt-in local example, never production provisioning. Shared admin, media and
dictionary are intentional. See `docs/multisite` for acceptance evidence.
