@echo off
REM One scan of the inbox. Schedule this with Windows Task Scheduler (see scheduling_and_n8n.md).
cd /d "%~dp0.."
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
if not exist output mkdir output
echo ==== %date% %time% ==== >> output\watcher_console.log
python watch_inbox.py --once >> output\watcher_console.log 2>&1
