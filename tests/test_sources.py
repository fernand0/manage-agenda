import datetime
import sys
import unittest
from collections import namedtuple
from email.utils import formatdate
from unittest.mock import ANY, MagicMock, patch

from manage_agenda.sources import Args, list_folder, process_email_cli


class TestProcessEmailCli(unittest.TestCase):
    def setUp(self):
        self.Args = namedtuple(
            "args",
            ["interactive", "delete", "source", "verbose", "destination", "text"],
        )

    @patch("manage_agenda.extraction.select_api")
    @patch("manage_agenda.sources.select_api")
    @patch("manage_agenda.sources._get_emails_from_folder")
    @patch("manage_agenda.extraction.select_calendar")
    @patch("manage_agenda.extraction.save_events")
    @patch("manage_agenda.extraction.save_response")
    def test_process_email_cli_success(
        self,
        mock_save_response,
        mock_save_events,
        mock_select_calendar,
        mock_get_emails_from_folder,
        mock_select_api_source,
        mock_select_api_destination,
    ):
        args = self.Args(
            interactive=False,
            delete=None,
            source="gemini",
            verbose=False,
            destination="",
            text="",
        )
        mock_model = MagicMock()
        mock_model.generate_text.return_value = """```json
{"summary": "Test Event", "start": {"dateTime": "2024-01-01T10:00:00"}, "end": {"dateTime": "2024-01-01T11:00:00"}}
```"""
        mock_api_src = MagicMock()
        mock_api_src.service = "gmail"
        mock_api_src.getLabels.return_value = [{"id": "Label_0"}]
        mock_api_src.getPosts.return_value = ["post_id"]
        mock_api_src.getPostId.return_value = "post_id"
        mock_api_src.getPostDate.return_value = formatdate(
            timeval=datetime.datetime.now().timestamp(), localtime=True
        )
        mock_api_src.getPostTitle.return_value = "Test title"
        mock_api_src.getPostBody.return_value = "Test Body"

        mock_get_emails_from_folder.return_value = ["post_id"]

        mock_api_dst = MagicMock()
        mock_select_api_source.return_value = mock_api_src
        mock_select_api_destination.return_value = mock_api_dst
        mock_select_calendar.return_value = "primary"

        process_email_cli(args, mock_model)

        self.assertEqual(mock_model.generate_text.call_count, 2)
        self.assertEqual(mock_save_response.call_count, 2)
        mock_save_events.assert_called_once()
        mock_select_calendar.assert_called_once()
        mock_api_dst.publishPost.assert_called_once()
        mock_api_src.modifyLabels.assert_called_once()

    @patch("manage_agenda.sources.select_api")
    @patch("manage_agenda.sources._get_emails_from_folder")
    def test_process_email_cli_fallback_selects_any_email_service(
        self, mock_get_emails_from_folder, mock_select_api
    ):
        args = self.Args(
            interactive=False,
            delete=False,
            source=None,
            verbose=False,
            destination="",
            text="",
        )
        rules = MagicMock()
        mock_get_emails_from_folder.return_value = []

        process_email_cli(args, MagicMock(), rules=rules)

        mock_select_api.assert_called_once_with(args, "email", rules=rules)

    @patch("manage_agenda.sources.moduleRules")
    @patch("manage_agenda.sources._get_emails_from_folder")
    def test_process_email_cli_selected_source_loads_default_rules(
        self, mock_get_emails_from_folder, mock_module_rules
    ):
        args = self.Args(
            interactive=False,
            delete=False,
            source=None,
            verbose=False,
            destination="",
            text="",
        )
        rules = mock_module_rules.from_config.return_value
        source_details = {"service": "imap"}
        rules.more = {"mail-account": source_details}
        mock_get_emails_from_folder.return_value = []

        process_email_cli(args, MagicMock(), selected_source="mail-account")

        rules.readConfigSrc.assert_called_once_with("", "mail-account", source_details)

        self.Args = namedtuple(
            "args",
            ["interactive", "delete", "source", "verbose", "destination", "text"],
        )

    @patch("manage_agenda.sources.display_posts")
    @patch("manage_agenda.sources._get_events_from_calendar")
    @patch("manage_agenda.sources.moduleRules")
    def test_list_gcalendar_folder_with_posts(
        self, mock_module_rules, mock_get_events, mock_display_posts
    ):
        mock_api_src = MagicMock()
        events = ["post1", "post2"]
        mock_module_rules.from_config.return_value.selectRuleInteractive.return_value = mock_api_src
        mock_get_events.return_value = events
        args = self.Args(
            interactive=False,
            delete=False,
            source="any",
            verbose=False,
            destination="",
            text="",
        )
        list_folder(args, "gcalendar")
        mock_module_rules.from_config.return_value.selectRuleInteractive.assert_called_once_with(
            service="gcalendar", title="Select calendar account"
        )
        mock_get_events.assert_called_once_with(args, mock_api_src)
        mock_display_posts.assert_called_once_with(mock_api_src, events)

    @patch("manage_agenda.sources.display_posts")
    @patch("manage_agenda.sources._get_events_from_calendar")
    @patch("manage_agenda.sources.moduleRules")
    def test_list_gcalendar_folder_without_posts(
        self, mock_module_rules, mock_get_events, mock_display_posts
    ):
        mock_api_src = MagicMock()
        mock_module_rules.from_config.return_value.selectRuleInteractive.return_value = mock_api_src
        mock_get_events.return_value = None
        args = self.Args(
            interactive=False,
            delete=False,
            source="any",
            verbose=False,
            destination="",
            text="",
        )
        list_folder(args, "gcalendar")
        mock_module_rules.from_config.return_value.selectRuleInteractive.assert_called_once_with(
            service="gcalendar", title="Select calendar account"
        )
        mock_get_events.assert_called_once_with(args, mock_api_src)
        mock_display_posts.assert_called_once_with(mock_api_src, None)

    @patch("manage_agenda.sources.display_posts")
    @patch("manage_agenda.sources._get_emails_from_folder")
    @patch("manage_agenda.sources.moduleRules")
    def test_list_gmail_folder_with_posts(
        self, mock_module_rules, mock_get_emails, mock_display_posts
    ):
        mock_api_src = MagicMock()
        mock_module_rules.from_config.return_value.selectRuleInteractive.return_value = mock_api_src
        mock_get_emails.return_value = ["post1", "post2"]
        args = self.Args(
            interactive=False,
            delete=False,
            source="any",
            verbose=False,
            destination="",
            text="",
        )
        list_folder(args, "gmail")
        mock_module_rules.from_config.assert_called_once()
        mock_module_rules.from_config.return_value.selectRuleInteractive.assert_called_once_with(
            service="gmail", title="Select mail account"
        )
        mock_get_emails.assert_called_once_with(args, mock_api_src)
        mock_display_posts.assert_called_once_with(mock_api_src, ["post1", "post2"])

    @patch("manage_agenda.sources.display_posts")
    @patch("manage_agenda.sources._get_emails_from_folder")
    @patch("manage_agenda.sources.moduleRules")
    def test_list_gmail_folder_without_posts(
        self, mock_module_rules, mock_get_emails, mock_display_posts
    ):
        mock_api_src = MagicMock()
        mock_module_rules.from_config.return_value.selectRuleInteractive.return_value = mock_api_src
        mock_get_emails.return_value = None
        args = self.Args(
            interactive=False,
            delete=False,
            source="any",
            verbose=False,
            destination="",
            text="",
        )
        list_folder(args, "gmail")
        mock_module_rules.from_config.assert_called_once()
        mock_module_rules.from_config.return_value.selectRuleInteractive.assert_called_once_with(
            service="gmail", title="Select mail account"
        )
        mock_get_emails.assert_called_once_with(args, mock_api_src)
        mock_display_posts.assert_called_once_with(mock_api_src, None)


