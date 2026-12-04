import datetime
import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import dateparser
from socialModules import moduleHtml
from socialModules.moduleContent import display_posts
from socialModules.moduleRules import moduleRules
from socialModules.configMod import CONFIGDIR, select_from_list

from manage_agenda.base import format_time
from manage_agenda.config import config
from manage_agenda.connections import select_api
from manage_agenda.events import print_events_summary
from manage_agenda.extraction import _process_event_with_llm_and_calendar
from manage_agenda.llm import select_llm
from manage_agenda.web import reduce_html


@dataclass
class Args:
    """Arguments container for CLI commands."""

    interactive: bool = False
    delete: Optional[bool] = None
    source: Optional[str] = None
    ai: Optional[str] = None
    verbose: bool = False
    destination: Optional[str] = None
    text: Optional[str] = None
    output: str = "calendar"
    output_dir: Optional[str] = None
    force_refresh: bool = False
    start_date: Optional[str] = None
    title: Optional[str] = None


def get_add_sources(rules=None):
    """Returns a list of available sources for the add command."""
    rules = rules or moduleRules.from_config()
    email_sources = rules.selectRule(["gmail", "imap"])
    return email_sources, [("web/http", "set", "(Enter URLs or leave empty)")] + [
        ("text", "set", "(enter filenames or leave empty)")
    ] + [
        ("image", "set", "(enter filenames or leave empty)")
    ]


def print_first_lines(content, content_type="content", *, n=10, title=None):
    """Prints the first n lines of the given content, or all lines if n is None."""
    if not isinstance(content, str):
        if isinstance(content, list) and content and isinstance(content[0], dict):
            for i, item in enumerate(content):
                print_first_lines(item, n=n, title=f"{title or content_type} {i + 1}/{len(content)}")
            return
        if isinstance(content, (dict, list)):
            content = json.dumps(content, indent=2)
        else:
            content = str(content)
    header = title or f"First {n} lines of {content_type}"
    print(f"\n--- {header} ---")
    for i, line in enumerate(content.splitlines()):
        if n is not None and i >= n:
            break
        print(line)
    print("-------------------------------------\n")


# Backward-compatible alias
print_first_10_lines = print_first_lines


def _discover_text_files(target: Path | list[Path] | str | None) -> list[Path]:
    """Return valid text files for a directory, file, explicit list, or default directory."""
    if target is None:
        target = Path(config.MSG_TXT_DIR)

    if isinstance(target, (str, Path)):
        target_path = Path(target)
        if target_path.is_dir():
            return sorted(path for path in target_path.glob("*.txt") if path.is_file())
        if target_path.is_file() and target_path.suffix.lower() == ".txt":
            return [target_path]
        return []

    return [
        path
        for item in target
        if (path := Path(item)).is_file() and path.suffix.lower() == ".txt"
    ]


def _get_msgs_from_folder(args, target=None, rules=None):
    """Read text posts from a directory, file, explicit file list, or default directory."""
    txt_files = _discover_text_files(target)

    posts = []
    for file_path in txt_files:
        with open(file_path, encoding="utf-8") as f:
            content = f.read()
            file_name = file_path.stem
            posts.append([file_name, content])

    if not posts:
        source = target if target is not None else Path(config.MSG_TXT_DIR)
        print(f"No valid text files found in {source}")
        return None, None

    return None, posts


def _get_events_from_calendar(args, api_src, calendar=None):
    """Helper function to get events from a specific calendar."""
    "FIXME: maybe a folder argument?"

    if calendar:
        api_src.setCalendar(calendar)
    api_src.setPosts()
    posts = api_src.getPosts()

    return posts


def _get_emails_from_folder(args, api_src, folder=None):
    """Helper function to get emails from a specific folder."""
    "FIXME: maybe a folder argument?"

    posts = None

    if not folder:
        folder = "INBOX/zAgenda" if "imap" in api_src.service.lower() else "zAgenda"
    api_src.setPostsType("posts")
    api_src.setLabels()
    label = api_src.getLabels(folder)
    if not label:
        print(f"There are no posts tagged with label {folder}")
    else:
        api_src.setChannel(folder)
        api_src.setPosts()
        posts = api_src.getPosts()

    return posts


