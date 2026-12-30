#!/usr/bin/env python3
"""Sniper CLI entrypoint."""

import argparse
import os
import sys
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from colorama import init as colorama_init

from modules.fancy import logo
from modules.files import make_restore, send_webhook
from modules.modules import (
    check_update,
    get_header_file,
    get_system_data,
    load_fields,
    load_sites_for_scan,
    load_user_agents,
    load_user_file,
    proxy_endpoint,
    result_path_for,
    scan_site,
    scan_webscraper,
    set_proxies,
    tor_is_running,
    write_to_file,
)
from modules.scraped import scraped_fields
from modules.webscraper import (
    close_all_drivers,
    close_driver,
    set_auto_fields,
    set_driver_proxy,
    set_show_all,
    shutdown_event,
)
from modules.webui import run_webui


def _display_path(path):
    abs_path = os.path.abspath(path)
    home = os.path.expanduser("~")
    if abs_path == home or abs_path.startswith(home + os.sep):
        return "~" + abs_path[len(home) :]
    return abs_path


def build_parser():
    parser = argparse.ArgumentParser(
        description="Username OSINT scanner",
        prog="sniper",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog="""
Examples:
  Basic scan (default txt output):
    sniper -u johndoe

  JSON output with 10 threads:
    sniper -u johndoe -o json -t 10

  Scan usernames from a file:
    sniper -U users.txt -o csv

  Use proxy and show all results:
    sniper -u johndoe -p http://127.0.0.1:8080 -a

  Skip random User-Agent headers:
    sniper -u johndoe -sk

  Use headless Selenium webscraper with field harvesting:
    sniper -u johndoe -W -H

  Open local results WebUI after scan:
    sniper -u johndoe -WU
""",
    )
    group = parser.add_mutually_exclusive_group(required=False)
    group.add_argument("-u", "--user", help="Username to scan")
    group.add_argument("-U", "--userfile", help="File path to username list")
    parser.add_argument(
        "-WU",
        "--webui",
        action="store_true",
        help="Opens the local results WebUI after the scan finishes (or standalone if no -u/-U).",
    )
    parser.add_argument(
        "-t", "--threads", type=int, default=2, help="Number of worker threads (default: 2)"
    )
    parser.add_argument(
        "-d", "--debug", action="store_true", help="Enable debugging output"
    )
    parser.add_argument(
        "-sk", "--skipheaders", action="store_true", help="Skip random User-Agent headers"
    )
    parser.add_argument(
        "-wh", "--webhook", type=str, help="Webhook URL for notifications"
    )
    parser.add_argument(
        "-sr", "--skiprestore", action="store_true", help="Skip the .sniper restore file"
    )
    parser.add_argument("-p", "--proxy", type=str, help="HTTP/SOCKS proxy URL")
    parser.add_argument(
        "-tr", "--tor", action="store_true", help="Route all traffic through Tor (127.0.0.1:9050)"
    )
    parser.add_argument(
        "-W", "--webscraper", action="store_true", help="Use headless Chrome webscraper mode"
    )
    parser.add_argument(
        "-sC", "--script", action="store_true", help="Disable banner/UI and output results only"
    )
    parser.add_argument(
        "-o",
        "--output",
        choices=["txt", "csv", "json"],
        default="txt",
        help="Output format (default: txt)",
    )
    parser.add_argument(
        "-D", "--delay", type=int, help="Seconds webscraper waits for page stabilization"
    )
    parser.add_argument(
        "-a", "--all", action="store_true", help="Show all results (found and not found)"
    )
    parser.add_argument(
        "-H", "--harvest", action="store_true", help="Scrape profile fields from sites/fields.json"
    )
    parser.add_argument(
        "--no-update-check",
        action="store_true",
        help="Skip version display on startup",
    )
    return parser


