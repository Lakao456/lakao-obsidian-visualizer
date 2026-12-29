@echo off
rem Starts Obsidian Visualizer without installing anything: tray icon plus window.
start "" /min powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0Visualizer.ps1" %*
