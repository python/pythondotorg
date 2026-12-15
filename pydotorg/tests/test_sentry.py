from django.test import SimpleTestCase

from pydotorg.sentry import before_send_transaction, traces_sampler


def _event(status, transaction="/", method="GET"):
    return {
        "transaction": transaction,
        "request": {"method": method},
        "contexts": {"response": {"status_code": status}},
    }


class SentryTracesSamplerTests(SimpleTestCase):
    def test_follows_parent_sampled_true(self):
        ctx = {"parent_sampled": True, "wsgi_environ": {"PATH_INFO": "/robots.txt"}}
        self.assertEqual(traces_sampler(ctx), 1.0)

    def test_follows_parent_sampled_false(self):
        ctx = {"parent_sampled": False, "wsgi_environ": {"PATH_INFO": "/downloads/"}}
        self.assertEqual(traces_sampler(ctx), 0.0)

    def test_robots_txt_not_sampled(self):
        self.assertEqual(traces_sampler({"wsgi_environ": {"PATH_INFO": "/robots.txt"}}), 0.0)

    def test_other_path_uses_default_rate(self):
        self.assertEqual(traces_sampler({"wsgi_environ": {"PATH_INFO": "/downloads/"}}), 0.1)

    def test_celery_context_without_wsgi_environ(self):
        self.assertEqual(traces_sampler({"celery_job": {"task": "x"}}), 0.1)

    def test_malformed_context_falls_back_to_default_rate(self):
        self.assertEqual(traces_sampler({"wsgi_environ": "not-a-dict"}), 0.1)


class SentryBeforeSendTransactionTests(SimpleTestCase):
    def test_drops_404(self):
        self.assertIsNone(before_send_transaction(_event(404, transaction="/auth"), {}))

    def test_drops_post_index_403(self):
        self.assertIsNone(before_send_transaction(_event(403, transaction="/", method="POST"), {}))

    def test_keeps_get_index_403(self):
        event = _event(403, transaction="/", method="GET")
        self.assertIs(before_send_transaction(event, {}), event)

    def test_keeps_403_on_other_routes(self):
        event = _event(403, transaction="/accounts/login/", method="POST")
        self.assertIs(before_send_transaction(event, {}), event)

    def test_keeps_200(self):
        event = _event(200)
        self.assertIs(before_send_transaction(event, {}), event)

    def test_keeps_event_without_status(self):
        event = {"transaction": "apps.downloads.tasks.something", "contexts": {"trace": {}}}
        self.assertIs(before_send_transaction(event, {}), event)

    def test_keeps_event_with_malformed_contexts(self):
        event = {"transaction": "/", "contexts": "not-a-dict"}
        self.assertIs(before_send_transaction(event, {}), event)
