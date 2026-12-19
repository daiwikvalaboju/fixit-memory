#!/bin/zsh
# Mac: double-click this file to start FixIt Memory. Close the window to stop it.
cd "$(dirname "$0")" || exit 1
source .venv/bin/activate
echo ""
echo "  Starting FixIt Memory... your browser will open in a few seconds."
echo "  Keep this window open while you use FixIt. Close it to stop."
echo ""
(sleep 5; open "http://localhost:8501") &
streamlit run app.py --server.headless true
