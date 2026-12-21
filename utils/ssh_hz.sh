#!/bin/bash

# The script name
SCRIPT_NAME=$(basename "$0")

# Parse arguments
NONINTERACTIVE=false
ALIAS=""
COMMAND=""

while [[ $# -gt 0 ]]; do
    case $1 in
        -n|--noninteractive)
            NONINTERACTIVE=true
            shift
            ;;
        *)
            if [ -z "$ALIAS" ]; then
                ALIAS=$1
            else
                # Everything after the alias is the command
                COMMAND="${@:1}"
                break
            fi
            shift
            ;;
    esac
done

# The .ini file location
INI_FILE="ansible/inventories/hetzner.ini"

# Check if an alias is provided
if [ -z "$ALIAS" ]; then
    echo "Usage: $SCRIPT_NAME [-n|--noninteractive] <alias> [command]"
    echo "  -n, --noninteractive  Run in non-interactive mode"
    echo "  alias                 Server alias from hetzner.ini"
    echo "  command               Command to execute (only in non-interactive mode)"
    exit 1
fi

# Function to extract ansible_host value
extract_host() {
    # Try exact match first (hostname at start of line followed by whitespace)
    # Skip commented lines (starting with ; or #)
    local host=$(grep "^$1[[:space:]]" "$INI_FILE" | grep -v "^[;#]" | awk '{print $2}' | cut -d'=' -f2)
    # Fall back to substring match if exact match not found
    if [ -z "$host" ]; then
        host=$(grep "$1" "$INI_FILE" | grep -v "^[;#]" | awk '{print $2}' | cut -d'=' -f2)
    fi
    echo "$host"
}

# Extract the host for the given alias
HOST=$(extract_host "$ALIAS")

# Check if a host was found
if [ -z "$HOST" ]; then
    echo "Host for alias '$ALIAS' not found in $INI_FILE."
    exit 1
fi

# A host's line in hetzner.ini can set ansible_user for a server that has no nb account.
SSH_USER=$(awk -v host="$ALIAS" '$1 == host {
    for (i = 2; i <= NF && $i !~ /^[#;]/; i++) {
        if ($i ~ /^ansible_user=[a-z_][a-z0-9_-]*$/) {
            sub(/^ansible_user=/, "", $i)
            print $i
            exit
        }
    }
}' "$INI_FILE")
SSH_USER=${SSH_USER:-nb}

# SSH into the host
if [ "$NONINTERACTIVE" = true ]; then
    # Non-interactive mode with command
    if [ -z "$COMMAND" ]; then
        echo "Error: Command required in non-interactive mode"
        exit 1
    fi
    host_options=(-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null)
    # Root logins save the host key to ~/.ssh/known_hosts on first use and refuse a changed one.
    if [ "$SSH_USER" = root ]; then
        host_options=(-o StrictHostKeyChecking=accept-new -o IdentitiesOnly=yes)
    fi
    ssh "${host_options[@]}" -o LogLevel=ERROR -i /srv/secrets-newsblur/keys/docker.key "$SSH_USER@$HOST" "$COMMAND"
else
    # Interactive mode
    ssh -i /srv/secrets-newsblur/keys/docker.key "$SSH_USER@$HOST"
fi
