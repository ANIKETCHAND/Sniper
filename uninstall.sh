#!/bin/sh
set -eu

PROJECT_NAME="sniper"

# Detect platform and set paths
OS_NAME="$(uname -s)"
REQUIRE_ROOT=1

if [ -n "${TERMUX_VERSION:-}" ] || [ -d "/data/data/com.termux/files/usr" ]; then
    PLATFORM="Termux"
    PREFIX_DIR="${PREFIX:-/data/data/com.termux/files/usr}"
    INSTALL_DIR="$PREFIX_DIR/opt/$PROJECT_NAME"
    BIN_DIR="$PREFIX_DIR/bin"
    REQUIRE_ROOT=0
elif [ "$OS_NAME" = "Darwin" ]; then
    PLATFORM="macOS"
    INSTALL_DIR="/usr/local/opt/$PROJECT_NAME"
    BIN_DIR="/usr/local/bin"
    REQUIRE_ROOT=1
elif [ -f /etc/alpine-release ]; then
    PLATFORM="Alpine Linux"
    INSTALL_DIR="/opt/$PROJECT_NAME"
    BIN_DIR="/usr/local/bin"
    REQUIRE_ROOT=0
elif [ "$OS_NAME" = "Linux" ]; then
    PLATFORM="Linux"
    INSTALL_DIR="/opt/$PROJECT_NAME"
    BIN_DIR="/usr/local/bin"
    REQUIRE_ROOT=1
else
    echo "Error: Unsupported operating system: $OS_NAME" >&2
    exit 1
fi

if [ "$REQUIRE_ROOT" -eq 1 ] && [ "$(id -u)" -ne 0 ]; then
    echo "Error: Please run as root (e.g., sudo ./uninstall.sh) on $PLATFORM." >&2
    exit 1
fi

LAUNCHER="$BIN_DIR/$PROJECT_NAME"

echo "Uninstalling $PROJECT_NAME from $PLATFORM..."

if [ -e "$LAUNCHER" ] || [ -L "$LAUNCHER" ]; then
    rm -f "$LAUNCHER"
    echo "  Removed launcher: $LAUNCHER"
else
    echo "  Launcher not found (skipping): $LAUNCHER"
fi

if [ -d "$INSTALL_DIR" ]; then
    rm -rf "$INSTALL_DIR"
    echo "  Removed install directory: $INSTALL_DIR"
else
    echo "  Install directory not found (skipping): $INSTALL_DIR"
fi

echo ""
echo "Uninstall complete."
