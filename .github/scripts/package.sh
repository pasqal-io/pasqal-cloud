#!/usr/bin/env bash

# Exit if something fails
set -e

# Find and change to the repository directory
repo_dir=$(git rev-parse --show-toplevel)
cd "${repo_dir}"

# Removing existing files in /dist
rm -rf dist

# Build the package
python -m build pasqal-cloud --sdist --wheel --outdir dist/
rm -r pasqal-cloud/build

echo "Built distributions:"
ls dist