def list_folder(args, service):
    """List posts from the selected folder for a supported service."""
    rules = moduleRules.from_config()
    if service in ["email", "imap", "gmail"]:
        api_src = rules.selectRuleInteractive(service=service, title="Select mail account")
        posts = _get_emails_from_folder(args, api_src)
    elif service == "gcalendar":
        api_src = rules.selectRuleInteractive(service=service, title="Select calendar account")
        posts = _get_events_from_calendar(args, api_src)
    else:
        raise ValueError(f"Unsupported folder service: {service}")
    display_posts(api_src, posts)


def _get_post_datetime_and_diff(post_date):
    """
    Calculates the post datetime and the difference in days from now.

    Args:
        post_date (str or datetime.datetime): The date of the post.

    Returns:
        tuple: A tuple containing the post datetime and the time difference in days.
    """
    if isinstance(post_date, datetime.datetime):
        post_date_time = post_date
    elif post_date.isdigit():
        post_date_time = datetime.datetime.fromtimestamp(int(post_date) / 1000)
    else:
        from email.utils import parsedate_to_datetime

        try:
            post_date_time = parsedate_to_datetime(post_date)
        except (ValueError, TypeError):
            parsed = dateparser.parse(post_date)
            if parsed is not None:
                post_date_time = parsed
            else:
                try:
                    parts = [int(p) for p in post_date.split("-") if p.isdigit()]
                    post_date_time = datetime.datetime(parts[0], parts[1], parts[2])
                except (IndexError, ValueError):
                    post_date_time = datetime.datetime.now()

    try:
        import pytz

        # Define the timezone
        madrid_tz = pytz.timezone("Europe/Madrid")

        # Make post_date_time timezone-aware if it's naive
        if post_date_time.tzinfo is None:
            post_date_time = madrid_tz.localize(post_date_time)

        # Get the current time as timezone-aware
        now_aware = datetime.datetime.now(madrid_tz)

        time_difference = now_aware - post_date_time
        logging.debug("Date: %s Diff: %s", post_date_time, time_difference.days)
    except Exception as e:
        logging.error("Error processing post date: %s", e)
        time_difference = datetime.timedelta(0)

    return post_date_time, time_difference


def _delete_email(args, api_src, post_id, source_name, rules=None):
    """Deletes an email, handling interactive confirmation and connection errors."""
    delete_confirmed = False
    if args.interactive:
        confirmation = input("Do you want to remove the label from the email? (y/n): ")
        if confirmation.lower() == "y":
            delete_confirmed = True
    else:
        delete_confirmed = True

    if delete_confirmed:
        max_retries = 1
        label = None
        for attempt in range(max_retries + 1):
            try:
                logging.debug("Service: %s", api_src.service.lower())
                res = ""
                if "imap" not in api_src.service.lower():
                    logging.info("label: %s", api_src.getChannel())
                    folder = api_src.getChannel()
                    label = api_src.getLabels(folder)
                    logging.info("Label: %s", label)
                    res = api_src.modifyLabels(post_id, label[0], None)
                    logging.info("Label removed from email %s", post_id)
                else:
                    label = api_src.getChannel()
                    client = api_src.getClient()
                    client.select(label)
                    res = api_src.deletePostId(post_id)
                    if isinstance(res, dict):
                        delete_succeeded = res.get("success", False)
                    else:
                        delete_succeeded = "Fail!" not in str(res)
                    if delete_succeeded:
                        expunge_status, expunge_data = client.expunge()
                        logging.info(
                            "Expunge result: (%s), %s",
                            expunge_status,
                            expunge_data,
                        )
                        if expunge_status != "OK":
                            delete_succeeded = False
                            logging.error(
                                "Could not expunge deleted email %s: %s",
                                post_id,
                                expunge_data,
                            )
                    logging.info("State: %s", client.state)
                logging.info("Res: %s", res)
                if "imap" in api_src.service.lower():
                    success = delete_succeeded
                elif isinstance(res, dict):
                    success = res.get("success", False)
                else:
                    success = "Fail!" not in str(res)
                if success:
                    logging.info("Email %s processed successfully", post_id)
                    return  # Success
            except Exception as e:
                logging.warning("Attempt %d of %d failed: %s", attempt + 1, max_retries + 1, e)
                if attempt < max_retries:
                    logging.info("Retrying to connect to the email server...")

                    rules = rules or moduleRules.from_config()
                    logging.info("Source: %s", source_name)
                    source_details = rules.more.get(source_name, {})
                    api_src = rules.readConfigSrc("", source_name, source_details)
                    if label:
                        api_src.setChannel(label)
                else:
                    logging.error(
                        f"Could not delete email {post_id} after {max_retries + 1} attempts: {e}"
                    )
                    return  # Exit after last attempt failure


