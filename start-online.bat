@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 麻將 PvP 伺服器（外網）
python server.py --online %*
pause
