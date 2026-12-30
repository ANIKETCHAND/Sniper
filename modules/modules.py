"""Core HTTP scanner, proxy/Tor handling, output writers, and orchestration."""

import csv
import json
import os
import platform
import random
import re
import signal
import socket
import threading
import time
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from urllib.parse import unquote, urlparse

import requests
from colorama import Fore, Style

from modules.scraped import scraped_fields
from modules.webscraper import (
    _check_one,
    _color_enabled,
    _driver_error_text,
    _host_of,
    _site_host_key,
    canonical_site,
    check_site,
    close_all_drivers,
    close_driver,
    dedupe_sites,
    emit_progress,
    progress_active,
    progress_done,
    progress_start,
    progress_stop,
    shutdown_event,
)

TOR_PROXY = "socks5h://127.0.0.1:9050"
TOR_PROXY_CHROME = "socks5://127.0.0.1:9050"

_PROXIES = None
_UNSAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9._-]")
_CONTROL_USER = "zq" + "".join(
    random.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(10)
)
_CONTROL_CACHE = {}
_CONTROL_LOCK = threading.Lock()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def proxy_endpoint(proxy=None, tor=False, for_chrome=False):
    """Resolve the active proxy URL (socks5h for requests, socks5 for Chrome)."""
    if tor:
        return TOR_PROXY_CHROME if for_chrome else TOR_PROXY
    return proxy or None


def set_proxies(proxy=None, tor=False):
    """Configure module-wide proxies dict for requests calls."""
    global _PROXIES
    endpoint = proxy_endpoint(proxy, tor)
    _PROXIES = {"http": endpoint, "https": endpoint} if endpoint else None
    return _PROXIES