def _is_post_too_old(args, time_difference):
    """Checks if an email is too old and confirms processing if interactive."""
    if time_difference.days > 7:
        if args.interactive:
            confirmation = input(
                f"The post has {time_difference.days} days. Do you want to process it? (y/n): "
            )
            if confirmation.lower() != "y":
                return True
        else:
            if args.verbose:
                print(f"Too old ({time_difference.days} days), skipping.")
            return True
    return False


def _process_common_flow(
    args, model, items, metadata_extractor, content_extractor, item_cleaner=None, rules=None
):
    """
    Common flow for processing items (emails, web pages).

    metadata_extractor: func(item, index) -> (post_id, post_title, post_date)
    content_extractor: func(item, index, post_date_time, post_title) -> content_text
    item_cleaner: func(item, index, post_id) -> void
    """
    added_events = []
    for i, item in enumerate(items):
        # 1. Metadata
        post_id, post_title, post_date = metadata_extractor(item, i)

        print(f"Processing Title: {post_title}", flush=True)

        # 2. Check Age
        post_date_time, time_difference = _get_post_datetime_and_diff(post_date)
        if _is_post_too_old(args, time_difference):
            continue

        # 3. Content
        content_text = content_extractor(item, i, post_date_time, post_title)
        if not content_text:
            continue

        # 4. Print (Common)
        if args.verbose:
            print_first_10_lines(content_text, "content")

        # 5. Process with LLM
        processed_event, calendar_result = _process_event_with_llm_and_calendar(
            args, model, content_text, post_date_time, post_id, post_title, rules=rules
        )

        # processed_event = True

        if processed_event:
            if isinstance(processed_event, list):
                added_events.extend(processed_event)
            elif isinstance(processed_event, dict):
                added_events.append(processed_event)
            else:
                added_events.append({"summary": post_title})
            # 6. Post-process
            if item_cleaner:
                item_cleaner(item, i, post_id)

    return added_events


def _prompt_for_files_if_needed(args, source_name, default_dir, item_name="texts"):
    """Prompts for filenames if not provided in interactive mode, otherwise announces default folder."""
    if not source_name:
        if getattr(args, "interactive", False):
            source_name = input(
                f"Enter filenames separated by spaces (leave empty to use {default_dir}): "
            ).split()
            if not source_name:
                print("No filenames entered.")
        if not source_name:
            print(f"Extracting {item_name} from {default_dir}...")
    return source_name


def process_txt_cli(args, model, source_name=None, rules=None):
    """Processes txt files and creates calendar events."""
    res = []
    source_name = _prompt_for_files_if_needed(
        args, source_name, config.MSG_TXT_DIR, item_name="texts"
    )

    api_src, posts = _get_msgs_from_folder(args, source_name or None, rules=rules)

    if posts:

        def metadata_extractor(post, i):
            # Use getPostIdM if it exists, otherwise use getPostId
            if hasattr(api_src, "getPostIdM"):
                post_id = api_src.getPostIdM(post)
            else:
                post_id = post[0]

            lines_txt = post[1].split("\n")
            import re

            date = ""
            for line in reversed(lines_txt):
                match = re.search(r"(?i)date:\s*([^\s\n]+)", line)
                if match:
                    date = match.group(1)
                    break

            if not date and len(lines_txt) > 1:
                last_line = lines_txt[-1].strip() or lines_txt[-2].strip()
                if last_line:
                    parts = last_line.split(": ")
                    if len(parts) > 1:
                        date = "".join(parts[1:])

            if not date and len(lines_txt) > 1:
                date = lines_txt[1].split(" ")[-1]

            if " " in date:
                date = date.split(" ")[0]

            if not args.interactive:
                date = datetime.datetime.today()

            if "Subject: " in lines_txt:
                title = next((i for i, s in enumerate(lines_txt) if "Subject: " in s), -1)
            else:
                title = lines_txt[0]
            logging.info("Extracted info. PostId: %s Title: %s Date: %s", post_id, title, date)
            return post_id, title, date

        def content_extractor(post, i, post_date_time, post_title):
            lines_txt = post[1].split("\n")
            if "Subject: " in lines_txt:
                post_title = next((i for i, s in enumerate(lines_txt) if "Subject: " in s), -1)
            else:
                post_title = lines_txt[0]
            full_email_content = "\n".join(lines_txt[3:-1])
            date_message = lines_txt[-1].split(" ")[-1]
            # FIXME is this ok?
            date_message = datetime.datetime.today()
            return (
                f"Subject: {post_title}\n"
                f"Message: {full_email_content}\n"
                f"Message date: {date_message}\n"
            )

        def item_cleaner(post, i, post_id):
            pass

        res = _process_common_flow(
            args, model, posts, metadata_extractor, content_extractor, item_cleaner, rules=rules
        )
    return res


