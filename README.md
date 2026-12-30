# Sniper

A fast, modular username OSINT scanner with a headless Chrome webscraper, profile field harvesting, and a local-only Flask WebUI.

## Features

- **Fast HTTP scanner** (`ThreadPoolExecutor` + `requests`) across **856 sites** with redirect validation, site error-message checks, and cached control-username diffing.
- **Headless Chrome webscraper** (`-W`) with SPA stability polling, multilingual 404/block/auth classification (`classify_page`), and **XPath/CSS profile field harvesting** (`-H`, 24 domains in `sites/fields.json`).
- **Proxy & Tor support** (`-p` / `-tr`), random User-Agent rotation (**10,485** UAs in `sites/headers.txt`), `.sniper` restore/resume files, and Discord-compatible webhooks (`-wh`).
- **Local-only Flask WebUI** (`-WU`) on `127.0.0.1:5000` with drag-and-drop JSON/CSV/TXT import, live search & status filters, EN/DE localization, and harvested field display.
- **Cross-platform safety**: safe filename sanitization against path traversal, lazy Selenium imports (so HTTP scanning works without Chrome installed), and Windows-safe `taskkill` cleanup for hung driver trees.

## Installation

### Linux / macOS / Alpine / Termux

```bash
chmod +x install.sh uninstall.sh
sudo ./install.sh
```

On **Alpine Linux** and **Termux**, no root privilege is required:

```bash
./install.sh
```

Default install locations:

| Platform | Install Directory | Launcher Binary |
| --- | --- | --- |
| Standard Linux | `/opt/sniper` | `/usr/local/bin/sniper` |
| Alpine Linux | `/opt/sniper` | `/usr/local/bin/sniper` |
| Termux | `$PREFIX/opt/sniper` | `$PREFIX/bin/sniper` |
| macOS | `/usr/local/opt/sniper` | `/usr/local/bin/sniper` |

To uninstall:

```bash
sudo ./uninstall.sh
```

(Or `./uninstall.sh` on Alpine Linux and Termux.)

### Windows (System Installer)

Run PowerShell as **Administrator**:

```powershell
.\windows_install.ps1
```

To uninstall:

```powershell
.\windows_uninstall.ps1
```

### Windows / Manual Virtual Environment

```powershell
cd "e:\OS PROJECT\sniper"
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

## Usage

After installing via `install.sh`, run `sniper` directly (or use `python sniper.py` when running from a local virtual environment):

```bash
# Basic HTTP scan (txt output)
python sniper.py -u johndoe

# Fast JSON scan with 10 threads and no update check
python sniper.py -u johndoe -o json -t 10 --no-update-check

# Scan a list of usernames to CSV
python sniper.py -U users.txt -o csv -t 10

# Route through a proxy and show all results
python sniper.py -u johndoe -p http://127.0.0.1:8080 -a

# Route through Tor (127.0.0.1:9050)
python sniper.py -u johndoe -tr

# Headless Chrome webscraper with field harvesting (-H)
python sniper.py -u johndoe -W -H -t 2

# Scan and open local WebUI results viewer
python sniper.py -u johndoe -WU

# Open standalone WebUI viewer to import an existing JSON/CSV/TXT export
python sniper.py -WU
```

With the Linux launcher installed:

```bash
sniper -u johndoe
sniper -WU
```

## Project Layout

```text
sniper/
├── sniper.py               # CLI entrypoint
├── install.sh              # Linux / Alpine / Termux / macOS installer
├── uninstall.sh            # Linux / Alpine / Termux / macOS uninstaller
├── windows_install.ps1     # Windows PowerShell installer
├── windows_uninstall.ps1   # Windows PowerShell uninstaller
├── requirements.txt
├── config/
│   ├── version             # v4.3.1
│   └── motd
├── modules/
│   ├── __init__.py
│   ├── modules.py          # HTTP scanner, control-user diffing, writers, orchestration
│   ├── webscraper.py       # Headless Chrome pool, SPA poller, classify_page, field scraper
│   ├── files.py            # .sniper restore file & webhook notifications
│   ├── fancy.py            # Terminal banner
│   ├── scraped.py          # Harvested field filter helper
│   ├── webui.py            # Local Flask server (127.0.0.1:5000)
│   └── WebUI/              # Dark-themed UI (index.html, style.css, data.js, app.js)
└── sites/
    ├── sites.json          # 856 site definitions
    ├── fields.json         # 24 domain XPath/CSS scraping configs
    ├── markers.json        # Block / Chrome error / 404 / auth markers
    └── headers.txt         # 10,485 User-Agent strings
```

## Legal & Ethics

Use this tool only for authorized security assessments, research, or checking your own digital footprint. Respect target websites' Terms of Service and rate limits.

## License

MIT License — see [LICENSE](LICENSE). Based on [Alfredredbird/tookie-osint](https://github.com/Alfredredbird/tookie-osint) (MIT License); original datasets and architecture credit to Alfredredbird and contributors.
