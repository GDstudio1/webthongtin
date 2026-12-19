@echo off
setlocal EnableExtensions
chcp 65001 >nul

rem Always run from the project root, no matter where the task starts.
cd /d "%~dp0.."

set "ROOT=%CD%"
if not exist "logs" mkdir "logs"
set "LOG=%ROOT%\logs\automation.log"

echo. >> "%LOG%"
echo ==== %DATE% %TIME% ==== >> "%LOG%"
echo Project: %ROOT% >> "%LOG%"

python --version >> "%LOG%" 2>&1
if errorlevel 1 (
  echo [FAIL] Python not found in PATH.
  exit /b 1
)

python -c "import requests, bs4" >nul 2>&1
if errorlevel 1 (
  echo [WARN] Missing Python packages. Run: pip install -r requirements.txt >> "%LOG%"
)

rem Optional: let Claude Code update content first (set USE_CLAUDE=1).
if /I "%USE_CLAUDE%"=="1" (
  where claude >nul 2>&1
  if not errorlevel 1 (
    echo [0/6] Claude Code update >> "%LOG%"
    claude -p "Update news content following the workflow in CLAUDE.md." ^
      --allowedTools "mcp__brave-search__brave_web_search,mcp__brave-search__brave_local_search,Read,Write,Edit,Bash" ^
      --max-turns 25 >> "%LOG%" 2>&1
  ) else (
    echo [WARN] USE_CLAUDE=1 but claude CLI was not found. >> "%LOG%"
  )
)

echo [1/6] Validate data >> "%LOG%"
python scripts\validate_data.py >> "%LOG%" 2>&1
if errorlevel 1 (
  echo [FAIL] Data validation failed. See %LOG%
  exit /b 1
)

echo [1a/6] Update prices from webgia.com (gold, oil, BTC, USD/VND, fuel) >> "%LOG%"
python scripts\fetch_webgia.py >> "%LOG%" 2>&1

echo [1b/6] Fetch news from trusted RSS sources (data\rss_sources.json) >> "%LOG%"
python scripts\fetch_rss.py >> "%LOG%" 2>&1

echo [2/6] Update trending (skips safely when trending_raw.json is missing) >> "%LOG%"
python scripts\analyze_trending.py >> "%LOG%" 2>&1

echo [3/6] Generate articles >> "%LOG%"
python scripts\generate_articles.py >> "%LOG%" 2>&1

echo [4/6] Validate data again >> "%LOG%"
python scripts\validate_data.py >> "%LOG%" 2>&1
if errorlevel 1 (
  echo [FAIL] Data invalid after generation. Backup kept in data\backups. See %LOG%
  exit /b 1
)

echo [5/6] Build static article pages, feed, robots >> "%LOG%"
python scripts\build_article_pages.py >> "%LOG%" 2>&1
if errorlevel 1 (
  echo [FAIL] Build pages failed. See %LOG%
  exit /b 1
)

echo [6/6] Post featured article to Facebook (optional) >> "%LOG%"
python scripts\post_facebook.py >> "%LOG%" 2>&1

echo [DONE] Automation finished at %DATE% %TIME% >> "%LOG%"
echo Done. Log: %LOG%
exit /b 0