class TestSourceUtilities(unittest.TestCase):
    def test_print_first_10_lines_short(self):
        """Test print_first_10_lines with content shorter than 10 lines."""
        import io

        from manage_agenda.sources import print_first_10_lines

        content = "line1\nline2\nline3"
        captured_output = io.StringIO()
        sys.stdout = captured_output
        print_first_10_lines(content, "test")
        sys.stdout = sys.__stdout__
        output = captured_output.getvalue()

        self.assertIn("line1", output)
        self.assertIn("line2", output)
        self.assertIn("line3", output)

    def test_print_first_10_lines_long(self):
        """Test print_first_10_lines with content longer than 10 lines."""
        import io

        from manage_agenda.sources import print_first_10_lines

        content = "\n".join([f"line{i}" for i in range(20)])
        captured_output = io.StringIO()
        sys.stdout = captured_output
        print_first_10_lines(content)
        sys.stdout = sys.__stdout__
        output = captured_output.getvalue()

        self.assertIn("line0", output)
        self.assertIn("line9", output)
        self.assertNotIn("line10", output)

    @patch("manage_agenda.sources.moduleRules")
    def test_get_add_sources(self, mock_module_rules):
        """Test get_add_sources returns correct sources."""
        from manage_agenda.sources import get_add_sources

        mock_rules = MagicMock()
        mock_rules.selectRule.return_value = ["gmail1", "imap1"]
        mock_module_rules.from_config.return_value = mock_rules

        sources = get_add_sources(rules=mock_rules)

        print(f"Sources: {sources}")
        self.assertIn("gmail1", sources[0])
        self.assertIn("imap1", sources[0])
        self.assertIn("web", str(sources[1]))
        self.assertIn("http", str(sources[1]))
        self.assertIn(("text", "set", "(enter filenames or leave empty)"), sources[1])
        self.assertIn(("image", "set", "(enter filenames or leave empty)"), sources[1])

    def test_get_post_datetime_and_diff_timestamp(self):
        """Test _get_post_datetime_and_diff with timestamp."""
        from manage_agenda.sources import _get_post_datetime_and_diff

        timestamp = str(int(datetime.datetime.now().timestamp() * 1000))
        post_datetime, time_diff = _get_post_datetime_and_diff(timestamp)

        self.assertIsInstance(post_datetime, datetime.datetime)
        self.assertIsInstance(time_diff, datetime.timedelta)
        self.assertLess(time_diff.days, 1)

    def test_get_post_datetime_and_diff_email_format(self):
        """Test _get_post_datetime_and_diff with email date format."""
        from manage_agenda.sources import _get_post_datetime_and_diff

        email_date = formatdate(timeval=datetime.datetime.now().timestamp(), localtime=True)
        post_datetime, time_diff = _get_post_datetime_and_diff(email_date)

        self.assertIsInstance(post_datetime, datetime.datetime)
        self.assertIsInstance(time_diff, datetime.timedelta)

    @patch("builtins.input", return_value="y")
    def test_delete_email_interactive_confirm(self, mock_input):
        """Test _delete_email with interactive confirmation."""
        from manage_agenda.sources import _delete_email

        args = Args(interactive=True, delete=False)
        mock_api_src = MagicMock()
        mock_api_src.service = "gmail"
        mock_api_src.getChannel.return_value = "test_folder"
        mock_api_src.getLabels.return_value = [{"id": "label_1"}]

        _delete_email(args, mock_api_src, "post123", "test_source")

        mock_api_src.modifyLabels.assert_called_once()

    def test_delete_email_non_interactive_auto_confirms(self):
        """Test _delete_email automatically confirms outside interactive mode."""
        from manage_agenda.sources import _delete_email

        args = Args(interactive=False, delete=False)
        mock_api_src = MagicMock()
        mock_api_src.service = "gmail"
        mock_api_src.getChannel.return_value = "test_folder"
        mock_api_src.getLabels.return_value = [{"id": "label_1"}]

        _delete_email(args, mock_api_src, "post123", "test_source")

        mock_api_src.modifyLabels.assert_called_once()
        mock_api_src.deletePostId.assert_not_called()

    def test_delete_email_imap(self):
        """Test _delete_email with IMAP service."""
        from manage_agenda.sources import _delete_email

        args = Args(interactive=False, delete=True)
        mock_api_src = MagicMock()
        mock_api_src.service = "imap"
        mock_api_src.deletePostId.return_value = {"success": True}
        mock_api_src.getClient.return_value.expunge.return_value = ("OK", [None])

        _delete_email(args, mock_api_src, "post123", "test_source")

        mock_api_src.deletePostId.assert_called_once_with("post123")
        mock_api_src.getClient().expunge.assert_called_once_with()

    def test_delete_email_retry(self):
        """Test _delete_email with connection error and retry."""
        from manage_agenda.sources import _delete_email

        args = Args(interactive=False, delete=True)
        mock_api_src = MagicMock()
        mock_api_src.service = "imap"
        mock_api_src.deletePostId.side_effect = [Exception("Connection error"), None]

        with patch("manage_agenda.sources.moduleRules") as mock_module_rules:
            mock_rules = MagicMock()
            mock_rules.more.get.return_value = {}
            mock_new_api_src = MagicMock()
            mock_new_api_src.service = "imap"
            mock_rules.readConfigSrc.return_value = mock_new_api_src
            mock_module_rules.from_config.return_value = mock_rules

            _delete_email(args, mock_api_src, "post123", "test_source")

            self.assertEqual(mock_api_src.deletePostId.call_count, 1)
            mock_rules.readConfigSrc.assert_called_once_with("", "test_source", {})
            mock_new_api_src.deletePostId.assert_called_once_with("post123")

    def test_delete_email_retry_failure(self):
        """Test _delete_email with connection error and all retries fail."""
        from manage_agenda.sources import _delete_email

        args = Args(interactive=False, delete=True)
        mock_api_src = MagicMock()
        mock_api_src.service = "imap"
        mock_api_src.deletePostId.side_effect = Exception("Connection error 1")

        with (
            patch("manage_agenda.sources.moduleRules") as mock_module_rules,
            patch("manage_agenda.sources.logging.error") as mock_logging_error,
        ):
            mock_rules = MagicMock()
            mock_rules.more.get.return_value = {}
            mock_new_api_src = MagicMock()
            mock_new_api_src.service = "imap"
            mock_new_api_src.deletePostId.side_effect = Exception("Connection error 2")
            mock_rules.readConfigSrc.return_value = mock_new_api_src
            mock_module_rules.from_config.return_value = mock_rules

            _delete_email(args, mock_api_src, "post123", "test_source")

            self.assertEqual(mock_api_src.deletePostId.call_count, 1)
            self.assertEqual(mock_new_api_src.deletePostId.call_count, 1)
            mock_logging_error.assert_called_once_with(
                "Could not delete email post123 after 2 attempts: Connection error 2"
            )

    def test_is_email_too_old_recent(self):
        """Test _is_email_too_old with recent email."""
        from manage_agenda.sources import _is_post_too_old

        args = Args(interactive=False, verbose=False)
        time_diff = datetime.timedelta(days=3)

        result = _is_post_too_old(args, time_diff)

        self.assertFalse(result)

    def test_is_email_too_old_old_non_interactive(self):
        """Test _is_email_too_old with old email, non-interactive."""
        from manage_agenda.sources import _is_post_too_old

        args = Args(interactive=False, verbose=True)
        time_diff = datetime.timedelta(days=10)

        result = _is_post_too_old(args, time_diff)

        self.assertTrue(result)

    @patch("builtins.input", return_value="n")
    def test_is_email_too_old_interactive_reject(self, mock_input):
        """Test _is_email_too_old with interactive rejection."""
        from manage_agenda.sources import _is_post_too_old

        args = Args(interactive=True, verbose=False)
        time_diff = datetime.timedelta(days=10)

        result = _is_post_too_old(args, time_diff)

        self.assertTrue(result)

    @patch("builtins.input", return_value="y")
    def test_is_email_too_old_interactive_accept(self, mock_input):
        """Test _is_email_too_old with interactive acceptance."""
        from manage_agenda.sources import _is_post_too_old

        args = Args(interactive=True, verbose=False)
        time_diff = datetime.timedelta(days=10)

        result = _is_post_too_old(args, time_diff)

        self.assertFalse(result)

    @patch("manage_agenda.sources.display_posts")
    @patch("manage_agenda.sources._get_events_from_calendar")
    @patch("manage_agenda.sources.moduleRules")
    def test_list_gcalendar_folder_with_posts(
        self, mock_module_rules, mock_get_events, mock_display_posts
    ):
        """Test listing a calendar folder with posts."""
        args = Args(interactive=False, delete=False, verbose=False)
        mock_api_src = MagicMock()
        events = [
            {"id": "1", "date": "2024-01-01", "title": "Event 1"},
            {"id": "2", "date": "2024-01-02", "title": "Event 2"},
        ]
        mock_module_rules.from_config.return_value.selectRuleInteractive.return_value = mock_api_src
        mock_get_events.return_value = events

        list_folder(args, "gcalendar")

        mock_get_events.assert_called_once_with(args, mock_api_src)
        mock_display_posts.assert_called_once_with(mock_api_src, events)

    @patch("manage_agenda.sources.display_posts")
    @patch("manage_agenda.sources._get_events_from_calendar")
    @patch("manage_agenda.sources.moduleRules")
    def test_list_gcalendar_folder_without_posts(
        self, mock_module_rules, mock_get_events, mock_display_posts
    ):
        """Test listing a calendar folder when no events are found."""
        args = Args(interactive=False, delete=False, verbose=False)
        mock_api_src = MagicMock()
        mock_module_rules.from_config.return_value.selectRuleInteractive.return_value = mock_api_src
        mock_get_events.return_value = None

        list_folder(args, "gcalendar")

        mock_get_events.assert_called_once_with(args, mock_api_src)
        mock_display_posts.assert_called_once_with(mock_api_src, None)

    def test_get_emails_from_folder_success(self):
        """Test _get_emails_from_folder with successful retrieval."""
        from manage_agenda.sources import _get_emails_from_folder

        args = Args(interactive=False, delete=False, verbose=False)

        mock_api_src = MagicMock()
        mock_api_src.getClient.return_value = MagicMock()
        mock_api_src.service = "gmail"
        mock_api_src.getLabels.return_value = [{"id": "label1", "name": "zAgenda"}]
        mock_api_src.getPosts.return_value = [{"id": "1"}, {"id": "2"}]

        posts = _get_emails_from_folder(args, mock_api_src)

        self.assertIsNotNone(posts)
        self.assertEqual(len(posts), 2)

    def test_get_emails_from_folder_no_label(self):
        """Test _get_emails_from_folder when the label does not exist."""
        import io

        from manage_agenda.sources import _get_emails_from_folder

        args = Args(interactive=False, delete=False, verbose=False)

        mock_api_src = MagicMock()
        mock_api_src.service = "gmail"
        mock_api_src.getLabels.return_value = []

        captured_output = io.StringIO()
        sys.stdout = captured_output
        posts = _get_emails_from_folder(args, mock_api_src)
        sys.stdout = sys.__stdout__

        self.assertIsNone(posts)

    def test_get_emails_from_folder_no_imap_label(self):
        """Test _get_emails_from_folder when the IMAP label does not exist."""
        from manage_agenda.sources import _get_emails_from_folder

        args = Args(interactive=False, delete=False, verbose=False)

        mock_api_src = MagicMock()
        mock_api_src.getClient.return_value = MagicMock()
        mock_api_src.service = "imap"
        mock_api_src.getLabels.return_value = []

        posts = _get_emails_from_folder(args, mock_api_src)

        self.assertIsNone(posts)

    def test_get_emails_from_folder_no_posts(self):
        """Test _get_emails_from_folder when no posts found."""
        from manage_agenda.sources import _get_emails_from_folder

        args = Args(interactive=False, delete=False, verbose=False)

        mock_api_src = MagicMock()
        mock_api_src.getClient.return_value = MagicMock()
        mock_api_src.service = "gmail"
        mock_api_src.getLabels.return_value = [{"id": "label1"}]
        mock_api_src.getPosts.return_value = []

        posts = _get_emails_from_folder(args, mock_api_src)

        self.assertEqual(posts, [])

    @patch("manage_agenda.sources.display_posts")
    @patch("manage_agenda.sources._get_emails_from_folder")
    @patch("manage_agenda.sources.moduleRules")
    def test_list_gmail_folder_with_posts(
        self, mock_module_rules, mock_get_emails, mock_display_posts
    ):
        """Test listing a Gmail folder with posts."""
        args = Args(interactive=False, delete=False, verbose=False)

        mock_api_src = MagicMock()
        posts = [{"id": "1"}, {"id": "2"}]
        mock_module_rules.from_config.return_value.selectRuleInteractive.return_value = mock_api_src
        mock_get_emails.return_value = posts

        list_folder(args, "gmail")

        mock_module_rules.from_config.return_value.selectRuleInteractive.assert_called_once_with(
            service="gmail", title="Select mail account"
        )
        mock_get_emails.assert_called_once_with(args, mock_api_src)
        mock_display_posts.assert_called_once_with(mock_api_src, posts)

    @patch("manage_agenda.sources.print_events_summary")
    @patch("manage_agenda.sources.process_email_cli")
    @patch("manage_agenda.sources.get_add_sources")
    @patch("manage_agenda.sources.select_llm")
    def test_add_events_cli_non_interactive_prints_summary(
        self, mock_select_llm, mock_get_sources, mock_process_email, mock_print_summary
    ):
        """Test add_events_cli calls print_events_summary in non-interactive mode."""
        from manage_agenda.sources import add_events_cli

        args = Args(interactive=False, source="gmail", verbose=False)
        mock_get_sources.return_value = (["gmail"], [])
        mock_llm = MagicMock()
        mock_select_llm.return_value = mock_llm
        added_events = [{"summary": "Test Event"}]
        mock_process_email.return_value = added_events

        result = add_events_cli(args)

        self.assertEqual(result, added_events)
        mock_print_summary.assert_called_once_with(added_events)

    @patch("manage_agenda.sources.print_events_summary")
    @patch("manage_agenda.sources.process_email_cli")
    @patch("manage_agenda.sources.select_from_list")
    @patch("manage_agenda.sources.get_add_sources")
    @patch("manage_agenda.sources.select_llm")
    def test_add_events_cli_interactive_does_not_print_summary(
        self, mock_select_llm, mock_get_sources, mock_select_from_list, mock_process_email, mock_print_summary
    ):
        """Test add_events_cli does NOT call print_events_summary in interactive mode."""
        from manage_agenda.sources import add_events_cli

        args = Args(interactive=True, source=None, verbose=False)
        mock_get_sources.return_value = (["gmail"], [])
        mock_select_from_list.return_value = (0, "gmail")
        mock_llm = MagicMock()
        mock_select_llm.return_value = mock_llm
        added_events = [{"summary": "Test Event"}]
        mock_process_email.return_value = added_events

        result = add_events_cli(args)

        self.assertEqual(result, added_events)
        mock_print_summary.assert_not_called()

    @patch("manage_agenda.sources.print_events_summary")
    @patch("manage_agenda.sources.process_img_cli")
    @patch("manage_agenda.sources.get_add_sources")
    @patch("manage_agenda.sources.select_llm")
    def test_add_events_cli_image_source_selects_multimodal_llm(
        self, mock_select_llm, mock_get_sources, mock_process_img, mock_print_summary
    ):
        """Test add_events_cli passes multimodal=True to select_llm when source is image."""
        from manage_agenda.sources import add_events_cli

        args = Args(interactive=False, source="image", verbose=False)
        mock_get_sources.return_value = ([], [("image", "set", "")])
        mock_llm = MagicMock()
        mock_select_llm.return_value = mock_llm
        added_events = [{"summary": "Image Event"}]
        mock_process_img.return_value = added_events

        result = add_events_cli(args)

        self.assertEqual(result, added_events)
        mock_select_llm.assert_called_once_with(args, multimodal=True)
        mock_process_img.assert_called_once()

    @patch("manage_agenda.sources.print_events_summary")
    @patch("manage_agenda.sources.process_img_cli")
    @patch("manage_agenda.sources.get_add_sources")
    @patch("manage_agenda.sources.select_from_list")
    @patch("manage_agenda.sources.select_llm")
    def test_add_events_cli_image_interactive_selects_both_models(
        self, mock_select_llm, mock_sfl, mock_get_sources, mock_process_img, mock_print_summary
    ):
        """In interactive mode with image, user can select separate vision and text models up front."""
        from manage_agenda.sources import add_events_cli

        args = Args(interactive=True, source=None, verbose=False)
        mock_get_sources.return_value = ([], [("image", "set", "")])
        mock_sfl.return_value = (0, ("image", "set", ""))

        vision_model = MagicMock()
        vision_model.model_name = "vision-model"
        text_model = MagicMock()
        text_model.model_name = "text-model"
        mock_select_llm.side_effect = [vision_model, text_model]
        mock_process_img.return_value = [{"summary": "Event"}]

        with patch("builtins.input", return_value="n"):
            result = add_events_cli(args)

        self.assertEqual(mock_select_llm.call_count, 2)
        mock_select_llm.assert_any_call(args, multimodal=True, title="Select vision model provider")
        mock_select_llm.assert_any_call(args, multimodal=False, title="Select text model provider")
        mock_process_img.assert_called_once_with(
            args, vision_model, source_name=None, rules=ANY, txt_model=text_model
        )

    @patch("manage_agenda.sources.print_events_summary")
    @patch("manage_agenda.sources.process_img_cli")
    @patch("manage_agenda.sources.get_add_sources")
    @patch("manage_agenda.sources.select_from_list")
    @patch("manage_agenda.sources.select_llm")
    def test_add_events_cli_image_interactive_uses_same_model(
        self, mock_select_llm, mock_sfl, mock_get_sources, mock_process_img, mock_print_summary
    ):
        """In interactive mode with image, user accepting same model keeps vision model for text."""
        from manage_agenda.sources import add_events_cli

        args = Args(interactive=True, source=None, verbose=False)
        mock_get_sources.return_value = ([], [("image", "set", "")])
        mock_sfl.return_value = (0, ("image", "set", ""))

        vision_model = MagicMock()
        vision_model.model_name = "vision-model"
        mock_select_llm.return_value = vision_model
        mock_process_img.return_value = [{"summary": "Event"}]

        with patch("builtins.input", return_value="y"):
            result = add_events_cli(args)

        mock_select_llm.assert_called_once_with(args, multimodal=True, title="Select vision model provider")
        mock_process_img.assert_called_once_with(
            args, vision_model, source_name=None, rules=ANY, txt_model=vision_model
        )

    @patch("manage_agenda.sources.print_events_summary")
    @patch("manage_agenda.sources.process_img_cli")
    @patch("manage_agenda.sources.get_add_sources")
    @patch("manage_agenda.sources.select_from_list")
    @patch("manage_agenda.sources.select_llm")
    def test_add_events_cli_image_interactive_default_selects_second_model(
        self, mock_select_llm, mock_sfl, mock_get_sources, mock_process_img, mock_print_summary
    ):
        """In interactive mode with image, pressing Enter defaults to N (selecting separate text model)."""
        from manage_agenda.sources import add_events_cli

        args = Args(interactive=True, source=None, verbose=False)
        mock_get_sources.return_value = ([], [("image", "set", "")])
        mock_sfl.return_value = (0, ("image", "set", ""))

        vision_model = MagicMock()
        vision_model.model_name = "vision-model"
        text_model = MagicMock()
        text_model.model_name = "text-model"
        mock_select_llm.side_effect = [vision_model, text_model]
        mock_process_img.return_value = [{"summary": "Event"}]

        with patch("builtins.input", return_value=""):
            result = add_events_cli(args)

        self.assertEqual(mock_select_llm.call_count, 2)
        mock_select_llm.assert_any_call(args, multimodal=True, title="Select vision model provider")
        mock_select_llm.assert_any_call(args, multimodal=False, title="Select text model provider")
        mock_process_img.assert_called_once_with(
            args, vision_model, source_name=None, rules=ANY, txt_model=text_model
        )

    @patch("manage_agenda.sources.print_events_summary")
    @patch("manage_agenda.sources.process_txt_cli", return_value=[])
    @patch("manage_agenda.sources.get_add_sources")
    @patch("manage_agenda.sources.select_llm")
    def test_add_events_cli_passes_selected_text_directory(
        self, mock_select_llm, mock_get_sources, mock_process_txt, mock_print_summary
    ):
        """Passes a selected text directory through to the unified text helper."""
        import tempfile
        from pathlib import Path

        from manage_agenda.sources import add_events_cli

        with tempfile.TemporaryDirectory() as tmp_dir:
            directory = Path(tmp_dir)
            args = Args(interactive=False, source=str(directory), verbose=False)
            mock_get_sources.return_value = ([str(directory)], [])
            model = MagicMock()
            model.model_name = "test-model"
            mock_select_llm.return_value = model

            add_events_cli(args)

        mock_process_txt.assert_called_once_with(
            args, model, source_name=directory, rules=ANY
        )

    def test_is_image_source(self):
        """Test _is_image_source detection helper."""
        from manage_agenda.sources import _is_image_source

        self.assertTrue(_is_image_source("image"))
        self.assertTrue(_is_image_source("img"))
        self.assertTrue(_is_image_source(("image", "set", "prompt")))
        self.assertTrue(_is_image_source("poster.png"))
        self.assertTrue(_is_image_source("flyer.JPEG"))
        self.assertFalse(_is_image_source("gmail"))
        self.assertFalse(_is_image_source("text"))
        self.assertFalse(_is_image_source("web"))
        self.assertFalse(_is_image_source(None))