def tor_is_running(host="127.0.0.1", port=9050, timeout=3):
    """Return True if a Tor SOCKS listener is reachable."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _safe_filename(user):
    """Sanitize a username before using it as an output file stem."""
    if not isinstance(user, str):
        user = str(user)
    safe = _UNSAFE_FILENAME_CHARS.sub("_", user)
    safe = safe.replace("..", "_")
    safe = safe.strip(".")
    if not safe:
        safe = "output"
    return safe[:128]


def _handle_sigint(sig, frame):
    if shutdown_event.is_set():
        try:
            os.write(2, b"\n[!] Force exit\n")
        except OSError:
            pass
        os._exit(130)
    shutdown_event.set()


signal.signal(signal.SIGINT, _handle_sigint)


def load_sites(debug=False, start_site=None):
    """Load sites/sites.json, optionally resuming from start_site."""
    if debug:
        print("Opening site list file")

    sites_file = os.path.join(BASE_DIR, "sites", "sites.json")
    with open(sites_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    if start_site is None:
        urls = list(data)
    else:
        start_index = None
        for i, entry in enumerate(data):
            if start_site.lower() in entry["site"].lower():
                start_index = i
                break
        if start_index is None:
            print(
                f"[!] Could not find restore site {start_site}. "
                "Starting from the beginning."
            )
            urls = list(data)
        else:
            urls = data[start_index:]

    if debug:
        print(f"Loaded {len(urls)} URLs")
    return urls


def load_sites_for_scan(user_count, skip_restore, debug=False, restore_loader=None):
    """Load sites, honoring .sniper resume prompt for single-user runs."""
    if user_count == 1 and not skip_restore:
        if restore_loader is None:
            from modules.files import load_restore

            restore_loader = load_restore
        return load_sites(debug, restore_loader())
    return load_sites(debug)


def load_fields():
    """Load XPath/CSS scraping configs from sites/fields.json."""
    fields_file = os.path.join(BASE_DIR, "sites", "fields.json")
    with open(fields_file, "r", encoding="utf-8") as f:
        return json.load(f)


def get_info():
    """Read local version string from config/version."""
    version_file = os.path.join(BASE_DIR, "config", "version")
    with open(version_file, "r", encoding="utf-8") as f:
        return f.readline()


def sitestring(url, user, code, found=None, colored=True):
    """Format a single CLI result line."""
    if not url:
        return "No URL"
    if not user:
        return "No Username"
    if code == "":
        return "No Code or Bugged code"

    if found is None:
        found = 200 <= code <= 305

    if found:
        symbol = Fore.GREEN + "+" + Fore.RESET if colored else "+"
        return f"[{symbol}] {url}{user}"
    if code < 500:
        symbol = Fore.RED + "-" + Fore.RESET if colored else "-"
        return f"[{symbol}] {url}{user}"
    if 500 <= code <= 600:
        symbol = Fore.YELLOW + "E" + Fore.RESET if colored else "E"
        return f"[{symbol}] {url}{user}"
    return f"[?] {url}{user}"


def get_system_data(threads, skip_headers):
    """Print basic runtime environment info."""
    arc = platform.machine()
    system = platform.system()
    python_version = platform.python_version()
    node = platform.node()

    system_lower = system.lower()
    if "linux" in system_lower:
        os_color = Fore.YELLOW
    elif "nt" in system_lower or "windows" in system_lower:
        os_color = Fore.BLUE
    else:
        os_color = Fore.RESET

    print(f"    CPU: {arc}")
    print(f"    OS: {os_color}{system}{Fore.RESET}")
    print(f"    System: {Fore.RED}{node}{Fore.RESET}")
    print(f"    Python Version: {Fore.BLUE}{python_version}{Fore.RESET}")
    print(f"    Threads: {Fore.GREEN}{threads}{Fore.RESET}")
    headers_loaded = 0 if skip_headers else count_header_lines()
    print(f"    Headers Loaded: {headers_loaded}")
    print("    " + "=" * 45)


def get_header_file(debug=False):
    """Check whether sites/headers.txt exists and warn cleanly if missing."""
    save_path = os.path.join(BASE_DIR, "sites", "headers.txt")

    if os.path.isfile(save_path):
        if debug:
            print("[+] headers.txt already exists")
        return

    print(
        f"[!] headers.txt not found at {save_path}. "
        "Continuing without random User-Agent headers."
    )


def count_header_lines(path=None):
    if path is None:
        path = os.path.join(BASE_DIR, "sites", "headers.txt")
    if not os.path.isfile(path):
        return 0
    with open(path, "r", encoding="utf-8") as f:
        return sum(1 for line in f if line.strip())


def load_user_agents(path=None):
    if path is None:
        path = os.path.join(BASE_DIR, "sites", "headers.txt")
    if not os.path.isfile(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def usable_error_message(error_message):
    """Filter placeholder error messages like 'none'."""
    msg = (error_message or "").strip()
    if msg.lower() in ("", "none", "no error message defined"):
        return ""
    return msg


def control_response(site, headers):
    """Fetch and cache the response for an impossible control username."""
    with _CONTROL_LOCK:
        if site in _CONTROL_CACHE:
            return _CONTROL_CACHE[site]
    try:
        control = requests.get(
            site + _CONTROL_USER, headers=headers, timeout=10, proxies=_PROXIES
        )
    except requests.RequestException:
        control = None
    with _CONTROL_LOCK:
        _CONTROL_CACHE[site] = control
    return control


def _mask_echoed_username(text, username, width):
    if not text or not username:
        return text or ""
    pattern = re.compile(
        r"(?<![A-Za-z0-9._-])" + re.escape(username) + r"(?![A-Za-z0-9._-])",
        re.IGNORECASE,
    )
    return pattern.sub("*" * width, text)


def same_response(r, control, user):
    """Return True if candidate response matches the cached impossible-user response."""
    if control is None or control.status_code != r.status_code:
        return False
    width = max(len(user or ""), len(_CONTROL_USER))
    a = len(_mask_echoed_username(r.text, user, width))
    b = len(_mask_echoed_username(control.text, _CONTROL_USER, width))
    if not a or not b:
        return a == b
    return abs(a - b) / max(a, b) < 0.02


def is_found(code, body, error_message="", final_url="", user=""):
    """Classify an HTTP response by status code, redirect location, and error phrase."""
    if not 200 <= code < 400:
        return False

    if final_url and user:
        parsed = urlparse(final_url)
        location = unquote(parsed.netloc + parsed.path).lower()
        if user.lower() not in location:
            return False

    msg = usable_error_message(error_message)
    if not msg:
        return True
    return msg.lower() not in body.lower()


def scan_site(entry, user, debug, skip_headers, user_agents, allsites=False, args=None):
    """Probe one site over HTTP with control-username diffing."""
    if shutdown_event.is_set():
        return None

    site = entry["site"]
    error_message = entry.get("errorMessage") or ""
    url = site + user
    result = {"url": url, "found": False, "status": None}

    try:
        headers = None
        if not skip_headers and user_agents:
            headers = {"User-Agent": random.choice(user_agents)}

        r = requests.get(url, headers=headers, timeout=10, proxies=_PROXIES)
        if shutdown_event.is_set():
            return None

        code = r.status_code
        found = is_found(code, r.text, error_message, r.url, user)
        if found and user.lower() != _CONTROL_USER:
            found = not same_response(r, control_response(site, headers), user)

        result["status"] = code
        result["found"] = found
        result["verdict"] = "found" if found else "not_found"

        if debug:
            print(f"[DEBUG] Hit: {url} Code: {code} Found: {found}")
        if found or allsites:
            print(sitestring(site, user, code, found))
            return result
        return None
    except requests.RequestException as exc:
        if debug:
            print(f"[!] Skipping {url}: {exc}")
        if allsites:
            result["verdict"] = "unknown"
            return result
        return None


def result_path_for(user, output_format):
    """Return the safe output filename for a given username and format."""
    return f"{_safe_filename(user)}.{output_format}"


def write_txt(user, results):
    path = result_path_for(user, "txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"Sniper {get_info()}\n\n")
        f.write("found url\n")
        for r in results:
            f.write(f"{str(r['found']).lower():<6} {r['url']}\n")
            for name, value in scraped_fields(r).items():
                f.write(f"         {name}: {value}\n")
    return path


def write_csv(user, results):
    path = result_path_for(user, "csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["found", "url", "status", "data"])
        for r in results:
            data = "; ".join(f"{k}: {v}" for k, v in scraped_fields(r).items())
            writer.writerow([r["found"], r["url"], r["status"], data])
    return path


def write_json(user, results):
    path = result_path_for(user, "json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    return path


def write_to_file(user, results, output_format):
    if output_format == "txt":
        return write_txt(user, results)
    if output_format == "csv":
        return write_csv(user, results)
    if output_format == "json":
        return write_json(user, results)
    return None


def format_webscraper_report(results, total=None, color=False, results_path=None):
    """Format the summary report printed at the end of a -W scan."""
    found = [r for r in results if r.get("verdict") == "found"]
    unknown = [r for r in results if r.get("verdict") == "unknown"]
    not_found = [r for r in results if r.get("verdict") == "not_found"]

    green = Fore.GREEN if color else ""
    bold = Style.BRIGHT if color else ""
    yellow = Fore.YELLOW if color else ""
    reset = Style.RESET_ALL if color else ""
    lines = []
    if found:
        lines.append(f"{bold}{green}Found ({len(found)}):{reset}")
        for item in found:
            lines.append(f"  {green}{item.get('url', '')}{reset}")
    else:
        lines.append("Found: none")

    if unknown:
        reasons = {}
        for item in unknown:
            reason = item.get("reason") or "unknown"
            reasons[reason] = reasons.get(reason, 0) + 1
        breakdown = ", ".join(
            f"{reason} {count}"
            for reason, count in sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))
        )
        lines.append(f"{yellow}Unknown: {len(unknown)} ({breakdown}){reset}")
    else:
        lines.append("Unknown: 0")

    lines.append(f"Not found: {len(not_found)}")
    if total is not None and len(results) != total:
        lines.append(f"Checked: {len(results)}/{total} sites")
    if results_path:
        lines.append(f"Results: {results_path}")
    return "\n".join(lines)


def _normalize_result(res, url):
    if res is None:
        return {
            "url": url,
            "found": False,
            "status": None,
            "verdict": "not_found",
            "reason": "not_found",
        }
    if res.get("verdict") == "found":
        res.setdefault("reason", "found")
    return res


def _ordered_host_tasks(entries, user, field_configs, delay):
    """Order tasks round-robin by host so parallel workers spread load."""
    pending = []
    for idx, entry in enumerate(entries, start=1):
        site_url = entry.get("site", "")
        canonical = canonical_site(site_url)
        host = canonical.replace("https://", "").replace("http://", "").split("/")[0]
        domain = host.removeprefix("www.")
        site_fields = None
        if field_configs:
            site_fields = field_configs.get(domain) or field_configs.get(host)
        effective_delay = delay if delay else 2
        pending.append(
            (_site_host_key(canonical), idx, (idx, entry, user, effective_delay, site_fields))
        )

    lanes = defaultdict(list)
    for host_key, idx, task in pending:
        lanes[host_key].append((idx, task))

    ordered = []
    while lanes:
        for host_key in list(lanes.keys()):
            _idx, task = lanes[host_key].pop(0)
            ordered.append(task)
            if not lanes[host_key]:
                del lanes[host_key]
    return ordered


def scan_webscraper(
    user,
    field_configs=None,
    debug=False,
    skip_headers=False,
    user_agents=None,
    delay=None,
    allsites=False,
    workers=1,
    results_path=None,
):
    """Render sites through headless Chrome and return classified verdicts."""
    if debug:
        print("[*] Loading sites with error messages...")
    sites_file = os.path.join(BASE_DIR, "sites", "sites.json")
    with open(sites_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    entries = dedupe_sites(data)
    results_by_idx = {}
    workers_n = max(1, int(workers or 1))
    effective_delay = delay if delay else 2
    color = _color_enabled()

    print(f"Scanning {len(entries)} sites for {user} (workers: {workers_n})")
    try:
        progress_start(len(entries))
        if workers_n == 1:
            for idx, entry in enumerate(entries, start=1):
                if shutdown_event.is_set():
                    break
                canonical = canonical_site(entry.get("site", ""))
                error_message = entry.get("errorMessage", "No error message defined")
                host = canonical.replace("https://", "").replace("http://", "").split("/")[0]
                domain = host.removeprefix("www.")
                url = canonical + user
                site_fields = None
                if field_configs:
                    site_fields = field_configs.get(domain) or field_configs.get(host)
                progress_active(idx, url)
                res = check_site(
                    url,
                    error_message,
                    site_fields,
                    allsites,
                    effective_delay,
                    user=user,
                    site_url=canonical,
                )
                if shutdown_event.is_set():
                    break
                normalized = _normalize_result(res, url)
                results_by_idx[idx] = normalized
                progress_done(idx, url, found=(normalized.get("verdict") == "found"))
                if debug:
                    emit_progress(f"Expected error message: {error_message}")
        else:
            tasks = _ordered_host_tasks(entries, user, field_configs, effective_delay)
            task_url = {t[0]: canonical_site(t[1].get("site", "")) + user for t in tasks}
            task_error = {t[0]: t[1].get("errorMessage", "No error message defined") for t in tasks}
            executor = ThreadPoolExecutor(
                max_workers=workers_n, thread_name_prefix="webscraper-worker"
            )
            futures = {}
            try:
                for task in tasks:
                    if shutdown_event.is_set():
                        break
                    futures[executor.submit(_check_one, task)] = task[0]
                pending = dict(futures)
                while pending and not shutdown_event.is_set():
                    done, _ = wait(list(pending), timeout=0.2, return_when=FIRST_COMPLETED)
                    for future in done:
                        idx = pending.pop(future)
                        if future.cancelled():
                            continue
                        try:
                            _idx, res = future.result()
                        except Exception as exc:
                            emit_progress(
                                f"[DRIVER] {_host_of(task_url[idx])} - worker failed: {_driver_error_text(exc)}"
                            )
                            res = {
                                "url": task_url[idx],
                                "found": False,
                                "status": None,
                                "verdict": "unknown",
                                "reason": "driver",
                            }
                        if shutdown_event.is_set():
                            break
                        results_by_idx[idx] = _normalize_result(res, task_url[idx])
                        verdict = results_by_idx[idx].get("verdict")
                        progress_done(idx, task_url[idx], found=(verdict == "found"))
                        if debug:
                            emit_progress(f"Expected error message: {task_error[idx]}")
            finally:
                if shutdown_event.is_set():
                    for future in futures:
                        future.cancel()
                    close_all_drivers(timeout=2)
                    executor.shutdown(wait=False, cancel_futures=True)
                else:
                    executor.shutdown(wait=True, cancel_futures=True)
                    close_all_drivers()
    finally:
        if workers_n == 1:
            close_driver()
        progress_stop()

    interrupted = shutdown_event.is_set()
    results = [results_by_idx[i] for i in sorted(results_by_idx)]
    print()
    print("=" * 54)
    title_color = (Fore.YELLOW if interrupted else Fore.GREEN) if color else ""
    reset_color = Style.RESET_ALL if color else ""
    status = "Scan interrupted" if interrupted else "Scan complete"
    print(
        f"{title_color}  {status}: {user} - {len(results)}/{len(entries)} sites, workers: {workers_n}{reset_color}"
    )
    print("=" * 54)
    print(
        format_webscraper_report(
            results, total=len(entries), color=color, results_path=results_path
        )
    )
    print("=" * 54)
    if interrupted:
        print("[!] Stopped by Ctrl+C - partial results saved.")
    return results


def check_update():
    """Report local Sniper version without contacting upstream servers."""
    local_version = get_info().strip()
    print(f"[+] Sniper version: {local_version} (local build)")
    return False, local_version


def load_user_file(path):
    with open(path, "r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def motd():
    """Display local message of the day from config/motd."""
    motd_path = os.path.join(BASE_DIR, "config", "motd")
    try:
        with open(motd_path, "r", encoding="utf-8") as f:
            print(f.read().rstrip())
    except OSError:
        print("    Ready to scan.")
    print("    " + "=" * 46 + Fore.RESET)
