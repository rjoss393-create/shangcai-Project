@echo off
chcp 65001 >nul
title 论文交付一键合入
cd /d "%~dp0"
echo ============================================
echo   论文交付一键合入
echo   把 交付_*.zip 放到项目根目录（或 收件箱\ 文件夹）双击本文件即可
echo   （也可以直接把 zip 拖到本文件图标上）
echo ============================================
E:\python\python.exe -X utf8 "scripts\外包\merge_papers_inbox.py" %*
echo.
pause
