#!/bin/sh
# Repository-local entry point for the client setup script that ships with the
# website (published as /setup-git.sh). One implementation keeps the guide, this
# repository and the downloaded script from drifting apart.
#
# It modifies the current user's global Git configuration for one site only.
# See website/public/setup-git.sh for options such as --desktop and --headless.
set -eu
exec sh "$(dirname "$0")/../website/public/setup-git.sh" "$@"
