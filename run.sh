#!/bin/bash

# Exit on error
set -e

# Base directory
DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$DIR"

echo "============================================="
echo " SPX Iron Condor Backtest Web Application Setup"
echo "============================================="

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo "Creating virtual environment 'venv'..."
    python3 -m venv venv
fi

# Activate virtual environment
echo "Activating virtual environment..."
source venv/bin/activate

# Upgrade pip
echo "Upgrading pip..."
pip install --upgrade pip

# Install dependencies
echo "Installing dependencies from requirements.txt..."
pip install -r requirements.txt

echo "============================================="
echo " Starting FastAPI Server..."
echo " The application will be available at: http://localhost:8000"
echo "============================================="

# Run FastAPI server
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