class TestTextFileDiscovery(unittest.TestCase):
    def test_discovers_default_directory_files(self):
        """Uses MSG_TXT_DIR when no target is provided."""
        import tempfile
        from pathlib import Path

        from manage_agenda.sources import _discover_text_files

        with tempfile.TemporaryDirectory() as tmp_dir:
            text_file = Path(tmp_dir) / "agenda.txt"
            text_file.write_text("Agenda", encoding="utf-8")
            (Path(tmp_dir) / "image.jpg").write_text("Not text", encoding="utf-8")

            with patch("manage_agenda.sources.config") as mock_cfg:
                mock_cfg.MSG_TXT_DIR = tmp_dir
                result = _discover_text_files(None)

        self.assertEqual(result, [text_file])

    def test_discovers_directory_files(self):
        """Processes only text files in the requested directory."""
        import tempfile
        from pathlib import Path

        from manage_agenda.sources import _discover_text_files

        with tempfile.TemporaryDirectory() as tmp_dir:
            directory = Path(tmp_dir)
            first = directory / "a.txt"
            second = directory / "b.txt"
            first.write_text("A", encoding="utf-8")
            second.write_text("B", encoding="utf-8")

            result = _discover_text_files(directory)

        self.assertEqual(result, [first, second])

    def test_discovers_single_text_file(self):
        """Processes an explicitly requested text file."""
        import tempfile
        from pathlib import Path

        from manage_agenda.sources import _discover_text_files

        with tempfile.TemporaryDirectory() as tmp_dir:
            text_file = Path(tmp_dir) / "notes.txt"
            text_file.write_text("Notes", encoding="utf-8")

            result = _discover_text_files(text_file)

        self.assertEqual(result, [text_file])

    def test_discovers_explicit_text_file_list(self):
        """Processes exactly the valid text files from an explicit list."""
        import tempfile
        from pathlib import Path

        from manage_agenda.sources import _discover_text_files

        with tempfile.TemporaryDirectory() as tmp_dir:
            directory = Path(tmp_dir)
            first = directory / "first.txt"
            second = directory / "second.txt"
            other = directory / "photo.jpg"
            first.write_text("First", encoding="utf-8")
            second.write_text("Second", encoding="utf-8")
            other.write_text("Other", encoding="utf-8")

            result = _discover_text_files([second, other, first])

        self.assertEqual(result, [second, first])

    @patch("builtins.print")
    def test_reports_invalid_explicit_target(self, mock_print):
        """Does not fall back to the default directory for an invalid target."""
        from manage_agenda.sources import _get_msgs_from_folder

        _, posts = _get_msgs_from_folder(Args(), "/missing/notes.txt")

        self.assertIsNone(posts)
        mock_print.assert_called_once_with("No valid text files found in /missing/notes.txt")


