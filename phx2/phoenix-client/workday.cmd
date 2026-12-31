@echo off
setlocal
echo Phoenix offline workday - one duration or shift per line.
echo Example: 08:30-12:00 then 13:00-17:15 on the next line.
echo Press Enter on an empty line to finish.
py -3.12 -B -S "%~dp0main_client.py" mini work
set "result=%errorlevel%"
pause
exit /b %result%