def main(argv=None):
    colorama_init(autoreset=False)
    parser = build_parser()
    args = parser.parse_args(argv)

    # Allow launching the local WebUI viewer standalone with -WU
    if not args.user and not args.userfile:
        if args.webui:
            run_webui([])
            return 0
        parser.error("one of the arguments -u/--user -U/--userfile is required (or pass -WU alone)")

    if args.threads < 1:
        parser.error("-t/--threads must be 1 or greater")
    if args.delay is not None and args.delay < 0:
        parser.error("-D/--delay must be 0 or greater")
    if args.tor and args.proxy:
        parser.error("-tr/--tor cannot be used with -p/--proxy, pick one")
    if args.tor and not tor_is_running():
        parser.error(
            "-tr/--tor was given but nothing is listening on 127.0.0.1:9050. "
            "Start Tor first."
        )

    users = load_user_file(args.userfile) if args.userfile else [args.user]
    if args.userfile and not users:
        parser.error("-U/--userfile does not contain any usernames")

    field_configs = load_fields()
    set_proxies(args.proxy, args.tor)
    set_driver_proxy(proxy_endpoint(args.proxy, args.tor, for_chrome=True))
    set_show_all(args.all)
    set_auto_fields(args.harvest)

    if args.debug:
        print(f"[DEBUG] webscraper show_all={args.all} harvest={args.harvest}")

    if not args.script and not args.no_update_check:
        check_update()
    if not args.script:
        get_header_file(args.debug)

    if args.webhook:
        send_webhook(args.webhook, users[0], f"Scan started for username: {users[0]}")

    sites = load_sites_for_scan(len(users), args.skiprestore, args.debug)

    skip_headers = args.skipheaders
    user_agents = []
    if not skip_headers:
        user_agents = load_user_agents()
        if not user_agents:
            print("[!] No headers loaded. Continuing without random User-Agent headers.")
            skip_headers = True

    all_results = {}
    total_users = len(users)

    for idx, user in enumerate(users, start=1):
        if not args.script:
            print(f"\n[+] Scanning username: {user}")
            logo(user, idx, total_users)
            get_system_data(args.threads, skip_headers)

        results = []
        if not args.webscraper:
            executor = ThreadPoolExecutor(max_workers=args.threads)
            futures = []
            try:
                futures = [
                    executor.submit(
                        scan_site,
                        site,
                        user,
                        args.debug,
                        skip_headers,
                        user_agents,
                        args.all,
                        args,
                    )
                    for site in sites
                ]
                pending = set(futures)
                while pending and not shutdown_event.is_set():
                    done, pending = wait(pending, timeout=0.2, return_when=FIRST_COMPLETED)
                    for future in done:
                        if future.cancelled():
                            continue
                        res = future.result()
                        if res:
                            results.append(res)
                            if args.webhook and res.get("found"):
                                send_webhook(
                                    args.webhook,
                                    user,
                                    f"Found result for {user}: {res.get('url', '')}",
                                    msg_type="site",
                                )
            finally:
                if shutdown_event.is_set():
                    for future in futures:
                        future.cancel()
                    executor.shutdown(wait=False, cancel_futures=True)
                else:
                    executor.shutdown(wait=True)
        else:
            try:
                results = (
                    scan_webscraper(
                        user,
                        debug=args.debug,
                        field_configs=field_configs if args.harvest else None,
                        skip_headers=skip_headers,
                        user_agents=user_agents,
                        delay=args.delay,
                        allsites=args.all,
                        workers=args.threads,
                        results_path=_display_path(result_path_for(user, args.output)),
                    )
                    or []
                )
            except KeyboardInterrupt:
                print("\nStopping web scraper...")
            finally:
                close_driver()
                close_all_drivers()

        if not args.skiprestore and not shutdown_event.is_set():
            make_restore(results, user)

        all_results[user] = results
        output_path = write_to_file(user, results, args.output)
        if not args.webscraper and output_path:
            print()
            print("=" * 54)
            status = "Scan interrupted" if shutdown_event.is_set() else "Scan complete"
            print(f"  {status}: {user}")
            print("=" * 54)
            print(f"Results: {_display_path(output_path)}")
            print("=" * 54)
        if shutdown_event.is_set():
            break

    if shutdown_event.is_set():
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
        return 130

    if args.webui:
        webui_results = [
            {
                "url": result.get("url", ""),
                "found": result.get("found"),
                "status": result.get("status"),
                "verdict": result.get("verdict"),
                "username": user,
                "data": scraped_fields(result),
            }
            for user, user_results in all_results.items()
            for result in user_results
        ]
        run_webui(webui_results)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
