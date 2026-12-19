"""Contact form contracts (1.5.0): per-site settings, isolation, anti-spam, secrecy of the recipient, hand-over to the host."""
import logging
import os

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.test import Client, override_settings
from cms.models import SiteConfiguration, SiteProfile, WebPage

DELIVERED = []
SECRET_A, SECRET_B = "desk-a@private.example", "desk-b@private.example"
VALID = {"name": "Ada", "email": "ada@visitor.example", "company": "Analytical", "role": "CTO", "message": "Hello team\nsecond line"}


def deliver(payload):
    DELIVERED.append(payload)


def broken(payload):
    raise RuntimeError("smtp down: " + payload["message"])


@pytest.fixture(scope="module", autouse=True)
def database():
    connection.settings_dict.setdefault("TEST", {}).update(MIGRATE=True, NAME="test_cms_contact")
    name = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    yield
    connection.creation.destroy_test_db(name, verbosity=0)


@pytest.fixture(autouse=True)
def sites(database):
    call_command("flush", verbosity=0, interactive=False, inhibit_post_migrate=True)
    cache.clear()
    DELIVERED.clear()
    with override_settings(ALLOWED_HOSTS=["a.test", "b.test", "c.test"], CMS_CONTACT_DELIVERY="tests.test_contact_form.deliver",
                           TRUSTED_PROXY_IPS=["127.0.0.1"]):
        config = SiteConfiguration.get_solo()
        config.site_up, config.languages = True, "en,ru"
        config.save()
        data = {}
        for label, secret, prefix in (("a", SECRET_A, "[Site A]"), ("b", SECRET_B, "[Site B]"), ("c", "", "")):
            root = WebPage.objects.create(title=f"ROOT-{label}", slug=f"internal-{label}")
            WebPage.objects.create(title=f"ABOUT-{label}", slug="about", parent=root)
            data[label] = SiteProfile.objects.create(
                root=root, canonical_host=f"{label}.test", site_name=f"SITE-{label}", title=f"BRAND-{label}", brand_name=f"SITE-{label}",
                site_up=True, x_default_language="en", languages="en,ru", contact_form_enabled=bool(secret),
                contact_recipient=secret, contact_subject_prefix=prefix, contact_privacy_url="/{lang}/privacy/" if label == "a" else "")
        yield data


def url(lang="en"):
    return f"/{lang}/_contact/"


def post(data=None, host="a.test", client=None, **extra):
    return (client or Client()).post(url(), {**VALID, **(data or {})}, HTTP_HOST=host, **extra)


def test_disabled_by_default_and_per_site(sites):
    assert SiteProfile._meta.get_field("contact_form_enabled").default is False
    c = Client()
    assert c.get(url(), HTTP_HOST="c.test").status_code == 404 and post(host="c.test").status_code == 404
    assert b"talkToTeamModal" not in c.get("/en/about/", HTTP_HOST="c.test").content
    assert b"talkToTeamModal" in c.get("/en/about/", HTTP_HOST="a.test").content
    assert post(host="unknown.test").status_code in (400, 404)
    assert c.get("/tr/_contact/", HTTP_HOST="a.test").status_code == 404  # not a language of the site
    assert DELIVERED == []


def test_recipient_never_reaches_the_browser(sites):
    c = Client()
    page = c.get("/en/about/", HTTP_HOST="a.test")
    form = c.get(url(), HTTP_HOST="a.test")
    assert form.status_code == 200 and "no-store" in form["Cache-Control"]
    for response in (page, form, post(client=c)):
        body = response.content.decode()
        assert SECRET_A not in body and "private.example" not in body
    html = form.content.decode()
    assert "csrfmiddlewaretoken" in html and 'name="website"' in html and 'href="/en/privacy/"' in html
    assert "Privacy Notice" in html and 'maxlength="5000"' in html
    assert 'href="/ru/privacy/"' in Client().get(url("ru"), HTTP_HOST="a.test").content.decode()
    assert "privacy" not in Client().get(url(), HTTP_HOST="b.test").content.decode().lower().replace("personal data", "")


def test_send_uses_the_site_profile_and_names_the_site(sites):
    response = post(HTTP_USER_AGENT="agent/1")
    assert response.status_code == 200 and response.json()["ok"] is True
    (payload,) = DELIVERED
    assert payload["recipient"] == SECRET_A and payload["subject_prefix"] == "[Site A]"
    assert payload["site"] == {"id": sites["a"].pk, "root_id": sites["a"].root_id, "name": "SITE-a", "host": "a.test"}
    assert payload["email"] == "ada@visitor.example" and payload["message"] == "Hello team\nsecond line" and payload["ua"] == "agent/1"
    assert post(host="b.test").status_code == 200
    assert DELIVERED[1]["recipient"] == SECRET_B and DELIVERED[1]["site"]["host"] == "b.test"


def test_recipient_cannot_be_chosen_by_the_request(sites):
    post({"recipient": "evil@x.example", "to": "evil@x.example", "subject_prefix": "[X]", "site": "b", "root": sites["b"].pk})
    post(host="a.test", data={"recipient": "evil@x.example"}, HTTP_REFERER="https://b.test/")
    assert {p["recipient"] for p in DELIVERED} == {SECRET_A} and DELIVERED[0]["site"]["host"] == "a.test"


