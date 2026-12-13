@echo off
rem Runs one Python step of a batch for the SSIS master package (DEC-35):
rem   run_step.cmd <BatchID> <StepName>
rem Called by an Execute Process Task; the exit code tells SSIS whether the step succeeded.
cd /d "%~dp0.."
set PYTHONPATH=python
".venv\Scripts\python.exe" -m orchestration.step --batch-id %1 --step %2
exit /b %ERRORLEVEL%
