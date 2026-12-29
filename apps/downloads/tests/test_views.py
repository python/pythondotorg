import datetime as dt
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from apps.downloads.models import (
    OS,
    RELEASE_FILE_HTTPS_ERROR,
    RELEASE_FILE_SIDECAR_SUFFIXES,
    Release,
)
from apps.downloads.tests.base import BaseDownloadTests, DownloadMixin
from apps.pages.factories import PageFactory
from apps.users.factories import UserFactory
from pydotorg.drf import BaseAPITestCase

User = get_user_model()

# We need to activate caching for throttling tests.
TEST_CACHES = dict(settings.CACHES)
TEST_CACHES["default"] = {
    "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
}
# Note that we can't override 'REST_FRAMEWORK' with 'override_settings'
# because of https://github.com/encode/django-rest-framework/issues/2466.
TEST_THROTTLE_RATES = {
    "anon": "1/day",
    "user": "2/day",
}


class DownloadViewsTests(BaseDownloadTests):
    def test_download_full_os_list(self):
        url = reverse("download:download_full_os_list")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_download_release_detail(self):
        url = reverse("download:download_release_detail", kwargs={"release_slug": self.release_275.slug})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        with self.subTest("Release file sizes should be human-readable"):
            self.assertInHTML("<td>11.8&nbsp;MB</td>", response.content.decode())

        url = reverse("download:download_release_detail", kwargs={"release_slug": "fake_slug"})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_download_release_detail_not_superseded(self):
        """Test that latest releases and Python 2 do not show a superseded notice."""
        for release in [self.python_3, self.python_3_8_20, self.release_275]:
            with self.subTest(release=release.name):
                url = reverse(
                    "download:download_release_detail",
                    kwargs={"release_slug": release.slug},
                )
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("latest_in_series", response.context)
                self.assertNotContains(response, "has been superseded by")

    def test_download_release_detail_superseded(self):
        """Test that older releases show a superseded notice."""
        tests = [
            (self.python_3_10_18, self.python_3),
            (self.python_3_8_19, self.python_3_8_20),
        ]
        for old_release, latest_release in tests:
            with self.subTest(release=old_release.name):
                url = reverse(
                    "download:download_release_detail",
                    kwargs={"release_slug": old_release.slug},
                )
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["latest_in_series"], latest_release)
                self.assertContains(response, "has been superseded by")
                self.assertContains(response, latest_release.name)

    def test_download_release_detail_draft_not_superseded(self):
        """Test that an unpublished (draft) release does not show a superseded notice."""
        draft = Release.objects.create(
            version=Release.PYTHON3,
            name="Python 3.10.20",
            is_published=False,
            release_date=dt.datetime.fromisoformat("2025-12-02T00:00Z"),
        )
        url = reverse("download:download_release_detail", kwargs={"release_slug": draft.slug})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("latest_in_series", response.context)
        self.assertNotContains(response, "has been superseded by")

    def test_download_os_list(self):
        url = reverse("download:download_os_list", kwargs={"slug": self.linux.slug})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_download(self):
        url = reverse("download:download")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_download_releases_ordered_by_version(self):
        url = reverse("download:download")
        response = self.client.get(url)
        releases = response.context["releases"]
        self.assertEqual(
            releases,
            [
                self.python_3,
                self.python_3_10_18,
                self.python_3_8_20,
                self.python_3_8_19,
                self.release_275,
            ],
        )

    def test_latest_redirects(self):
        latest_python2 = Release.objects.released().python2().latest()
        url = reverse("download:download_latest_python2")
        response = self.client.get(url)
        self.assertRedirects(response, latest_python2.get_absolute_url())

        latest_python3 = Release.objects.released().python3().latest()
        url = reverse("download:download_latest_python3")
        response = self.client.get(url)
        self.assertRedirects(response, latest_python3.get_absolute_url())

    def test_latest_python3x_redirects(self):
        url = reverse("download:download_latest_python3x", kwargs={"minor": "10"})
        response = self.client.get(url)
        self.assertRedirects(response, self.python_3.get_absolute_url())

        url = reverse("download:download_latest_python3x", kwargs={"minor": "8"})
        response = self.client.get(url)
        self.assertRedirects(response, self.python_3_8_20.get_absolute_url())

        url = reverse("download:download_latest_python3x", kwargs={"minor": "99"})
        response = self.client.get(url)
        self.assertRedirects(response, reverse("download:download"))

    def test_latest_prerelease_redirect(self):
        url = reverse("download:download_latest_prerelease")
        response = self.client.get(url)
        self.assertRedirects(response, self.pre_release.get_absolute_url())

    def test_latest_prerelease_redirect_when_no_prerelease(self):
        # Delete the prerelease to test fallback
        self.pre_release.delete()
        url = reverse("download:download_latest_prerelease")
        response = self.client.get(url)
        self.assertRedirects(response, reverse("download:download"))

    def test_redirect_page_object_to_release_detail_page(self):
        self.release_275.release_page = None
        self.release_275.save()
        response = self.client.get(self.release_275_page.get_absolute_url())
        self.assertRedirects(
            response,
            reverse(
                "download:download_release_detail",
                kwargs={"release_slug": self.release_275.slug},
            ),
            status_code=301,
        )


