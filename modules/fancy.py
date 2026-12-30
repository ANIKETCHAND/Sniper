"""ASCII banner and scan header display."""

from colorama import Fore
from modules.modules import get_info, motd


def logo(user="", current=None, total=None):
    """Print the Sniper terminal banner and target metadata."""
    version = get_info().strip()
    print(
        Fore.GREEN
        + r"""
   _____       _
  / ___/____  (_)___  ___  _____
  \__ \/ __ \/ / __ \/ _ \/ ___/
 ___/ / / / / / /_/ /  __/ /
/____/_/ /_/_/ .___/\___/_/
            /_/
"""
        + Fore.RESET
        + f"    Sniper {version}\n"
        + "    "
        + "=" * 46
    )
    if "dev" in version:
        print(f"    THIS IS A DEV BUILD: {version}")
        print("    " + "=" * 46)
    elif "fix" in version:
        print(f"    THIS IS A PATCH BUILD: {version}")
        print("    " + "=" * 46)

    motd()
    if user:
        print("    Target: " + Fore.GREEN + user + Fore.RESET)
    if current and total:
        print(
            f"    User: {Fore.CYAN}{current}{Fore.RESET}/"
            f"{Fore.CYAN}{total}{Fore.RESET}"
        )
