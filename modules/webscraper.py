"""Headless Selenium webscraper, SPA stability poller, and page classifier."""

import difflib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from urllib.parse import unquote, urlparse

from colorama import Fore, Style


def _color_enabled(stream=None):
    stream = stream if stream is not None else sys.stdout
    try:
        env = os.environ
        if env.get("NO_COLOR") is not None or env.get("TERM") == "dumb":
            return False
        return bool(stream.isatty())
    except Exception:
        return False


driver = None
_proxy = None
_thread_local = threading.local()
_drivers = []
_drivers_lock = threading.Lock()
shutdown_event = threading.Event()

CONTROL_USER = "zqx9k7m2w4p8t3v6"
LOAD_TIMEOUT_SECONDS = 12

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SITES_FILE = os.path.join(_BASE_DIR, "sites", "sites.json")
_MARKERS_FILE = os.path.join(_BASE_DIR, "sites", "markers.json")
_FIELDS_FILE = os.path.join(_BASE_DIR, "sites", "fields.json")


def _load_json_data(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _load_marker_list(markers, key):
    value = markers.get(key, []) if isinstance(markers, dict) else []
    if not isinstance(value, list):
        return ()
    return tuple(str(item) for item in value if isinstance(item, str))


_MARKERS_DATA = _load_json_data(_MARKERS_FILE, {})
BLOCKED_MARKERS = _load_marker_list(_MARKERS_DATA, "blocked")
BLOCKED_SOURCE_MARKERS = _load_marker_list(_MARKERS_DATA, "blocked_source")
CHROME_ERROR_MARKERS = _load_marker_list(_MARKERS_DATA, "chrome_error")
NOT_FOUND_TITLE_MARKERS = _load_marker_list(_MARKERS_DATA, "not_found_title")
NOT_FOUND_TEXT_MARKERS = _load_marker_list(_MARKERS_DATA, "not_found_text")
AUTH_TITLE_MARKERS = _load_marker_list(_MARKERS_DATA, "auth_title")
TRANSIENT_DRIVER_ERROR_MARKERS = _load_marker_list(_MARKERS_DATA, "transient_driver_error")


def _load_site_aliases():
    entries = _load_json_data(_SITES_FILE, [])
    aliases = {}
    if not isinstance(entries, list):
        return aliases
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        canonical = entry.get("site", "")
        for alias in entry.get("aliases", []) or []:
            if isinstance(alias, str) and alias and canonical:
                aliases[alias] = canonical
    return aliases


_SITE_ALIASES = _load_site_aliases()


def canonical_site(site_url):
    return _SITE_ALIASES.get(site_url, site_url)


def dedupe_sites(entries):
    seen = set()
    result = []
    for entry in entries:
        key = canonical_site(entry.get("site", ""))
        if key in seen:
            continue
        seen.add(key)
        result.append(entry)
    return result


_fields_cache = None
_fields_lock = threading.Lock()
_auto_fields = False
_show_all = False


def set_auto_fields(enabled):
    global _auto_fields
    _auto_fields = bool(enabled)


def set_show_all(enabled):
    global _show_all
    _show_all = bool(enabled)


def _norm_host_key(key):
    key = (key or "").strip().lower()
    if "://" in key:
        key = urlparse(key).hostname or key
    key = key.split("/")[0]
    return key[4:] if key.startswith("www.") else key


def _load_fields():
    global _fields_cache
    with _fields_lock:
        if _fields_cache is not None:
            return _fields_cache
        cache = {}
        if os.path.exists(_FIELDS_FILE):
            try:
                with open(_FIELDS_FILE, "r", encoding="utf-8") as f:
                    raw = json.load(f)
            except (OSError, ValueError) as exc:
                print(f"[FIELDS] could not parse {_FIELDS_FILE}: {exc}", file=sys.stderr)
                raw = {}
            if isinstance(raw, dict):
                for host, cfg in raw.items():
                    if isinstance(cfg, dict) and cfg:
                        cache[_norm_host_key(host)] = cfg
        _fields_cache = cache
        return cache


def fields_for_url(url):
    fields = _load_fields()
    host = (urlparse(url or "").hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host in fields:
        return fields[host]
    best = None
    for key in fields:
        if host.endswith("." + key) and (best is None or len(key) > len(best)):
            best = key
    return fields[best] if best else None


def set_driver_proxy(proxy):
    global _proxy
    _proxy = proxy


def get_driver():
    """Return a thread-local headless Chrome WebDriver (lazy-importing selenium)."""
    global driver
    existing = getattr(_thread_local, "driver", None)
    if existing is not None:
        return existing

    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    options = Options()
    if _proxy:
        options.add_argument(f"--proxy-server={_proxy}")
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1920,1080")
    options.add_argument("--remote-debugging-port=0")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    drv = webdriver.Chrome(options=options)
    drv.set_page_load_timeout(LOAD_TIMEOUT_SECONDS)
    with _drivers_lock:
        _drivers.append(drv)
    _thread_local.driver = drv
    driver = drv
    return drv


def _normalize(text):
    text = (
        (text or "")
        .replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2013", "-")
        .replace("\u2014", "-")
    )
    return re.sub(r"\s+", " ", text).strip().lower()


def _nick_pattern(name):
    return re.compile(
        r"(?<![A-Za-z0-9._-])" + re.escape(name) + r"(?![A-Za-z0-9._-])",
        re.IGNORECASE,
    )


def _has_nick(text, name):
    return bool(text and name and _nick_pattern(name).search(text))


def _mask(text, name):
    if not text or not name:
        return text or ""
    return _nick_pattern(name).sub("[user]", text)


def main_text(page):
    main = page.get("main") or ""
    body = page.get("body") or ""
    if len(main) < 200 and len(body) > len(main) * 2:
        return body
    return main or body


def similarity(a, b):
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def is_blocked(page):
    title = _normalize(page.get("title", ""))
    lead = _normalize(main_text(page)[:600])
    text = title + " " + lead
    if any(marker in text for marker in BLOCKED_MARKERS):
        return True
    head = _normalize(page.get("source", "")[:8000])
    return any(marker in head for marker in BLOCKED_SOURCE_MARKERS)


def is_chrome_error(page):
    source = _normalize(page.get("source", "")[:5000])
    return any(marker in source for marker in CHROME_ERROR_MARKERS)


def _title_says_not_found(title):
    text = _normalize(title or "")
    return any(marker in text for marker in NOT_FOUND_TITLE_MARKERS)


def _text_says_not_found(text):
    t = _normalize(text or "")
    return _title_says_not_found(t) or any(marker in t for marker in NOT_FOUND_TEXT_MARKERS)


def _title_says_auth(title):
    text = _normalize(title or "")
    return any(marker in text for marker in AUTH_TITLE_MARKERS)


def _core_after_shared_chrome(a, b):
    if not a and not b:
        return 1.0, 0, 0
    if not a or not b:
        return 0.0, len(a), len(b)
    limit = min(len(a), len(b))
    pre = 0
    while pre < limit and a[pre] == b[pre]:
        pre += 1
    max_suf = min(len(a) - pre, len(b) - pre)
    suf = 0
    while suf < max_suf and a[len(a) - 1 - suf] == b[len(b) - 1 - suf]:
        suf += 1
    mid_a = a[pre : len(a) - suf if suf else len(a)]
    mid_b = b[pre : len(b) - suf if suf else len(b)]
    return similarity(mid_a, mid_b), len(mid_a), len(mid_b)


def _page_url_key(url):
    parsed = urlparse(url or "")
    host = (parsed.hostname or "").lower()
    for prefix in ("www.", "m."):
        if host.startswith(prefix):
            host = host[len(prefix) :]
            break
    path = unquote(parsed.path or "").rstrip("/")
    return host, path


def _same_page_url(requested, final):
    return bool(requested and final) and _page_url_key(requested) == _page_url_key(final)


def _nick_in_location(url, user):
    if not url or not user:
        return True
    parsed = urlparse(url)
    location = unquote(parsed.netloc + parsed.path)
    return _has_nick(location, user)


def _nick_in_heading(page, user):
    if _has_nick(page.get("title") or "", user):
        return True
    return _has_nick(_normalize(main_text(page)[:500]), user)


def classify_page(user_page, control_page, message, user, control_user=CONTROL_USER):
    """Pure classifier returning 'found', 'not_found', or 'unknown'."""
    if user_page is None or is_chrome_error(user_page) or is_blocked(user_page):
        return "unknown"

    if _title_says_not_found(user_page.get("title", "")):
        return "not_found"

    err = (message or "").strip()
    err_usable = err.lower() not in ("", "none", "no error message defined")
    user_text = _normalize(main_text(user_page))
    user_source = _normalize(user_page.get("source", ""))

    if _text_says_not_found(user_text):
        return "not_found"
    if err_usable and err.lower() in user_text:
        return "not_found"
    if err_usable and len(user_text) < 4000 and err.lower() in user_source[:200000]:
        return "not_found"
    if err_usable and len(user_text) < 4000:
        phrase = err.lower()
        haystack = user_text + " " + _normalize(user_page.get("title", ""))
        if phrase in haystack or phrase.split(". ")[-1].strip(" .") in haystack:
            return "not_found"

    if control_page is None or is_chrome_error(control_page) or is_blocked(control_page):
        return "unknown"

    control_text = _normalize(main_text(control_page))
    if err_usable:
        needle = err.lower().strip(" .")
        if needle and needle in user_text and needle in control_text:
            return "not_found"
        needle2 = needle.replace("\u2019", "'").replace("\u2018", "'")
        if needle2 and needle2 != needle and needle2 in user_text and needle2 in control_text:
            return "not_found"

    masked_user = _mask(user_text, user)
    masked_control = _mask(control_text, control_user)
    sim = similarity(masked_user, masked_control)
    title_sim = similarity(
        _mask(_normalize(user_page.get("title", "")), user),
        _mask(_normalize(control_page.get("title", "")), control_user),
    )

    user_title_norm = _normalize(user_page.get("title", ""))
    control_title_norm = _normalize(control_page.get("title", ""))
    if user_title_norm and user_title_norm == control_title_norm and sim >= 0.70:
        return "not_found"
    if masked_user and masked_user == masked_control and title_sim >= 0.90:
        return "not_found"

    if (
        user
        and _has_nick(user_page.get("title", ""), user)
        and not _title_says_not_found(user_page.get("title", ""))
        and not _title_says_auth(user_page.get("title", ""))
        and _nick_in_location(user_page.get("final", ""), user)
        and title_sim < 0.80
        and len(masked_user) >= 80
    ):
        core_sim, mid_user_len, mid_control_len = _core_after_shared_chrome(
            masked_user, masked_control
        )
        if mid_user_len >= 40 and mid_control_len >= 20 and core_sim < 0.55:
            return "found"

    if sim >= 0.98 and title_sim >= 0.90 and len(masked_user) >= 80:
        return "not_found"
    if sim >= 0.90 and len(masked_user) >= 200:
        return "not_found"

    if len(masked_user) >= 80 and len(masked_control) >= 80:
        prefix = 0
        for a, b in zip(masked_user, masked_control):
            if a != b:
                break
            prefix += 1
        if prefix >= 400 and prefix >= 0.70 * min(len(masked_user), len(masked_control)):
            return "not_found"
        if title_sim >= 0.90 and prefix >= 200:
            return "not_found"

    if len(masked_user) >= 40 and len(masked_control) >= 40:
        shorter, longer = sorted((masked_user, masked_control), key=len)
        if shorter in longer and len(shorter) / max(len(longer), 1) >= 0.70:
            return "not_found"

    if user and not _nick_in_location(user_page.get("final", ""), user):
        if _nick_in_heading(user_page, user) and sim < 0.90:
            return "found"
        return "not_found"

    if _nick_in_heading(user_page, user) and len(masked_user) >= 80 and sim < 0.80:
        return "found"
    if _nick_in_heading(user_page, user) and err_usable and _normalize(err) not in user_source and sim < 0.80:
        return "found"
    if err_usable and _normalize(err) not in user_source and sim < 0.80:
        return "found"
    if not err_usable and sim < 0.70 and _nick_in_location(user_page.get("final", ""), user):
        return "found"
    if _nick_in_location(user_page.get("final", ""), user) and sim < 0.50:
        return "found"
    return "unknown"


def extract_fields(drv, site_config, timeout=6):
    """Poll CSS/XPath selectors under a single shared deadline."""
    from selenium.common.exceptions import WebDriverException
    from selenium.webdriver.common.by import By

    by_map = {"css": By.CSS_SELECTOR, "xpath": By.XPATH}
    results = {name: None for name in site_config}
    pending = {
        name: cfg
        for name, cfg in site_config.items()
        if isinstance(cfg, dict) and cfg.get("by") in by_map and cfg.get("selector")
    }
    deadline = time.time() + timeout
    while pending:
        for name, cfg in list(pending.items()):
            try:
                elements = drv.find_elements(by_map[cfg["by"]], cfg["selector"])
            except WebDriverException as exc:
                emit_progress(f"[DEBUG] Bad selector for {name}: {_driver_error_text(exc)}")
                pending.pop(name)
                continue
            for el in elements:
                try:
                    attr = cfg.get("attr")
                    value = (
                        el.get_attribute(attr)
                        if attr
                        else (el.text or el.get_attribute("textContent"))
                    )
                except Exception:
                    continue
                value = " ".join((value or "").split())
                if value:
                    results[name] = value
                    pending.pop(name)
                    break
        if not pending or shutdown_event.is_set() or time.time() >= deadline:
            break
        time.sleep(0.4)
    return results


def _page_snapshot():
    from selenium.webdriver.common.by import By

    drv = get_driver()
    title = final = source = main = body = ""
    try:
        title = drv.title or ""
    except Exception:
        pass
    try:
        final = drv.current_url or ""
    except Exception:
        pass
    try:
        source = drv.page_source or ""
    except Exception:
        pass
    for tag, key in (("main", "main"), ("body", "body")):
        try:
            els = drv.find_elements(By.TAG_NAME, tag)
            text = els[0].text if els else ""
        except Exception:
            text = ""
        if key == "main":
            main = text or ""
        else:
            body = text or ""
    return {"title": title, "final": final, "source": source, "main": main, "body": body}


def _is_transient_driver_error(message):
    text = (message or "").lower()
    return any(marker in text for marker in TRANSIENT_DRIVER_ERROR_MARKERS)


def _driver_error_text(message, limit=120):
    text = " ".join(str(message or "").split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _restart_driver():
    close_driver()
    get_driver()


def _host_of(url):
    try:
        return urlparse(url or "").hostname or (url or "")
    except Exception:
        return url or ""


def _load(url, delay):
    from selenium.common.exceptions import TimeoutException, WebDriverException
    from urllib3.exceptions import HTTPError as Urllib3HTTPError
    from urllib3.exceptions import ReadTimeoutError

    if shutdown_event.is_set():
        return None, "interrupted"
    host = _host_of(url)
    drv = get_driver()
    for attempt in (0, 1):
        if shutdown_event.is_set():
            return None, "interrupted"
        timed_out = False
        try:
            drv.set_page_load_timeout(LOAD_TIMEOUT_SECONDS)
            drv.get(url)
        except (TimeoutException, ReadTimeoutError):
            if shutdown_event.is_set():
                return None, "interrupted"
            timed_out = True
            try:
                drv.execute_script("window.stop();")
            except Exception:
                pass
        except (WebDriverException, Urllib3HTTPError) as exc:
            if shutdown_event.is_set():
                return None, "interrupted"
            msg = str(exc)
            short = _driver_error_text(msg)
            if "ERR_NAME_NOT_RESOLVED" in msg:
                return None, "dns"
            if "ERR_CONNECTION_REFUSED" in msg:
                return None, "connection"
            if attempt == 0 and (
                isinstance(exc, Urllib3HTTPError) or _is_transient_driver_error(msg)
            ):
                emit_progress(f"[DRIVER] {host} - browser error; restarting ({short})")
                _restart_driver()
                drv = get_driver()
                continue
            emit_progress(f"[DRIVER] {host} - browser error: {short}")
            return None, "driver"

        deadline = time.time() + (3 if timed_out else max(delay or 0, 10))
        page = _page_snapshot()
        last_text = _normalize(main_text(page))
        stable_since = time.time() if len(last_text) >= 40 else None
        while time.time() < deadline:
            if shutdown_event.is_set():
                return None, "interrupted"
            time.sleep(0.7)
            if shutdown_event.is_set():
                return None, "interrupted"
            page = _page_snapshot()
            text_now = _normalize(main_text(page))
            if len(text_now) >= 40 and text_now == last_text:
                if stable_since is not None and time.time() - stable_since >= 0.7:
                    break
            else:
                stable_since = time.time() if len(text_now) >= 40 else None
            last_text = text_now

        if shutdown_event.is_set():
            return None, "interrupted"
        if timed_out:
            page["timed_out"] = True
            usable = len(_normalize(main_text(page))) >= 40 and _same_page_url(
                url, page.get("final", "")
            )
            if not usable:
                if attempt == 0:
                    if _show_all:
                        emit_progress(
                            f"[TIMEOUT] {host} - page did not load; retrying once"
                        )
                    _restart_driver()
                    drv = get_driver()
                    continue
                _restart_driver()
                return None, "timeout"
        return page, ""
    return None, "driver"


_control_cache = {}
_control_cache_lock = threading.Lock()


def control_page_for(site_url):
    if shutdown_event.is_set():
        return None
    key = (threading.get_ident(), site_url)
    with _control_cache_lock:
        if key in _control_cache:
            return _control_cache[key]
    page, _err = _load(site_url + CONTROL_USER, 2)
    if shutdown_event.is_set():
        return None
    with _control_cache_lock:
        _control_cache[key] = page
    return page


_PROGRESS_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_PROGRESS_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def _clean_progress_text(text):
    return _PROGRESS_CONTROL.sub("", _PROGRESS_ANSI.sub("", text or ""))


def _clip_progress_text(text, width):
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    return text[:width] if width <= 3 else text[: width - 3] + "..."


class _ProgressLine:
    FRAMES = ("|", "/", "-", "\\")

    def __init__(self, total, stream=None, tty=None, interval=0.1):
        self.total = total
        self._stream = stream if stream is not None else sys.stdout
        if tty is None:
            try:
                tty = bool(self._stream.isatty()) and os.environ.get("TERM") != "dumb"
            except Exception:
                tty = False
        self._tty = tty
        self._interval = interval
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread = None
        self._done = 0
        self._found = 0
        self._active = {}
        self._last_url = ""
        self._base = ""
        self._frame = 0
        self._drawn = False
        self._stopped = False
        if self._tty:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def _status_text_locked(self, url):
        pct = int(round(100.0 * self._done / self.total)) if self.total else 100
        head = f"[{self._done}/{self.total}] {pct}%"
        if self._found:
            head += f" found {self._found}"
        columns = max(20, shutil.get_terminal_size((80, 20)).columns)
        avail = max(8, columns - len(head) - 3)
        clipped = _clip_progress_text(_clean_progress_text(url), avail)
        return f"{head} {clipped}" if clipped else head

    def _current_url_locked(self):
        return next(reversed(self._active.values())) if self._active else self._last_url

    def _frame_draw_locked(self):
        frame = self.FRAMES[self._frame % len(self.FRAMES)]
        self._stream.write(f"\r\x1b[K{frame} {self._base}")
        self._stream.flush()
        self._drawn = True

    def _redraw_locked(self):
        if not self._tty:
            return
        self._base = self._status_text_locked(self._current_url_locked())
        try:
            self._frame_draw_locked()
        except Exception:
            pass

    def _run(self):
        while not self._stop_event.wait(self._interval):
            with self._lock:
                if self._stopped or not self._base:
                    continue
                self._frame += 1
                try:
                    self._frame_draw_locked()
                except Exception:
                    return

    def _clear_locked(self):
        if self._tty and self._drawn:
            self._stream.write("\r\x1b[K")
            self._stream.flush()
            self._drawn = False

    def active(self, idx, url):
        clean = _clean_progress_text(url)
        with self._lock:
            if self._stopped:
                return
            self._active[idx] = clean
            self._last_url = clean
            self._redraw_locked()

    def done(self, idx, url, found=False):
        clean = _clean_progress_text(url)
        with self._lock:
            if self._stopped:
                return
            self._active.pop(idx, None)
            self._done += 1
            if found:
                self._found += 1
            self._last_url = clean
            if self._tty:
                self._redraw_locked()
            else:
                self._stream.write(f"[{self._done}/{self.total}] {clean}\n")
                self._stream.flush()

    def emit(self, *args, **kwargs):
        with self._lock:
            self._clear_locked()
            kwargs.setdefault("file", self._stream)
            kwargs.setdefault("flush", True)
            print(*args, **kwargs)

    def stop(self):
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
        with self._lock:
            self._stopped = True
            try:
                self._clear_locked()
            except Exception:
                pass


_progress = None


def progress_start(total, stream=None, tty=None):
    global _progress
    progress_stop()
    _progress = _ProgressLine(total, stream=stream, tty=tty)
    return _progress


def progress_active(idx, url):
    if _progress is not None:
        _progress.active(idx, url)


def progress_done(idx, url, found=False):
    if _progress is not None:
        _progress.done(idx, url, found=found)


def progress_stop():
    global _progress
    if _progress is not None:
        current = _progress
        _progress = None
        current.stop()


def emit_progress(*args, **kwargs):
    if _progress is not None:
        _progress.emit(*args, **kwargs)
    else:
        kwargs.setdefault("flush", True)
        print(*args, **kwargs)


def check_site(url, message, field_config=None, allsites=False, delay=2, user=None, site_url=None):
    if user is None:
        user = url.rstrip("/").rsplit("/", 1)[-1].rsplit("@", 1)[-1]
    if shutdown_event.is_set():
        return {"url": url, "found": False, "status": None, "verdict": "unknown", "reason": "interrupted"}

    page, err_kind = _load(url, delay)
    if shutdown_event.is_set():
        return {"url": url, "found": False, "status": None, "verdict": "unknown", "reason": "interrupted"}

    color = Fore.GREEN if _color_enabled() else ""
    reset = Style.RESET_ALL if color else ""
    if page is None:
        yel = Fore.YELLOW if _color_enabled() else ""
        grey = Fore.LIGHTBLACK_EX if _color_enabled() else ""
        host = _host_of(url)
        if err_kind == "interrupted":
            return {"url": url, "found": False, "status": None, "verdict": "unknown", "reason": "interrupted"}
        if allsites or _show_all:
            if err_kind == "dns":
                emit_progress(f"{grey}[DNS]{reset}     {host} - host not found")
            elif err_kind == "connection":
                emit_progress(f"{yel}[REFUSED]{reset} {host} - connection refused")
            elif err_kind == "timeout":
                emit_progress(f"{yel}[TIMEOUT]{reset} {host} - page did not load; skipped")
        return {"url": url, "found": False, "status": None, "verdict": "unknown", "reason": err_kind or "load_error"}

    control_page = None
    verdict = classify_page(page, None, message, user)
    if (
        verdict == "unknown"
        and _normalize(main_text(page))
        and not is_blocked(page)
        and not is_chrome_error(page)
        and site_url
    ):
        control_page = control_page_for(site_url)
        if shutdown_event.is_set():
            return {"url": url, "found": False, "status": None, "verdict": "unknown", "reason": "interrupted"}
        verdict = classify_page(page, control_page, message, user)

    if verdict == "found":
        tag = f"{Fore.GREEN}+{reset}" if color else "+"
        result = {"url": url, "found": True, "status": 200, "verdict": "found"}
        if not field_config and _auto_fields:
            field_config = fields_for_url(url) or fields_for_url(page.get("final", ""))
        out = [f"[{tag}] {url}"]
        if field_config:
            drv = get_driver()
            try:
                current = drv.current_url or ""
            except Exception:
                current = ""
            reloaded_ok = True
            if not _same_page_url(page.get("final") or url, current):
                reloaded, _err = _load(url, delay)
                if reloaded is None:
                    reloaded_ok = False
                    out.append(f"    [FIELDS] could not reload {_host_of(url)} for scraping")
                drv = get_driver()
            if reloaded_ok:
                extracted = extract_fields(drv, field_config)
                cyan = Fore.CYAN if color else ""
                grey = Fore.LIGHTBLACK_EX if color else ""
                got_any = False
                for key, value in extracted.items():
                    if value is not None:
                        got_any = True
                        out.append(f"    {cyan}{key}:{reset} {value}")
                if not got_any:
                    out.append(
                        f"    {grey}[FIELDS] no selector matched for {_host_of(url)}{reset}"
                    )
                result["data"] = extracted
        emit_progress("\n".join(out))
        return result

    if verdict == "unknown":
        reason = "unclassified"
        if is_chrome_error(page):
            reason = "chrome_error"
        elif is_blocked(page):
            reason = "blocked"
        elif not control_page:
            reason = "no_control"
        return {"url": url, "found": False, "status": None, "verdict": "unknown", "reason": reason}

    if allsites or _show_all:
        tag = f"{Fore.RED}-{reset}" if color else "-"
        emit_progress(f"[{tag}] {url}")
    return None


def _site_host_key(site_url):
    parsed = urlparse(site_url or "")
    host = (parsed.hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


_host_locks = {}
_host_locks_guard = threading.Lock()


def _host_lock(host_key):
    with _host_locks_guard:
        lock = _host_locks.get(host_key)
        if lock is None:
            lock = threading.Lock()
            _host_locks[host_key] = lock
        return lock


def _check_one(task):
    idx, entry, user, delay, field_config = task
    canonical = canonical_site(entry.get("site", ""))
    error_message = entry.get("errorMessage", "No error message defined")
    url = canonical + user
    if shutdown_event.is_set():
        return idx, {"url": url, "found": False, "status": None, "verdict": "unknown", "reason": "interrupted"}
    with _host_lock(_site_host_key(canonical)):
        if shutdown_event.is_set():
            return idx, {"url": url, "found": False, "status": None, "verdict": "unknown", "reason": "interrupted"}
        res = check_site(
            url, error_message, field_config, False, delay, user=user, site_url=canonical
        )
    if res is None:
        if shutdown_event.is_set():
            return idx, {"url": url, "found": False, "status": None, "verdict": "unknown", "reason": "interrupted"}
        return idx, {"url": url, "found": False, "status": None, "verdict": "not_found", "reason": "not_found"}
    if res.get("verdict") == "found":
        res.setdefault("reason", "found")
    return idx, res


def _quit_driver_object(driver_obj, timeout=5):
    if driver_obj is None:
        return True
    done = threading.Event()

    def _quit():
        try:
            driver_obj.quit()
        except Exception:
            pass
        finally:
            done.set()

    threading.Thread(target=_quit, daemon=True).start()
    return done.wait(timeout)


def _terminate_driver_service(drv):
    """Cross-platform last-resort kill of a hung chromedriver process tree."""
    try:
        service = getattr(drv, "service", None)
        process = getattr(service, "process", None)
        root_pid = getattr(process, "pid", None)
        if root_pid is None:
            return
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(root_pid)],
                capture_output=True,
                timeout=3,
                check=False,
            )
            return
        os.kill(root_pid, signal.SIGTERM)
        time.sleep(0.5)
        os.kill(root_pid, signal.SIGKILL)
    except Exception:
        pass


def close_driver():
    global driver
    drv = getattr(_thread_local, "driver", driver)
    if drv is None:
        return
    _thread_local.driver = None
    driver = None
    with _drivers_lock:
        if drv in _drivers:
            _drivers.remove(drv)
    if not _quit_driver_object(drv, timeout=5):
        _terminate_driver_service(drv)


def close_all_drivers(timeout=5):
    global driver
    with _drivers_lock:
        drivers = list(_drivers)
        _drivers.clear()
    _thread_local.driver = None
    driver = None
    if not drivers:
        return True
    pairs = []
    for drv in drivers:
        done = threading.Event()

        def _quit(obj=drv, ev=done):
            try:
                obj.quit()
            except Exception:
                pass
            finally:
                ev.set()

        threading.Thread(target=_quit, daemon=True).start()
        pairs.append((drv, done))
    deadline = time.time() + max(0.1, timeout)
    ok = True
    for drv, ev in pairs:
        remaining = max(0.0, deadline - time.time())
        if not ev.wait(remaining):
            ok = False
            _terminate_driver_service(drv)
    return ok