class RegressionTests(DownloadMixin, TestCase):
    """These tests are for bugs found by Sentry."""

    def test_without_latest_python3_release(self):
        url = reverse("download:download")
        response = self.client.get(url)
        self.assertIsNone(response.context["latest_python2"])
        self.assertIsNone(response.context["latest_python3"])
        self.assertIsInstance(response.context["python_files"], list)
        self.assertEqual(len(response.context["python_files"]), 3)


class BaseDownloadApiViewsTest(BaseDownloadTests, BaseAPITestCase):
    # This API used by add-to-pydotorg.py in python/release-tools.
    app_label = "downloads"

    def setUp(self):
        super().setUp()
        self.staff_user = UserFactory(
            username="staffuser",
            password="passworduser",
            is_staff=True,
        )
        token = Token.objects.get(user=self.staff_user)
        self.Authorization = f"Token {token.key}"
        self.Authorization_invalid = "Token invalid-token"

    def get_json(self, response):
        json_response = response.json()
        if "objects" in json_response:
            return json_response["objects"]
        return json_response

    def assert_release_file_validation_error(self, response, field_name, message):
        content = self.get_json(response)
        if self.api_version == "v1":
            content = content["downloads/release_file"]

        self.assertIn(field_name, content)
        errors = content[field_name]
        if isinstance(errors, str):
            errors = [errors]
        self.assertIn(message, [str(error) for error in errors])

    def test_invalid_token(self):
        url = self.create_url("os", self.linux.pk)
        response = self.json_client(
            "delete",
            url,
            HTTP_AUTHORIZATION=self.Authorization_invalid,
        )
        self.assertEqual(response.status_code, 401)

        url = self.create_url("os")
        response = self.client.get(url, headers={"authorization": self.Authorization_invalid})
        self.assertEqual(response.status_code, 401)

    def test_get_os(self):
        response = self.client.get(self.create_url("os"))
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 3)
        self.assertIn(self.create_url("os", self.linux.pk), content[0]["resource_uri"])
        self.assertEqual(content[0]["name"], self.linux.name)
        self.assertEqual(content[0]["slug"], self.linux.slug)
        # The following fields won't show up in the response
        # because there is no 'User' relation defined in the API.
        # See 'ReleaseResource.release_page' for an example.
        self.assertNotIn("creator", content[0])
        self.assertNotIn("last_modified_by", content[0])

    def test_post_os(self):
        url = self.create_url("os")
        data = {
            "name": "BeOS",
            "slug": "beos",
        }
        response = self.json_client("post", url, data)
        self.assertEqual(response.status_code, 401)

        response = self.json_client("post", url, data, HTTP_AUTHORIZATION=self.Authorization)
        self.assertEqual(response.status_code, 201)

        # Get the new created OS object via API.
        new_url = response["Location"]
        response = self.client.get(new_url)
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(content["name"], data["name"])
        self.assertEqual(content["slug"], data["slug"])

    def test_delete_os(self):
        url = self.create_url("os", self.linux.pk)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertIn(url, content["resource_uri"])
        self.assertEqual(content["name"], self.linux.name)
        self.assertEqual(content["slug"], self.linux.slug)

        response = self.json_client("delete", url)
        self.assertEqual(response.status_code, 401)

        response = self.json_client("delete", url, HTTP_AUTHORIZATION=self.Authorization)
        self.assertEqual(response.status_code, 204)

        # Test that the OS doesn't exist.
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_filter_os(self):
        filters = {
            "name": self.linux.name,
            "slug": self.linux.slug,
        }
        response = self.client.get(self.create_url("os", filters=filters))
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 1)
        self.assertEqual(content[0]["name"], self.linux.name)
        self.assertEqual(content[0]["slug"], self.linux.slug)

        response = self.client.get(self.create_url("os", filters={"name": "invalid"}))
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 0)

        # To test 'exact' filtering in 'OSResource.Meta.filtering'.
        response = self.client.get(self.create_url("os", filters={"name": "linu"}))
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 0)

        # Test uppercase 'self.linux.name'.
        response = self.client.get(self.create_url("os", filters={"name": self.linux.name.upper()}))
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 0)

    def test_get_release(self):
        url = self.create_url("release")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        # 'self.draft_release' won't shown here.
        self.assertEqual(len(content), 7)

        # Login to get all releases.
        response = self.client.get(url, headers={"authorization": self.Authorization})
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 8)
        self.assertFalse(content[0]["is_latest"])

    def test_post_release(self):
        release_page = PageFactory(title="python 3.3", path="/rels/3-3/", content="python 3.3. released")
        release_page_url = self.create_url("page", release_page.pk, app_label="pages")
        response = self.client.get(release_page_url)
        self.assertEqual(response.status_code, 200)

        url = self.create_url("release")
        data = {
            "name": "python 3.3",
            "slug": "py3-3",
            "release_page": release_page_url,
            "is_latest": True,
        }
        response = self.json_client("post", url, data)
        self.assertEqual(response.status_code, 401)

        response = self.json_client("post", url, data, HTTP_AUTHORIZATION=self.Authorization)
        self.assertEqual(response.status_code, 201)

        # Test that the release is created.
        new_url = response["Location"]
        # We'll get 401 because the default value of
        # 'Release.is_published' is False.
        response = self.client.get(new_url)
        # TODO: API v1 returns 401; and API v2 returns 404.
        self.assertIn(response.status_code, [401, 404])
        response = self.client.get(new_url, headers={"authorization": self.Authorization})
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(content["name"], data["name"])
        self.assertEqual(content["slug"], data["slug"])
        self.assertTrue(content["is_latest"])
        self.assertIn(data["release_page"], content["release_page"])

    def test_delete_release(self):
        url = self.create_url("release", self.release_275.pk)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertIn(url, content["resource_uri"])
        self.assertEqual(content["name"], self.release_275.name)
        self.assertEqual(content["slug"], self.release_275.slug)

        response = self.json_client("delete", url)
        self.assertEqual(response.status_code, 401)

        response = self.json_client("delete", url, HTTP_AUTHORIZATION=self.Authorization)
        self.assertEqual(response.status_code, 204)

        # Test that the OS doesn't exist.
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_filter_release(self):
        response = self.client.get(self.create_url("release", filters={"pre_release": True}))
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 1)
        self.assertIn(self.create_url("release", self.pre_release.pk), content[0]["resource_uri"])
        self.assertEqual(content[0]["name"], self.pre_release.name)
        self.assertEqual(content[0]["slug"], self.pre_release.slug)
        self.assertTrue(content[0]["is_published"])
        self.assertTrue(content[0]["pre_release"])
        self.assertTrue(content[0]["show_on_download_page"])
        self.assertEqual(content[0]["version"], self.pre_release.version)
        self.assertEqual(content[0]["release_notes_url"], self.pre_release.release_notes_url)

    def test_get_release_file(self):
        url = self.create_url("release_file")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 5)

        url = self.create_url("release_file", self.release_275_linux.pk)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(content["name"], self.release_275_linux.name)

        url = self.create_url("release_file", 9999999)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_post_release_file(self):
        url = self.create_url("release_file")
        data = {
            "name": "File name",
            "slug": "file-name",
            "os": self.create_url("os", self.linux.pk),
            "release": self.create_url("release", self.release_275.pk),
            "description": "This is a description.",
            "is_source": True,
            "url": "https://www.python.org/",
            "md5_sum": "098f6bcd4621d373cade4e832627b4f6",
            "filesize": len("098f6bcd4621d373cade4e832627b4f6"),
            "download_button": True,
        }
        response = self.json_client("post", url, data)
        self.assertEqual(response.status_code, 401)

        response = self.json_client("post", url, data, HTTP_AUTHORIZATION=self.Authorization)
        self.assertEqual(response.status_code, 201)

        # Test that the file is created.
        new_url = response["Location"]
        response = self.client.get(new_url)
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(content["name"], data["name"])
        self.assertEqual(content["slug"], data["slug"])
        # 'gpg_signature_file' is optional.
        self.assertEqual(content["gpg_signature_file"], "")
        self.assertTrue(content["is_source"])
        self.assertTrue(content["download_button"])
        self.assertIn(data["os"], content["os"])
        self.assertIn(data["release"], content["release"])
        self.assertEqual(content["description"], data["description"])

    def test_post_release_file_rejects_http_urls(self):
        url = self.create_url("release_file")
        data = {
            "name": "HTTP file",
            "slug": "http-file",
            "os": self.create_url("os", self.linux.pk),
            "release": self.create_url("release", self.release_275.pk),
            "description": "This is a description.",
            "is_source": True,
            "url": "http://www.python.org/ftp/python/2.7.5/Python-2.7.5-http.tgz",
            "md5_sum": "098f6bcd4621d373cade4e832627b4f6",
            "filesize": 123456,
            "download_button": False,
        }

        response = self.json_client("post", url, data, HTTP_AUTHORIZATION=self.Authorization)

        self.assertEqual(response.status_code, 400)
        self.assert_release_file_validation_error(response, "url", RELEASE_FILE_HTTPS_ERROR)

    def test_post_release_file_rejects_sidecars_for_other_artifacts(self):
        url = self.create_url("release_file")
        artifact_url = "https://www.python.org/ftp/python/2.7.5/Python-2.7.5-api.tgz"
        wrong_gpg_signature_url = "https://www.python.org/ftp/python/2.7.5/Python-2.7.4-api.tgz.asc"
        data = {
            "name": "File with wrong sidecar",
            "slug": "file-with-wrong-sidecar",
            "os": self.create_url("os", self.linux.pk),
            "release": self.create_url("release", self.release_275.pk),
            "description": "This is a description.",
            "is_source": True,
            "url": artifact_url,
            "gpg_signature_file": wrong_gpg_signature_url,
            "md5_sum": "098f6bcd4621d373cade4e832627b4f6",
            "filesize": 123456,
            "download_button": False,
        }

        response = self.json_client("post", url, data, HTTP_AUTHORIZATION=self.Authorization)

        self.assertEqual(response.status_code, 400)
        self.assert_release_file_validation_error(
            response,
            "gpg_signature_file",
            "Sidecar URL must match the artifact URL plus '.asc'.",
        )

    def test_update_release_file_rejects_changed_http_urls(self):
        url = self.create_url("release_file", self.release_275_linux.pk)
        data = {
            "name": self.release_275_linux.name,
            "slug": self.release_275_linux.slug,
            "os": self.create_url("os", self.linux.pk),
            "release": self.create_url("release", self.release_275.pk),
            "description": self.release_275_linux.description,
            "is_source": self.release_275_linux.is_source,
            "url": "http://www.python.org/ftp/python/2.7.5/Python-2.7.5.tgz",
            "md5_sum": self.release_275_linux.md5_sum,
            "sha256_sum": self.release_275_linux.sha256_sum,
            "filesize": self.release_275_linux.filesize,
            "download_button": self.release_275_linux.download_button,
        }

        response = self.json_client("put", url, data, HTTP_AUTHORIZATION=self.Authorization)

        if self.api_version == "v1":
            self.assertEqual(response.status_code, 405)
            return

        self.assertEqual(response.status_code, 400)
        self.assert_release_file_validation_error(response, "url", RELEASE_FILE_HTTPS_ERROR)

    def test_update_release_file_rejects_changed_sidecars_for_other_artifacts(self):
        url = self.create_url("release_file", self.release_275_linux.pk)
        artifact_url = self.release_275_linux.url
        data = {
            "name": self.release_275_linux.name,
            "slug": self.release_275_linux.slug,
            "os": self.create_url("os", self.linux.pk),
            "release": self.create_url("release", self.release_275.pk),
            "description": self.release_275_linux.description,
            "is_source": self.release_275_linux.is_source,
            "url": artifact_url,
            "gpg_signature_file": artifact_url.replace("2.7.5", "2.7.4") + ".asc",
            "md5_sum": self.release_275_linux.md5_sum,
            "sha256_sum": self.release_275_linux.sha256_sum,
            "filesize": self.release_275_linux.filesize,
            "download_button": self.release_275_linux.download_button,
        }

        response = self.json_client("put", url, data, HTTP_AUTHORIZATION=self.Authorization)

        if self.api_version == "v1":
            self.assertEqual(response.status_code, 405)
            return

        self.assertEqual(response.status_code, 400)
        gpg_signature_suffix = RELEASE_FILE_SIDECAR_SUFFIXES["gpg_signature_file"]
        self.assert_release_file_validation_error(
            response,
            "gpg_signature_file",
            f"Sidecar URL must match the artifact URL plus '{gpg_signature_suffix}'.",
        )

    def test_delete_release_file(self):
        url = self.create_url("release_file", self.release_275_linux.pk)
        response = self.json_client("delete", url)
        self.assertEqual(response.status_code, 401)

        response = self.json_client("delete", url, HTTP_AUTHORIZATION=self.Authorization)
        self.assertEqual(response.status_code, 204)

        # Test that the OS doesn't exist.
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_filter_release_file(self):
        # We'll get 400 because 'exact' is not an allowed filter.
        response = self.client.get(self.create_url("release_file", filters={"description": "windows"}))
        self.assertEqual(response.status_code, 400)
        content = self.get_json(response)
        self.assertIn("error", content)
        self.assertIn("'exact' is not an allowed filter on the 'description' field.", content["error"])

        response = self.client.get(self.create_url("release_file", filters={"description__contains": "Windows"}))
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 2)

        response = self.client.get(self.create_url("release_file", filters={"name": self.release_275_linux.name}))
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 1)

        response = self.client.get(self.create_url("release_file", filters={"os": self.windows.pk}))
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 2)

        response = self.client.get(self.create_url("release_file", filters={"release": self.release_275.pk}))
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 4)

        # Combine two filters in one request.
        response = self.client.get(
            self.create_url(
                "release_file",
                filters={
                    "release": self.release_275.pk,
                    "os": self.linux.pk,
                },
            )
        )
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 1)

        # Files for a draft release should be shown to users.
        # TODO: We may deprecate this behavior when we drop API v1.
        response = self.client.get(self.create_url("release_file", filters={"release": self.draft_release.pk}))
        self.assertFalse(self.draft_release.is_published)
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 1)