class TestProcessImgCli(unittest.TestCase):
    """Tests for image processing functionality."""

    def setUp(self):
        self.args = Args(
            interactive=False,
            delete=None,
            source=None,
            verbose=False,
            destination=None,
            text=None,
        )
        self.mock_model = MagicMock()
        self.mock_model.model_name = "test-model"

    # --- _get_images_from_folder ---

    def test_get_images_from_folder_no_dir(self):
        """Returns None when the default image directory does not exist."""
        from manage_agenda.sources import _get_images_from_folder

        with patch("manage_agenda.sources.config") as mock_cfg:
            mock_cfg.MSG_IMG_DIR = "/nonexistent/img"
            mock_cfg.SUPPORTED_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg")
            result = _get_images_from_folder(self.args, source_name=None)
        self.assertIsNone(result)

    def test_get_images_from_folder_no_images(self):
        """Returns None when directory exists but has no images."""
        import tempfile

        from manage_agenda.sources import _get_images_from_folder

        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch("manage_agenda.sources.config") as mock_cfg:
                mock_cfg.MSG_IMG_DIR = tmp_dir
                mock_cfg.SUPPORTED_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg")
                result = _get_images_from_folder(self.args, source_name=None)
        self.assertIsNone(result)

    def test_get_images_from_folder_from_list(self):
        """Returns only valid image files from an explicit list."""
        import tempfile
        from pathlib import Path

        from manage_agenda.sources import _get_images_from_folder

        with tempfile.TemporaryDirectory() as tmp_dir:
            img1 = Path(tmp_dir) / "photo1.jpg"
            img1.write_bytes(b"fake-image-data")
            img2 = Path(tmp_dir) / "photo2.png"
            img2.write_bytes(b"fake-image-data")
            txt_file = Path(tmp_dir) / "notes.txt"
            txt_file.write_text("not an image")

            with patch("manage_agenda.sources.config") as mock_cfg:
                mock_cfg.MSG_IMG_DIR = tmp_dir
                mock_cfg.SUPPORTED_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg")
                result = _get_images_from_folder(
                    self.args, source_name=[str(img1), str(img2)]
                )

        self.assertIsNotNone(result)
        self.assertEqual(len(result), 2)
        names = {f.name for f in result}
        self.assertIn("photo1.jpg", names)
        self.assertIn("photo2.png", names)

    def test_get_images_from_folder_from_dir(self):
        """Returns image files when scanning a directory."""
        import tempfile
        from pathlib import Path

        from manage_agenda.sources import _get_images_from_folder

        with tempfile.TemporaryDirectory() as tmp_dir:
            img = Path(tmp_dir) / "event.jpg"
            img.write_bytes(b"fake-image-data")

            with patch("manage_agenda.sources.config") as mock_cfg:
                mock_cfg.MSG_IMG_DIR = tmp_dir
                mock_cfg.SUPPORTED_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg")
                result = _get_images_from_folder(self.args, source_name=None)

        self.assertIsNotNone(result)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].name, "event.jpg")

    def test_prompt_for_files_if_needed_with_existing_sources(self):
        """Returns source_name directly if already provided."""
        from manage_agenda.sources import _prompt_for_files_if_needed

        result = _prompt_for_files_if_needed(self.args, ["file1.txt"], "/tmp/dir")
        self.assertEqual(result, ["file1.txt"])

    def test_prompt_for_files_if_needed_interactive_user_enters_files(self):
        """In interactive mode, returns user-entered filenames."""
        from manage_agenda.sources import _prompt_for_files_if_needed

        self.args.interactive = True
        with patch("builtins.input", return_value="a.txt b.txt"):
            result = _prompt_for_files_if_needed(self.args, None, "/tmp/dir")
        self.assertEqual(result, ["a.txt", "b.txt"])

    def test_prompt_for_files_if_needed_interactive_empty_input(self):
        """In interactive mode with empty input, returns empty list and announces default dir."""
        from manage_agenda.sources import _prompt_for_files_if_needed

        self.args.interactive = True
        with patch("builtins.input", return_value=""):
            result = _prompt_for_files_if_needed(self.args, None, "/tmp/dir", item_name="texts")
        self.assertEqual(result, [])

    def test_prompt_for_files_if_needed_non_interactive(self):
        """In non-interactive mode without source_name, returns input source_name."""
        from manage_agenda.sources import _prompt_for_files_if_needed

        self.args.interactive = False
        result = _prompt_for_files_if_needed(self.args, None, "/tmp/dir", item_name="texts")
        self.assertIsNone(result)

    # --- process_img_cli ---

    @patch("manage_agenda.sources.process_txt_cli")
    def test_process_img_cli_no_images(self, mock_txt):
        """Returns empty list when no images are found."""
        from manage_agenda.sources import process_img_cli

        with patch("manage_agenda.sources._get_images_from_folder", return_value=None):
            result = process_img_cli(self.args, self.mock_model)
        self.assertEqual(result, [])
        mock_txt.assert_not_called()

    @patch("manage_agenda.sources.process_txt_cli", return_value=[{"summary": "Test"}])
    def test_process_img_cli_extracts_and_delegates(self, mock_txt):
        """Extracts text from each image and then calls process_txt_cli."""
        import tempfile
        from pathlib import Path

        from manage_agenda.sources import process_img_cli

        self.mock_model.generate_text_from_image.return_value = "Some extracted text"

        with tempfile.TemporaryDirectory() as tmp_dir:
            img = Path(tmp_dir) / "poster.jpg"
            img.write_bytes(b"fake-image-data")

            with patch("manage_agenda.sources.config") as mock_cfg:
                mock_cfg.MSG_IMG_DIR = tmp_dir
                mock_cfg.MSG_TXT_DIR = tmp_dir
                mock_cfg.SUPPORTED_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg")
                with patch("manage_agenda.sources._get_images_from_folder", return_value=[img]):
                    result = process_img_cli(self.args, self.mock_model)
                    staged_file = Path(tmp_dir) / "ocr_staging" / "poster.txt"
                    self.assertTrue(staged_file.is_file())
                    self.assertEqual(
                        staged_file.read_text(encoding="utf-8").splitlines()[0], "poster"
                    )
                    self.assertIn(
                        "Some extracted text", staged_file.read_text(encoding="utf-8")
                    )

        self.mock_model.generate_text_from_image.assert_called_once_with(img)
        mock_txt.assert_called_once_with(
            self.args, self.mock_model, source_name=[str(staged_file)], rules=None
        )
        self.assertEqual(result, [{"summary": "Test"}])

    @patch("manage_agenda.sources.process_txt_cli", return_value=[])
    def test_process_img_cli_skips_empty_extraction(self, mock_txt):
        """Skips images that return no extracted text."""
        import tempfile
        from pathlib import Path

        from manage_agenda.sources import process_img_cli

        self.mock_model.generate_text_from_image.return_value = ""

        with tempfile.TemporaryDirectory() as tmp_dir:
            img = Path(tmp_dir) / "blank.jpg"
            img.write_bytes(b"fake-image-data")

            with patch("manage_agenda.sources._get_images_from_folder", return_value=[img]):
                with patch("manage_agenda.sources.config") as mock_cfg:
                    mock_cfg.MSG_IMG_DIR = tmp_dir
                    mock_cfg.MSG_TXT_DIR = tmp_dir
                    mock_cfg.SUPPORTED_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg")
                    result = process_img_cli(self.args, self.mock_model)

        # process_txt_cli should not be called because no txt files were created
        mock_txt.assert_not_called()
        self.assertEqual(result, [])

    @patch("manage_agenda.sources.process_txt_cli", return_value=[{"summary": "Test"}])
    def test_process_img_cli_delegates_to_process_txt_cli_with_default_model(self, mock_txt):
        """When txt_model is not specified, process_img_cli delegates with the image model."""
        import tempfile
        from pathlib import Path

        from manage_agenda.sources import process_img_cli

        self.mock_model.generate_text_from_image.return_value = "Some extracted text"

        with tempfile.TemporaryDirectory() as tmp_dir:
            img = Path(tmp_dir) / "poster.jpg"
            img.write_bytes(b"fake-image-data")

            with patch("manage_agenda.sources.config") as mock_cfg:
                mock_cfg.MSG_IMG_DIR = tmp_dir
                mock_cfg.MSG_TXT_DIR = tmp_dir
                mock_cfg.SUPPORTED_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg")
                with patch("manage_agenda.sources._get_images_from_folder", return_value=[img]):
                    result = process_img_cli(self.args, self.mock_model)

        mock_txt.assert_called_once()
        self.assertEqual(mock_txt.call_args[0][1], self.mock_model)
        self.assertEqual(result, [{"summary": "Test"}])

    @patch("manage_agenda.sources.process_txt_cli", return_value=[{"summary": "Test"}])
    def test_process_img_cli_explicit_txt_model(self, mock_txt):
        """Explicit txt_model passed to process_img_cli is used for process_txt_cli."""
        import tempfile
        from pathlib import Path

        from manage_agenda.sources import process_img_cli

        self.mock_model.generate_text_from_image.return_value = "Some extracted text"
        explicit_txt_model = MagicMock()
        explicit_txt_model.model_name = "explicit-model"

        with tempfile.TemporaryDirectory() as tmp_dir:
            img = Path(tmp_dir) / "poster.jpg"
            img.write_bytes(b"fake-image-data")

            with patch("manage_agenda.sources.config") as mock_cfg:
                mock_cfg.MSG_IMG_DIR = tmp_dir
                mock_cfg.MSG_TXT_DIR = tmp_dir
                mock_cfg.SUPPORTED_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg")
                with patch("manage_agenda.sources._get_images_from_folder", return_value=[img]):
                    result = process_img_cli(self.args, self.mock_model, txt_model=explicit_txt_model)

        mock_txt.assert_called_once()
        self.assertEqual(mock_txt.call_args[0][1], explicit_txt_model)
        self.assertEqual(result, [{"summary": "Test"}])