def _is_image_source(source):
    """Checks whether the selected source is an image or image file."""
    if not source:
        return False
    source_str = str(source).lower()
    if "image" in source_str or "img" in source_str:
        return True
    extensions = getattr(
        config,
        "SUPPORTED_IMAGE_EXTENSIONS",
        (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff"),
    )
    if isinstance(source, (str, Path)) and any(source_str.endswith(ext) for ext in extensions):
        return True
    if isinstance(source, (list, tuple)) and any(
        isinstance(item, (str, Path)) and any(str(item).lower().endswith(ext) for ext in extensions)
        for item in source
    ):
        return True
    return False


def _get_images_from_folder(args, source_name=None):
    """Helper function to get images stored in a folder or from file list."""
    image_extensions = getattr(
        config,
        "SUPPORTED_IMAGE_EXTENSIONS",
        (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff"),
    )

    if source_name and isinstance(source_name, list):
        image_files = [Path(p) for p in source_name]
    elif source_name and isinstance(source_name, (str, Path)):
        p = Path(source_name)
        if p.is_dir():
            image_files = [
                f for f in p.iterdir() if f.suffix.lower() in image_extensions
            ]
        else:
            image_files = [p]
    else:
        target_dir = Path(config.MSG_IMG_DIR)
        if not target_dir.exists():
            print(f"There is no {target_dir} directory")
            return None
        image_files = [
            f for f in target_dir.iterdir() if f.suffix.lower() in image_extensions
        ]

    valid_files = [f for f in image_files if f.is_file()]
    if not valid_files:
        if not source_name:
            target_dir = Path(config.MSG_IMG_DIR)
            if target_dir.exists():
                print(f"There are no images in {target_dir}")
        else:
            print(f"No valid image files found in {source_name}")
        return None

    return sorted(valid_files)


def _get_texts_from_images(args, model, source_name=None):
    """Extract text from images and save it in the OCR staging directory.

    Returns a list of paths to the generated text files (empty if no images
    were found or no text could be extracted).
    """
    ret = []

    images = _get_images_from_folder(args, source_name)
    if images:
        target_txt_dir = Path(config.MSG_TXT_DIR) / "ocr_staging"
        target_txt_dir.mkdir(parents=True, exist_ok=True)

        txt_files = []
        for img_path in images:
            print(f"Extracting text from {img_path.name} with {model.model_name}...")
            start_time = time.time()
            extracted_text = model.generate_text_from_image(img_path)
            elapsed_time = time.time() - start_time
            print(f"AI call took {format_time(elapsed_time)} ({elapsed_time:.2f} seconds)")
            if not extracted_text or not extracted_text.strip():
                print(f"Could not extract text from {img_path.name}, skipping.")
                continue

            extracted_text = (
                extracted_text.replace("\\r\\n", "\n")
                .replace("\\n", "\n")
                .replace("\r\n", "\n")
                .replace("\r", "\n")
            )

            try:
                mtime = img_path.stat().st_mtime
                date_str = datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                date_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            txt_content = (
                f"{img_path.stem}\n"
                f"Date: {date_str}\n\n"
                f"{extracted_text.strip()}\n\n"
                f"Date: {date_str}\n"
            )
            txt_path = target_txt_dir / f"{img_path.stem}.txt"
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(txt_content)
            txt_files.append(str(txt_path))
            ret = txt_files

    return ret


def process_img_cli(args, model, source_name=None, rules=None, txt_model=None):
    """Processes images by extracting text via AI and processing with existing text modules."""
    res = []
    source_name = _prompt_for_files_if_needed(
        args, source_name, config.MSG_IMG_DIR, item_name="images"
    )

    posts = _get_texts_from_images(args, model, source_name)

    if posts:
        res = process_txt_cli(args, txt_model or model, source_name=posts, rules=rules)
    return res


process_image_cli = process_img_cli


def process_email_cli(args, model, selected_source=None, rules=None):
    """Processes emails and creates calendar events."""
    res = []
    rules = rules or moduleRules.from_config()
    if selected_source:
        source_details = rules.more.get(selected_source, {})
        api_src = rules.readConfigSrc("", selected_source, source_details)
    else:
        api_src = select_api(args, "email", rules=rules)

    posts = _get_emails_from_folder(args, api_src)

    if posts:

        def metadata_extractor(post, i):
            # Use getPostIdM if it exists, otherwise use getPostId
            if hasattr(api_src, "getPostIdM"):
                post_id = api_src.getPostIdM(post)
            else:
                post_id = api_src.getPostId(post)
            return post_id, api_src.getPostTitle(post), api_src.getPostDate(post)

        def content_extractor(post, i, post_date_time, post_title):
            full_email_content = api_src.getPostBody(post)
            date_message = str(post_date_time).split(" ")[0]
            return (
                f"Subject: {post_title}\n"
                f"Message: {full_email_content}\n"
                f"Message date: {date_message}\n"
            )

        def item_cleaner(post, i, post_id):
            if "imap" in api_src.service.lower():
                # IMAP post IDs are sequence numbers; they may not match the
                # position in the filtered list returned by the server.
                post_pos = api_src.getPostId(post)
            else:
                post_pos = post_id
            _delete_email(args, api_src, post_pos, selected_source, rules=rules)

        res = _process_common_flow(
            args, model, posts, metadata_extractor, content_extractor, item_cleaner, rules=rules
        )
    return res


def _get_pages_from_urls(args, urls):

    page = moduleHtml.moduleHtml()
    if args.verbose:
        logging.debug("Urls: %s", urls)
    page.setUrl(urls)
    page.setApiPosts()
    posts = page.getPosts()

    if not posts:
        print(f"There are no posts with these urls {urls}")
        posts = None

    return page, posts


def _get_links_from_notes():
    """Extracts URLs from all notes in ~/notes."""
    try:
        from note_app import NoteManager

        notes_dir = os.path.expanduser("~/notes")
        if not os.path.exists(notes_dir):
            logging.warning("Notes directory %s does not exist", notes_dir)
            return {}

        manager = NoteManager(storage_dir=notes_dir)
        titles = manager.list_notes()
        url_to_notes = {}
        for title in titles:
            note = manager.read_note(title)
            if note:
                # get_urls() returns explicitly added URLs
                # get_links() returns URLs extracted from content
                note_urls = set(note.get_urls()) | set(note.get_links())
                for url in note_urls:
                    if url not in url_to_notes:
                        url_to_notes[url] = []
                    url_to_notes[url].append(title)
        return url_to_notes
    except ImportError:
        logging.warning("note_app not found. Cannot extract links from notes.")
        return {}
    except Exception as e:
        logging.error("Error extracting links from notes: %s", e)
        return {}


def process_web_cli(args, model, urls=None, force_refresh=False, rules=None):
    """Processes web pages and creates calendar events."""
    res = []
    url_to_notes = {}
    urls_input = None
    if not urls:
        if args.interactive:
            urls_input = input(
                "Enter URLs separated by spaces (leave empty to use ~/notes): "
            ).split()
        if not urls_input or not args.interactive:
            print("No URLs entered. Extracting links from ~/notes...")
            url_to_notes = _get_links_from_notes()
            if not url_to_notes:
                print("No links found in ~/notes.")
            else:
                logging.debug("Found notes: %s", url_to_notes)
                urls = list(url_to_notes.keys())
                logging.debug("Found total of links: %d", len(urls))
                logging.debug("Found links: %s", urls)
        else:
            urls = urls_input

    if urls:
        api_src, posts = _get_pages_from_urls(args, urls)

        if posts:
            # Instantiate manager if we might need to delete notes
            manager = None
            if url_to_notes:
                try:
                    from note_app import NoteManager

                    notes_dir = os.path.expanduser("~/notes")
                    manager = NoteManager(storage_dir=notes_dir)
                except ImportError:
                    pass

            def metadata_extractor(post, i):
                title = api_src.getPostTitle(post)
                if not title:
                    title = urls[i]

                # Generate a safe, readable filename from the URL
                import re

                from .web import extract_domain_and_path_from_url

                processed_url = extract_domain_and_path_from_url(urls[i])
                # Replace unsafe characters with underscores
                safe_id = re.sub(r"[^a-zA-Z0-9.-]", "_", processed_url)

                hash_value = hash(urls[i])

                # Truncate to a safe length (e.g., 150 chars) to avoid "File name
                # too long" errors
                if len(safe_id) > 130:
                    safe_id = safe_id[:130]
                safe_id = f"{safe_id}_{hash_value}"

                return safe_id, title, datetime.datetime.now()

            def content_extractor(post, i, post_date_time, post_title):
                web_content_reduced = reduce_html(urls[i], post, force_refresh=force_refresh)
                extracted_content = None
                if not web_content_reduced:
                    print(f"Could not process {urls[i]}, skipping.")
                else:
                    date_message = str(post_date_time).split(" ")[0]
                    extracted_content = (
                        f"Url: {urls[i]}\n"
                        f"Subject: {post_title}\n"
                        f"Message: {web_content_reduced}\n"
                        f"Message date: {date_message}\n"
                    )
                return extracted_content

            def item_cleaner(post, i, post_id):
                url = urls[i]
                if url in url_to_notes and manager:
                    for note_title in url_to_notes[url]:
                        print(f"Deleting note: {note_title}")
                        manager.delete_note(note_title)

            res = _process_common_flow(
                args, model, posts, metadata_extractor, content_extractor, item_cleaner, rules=rules
            )

    return res


def add_events_cli(args, rules=None):
    """Add entries to the calendar from various sources (email, web, text)."""
    rules = rules or moduleRules.from_config()

    sources, more_options = get_add_sources(rules=rules)

    if args.verbose:
        logging.debug("Source: %s", args.source)
        logging.debug("Sources: %s", sources)
        logging.debug("More options: %s", more_options)
    matches = []
    if args.source:
        matches = [item for item in sources if args.source in item]
        if not matches and more_options:
            matches = [item for item in more_options if args.source in str(item)]
    if args.interactive:
        sel, selected = select_from_list(
            sources, more_options=more_options, title="Sources of information"
        )
    else:
        selected = matches[0] if matches else None

    is_img = _is_image_source(selected)
    if args.interactive:
        title = "Select vision model provider" if is_img else "Select text model provider"
        model = select_llm(args, multimodal=is_img, title=title)
    else:
        model = select_llm(args, multimodal=is_img)
    print(f"Selected model: {model.model_name}")

    txt_model = model
    if is_img and args.interactive:
        try:
            use_same = input("Use the same AI model for text processing? (y/N): ").strip().lower()
        except (EOFError, IOError):
            use_same = "n"
        if not use_same or use_same in ["n", "no"]:
            txt_model = (
                select_llm(
                    args,
                    multimodal=False,
                    title="Select text model provider",
                )
                or model
            )
            print(f"Selected model for text processing: {getattr(txt_model, 'model_name', str(txt_model))}")

    events_added = []
    if selected:
        print(f"Selected source: {selected}")
        if hasattr(selected, "__iter__") and (
            ("web" in str(selected)) or ("http" in str(selected))
        ):
            url_list = None
            if isinstance(selected, str) and "http" in selected:
                url_list = selected.split(" ")
            raw_result = process_web_cli(
                args, model, urls=url_list, force_refresh=args.force_refresh, rules=rules
            )
        elif _is_image_source(selected):
            file_list = None
            if isinstance(selected, str) and "." in selected:
                file_list = selected.split(" ")
            raw_result = process_img_cli(
                args, model, source_name=file_list, rules=rules, txt_model=txt_model
            )
        elif hasattr(selected, "__iter__") and (
            ("text" in str(selected)) or os.path.exists(str(selected))
        ):
            text_target = None
            if isinstance(selected, str):
                if os.path.exists(selected):
                    text_target = Path(selected)
                elif "." in selected:
                    text_target = selected.split()
            raw_result = process_txt_cli(args, model, source_name=text_target, rules=rules)
        else:
            raw_result = process_email_cli(args, model, selected_source=selected, rules=rules)

        if isinstance(raw_result, list):
            events_added = raw_result
        elif isinstance(raw_result, dict):
            events_added = [raw_result]

    if not getattr(args, "interactive", False):
        print_events_summary(events_added)

    return events_added