class DownloadApiV1ViewsTest(BaseDownloadApiViewsTest, BaseDownloadTests):
    api_version = "v1"

    def setUp(self):
        super().setUp()
        self.staff_key = self.staff_user.api_key.key
        self.token_header = "ApiKey"
        self.Authorization = f"{self.token_header} {self.staff_user.username}:{self.staff_key}"
        self.Authorization_invalid = f"{self.token_header} invalid:token"

    def test_staff_session_cannot_write_without_api_key(self):
        self.client.force_login(self.staff_user)
        url = self.create_url("os")
        data = {
            "name": "Session-only OS",
            "slug": "session-only",
        }

        response = self.json_client("post", url, data)

        self.assertEqual(response.status_code, 401)
        self.assertFalse(OS.objects.filter(slug="session-only").exists())

    def test_staff_session_cannot_write_with_malformed_api_key_header(self):
        self.client.force_login(self.staff_user)
        url = self.create_url("os")
        data = {
            "name": "Malformed API key OS",
            "slug": "malformed-api-key",
        }

        response = self.json_client("post", url, data, HTTP_AUTHORIZATION="ApiKey malformed")

        self.assertEqual(response.status_code, 401)
        self.assertFalse(OS.objects.filter(slug="malformed-api-key").exists())

    def test_inactive_staff_api_key_cannot_write(self):
        self.staff_user.is_active = False
        self.staff_user.save()
        url = self.create_url("os")
        data = {
            "name": "Inactive API key OS",
            "slug": "inactive-api-key",
        }

        response = self.json_client("post", url, data, HTTP_AUTHORIZATION=self.Authorization)

        self.assertEqual(response.status_code, 401)
        self.assertFalse(OS.objects.filter(slug="inactive-api-key").exists())

    def test_query_string_api_key_cannot_write(self):
        url = self.create_url(
            "os",
            filters={
                "username": self.staff_user.username,
                "api_key": self.staff_key,
            },
        )
        data = {
            "name": "Query string API key OS",
            "slug": "query-string-api-key",
        }

        response = self.json_client("post", url, data)

        self.assertEqual(response.status_code, 401)
        self.assertFalse(OS.objects.filter(slug="query-string-api-key").exists())

    def test_form_api_key_cannot_write(self):
        url = self.create_url("os")
        response = self.client.post(
            url,
            {
                "username": self.staff_user.username,
                "api_key": self.staff_key,
                "name": "Form API key OS",
                "slug": "form-api-key",
            },
        )

        self.assertEqual(response.status_code, 401)
        self.assertFalse(OS.objects.filter(slug="form-api-key").exists())

    def test_v1_list_update_methods_are_not_allowed(self):
        url = self.create_url("os")

        response = self.json_client("put", url, HTTP_AUTHORIZATION=self.Authorization)
        self.assertEqual(response.status_code, 405)

        response = self.json_client("patch", url, HTTP_AUTHORIZATION=self.Authorization)
        self.assertEqual(response.status_code, 405)

    def test_v1_collection_delete_requires_release_file_scope(self):
        url = self.create_url("os")
        response = self.json_client("delete", url, HTTP_AUTHORIZATION=self.Authorization)
        self.assertEqual(response.status_code, 405)

        url = self.create_url("release_file")
        response = self.json_client("delete", url, HTTP_AUTHORIZATION=self.Authorization)
        self.assertEqual(response.status_code, 400)

        url = self.create_url(
            "release_file",
            filters={
                "release": self.release_275.pk,
                "os": self.linux.pk,
            },
        )
        response = self.json_client("delete", url, HTTP_AUTHORIZATION=self.Authorization)
        self.assertEqual(response.status_code, 400)

        url = f"{self.create_url('release_file')}?release={self.release_275.pk}&release={self.draft_release.pk}"
        response = self.json_client("delete", url, HTTP_AUTHORIZATION=self.Authorization)
        self.assertEqual(response.status_code, 400)

    def test_v1_release_file_delete_by_release_still_works(self):
        url = self.create_url("release_file", filters={"release": self.release_275.pk})

        response = self.json_client("delete", url, HTTP_AUTHORIZATION=self.Authorization)

        self.assertEqual(response.status_code, 204)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.get_json(response)), 0)

    def test_unsupported_request_content_type_returns_415(self):
        url = self.create_url("os")
        cases = [
            ("application/yaml", "name: Unsupported OS\nslug: unsupported-os\n"),
            ("application/x-www-form-urlencoded", "name=Unsupported+OS&slug=unsupported-os"),
        ]

        for content_type, body in cases:
            with self.subTest(content_type=content_type):
                response = self.client.post(
                    url, body, content_type=content_type, headers={"authorization": self.Authorization}
                )

                self.assertEqual(response.status_code, 415)
                self.assertIn(content_type, response.json()["error"])
                self.assertFalse(OS.objects.filter(slug="unsupported-os").exists())

    def test_non_integer_detail_lookup_returns_404(self):
        url = self.create_url("release", "latest")

        response = self.client.get(url)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"], "Invalid resource lookup data provided (mismatched type).")