def test_rate_limit_is_atomic_per_site_and_ip(sites):
    assert post().status_code == 200
    again = post()
    assert again.status_code == 429 and again.json()["ok"] is False
    assert post(host="b.test").status_code == 200  # same visitor, another site: its own bucket
    assert post(HTTP_X_FORWARDED_FOR="203.0.113.9").status_code == 200  # proxy-aware address, not the proxy's
    assert len(DELIVERED) == 3
    assert cache.add(f"cms:contact:rl:{sites['a'].root_id}:127.0.0.1", 1, 60) is False


def test_honeypot_and_validation_send_nothing_and_do_not_consume_the_limit(sites):
    assert post({"website": "http://spam.example"}).json()["ok"] is True  # a bot is not told
    for bad in ({"name": " "}, {"email": "nope"}, {"message": ""}, {"message": "x" * 5001}, {"name": "x" * 121}):
        response = post(bad)
        assert response.status_code == 400 and response.json()["fields"]
    assert DELIVERED == []
    assert post().status_code == 200  # the earlier mistakes did not lock the visitor out


def test_single_line_headers_and_no_open_redirect(sites):
    post({"name": "Eve\r\nBcc: x@evil.example", "company": "Co\nSubject: x", "page": "https://evil.example/phish"})
    payload = DELIVERED[0]
    assert "\n" not in payload["name"] and "\r" not in payload["name"] and "\n" not in payload["company"]
    assert payload["page_url"] == ""
    cache.clear()
    post({"page": "https://a.test/en/about/"}, secure=True)
    assert DELIVERED[1]["page_url"] == "https://a.test/en/about/"
    response = Client().get(url(), HTTP_HOST="a.test", HTTP_REFERER="https://evil.example/")
    assert response.status_code == 200 and "Location" not in response  # no redirects at all


def test_csrf_is_enforced(sites):
    c = Client(enforce_csrf_checks=True)
    assert c.post(url(), VALID, HTTP_HOST="a.test").status_code == 403
    c.get(url(), HTTP_HOST="a.test")
    token = c.cookies[django.conf.settings.CSRF_COOKIE_NAME].value
    assert c.post(url(), {**VALID, "csrfmiddlewaretoken": token}, HTTP_HOST="a.test").status_code == 200


def test_delivery_failure_is_reported_released_and_logged_without_content(sites, caplog):
    with override_settings(CMS_CONTACT_DELIVERY="tests.test_contact_form.broken"), caplog.at_level(logging.DEBUG):
        response = post()
    assert response.status_code == 503 and response.json()["ok"] is False
    logged = caplog.text
    assert "contact_delivery_failed" in logged and "RuntimeError" in logged
    for private in ("Hello team", "ada@visitor.example", "Ada", "smtp down"):
        assert private not in logged
    assert post().status_code == 200  # the limit was released so the visitor may retry


def test_settings_validation_and_normalisation(sites):
    profile = sites["c"]
    profile.contact_form_enabled = True
    with pytest.raises(ValidationError) as error:
        profile.save()
    assert "contact_recipient" in error.value.message_dict
    profile.contact_recipient = "desk-c@private.example"
    profile.contact_subject_prefix = "[C]\r\nBcc: x"
    profile.save()
    assert "\n" not in profile.contact_subject_prefix
    profile.canonical_host = None
    with pytest.raises(ValidationError) as error:
        profile.save()
    assert "contact_form_enabled" in error.value.message_dict
    profile.canonical_host = "c.test"
    for bad in ("//evil.example/x", "javascript:alert(1)", "privacy"):
        profile.contact_privacy_url = bad
        with pytest.raises(ValidationError):
            profile.save()


def test_unavailable_without_a_host_delivery_and_while_in_maintenance(sites):
    with override_settings(CMS_CONTACT_DELIVERY=None):
        assert b"talkToTeamModal" not in Client().get("/en/about/", HTTP_HOST="a.test").content
        assert Client().get(url(), HTTP_HOST="a.test").status_code == 404
    sites["a"].site_up = False
    sites["a"].save()
    assert Client().get(url(), HTTP_HOST="a.test").status_code == 404
    assert b"talkToTeamModal" not in Client().get("/en/about/", HTTP_HOST="a.test").content


def test_enabling_changes_the_cached_page_and_the_admin_tab(sites):
    from cms.admin.siteprofile import SiteProfileAdmin
    assert b"talkToTeamModal" not in Client().get("/en/about/", HTTP_HOST="c.test").content
    profile = sites["c"]
    profile.contact_form_enabled, profile.contact_recipient = True, "desk-c@private.example"
    profile.save()
    assert b"talkToTeamModal" in Client().get("/en/about/", HTTP_HOST="c.test").content
    tab = dict(SiteProfileAdmin.fieldsets)["Contact Form"]["fields"]
    assert tab == ("contact_form_enabled", "contact_recipient", "contact_subject_prefix", "contact_privacy_url")
