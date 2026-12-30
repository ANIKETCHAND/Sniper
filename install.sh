#!/bin/sh
set -eu

PROJECT_NAME="sniper"
SOURCE_DIR="$(cd "$(dirname "$0")" && pwd)"

if [ ! -f "$SOURCE_DIR/sniper.py" ]; then
    echo "Error: sniper.py not found in $SOURCE_DIR" >&2
    exit 1
fi

if [ ! -f "$SOURCE_DIR/requirements.txt" ]; then
    echo "Error: requirements.txt not found in $SOURCE_DIR" >&2
    exit 1
fi

# Detect platform and set paths
OS_NAME="$(uname -s)"
PYTHON_BIN="python3"
REQUIRE_ROOT=1

if [ -n "${TERMUX_VERSION:-}" ] || [ -d "/data/data/com.termux/files/usr" ]; then
    PLATFORM="Termux"
    PREFIX_DIR="${PREFIX:-/data/data/com.termux/files/usr}"
    INSTALL_DIR="$PREFIX_DIR/opt/$PROJECT_NAME"
    BIN_DIR="$PREFIX_DIR/bin"
    PYTHON_BIN="python"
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
    echo "Error: Please run as root (e.g., sudo ./install.sh) on $PLATFORM." >&2
    exit 1
fi

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    echo "Error: $PYTHON_BIN is not installed or not in PATH." >&2
    exit 1
fi

VENV_DIR="$INSTALL_DIR/.venv"
LAUNCHER="$BIN_DIR/$PROJECT_NAME"

echo "Installing $PROJECT_NAME on $PLATFORM..."
echo "  Install directory: $INSTALL_DIR"
echo "  Launcher path:     $LAUNCHER"
echo "  Python binary:     $PYTHON_BIN"

mkdir -p "$INSTALL_DIR" "$BIN_DIR"

# Copy project files cleanly into $INSTALL_DIR (skipping .venv, .git, __pycache__)
rm -rf "$INSTALL_DIR/modules" "$INSTALL_DIR/config" "$INSTALL_DIR/sites"
cp -f "$SOURCE_DIR/sniper.py" "$INSTALL_DIR/sniper.py"
cp -f "$SOURCE_DIR/requirements.txt" "$INSTALL_DIR/requirements.txt"
[ -f "$SOURCE_DIR/LICENSE" ] && cp -f "$SOURCE_DIR/LICENSE" "$INSTALL_DIR/LICENSE"
[ -f "$SOURCE_DIR/README.md" ] && cp -f "$SOURCE_DIR/README.md" "$INSTALL_DIR/README.md"
cp -R "$SOURCE_DIR/modules" "$INSTALL_DIR/modules"
cp -R "$SOURCE_DIR/config" "$INSTALL_DIR/config"
cp -R "$SOURCE_DIR/sites" "$INSTALL_DIR/sites"

# Remove any copied Python bytecode caches
find "$INSTALL_DIR" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true

# Create virtual environment and install dependencies
echo "Creating virtual environment at $VENV_DIR..."
"$PYTHON_BIN" -m venv "$VENV_DIR"

echo "Installing Python dependencies..."
"$VENV_DIR/bin/pip" install --upgrade pip >/dev/null 2>&1 || true
"$VENV_DIR/bin/pip" install -r "$INSTALL_DIR/requirements.txt"

# Write launcher script
cat > "$LAUNCHER" <<EOF
#!/bin/sh
SCRIPT_DIR="$INSTALL_DIR"
VENV_DIR="$VENV_DIR"
exec "\$VENV_DIR/bin/python" "\$SCRIPT_DIR/sniper.py" "\$@"
EOF
chmod +x "$LAUNCHER"

echo ""
echo "Installation complete!"
echo "Run '$PROJECT_NAME -u <username>' or '$PROJECT_NAME --help' to get started."