class DownloadApiV2ViewsTest(BaseDownloadApiViewsTest, BaseDownloadTests, APITestCase):
    api_version = "v2"

    def setUp(self):
        super().setUp()
        self.staff_key = self.staff_user.auth_token.key
        self.token_header = "Token"
        self.Authorization = f"{self.token_header} {self.staff_key}"
        self.Authorization_invalid = f"{self.token_header} invalidtoken"
        self.normal_user = UserFactory(
            username="normaluser",
            password="password",
        )
        self.normal_user_key = self.normal_user.auth_token.key
        self.Authorization_normal = f"{self.token_header} {self.normal_user_key}"

    def get_json(self, response):
        return response.data

    @override_settings(CACHES=TEST_CACHES)
    @mock.patch(
        "rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES",
        new=TEST_THROTTLE_RATES,
    )
    def test_throttling_anon(self):
        url = self.create_url("os")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        # Second request should return '429 TOO MANY REQUESTS'.
        response = self.client.get(url)
        self.assertEqual(response.status_code, 429)

# Verify that unknown release filters return HTTP 400.
    def test_release_unknown_filter(self):
         response = self.client.get(
        "/api/v2/downloads/release/",
        {"nonexistent_filter": "1"},
    )

         self.assertEqual(response.status_code, 400)





