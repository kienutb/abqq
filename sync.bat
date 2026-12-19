@echo off
setlocal
cd /d "%~dp0" || exit /b 1
git status -sb || exit /b 1
git symbolic-ref -q HEAD >nul || exit /b 1
git rev-parse --verify "@{upstream}" >nul || exit /b 1
for /f "delims=" %%L in ('git status --porcelain') do (
  echo Local changes found. Review and commit before syncing.
  exit /b 1
)
git fetch origin || exit /b 1
git merge --ff-only "@{upstream}" || exit /b 1
git status -sb
