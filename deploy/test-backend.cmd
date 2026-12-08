@echo off
setlocal
set "PYTHON=C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe"
"%PYTHON%" -m unittest tests.test_mcp_server tests.test_migration_graph tests.test_mira_credentials tests.test_oauth_server tests.test_ga_assistant tests.test_ga_reminders_discord
if errorlevel 1 exit /b 1
"%PYTHON%" -m unittest tests.test_kujtesa_deploy tests.test_kujtesa_bridge
if errorlevel 1 exit /b 1
"%PYTHON%" -m unittest discover -s tests -p "test_discord*.py"
exit /b %errorlevel%