# Verify that unsupported release date lookups return HTTP 400.
    def test_release_unsupported_lookup(self):
     response = self.client.get(
        "/api/v2/downloads/release/",
        {"release_date__gte": "2026-11-01"},
    )
     self.assertEqual(response.status_code, 400)










# Verify that the release endpoint accepts the JSON format parameter.
    def test_release_format_json(self):
     response = self.client.get(
        "/api/v2/downloads/release/",
        {"format": "json"},
    )

     self.assertEqual(response.status_code, 200)




# Verify that unknown release file filters return HTTP 400.
    def test_release_file_unknown_filter(self):
     response = self.client.get(
        "/api/v2/downloads/release_file/",
        {"bogus": "1"},
    )

     self.assertEqual(response.status_code, 400)




# Verify that the release file endpoint accepts the JSON format parameter.
    def test_release_file_format_json(self):
     response = self.client.get(
        "/api/v2/downloads/release_file/",
        {"format": "json"},
    )

     self.assertEqual(response.status_code, 200)





























    @override_settings(CACHES=TEST_CACHES)
    @mock.patch(
        "rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES",
        new=TEST_THROTTLE_RATES,
    )
    def test_throttling_user(self):
        url = self.create_url("os")
        response = self.client.get(url, headers={"authorization": self.Authorization})
        self.assertEqual(response.status_code, 200)

        # Second request should be okay for a user.
        response = self.client.get(url, headers={"authorization": self.Authorization})
        self.assertEqual(response.status_code, 200)

        # Third request should return '429 TOO MANY REQUESTS'.
        response = self.client.get(url, headers={"authorization": self.Authorization})
        self.assertEqual(response.status_code, 429)

    def test_filter_release_file_delete_by_release(self):
        # Django Rest Framework doesn't support DELETE requests in
        # <name>-list views.
        # Delete all files of a release.
        response = self.json_client(
            "delete",
            # TODO: Find a way to use view.reverse_action() at
            # http://www.django-rest-framework.org/api-guide/viewsets/#reversing-action-urls
            self.create_url(
                "release_file/delete_by_release",
                filters={
                    "release": self.release_275.pk,
                    "os": self.linux.pk,
                },
            ),
            HTTP_AUTHORIZATION=self.Authorization,
        )
        self.assertEqual(response.status_code, 204)

        # Making a GET request after the deletion shouldn't return any results.
        response = self.client.get(
            self.create_url(
                "release_file",
                filters={"release": self.release_275.pk},
            )
        )
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 0)

        # Files for other releases should be left intact.
        response = self.client.get(
            self.create_url(
                "release_file",
                filters={"release": self.draft_release.pk},
            )
        )
        self.assertEqual(response.status_code, 200)
        content = self.get_json(response)
        self.assertEqual(len(content), 1)

        # Making a valid request should return 403 Forbidden if it
        # comes from a non-staff user.
        response = self.json_client(
            "delete",
            self.create_url(
                "release_file/delete_by_release",
                filters={"release": self.release_275.pk},
            ),
            HTTP_AUTHORIZATION=self.Authorization_normal,
        )
        self.assertEqual(response.status_code, 403)

        # Calling /release_file/delete_by_release/ with no '?release=N' should return 400.
        response = self.json_client(
            "delete",
            self.create_url("release_file/delete_by_release"),
            HTTP_AUTHORIZATION=self.Authorization,
        )
        self.assertEqual(response.status_code, 400)

        # Blank or malformed release values should also return 400 instead of
        # reaching queryset evaluation with an invalid primary-key value.
        for invalid_release in ("", "not-a-release-id"):
            response = self.json_client(
                "delete",
                self.create_url(
                    "release_file/delete_by_release",
                    filters={"release": invalid_release},
                ),
                HTTP_AUTHORIZATION=self.Authorization,
            )
            self.assertEqual(response.status_code, 400)

        # /release_file/delete_by_release/ should only accept DELETE requests.
        response = self.client.get(
            self.create_url(
                "release_file/delete_by_release",
                filters={"release": self.release_275.pk},
            ),
            headers={"authorization": self.Authorization},
        )
        self.assertEqual(response.status_code, 405)


class ReleaseFeedTests(BaseDownloadTests):
    """Tests for the downloads/feed.rss endpoint.

    Content is ensured via setUp in BaseDownloadTests.
    """

    url = reverse("downloads:feed")

    def test_endpoint_reachable(self) -> None:
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_feed_content(self) -> None:
        """Ensure feed content is as expected.

        Some things we want to check:
         - Feed title, description, pubdate
         - Feed items (releases) are in the correct order
         - We get the expected number of releases (10)
        """
        response = self.client.get(self.url)
        content = response.content.decode()

        self.assertIn("Python 2.7.5", content)
        self.assertIn("Python 3.10", content)
        # Published but hidden show up in the API and thus the feed
        self.assertIn("Python 0.0.0", content)

        # No unpublished releases
        self.assertNotIn("Python 9.7.2", content)

        # Pre-releases are shown
        self.assertIn("Python 3.9.90", content)

    def test_feed_item_count(self) -> None:
        response = self.client.get(self.url)
        content = response.content.decode()

        # In BaseDownloadTests, we create 8 releases, 7 of which are published, 1 of those published are hidden..
        self.assertEqual(content.count("<item>"), 7)
