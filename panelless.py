#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Panelless - a server control panel without a panel
==================================================
Manage a Linux server over SSH/SFTP only. Nothing is installed on the server, and it keeps
working when your hosting panel (FASTPANEL, cPanel, ...) is down or unreachable.

Pages
  Dashboard      CPU / memory / disk / load, service status
  Sites & Files  pick any site, browse files, edit code (syntax colors, line numbers)
  Users          list / create / delete users, passwords, lock, shell, sudo
  Services       start / stop / restart / enable / disable, view service logs
  Databases      MySQL/MariaDB databases + users, create / drop / grant / backup
  Cron Jobs      view and edit any user's crontab
  Firewall       UFW rules + Fail2ban banned IPs
  SSL            certificate expiry check for all sites
  Logs           tail and filter log files (live follow)
  Terminal       interactive SSH shell with PTY support

Install (once):   pip install -r requirements.txt
Run:              python panelless.py

NOTE: everything here changes the operating system directly. A hosting panel keeps its own
database, so it will not know about changes made here. Use only on servers you administer.
"""

import bisect
import codecs
import datetime as dt
import json
import math
import os
import queue
import posixpath
import random
import re
import shlex
import stat as st
import string
import threading
import tempfile
import time
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

import paramiko

try:  # optional: video preview
    import imageio_ffmpeg
except ImportError:
    imageio_ffmpeg = None
try:  # optional: interactive terminal
    import pyte
except ImportError:
    pyte = None
try:  # optional: image / video preview
    from PIL import Image, ImageOps, ImageTk
except ImportError:
    Image = ImageOps = ImageTk = None

from site_provisioning import (SiteSetupError, build_site_delete_script, build_site_setup_script,
                               validate_site_identity)

try:  # sharper text on Windows
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

APP_NAME = "Panelless"
__version__ = "2.0.0"
DONATE_URL = "https://paypal.me/MahmoudOsama657"
TELEGRAM_URL = "https://t.me/panelless0"
TELEGRAM_CHANNEL_URL = "https://t.me/Panelless1"
GITHUB_URL = "https://github.com/mahmoudosama056/Panelless"
REDDIT_URL = "https://www.reddit.com/r/Panelless/"
PROFILE_PATH = os.path.join(os.path.expanduser("~"), ".panelless.json")
LEGACY_PROFILE_PATH = os.path.join(os.path.expanduser("~"), ".server_panel.json")
LANGUAGES = {
    "en": {"name": "English", "menu": "MENU", "theme": "Theme", "language": "RU",
           "connect": "Connect", "server": "Server", "port": "SSH port", "username": "Username",
           "password": "Password", "key": "SSH key file (optional)", "saved_server": "Saved server",
           "add_server": "Save server", "manage_servers": "Servers", "processes": "Processes",
           "mail": "Mail", "operations": "Manager"},
    "ru": {"name": "Русский", "menu": "МЕНЮ", "theme": "Тема", "language": "EN",
           "connect": "Подключить", "server": "Сервер", "port": "Порт SSH", "username": "Пользователь",
           "password": "Пароль", "key": "Файл SSH-ключа (необязательно)", "saved_server": "Сохраненный сервер",
           "add_server": "Сохранить сервер", "manage_servers": "Серверы", "processes": "Процессы",
           "mail": "Почта", "operations": "Диспетчер"},
}

UI_TRANSLATIONS_RU = {
    "Dashboard": "Панель",
    "＋ Add website": "＋ Добавить сайт",
    "Live overview of your server": "Обзор сервера в реальном времени",
    "Refresh": "Обновить",
    "↻  Refresh": "↻  Обновить",
    "🌗  Theme": "🌗  Тема",
    "A+": "A+",
    "A−": "A−",
    "CPU usage": "Использование CPU",
    "Memory": "Память",
    "Disk (/)": "Диск (/)",
    "Load average": "Средняя нагрузка",
    "Services": "Службы",
    "Ready": "Готов",
    "Theme": "Тема",
    "Editor font:": "Шрифт редактора:",
    "Donate": "Поддержать",
    "❤  Donate": "❤  Поддержать",
    "❤  Support this tool - Donate via PayPal": "❤  Поддержать проект через PayPal",
    "MENU": "МЕНЮ",
    "Sites & Files": "Сайты и файлы",
    "Users": "Пользователи",
    "Databases": "Базы данных",
    "Cron Jobs": "Cron-задачи",
    "Firewall": "Брандмауэр",
    "Backups": "Резервные копии",
    "Disk Analyzer": "Анализ диска",
    "SSL Certificates": "SSL-сертификаты",
    "Logs": "Журналы",
    "Terminal": "Терминал",
    "Processes": "Процессы",
    "Mail": "Почта",
    "Email accounts": "Почтовые аккаунты",
    "Email address": "Почтовый адрес",
    "Open webmail": "Открыть webmail",
    "Message queue": "Очередь сообщений",
    "Check DNS": "Проверить DNS",
    "Generate records": "Создать записи",
    "CPU and memory usage": "Использование CPU и памяти",
    "Terminate selected": "Завершить выбранное",
    "Add rule": "Добавить правило",
    "Delete rule": "Удалить правило",
    "Enable firewall": "Включить брандмауэр",
    "Disable firewall": "Выключить брандмауэр",
    "Fail2ban - banned IP addresses": "Fail2ban - заблокированные IP",
    "Unban selected IP": "Разблокировать выбранный IP",
    "Security scan - failed logins (last 24 hours)": "Проверка безопасности - ошибки входа (24 часа)",
    "Block selected IP": "Заблокировать выбранный IP",
    "Listening ports": "Прослушиваемые порты",
    "Scheduled website and database backups with automatic retention": "Автоматическое резервное копирование сайтов и баз данных",
    "Configure schedule": "Настроить расписание",
    "Run backup now": "Запустить резервное копирование",
    "Backup files": "Файлы резервных копий",
    "Largest directories": "Крупнейшие каталоги",
    "Largest files": "Крупнейшие файлы",
    "Postfix / Exim queue and DNS authentication records": "Очередь Postfix / Exim и DNS-записи аутентификации",
    "Resend selected": "Повторно отправить",
    "Delete selected": "Удалить выбранное",
    "⬇ Download selected": "⬇ Скачать выбранное",
    "🗑 Delete selected": "🗑 Удалить выбранное",
    "Message queue": "Очередь сообщений",
    "Check DNS": "Проверить DNS",
    "Domain:": "Домен:",
    "DKIM selector:": "Селектор DKIM:",
    "View and edit the scheduled tasks of any user": "Просмотр и изменение Cron-задач любого пользователя",
    "User:": "Пользователь:",
    "Reload": "Перезагрузить",
    "Save crontab": "Сохранить crontab",
    "Interactive SSH terminal with PTY support (nano, top, sudo, and interactive commands)": "Интерактивный SSH-терминал с поддержкой PTY (nano, top и интерактивные команды)",
    "↻ Reconnect": "↻ Переподключить",
    "Clear screen": "Очистить экран",
    "Clear": "Очистить",
    "Cancel": "Отмена",
    "↻ Refresh": "↻ Обновить",
    "▶ Run": "▶ Запустить",
    "↻ Reload": "↻ Перезагрузить",
    "💾 Save crontab": "💾 Сохранить crontab",
    "＋ Add rule": "＋ Добавить правило",
    "🗑 Delete rule": "🗑 Удалить правило",
    "Enable firewall": "Включить брандмауэр",
    "Disable firewall": "Выключить брандмауэр",
    "Unban selected IP": "Разблокировать выбранный IP",
    "🛡 Block selected IP": "🛡 Заблокировать выбранный IP",
    "📅 Configure schedule": "📅 Настроить расписание",
    "▶ Run backup now": "▶ Запустить резервное копирование",
    "▶ Resend selected": "▶ Повторно отправить",
    "🗑 Delete selected": "🗑 Удалить выбранное",
    "■ Terminate selected": "■ Завершить выбранное",
    "PID": "PID",
    "User": "Пользователь",
    "CPU %": "CPU %",
    "Memory %": "Память %",
    "State": "Состояние",
    "Command": "Команда",
    "Queue ID": "ID очереди",
    "Sender": "Отправитель",
    "Status": "Статус",
    "Date": "Дата",
    "Size": "Размер",
    "File": "Файл",
    "Directory": "Каталог",
    "Path:": "Путь:",
    "Analyze": "Анализировать",
    "Jail": "Jail",
    "Banned IP": "Заблокированный IP",
    "Attacking IP": "Атакующий IP",
    "Attempts": "Попытки",
    "Last seen": "Последняя активность",
    "Protocol": "Протокол",
    "Address": "Адрес",
    "Port": "Порт",
    "Process": "Процесс",
    "Database": "База данных",
    "Database (optional)": "База данных (необязательно)",
    "Saved server": "Сохраненный сервер",
    "Servers": "Серверы",
    "Browse...": "Выбрать...",
    "Connect": "Подключить",
    "Server IP / host": "IP/адрес сервера",
    "SSH port": "Порт SSH",
    "Username": "Пользователь",
    "Password": "Пароль",
    "SSH key file (optional)": "Файл SSH-ключа (необязательно)",
    "Your password is never saved on this computer.": "Ваш пароль никогда не сохраняется на этом компьютере.",
}
MAX_OPEN_BYTES = 3 * 1024 * 1024
MAX_HIGHLIGHT_CHARS = 400_000
DUMMY = "//__dummy__"
IMAGE_EXTENSIONS = frozenset((".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".ico"))
VIDEO_EXTENSIONS = frozenset((".mp4", ".m4v", ".mov", ".avi", ".mkv", ".webm", ".mpeg", ".mpg",
                             ".wmv", ".flv", ".3gp", ".ts", ".mts", ".m2ts"))
MEDIA_SIZE_CONFIRM_BYTES = 100 * 1024 * 1024


def media_kind(path):
    extension = posixpath.splitext(path)[1].lower()
    if extension in IMAGE_EXTENSIONS:
        return "image"
    if extension in VIDEO_EXTENSIONS:
        return "video"
    return None

# ----------------------------------------------------------------- logo (embedded PNGs, 192 / 80 / 32 px)
LOGO_192 = (
    "iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAYAAABS3GwHAAAnNUlEQVR42u2deXxb1Zn3f+cu2iXL+xLbWUhInJUlEAgQkgFa2kIK"
    "hW6005Xy6UqHFqal83mndPpO4TPMB96Bt9MXpi10SqELlG6UoWUxWwiBEgjZVzt2YideZC1X0l3P+4ckW5Ila7GWK/ucPyxfXUlH"
    "9+r7nPOc5zzndwBWWGGFFVZYYYUVVlhhhRVWWGGFFVbmfiFm/nLrrv7WKivR1quGvBxKZDHVlCWU6l5Qww7AA8NwUhAh+T0066fl"
    "c4bm+Raa+TTNr76pl9C87gPN6yNpnh9PZ/wImu93n6yAagAvEUIDFFyE43kfEW3HiMV+jCO2/TqHN/c8ff9eZgB5lAu33rJUAdmq"
    "R4IXU1W6wFCC7YYcAtXVLL8jzR9xWn34aVHwUxPDP/OrCS+Ct7nAWdwnicW5XbDWvUoF4fe7n77/CDOAeNnwiTs8Wij8SV0avd4I"
    "j2/SIz6eUj2PJpHBb2b4U87G/yUcB97eaBCHdydv8z5hwPLg/ud+ODYvDeC8D339PD0c+bYmTbxfl0ZsMLTUH53BP6fgn3bICRA9"
    "LRHB0fBnTnTetfuvD7w5Lwxg/dZ/uEiTpVuN0MjVujTGZ/zRGfxzG/60I97uNQR364sWe/2/7vrrA8/NSQM4/+pbF2tK8D4tcOID"
    "etRPpt8cBv98hD/5Kd7upRZv1x+pYL153/M/6Z8jBvBh/tyrW2/TAiPf0QJD7kxwMvgZ/MlF9DQHBU/XvXvpwu+j9w6tZg1g/bW3"
    "rjZCY48qvv41k5EcBj+Df8anYneC8BZYGxfv4lwtN+x95od7ysUoX64PPueqmz+rB4Z+rfj6u0ENBj+DP2/4Y//q0KSxVmjypzp6"
    "LvOdPvbWmzXRA5x7000iHeR/oo73/b0hh2a4OQx+Bn9+RPA2N7U2LP3ZXrL4C6V2iUpqABdeeItd9kaeVEYOvjdl8orBz+AvEv7E"
    "6wkvwt66/DnCea/Z0/ufIdMZwMb33NoSxcRT8uih9ZMuD4OfwV8C+BP/EMLB2rbiDYu966pdf/n306YxgI3vubUlSsdelMeOrEj5"
    "hRj8DP4SwT9FLIG9adk+m9Bx6c6X7x+pugFs/vCXXQG/8oI8enA9g5/BX1b4E88QAlvLircB16YDr/40OBt+uVnBf8cdgj+k/1Ye"
    "PczgZ/BXBv7495VHDpxF+OjvcdNNIqoVBm1w9Dysjhy8NpHHw+Bn8Jcd/qTvrYfHF3fIDV0j/bt+X3EDOO8Dt9ykjB/5J6pGGPwM"
    "/srCP3mxBnQ5dFb7qvcMjvbt3FkxA9jwwW+ulAMDj+nhcRuDn8FfFfgT16wrIIRublt75R9HjrwxUvYxwOY77hDU8PgvtcCwl8HP"
    "4K8m/Imi+E969ODpX2DzHULZDUB6Y+KfFV//GgY/g98M8CeKPHpkXQ/pux3lDIOe/aFvLjRGj+/SgsMeBj+D3yzwJ4pQ1xlyujrX"
    "7nrpx8fK0gNw4dAPteApBj+D33TwUwCqf9Al0+A9ZXGBzt769U2q/8T7WT4/g9+M8Mf+UqgTJz646orPX1RyAyAR6TtsJReD37zw"
    "x4oW9hFdCt5eUgM4f+st67XwyBUMfga/meFPHCqhU1eu2fKlc0tmAJoi3a5L4xyDn8FvdvgBQAuN8oo69u2SGMCKa7/SqEu+9zH4"
    "Gfy1AP+UKzTx/lXv/XzDrA3ApQqf06VRO4OfwV8r8AOAGhh2QDE+PWsDUKOB6ygTrWLw1xD8AAUMDWrEf/2sJsI2XHXbssj44f16"
    "eJQzPfwcD87iAifaAMKDEGEGTnTo0igMLTrVEvBW8M4mgGRPjzJUCZo0kvJ9eGcTOIsz+89rGNClEehqUl2CDbyzGeCy335DlqBJ"
    "oymfJWSsKzk3TIcmjaReV7wuwvFZ4TeUEFRpNOXDYnW5pp7SVRhUB1Ui0JUQYGjmhT9xv1xthsu7ZOlME2Mz5k5onLZVj4ybFn7O"
    "6oJY1xmD0OaZsud8Wn5dhXT0RRhaFBxvhfOMS0F4MedlKqOHED21HwBga10BS+OynD+voauQDvfG6hJscC7dDMLlTmOXRw8iempf"
    "vK4eWJuW5Wz5qa4idPiFybpcS7fkdV3ySKIuClvrSlibl2W9JAIKLeqHPHoEysSAKeGnALTwCKc1L7kawH1FuUB6JHSRGYVqeXs9"
    "HIs2wrnkUoiNZ4Cz1RUEf0K5mHM0AJSCczTkBQkA8K62qe+R9P9Mbg/hRHDO2HiMczbkBT9AISR9vjCtrsxuD+FF8M7GeO/UmPd1"
    "ie72ySPR3ZbDEyLgbV44Os8Fb3ObEn4g1iPq0cDFRY8BqBI632zwE8EC+8IN4O31s9Lnp7oKQ4oJExvh8cwS7Bl+Uz00PNVAJP0/"
    "k89PDRWGNB6rSxoDNZS8dgTQkj5fS6kru89PdRV6/Lp0aQxUV/IapajBoaT/h/Pe4oDwlqT/rSAcZwr4J3+jqLSxqDHAuqu/tcoY"
    "27tbD/vM5fbYPHAuvmRazUY0AD3ih6FIWWFOFl3SQ5l85eljgGT3z1Ak6Cm+cmIM4Mg+4I2PAWJ10bQxAJe15TSUxBgAmccAGfih"
    "hp5UV+zs5Bhg2nUljwGC0+typI0BQAFeBG9xgnfUg7M4oU4MInzybQCAvXUlrE1ngmpRhE++AzVwsurwgwKCsxHOtuUrdz/7430F"
    "jQGsRFsvySGTwE8mcz2MqB9qcAiCux1UDUMZ74M2cQKGLs8q2mNoURj+wYKjPbo0Al0qLNoTq2ug4GiPJo0C0mhB0R5Di8JI89Pz"
    "ifZM1pVHtIcQLj4+oSCCFc7u8xEZfhfy6JGqwg8AuhyCQflzARRmAKohrzDDziyW+oWwtPYAuoLwwJvQo35EBv8Gwouxlp6FOqse"
    "6qTUgK5I4JMiVPa22JKR6OiRqsEPAFSLgurKioLHAESJLK42/IK7Hda21SCEBxHssDQtTfF1GfzmifNLfa9Bl4Mpp2xtayB6OqoG"
    "f+JAV4JLCjYAQ1MWVRN+zuKArWNtymmaFEtn8JtrkstQQggdfQla2JfyPseCs8GL9qrBH2sslcUFGwA19IZqDnitbatBOGHytCEH"
    "II8eZPCbeIaX6ipC/dtSegLCC7B3rK0a/LHBk+4tPAxKqaNa8AuuFgjO5qnThobI4FvM7amB9Aaqqwgf3wEY+uRrBHcbBFdzdeCP"
    "hU6cxcwDOKsV6kz4+onT8shBGEqIwV8juT26HER0JDXoIti9VYE/5s1QFwpOhTAMZ7XSG5InuagagerrY/BXGH7CEQgOC4iVB8dz"
    "sfwy3QCVNahhBTDojG2uPHoEorsTvKMOVFeg+IeqAn/8ypwFGwCFIVYjsU2s60w5rYwfAzUMBn+F4Cc8B9Frg+iyYrqKGgXcFlio"
    "A2pIhjoRhaEbmdt1w0Do6Ivg7F7ENjtXqgQ/AFBLUclw1cjqJII1ue+CNnGCwV8h+HmrAFuLM3WGOtMbCSC6rRAcIqIjEvSoljHU"
    "SakBPTxexZY/NxOcmeCnABRfPxLrD5SxY7Oe4WXw5wc/ZxNga3Xlhj/5GZ6DvdUF3ipkj/MTAltrD1yLL4ZY12kq+HP2ANVYzKJH"
    "fAgdehYceAZ/Bd0ee7MTINNTw3iRg7UtlvEpDwehq3pq/hEhsLU4ET7pB9Wm12vxLICtZXk8l6kRWmQchiKZAv68XaCKr+TSNRjQ"
    "GPwVGvCKXtu0ll+wCViwdSUa13eBE/n4giAdY28cx8Af90GPqklJcgSWOjvksfB0F0O0pfQGvNUdMwATwF+ENmj54RdcrbB1rIPg"
    "bmXwVyjakz7gFWwClt98MZovXDQJfwxmHs0bF6PnaxeDt4kpbo/osoJkWOGmG6mbOhJOMA38BRpA+eHnrB7YO8+DWNcFe+f6+Cov"
    "Bn854/yCY3qAZMHWlbC3e7J+I3uHB10fWJE64CWA4LRMq55QI21IwJsG/gIMoDIL2KeAp5O5/wz+8k5yESs/zedvXN+V8+s3nN8N"
    "XuDT8rd400Z7ZmEAlVNvIJN5/8nHDP5yzvByPJfyOlu7O8XtyVZ4iwBbqztttR6pKfjzMAAmXTLv0hsMWohTnN+9MCn8OQyAwT8f"
    "4I/N5E69KnoqBEPVc16KrmiQTwXT1C9oTcGfIxuUwT8fWn4qp0Zp9HioM1cZe/049DRD0WU142qxdE2mysNPSxMGrST8YPBXxO1R"
    "w8q0qgf+uA+Rk4Gsbw+f8GPwT3unXaMeVqcL1YbHJ2f2qaFBi6dGVBJ+WoqJMAb/3PX51ZAM0W2dmo2Pqth3/yvouqoHjed3Tw6K"
    "dUXD2OvHMfinvdBTeg4KNSiDGjSD6pyE4OFeCO4maMGRmGpHpeGnszSASsFP0y/MMBj8FcjnVyeisfkAniTp6Sjoe/wdDPxu92S0"
    "J3oqOM3tASioTqH6I1m/pi4HoMuB6rT8dJZh0Eq2/HrUn6QmRWPHDP6yL2YxdAPR0yGQyZsydU91VYc0OAFpcCIj/KAU0dOh2AA4"
    "2z3lBAjOJlBOMBX8BSTDVWbAS+UgpIHXIbpaoAZPwZCDDP4KreTSZQ2R4RCsLU4QnuRxqbGWPzoSirlDWe4p4S3wLPs7ENEOQ40g"
    "cOj52NoAE8CfY0FMdaI9emgEemiEtfxVkCjXZRWRk35Y6uwQXVZQkv0aYwtiIjO3/ABEVwtIXBWCE+0QXS1QJgZNAX8eY4BqhDoJ"
    "iGADTZISZPBXTp+fahTyWBiKLwLBaQFn4SdneA2NQpc16GEl44A346dz/Ay5QNWFP4cBVAF+jodz4Ubw9jroET+k/m1xdQEGf6U3"
    "p6BGLLJTG7k9xcGf/zxAhSa5BFcLeHsdAIC310FwtTD4a21nFlPCT2cRBq3gDC9JixIkH5cafovTg2WbP4rOdZtR1x4TDvMPHcPg"
    "zl4c6v0V5LCfwT/H4c9tAHM0vaGtZwM2fv4HsDjrUs7Udy2Ht3M5ll32cez47+/hxDu9DP45DH9RuUC1Dn/z0rOx6cv3ToM/+T0W"
    "uwcX33Q3zrr+G+Cy7bDC4K95+ItbEllB+FFi+DlBxIZP3QFOsGTfzYUmbjDBmVtuwJZbfgxnYweDfw7CX/iSyIq2/Cj5gLfzrC1w"
    "NS/IDX/SccOiVbjsW4+gY+1mBn8R8BtaBOkbkVQcflqKJZE1Dj8AtK3YUBD8iUeL3YMLP3831l4bc4kY/Pm3/GroNGRfP6imQPb1"
    "Qw2drij8uT5emC/wA4C9vqVg+DE1P4elmz+OhsVrsOOh70AaP8ngz4cJShEefAvhKrg9+Xw8Zyr4DTX13qVJasw2zq+rcnHwJz3W"
    "d6/Gln98BO1rNjP4Tezz5/vxXDHrPssV7dGCp6CFxuIbwo1BC50q6SSXb+DADD3ATI805Vi0eXDB5+7Gmmu+GY8SMfhnerO1cSnc"
    "Sy6BpXGpqeDPvU9whUOd1DAQ7t+G4P6nEe7fllMVutAZ3uM7ngE1jLT3pSKQC/7JRxCccenHcfHX/guOhg4Gf5Y3C85GODrWgHc2"
    "wdGxBoKjoQrwF7Eksppx/umuT2nSGwKnj+Pwy09kdH2SNQBoumHO0DPUd6/Cpd94BG2rNjP4MwFmcaac4SxO08BfZC5QeeEX3W2w"
    "dZwF0d1Wltyet35zD4b3bs/o9yPFGGgWo5jeM4h2D877zN1Y9cFMUaL57fOn78VOsu/NXnH48zOACsLP2Tywd50Hi7cL9q7zwNnc"
    "JU9sMzQFL/7wZhx47hcAzTb4pWnGkP5IpxsFIVh8yQ3Y+JUfw1HfzuAvKjmzsvDnNoAKpzfwtrqUV6Uely6rkxo63n7iXrzy4K1Q"
    "woGcEaFp8Gc0ilip616JTd94DO1rL2PwV23AS0utC1SZ3J50IURS5pTmk7texF/vvAFjx3blDIfO3COkPvI2J8755F1Yfd0/TeUS"
    "MfhNB3/+2qBzWLQq7BtG77034sBfH55c5ZQrHJrdGGjKcff51+LCr/wUjoZOBr8J4c97ImyuK7ZRQ8e7f7gfr/34m5Alf0Hh0OT4"
    "aaYewdPRg403/wJtky4Rg7/i8NNitUHnmVzhyXdfwvP/9gmMHduV31xAhp4hkxEIVgfW3XAXVl57O5AtvXqOwk+R7bj68M9CGnHu"
    "KraFfcN46b4v4OCzP4tHifKDP/tYYeqH7jz/Q9jwxUwu0dxt+XVpDNDj8zq6FjuuMPy0FNqg80molho69vzpPrz+029ACfvzhn+6"
    "ezS9Z/As6MEFX/0FWtdcPi/cHl2REDj8AsIn30Hg8AvQlZBp4M/bACoFP6WpH09pdRewD+1+Cb3//gn4+t6dcSIs355hMkpkdWLt"
    "R+9CzwdvB+HEOe/z63IQ8ugR6HLAVPAXngxX5pZfj/hTfAgj6q+6ekPEN4xX/u+NOPzcwzGoZ5wdRo4eIXWmecH6D2H9TT+Bo2HB"
    "3B7wcgIEZ2NMGtFE8ANA1r1wWrp67tCTpQkr4PZQXY7JZxsqoqcPQI+Mm0O6hFKMHNqBwOABNC2/ALxgzToRRtOHejlmmq3uZrSf"
    "cxUiY4OQRo7OOfgJb4H3zMtgbV4Kq7cbsu84QPWKwi/Y6jBxuu97xSfDVdDn16VRRIf3QJdGTKfbM7z3Jbx87w0Y73t3hokwmsUo"
    "ss808xYXVn30Liy/+jsZokS1HeoU3S0gFntMI1e0Q3S3mqLlLyAXqNID3pg0IrIlTVVZtCriG8ZrP7oRh3t/Bhh0Zvin9RA0q9sE"
    "CnSsvxbnfv4nsE9GiWo/zg/CpXwk4TjTwJ9HLlCF4ed4OJdcDPeZV8C55JJpupJmUWyjho4Df74fb/73rVDD/vzgz3Y+zW1yd/Rg"
    "/U0/R8vKy+bGJBfM5fMXkAtU+VCn4GoBb/PGE+O8EFytppYrPL3nRbz6H5+E//ju4uDPcp63utBz/Z1YuOkmNsNbRviL0AUqb5yf"
    "S5NGnDw2sVZnxDeE7f/vRvS9/GhqlChv+LO5SwQLN9+E9nM/xOAvE/yzMgAmVDv1hKGr2P/UPdj5yG1QI4ECYacznl98xc0Q7B4G"
    "/2zgp7S0BsDgz+znnt7bi9fu/wT8g3tSSC4WfgoKXnSiZfWVc1aivJrwF2UAFYMftSlRHpkYwo4Hb8TxbY+mbCJRDPyJY3fnWgZ/"
    "GeAvIhmucvCjhvX5qabiwFP3YGDH47nXG+dhHILdW7PwG5qc8biS8NNSGACDP//FLIQXceb7v4HO86/POBGWc71x2vNqeKJmW341"
    "OAzZ1weqyZB9fVCDp0wDfwH7BFfO5691+O3edqz52J1wd67KayIsH7coMLirdge8FJAG/gapCm4Pnf0meZWF3zDUtAkntabgb165"
    "GSuv/V+xqE0BE2HTqk16jaZIGNnzNIv2lAH+PPYJrmy0RwsNQ5PGIDgbs0gjmhN+wolYduXX0H3Bx0AJKTzmn9T6p3+NvufugxYP"
    "rdYq/NamZbC426EEhhAdPWQa+HPsE1z5UCc1KKS+V0E4IYswrvngt9e1Y83H74RnwapZhTunPW9QDLz8Xxh+64mahl90NsHRsTYG"
    "m7sZesQHVRo1Bfyz2COsvHH+WoG/ecUmrLrunyHY6koKvx4N4dBT/xuj+56t/Z1Z0qQQidUJ5Mj0LT38xewSWSX4RXcbBE8btMAw"
    "1OCwKeEnHI+ll38Jiy75FGgia5UWKKKV5Xzo5H7sf/LbiPoG54TPn57TS/L4iErBn3cUqFLw8zYPHN3nxxoObzdCR3qhRwOmgt/m"
    "bcOaj/4A3q41U+BmXPlVOPzDb/0WR565G1RX2YC3AvAXYQDlTW/g0qQQOVtdfJmkOeBv7tmEVdd9F6LNg6yLXpBFdXoG+DU5hEN/"
    "irs8LNpTevhpSQyg/Lk96crBhMIU8BOOx9IrvoRFl3w6Y6gyY7gzC6jp8AeH9mP/b+MuD4O/ovAXYADzL7Et2eVZ+9EfoK57bfGp"
    "zVli/kPJLs882pbILPAXtEnefIS/uWcTVl/3XQj2upKkNifOa3IIB/+Y5PKwlr8q8OdhAPMTfsLxWJZweQiJKVYUE8vPcD44tB/7"
    "nkhyeeY4/JQaaa81Kg4/Lc4A5if8Nm8b1n3sB6jrWjurBLZM54feehKH/+ffplyeedDyx6QRdYDnAV2PSyOaA/6CBsHzAf6WlWku"
    "z2w3zIif16MhHEh3eeaJ26MrEvyHnofoboYaGIEuS6aBP/9s0ArBb6QrC6cclw9+wvFY9p4vYfEln07N5ckhY5JPrD90cj/2PnE7"
    "or6BebuMUZcDsfmcqrT8s5wIq2TLb0T9sX9IPDs06i87/DZvG9Z9/Afwdq0tSsZkplngob89icP/czeorszvNbxEgOiohxoZB7Kl"
    "uVQB/tzZoBV2e3Q5AKl/G0RPG9TAMHQ5UFb4W1ZuwurrvwtxWi5PgRo/aVXpcggH//B9nN733LxfwE44C+rOvBzEYgNVIpg4+Oz0"
    "BqFK8OfIBq2Oz69Jo9Ck0bK2/ITjsfx9N2PhRTcAIKWRMYk/Bgd3Y98TtyMyMcTUGyhgcbeCWGyx+26xw+JuhTwxYAr4Zz0TXJ4B"
    "LwEn2GBokbLAzwkWnPOpe9C07IIc6QoFRnwoxYntj+Hoc/fD0NWywE84Hta6BRBcLSCEm77VUz4DwbRJOZrht9GVIAw5BDV4AtTQ"
    "ZxfnT5dC5HjTwD+rmeCywM/xcC26CLzdCz0ygVDfK7EQWgndnhUfuCUF/tkmsIECaiSAA3/4F4zt7818L2YJP2dxon3DZ9C0eit4"
    "R0PerlmhG3qkn1fDYwjs/wPG3/oZdFUy7SRX8asBipwJLleoU3S1grfHpRHtXojOVqiBkyWD39HUha4N12WRLi8sgW1yve6J3dj3"
    "+O2ITgyVBX6rtxNLr/sP2LzdBcsvzgZ+SgHB3oj6sz4L56LLcOLpm6EGTtQe/LQMu0SWK85P0rpHkiSVWIo4f/u6KyfVirNlb+Yt"
    "Y2JQDG5/FG8/9IWywc+LDiy7/n7Y6ruRoaPKa9yCjMZQ2KNY140F77sPnGifU/AXtUtkRSa5UJ7cHk/H8ryyN3PJmGjhAHb/+jYc"
    "eeYeUF0tm2hV2wWfhdXbNR3MTN833/XGdObeL9uGHoKnC951n5lT8BcnjVij8MeGGNZZ6/kHB3fjbw9+AmP7e8sqV0gIh8a11+Tv"
    "umQ1Cpq1Z8gX/sSxZ/k1sR605uCnJVoQU6NZnYkSCZwuPtZvUAxufwxHnr1/MpennHKF1vouiDZvlsFsnn496Iw9RXLvRvPoGXh7"
    "PURPF1R//5yAv7AeoMbhBwXGD20vKravhQN491e34XDc5amEUC2fNDmHEg1qUz+OphgF8ugZEvs2FAK/oUVTtZ/ix5WEf/bSiHMA"
    "fgA4tecFRMZOFJTaHBzYjTcfmHJ5KqXSrMfTQjIPaouEP9v5TN+WZp780qMTBbX8avAU5PF+UFWGPB6XRjQJ/Pm5QHMEfoCC6ip2"
    "P/5dnPPZH4IIlpnhpxSDr6W6PJWUKJd9A1AjPgi2+qyuWUngzzGmSN3G1gc1MFCY20MppONvTEkjmgj+PPYIqyz8RooUIp0ujTgL"
    "+BNlon8n3v75LVOCsxngV8J+7P5lqstTaX1+gxoY3fW7vGL9yBvu4h4TJXDgd4Bh1ITPP3tpxCq0/FroFPTQKHhXI/RQmjRiCeBP"
    "lLEjr2Pbvdehc8NH0NyzGY6mxQAopNNHMbL/RZzY8WuoYX/VtyU69fpP4T3zCljqOvMar+SO+ecf8UmHXw0MYOLth4qC39a0DGJd"
    "BxT/yTRpxOrCP6NO0YoNW6nqH6yK2zNNGrGE8NfaJtSWuk6cce19sHi7pp7Oc6a6ZPD7j2Po6ZtjuUEFwi86m+BeunmqFzncG5dG"
    "rBz81vpuDOx5iZRuIqzMPj+Df+o1in8QBx79e5za8RBUaTxLzJ/m6BGKg1+LjMH39kMYfPJTRcE/KYWYDNzkcQVbflpSZbjywi96"
    "2iC426EFh6D6h+c1/JPjAUXC8Lb/xKntD8DiWRDfbZ0gZ/ZnortIGVvkBogqIehKCFrwBGg8GbFYn3+a1lNitVNF4adlMIAywM/b"
    "6uDo3jAljSj3xsKB8xj+VNFgHfLEccgT/XNSuqTS8Be/TWqZQp1cYjtQmnbM4J/zuj3VgL/IXKDyxfkJJSlPJbpLBj+DvxzwF24A"
    "5Z7kMoxpQSoGf23DTwmXer+yLnCqPPwF5gKVf4bXoGmKAbzI4K/xlp9L+w2NpAhfteEvIBeoMukNVImk8p+2uwiDv/bcHk6wpkW0"
    "whWHf3bJcBXM7dGVUIrTwzvqGfw17vOrSdshaZEAdDloGviBnHuEVTixzdCgRf2TKbe8zQNOtMFQowz+Gh3wKhMnETjcC87qgTIx"
    "mCSWW334Z+4BqpTVqYVOpwyCeXsDg7/Goz1qaBTy2FEYk4JY5oA/hwvEqdVIaZbH+5O0aLTJvHgGf+3Bb29eBtfC8yA4G6rs9lCl"
    "YBeIgEgAvJXO5zcUCaGjL0JwNkOTTsOQJQZ/LcLfshyOjjUAANHTAd+ep6ant1cGfgCcVLg0IkEWAyj/YhY9GlcTpgltVQuoJjP4"
    "awR+3uaBvW3lVD4QL4LwQmYDKDf8FCCECxU+CCZ8uNoruQjHxZTiHA3Qwj5I/duSZEgY/GaEn/AWuBddCMLxk2cU/wkYaqQq8McV"
    "NqSCxwAcz41Xexmj4GqNSQECEBz1cC7cmGFyjMFvJvg9Sy4Gb3NPZZZqCqQTb1cN/lhbzk0UbABEtB2r9hpeQwmmfADvqIdrySZw"
    "VheD34RuT92yLdMGvKGBNyYnv6oBf6z1tB8t3AAs9mPVhD82FggiMrw75RRvdcNzxhbYmpeCcByD3wTwC44G1C27LKXlByikE+9A"
    "8Z+sLvwABLuzcAPgOMsBkuxuVBj+RJFHjyA8/G76l4OtdRU8y66Apb6bwV/lOL+1YSEIz0+DPzpyqOrwE8EKQiwHCh4EaxRv8jYX"
    "NGm8avAnnpFHj8BQInAsOBuEF5LcNDscnefAiAahRXxxVek68HZvVpgJAD3ij79+SoaQd7el5q2kwU8NFUpgOGWLH97qjo1RCJeF"
    "TppUV2JARiC420F4a/b7YSiQ0+riLB4Izvq0NivZ0Y3XFfZN+eSEg+BuAxEt2evSY9eVrH7BWT0QnQ3xTM6kdkcQwVmcEGx10KMh"
    "SIM7QQ0VetiX4vOHBt4wRcsPAILNDY3n3ix4UTwArLhg66AyfnxBNeFHSnKoHfaOtRDcbSnPh/q2QwsOQ3A1wbXoIoCQnI2kNLAD"
    "ykRs0b9z8UaIrtacLb8uBxA49AJADQjORriWXJLrFsbqOp6oi8K1+KLUurJxGfXDf+j5WF2OJrjOuCRtU4zMd1Xqfx1yfA9i15KL"
    "4ssnc9QV8cN/8Ln4dTXBvXQTyDTnYHp9kVP7ER7aDQrA4u0Eb3VCHu+fHvGpEvwAYGtacmJgd29nUclwxOJ63SzwAxS6Gkaobzuk"
    "Y9ughUYBSqEGhqDH0ycEZ0te8AMUoqc9ocGeF/yxFt8DzuKIR6ja8oIfQLwuOr2uGQpvqwNvcYBSQHS35gV/YtIp3tXkBX9sABuv"
    "C4DobssL/nh4ZSrUOTGAyKn9poI/tijfvQ3FZoMK1rpXQXhTwI+U3JLTCB17BRO7fw+p/3VQaoACUIMnJ9Mocvn8amAoLh1iQE3o"
    "D+WSK5QDMJRwrK7QMECNvGBWAydjdRkG1OCpvN6jR/3Q5PCkvGDOJLLEbjX+k6CgsevKVRdNqktJ1DUMCiPHb02hBE4jcvpANdMb"
    "csIPnodo9bxclC4QAJzz3i8vDZ0+dECVRjizwJ9rwMtZnBDsXoATs1xwzFdWU/xyDoIreQyQ4VvExwCTki2Ugre6ISTGAFm+mR6Z"
    "iNU1NSkTa2VT8uTTJfJURP3p443EGIDMUJcfang85bpEd3vmMcDk1pyx8QZNqys2BiApYwVD12CoERhyEMZkQ2NO+CkoLO523dO4"
    "cun+7Q/3FWUAALDioo+8Jo8cvKAW4GfRnrm3hrdY+AHA0dbz6vG3/3LxrFaECfb6J2JbFTH4Gfy1Az/HCxCczY9jtksiiZX7iehu"
    "CTP4Gfy1An888BA2ROnhWRvAu0/9yMc7vU8z+Bn8tQI/AIiOxqf6en83UZJF8ZzovktwNhkMfgZ/TcDvatEFse4ulEoVYvdfH3hT"
    "dLY+w+Bn8JsdflDA4ml/+vD2R94qqS6Q4Ky7k7d7KYOfwW9m+AVnI7W7vHei1MJYu5750cuW+q4/gckVMvhNCj9AYPV2Pbn/pUe2"
    "lV4ZDgARHV8V69oCDH4Gv/ngB2zebr/L0X4LSq4MFy97nn3wuODpuIcIVgY/g99U8BPBCrF+wd17XnnweNkMAAD2Gt3/am1YtIvB"
    "z+A3C/wA4Ghe9vaxLuOuQnkuXB699w7NYnF/xOJpn2DwM/jNAL+tvisgOls+id/8Ri8UZx5FlFN9O8faVm0ZMuTgNVSVCYOfwV8t"
    "+AW7h4qNS79y7LVH/1IMy0UZAACMHH3rnfaeLYu08NhZoDqDn8Ffcfg5XoSjffVP+3Y8/r1iOeYwi7KXLP6CvXX5M4k1Awx+Bn+l"
    "4CccD0f76uePOca/OBuGZ2UA6L1Da+Es11hbl29LrMRi8DP4yw0/CIG9deUOT2PdVvT2arNBmKAE5exLvtYc1U6+GB491JP6yzP4"
    "Gfylh9/R2rPXJjRcevBvj43Oll2uFAaw8+X7RzhP98X2tlXbCMcx+Bn8ZXN7XO2r37BwHZtLAX/JeoBEufDCD9v9Fstvw8P7rqS6"
    "wuBn8Jd0wOvsWPOcw2W5Zk/vb0KlYpYvpQEMDu7VRhZf96sOl9BtKNI6qimEwc/gn3Wo01ZH7R2rH+pz+j420vvnaCmZLWkPkFxW"
    "/d0XPiMHBu9VfQNeBj+Dv1j4Ld6OoL1hyW1HXnvsgXJwWjYDAIBVl31tpRYZflQePbKO6gqDn8FfUG6Po3nZ2/A03dD/0s/3lYvR"
    "shpArHyY79ls/6oSGPmuGhioTyGGwc/gz5DSbPG2BWzehf/nqH3k+7MNc5rAAOK9weU3dWty4D51YnCrFvYRBj+DP9NiFlt99+94"
    "Z+PXj7z00EAluKyYASRKz+U3XqBHA9/SA6evUkMjAoOfwS/YGwxrQ+dLorv5e4d7H+6tJI8VN4BEWbPlS+cqqu/bWnj8/Vpg2JFQ"
    "JmPwzxPdHk6EWNcWFh1NTwkWx52HX/vlzmpwWDUDSJTlWz/nFsPCJ5Xw6Id1yXeJKo0Kk/qeDP45BT94HqKjyeDt3p2is+FxjQ89"
    "cPyVp3zV5K/qBpBcztr8xUWyoF1jRAIbdVm6UI8GOnU5BKpFGfw1CD8RrBBsbvA2zyCxul8T7e5XDAO/P7bt0X6zMGcqA0gvqy+/"
    "sceg/LmGIfcYcmgx1ZUl0PU6Sg0HBTzU0J0gRCwY/gJLJeGHaeDP7xShugrCSwAChHBhwvMTRLAf4+2Oo4RY92s892Zf78P7wQor"
    "rLDCCiussMIKK6ywwgorrLDCCitVK/8fKsGHf4uIawsAAAAASUVORK5CYII="
)
LOGO_80 = (
    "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"
)
LOGO_32 = (
    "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"
)

THEMES = {
    "dark": dict(
        bg="#1a1d23", panel="#21252d", panel2="#2b303a", border="#363c48",
        fg="#e6e9ef", muted="#8f98a8", accent="#4c9aff", accent_hover="#6aaeff", accent_fg="#ffffff",
        sel="#2d5a9e", ed_bg="#1d2027", ed_fg="#dde1e8", ln_bg="#181b21", ln_fg="#586070", cur="#262b35",
        found_bg="#ffd54f", found_fg="#000000", term_bg="#14171c", term_fg="#cfd5df",
        ok="#5fd38d", err="#ff7b7b", warn="#ffc861", dir_fg="#8cc2ff",
        syn_comment="#6f7a8c", syn_string="#a6d98f", syn_keyword="#c79bff",
        syn_number="#ffa070", syn_tag="#7fb2ff", syn_var="#ffd479"),
    "light": dict(
        bg="#f3f4f7", panel="#ffffff", panel2="#e6e9ef", border="#cfd4de",
        fg="#1e2330", muted="#667085", accent="#2563eb", accent_hover="#1d4fc4", accent_fg="#ffffff",
        sel="#bcd4fb", ed_bg="#fbfbfd", ed_fg="#1e2330", ln_bg="#eceff4", ln_fg="#98a1b3", cur="#eaf1fd",
        found_bg="#ffe066", found_fg="#000000", term_bg="#f7f8fa", term_fg="#1e2330",
        ok="#16833f", err="#c62828", warn="#a85f00", dir_fg="#1d4fc4",
        syn_comment="#8a94a6", syn_string="#2f7d32", syn_keyword="#7b3fb8",
        syn_number="#c4511b", syn_tag="#1d4ed8", syn_var="#a85f00"),
}

# ------------------------------------------------------------- syntax colors
KEYWORDS = ("function|return|if|else|elseif|foreach|for|while|switch|case|break|continue|class|new|public|"
            "private|protected|static|namespace|use|echo|require|require_once|include|include_once|try|catch|"
            "finally|throw|const|let|var|import|from|export|default|async|await|def|self|None|True|False|null|"
            "true|false|and|or|not|in|is|as|extends|implements|interface|trait|fn|match|isset|empty|array|print")
SYNTAX_EXT = {"php", "html", "htm", "js", "jsx", "ts", "tsx", "vue", "css", "scss", "less", "json", "xml",
              "py", "sh", "conf", "ini", "env", "yml", "yaml", "htaccess", "twig", "blade"}
HASH_EXT = {"py", "sh", "conf", "ini", "env", "yml", "yaml", "htaccess"}
SYN_KINDS = ("comment", "string", "tag", "var", "number", "keyword")

USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
PATH_RE = re.compile(r"^/[A-Za-z0-9_./-]+$")
DBNAME_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")
MYHOST_RE = re.compile(r"^[A-Za-z0-9_.%:-]{1,60}$")
DOMAIN_RE = re.compile(r"^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
SYSTEM_SCHEMAS = {"information_schema", "mysql", "performance_schema", "sys"}
WEB_STACK = ("nginx", "apache", "httpd", "mysql", "maria", "php", "fastpanel", "fail2ban", "ssh", "ufw",
             "cron", "redis", "postfix", "dovecot", "bind", "named", "proftpd", "vsftpd", "pure-ftpd",
             "memcached", "supervisor", "docker", "exim", "opendkim", "spamassassin", "clamav")

PY_ZIP = ("import sys,os,zipfile\n"
          "out=os.path.abspath(sys.argv[1])\n"
          "z=zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,allowZip64=True)\n"
          "for a in sys.argv[2:]:\n"
          "    if os.path.isdir(a):\n"
          "        for r,d,fs in os.walk(a):\n"
          "            if not fs and not d: z.write(r)\n"
          "            for f in fs:\n"
          "                p=os.path.join(r,f)\n"
          "                if os.path.abspath(p)!=out: z.write(p)\n"
          "    else: z.write(a)\n"
          "z.close()\n")

DASH_CMD = r'''
echo "HOST:$(hostname)"
echo "OS:$(. /etc/os-release 2>/dev/null; echo "$PRETTY_NAME")"
echo "UP:$(uptime -p 2>/dev/null)"
echo "LOAD:$(cut -d' ' -f1-3 /proc/loadavg)"
echo "CORES:$(nproc)"
echo "MEM:$(free -m | awk '/^Mem:/{print $2, $7}')"
echo "DISK:$(df -P / | awk 'NR==2{print $2, $3, $5}')"
echo "IP:$(hostname -I 2>/dev/null | awk '{print $1}')"
head -n1 /proc/stat; sleep 1; head -n1 /proc/stat
echo SVC
for s in nginx apache2 mysql mariadb fastpanel2 fail2ban ssh sshd ufw cron redis-server $(systemctl list-unit-files --no-legend 'php*fpm*.service' 2>/dev/null | awk '{print $1}' | sed 's/\.service$//'); do
  if systemctl cat "$s" >/dev/null 2>&1; then echo "$s $(systemctl is-active "$s")"; fi
done
'''


# ------------------------------------------------------------------ helpers
def build_syntax(ext):
    hash_c = r"|#[^\n]*" if ext in HASH_EXT else ""
    pattern = "|".join([
        r"(?P<comment>/\*.*?\*/|<!--.*?-->|//[^\n]*" + hash_c + ")",
        r"(?P<string>\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*')",
        r"(?P<tag></?[A-Za-z][\w:.-]*|\?>|/?>)",
        r"(?P<var>\$\w+)",
        r"(?P<number>\b\d+(?:\.\d+)?\b)",
        r"(?P<keyword>\b(?:" + KEYWORDS + r")\b)",
    ])
    return re.compile(pattern, re.S)


def offset_to_index(starts, off):
    i = bisect.bisect_right(starts, off) - 1
    return f"{i + 1}.{off - starts[i]}"


def site_short_name(path):
    if "/data/www/" in path:
        return path.split("/data/www/", 1)[1].split("/", 1)[0]
    return ""


def sql_str(s):
    """Quote a Python string as a MySQL string literal."""
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def human_gb(kb):
    return f"{kb / 1024 / 1024:.1f} GB"


class Remote:
    """Runs commands on the server through an existing paramiko connection."""

    def __init__(self, ssh):
        self.ssh = ssh

    def run(self, cmd, stdin=None, timeout=90):
        i, o, e = self.ssh.exec_command(cmd, timeout=timeout)
        if stdin is not None:
            i.write(stdin)
            i.flush()
            i.channel.shutdown_write()
        out = o.read().decode("utf-8", "replace")
        err = e.read().decode("utf-8", "replace")
        rc = o.channel.recv_exit_status()
        return out, err, rc


# =================================================================== the app
class App(tk.Tk):
    NAV = []

    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1320x820")
        self.minsize(1000, 620)

        self.ssh = self.sftp = self.R = None
        self.elevated = False
        self.has_sudo = False
        self.sudo_pw = ""  # session-only, never written to disk
        self.is_root = True
        self.login_user = ""
        self.profile = self.load_profile()
        self.theme = self.profile.get("theme", "dark")
        if self.theme not in THEMES:
            self.theme = "dark"
        self.language = self.profile.get("language", "en")
        if self.language not in LANGUAGES:
            self.language = "en"
        self.T = THEMES[self.theme]
        self.fsize = int(self.profile.get("fsize", 12))

        fams = set(tkfont.families())
        mono = next((f for f in ("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Courier New") if f in fams),
                    "TkFixedFont")
        ui = next((f for f in ("Segoe UI", "Noto Sans", "DejaVu Sans") if f in fams), "TkDefaultFont")
        self.ui_font = (ui, 10)
        self.ui_bold = (ui, 10, "bold")
        self.h1_font = (ui, 18, "bold")
        self.big_font = (ui, 22, "bold")
        self.efont = tkfont.Font(family=mono, size=self.fsize)
        self.tfont = tkfont.Font(family=mono, size=max(8, self.fsize - 2))

        # state
        self.sites = {}
        self.site_root = None
        self.types = {}
        self.tabs = {}
        self.media_windows = {}
        self.pages = {}
        self.nav_btns = {}
        self.loaded = set()
        self.current_page = None
        self.my_cnf = None
        self.sudo_group = "sudo"
        self.users_cache = []
        self.term_cwd = None
        self.term_hist = []
        self.term_hidx = 0
        self.term_channel = None
        self.term_reader_thread = None
        self.term_stop_event = None
        self.term_screen = None
        self.term_stream = None
        self.term_lock = threading.RLock()
        self.term_last_size = None
        self.term_starting = False
        self.logs_busy = False

        self.ui_q = queue.Queue()
        self.after(40, self.drain_ui)

        self.logo = {n: tk.PhotoImage(data=globals()[f"LOGO_{n}"]) for n in (192, 80, 32)}
        self.splash = None
        self.splash_job = None
        try:  # title bar / taskbar icon, also used by every dialog
            self.iconphoto(True, self.logo[192], self.logo[32])
        except Exception:
            pass

        self.style = ttk.Style(self)
        self.style.theme_use("clam")
        self.apply_theme()
        self.build_login()

    # worker threads never touch Tk directly: they post callables here
    def post(self, fn):
        self.ui_q.put(fn)

    def drain_ui(self):
        try:
            while True:
                self.ui_q.get_nowait()()
        except queue.Empty:
            pass
        except Exception as e:  # never let one bad callback kill the loop
            print("UI callback error:", e)
        self.after(40, self.drain_ui)

    # ------------------------------------------------------------- profile
    def load_profile(self):
        for path in (PROFILE_PATH, LEGACY_PROFILE_PATH):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                continue
        return {}

    def save_profile(self, data=None):
        if data:
            self.profile.update(data)
        try:
            with open(PROFILE_PATH, "w", encoding="utf-8") as f:
                json.dump(self.profile, f)
        except Exception:
            pass

    def tr(self, key):
        return LANGUAGES.get(self.language, LANGUAGES["en"]).get(key, key)

    def toggle_language(self):
        connected = hasattr(self, "content") and self.ssh is not None
        if connected:
            dirty = [path for path, info in self.tabs.items() if info.get("dirty")]
            if dirty and not messagebox.askyesno(
                    "Language", f"Changing the language reloads the interface.\n{len(dirty)} file(s) with unsaved "
                                "changes will be closed without saving. Continue?", icon="warning"):
                return
        self.language = "ru" if self.language == "en" else "en"
        self.save_profile({"language": self.language})
        if getattr(self, "lang_btn", None):
            try:
                self.lang_btn.config(text=self.tr("language"))
            except tk.TclError:
                pass
        if connected:
            self.tabs = {}  # the editors are rebuilt together with the interface
            self.rebuild_navigation_labels()
            self.rebuild_main_content()

    def translate_widget_tree(self, widget):
        for child in widget.winfo_children():
            try:
                if isinstance(child, ttk.Treeview):
                    for column in child["columns"]:
                        text = child.heading(column, "text")
                        translated = (UI_TRANSLATIONS_RU.get(text) if self.language == "ru" else
                                      next((en for en, ru in UI_TRANSLATIONS_RU.items() if ru == text), None))
                        if translated:
                            child.heading(column, text=translated)
                elif isinstance(child, (ttk.Label, ttk.Button, tk.Label, tk.Button)):
                    text = child.cget("text")
                    translated = (UI_TRANSLATIONS_RU.get(text) if self.language == "ru" else
                                  next((en for en, ru in UI_TRANSLATIONS_RU.items() if ru == text), None))
                    if translated:
                        child.config(text=translated)
            except Exception:
                pass
            self.translate_widget_tree(child)

    def rebuild_main_content(self):
        if not hasattr(self, "content"):
            return
        self.all_tables = []
        self.content.destroy()
        self.content = ttk.Frame(self)
        self.content.pack(fill="both", expand=True, side="left")
        self.pages = {}
        self.loaded = set()
        self.current_page = None
        builders = {"dashboard": self.build_dashboard, "files": self.build_files, "users": self.build_users,
                    "services": self.build_services, "databases": self.build_databases,
                    "cron": self.build_cron, "firewall": self.build_firewall, "backups": self.build_backups,
                    "disk": self.build_disk, "mail": self.build_mail, "processes": self.build_processes,
                    "ssl": self.build_ssl, "logs": self.build_logs, "terminal": self.build_terminal,
                    "settings": self.build_settings}
        for key, fn in builders.items():
            page = ttk.Frame(self.content)
            self.pages[key] = page
            fn(page)
        self.translate_widget_tree(self)
        self.after_idle(lambda: self.show_page("dashboard"))

    # --------------------------------------------------------------- theme
    def apply_theme(self):
        T = self.T = THEMES[self.theme]
        s = self.style
        s.configure(".", background=T["bg"], foreground=T["fg"], fieldbackground=T["panel"],
                    bordercolor=T["border"], lightcolor=T["bg"], darkcolor=T["bg"],
                    troughcolor=T["bg"], font=self.ui_font, focuscolor=T["bg"])
        s.configure("TFrame", background=T["bg"])
        s.configure("Panel.TFrame", background=T["panel"])
        s.configure("Card.TFrame", background=T["panel"], bordercolor=T["border"], relief="solid", borderwidth=1)
        s.configure("TLabel", background=T["bg"], foreground=T["fg"])
        s.configure("Panel.TLabel", background=T["panel"], foreground=T["fg"])
        s.configure("Card.TLabel", background=T["panel"], foreground=T["fg"])
        s.configure("CardMuted.TLabel", background=T["panel"], foreground=T["muted"])
        s.configure("Big.TLabel", background=T["panel"], foreground=T["fg"], font=self.big_font)
        s.configure("Muted.TLabel", background=T["bg"], foreground=T["muted"])
        s.configure("H1.TLabel", background=T["bg"], foreground=T["fg"], font=self.h1_font)
        s.configure("Title.TLabel", background=T["panel"], foreground=T["fg"], font=self.h1_font)
        s.configure("Head.TLabel", background=T["bg"], foreground=T["muted"], font=self.ui_bold)
        s.configure("Status.TLabel", background=T["panel"], foreground=T["muted"], padding=(10, 5))
        s.configure("Path.TLabel", background=T["bg"], foreground=T["muted"], padding=(8, 0))
        s.configure("Warn.TLabel", background=T["bg"], foreground=T["warn"])

        s.configure("TButton", background=T["panel2"], foreground=T["fg"], padding=(12, 7),
                    borderwidth=0, focusthickness=0, relief="flat")
        s.map("TButton", background=[("pressed", T["border"]), ("active", T["border"])],
              foreground=[("disabled", T["muted"])])
        s.configure("Accent.TButton", background=T["accent"], foreground=T["accent_fg"], padding=(14, 7),
                    font=self.ui_bold)
        s.map("Accent.TButton", background=[("pressed", T["accent_hover"]), ("active", T["accent_hover"]),
                                            ("disabled", T["border"])])
        s.configure("Danger.TButton", background="#c0392b", foreground="#ffffff", padding=(12, 7))
        s.map("Danger.TButton", background=[("pressed", "#e04a3a"), ("active", "#e04a3a")])
        s.configure("Small.TButton", padding=(8, 4))
        s.configure("Tool.TButton", padding=(10, 6))
        s.configure("Donate.TButton", background="#e5527a", foreground="#ffffff", padding=(10, 4),
                    font=self.ui_bold)
        s.map("Donate.TButton", background=[("pressed", "#f0678b"), ("active", "#f0678b")])
        s.configure("Nav.TButton", background=T["panel"], foreground=T["muted"], anchor="w", padding=(18, 11),
                    font=self.ui_font)
        s.map("Nav.TButton", background=[("active", T["panel2"])], foreground=[("active", T["fg"])])
        s.configure("NavOn.TButton", background=T["panel2"], foreground=T["accent"], anchor="w",
                    padding=(18, 11), font=self.ui_bold)
        s.map("NavOn.TButton", background=[("active", T["panel2"])])

        s.configure("TEntry", fieldbackground=T["panel"], foreground=T["fg"], insertcolor=T["fg"],
                    padding=7, bordercolor=T["border"])
        s.map("TEntry", bordercolor=[("focus", T["accent"])], fieldbackground=[("focus", T["panel"])])
        s.configure("TCombobox", fieldbackground=T["panel"], background=T["panel2"], foreground=T["fg"],
                    arrowcolor=T["fg"], bordercolor=T["border"], padding=6)
        s.map("TCombobox", fieldbackground=[("readonly", T["panel"])], foreground=[("readonly", T["fg"])],
              selectbackground=[("readonly", T["panel"])], selectforeground=[("readonly", T["fg"])])
        self.option_add("*TCombobox*Listbox.background", T["panel"])
        self.option_add("*TCombobox*Listbox.foreground", T["fg"])
        self.option_add("*TCombobox*Listbox.selectBackground", T["sel"])
        self.option_add("*TCombobox*Listbox.selectForeground", T["fg"])
        s.configure("TCheckbutton", background=T["bg"], foreground=T["fg"])
        s.map("TCheckbutton", background=[("active", T["bg"])],
              indicatorcolor=[("selected", T["accent"]), ("!selected", T["panel"])])

        s.configure("Treeview", background=T["panel"], fieldbackground=T["panel"], foreground=T["fg"],
                    rowheight=28, borderwidth=0, font=self.ui_font)
        s.map("Treeview", background=[("selected", T["sel"])], foreground=[("selected", T["fg"])])
        s.configure("Treeview.Heading", background=T["panel2"], foreground=T["muted"], relief="flat",
                    padding=(8, 6), font=self.ui_bold)
        s.map("Treeview.Heading", background=[("active", T["border"])])

        s.configure("TNotebook", background=T["bg"], borderwidth=0, tabmargins=(4, 6, 4, 0))
        s.configure("TNotebook.Tab", background=T["panel2"], foreground=T["muted"], padding=(14, 8),
                    borderwidth=0)
        s.map("TNotebook.Tab", background=[("selected", T["ed_bg"])], foreground=[("selected", T["fg"])])
        s.configure("TScrollbar", background=T["panel2"], troughcolor=T["bg"], bordercolor=T["bg"],
                    arrowcolor=T["muted"], relief="flat", gripcount=0)
        s.map("TScrollbar", background=[("active", T["border"])])
        s.configure("TPanedwindow", background=T["border"])
        s.configure("Sash", sashthickness=5)
        for name, color in (("", T["accent"]), ("Ok.", T["ok"]), ("Warn.", T["warn"]), ("Bad.", T["err"])):
            s.configure(name + "Horizontal.TProgressbar", troughcolor=T["panel2"], background=color,
                        bordercolor=T["panel2"], lightcolor=color, darkcolor=color, thickness=10)

        self.configure(bg=T["bg"])
        self.restyle_widgets()

    def restyle_widgets(self):
        T = self.T
        for attr in ("site_list",):
            w = getattr(self, attr, None)
            if w:
                w.config(bg=T["panel"], fg=T["fg"], selectbackground=T["sel"], selectforeground=T["fg"],
                         highlightbackground=T["border"], highlightcolor=T["accent"])
        for attr in ("tree",):
            w = getattr(self, attr, None)
            if w:
                w.tag_configure("dir", foreground=T["dir_fg"])
                w.tag_configure("file", foreground=T["fg"])
        for tv in getattr(self, "all_tables", []):
            for tag, key in (("ok", "ok"), ("bad", "err"), ("warn", "warn")):
                tv.tag_configure(tag, foreground=T[key])
        for attr in ("term_out", "logs_text", "mail_log"):
            w = getattr(self, attr, None)
            if w:
                w.config(bg=T["term_bg"], fg=T["term_fg"], insertbackground=T["term_fg"],
                         selectbackground=T["sel"])
                w.tag_config("cmd", foreground=T["accent"])
                w.tag_config("err", foreground=T["err"])
                w.tag_config("warn", foreground=T["warn"])
        if getattr(self, "cron_text", None):
            self.cron_text.config(bg=T["ed_bg"], fg=T["ed_fg"], insertbackground=T["ed_fg"],
                                  selectbackground=T["sel"])
        if getattr(self, "menu", None):
            self.menu.config(bg=T["panel"], fg=T["fg"], activebackground=T["accent"],
                             activeforeground=T["accent_fg"], bd=0)
        if getattr(self, "welcome", None):
            self.welcome.config(bg=T["ed_bg"], fg=T["muted"])
        for info in self.tabs.values():
            self.style_editor(info)

    def toggle_theme(self):
        self.theme = "light" if self.theme == "dark" else "dark"
        self.save_profile({"theme": self.theme})
        self.apply_theme()
        if "dashboard" in self.loaded:
            self.refresh_dashboard()

    def change_font(self, delta):
        self.fsize = max(8, min(30, self.fsize + delta))
        self.efont.configure(size=self.fsize)
        self.tfont.configure(size=max(8, self.fsize - 2))
        self.save_profile({"fsize": self.fsize})

    # ------------------------------------------------------------- dialogs
    def form(self, title, fields, ok_text="OK", note=None, danger=False):
        """fields: (key, label, default, kind[, options]) with kind text|password|check|choice|combo."""
        d = tk.Toplevel(self)
        d.title(title)
        d.configure(bg=self.T["bg"])
        d.transient(self)
        d.resizable(False, False)
        body = ttk.Frame(d, padding=(22, 18, 22, 6))
        body.pack(fill="both", expand=True)
        r = 0
        if note:
            ttk.Label(body, text=note, wraplength=470, justify="left").grid(
                row=r, column=0, columnspan=2, sticky="w", pady=(0, 12))
            r += 1
        vars_, first = {}, None
        for f in fields:
            key, label, default, kind = f[:4]
            opts = f[4] if len(f) > 4 else []
            if kind == "check":
                v = tk.BooleanVar(value=bool(default))
                ttk.Checkbutton(body, text=label, variable=v).grid(row=r, column=0, columnspan=2, sticky="w", pady=5)
            else:
                v = tk.StringVar(value=default)
                ttk.Label(body, text=label).grid(row=r, column=0, sticky="e", padx=(0, 12), pady=5)
                if kind in ("choice", "combo"):
                    w = ttk.Combobox(body, textvariable=v, values=opts, width=34,
                                     state="readonly" if kind == "choice" else "normal")
                else:
                    w = ttk.Entry(body, textvariable=v, width=36, show="•" if kind == "password" else "")
                w.grid(row=r, column=1, pady=5, sticky="w")
                first = first or w
            vars_[key] = v
            r += 1
        res = {"v": None}

        def ok(_e=None):
            res["v"] = {k: v.get() for k, v in vars_.items()}
            d.destroy()

        row = ttk.Frame(d, padding=(22, 10, 22, 18))
        row.pack(fill="x")
        ttk.Button(row, text=ok_text, style="Danger.TButton" if danger else "Accent.TButton",
                   command=ok).pack(side="right")
        ttk.Button(row, text="Cancel", command=d.destroy).pack(side="right", padx=8)
        d.bind("<Return>", ok)
        d.bind("<Escape>", lambda _e: d.destroy())
        d.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - d.winfo_width()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - d.winfo_height()) // 3
        d.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        if first:
            first.focus_set()
        d.grab_set()
        self.wait_window(d)
        return res["v"]

    def ask(self, title, prompt, initial=""):
        r = self.form(title, [("v", prompt, initial, "text")])
        return r["v"] if r else None

    def confirm_typed(self, title, message, expected):
        r = self.form(title, [("v", f'Type "{expected}" to confirm', "", "text")], ok_text="Confirm",
                      note=message, danger=True)
        return bool(r) and r["v"].strip() == expected

    # --------------------------------------------------------------- login
    def build_login(self):
        self.login = ttk.Frame(self)
        self.login.pack(fill="both", expand=True)
        card = ttk.Frame(self.login, style="Card.TFrame", padding=(40, 32))
        card.place(relx=0.5, rely=0.5, anchor="center")
        brand = ttk.Frame(card, style="Panel.TFrame")
        brand.grid(row=0, column=0, columnspan=3, pady=(0, 4))
        ttk.Label(brand, image=self.logo[80], style="Card.TLabel").pack()
        ttk.Label(brand, text=APP_NAME, style="Title.TLabel").pack(pady=(6, 0))
        ttk.Label(card, text="A server control panel without a panel - manage your Linux server over SSH", style="CardMuted.TLabel").grid(
            row=1, column=0, columnspan=3, pady=(0, 22))

        self.v_host = tk.StringVar(value=self.profile.get("host", ""))
        self.v_port = tk.StringVar(value=str(self.profile.get("port", 22)))
        self.v_user = tk.StringVar(value=self.profile.get("user", "root"))
        self.v_pass = tk.StringVar()
        self.v_key = tk.StringVar(value=self.profile.get("key", ""))
        rows = [("Server IP / host", self.v_host, False), ("SSH port", self.v_port, False),
                ("Username", self.v_user, False), ("Password", self.v_pass, True),
                ("SSH key file (optional)", self.v_key, False)]
        for i, (label, var, secret) in enumerate(rows, start=2):
            ttk.Label(card, text=label, style="Card.TLabel").grid(row=i, column=0, sticky="e", padx=(0, 12), pady=6)
            ttk.Entry(card, textvariable=var, width=34, show="•" if secret else "").grid(row=i, column=1, pady=6)
        ttk.Button(card, text="Browse...", command=self.pick_key).grid(row=6, column=2, padx=(8, 0))
        ttk.Label(card, text=self.tr("saved_server"), style="Card.TLabel").grid(
            row=7, column=0, sticky="e", padx=(0, 12), pady=6)
        self.saved_server_combo = ttk.Combobox(card, width=31, state="readonly")
        self.saved_server_combo.grid(row=7, column=1, pady=6)
        self.saved_server_combo.bind("<<ComboboxSelected>>", lambda e: self.load_saved_server())
        ttk.Button(card, text=self.tr("manage_servers"), command=self.manage_saved_servers).grid(
            row=7, column=2, padx=(8, 0))
        self.refresh_saved_server_combo()
        connect_row = 8
        self.btn_connect = ttk.Button(card, text="Connect", style="Accent.TButton", command=self.connect)
        self.btn_connect.grid(row=connect_row, column=0, columnspan=3, pady=(22, 8), sticky="ew")
        self.lbl_login = ttk.Label(card, text="Your password is never saved on this computer.",
                                   style="CardMuted.TLabel")
        self.lbl_login.grid(row=connect_row + 1, column=0, columnspan=3)
        ttk.Button(card, text="❤  Support this tool - Donate via PayPal", style="Donate.TButton",
                   command=self.open_donate).grid(row=connect_row + 2, column=0, columnspan=3, pady=(16, 0), sticky="ew")
        footer_row = connect_row + 3
        ttk.Label(card, text=f"v{__version__}", style="CardMuted.TLabel").grid(row=footer_row, column=0, columnspan=3,
                                                                              pady=(10, 0))
        ttk.Button(card, text=self.tr("language"), style="Small.TButton",
                   command=self.toggle_login_language).grid(row=footer_row + 1, column=0, columnspan=3, pady=(8, 0))
        self.bind("<Return>", lambda e: self.connect() if self.ssh is None else None)
        self.translate_widget_tree(self)

    def open_donate(self):
        webbrowser.open(DONATE_URL)

    def pick_key(self):
        p = filedialog.askopenfilename(title="Select your private key file")
        if p:
            self.v_key.set(p)

    def toggle_login_language(self):
        self.toggle_language()
        if hasattr(self, "login"):
            self.login.destroy()
            self.build_login()

    def build_login_language_refresh(self):
        if hasattr(self, "saved_server_combo"):
            self.refresh_saved_server_combo()

    def saved_servers(self):
        servers = self.profile.get("servers", [])
        return [s for s in servers if isinstance(s, dict) and s.get("name") and s.get("host")]

    def refresh_saved_server_combo(self):
        if not hasattr(self, "saved_server_combo"):
            return
        names = [s["name"] for s in self.saved_servers()]
        self.saved_server_combo.config(values=names)

    def load_saved_server(self):
        name = self.saved_server_combo.get()
        for server in self.saved_servers():
            if server["name"] == name:
                self.v_host.set(server.get("host", ""))
                self.v_port.set(str(server.get("port", 22)))
                self.v_user.set(server.get("user", "root"))
                self.v_key.set(server.get("key", "") or "")
                self.v_pass.set("")
                break

    def manage_saved_servers(self):
        r = self.form("Saved servers", [
            ("action", "Action", "Save", "choice", ["Save", "Delete"]),
            ("name", "Name", "", "text"),
            ("host", "Server IP / host", self.v_host.get(), "text"),
            ("port", "SSH port", self.v_port.get() or "22", "text"),
            ("user", "Username", self.v_user.get() or "root", "text"),
            ("key", "SSH key file (optional)", self.v_key.get(), "text")],
            ok_text="Save server")
        if not r:
            return
        name = r["name"].strip()
        if r["action"] == "Delete":
            servers = [s for s in self.saved_servers() if s["name"] != name]
            self.save_profile({"servers": servers})
            self.refresh_saved_server_combo()
            self.saved_server_combo.set("")
            return
        host = r["host"].strip()
        try:
            port = int(r["port"])
        except ValueError:
            messagebox.showerror("Saved server", "Port must be a number.")
            return
        user = r["user"].strip()
        if not name or not host or not user:
            messagebox.showerror("Saved server", "Name, host and username are required.")
            return
        servers = [s for s in self.saved_servers() if s["name"] != name]
        servers.append({"name": name, "host": host, "port": port, "user": user, "key": r["key"].strip()})
        self.save_profile({"servers": servers})
        self.refresh_saved_server_combo()
        self.saved_server_combo.set(name)

    def login_msg(self, text, kind="muted"):
        color = {"err": self.T["err"], "ok": self.T["ok"]}.get(kind, self.T["muted"])
        self.lbl_login.config(text=text, foreground=color)

    def connect(self):
        if self.splash:  # already connecting
            return
        host = self.v_host.get().strip()
        if not host:
            self.login_msg("Enter the server address.", "err")
            return
        try:
            port = int(self.v_port.get() or 22)
        except ValueError:
            self.login_msg("Port must be a number.", "err")
            return
        user, pwd = self.v_user.get().strip(), self.v_pass.get()
        key = self.v_key.get().strip() or None
        self.btn_connect.config(state="disabled")
        self.login_msg("Connecting...")
        self.show_splash(f"{user}@{host}")

        def step(text):
            self.post(lambda: self.splash_step(text))

        def work():
            try:
                step("Connecting to the server...")
                ssh = paramiko.SSHClient()
                ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                ssh.connect(host, port=port, username=user, password=pwd or None, key_filename=key,
                            timeout=15, banner_timeout=20, allow_agent=False, look_for_keys=not pwd)
                ssh.get_transport().set_keepalive(30)
                sftp, has_sudo, sudo_pw = None, False, ""
                if user != "root":
                    sudo_pw = pwd  # kept in memory only, for this session
                    step("Verifying sudo access...")
                    try:
                        has_sudo = self.check_sudo(ssh, sudo_pw)
                        if has_sudo:
                            sftp = self.open_elevated_sftp(ssh, sudo_pw)
                    except Exception:
                        sftp = None
                elevated = sftp is not None
                step("Opening secure file channel...")
                if sftp is None:
                    sftp = ssh.open_sftp()
                self.post(lambda: self.on_connected(ssh, sftp, host, port, user, key, elevated, has_sudo, sudo_pw))
            except Exception as e:
                msg = f"Connection failed: {e}"
                self.post(lambda: (self.hide_splash(), self.btn_connect.config(state="normal"),
                                   self.login_msg(msg, "err")))

        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def sudo_wrap(cmd, pw):
        """Return (command, stdin_prefix). With a password, sudo reads it from the first line of stdin
        (-S, no prompt text, -k = never trust a cached ticket, so the line is always consumed by sudo
        and never leaks into the command). Without one, falls back to passwordless sudo (-n)."""
        if pw:
            return "sudo -S -k -p '' sh -c " + shlex.quote(cmd), pw + "\n"
        return "sudo -n sh -c " + shlex.quote(cmd), ""

    @staticmethod
    def check_sudo(ssh, pw):
        cmd, pre = App.sudo_wrap("true", pw)
        i, o, _e = ssh.exec_command(cmd, timeout=30)
        if pre:
            i.write(pre)
            i.flush()
        i.channel.shutdown_write()
        return o.channel.recv_exit_status() == 0

    @staticmethod
    def open_elevated_sftp(ssh, pw=""):
        """SFTP server running through sudo (using the session's sudo password), so every site's
        files are readable/writable. Returns None when not possible."""
        if not App.check_sudo(ssh, pw):
            return None
        _i, o, _e = ssh.exec_command(
            "grep -hiE '^[[:space:]]*Subsystem[[:space:]]+sftp' /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf "
            "2>/dev/null | awk '{print $3}' | head -1; "
            "ls /usr/lib/openssh/sftp-server /usr/libexec/openssh/sftp-server /usr/lib/ssh/sftp-server 2>/dev/null")
        paths = [l.strip() for l in o.read().decode("utf-8", "replace").splitlines() if l.strip().startswith("/")]
        for path in dict.fromkeys(paths):
            chan = ssh.get_transport().open_session()
            try:
                if pw:
                    chan.exec_command("sudo -S -k -p '' " + shlex.quote(path))
                    chan.sendall((pw + "\n").encode())
                else:
                    chan.exec_command("sudo -n " + shlex.quote(path))
                sftp = paramiko.SFTPClient(chan)
                sftp.listdir("/")
                return sftp
            except Exception:
                try:
                    chan.close()
                except Exception:
                    pass
        return None

    # --------------------------------------------------- loading screen
    def show_splash(self, who):
        T = self.T
        sp = tk.Frame(self.login, bg=T["bg"])
        sp.place(x=0, y=0, relwidth=1, relheight=1)
        sp.lift()
        box = tk.Frame(sp, bg=T["bg"])
        box.place(relx=0.5, rely=0.5, anchor="center")
        cv = tk.Canvas(box, width=280, height=280, bg=T["bg"], highlightthickness=0)
        cv.pack()
        cv.create_oval(20, 20, 260, 260, outline=T["border"], width=4)
        self.splash_arc = cv.create_arc(20, 20, 260, 260, start=90, extent=90, style="arc",
                                        outline=T["accent"], width=6)
        cv.create_image(140, 140, image=self.logo[192])
        tk.Label(box, text=APP_NAME, bg=T["bg"], fg=T["fg"], font=self.h1_font).pack(pady=(8, 0))
        self.splash_lbl = tk.Label(box, text="Connecting...", bg=T["bg"], fg=T["accent"], font=self.ui_bold)
        self.splash_lbl.pack(pady=(8, 0))
        tk.Label(box, text=who, bg=T["bg"], fg=T["muted"], font=self.ui_font).pack(pady=(4, 0))
        self.splash, self.splash_cv, self.splash_t = sp, cv, 0
        self.splash_tick()

    def splash_tick(self):
        if not self.splash:
            return
        self.splash_t += 1
        t = self.splash_t
        try:
            self.splash_cv.itemconfig(self.splash_arc, start=(90 - t * 9) % 360,
                                      extent=80 + 50 * math.sin(t / 9.0))
        except tk.TclError:
            return
        self.splash_job = self.after(25, self.splash_tick)

    def splash_step(self, text):
        if self.splash:
            self.splash_lbl.config(text=text)

    def hide_splash(self):
        if self.splash_job:
            try:
                self.after_cancel(self.splash_job)
            except Exception:
                pass
            self.splash_job = None
        if self.splash:
            try:
                self.splash.destroy()
            except Exception:
                pass
            self.splash = None

    def on_connected(self, ssh, sftp, host, port, user, key, elevated=False, has_sudo=False, sudo_pw=""):
        self.elevated = elevated or user == "root"
        self.has_sudo = has_sudo
        self.sudo_pw = sudo_pw
        self.ssh, self.sftp, self.R = ssh, sftp, Remote(ssh)
        self.login_user, self.is_root = user, (user == "root")
        self.conn_label = f"{user}@{host}"
        self.conn_host = host
        self.save_profile({"host": host, "port": port, "user": user, "key": key or ""})
        servers = [s for s in self.saved_servers() if not (s.get("host") == host and s.get("port", 22) == port
                                                             and s.get("user") == user)]
        servers.append({"name": f"{user}@{host}", "host": host, "port": port, "user": user, "key": key or ""})
        self.save_profile({"servers": servers})
        self.splash_step("Connected  ✓")
        self.after(600, lambda: self.enter_main(user))

    def enter_main(self, user):
        self.hide_splash()
        self.login.destroy()
        self.unbind("<Return>")
        self.title(f"{APP_NAME} - {self.conn_label}")
        self.build_main()
        self.show_page("dashboard")
        if not self.elevated:
            self.set_status(f"Logged in as '{user}' but sudo did not accept the password (or this user is not in "
                            f"sudoers): admin pages may be limited. Reconnect with the correct password.", "warn")

    # ------------------------------------------------------------ plumbing
    def priv(self, cmd):
        """-> (command, stdin_prefix). Every command runs through sudo with the session password."""
        if self.is_root or not self.has_sudo:
            return cmd, ""
        return self.sudo_wrap(cmd, self.sudo_pw)

    def run_priv(self, cmd, stdin=None, timeout=90):
        c, pre = self.priv(cmd)
        if pre:
            stdin = pre + (stdin or "")
        return self.R.run(c, stdin=stdin, timeout=timeout)

    def bg(self, fn, done=None, status=None):
        if status:
            self.set_status(status)

        def work():
            try:
                res, err = fn(), None
            except Exception as e:
                res, err = None, e
            if done:
                self.post(lambda: done(res, err))
            elif err:
                self.post(lambda: self.set_status(f"✖ {err}", "err"))

        threading.Thread(target=work, daemon=True).start()

    def do_cmd(self, cmd, ok_msg, then=None, stdin=None, timeout=90, busy=None):
        """Run a privileged command in the background, report the result, optionally refresh."""
        def fn():
            out, err, rc = self.run_priv(cmd, stdin, timeout)
            if rc != 0:
                raise RuntimeError((err or out).strip() or f"exit code {rc}")
            return out

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                messagebox.showerror("Command failed", str(err))
            else:
                self.set_status(f"✓ {ok_msg}", "ok")
            if then:
                then()

        self.bg(fn, done, busy or "Working...")

    def set_status(self, msg, kind="muted"):
        color = {"ok": self.T["ok"], "err": self.T["err"], "warn": self.T["warn"]}.get(kind, self.T["muted"])
        if hasattr(self, "status"):
            self.status.config(text=msg, foreground=color)

    def begin_transfer(self, msg):
        if self.transfer_cancel_event is not None:
            raise RuntimeError("Another download is already running.")
        event = threading.Event()
        self.transfer_cancel_event = event
        self.transfer_progress.config(value=0)
        self.transfer_progress.pack(side="left", padx=8)
        self.transfer_cancel_button.config(state="normal")
        self.transfer_cancel_button.pack(side="left", padx=(4, 0))
        self.set_status(msg, "muted")
        return event

    def update_transfer(self, msg, percent):
        event = self.transfer_cancel_event
        if event is None or event.is_set():
            return
        self.set_status(msg, "muted")
        self.transfer_progress.config(value=max(0, min(100, percent)))

    def cancel_transfer(self):
        event = self.transfer_cancel_event
        if event is None:
            return
        event.set()
        self.transfer_cancel_button.config(state="disabled")
        self.set_status("Cancelling download...", "warn")

    def finish_transfer(self, event, msg, kind="ok"):
        if self.transfer_cancel_event is not event:
            return
        self.transfer_cancel_event = None
        self.transfer_progress.pack_forget()
        self.transfer_cancel_button.pack_forget()
        self.transfer_cancel_button.config(state="normal")
        self.set_status(msg, kind)

    def transfer_files(self, jobs, cancel_event):
        """Copy remote files in cancellable chunks; report aggregate byte progress."""
        sizes, errors = [], []
        for remote, _local in jobs:
            try:
                sizes.append(self.sftp.stat(remote).st_size)
            except Exception as e:
                sizes.append(None)
                errors.append(f"{remote}: {e}")
        total_size = sum(size for size in sizes if size is not None)
        transferred, completed = 0, 0
        for (remote, local), size in zip(jobs, sizes):
            if cancel_event.is_set():
                break
            if size is None:
                continue
            received = 0
            partial = None
            try:
                local_dir = os.path.dirname(local) or os.curdir
                fd, partial = tempfile.mkstemp(prefix=".panelless-", suffix=".part", dir=local_dir)
                os.close(fd)
                with self.sftp.open(remote, "rb") as src, open(partial, "wb") as dst:
                    while not cancel_event.is_set():
                        chunk = src.read(256 * 1024)
                        if not chunk:
                            break
                        dst.write(chunk)
                        received += len(chunk)
                        percent = int((transferred + received) * 100 / max(total_size, 1))
                        name = posixpath.basename(remote)
                        self.post(lambda p=percent, n=name, done=completed + 1, total=len(jobs):
                                  self.update_transfer(f"Downloading {done}/{total}: {n}  {p}%", p))
                if cancel_event.is_set():
                    os.remove(partial)
                    break
                os.replace(partial, local)
                transferred += received
                completed += 1
                percent = int(transferred * 100 / total_size) if total_size else 100
                self.post(lambda p=percent, n=posixpath.basename(remote), current=completed, total=len(jobs):
                          self.update_transfer(f"Downloaded {current}/{total}: {n}  {p}%", p))
            except Exception as e:
                try:
                    if partial:
                        os.remove(partial)
                except OSError:
                    pass
                errors.append(f"{remote}: {e}")
        return completed, transferred, errors, cancel_event.is_set()

    # -------------------------------------------------------- layout helpers
    def header(self, parent, title, subtitle=None):
        f = ttk.Frame(parent)
        f.pack(fill="x", padx=24, pady=(20, 6))
        left = ttk.Frame(f)
        left.pack(side="left")
        ttk.Label(left, text=title, style="H1.TLabel").pack(anchor="w")
        if subtitle:
            ttk.Label(left, text=subtitle, style="Muted.TLabel").pack(anchor="w")
        return f

    def toolbar(self, parent, items, pady=(6, 8)):
        bar = ttk.Frame(parent)
        bar.pack(fill="x", padx=24, pady=pady)
        for it in items:
            if it == "|":
                ttk.Frame(bar, width=14).pack(side="left")
                continue
            text, cmd = it[0], it[1]
            style = it[2] if len(it) > 2 else "Tool.TButton"
            ttk.Button(bar, text=text, command=cmd, style=style).pack(side="left", padx=(0, 6))
        return bar

    def table(self, parent, columns, padx=24, pady=(0, 14), expand=True, height=None, selectmode="browse"):
        """columns: (id, heading, width, anchor). Returns the Treeview."""
        frame = ttk.Frame(parent)
        frame.pack(fill="both" if expand else "x", expand=expand, padx=padx, pady=pady)
        tv = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", selectmode=selectmode,
                          **({"height": height} if height else {}))
        for cid, head, w, anc in columns:
            tv.heading(cid, text=head)
            tv.column(cid, width=w, anchor=anc, stretch=True)
        sb = ttk.Scrollbar(frame, command=tv.yview)
        tv.config(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for tag, key in (("ok", "ok"), ("bad", "err"), ("warn", "warn")):
            tv.tag_configure(tag, foreground=self.T[key])
        self.all_tables = getattr(self, "all_tables", []) + [tv]
        return tv

    @staticmethod
    def fill(tv, rows, tags=None):
        tv.delete(*tv.get_children())
        for i, row in enumerate(rows):
            tv.insert("", "end", iid=f"r{i}", values=row, tags=(tags[i],) if tags and tags[i] else ())

    @staticmethod
    def selected_values(tv):
        sel = tv.selection()
        return tv.item(sel[0], "values") if sel else None

    def rebuild_navigation_labels(self):
        ru = self.language == "ru"
        labels = {
            "dashboard": "Панель" if ru else "Dashboard",
            "files": "Сайты и файлы" if ru else "Sites & Files",
            "users": "Пользователи" if ru else "Users",
            "services": "Службы" if ru else "Services",
            "databases": "Базы данных" if ru else "Databases",
            "cron": "Cron-задачи" if ru else "Cron Jobs",
            "firewall": "Брандмауэр" if ru else "Firewall",
            "backups": "Резервные копии" if ru else "Backups",
            "disk": "Анализ диска" if ru else "Disk Analyzer",
            "ssl": "SSL-сертификаты" if ru else "SSL Certificates",
            "logs": "Журналы" if ru else "Logs",
            "mail": "Почта" if ru else "Mail",
            "processes": "Процессы" if ru else "Processes",
            "terminal": "Терминал" if ru else "Terminal",
            "settings": "Настройки" if ru else "Settings",
        }
        icons = {"dashboard": "📊", "files": "📁", "users": "👤", "services": "⚙", "databases": "🗄",
                 "cron": "⏰", "firewall": "🛡", "backups": "💾", "disk": "💽", "ssl": "🔒",
                 "logs": "📜", "mail": "✉", "processes": "🧩", "terminal": "💻", "settings": "⚙"}
        self.NAV = [(key, icons[key], labels[key]) for key in
                    ("dashboard", "files", "users", "services", "databases", "cron", "firewall",
                     "backups", "disk", "mail", "processes", "ssl", "logs", "terminal", "settings")]
        for key, _icon, label in self.NAV:
            if key in getattr(self, "nav_btns", {}):
                self.nav_btns[key].config(text=f"{icons[key]}   {label}")

    # ---------------------------------------------------------------- main UI
    def build_main(self):
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        topbar = ttk.Frame(self, style="Panel.TFrame", padding=(14, 8))
        topbar.pack(fill="x")
        ttk.Label(topbar, image=self.logo[32], style="Panel.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(topbar, text=APP_NAME, style="Panel.TLabel", font=self.ui_bold).pack(side="left")
        ttk.Label(topbar, text=f"   ●  connected to {self.conn_label}", style="Panel.TLabel",
                  foreground=self.T["ok"]).pack(side="left")
        mode = "full access" if self.login_user == "root" else ("sudo (session password)" if self.elevated else "no sudo")
        ttk.Label(topbar, text=f"   ({mode})", style="Panel.TLabel",
                  foreground=self.T["ok"] if self.elevated else self.T["warn"]).pack(side="left")
        ttk.Button(topbar, text="❤  Donate", style="Donate.TButton", command=self.open_donate).pack(side="right",
                                                                                                  padx=(8, 0))
        ttk.Button(topbar, text="🌗  Theme", style="Small.TButton", command=self.toggle_theme).pack(side="right")
        self.lang_btn = ttk.Button(topbar, text=self.tr("language"), style="Small.TButton",
                                   command=self.toggle_language)
        self.lang_btn.pack(side="right", padx=(0, 4))
        ttk.Button(topbar, text="A+", style="Small.TButton", width=3, command=lambda: self.change_font(1)).pack(
            side="right", padx=4)
        ttk.Button(topbar, text="A−", style="Small.TButton", width=3, command=lambda: self.change_font(-1)).pack(
            side="right")
        ttk.Label(topbar, text="Editor font:", style="Panel.TLabel").pack(side="right", padx=(0, 6))

        self.status_frame = ttk.Frame(self, style="Panel.TFrame", padding=(10, 5))
        self.status_frame.pack(fill="x", side="bottom")
        self.status_center = ttk.Frame(self.status_frame, style="Panel.TFrame")
        self.status_center.pack(anchor="center")
        self.status = ttk.Label(self.status_center, text="Ready", anchor="center", style="Status.TLabel")
        self.status.pack(side="left", padx=(0, 10))
        self.transfer_progress = ttk.Progressbar(
            self.status_center, maximum=100, length=280, mode="determinate",
            style="Ok.Horizontal.TProgressbar")
        self.transfer_cancel_button = ttk.Button(
            self.status_center, text="Cancel", style="Danger.TButton", command=self.cancel_transfer)
        self.transfer_cancel_event = None

        side = ttk.Frame(self, style="Panel.TFrame", width=220)
        side.pack(fill="y", side="left")
        side.pack_propagate(False)
        ttk.Label(side, text="MENU", style="Panel.TLabel", foreground=self.T["muted"],
                  font=self.ui_bold).pack(anchor="w", padx=20, pady=(18, 8))
        self.rebuild_navigation_labels()
        for key, icon, label in self.NAV:
            b = ttk.Button(side, text=f"{icon}   {label}", style="Nav.TButton", command=lambda k=key: self.show_page(k))
            b.pack(fill="x")
            self.nav_btns[key] = b

        self.content = ttk.Frame(self)
        self.content.pack(fill="both", expand=True, side="left")
        builders = {"dashboard": self.build_dashboard, "files": self.build_files, "users": self.build_users,
                    "services": self.build_services, "databases": self.build_databases,
                    "cron": self.build_cron, "firewall": self.build_firewall, "backups": self.build_backups,
                    "disk": self.build_disk, "mail": self.build_mail, "processes": self.build_processes,
                    "ssl": self.build_ssl, "logs": self.build_logs, "terminal": self.build_terminal,
                    "settings": self.build_settings}
        for key, fn in builders.items():
            page = ttk.Frame(self.content)
            self.pages[key] = page
            fn(page)

        self.bind_all("<Control-s>", lambda e: self.save_current() if self.current_page == "files" else None)
        self.bind_all("<Control-f>", lambda e: self.find_text() if self.current_page == "files" else None)
        self.bind_all("<Control-w>", lambda e: self.close_current() if self.current_page == "files" else None)
        self.bind_all("<Control-equal>", lambda e: self.change_font(1))
        self.bind_all("<Control-minus>", lambda e: self.change_font(-1))
        self.restyle_widgets()
        self.translate_widget_tree(self)
        self.after_idle(lambda: self.show_page("dashboard"))

    def show_page(self, key):
        if key not in self.pages:
            self.set_status(f"Page '{key}' is not available", "err")
            return
        if self.current_page and self.current_page in self.pages:
            self.pages[self.current_page].pack_forget()
        self.current_page = key
        self.pages[key].pack(fill="both", expand=True)
        for k, b in self.nav_btns.items():
            b.config(style="NavOn.TButton" if k == key else "Nav.TButton")
        loaders = {"dashboard": self.refresh_dashboard, "files": self.load_sites, "users": self.load_users,
                   "services": self.load_services, "databases": self.refresh_db, "cron": self.cron_init,
                   "firewall": self.refresh_firewall, "backups": self.backups_init, "disk": self.disk_init,
                   "mail": self.mail_refresh, "processes": self.processes_refresh,
                   "ssl": self.ssl_init, "logs": self.logs_init, "terminal": self.term_focus,
                   "settings": lambda: None}
        if key == "dashboard" or key not in self.loaded:
            self.loaded.add(key)
            loaders[key]()
        if key == "dashboard":
            self.schedule("dash_job", 15000, self.dash_tick)
        if key == "logs":
            self.schedule("logs_job", 3000, self.logs_tick)

    def build_settings(self, parent):
        ru = self.language == "ru"
        self.header(
            parent,
            "Настройки" if ru else "Settings",
            "Подключение и ссылки" if ru else "Connection and links",
        )
        card = ttk.Frame(parent, style="Card.TFrame", padding=20)
        card.pack(fill="x", padx=24, pady=12)

        ttk.Label(card, text="Ссылки" if ru else "Links",
                  style="Head.TLabel").pack(anchor="w")
        links = ttk.Frame(card)
        links.pack(fill="x", pady=(6, 18))
        ttk.Button(links, text="Telegram: @panelless0",
                   command=lambda: webbrowser.open(TELEGRAM_URL)).pack(side="left", padx=(0, 8))
        ttk.Button(links, text="Telegram channel",
                   command=lambda: webbrowser.open(TELEGRAM_CHANNEL_URL)).pack(side="left", padx=(0, 8))
        ttk.Button(links, text="GitHub: Panelless",
                   command=lambda: webbrowser.open(GITHUB_URL)).pack(side="left", padx=(0, 8))
        ttk.Button(links, text="Reddit: r/Panelless",
                   command=lambda: webbrowser.open(REDDIT_URL)).pack(side="left")

        ttk.Label(card, text="Текущее подключение" if ru else "Current connection",
                  style="Head.TLabel").pack(anchor="w")
        ttk.Label(card, text=self.conn_label, style="CardMuted.TLabel").pack(anchor="w", pady=(6, 12))
        actions = ttk.Frame(card)
        actions.pack(fill="x")
        ttk.Button(
            actions,
            text="Переключить подключение" if ru else "Switch connection",
            command=lambda: self.disconnect_to_login(clear_credentials=False),
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            actions,
            text="Выйти" if ru else "Log out",
            style="Danger.TButton",
            command=lambda: self.disconnect_to_login(clear_credentials=True),
        ).pack(side="left")

    def disconnect_to_login(self, clear_credentials=False):
        dirty = [path for path, info in self.tabs.items() if info.get("dirty")]
        if dirty and not messagebox.askyesno(
                "Disconnect",
                f"{len(dirty)} file(s) have unsaved changes. Disconnect anyway?",
                icon="warning"):
            return False

        for attr in ("dash_job", "logs_job"):
            job = getattr(self, attr, None)
            if job:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, attr, None)
        for path in list(self.media_windows):
            self.close_media_viewer(path)
        self.remove_my_cnf()
        self.term_disconnect()
        for connection in (self.sftp, self.ssh):
            if connection:
                try:
                    connection.close()
                except Exception as error:
                    print("Could not close connection:", error)
        self.ssh = self.sftp = self.R = None
        self.sudo_pw = ""
        self.tabs = {}
        self.pages = {}
        self.nav_btns = {}
        self.loaded = set()
        self.current_page = None
        self.hide_splash()

        if clear_credentials:
            self.save_profile({"host": "", "port": 22, "user": "root", "key": ""})
            self.v_host.set("")
            self.v_port.set("22")
            self.v_user.set("root")
            self.v_key.set("")
        self.v_pass.set("")
        for child in self.winfo_children():
            child.destroy()
        self.title(APP_NAME)
        self.login = None
        self.build_login()
        return True

    # =============================================================== DASHBOARD
    def build_dashboard(self, parent):
        head = self.header(parent, "Dashboard", "Live overview of your server")
        ttk.Button(head, text="↻  Refresh", command=self.refresh_dashboard).pack(side="right")
        self.dash_sys = ttk.Label(parent, text="", style="Muted.TLabel")
        self.dash_sys.pack(anchor="w", padx=26, pady=(0, 4))

        grid = ttk.Frame(parent)
        grid.pack(fill="x", padx=18, pady=10)
        self.cards = {}
        for i, (key, title, bar) in enumerate((("cpu", "CPU usage", True), ("mem", "Memory", True),
                                               ("disk", "Disk (/)", True), ("load", "Load average", False))):
            grid.columnconfigure(i, weight=1, uniform="c")
            card = ttk.Frame(grid, style="Card.TFrame", padding=18)
            card.grid(row=0, column=i, sticky="nsew", padx=6)
            ttk.Label(card, text=title, style="CardMuted.TLabel").pack(anchor="w")
            val = ttk.Label(card, text="…", style="Big.TLabel")
            val.pack(anchor="w", pady=(6, 8))
            pb = None
            if bar:
                pb = ttk.Progressbar(card, maximum=100, style="Ok.Horizontal.TProgressbar")
                pb.pack(fill="x")
            sub = ttk.Label(card, text="", style="CardMuted.TLabel")
            sub.pack(anchor="w", pady=(8, 0))
            self.cards[key] = (val, pb, sub)

        ttk.Label(parent, text="Services", style="Head.TLabel").pack(anchor="w", padx=26, pady=(18, 6))
        self.svc_box = ttk.Frame(parent)
        self.svc_box.pack(fill="x", padx=18)

    def refresh_dashboard(self):
        def fn():
            out, err, rc = self.run_priv(DASH_CMD, timeout=40)
            return out

        self.bg(fn, self.on_dashboard, "Refreshing dashboard...")

    def schedule(self, attr, ms, fn):
        old = getattr(self, attr, None)
        if old:
            try:
                self.after_cancel(old)
            except Exception:
                pass
        setattr(self, attr, self.after(ms, fn))

    def dash_tick(self):
        if self.current_page == "dashboard" and self.ssh:
            self.refresh_dashboard()
            self.schedule("dash_job", 15000, self.dash_tick)

    def set_bar(self, pb, pct):
        pb.config(value=pct, style=("Bad." if pct >= 90 else "Warn." if pct >= 75 else "Ok.") + "Horizontal.TProgressbar")

    def on_dashboard(self, out, err):
        if err or not out:
            self.set_status(f"✖ Could not read server stats: {err}", "err")
            return
        data, cpu_lines, svcs, mode = {}, [], [], None
        for line in out.splitlines():
            if line.strip() == "SVC":
                mode = "svc"
                continue
            if mode == "svc":
                p = line.split()
                if len(p) == 2:
                    svcs.append(p)
            elif line.startswith("cpu "):
                cpu_lines.append([int(x) for x in line.split()[1:]])
            elif ":" in line and line.split(":", 1)[0] in ("HOST", "OS", "UP", "LOAD", "CORES", "MEM", "DISK", "IP"):
                k, v = line.split(":", 1)
                data[k] = v.strip()
        self.dash_sys.config(text=f"{data.get('HOST', '?')}   •   {data.get('OS', '')}   •   {data.get('IP', '')}"
                                  f"   •   {data.get('UP', '')}")
        # CPU
        val, pb, sub = self.cards["cpu"]
        if len(cpu_lines) == 2:
            a, b = cpu_lines
            idle = (b[3] + (b[4] if len(b) > 4 else 0)) - (a[3] + (a[4] if len(a) > 4 else 0))
            total = sum(b) - sum(a)
            pct = max(0.0, min(100.0, 100.0 * (1 - idle / total))) if total else 0.0
            val.config(text=f"{pct:.0f}%")
            self.set_bar(pb, pct)
            sub.config(text=f"{data.get('CORES', '?')} cores")
        # memory
        try:
            total_mb, avail_mb = [int(x) for x in data["MEM"].split()]
            used = total_mb - avail_mb
            pct = 100.0 * used / total_mb
            val, pb, sub = self.cards["mem"]
            val.config(text=f"{pct:.0f}%")
            self.set_bar(pb, pct)
            sub.config(text=f"{used / 1024:.1f} GB of {total_mb / 1024:.1f} GB used")
        except Exception:
            pass
        # disk
        try:
            tot, used, pctstr = data["DISK"].split()
            pct = float(pctstr.strip("%"))
            val, pb, sub = self.cards["disk"]
            val.config(text=f"{pct:.0f}%")
            self.set_bar(pb, pct)
            sub.config(text=f"{human_gb(int(used))} of {human_gb(int(tot))} used")
        except Exception:
            pass
        # load
        val, _pb, sub = self.cards["load"]
        la = data.get("LOAD", "").split()
        if la:
            val.config(text=la[0])
            sub.config(text=f"1 / 5 / 15 min: {' / '.join(la)}")
        # services
        for w in self.svc_box.winfo_children():
            w.destroy()
        for i, (name, state) in enumerate(svcs):
            ok = state == "active"
            chip = ttk.Frame(self.svc_box, style="Card.TFrame", padding=(14, 8))
            chip.grid(row=i // 5, column=i % 5, padx=6, pady=5, sticky="w")
            ttk.Label(chip, text="●", style="Card.TLabel",
                      foreground=self.T["ok"] if ok else self.T["err"]).pack(side="left")
            ttk.Label(chip, text=f"  {name}", style="Card.TLabel").pack(side="left")
            ttk.Label(chip, text=f"   {state}", style="CardMuted.TLabel").pack(side="left")
        self.set_status(f"Dashboard updated {time.strftime('%H:%M:%S')}", "ok")

    # ================================================================ FILES
    def build_files(self, parent):
        main = ttk.Frame(parent)
        main.pack(fill="both", expand=True)

        left = ttk.Frame(main, width=380)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        head = ttk.Frame(left)
        head.pack(fill="x", padx=10, pady=(16, 6))
        ttk.Label(head, text="① Choose a site", style="Head.TLabel").pack(side="left")
        ttk.Button(head, text="＋ Add website", style="Small.TButton",
                   command=self.create_website).pack(side="right", padx=(4, 0))
        ttk.Button(head, text="🗑 Delete", style="Small.TButton",
                   command=self.delete_website).pack(side="right", padx=(4, 0))
        ttk.Button(head, text="Custom path", style="Small.TButton", command=self.add_manual_site).pack(side="right")
        ttk.Button(head, text="↻", style="Small.TButton", width=3, command=self.load_sites).pack(side="right", padx=4)
        self.v_filter = tk.StringVar()
        self.v_filter.trace_add("write", lambda *a: self.fill_site_list())
        ttk.Entry(left, textvariable=self.v_filter).pack(fill="x", padx=10)
        self.lbl_count = ttk.Label(left, text="", style="Muted.TLabel")
        self.lbl_count.pack(anchor="w", padx=12, pady=(4, 2))
        lf = ttk.Frame(left)
        lf.pack(fill="x", padx=10, pady=(0, 6))
        self.site_list = tk.Listbox(lf, height=9, exportselection=False, relief="flat", bd=0, highlightthickness=1,
                                    activestyle="none", font=self.ui_font)
        sb = ttk.Scrollbar(lf, command=self.site_list.yview)
        self.site_list.config(yscrollcommand=sb.set)
        self.site_list.pack(side="left", fill="x", expand=True)
        sb.pack(side="right", fill="y")
        self.site_list.bind("<<ListboxSelect>>", self.on_site_select)

        ttk.Label(left, text="② Open a file (double-click)", style="Head.TLabel").pack(anchor="w", padx=10, pady=(8, 4))
        tools = ttk.Frame(left)
        tools.pack(fill="x", padx=10, pady=(0, 2))
        for i, (txt, cmd) in enumerate((("⬆ Upload", self.upload_files), ("📂 Folder", self.upload_folder),
                                        ("⬇ Download", self.download_selected),
                                        ("🗜 Zip here", self.zip_selected), ("📦 Unzip", self.extract_zip),
                                        ("🗑 Delete", self.delete_item))):
            ttk.Button(tools, text=txt, style="Small.TButton", command=cmd).grid(
                row=i // 3, column=i % 3, sticky="ew", padx=2, pady=2)
        for c in range(3):
            tools.columnconfigure(c, weight=1, uniform="t")
        ttk.Label(left, text="Ctrl / Shift + click selects several items.\nDownload: a file is saved as is; a folder or "
                             "several items are saved as one .zip.  Zip here = make a .zip on the server.",
                  style="Muted.TLabel",
                  wraplength=350, justify="left").pack(anchor="w", padx=12, pady=(0, 6))
        tf = ttk.Frame(left)
        tf.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.tree = ttk.Treeview(tf, show="tree", selectmode="extended")
        tsb = ttk.Scrollbar(tf, command=self.tree.yview)
        self.tree.config(yscrollcommand=tsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        tsb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewOpen>>", lambda e: self.expand_pending())
        self.tree.bind("<Double-1>", self.on_tree_double)
        self.tree.bind("<Button-3>", self.on_tree_menu)

        self.menu = tk.Menu(self, tearoff=0, font=self.ui_font)
        for label, cmd in (("📄  New file", self.new_file), ("📁  New folder", self.new_folder),
                           ("⬆  Upload files here", self.upload_files), ("📂  Upload a folder here", self.upload_folder),
                           (None, None),
                           ("🗜  Zip selected (on the server)", self.zip_selected),
                           ("⬇  Download (file, or ZIP for folders)", self.download_selected),
                           ("📦  Extract this ZIP", self.extract_zip), (None, None),
                           ("✏  Rename", self.rename_item),
                           ("🗑  Delete selected", self.delete_item), (None, None), ("↻  Refresh", self.refresh_selected)):
            if label:
                self.menu.add_command(label=label, command=cmd)
            else:
                self.menu.add_separator()

        right = ttk.Frame(main)
        right.pack(side="left", fill="both", expand=True)
        bar = ttk.Frame(right)
        bar.pack(fill="x", padx=6, pady=8)
        ttk.Button(bar, text="💾  Save   Ctrl+S", style="Accent.TButton", command=self.save_current).pack(side="left")
        ttk.Button(bar, text="🔍  Find   Ctrl+F", command=self.find_text).pack(side="left", padx=6)
        ttk.Button(bar, text="✖  Close tab", command=self.close_current).pack(side="left")
        self.lbl_pos = ttk.Label(bar, text="", style="Path.TLabel")
        self.lbl_pos.pack(side="left", padx=10)
        holder = tk.Frame(right, bg=self.T["ed_bg"])
        holder.pack(fill="both", expand=True)
        self.nb = ttk.Notebook(holder)
        self.nb.pack(fill="both", expand=True)
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.update_pos())
        self.welcome = tk.Label(holder, bg=self.T["ed_bg"], fg=self.T["muted"], font=(self.ui_font[0], 13),
                                justify="center", text="👈  Choose a site on the left,\nthen double-click a file to edit it.")
        self.update_welcome()

    def update_welcome(self):
        if self.tabs:
            self.welcome.place_forget()
        else:
            self.welcome.place(relx=0.5, rely=0.45, anchor="center")
            self.welcome.lift()

    def load_sites(self, then=None):
        self.set_status("Looking for sites...")
        self.update_idletasks()

        def fn():
            sites = {}
            out, _e, _r = self.run_priv("ls -d /var/www/*/data/www/*/ 2>/dev/null")  # FASTPANEL layout
            for line in out.splitlines():
                p = line.strip().rstrip("/")
                if p:
                    parts = p.split("/")
                    sites[f"{parts[-1]}    ·  {parts[3] if len(parts) > 3 else ''}"] = p
            if not sites:
                out, _e, _r = self.run_priv("ls -d /var/www/*/ /home/*/public_html /home/*/domains/*/public_html "
                                            "2>/dev/null")
                for line in out.splitlines():
                    p = line.strip().rstrip("/")
                    if p:
                        sites[p] = p
            return sites

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            self.sites = res
            self.fill_site_list()
            self.set_status(f"Found {len(res)} sites", "ok" if res else "muted")
            if then:
                then()

        self.bg(fn, done)

    def fill_site_list(self):
        q = self.v_filter.get().strip().lower()
        self.site_list.delete(0, "end")
        shown = 0
        for name in sorted(self.sites):
            if q in name.lower():
                self.site_list.insert("end", name)
                shown += 1
        self.lbl_count.config(text=f"{shown} of {len(self.sites)} sites")

    def add_manual_site(self):
        p = self.ask("Custom path", "Folder path on the server:", "/var/www/")
        if p and p.strip():
            p = p.strip().rstrip("/") or "/"
            self.sites[p] = p
            self.fill_site_list()
            self.open_site(p)

    def create_website(self):
        if not (self.is_root or self.has_sudo):
            messagebox.showerror(
                "Add website",
                "Reconnect as root or as a user with sudo privileges to create a website account.",
            )
            return

        ru = self.language == "ru"
        result = self.form(
            "Добавить сайт" if ru else "Add website",
            [
                ("domain", "Существующий домен" if ru else "Existing domain", "", "text"),
                ("username", "Имя Linux-пользователя" if ru else "Linux username", "", "text"),
            ],
            ok_text="Создать сайт" if ru else "Create website",
            note=(
                "Домен должен быть зарегистрирован заранее; DNS настраивается вручную. Создаётся "
                "Linux-пользователь с /bin/bash (home: /var/www/<user>/data) и базовая статическая конфигурация Nginx. "
                "PHP, база данных и SSL этим действием не создаются."
                if ru else
                "The domain must already be registered; configure its DNS manually. Creates a Linux "
                "account with /bin/bash (home: /var/www/<user>/data) and a basic static Nginx site. PHP, database and SSL are "
                "not created by this action."
            ),
        )
        if not result:
            return

        try:
            domain, username = validate_site_identity(result["domain"], result["username"])
            script = build_site_setup_script(domain, username)
        except SiteSetupError as error:
            messagebox.showerror("Invalid website", str(error))
            return

        command = "sh -c " + shlex.quote(script)
        self.do_cmd(
            command,
            f"Website {domain} created for {username}",
            then=self.load_sites,
            timeout=90,
            busy=f"Creating website {domain}...",
        )

    def delete_website(self):
        sel = self.site_list.curselection()
        if not sel:
            messagebox.showinfo("Delete website", "Choose a site in the list first.")
            return
        path = self.sites[self.site_list.get(sel[0])]
        parts = path.strip("/").split("/")
        # Panelless layout: /var/www/<user>/data/www/<domain>
        if len(parts) != 6 or parts[:2] != ["var", "www"] or parts[3:5] != ["data", "www"]:
            messagebox.showerror("Delete website", "Only websites created with \"Add website\" can be deleted here.")
            return
        username, domain = parts[2], parts[5]
        try:
            domain, username = validate_site_identity(domain, username)
        except SiteSetupError as error:
            messagebox.showerror("Delete website", str(error))
            return
        if not (self.is_root or self.has_sudo):
            messagebox.showerror("Delete website", "Reconnect as root or as a user with sudo privileges.")
            return
        r = self.form("Delete website",
                      [("user", f"Also delete the Linux user '{username}' and its home folder", True, "check")],
                      ok_text="Continue", danger=True,
                      note=f"Removes the Nginx site for {domain} and deletes all files in {path}.")
        if not r:
            return
        if not self.confirm_typed("Confirm deletion", "This cannot be undone.", domain):
            return
        script = build_site_delete_script(domain, username, delete_user=bool(r["user"]))
        if self.site_root == path:
            self.site_root = None
            self.tree.delete(*self.tree.get_children())
        self.do_cmd("sh -c " + shlex.quote(script), f"Website {domain} deleted",
                    then=self.load_sites, timeout=90, busy=f"Deleting website {domain}...")

    def on_site_select(self, _e=None):
        sel = self.site_list.curselection()
        if sel:
            self.open_site(self.sites[self.site_list.get(sel[0])])

    def open_site(self, path):
        self.site_root = path
        self.tree.delete(*self.tree.get_children())
        self.types = {path: "d"}
        self.tree.insert("", "end", iid=path, text="📂 " + (site_short_name(path) or path), tags=("dir",))
        self.tree.insert(path, "end", iid=path + DUMMY, text="...")
        self.tree.item(path, open=True)
        self.load_children(path)
        self.set_status(f"Current site: {path}")

    def load_children(self, parent):
        for c in self.tree.get_children(parent):
            self.tree.delete(c)
        try:
            items = self.sftp.listdir_attr(parent)
        except Exception as e:
            hint = ("" if self.elevated else "\n\nYou are not root and have no passwordless sudo, so this "
                    "folder is closed to you. Log in as root (or enable NOPASSWD sudo).")
            messagebox.showerror("Error", f"Cannot read {parent}\n{e}{hint}")
            return
        items.sort(key=lambda a: (not st.S_ISDIR(a.st_mode), a.filename.lower()))
        for a in items:
            p = posixpath.join(parent, a.filename)
            if st.S_ISDIR(a.st_mode):
                self.types[p] = "d"
                self.tree.insert(parent, "end", iid=p, text="📁 " + a.filename, tags=("dir",))
                self.tree.insert(p, "end", iid=p + DUMMY, text="...")
            else:
                self.types[p] = "f"
                kind = media_kind(a.filename)
                icon = "🖼" if kind == "image" else "🎞" if kind == "video" else "📄"
                self.tree.insert(parent, "end", iid=p, text=icon + " " + a.filename, tags=("file",))

    def expand_pending(self):
        iid = self.tree.focus()
        if iid:
            kids = self.tree.get_children(iid)
            if len(kids) == 1 and kids[0].endswith(DUMMY):
                self.load_children(iid)

    def on_tree_double(self, _e=None):
        iid = self.tree.focus()
        if iid and self.types.get(iid) == "f":
            self.open_file(iid)

    def on_tree_menu(self, event):
        iid = self.tree.identify_row(event.y)
        if iid:
            if iid not in self.tree.selection():
                self.tree.selection_set(iid)
            self.tree.focus(iid)
        self.menu.tk_popup(event.x_root, event.y_root)

    def selected(self):
        return self.tree.focus() or self.site_root

    def selected_dir(self):
        iid = self.selected()
        if not iid:
            return None
        return iid if self.types.get(iid) == "d" else posixpath.dirname(iid)

    def refresh_dir(self, d):
        if d in self.types and self.tree.exists(d):
            self.load_children(d)
            self.tree.item(d, open=True)

    def refresh_selected(self):
        d = self.selected_dir()
        if d:
            self.refresh_dir(d)

    def chown_like(self, path, ref):
        try:
            s = self.sftp.stat(ref)
            self.sftp.chown(path, s.st_uid, s.st_gid)
        except Exception:
            pass

    def new_file(self):
        d = self.selected_dir()
        if not d:
            return
        name = self.ask("New file", f"File name (inside {d}):")
        if not name or not name.strip():
            return
        p = posixpath.join(d, name.strip())
        try:
            self.sftp.open(p, "wb").close()
            self.chown_like(p, d)
        except Exception as e:
            messagebox.showerror("Error", str(e))
            return
        self.refresh_dir(d)
        self.open_file(p)

    def new_folder(self):
        d = self.selected_dir()
        if not d:
            return
        name = self.ask("New folder", f"Folder name (inside {d}):")
        if not name or not name.strip():
            return
        p = posixpath.join(d, name.strip())
        try:
            self.sftp.mkdir(p)
            self.chown_like(p, d)
        except Exception as e:
            messagebox.showerror("Error", str(e))
            return
        self.refresh_dir(d)

    # ------------------------------------------- upload / zip / extract
    def sel_paths(self):
        return [i for i in self.tree.selection() if not i.endswith(DUMMY)]

    @staticmethod
    def human_size(n):
        for unit in ("B", "KB", "MB", "GB"):
            if n < 1024 or unit == "GB":
                return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
            n /= 1024

    def upload_files(self):
        d = self.selected_dir()
        if not d:
            messagebox.showinfo("Upload", "Choose a site first.")
            return
        files = filedialog.askopenfilenames(title=f"Choose files to upload to {d}")
        if files:
            self.start_upload([(f, posixpath.join(d, os.path.basename(f))) for f in files], [], d)

    def upload_folder(self):
        d = self.selected_dir()
        if not d:
            messagebox.showinfo("Upload", "Choose a site first.")
            return
        src = filedialog.askdirectory(title=f"Choose a folder to upload to {d}")
        if not src:
            return
        r = self.form("Upload folder", [("skip", "Skip .git, node_modules and __pycache__ folders", True, "check")],
                      ok_text="Continue", note=f"Folder: {src}")
        if not r:
            return
        skip_dirs = {".git", "node_modules", "__pycache__"} if r["skip"] else set()
        base = os.path.basename(src.rstrip("/\\")) or "upload"
        dirs, items = [], []
        for root, dnames, fnames in os.walk(src):
            dnames[:] = [x for x in dnames if x not in skip_dirs]
            rel = os.path.relpath(root, src)
            rdir = posixpath.join(d, base) if rel == "." else posixpath.join(d, base, *rel.split(os.sep))
            dirs.append(rdir)
            for fn in fnames:
                items.append((os.path.join(root, fn), posixpath.join(rdir, fn)))
        self.start_upload(items, dirs, d)

    def upload_here(self):
        self.upload_files()

    def start_upload(self, items, dirs, target):
        if getattr(self, "upload_busy", False):
            messagebox.showinfo("Upload", "An upload is already running.")
            return
        total = 0
        for src, _dst in items:
            try:
                total += os.path.getsize(src)
            except OSError:
                pass
        r = self.form("Upload", [("mode", "If a file already exists", "Overwrite", "choice", ["Overwrite", "Skip"])],
                      ok_text="Start upload", note=f"{len(items)} file(s), {self.human_size(total)}  →  {target}")
        if not r:
            return
        skip = r["mode"] == "Skip"
        self.upload_busy = True
        last = [0.0]
        n = len(items)

        def fn():
            errors, skipped = [], 0
            for dpath in dirs:
                try:
                    self.sftp.mkdir(dpath)
                    self.chown_like(dpath, posixpath.dirname(dpath))
                except IOError:
                    pass
            for i, (src, dst) in enumerate(items, 1):
                try:
                    if skip:
                        try:
                            self.sftp.stat(dst)
                            skipped += 1
                            continue
                        except IOError:
                            pass

                    def cb(sent, size, i=i, name=os.path.basename(src)):
                        now = time.time()
                        if now - last[0] > 0.2 or sent >= size:
                            last[0] = now
                            pct = sent * 100 // max(size, 1)
                            self.post(lambda: self.set_status(f"Uploading {i}/{n}: {name}  {pct}%"))

                    self.sftp.put(src, dst, callback=cb)
                    self.chown_like(dst, posixpath.dirname(dst))
                except Exception as e:
                    errors.append(f"{posixpath.basename(dst)}: {e}")
            return n - skipped - len(errors), skipped, errors

        def done(res, err):
            self.upload_busy = False
            if err:
                self.set_status(f"✖ Upload failed: {err}", "err")
                messagebox.showerror("Upload failed", str(err))
                return
            ok, skipped, errors = res
            msg = f"✓ Uploaded {ok} file(s)" + (f", skipped {skipped}" if skipped else "")
            self.set_status(msg + (f", {len(errors)} failed" if errors else ""), "warn" if errors else "ok")
            self.refresh_dir(target)
            if errors:
                messagebox.showwarning("Some files failed", "\n".join(errors[:8]) +
                                       ("" if self.elevated else "\n\nTip: you may not have write permission here "
                                                                 "(log in as root or enable passwordless sudo)."))

        self.bg(fn, done, f"Uploading {n} file(s)...")

    # ---- zip
    def zip_command(self, parent, rel, out):
        q = shlex.quote
        items = " ".join(q("./" + r) for r in rel)
        return (f"cd {q(parent)} && rm -f {q(out)} && "
                f"if command -v zip >/dev/null 2>&1; then zip -r -q -y {q(out)} {items}; "
                f"else python3 -c {q(PY_ZIP)} {q(out)} {items}; fi && "
                f"chmod 644 {q(out)} && (chown --reference={q(parent)} {q(out)} 2>/dev/null || true)")

    def zip_targets(self):
        paths = self.sel_paths()
        if not paths:
            messagebox.showinfo("ZIP", "Select one or more files / folders in the tree first\n"
                                       "(Ctrl / Shift + click for several).")
            return None
        parent = posixpath.commonpath([posixpath.dirname(p) for p in paths]) or "/"
        return parent, [posixpath.relpath(p, parent) for p in paths]

    @staticmethod
    def default_zip_name(rel):
        base = posixpath.basename(rel[0]) if len(rel) == 1 else "archive"
        return f"{base}_{time.strftime('%Y%m%d_%H%M')}.zip"

    def zip_selected(self):
        t = self.zip_targets()
        if not t:
            return
        parent, rel = t
        r = self.form("Create ZIP", [("name", "ZIP file name", self.default_zip_name(rel), "text")],
                      ok_text="Create ZIP",
                      note=f"{len(rel)} item(s) will be compressed into a .zip inside:\n{parent}")
        if not r:
            return
        name = r["name"].strip()
        if not name or "/" in name or name.startswith("."):
            messagebox.showerror("ZIP", "Invalid file name.")
            return
        if not name.lower().endswith(".zip"):
            name += ".zip"
        out = posixpath.join(parent, name)
        try:
            self.sftp.stat(out)
            if not messagebox.askyesno("ZIP", f"{name} already exists. Replace it?"):
                return
        except IOError:
            pass
        cmd = self.zip_command(parent, rel, out)

        def fn():
            _o, err, rc = self.run_priv(cmd, timeout=3600)
            if rc != 0:
                raise RuntimeError(err.strip() or f"zip failed (exit code {rc})")
            try:
                return self.sftp.stat(out).st_size
            except IOError:
                return 0

        def done(size, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                messagebox.showerror("ZIP failed", str(err))
                return
            self.set_status(f"✓ Created {name} ({self.human_size(size)}) in {parent}", "ok")
            self.refresh_dir(parent)

        self.bg(fn, done, f"Compressing {len(rel)} item(s) into {name} ...")

    def download_zip(self):
        t = self.zip_targets()
        if not t:
            return
        parent, rel = t
        dest = filedialog.asksaveasfilename(initialfile=self.default_zip_name(rel), defaultextension=".zip",
                                            filetypes=[("ZIP archive", "*.zip")])
        if not dest:
            return
        if self.transfer_cancel_event is not None:
            messagebox.showinfo("Download", "Another download is already running.")
            return
        tmp = "/tmp/.panelless_" + "".join(random.choices(string.ascii_lowercase + string.digits, k=10)) + ".zip"
        cmd = self.zip_command(parent, rel, tmp)
        event = self.begin_transfer(f"Preparing ZIP of {len(rel)} item(s) on the server...")

        def fn():
            _o, err, rc = self.run_priv(cmd, timeout=3600)
            if rc != 0:
                raise RuntimeError(err.strip() or f"zip failed (exit code {rc})")
            try:
                if event.is_set():
                    return 0, 0, [], True
                return self.transfer_files([(tmp, dest)], event)
            finally:
                try:
                    self.run_priv("rm -f " + shlex.quote(tmp))
                except Exception:
                    pass

        def done(res, err):
            if err:
                self.finish_transfer(event, f"Download failed: {err}", "err")
                messagebox.showerror("Download failed", str(err))
                return
            completed, size, errors, cancelled = res
            if cancelled:
                self.finish_transfer(event, "ZIP download cancelled", "warn")
            elif errors or not completed:
                self.finish_transfer(event, "ZIP download failed", "err")
                messagebox.showerror("Download failed", "\n".join(errors) or "No file was downloaded.")
            else:
                self.finish_transfer(event, f"Saved {dest} ({self.human_size(size)})", "ok")

        self.bg(fn, done, f"Preparing ZIP of {len(rel)} item(s) on the server...")

    def extract_zip(self):
        paths = self.sel_paths()
        if len(paths) != 1 or self.types.get(paths[0]) != "f" or not paths[0].lower().endswith(".zip"):
            messagebox.showinfo("Extract", "Select exactly one .zip file in the tree.")
            return
        zpath = paths[0]
        r = self.form("Extract ZIP", [("dest", "Extract into folder", posixpath.dirname(zpath), "text")],
                      ok_text="Extract",
                      note=f"{posixpath.basename(zpath)}\n\nFiles with the same names will be overwritten.")
        if not r:
            return
        dest = r["dest"].strip().rstrip("/") or "/"
        if not PATH_RE.match(dest):
            messagebox.showerror("Extract", "Invalid folder path.")
            return
        q = shlex.quote
        cmd = (f"ZIP={q(zpath)}; DEST={q(dest)}; mkdir -p \"$DEST\" && "
               f"if [ \"$(id -u)\" = 0 ] && command -v runuser >/dev/null 2>&1; then "
               f"AS=\"runuser -u $(stat -c %U \"$DEST\") --\"; else AS=\"\"; fi; "
               f"if command -v unzip >/dev/null 2>&1; then $AS unzip -o -q \"$ZIP\" -d \"$DEST\"; "
               f"else $AS python3 -m zipfile -e \"$ZIP\" \"$DEST\"; fi")

        def fn():
            _o, err, rc = self.run_priv(cmd, timeout=3600)
            if rc not in (0, 1):  # unzip returns 1 for harmless warnings
                raise RuntimeError(err.strip() or f"extract failed (exit code {rc})")
            return rc

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                messagebox.showerror("Extract failed", str(err))
                return
            self.set_status(f"✓ Extracted {posixpath.basename(zpath)} into {dest}", "ok")
            self.refresh_dir(dest)

        self.bg(fn, done, f"Extracting {posixpath.basename(zpath)} ...")

    def rename_item(self):
        iid = self.tree.focus()
        if not iid or iid == self.site_root:
            return
        new = self.ask("Rename", "New name:", posixpath.basename(iid))
        if not new or not new.strip() or new.strip() == posixpath.basename(iid):
            return
        try:
            self.sftp.rename(iid, posixpath.join(posixpath.dirname(iid), new.strip()))
        except Exception as e:
            messagebox.showerror("Error", str(e))
            return
        self.refresh_dir(posixpath.dirname(iid))

    def download_item(self):
        self.download_selected()

    @staticmethod
    def unique_local(path):
        if not os.path.exists(path):
            return path
        base, ext = os.path.splitext(path)
        i = 1
        while os.path.exists(f"{base} ({i}){ext}"):
            i += 1
        return f"{base} ({i}){ext}"

    def download_selected(self):
        """File -> saved as is. Several files -> saved into a chosen folder. Folder / mixed -> one ZIP."""
        paths = self.sel_paths()
        if not paths:
            messagebox.showinfo("Download", "Select a file (or several files / a folder) in the tree first.")
            return
        if any(self.types.get(p) != "f" for p in paths):
            self.download_zip()  # folders can only travel as a ZIP
            return
        if getattr(self, "download_busy", False):
            messagebox.showinfo("Download", "A download is already running.")
            return
        if self.transfer_cancel_event is not None:
            messagebox.showinfo("Download", "Another download is already running.")
            return
        if len(paths) == 1:
            dest = filedialog.asksaveasfilename(initialfile=posixpath.basename(paths[0]))
            if not dest:
                return
            jobs = [(paths[0], dest)]
        else:
            folder = filedialog.askdirectory(title=f"Save {len(paths)} files into...")
            if not folder:
                return
            jobs = [(p, self.unique_local(os.path.join(folder, posixpath.basename(p)))) for p in paths]
        self.download_busy = True
        n = len(jobs)
        event = self.begin_transfer(f"Downloading {n} file(s)...")

        def fn():
            return self.transfer_files(jobs, event)

        def done(res, err):
            self.download_busy = False
            if err:
                self.finish_transfer(event, f"Download failed: {err}", "err")
                self.set_status(f"✖ Download failed: {err}", "err")
                messagebox.showerror("Download failed", str(err))
                return
            ok, total, errors, cancelled = res
            where = jobs[0][1] if n == 1 else os.path.dirname(jobs[0][1])
            msg = (f"Download cancelled after {ok}/{n} file(s)" if cancelled else
                   f"Downloaded {ok} file(s) ({self.human_size(total)}) to {where}"
                   + (f"  -  {len(errors)} failed" if errors else ""))
            self.finish_transfer(event, msg, "warn" if errors or cancelled else "ok")
            if errors:
                messagebox.showwarning("Some downloads failed", "\n".join(errors[:8]) +
                                       ("" if self.elevated else "\n\nTip: you may not have read permission "
                                                                 "(log in as root or enable passwordless sudo)."))

        self.bg(fn, done, f"Downloading {n} file(s)...")

    def delete_item(self):
        paths = [p for p in self.sel_paths() if p != self.site_root and p.count("/") >= 4]
        if not paths:
            messagebox.showinfo("Delete", "Select the file(s) / folder(s) to delete.\n"
                                          "(The site root and folders close to / can't be deleted here.)")
            return
        shown = "\n".join(paths[:6]) + (f"\n... and {len(paths) - 6} more" if len(paths) > 6 else "")
        if not messagebox.askyesno("Confirm delete", f"Permanently delete {len(paths)} item(s)?\n\n{shown}",
                                   icon="warning"):
            return
        try:
            _o, err, rc = self.run_priv("rm -rf -- " + " ".join(shlex.quote(p) for p in paths))
            if rc != 0:
                raise RuntimeError(err.strip() or "delete failed")
            for p in paths:
                for tab in [t for t in self.tabs if t == p or t.startswith(p + "/")]:
                    self.force_close(tab)
        except Exception as e:
            messagebox.showerror("Error", str(e))
        else:
            for media_path in list(self.media_windows):
                if any(media_path == path or media_path.startswith(path.rstrip("/") + "/")
                       for path in paths):
                    self.close_media_viewer(media_path)
        for d in {posixpath.dirname(p) for p in paths}:
            self.refresh_dir(d)

    # ---------------------------------------------------------------- editor
    def tab_title(self, path, dirty=False):
        site = site_short_name(path)
        name = posixpath.basename(path)
        return ("● " if dirty else "") + (f"{name}  ·  {site}" if site else name)

    def style_editor(self, info):
        T = self.T
        t, ln = info["text"], info["ln"]
        info["frame"].config(bg=T["ed_bg"])
        t.config(bg=T["ed_bg"], fg=T["ed_fg"], insertbackground=T["ed_fg"], selectbackground=T["sel"],
                 selectforeground=T["ed_fg"], inactiveselectbackground=T["sel"])
        ln.config(bg=T["ln_bg"], fg=T["ln_fg"])
        t.tag_config("curline", background=T["cur"])
        t.tag_config("found", background=T["found_bg"], foreground=T["found_fg"])
        for k in SYN_KINDS:
            t.tag_config("syn_" + k, foreground=T["syn_" + k])
        t.tag_lower("curline")
        t.tag_raise("found")
        t.tag_raise("sel")

    def media_text(self, english, russian):
        return russian if self.language == "ru" else english

    def open_media(self, path):
        kind = media_kind(path)
        if not kind:
            self.open_file(path)
            return
        if Image is None or (kind == "video" and imageio_ffmpeg is None):
            messagebox.showerror(
                self.media_text("Media preview unavailable", "Просмотр медиафайлов недоступен"),
                self.media_text("Install the missing packages:  pip install pillow imageio-ffmpeg",
                                "Установите недостающие пакеты:  pip install pillow imageio-ffmpeg"))
            return
        key = posixpath.normpath(path)
        existing = self.media_windows.get(key)
        if existing and existing["window"].winfo_exists():
            existing["window"].deiconify()
            existing["window"].lift()
            existing["window"].focus_force()
            return
        try:
            size = self.sftp.stat(path).st_size
        except Exception as error:
            messagebox.showerror(self.media_text("Media preview failed", "Ошибка просмотра медиафайла"),
                                 str(error))
            return
        if size > MEDIA_SIZE_CONFIRM_BYTES and not messagebox.askyesno(
                self.media_text("Large media file", "Большой медиафайл"),
                self.media_text(
                    f"This file is {self.human_size(size)} and must be downloaded temporarily to preview. Continue?",
                    f"Размер файла — {self.human_size(size)}. Для просмотра его нужно временно скачать. Продолжить?")):
            return

        window = tk.Toplevel(self)
        window.title(posixpath.basename(path))
        window.geometry("900x650")
        window.minsize(480, 320)
        header = ttk.Frame(window, padding=(10, 8))
        header.pack(fill="x")
        ttk.Label(header, text=posixpath.basename(path), style="Head.TLabel").pack(side="left")
        ttk.Button(header, text=self.media_text("✖ Close", "✖ Закрыть"),
                   command=lambda p=key: self.close_media_viewer(p)).pack(side="right")

        controls = ttk.Frame(window, padding=(10, 0, 10, 6))
        play_button = ttk.Button(
            controls, text=self.media_text("▶ Play", "▶ Воспроизвести"),
            command=lambda p=key: self.toggle_media_video(p), state="disabled")
        if kind == "video":
            controls.pack(fill="x")
            play_button.pack(side="left")
        preview = tk.Label(window, bg="black" if kind == "video" else self.T["ed_bg"],
                           bd=0, highlightthickness=0)
        preview.pack(fill="both", expand=True, padx=8, pady=4)
        status = ttk.Label(window, text=self.media_text("Loading media...", "Загрузка медиафайла..."),
                           style="Muted.TLabel")
        status.pack(anchor="w", padx=12, pady=(2, 8))

        cancel_event = threading.Event()
        token = object()
        self.media_windows[key] = {
            "window": window, "preview": preview, "status": status, "kind": kind,
            "play_button": play_button, "playing": False, "after_id": None,
            "reader": None, "image": None, "photo": None, "temp_path": None,
            "cancel_event": cancel_event, "token": token,
        }
        preview.bind("<Configure>", lambda _event, p=key: self.render_media(p))
        window.protocol("WM_DELETE_WINDOW", lambda p=key: self.close_media_viewer(p))

        extension = posixpath.splitext(path)[1]

        def load():
            descriptor, temp_path = tempfile.mkstemp(prefix="panelless-media-", suffix=extension)
            try:
                cancelled = False
                with os.fdopen(descriptor, "wb") as target, self.sftp.open(path, "rb") as source:
                    while True:
                        if cancel_event.is_set():
                            cancelled = True
                            break
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        target.write(chunk)
                if cancelled or cancel_event.is_set():
                    try:
                        os.remove(temp_path)
                    except FileNotFoundError:
                        pass
                    return {"cancelled": True}
                if kind == "image":
                    with Image.open(temp_path) as source:
                        image = ImageOps.exif_transpose(source)
                        image.load()
                        image = image.copy()
                    os.remove(temp_path)
                    return {"kind": "image", "image": image}

                reader = imageio_ffmpeg.read_frames(temp_path, pix_fmt="rgb24")
                try:
                    metadata = next(reader)
                    width, height = metadata["size"]
                    frame = Image.frombytes("RGB", (width, height), next(reader))
                except Exception:
                    reader.close()
                    raise
                try:
                    fps = float(metadata.get("fps", 24))
                except (TypeError, ValueError):
                    fps = 24
                if not math.isfinite(fps) or fps <= 0:
                    fps = 24
                duration = metadata.get("duration")
                try:
                    duration = float(duration)
                except (TypeError, ValueError):
                    duration = 0
                if not math.isfinite(duration) or duration < 0:
                    duration = 0
                if cancel_event.is_set():
                    reader.close()
                    try:
                        os.remove(temp_path)
                    except FileNotFoundError:
                        pass
                    return {"cancelled": True}
                return {"kind": "video", "reader": reader, "frame": frame,
                        "video_size": (width, height), "fps": fps,
                        "duration": duration, "temp_path": temp_path}
            except Exception:
                try:
                    os.remove(temp_path)
                except FileNotFoundError:
                    pass
                raise

        self.bg(load, lambda result, error: self.media_loaded(key, token, result, error))

    def media_loaded(self, key, token, result, error):
        state = self.media_windows.get(key)
        if not state or state["token"] is not token:
            self.dispose_media_result(result)
            return
        if error:
            state["status"].config(text=self.media_text("Could not open media.", "Не удалось открыть медиафайл."))
            messagebox.showerror(self.media_text("Media preview failed", "Ошибка просмотра медиафайла"),
                                 str(error), parent=state["window"])
            return
        if result.get("cancelled"):
            self.dispose_media_result(result)
            return
        if result["kind"] == "image":
            state["image"] = result["image"]
            state["status"].config(text=f"{state['image'].width} × {state['image'].height}")
        else:
            state["reader"] = result["reader"]
            state["temp_path"] = result["temp_path"]
            state["image"] = result["frame"]
            state["video_size"] = result["video_size"]
            state["fps"] = result["fps"]
            state["duration"] = result["duration"]
            state["play_button"].config(state="normal")
            duration = f" · {result['duration']:.1f} s" if result["duration"] else ""
            state["status"].config(text=self.media_text(f"Video{duration} · no audio",
                                                        f"Видео{duration} · без звука"))
        self.render_media(key)

    def dispose_media_result(self, result):
        if not result:
            return
        reader = result.get("reader")
        if reader:
            try:
                reader.close()
            except Exception as error:
                self.set_status(f"Could not close media decoder: {error}", "err")
        temp_path = result.get("temp_path")
        if temp_path:
            self.remove_media_temp(temp_path)

    def remove_media_temp(self, path):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as error:
            self.set_status(f"Could not remove temporary media file: {error}", "err")

    def render_media(self, key):
        state = self.media_windows.get(key)
        if not state or state["image"] is None:
            return
        width = max(1, state["preview"].winfo_width() - 12)
        height = max(1, state["preview"].winfo_height() - 12)
        image = state["image"].copy()
        image.thumbnail((width, height), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(image)
        state["preview"].config(image=photo)
        state["photo"] = photo

    def toggle_media_video(self, key):
        state = self.media_windows.get(key)
        if not state or state["kind"] != "video" or not state["reader"]:
            return
        state["playing"] = not state["playing"]
        if state["playing"]:
            state["play_button"].config(text=self.media_text("❚❚ Pause", "❚❚ Пауза"))
            self.media_video_tick(key)
        else:
            state["play_button"].config(text=self.media_text("▶ Play", "▶ Воспроизвести"))
            if state["after_id"]:
                self.after_cancel(state["after_id"])
                state["after_id"] = None

    def media_video_tick(self, key):
        state = self.media_windows.get(key)
        if not state or not state["playing"]:
            return
        try:
            state["image"] = Image.frombytes("RGB", state["video_size"], next(state["reader"]))
        except (IndexError, StopIteration):
            state["playing"] = False
            state["play_button"].config(text=self.media_text("▶ Play", "▶ Воспроизвести"))
            state["status"].config(text=self.media_text("Video ended.", "Видео завершено."))
            return
        except Exception as error:
            state["playing"] = False
            state["play_button"].config(text=self.media_text("▶ Play", "▶ Воспроизвести"))
            state["status"].config(text=f"{self.media_text('Playback failed', 'Ошибка воспроизведения')}: {error}")
            self.set_status(f"Media playback failed: {error}", "err")
            return
        self.render_media(key)
        delay = max(1, round(1000 / state["fps"]))
        state["after_id"] = self.after(delay, lambda p=key: self.media_video_tick(p))

    def close_media_viewer(self, key):
        state = self.media_windows.pop(key, None)
        if not state:
            return
        state["cancel_event"].set()
        if state["after_id"]:
            self.after_cancel(state["after_id"])
        if state["reader"]:
            try:
                state["reader"].close()
            except Exception as error:
                self.set_status(f"Could not close media decoder: {error}", "err")
        if state["temp_path"]:
            self.remove_media_temp(state["temp_path"])
        state["window"].destroy()

    def open_file(self, path):
        if media_kind(path):
            self.open_media(path)
            return
        if path in self.tabs:
            self.nb.select(self.tabs[path]["frame"])
            return
        try:
            size = self.sftp.stat(path).st_size
            if size > MAX_OPEN_BYTES and not messagebox.askyesno("Large file", f"This file is {size // 1024} KB. Open anyway?"):
                return
            with self.sftp.open(path, "rb") as f:
                data = f.read()
        except Exception as e:
            messagebox.showerror("Error", f"Cannot open the file\n{e}")
            return
        if b"\x00" in data[:8192]:
            messagebox.showwarning("Binary file", "This looks like a binary file (image/archive...). Use Download instead.")
            return
        try:
            txt, enc = data.decode("utf-8"), "utf-8"
        except UnicodeDecodeError:
            txt, enc = data.decode("latin-1"), "latin-1"
        crlf = "\r\n" in txt
        txt = txt.replace("\r\n", "\n")

        frame = tk.Frame(self.nb, bg=self.T["ed_bg"])
        ln = tk.Text(frame, width=4, padx=8, pady=4, takefocus=0, bd=0, highlightthickness=0, state="disabled",
                     cursor="arrow", font=self.efont, wrap="none")
        ln.tag_config("r", justify="right")
        text = tk.Text(frame, undo=True, wrap="none", font=self.efont, bd=0, highlightthickness=0, padx=10, pady=4,
                       tabs=("1.2c",))
        ys = ttk.Scrollbar(frame, orient="vertical")
        xs = ttk.Scrollbar(frame, orient="horizontal", command=text.xview)

        def on_yscroll(first, last):
            ys.set(first, last)
            ln.yview_moveto(first)

        def yview(*a):
            text.yview(*a)
            ln.yview(*a)

        ys.config(command=yview)
        text.config(yscrollcommand=on_yscroll, xscrollcommand=xs.set)
        ln.pack(side="left", fill="y")
        ys.pack(side="right", fill="y")
        xs.pack(side="bottom", fill="x")
        text.pack(side="left", fill="both", expand=True)

        fname = posixpath.basename(path).lower()
        ext = fname.rsplit(".", 1)[-1] if "." in fname else fname
        info = {"frame": frame, "text": text, "ln": ln, "crlf": crlf, "enc": enc, "dirty": False,
                "backed_up": False, "regex": build_syntax(ext) if ext in SYNTAX_EXT else None,
                "nlines": 0, "hl_job": None}
        self.tabs[path] = info
        self.style_editor(info)
        text.insert("1.0", txt)
        text.edit_reset()
        text.edit_modified(False)
        self.update_lines(info)
        self.highlight(path)

        text.bind("<<Modified>>", lambda e, p=path: self.on_modified(p))
        for ev in ("<KeyRelease>", "<ButtonRelease-1>"):
            text.bind(ev, lambda e, p=path: self.update_cursor(p))
        text.bind("<Control-MouseWheel>", lambda e: (self.change_font(1 if e.delta > 0 else -1), "break")[1])
        ln.bind("<MouseWheel>", lambda e: text.yview_scroll(int(-e.delta / 120), "units") or "break")

        self.nb.add(frame, text=self.tab_title(path))
        self.nb.select(frame)
        self.update_welcome()
        self.update_cursor(path)
        text.focus_set()
        self.set_status(f"Opened {path}")

    def update_lines(self, info):
        t, ln = info["text"], info["ln"]
        n = int(t.index("end-1c").split(".")[0])
        if n == info["nlines"]:
            return
        info["nlines"] = n
        ln.config(state="normal", width=max(3, len(str(n))) + 1)
        ln.delete("1.0", "end")
        ln.insert("1.0", "\n".join(str(i) for i in range(1, n + 1)))
        ln.tag_add("r", "1.0", "end")
        ln.config(state="disabled")
        ln.yview_moveto(t.yview()[0])

    def highlight(self, path):
        info = self.tabs.get(path)
        if not info or not info["regex"]:
            return
        info["hl_job"] = None
        t = info["text"]
        content = t.get("1.0", "end-1c")
        for k in SYN_KINDS:
            t.tag_remove("syn_" + k, "1.0", "end")
        if len(content) > MAX_HIGHLIGHT_CHARS:
            return
        starts = [0] + [m.end() for m in re.finditer("\n", content)]
        for m in info["regex"].finditer(content):
            t.tag_add("syn_" + m.lastgroup, offset_to_index(starts, m.start()), offset_to_index(starts, m.end()))

    def on_modified(self, path):
        info = self.tabs.get(path)
        if not info:
            return
        t = info["text"]
        if not t.edit_modified():
            return
        t.edit_modified(False)
        if not info["dirty"]:
            info["dirty"] = True
            self.nb.tab(info["frame"], text=self.tab_title(path, True))
        self.update_lines(info)
        if info["hl_job"]:
            self.after_cancel(info["hl_job"])
        info["hl_job"] = self.after(350, lambda: self.highlight(path))

    def update_cursor(self, path):
        info = self.tabs.get(path)
        if not info:
            return
        t = info["text"]
        t.tag_remove("curline", "1.0", "end")
        t.tag_add("curline", "insert linestart", "insert lineend+1c")
        self.update_pos()

    def path_of_current(self):
        cur = self.nb.select()
        for p, info in self.tabs.items():
            if str(info["frame"]) == str(cur):
                return p
        return None

    def update_pos(self):
        p = self.path_of_current()
        if p:
            line, col = self.tabs[p]["text"].index("insert").split(".")
            self.lbl_pos.config(text=f"{p}    •    Ln {line}, Col {int(col) + 1}")
        else:
            self.lbl_pos.config(text="")

    def backup_remote(self, path, info):
        """Backup outside the web root, so it can never be downloaded publicly."""
        if info["backed_up"]:
            return
        try:
            home = self.sftp.normalize(".")
            bdir = posixpath.join(home, "panelless_backups")
            try:
                self.sftp.mkdir(bdir)
            except IOError:
                pass
            name = time.strftime("%Y%m%d_%H%M%S_") + path.strip("/").replace("/", "__")
            with self.sftp.open(path, "rb") as src, self.sftp.open(posixpath.join(bdir, name), "wb") as dst:
                dst.write(src.read())
            info["backed_up"] = True
        except Exception:
            pass

    def save_current(self):
        p = self.path_of_current()
        if not p:
            return
        info = self.tabs[p]
        text = info["text"].get("1.0", "end-1c")
        if info["crlf"]:
            text = text.replace("\n", "\r\n")
        try:
            self.backup_remote(p, info)
            with self.sftp.open(p, "wb") as f:
                f.write(text.encode(info["enc"], "replace"))
        except Exception as e:
            messagebox.showerror("Save failed", str(e))
            self.set_status(f"Save failed: {e}", "err")
            return
        info["dirty"] = False
        self.nb.tab(info["frame"], text=self.tab_title(p))
        self.set_status(f"✓ Saved {p}   ({time.strftime('%H:%M:%S')})", "ok")

    def force_close(self, path):
        info = self.tabs.pop(path, None)
        if info:
            if info["hl_job"]:
                self.after_cancel(info["hl_job"])
            self.nb.forget(info["frame"])
            info["frame"].destroy()
        self.update_welcome()

    def close_current(self):
        p = self.path_of_current()
        if not p:
            return
        if self.tabs[p]["dirty"]:
            ans = messagebox.askyesnocancel("Unsaved changes", "Save before closing?")
            if ans is None:
                return
            if ans:
                self.save_current()
        self.force_close(p)
        self.update_pos()

    def find_text(self):
        p = self.path_of_current()
        if not p:
            return
        t = self.tabs[p]["text"]
        q = self.ask("Find", "Search for:", getattr(self, "last_q", ""))
        if not q:
            return
        self.last_q = q
        t.tag_remove("found", "1.0", "end")
        pos = (t.search(q, t.index("insert +1c"), stopindex="end", nocase=True)
               or t.search(q, "1.0", stopindex="end", nocase=True))
        if not pos:
            self.set_status("No matches", "err")
            return
        t.tag_add("found", pos, f"{pos}+{len(q)}c")
        t.mark_set("insert", pos)
        t.see(pos)
        t.focus_set()
        self.update_cursor(p)

    # ================================================================= USERS
    def build_users(self, parent):
        head = self.header(parent, "Users", "System (Linux) users on the server")
        ttk.Button(head, text="↻  Refresh", command=self.load_users).pack(side="right")
        warn = ttk.Label(parent, text="⚠  Changes are applied directly to the operating system. A control panel "
                                      "like FASTPANEL keeps its own records and will not know about them.",
                         style="Warn.TLabel", wraplength=900, justify="left")
        warn.pack(anchor="w", padx=26, pady=(0, 6))
        parent.bind("<Configure>", lambda e: warn.config(wraplength=max(300, e.width - 60)))
        self.toolbar(parent, [("＋ New user", self.user_create, "Accent.TButton"), "|",
                              ("🔑 Password", self.user_password), ("🔒 Lock / Unlock", self.user_lock),
                              ("🐚 Shell", self.user_shell), ("⭐ Toggle sudo", self.user_sudo)], pady=(4, 2))
        self.toolbar(parent, [("📊 Disk usage", self.user_du), ("📁 Open home in Files", self.user_open_home), "|",
                              ("🗑 Delete user", self.user_delete, "Danger.TButton")], pady=(2, 8))
        self.users_tv = self.table(parent, [("user", "Username", 160, "w"), ("uid", "UID", 70, "center"),
                                            ("home", "Home directory", 300, "w"), ("shell", "Shell", 170, "w"),
                                            ("pw", "Password", 110, "center"), ("sudo", "Sudo", 70, "center")])

    def load_users(self):
        def fn():
            out, _e, _r = self.run_priv("getent passwd; echo '#---'; passwd -Sa 2>/dev/null; echo '#---'; "
                                        "getent group sudo; getent group wheel")
            return out

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            parts = res.split("#---\n")
            passwd = parts[0].splitlines()
            pwstat = {}
            if len(parts) > 1:
                for line in parts[1].splitlines():
                    f = line.split()
                    if len(f) >= 2:
                        pwstat[f[0]] = f[1]
            sudoers, present = set(), []
            if len(parts) > 2:
                for line in parts[2].splitlines():
                    f = line.split(":")
                    if len(f) >= 4:
                        present.append(f[0])
                        sudoers.update(x for x in f[3].split(",") if x)
            self.sudo_group = "sudo" if "sudo" in present else "wheel" if "wheel" in present else "sudo"
            rows, tags = [], []
            self.users_cache = []
            for line in passwd:
                f = line.split(":")
                if len(f) < 7:
                    continue
                name, uid = f[0], int(f[2]) if f[2].isdigit() else -1
                if not (uid == 0 or 1000 <= uid < 65534):
                    continue
                state = {"P": "Set", "L": "Locked", "NP": "None"}.get(pwstat.get(name, ""), "?")
                rows.append((name, uid, f[5], f[6], state, "Yes" if name in sudoers or uid == 0 else "No"))
                tags.append("warn" if state == "Locked" else None)
                self.users_cache.append(name)
            self.fill(self.users_tv, rows, tags)
            self.set_status(f"{len(rows)} users", "ok")

        self.bg(fn, done, "Loading users...")

    def sel_user(self):
        v = self.selected_values(self.users_tv)
        if not v:
            messagebox.showinfo("Users", "Select a user in the table first.")
            return None
        return v

    def user_create(self):
        r = self.form("New user", [
            ("name", "Username", "", "text"), ("pw", "Password", "", "password"),
            ("home", "Home directory (optional)", "", "text"),
            ("shell", "Shell", "/bin/bash", "combo", ["/bin/bash", "/bin/sh", "/usr/sbin/nologin", "/bin/false"]),
            ("sudo", "Give sudo (administrator) rights", False, "check")],
            ok_text="Create user", note="Creates a Linux user. Lowercase letters, digits, - and _ only.")
        if not r:
            return
        name, pw, home, shell = r["name"].strip(), r["pw"], r["home"].strip(), r["shell"].strip() or "/bin/bash"
        if not USER_RE.match(name):
            messagebox.showerror("Invalid", "Invalid username.")
            return
        if len(pw) < 8:
            messagebox.showerror("Invalid", "Use a password with at least 8 characters.")
            return
        if home and not PATH_RE.match(home):
            messagebox.showerror("Invalid", "Invalid home directory path.")
            return
        if not PATH_RE.match(shell):
            messagebox.showerror("Invalid", "Invalid shell path.")
            return
        cmd = (f"useradd -m -s {shlex.quote(shell)} " + (f"-d {shlex.quote(home)} " if home else "") +
               shlex.quote(name) + " && chpasswd" +
               (f" && usermod -aG {self.sudo_group} {shlex.quote(name)}" if r["sudo"] else ""))
        self.do_cmd(cmd, f"User {name} created", then=self.load_users, stdin=f"{name}:{pw}\n")

    def user_password(self):
        v = self.sel_user()
        if not v:
            return
        r = self.form(f"Password for {v[0]}", [("a", "New password", "", "password"),
                                               ("b", "Repeat password", "", "password")], ok_text="Change password")
        if not r:
            return
        if r["a"] != r["b"] or len(r["a"]) < 8:
            messagebox.showerror("Invalid", "Passwords must match and be at least 8 characters.")
            return
        self.do_cmd("chpasswd", f"Password changed for {v[0]}", stdin=f"{v[0]}:{r['a']}\n")

    def user_lock(self):
        v = self.sel_user()
        if not v:
            return
        name, locked = v[0], v[4] == "Locked"
        if name == self.login_user and not locked:
            messagebox.showwarning("Lock", "You are logged in as this user. Locking the password may lock you out.")
        flag, word = ("-U", "unlocked") if locked else ("-L", "locked")
        self.do_cmd(f"usermod {flag} {shlex.quote(name)}", f"{name} {word}", then=self.load_users)

    def user_shell(self):
        v = self.sel_user()
        if not v:
            return
        r = self.form(f"Shell for {v[0]}", [("sh", "Login shell", v[3], "combo",
                                             ["/bin/bash", "/bin/sh", "/usr/sbin/nologin", "/bin/false"])],
                      ok_text="Change shell")
        if not r:
            return
        sh = r["sh"].strip()
        if not PATH_RE.match(sh):
            messagebox.showerror("Invalid", "Invalid shell path.")
            return
        self.do_cmd(f"usermod -s {shlex.quote(sh)} {shlex.quote(v[0])}", f"Shell changed for {v[0]}",
                    then=self.load_users)

    def user_sudo(self):
        v = self.sel_user()
        if not v:
            return
        name, has = v[0], v[5] == "Yes"
        if name == "root":
            messagebox.showinfo("Sudo", "root already has full rights.")
            return
        if has and name == self.login_user:
            messagebox.showwarning("Sudo", "You can't remove sudo from the account you are logged in with.")
            return
        g = self.sudo_group
        cmd = f"gpasswd -d {shlex.quote(name)} {g}" if has else f"usermod -aG {g} {shlex.quote(name)}"
        self.do_cmd(cmd, f"sudo {'removed from' if has else 'granted to'} {name}", then=self.load_users)

    def user_du(self):
        v = self.sel_user()
        if not v:
            return

        def fn():
            out, _e, _r = self.run_priv(f"du -sh -- {shlex.quote(v[2])} 2>/dev/null | cut -f1", timeout=300)
            return out.strip()

        self.bg(fn, lambda res, err: self.set_status(
            f"✖ {err}" if err else f"{v[0]}: {res or '?'} used in {v[2]}", "err" if err else "ok"),
            f"Calculating size of {v[2]} ...")

    def user_open_home(self):
        v = self.sel_user()
        if not v:
            return
        self.show_page("files")
        self.open_site(v[2])

    def user_delete(self):
        v = self.sel_user()
        if not v:
            return
        name, uid = v[0], int(v[1])
        if name == "root" or uid < 1000:
            messagebox.showerror("Delete", "System accounts can't be deleted here.")
            return
        if name == self.login_user:
            messagebox.showerror("Delete", "You can't delete the account you are logged in with.")
            return
        r = self.form("Delete user", [("home", f"Also delete the home directory and ALL its files ({v[2]})", False, "check")],
                      ok_text="Continue", danger=True,
                      note=f"You are about to delete the user '{name}'. Running processes of this user will be killed.")
        if not r:
            return
        if not self.confirm_typed("Confirm deletion", f"This cannot be undone.", name):
            return
        flag = "-r " if r["home"] else ""
        self.do_cmd(f"pkill -KILL -u {shlex.quote(name)}; userdel {flag}{shlex.quote(name)}",
                    f"User {name} deleted", then=self.load_users)

    # =============================================================== SERVICES
    def build_services(self, parent):
        head = self.header(parent, "Services", "Start, stop and restart system services")
        ttk.Button(head, text="↻  Refresh", command=self.load_services).pack(side="right")
        self.toolbar(parent, [("▶ Start", lambda: self.svc_act("start")),
                              ("■ Stop", lambda: self.svc_act("stop")),
                              ("⟳ Restart", lambda: self.svc_act("restart"), "Accent.TButton"),
                              ("↺ Reload", lambda: self.svc_act("reload")), "|",
                              ("Enable at boot", lambda: self.svc_act("enable")),
                              ("Disable at boot", lambda: self.svc_act("disable")), "|",
                              ("📜 Logs", self.svc_logs)], pady=(6, 4))
        frow = ttk.Frame(parent)
        frow.pack(fill="x", padx=24, pady=(2, 8))
        ttk.Label(frow, text="Search:").pack(side="left", padx=(0, 8))
        self.v_svc_filter = tk.StringVar()
        self.v_svc_filter.trace_add("write", lambda *a: self.fill_services())
        ttk.Entry(frow, textvariable=self.v_svc_filter, width=30).pack(side="left")
        self.v_svc_web = tk.BooleanVar(value=True)
        ttk.Checkbutton(frow, text="Web stack only (uncheck to see every service)", variable=self.v_svc_web,
                        command=self.fill_services).pack(side="left", padx=16)
        self.svc_tv = self.table(parent, [("unit", "Service", 260, "w"), ("active", "Status", 90, "center"),
                                          ("sub", "State", 90, "center"), ("desc", "Description", 520, "w")])
        self.svc_all = []

    def load_services(self):
        def fn():
            out, _e, _r = self.run_priv("systemctl list-units --type=service --all --no-legend --plain --no-pager",
                                        timeout=40)
            rows = []
            for line in out.splitlines():
                p = line.lstrip("● ").split(None, 4)
                if len(p) >= 4 and p[1] != "not-found":
                    rows.append((p[0], p[2], p[3], p[4] if len(p) > 4 else ""))
            return rows

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            self.svc_all = res
            self.fill_services()
            self.set_status(f"{len(res)} services", "ok")

        self.bg(fn, done, "Loading services...")

    def fill_services(self):
        q = self.v_svc_filter.get().strip().lower()
        web = self.v_svc_web.get()
        rows, tags = [], []
        for unit, active, sub, desc in sorted(self.svc_all):
            name = unit.replace(".service", "")
            if web and not any(k in name.lower() for k in WEB_STACK):
                continue
            if q and q not in name.lower() and q not in desc.lower():
                continue
            rows.append((name, active, sub, desc))
            tags.append("ok" if active == "active" else "bad" if active == "failed" else None)
        self.fill(self.svc_tv, rows, tags)

    def svc_act(self, action):
        v = self.selected_values(self.svc_tv)
        if not v:
            messagebox.showinfo("Services", "Select a service first.")
            return
        name = v[0]
        if action in ("stop", "disable", "restart") and name in ("ssh", "sshd", "ssh.socket"):
            if not messagebox.askyesno("Careful", f"'{name}' is the SSH service. Stopping it will disconnect "
                                                  f"this panel and may lock you out.\n\nContinue?", icon="warning"):
                return
        self.do_cmd(f"systemctl {action} {shlex.quote(name)}", f"{action} {name}: done",
                    then=self.load_services, busy=f"{action} {name}...")

    def svc_logs(self):
        v = self.selected_values(self.svc_tv)
        if not v:
            messagebox.showinfo("Services", "Select a service first.")
            return
        self.show_page("logs")
        self.logs_set_journal(v[0])

    # ============================================================== DATABASES
    def build_databases(self, parent):
        head = self.header(parent, "Databases", "MySQL / MariaDB databases and users")
        ttk.Button(head, text="↻  Refresh", command=self.refresh_db).pack(side="right")
        self.db_msg = ttk.Label(parent, text="", style="Warn.TLabel")
        self.db_msg.pack(anchor="w", padx=26)
        self.toolbar(parent, [("＋ New database", self.db_create, "Accent.TButton"),
                              ("⌨ SQL console", self.db_console, "Accent.TButton"),
                              ("🌐 phpMyAdmin", self.db_open_pma, "Accent.TButton"),
                              ("💾 Backup (.sql)", self.db_backup), ("🗑 Drop database", self.db_drop, "Danger.TButton"),
                              "|", ("🔌 MySQL login...", self.db_login)], pady=(6, 2))
        ttk.Label(parent, text="Databases  (double-click one to open the SQL console)", style="Head.TLabel").pack(
            anchor="w", padx=26, pady=(4, 4))
        self.db_tv = self.table(parent, [("name", "Database", 300, "w"), ("size", "Size (MB)", 110, "e"),
                                         ("tables", "Tables", 90, "e")], pady=(0, 8))
        self.db_tv.bind("<Double-1>", lambda e: self.db_console())
        self.toolbar(parent, [("＋ New user", self.dbu_create), ("🔑 Change password", self.dbu_password),
                              ("🛡 Grant access to a database", self.dbu_grant),
                              ("🗑 Drop user", self.dbu_drop, "Danger.TButton")], pady=(2, 6))
        ttk.Label(parent, text="MySQL users", style="Head.TLabel").pack(anchor="w", padx=26, pady=(0, 4))
        self.dbu_tv = self.table(parent, [("user", "User", 300, "w"), ("host", "Host", 200, "w")], pady=(0, 14))

    # Ways to authenticate as MySQL root, tried in order until one works. Needed because under sudo the
    # client may read the wrong ~/.my.cnf (the login user's, with an old password) or none at all.
    MY_AUTH = (("HOME=/root ", ""),                                   # /root/.my.cnf (FASTPANEL, cPanel...)
               ("", "--no-defaults -uroot"),                          # unix_socket auth
               ("", "--defaults-file=/etc/mysql/debian.cnf"),         # Debian/Ubuntu maintenance account
               ("", ""))                                              # whatever the client does by default
    my_auth = None

    def my_base(self, prog="mysql"):
        if self.my_cnf:  # credentials typed in "MySQL login..."
            return f"{prog} --defaults-file={shlex.quote(self.my_cnf)}"
        env, opts = self.my_auth or ("", "")
        return f"{env}{prog} {opts}".rstrip()

    @staticmethod
    def is_auth_error(err):
        return any(k in err for k in ("ERROR 1045", "ERROR 1698", "ERROR 2002", "Access denied", "Can't connect"))

    def mysql_exec(self, sql, batch=True, extra=""):
        """Run SQL as MySQL root. Returns (out, err, rc). Tries the login methods in MY_AUTH until one is
        accepted, and only falls back on a *login* error (never re-runs a statement that really failed)."""
        flags = (" -N -B" if batch else "") + extra
        cands = [None] if (self.my_cnf or self.my_auth is not None) else list(self.MY_AUTH)
        out, err, rc = "", "mysql command failed", 1
        for cand in cands:
            if cand is not None:
                env, opts = cand
                cmd = f"{env}mysql {opts}".rstrip() + flags
            else:
                cmd = self.my_base() + flags
            out, err, rc = self.run_priv(cmd, stdin=sql, timeout=300)
            if rc == 0 or not self.is_auth_error(err):
                if cand is not None and (rc == 0 or not self.is_auth_error(err)):
                    self.my_auth = cand  # remember the login that worked
                break
        return out, err, rc

    def mysql_run(self, sql, batch=True):
        out, err, rc = self.mysql_exec(sql, batch)
        if rc != 0:
            raise RuntimeError(err.strip() or "mysql command failed")
        return out

    def refresh_db(self):
        def fn():
            dbs = self.mysql_run(
                "SELECT s.schema_name, IFNULL(ROUND(SUM(t.data_length+t.index_length)/1024/1024,2),0), "
                "COUNT(t.table_name) FROM information_schema.schemata s LEFT JOIN information_schema.tables t "
                "ON t.table_schema=s.schema_name GROUP BY s.schema_name ORDER BY 1;")
            users = self.mysql_run("SELECT user, host FROM mysql.user ORDER BY user, host;")
            return dbs, users

        def done(res, err):
            if err:
                self.db_msg.config(text=f"Cannot connect to MySQL: {err}   →   click “MySQL login...” to enter credentials.")
                self.set_status("✖ MySQL not reachable", "err")
                return
            self.db_msg.config(text="")
            dbs, users = res
            rows, tags = [], []
            for line in dbs.splitlines():
                f = line.split("\t")
                if len(f) == 3:
                    rows.append((f[0], f[1], f[2]))
                    tags.append("warn" if f[0] in SYSTEM_SCHEMAS else None)
            self.fill(self.db_tv, rows, tags)
            self.fill(self.dbu_tv, [tuple(l.split("\t")) for l in users.splitlines() if "\t" in l])
            self.set_status(f"{len(rows)} databases", "ok")

        self.bg(fn, done, "Loading databases...")

    def db_login(self):
        r = self.form("MySQL login", [("u", "MySQL user", "root", "text"), ("p", "MySQL password", "", "password")],
                      ok_text="Use these", note="Needed only if root can't log in over the socket. The password is "
                      "kept in a private (chmod 600) temp file on the server until you close this panel.")
        if not r:
            return
        if self.set_my_cnf(r["u"], r["p"]):
            self.refresh_db()

    def set_my_cnf(self, user, pw):
        """Keep MySQL credentials in a private (chmod 600) temp file on the server for this session."""
        esc = pw.replace("\\", "\\\\").replace('"', '\\"')
        content = f'[client]\nuser={user}\npassword="{esc}"\nhost=localhost\n'
        path = "/tmp/.panelless_" + "".join(random.choices(string.ascii_lowercase + string.digits, k=10)) + ".cnf"
        try:
            with self.sftp.open(path, "w") as f:
                f.write(content)
            self.sftp.chmod(path, 0o600)
        except Exception as e:
            messagebox.showerror("Error", str(e))
            return False
        self.remove_my_cnf()
        self.my_cnf = path
        return True

    def remove_my_cnf(self):
        if self.my_cnf and self.sftp:
            try:
                self.sftp.remove(self.my_cnf)
            except Exception:
                pass
        self.my_cnf = None

    def run_sql(self, sql, ok_msg, on_ok=None):
        def fn():
            return self.mysql_run(sql)

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                messagebox.showerror("MySQL error", str(err))
            else:
                self.set_status(f"✓ {ok_msg}", "ok")
                if on_ok:
                    on_ok()
            self.refresh_db()

        self.bg(fn, done, "Running...")

    def db_create(self):
        r = self.form("New database", [
            ("name", "Database name", "", "text"),
            ("user", "Also create / use this MySQL user (optional)", "", "text"),
            ("pw", "Password for that user (if new)", "", "password")],
            ok_text="Create", note="Creates the database (utf8mb4). If you give a user, it gets full rights on it.")
        if not r:
            return
        name, user, pw = r["name"].strip(), r["user"].strip(), r["pw"]
        if not DBNAME_RE.match(name):
            messagebox.showerror("Invalid", "Database name: letters, digits and _ only (max 64).")
            return
        sql = f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n"
        if user:
            if not DBNAME_RE.match(user):
                messagebox.showerror("Invalid", "User name: letters, digits and _ only.")
                return
            if pw:
                sql += f"CREATE USER IF NOT EXISTS {sql_str(user)}@'localhost' IDENTIFIED BY {sql_str(pw)};\n"
            sql += f"GRANT ALL PRIVILEGES ON `{name}`.* TO {sql_str(user)}@'localhost';\nFLUSH PRIVILEGES;\n"
        self.run_sql(sql, f"Database {name} created")

    def sel_db(self):
        v = self.selected_values(self.db_tv)
        if not v:
            messagebox.showinfo("Databases", "Select a database in the table first.")
            return None
        return v[0]

    def db_drop(self):
        name = self.sel_db()
        if not name:
            return
        if name in SYSTEM_SCHEMAS or not DBNAME_RE.match(name):
            messagebox.showerror("Drop", "System databases can't be dropped from here.")
            return
        if not self.confirm_typed("Drop database", f"This permanently deletes the database '{name}' and all its data.", name):
            return
        self.run_sql(f"DROP DATABASE `{name}`;", f"Database {name} dropped")

    def db_backup(self):
        name = self.sel_db()
        if not name:
            return
        if not DBNAME_RE.match(name):
            messagebox.showerror("Backup", "Unsupported database name.")
            return
        dest = filedialog.asksaveasfilename(initialfile=f"{name}_{time.strftime('%Y%m%d_%H%M')}.sql",
                                            defaultextension=".sql")
        if not dest:
            return

        def fn():
            cmd, pre = self.priv(self.my_base("mysqldump") + f" --single-transaction --routines --triggers {name}")
            i, o, e = self.ssh.exec_command(cmd, timeout=600)
            i.write(pre)
            i.flush()
            i.channel.shutdown_write()
            total = 0
            with open(dest, "wb") as f:
                while True:
                    chunk = o.channel.recv(65536)
                    if not chunk:
                        break
                    f.write(chunk)
                    total += len(chunk)
            rc = o.channel.recv_exit_status()
            if rc != 0:
                raise RuntimeError(e.read().decode("utf-8", "replace").strip() or "mysqldump failed")
            return total

        self.bg(fn, lambda res, err: self.set_status(
            f"✖ {err}" if err else f"✓ Backup saved: {dest} ({res / 1024 / 1024:.1f} MB)", "err" if err else "ok"),
            f"Backing up {name} ...")

    def dbu_create(self):
        r = self.form("New MySQL user", [("u", "Username", "", "text"), ("p", "Password", "", "password"),
                                         ("h", "Host", "localhost", "text")], ok_text="Create")
        if not r:
            return
        if not DBNAME_RE.match(r["u"].strip()) or not MYHOST_RE.match(r["h"].strip()) or len(r["p"]) < 8:
            messagebox.showerror("Invalid", "Check the values (password: at least 8 characters).")
            return
        self.run_sql(f"CREATE USER {sql_str(r['u'].strip())}@{sql_str(r['h'].strip())} IDENTIFIED BY {sql_str(r['p'])};",
                     f"User {r['u']} created")

    def sel_dbu(self):
        v = self.selected_values(self.dbu_tv)
        if not v:
            messagebox.showinfo("Databases", "Select a MySQL user first.")
            return None
        return v

    def dbu_password(self):
        v = self.sel_dbu()
        if not v:
            return
        r = self.form(f"Password for {v[0]}@{v[1]}", [
            ("p", "New password", "", "password"),
            ("gen", "Generate a strong random password instead", False, "check")], ok_text="Change")
        if not r:
            return
        pw = r["p"]
        if r["gen"]:
            alphabet = string.ascii_letters + string.digits + "_-.@#"
            pw = "".join(random.SystemRandom().choice(alphabet) for _ in range(20))
        elif len(pw) < 8:
            messagebox.showerror("Invalid", "Use at least 8 characters.")
            return
        user, host = v[0], v[1]

        def after():
            if r["gen"]:
                self.ask("New password", "Copy it now - it is not shown again:", pw)
            if user == "root" and host in ("localhost", "127.0.0.1", "::1"):
                # keep this panel connected with the new root password
                self.set_my_cnf("root", pw)
                messagebox.showinfo("Root password changed",
                                    "Panelless now uses the new root password for this session.\n\n"
                                    "If /root/.my.cnf (or your hosting panel) stores the old password, update it too.")

        self.run_sql(f"ALTER USER {sql_str(user)}@{sql_str(host)} IDENTIFIED BY {sql_str(pw)};",
                     f"Password changed for {user}", on_ok=after)

    # ---- phpMyAdmin in the browser
    def db_open_pma(self):
        default = self.profile.get("pma_url") or f"https://{getattr(self, 'conn_host', '')}:8888/phpmyadmin/"
        r = self.form("Open phpMyAdmin", [("url", "Address", default, "text")], ok_text="Open in browser",
                      note="FASTPANEL serves phpMyAdmin on its panel port, e.g. https://SERVER-IP:8888/phpmyadmin/\n"
                           "The browser may warn about the certificate; that is normal for a server IP. "
                           "Log in with a MySQL user and password.")
        if not r:
            return
        url = r["url"].strip()
        if not re.match(r"^https?://[^\s]+$", url):
            messagebox.showerror("Invalid", "Enter a full address starting with https://")
            return
        self.save_profile({"pma_url": url})
        webbrowser.open(url)

    # ---- SQL console
    def db_console(self):
        dbs = [self.db_tv.item(i, "values")[0] for i in self.db_tv.get_children()]
        sel = self.selected_values(self.db_tv)
        cur = sel[0] if sel else ""
        T = self.T
        w = tk.Toplevel(self)
        w.title("SQL console")
        w.geometry("980x680")
        w.configure(bg=T["bg"])
        top = ttk.Frame(w)
        top.pack(fill="x", padx=14, pady=(12, 6))
        ttk.Label(top, text="Database:").pack(side="left", padx=(0, 6))
        v_db = tk.StringVar(value=cur)
        ttk.Combobox(top, textvariable=v_db, values=[""] + dbs, state="readonly", width=30).pack(side="left")
        res_frame = ttk.Frame(w)
        ed_frame = ttk.Frame(w)
        editor = tk.Text(ed_frame, height=9, font=self.efont, wrap="none", undo=True, bd=0, highlightthickness=0,
                         padx=10, pady=8, bg=T["ed_bg"], fg=T["ed_fg"], insertbackground=T["ed_fg"],
                         selectbackground=T["sel"])
        es = ttk.Scrollbar(ed_frame, command=editor.yview)
        editor.config(yscrollcommand=es.set)
        out = tk.Text(res_frame, font=self.tfont, wrap="none", state="disabled", bd=0, highlightthickness=0,
                      padx=10, pady=8, bg=T["term_bg"], fg=T["term_fg"], selectbackground=T["sel"])
        out.tag_config("err", foreground=T["err"])
        ys = ttk.Scrollbar(res_frame, command=out.yview)
        xs = ttk.Scrollbar(res_frame, orient="horizontal", command=out.xview)
        out.config(yscrollcommand=ys.set, xscrollcommand=xs.set)
        lbl = ttk.Label(w, text="Ctrl+Enter runs the SQL. Several statements separated by ; are allowed.",
                        style="Muted.TLabel")

        def show(text, tag=()):
            out.config(state="normal")
            out.delete("1.0", "end")
            out.insert("end", text, tag)
            out.config(state="disabled")

        def run(sql=None, _e=None):
            sql = sql or (editor.get("sel.first", "sel.last") if editor.tag_ranges("sel")
                          else editor.get("1.0", "end-1c"))
            if not sql.strip():
                return "break"
            db = v_db.get()
            full = (f"USE `{db}`;\n" if db and DBNAME_RE.match(db) else "") + sql.rstrip() + "\n"
            lbl.config(text="Running...")
            t0 = time.time()

            def fn():
                return self.mysql_exec(full, batch=False, extra=" -t -vvv --default-character-set=utf8mb4")

            def done(res, err):
                if err:
                    show(str(err), "err")
                    lbl.config(text="Error")
                    return
                o, e, rc = res
                o = re.sub(r"\n*Bye\s*$", "\n", o.replace("\r", ""))
                show(o if o.strip() else "(no output)")
                if e.strip():
                    out.config(state="normal")
                    out.insert("end", "\n" + e.strip() + "\n", "err")
                    out.config(state="disabled")
                lbl.config(text=f"{'Finished with errors' if rc else 'Done'} in {time.time() - t0:.2f}s"
                                + ("   (selection only)" if editor.tag_ranges("sel") else ""))
                self.refresh_db_quiet()

            self.bg(fn, done)
            return "break"

        ttk.Button(top, text="▶  Run   Ctrl+Enter", style="Accent.TButton", command=run).pack(side="left", padx=10)
        ttk.Button(top, text="Tables", command=lambda: run("SHOW TABLES;")).pack(side="left")
        ttk.Button(top, text="Table sizes", command=lambda: run(
            "SELECT table_name, table_rows, ROUND((data_length+index_length)/1024/1024,2) AS size_mb "
            "FROM information_schema.tables WHERE table_schema=DATABASE() ORDER BY size_mb DESC;")).pack(
            side="left", padx=6)
        ttk.Button(top, text="Close", command=w.destroy).pack(side="right")
        lbl.pack(fill="x", padx=14, pady=(0, 4), side="bottom")
        ed_frame.pack(fill="x", padx=14, pady=(4, 6))
        es.pack(side="right", fill="y")
        editor.pack(side="left", fill="x", expand=True)
        res_frame.pack(fill="both", expand=True, padx=14, pady=(0, 6))
        ys.pack(side="right", fill="y")
        xs.pack(side="bottom", fill="x")
        out.pack(side="left", fill="both", expand=True)
        editor.bind("<Control-Return>", run)
        editor.insert("1.0", "SHOW TABLES;")
        editor.focus_set()
        if cur:
            run("SHOW TABLES;")

    def refresh_db_quiet(self):
        """Reload the database list after SQL was run, without flashing messages."""
        if self.current_page == "databases":
            self.refresh_db()

    def dbu_grant(self):
        v = self.sel_dbu()
        if not v:
            return
        dbs = [self.db_tv.item(i, "values")[0] for i in self.db_tv.get_children()
               if self.db_tv.item(i, "values")[0] not in SYSTEM_SCHEMAS]
        if not dbs:
            messagebox.showinfo("Grant", "No user databases found.")
            return
        r = self.form("Grant access", [("d", "Database", dbs[0], "choice", dbs)], ok_text="Grant ALL privileges",
                      note=f"Give {v[0]}@{v[1]} full rights on one database.")
        if not r:
            return
        self.run_sql(f"GRANT ALL PRIVILEGES ON `{r['d']}`.* TO {sql_str(v[0])}@{sql_str(v[1])};\nFLUSH PRIVILEGES;",
                     f"Granted {v[0]} access to {r['d']}")

    def dbu_drop(self):
        v = self.sel_dbu()
        if not v:
            return
        if v[0] in ("root", "mysql.sys", "mysql.session", "mysql.infoschema", "debian-sys-maint"):
            messagebox.showerror("Drop user", "This is a system account and can't be dropped here.")
            return
        if not self.confirm_typed("Drop MySQL user", f"Delete the MySQL user {v[0]}@{v[1]}?", v[0]):
            return
        self.run_sql(f"DROP USER {sql_str(v[0])}@{sql_str(v[1])};", f"User {v[0]} dropped")

    # ================================================================== CRON
    def build_cron(self, parent):
        self.header(parent, "Cron Jobs", "View and edit the scheduled tasks of any user")
        bar = ttk.Frame(parent)
        bar.pack(fill="x", padx=24, pady=(6, 8))
        ttk.Label(bar, text="User:").pack(side="left", padx=(0, 8))
        self.v_cron_user = tk.StringVar()
        self.cron_combo = ttk.Combobox(bar, textvariable=self.v_cron_user, state="readonly", width=24)
        self.cron_combo.pack(side="left")
        self.cron_combo.bind("<<ComboboxSelected>>", lambda e: self.cron_load())
        ttk.Button(bar, text="↻ Reload", command=self.cron_load).pack(side="left", padx=8)
        ttk.Button(bar, text="💾 Save crontab", style="Accent.TButton", command=self.cron_save).pack(side="left")
        ttk.Label(parent, text="Format:  minute  hour  day  month  weekday  command      e.g.  */5 * * * * "
                               "php /var/www/user/data/www/site.com/cron.php",
                  style="Muted.TLabel").pack(anchor="w", padx=26, pady=(0, 6))
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, padx=24, pady=(0, 16))
        self.cron_text = tk.Text(frame, font=self.efont, wrap="none", bd=0, highlightthickness=0, padx=12, pady=10,
                                 undo=True)
        sb = ttk.Scrollbar(frame, command=self.cron_text.yview)
        self.cron_text.config(yscrollcommand=sb.set)
        self.cron_text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    def cron_init(self):
        def fn():
            out, _e, _r = self.run_priv("getent passwd | awk -F: '$3==0 || ($3>=1000 && $3<65534) {print $1}'")
            return out.split()

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            self.cron_combo.config(values=res)
            if res:
                self.v_cron_user.set(self.login_user if self.login_user in res else res[0])
                self.cron_load()

        self.bg(fn, done, "Loading users...")

    def cron_load(self):
        user = self.v_cron_user.get()
        if not user or not USER_RE.match(user):
            return

        def fn():
            out, err, rc = self.run_priv(f"crontab -l -u {shlex.quote(user)}")
            return out if rc == 0 else ""

        def done(res, err):
            self.cron_text.delete("1.0", "end")
            self.cron_text.insert("1.0", res or "")
            self.set_status(f"Crontab of {user} loaded" if res else f"{user} has no crontab yet", "ok")

        self.bg(fn, done)

    def cron_save(self):
        user = self.v_cron_user.get()
        if not user or not USER_RE.match(user):
            return
        text = self.cron_text.get("1.0", "end-1c")
        if text.strip() and not text.endswith("\n"):
            text += "\n"
        if not text.strip():
            if not messagebox.askyesno("Empty crontab", f"Remove the crontab of {user} completely?"):
                return
            self.do_cmd(f"crontab -r -u {shlex.quote(user)}", f"Crontab of {user} removed")
            return
        self.do_cmd(f"crontab -u {shlex.quote(user)} -", f"Crontab of {user} saved", stdin=text)

    # =============================================================== FIREWALL
    def build_firewall(self, parent):
        ru = self.language == "ru"
        head = self.header(parent, "Firewall", "UFW rules and Fail2ban")
        ttk.Button(head, text="↻  Refresh", command=self.refresh_firewall).pack(side="right")
        self.fw_state = ttk.Label(parent, text="", style="Muted.TLabel")
        self.fw_state.pack(anchor="w", padx=26)

        nb = ttk.Notebook(parent)
        nb.pack(fill="both", expand=True, padx=14, pady=(8, 10))
        rules_tab, scan_tab = ttk.Frame(nb), ttk.Frame(nb)
        nb.add(rules_tab, text="  Правила и Fail2ban  " if ru else "  Firewall & Fail2ban  ")
        nb.add(scan_tab, text="  Проверка безопасности  " if ru else "  Security scan  ")

        self.toolbar(rules_tab, [("＋ Add rule", self.fw_add, "Accent.TButton"),
                                 ("🗑 Delete rule", self.fw_delete, "Danger.TButton"), "|",
                                 ("Enable firewall", self.fw_enable), ("Disable firewall", self.fw_disable)],
                     pady=(10, 6))
        self.fw_tv = self.table(rules_tab, [("n", "#", 50, "center"), ("to", "To (port)", 260, "w"),
                                            ("action", "Action", 140, "w"), ("src", "From", 300, "w")],
                                pady=(0, 6))
        ttk.Label(rules_tab, text="Fail2ban - banned IP addresses", style="Head.TLabel").pack(
            anchor="w", padx=26, pady=(8, 4))
        self.toolbar(rules_tab, [("Unban selected IP", self.f2b_unban)], pady=(0, 6))
        self.f2b_tv = self.table(rules_tab, [("jail", "Jail", 200, "w"), ("ip", "Banned IP", 300, "w")],
                                 pady=(0, 14))

        ttk.Label(scan_tab, text="Security scan - failed logins (last 24 hours)", style="Head.TLabel").pack(
            anchor="w", padx=26, pady=(12, 4))
        self.toolbar(scan_tab, [("🛡 Block selected IP", self.security_block)], pady=(0, 6))
        self.security_tv = self.table(scan_tab, [("ip", "Attacking IP", 280, "w"), ("count", "Attempts", 100, "e"),
                                                 ("last_seen", "Last seen", 180, "w")], pady=(0, 8))
        ttk.Label(scan_tab, text="Listening ports", style="Head.TLabel").pack(anchor="w", padx=26, pady=(4, 4))
        self.ports_tv = self.table(scan_tab, [("proto", "Protocol", 100, "w"), ("address", "Address", 260, "w"),
                                              ("port", "Port", 100, "e"), ("process", "Process", 300, "w")],
                                   pady=(0, 14))

    def refresh_firewall(self):
        def fn():
            ufw, _e, rc = self.run_priv("command -v ufw >/dev/null && ufw status numbered || echo 'NOUFW'")
            f2b, _e, _r = self.run_priv(
                "command -v fail2ban-client >/dev/null || { echo NOF2B; exit 0; }; "
                "for j in $(fail2ban-client status | sed -n 's/.*Jail list:[[:space:]]*//p' | tr -d ','); do "
                "echo \"JAIL:$j\"; fail2ban-client status $j | sed -n 's/.*Banned IP list:[[:space:]]*//p'; done")
            security, _e, _r = self.run_priv(
                "for f in /var/log/auth.log /var/log/secure; do [ -r \"$f\" ] && tail -n 50000 \"$f\"; done; "
                "journalctl -u ssh -u sshd --since '24 hours ago' --no-pager -q 2>/dev/null",
                timeout=120)
            # no -H: old iproute2 lacks it, and with it the header-skipping NR>1 below dropped the first port
            ports, _e, _r = self.run_priv(
                "ss -lntup 2>/dev/null | awk 'NR>1 {port=$5; sub(/.*:/,\"\",port); addr=$5; "
                "sub(\":\" port \"$\",\"\",addr); proc=\"-\"; "
                "if (match($0,/users:\\(\\(\"[^\"]+\"/)) proc=substr($0,RSTART+9,RLENGTH-10); "
                "print $1 \"\\t\" addr \"\\t\" port \"\\t\" proc}'")
            return ufw, f2b, security, ports

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            ufw, f2b, security, ports = res
            rules, status = [], "unknown"
            if "NOUFW" in ufw:
                status = "UFW is not installed"
            else:
                for line in ufw.splitlines():
                    if line.startswith("Status:"):
                        status = line.split(":", 1)[1].strip()
                    m = re.match(r"^\[\s*(\d+)\]\s+(.*)$", line)
                    if m:
                        cols = re.split(r"\s{2,}", m.group(2).strip())
                        rules.append((m.group(1), cols[0], cols[1] if len(cols) > 1 else "",
                                      cols[2] if len(cols) > 2 else ""))
            self.fw_status = status
            self.fw_state.config(text=f"UFW status: {status}",
                                 foreground=self.T["ok"] if status == "active" else self.T["warn"])
            self.fill(self.fw_tv, rules, ["bad" if "DENY" in r[2] else None for r in rules])
            rows, jail = [], None
            if "NOF2B" in f2b:
                pass
            else:
                for line in f2b.splitlines():
                    if line.startswith("JAIL:"):
                        jail = line[5:].strip()
                    elif jail:
                        rows.extend((jail, ip) for ip in line.split())
            self.fill(self.f2b_tv, rows)

            attacks = {}
            last_seen = {}
            for line in security.splitlines():
                if "Failed password" not in line and "authentication failure" not in line:
                    continue
                ip_match = re.search(r"\b(?:from\s+|rhost=)([0-9a-fA-F:.]+)\b", line)
                if not ip_match:
                    continue
                ip = ip_match.group(1)
                attacks[ip] = attacks.get(ip, 0) + 1
                last_seen[ip] = line[:16].strip()
            attack_rows = [(ip, str(attacks[ip]), last_seen[ip]) for ip in sorted(attacks, key=lambda x: attacks[x], reverse=True)]
            self.fill(self.security_tv, attack_rows, ["bad" if attacks[r[0]] >= 10 else "warn" for r in attack_rows])

            port_rows = []
            seen_ports = set()
            for line in ports.splitlines():
                cols = line.split("\t")
                if len(cols) >= 4:
                    key = tuple(cols[:3])
                    if key not in seen_ports:
                        seen_ports.add(key)
                        port_rows.append(tuple(cols))
            self.fill(self.ports_tv, port_rows)
            self.set_status("Firewall info updated", "ok")

        self.bg(fn, done, "Reading firewall...")

    def fw_add(self):
        r = self.form("Add firewall rule", [
            ("action", "Action", "allow", "choice", ["allow", "deny"]),
            ("port", "Port (e.g. 80  or  8000:8100)", "", "text"),
            ("proto", "Protocol", "tcp", "choice", ["tcp", "udp", "any"]),
            ("src", "From IP (optional, blank = anywhere)", "", "text")], ok_text="Add rule")
        if not r:
            return
        port, proto, src = r["port"].strip(), r["proto"], r["src"].strip()
        if not re.match(r"^\d{1,5}(:\d{1,5})?$", port):
            messagebox.showerror("Invalid", "Invalid port.")
            return
        if src and not re.match(r"^[0-9a-fA-F:./]+$", src):
            messagebox.showerror("Invalid", "Invalid IP address.")
            return
        p = "" if proto == "any" else f" proto {proto}"
        if src:
            cmd = f"ufw {r['action']} from {shlex.quote(src)} to any port {port}{p}"
        else:
            cmd = f"ufw {r['action']} {port}" + ("" if proto == "any" else f"/{proto}")
        self.do_cmd(cmd, "Rule added", then=self.refresh_firewall)

    def fw_delete(self):
        v = self.selected_values(self.fw_tv)
        if not v:
            messagebox.showinfo("Firewall", "Select a rule first.")
            return
        if not messagebox.askyesno("Delete rule", f"Delete rule #{v[0]}  ({v[1]}  {v[2]}  {v[3]})?"):
            return
        self.do_cmd(f"ufw --force delete {int(v[0])}", "Rule deleted", then=self.refresh_firewall)

    def fw_enable(self):
        def fn():
            out, _e, _r = self.run_priv("grep -iE '^[[:space:]]*Port[[:space:]]+[0-9]+' /etc/ssh/sshd_config | "
                                        "awk '{print $2}' | head -1")
            return (out.strip() or "22")

        def done(port, err):
            port = port if (not err and port.isdigit()) else "22"
            if not messagebox.askyesno(
                    "Enable firewall",
                    f"This will first allow SSH (port {port}/tcp) so you don't lock yourself out, then enable UFW.\n\n"
                    "Make sure you also allow the other ports you need (80, 443 and your panel port, e.g. 8888).\n\n"
                    "Continue?", icon="warning"):
                return
            self.do_cmd(f"ufw allow {port}/tcp && ufw --force enable", "Firewall enabled", then=self.refresh_firewall)

        self.bg(fn, done)

    def fw_disable(self):
        if messagebox.askyesno("Disable firewall", "Disable UFW? The server will accept connections on all ports."):
            self.do_cmd("ufw disable", "Firewall disabled", then=self.refresh_firewall)

    def f2b_unban(self):
        v = self.selected_values(self.f2b_tv)
        if not v:
            messagebox.showinfo("Fail2ban", "Select a banned IP first.")
            return
        if not re.match(r"^[0-9a-fA-F:.]+$", v[1]) or not re.match(r"^[\w-]+$", v[0]):
            return
        self.do_cmd(f"fail2ban-client set {v[0]} unbanip {v[1]}", f"{v[1]} unbanned", then=self.refresh_firewall)

    def security_block(self):
        v = self.selected_values(self.security_tv)
        if not v:
            messagebox.showinfo("Security", "Select an attacking IP first.")
            return
        ip = v[0]
        if not re.match(r"^[0-9a-fA-F:.]+$", ip):
            messagebox.showerror("Security", "Invalid IP address.")
            return
        if ip in ("127.0.0.1", "::1") or ip.startswith("127."):
            messagebox.showerror("Security", "Refusing to block the loopback address.")
            return

        def fn():  # the address the server sees us connecting from
            out, _e, _r = self.R.run('echo "${SSH_CLIENT%% *}"')
            return out.strip()

        def done(mine, err):
            note = ""
            if getattr(self, "fw_status", "") != "active":
                note = "\n\nNote: UFW is not active, so the rule will be saved but not enforced until you enable it."
            if not err and mine and mine == ip:
                if not self.confirm_typed("This is YOUR address",
                                          f"{ip} is the address you are connected from. Blocking it can lock you "
                                          "out of this server.", "BLOCK"):
                    return
            elif not messagebox.askyesno("Block IP", f"Block {ip} from all inbound connections using UFW?{note}",
                                         icon="warning"):
                return
            q = shlex.quote(ip)
            self.do_cmd(f"ufw insert 1 deny from {q} || ufw deny from {q}", f"{ip} blocked",
                        then=self.refresh_firewall)

        self.bg(fn, done)

    # ================================================================ BACKUPS
    def build_backups(self, parent):
        self.header(parent, "Backups", "Scheduled website and database backups with automatic retention")
        self.toolbar(parent, [("📅 Configure schedule", self.backup_schedule, "Accent.TButton"),
                              ("▶ Run backup now", self.backup_run_now),
                              ("↻ Refresh", self.backups_init)], pady=(6, 8))
        self.backup_status = ttk.Label(parent, text="", style="Muted.TLabel")
        self.backup_status.pack(anchor="w", padx=26, pady=(0, 8))
        ttk.Label(parent, text="Backup files", style="Head.TLabel").pack(anchor="w", padx=26, pady=(4, 4))
        self.backup_tv = self.table(parent, [("date", "Date", 220, "w"), ("size", "Size", 120, "e"),
                                             ("file", "File", 700, "w")], pady=(0, 14))

    def backups_init(self):
        def fn():
            site_out, _e, _r = self.run_priv(
                "ls -d /var/www/*/data/www/*/ /var/www/*/ /home/*/public_html /home/*/domains/*/public_html "
                "2>/dev/null | sort -u")
            dbs = []
            try:
                out = self.mysql_run("SHOW DATABASES;", batch=True)
                dbs = [line.strip() for line in out.splitlines() if line.strip() and line.strip().lower() not
                       in ("information_schema", "performance_schema", "mysql", "sys")]
            except Exception:
                pass
            bdir = "/root/panelless_backups"
            history, _e, _r = self.run_priv(
                f"find {shlex.quote(bdir)} -maxdepth 1 -type f -printf '%T@\\t%s\\t%p\\n' 2>/dev/null "
                "| sort -rn | head -30")
            return site_out.splitlines(), dbs, history

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            sites, dbs, history = res
            self.backup_sites = [p.strip().rstrip("/") for p in sites if p.strip()]
            self.backup_dbs = dbs
            rows = []
            for line in history.splitlines():
                parts = line.split("\t", 2)
                if len(parts) != 3:
                    continue
                try:
                    stamp = float(parts[0])
                    date = dt.datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M")
                except Exception:
                    date = ""
                size = self.human_size(int(parts[1])) if parts[1].isdigit() else parts[1]
                rows.append((date, size, parts[2]))
            self.fill(self.backup_tv, rows)
            self.backup_status.config(text=f"{len(rows)} backup file(s) in /root/panelless_backups")
            self.set_status("Backup inventory refreshed", "ok")

        self.bg(fn, done, "Loading backup settings...")

    def backup_schedule(self):
        sites = getattr(self, "backup_sites", [])
        dbs = getattr(self, "backup_dbs", [])
        r = self.form("Configure automatic backups", [
            ("site", "Website folder", sites[0] if sites else "/var/www/", "combo", sites),
            ("database", "Database (optional)", dbs[0] if dbs else "", "combo", dbs),
            ("schedule", "Schedule", "Daily", "choice", ["Hourly", "Daily", "Weekly", "Monthly"]),
            ("retention", "Keep for (days)", "30", "text")],
            ok_text="Save schedule")
        if not r:
            return
        site = r["site"].strip().rstrip("/")
        db = r["database"].strip()
        if not site or not site.startswith("/"):
            messagebox.showerror("Backup", "Enter a valid absolute website path.")
            return
        if db and not DBNAME_RE.match(db):
            messagebox.showerror("Backup", "Invalid database name.")
            return
        if not r["retention"].isdigit() or int(r["retention"]) < 1:
            messagebox.showerror("Backup", "Retention must be at least 1 day.")
            return
        expressions = {"Hourly": "0 * * * *", "Daily": "0 2 * * *",
                       "Weekly": "0 2 * * 0", "Monthly": "0 3 1 * *"}
        cron_expr = expressions[r["schedule"]]
        retention = int(r["retention"])

        def fn():
            bdir = "/root/panelless_backups"
            script = posixpath.join(bdir, "panelless_backup.sh")
            site_q = shlex.quote(site)
            db_q = shlex.quote(db) if db else ""
            text = (
                "#!/bin/sh\n"
                "# Generated by Panelless. Save the schedule again in Panelless to change it.\n"
                "set -u\n"
                "umask 077\n"
                f"BDIR={shlex.quote(bdir)}\n"
                "mkdir -p \"$BDIR\" && chmod 700 \"$BDIR\"\n"
                "STAMP=$(date +%Y%m%d_%H%M%S)\n"
                f"SITE={site_q}\n"
                f"DB={db_q}\n"
                "RC=0\n"
                "if [ -d \"$SITE\" ]; then\n"
                "  BASE=$(basename \"$SITE\")\n"
                "  OUT=\"$BDIR/site_${STAMP}_${BASE}.tar.gz\"\n"
                "  if ! tar -czf \"$OUT\" -C \"$(dirname \"$SITE\")\" \"$BASE\"; then\n"
                "    echo \"site backup failed: $SITE\" >&2; rm -f \"$OUT\"; RC=1\n"
                "  fi\n"
                "else\n"
                "  echo \"site folder not found: $SITE\" >&2; RC=1\n"
                "fi\n"
                "if [ -n \"$DB\" ]; then\n"
                "  OUT=\"$BDIR/db_${STAMP}_${DB}.sql.gz\"\n"
                "  OK=0\n"
                "  # try the usual root logins until one works (a failed dump must never leave an empty .gz behind)\n"
                "  for AUTH in 'env HOME=/root mysqldump' 'mysqldump --defaults-file=/etc/mysql/debian.cnf' "
                "'mysqldump --no-defaults -uroot'; do\n"
                "    rm -f \"$OUT.rc\"\n"
                "    ( $AUTH --single-transaction --routines --triggers \"$DB\" 2>/dev/null; echo $? > \"$OUT.rc\" ) "
                "| gzip -c > \"$OUT\"\n"
                "    if [ \"$(cat \"$OUT.rc\" 2>/dev/null)\" = 0 ]; then OK=1; break; fi\n"
                "  done\n"
                "  rm -f \"$OUT.rc\"\n"
                "  if [ \"$OK\" != 1 ]; then echo \"database backup failed: $DB\" >&2; rm -f \"$OUT\"; RC=1; fi\n"
                "fi\n"
                # only delete OLD BACKUPS: the script itself lives in this folder and must survive
                f"find \"$BDIR\" -maxdepth 1 -type f \\( -name 'site_*.tar.gz' -o -name 'db_*.sql.gz' \\) "
                f"-mtime +{retention} -delete\n"
                "exit $RC\n"
            )
            out, err, rc = self.run_priv(
                f"mkdir -p {shlex.quote(bdir)} && chmod 700 {shlex.quote(bdir)} && cat > {shlex.quote(script)}",
                stdin=text, timeout=90)
            if rc != 0:
                raise RuntimeError((err or out).strip() or "Could not create backup script")
            line = shlex.quote(cron_expr + " " + script + " # panelless-auto-backup")
            out, err, rc = self.run_priv(
                f"chmod 700 {shlex.quote(script)} && T=$(mktemp) && "
                f"{{ crontab -l 2>/dev/null | grep -v 'panelless-auto-backup'; echo {line}; }} > \"$T\"; "
                "crontab \"$T\"; R=$?; rm -f \"$T\"; exit $R")
            if rc != 0:
                raise RuntimeError((err or out).strip() or "Could not save backup schedule")

        def done(_res, err):
            if err:
                messagebox.showerror("Backup", str(err))
                return
            self.set_status("Automatic backup schedule saved", "ok")
            self.backups_init()

        self.bg(fn, done, "Saving backup schedule...")

    def backup_run_now(self):
        script = "/root/panelless_backups/panelless_backup.sh"
        if not messagebox.askyesno("Run backup", "Create a backup now using the saved backup configuration?", icon="warning"):
            return

        def fn():
            _o, _e, exists = self.run_priv(f"test -f {shlex.quote(script)}")
            if exists != 0:
                raise RuntimeError("No backup is configured yet. Press “Configure schedule” first.")
            out, err, rc = self.run_priv(f"sh {shlex.quote(script)}", timeout=3600)
            if rc != 0:
                raise RuntimeError((err or out).strip() or "Backup failed")

        def done(_res, err):
            if err:
                messagebox.showerror("Backup", str(err))
            else:
                self.set_status("Backup completed", "ok")
            self.backups_init()

        self.bg(fn, done, "Creating backup...")

    # =============================================================== DISK ANALYZER
    def build_disk(self, parent):
        self.header(parent, "Disk Analyzer", "Largest directories and files consuming server storage")
        top = ttk.Frame(parent)
        top.pack(fill="x", padx=24, pady=(6, 8))
        ttk.Label(top, text="Path:").pack(side="left", padx=(0, 8))
        self.disk_path = tk.StringVar(value="/")
        ttk.Entry(top, textvariable=self.disk_path, width=42).pack(side="left")
        ttk.Button(top, text="↻ Analyze", style="Accent.TButton", command=self.disk_refresh).pack(side="left", padx=8)
        ttk.Button(top, text="⬆ Up", command=self.disk_up).pack(side="left")
        self.disk_status = ttk.Label(parent, text="", style="Muted.TLabel")
        self.disk_status.pack(anchor="w", padx=26, pady=(0, 8))
        ttk.Label(parent, text="Largest directories", style="Head.TLabel").pack(anchor="w", padx=26, pady=(4, 4))
        self.disk_dirs_tv = self.table(parent, [("size", "Size", 140, "e"), ("path", "Directory", 780, "w")],
                                       pady=(0, 8), height=12)
        ttk.Label(parent, text="Largest files", style="Head.TLabel").pack(anchor="w", padx=26, pady=(4, 4))
        self.toolbar(parent, [("⬇ Download selected", self.disk_download_selected),
                              ("🗑 Delete selected", self.disk_delete_selected, "Danger.TButton")],
                     pady=(0, 6))
        self.disk_files_tv = self.table(parent, [("size", "Size", 140, "e"), ("path", "File", 780, "w")],
                                        pady=(0, 14), height=12, selectmode="extended")
        self.disk_dirs_tv.bind("<Double-1>", lambda _e: self.disk_drill())

    def disk_init(self):
        # scanning "/" walks the whole disk, so never start it just because the page was opened
        self.disk_status.config(text="Pick a folder and press Analyze. Double-click a directory to go inside it. "
                                     "Scanning “/” can take a few minutes on a big server.")
        self.set_status("Disk Analyzer ready - press Analyze", "muted")

    def disk_drill(self):
        v = self.selected_values(self.disk_dirs_tv)
        if v and len(v) > 1 and v[1].startswith("/") and v[1] != self.disk_path.get().strip():
            self.disk_path.set(v[1])
            self.disk_refresh()

    def disk_up(self):
        cur = self.disk_path.get().strip().rstrip("/") or "/"
        self.disk_path.set(posixpath.dirname(cur) or "/")
        self.disk_refresh()

    def disk_refresh(self):
        path = self.disk_path.get().strip() if hasattr(self, "disk_path") else "/"
        if not path.startswith("/"):
            messagebox.showerror("Disk Analyzer", "Enter an absolute path.")
            return

        def fn():
            q = shlex.quote(path)
            low = "P='nice -n 19'; command -v ionice >/dev/null 2>&1 && P=\"ionice -c3 $P\"; "  # be gentle with production
            dirs, _e, _r = self.run_priv(
                f"{low}$P du -x -B1 --max-depth=1 {q} 2>/dev/null | sort -rn | head -40", timeout=900)
            # only files above 1 MB (sorting every file on the disk can itself fill /tmp); small folders fall back
            files, _e, _r = self.run_priv(
                f"{low}$P find {q} -xdev -type f -size +1M -printf '%s\\t%p\\n' 2>/dev/null | sort -rn | head -40",
                timeout=900)
            if not files.strip():
                files, _e, _r = self.run_priv(
                    f"{low}$P find {q} -xdev -type f -printf '%s\\t%p\\n' 2>/dev/null | sort -rn | head -40",
                    timeout=900)
            return dirs, files

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            dirs, files = res
            dir_rows = []
            for line in dirs.splitlines():
                parts = line.split("\t", 1)
                if len(parts) == 2:
                    dir_rows.append((self.human_size(int(parts[0])) if parts[0].isdigit() else parts[0], parts[1]))
            file_rows = []
            for line in files.splitlines():
                parts = line.split("\t", 1)
                if len(parts) == 2:
                    file_rows.append((self.human_size(int(parts[0])) if parts[0].isdigit() else parts[0], parts[1]))
            self.fill(self.disk_dirs_tv, dir_rows)
            self.fill(self.disk_files_tv, file_rows)
            self.disk_status.config(text=f"Analysis for {path}")
            self.set_status("Disk analysis completed", "ok")

        self.disk_status.config(text=f"Analyzing {path} ... this can take a few minutes on a large disk")
        self.bg(fn, done, "Analyzing disk usage...")

    def disk_selected_files(self):
        if not hasattr(self, "disk_files_tv"):
            return []
        return [self.disk_files_tv.item(item, "values")[1]
                for item in self.disk_files_tv.selection()
                if len(self.disk_files_tv.item(item, "values")) > 1]

    def disk_download_selected(self):
        paths = self.disk_selected_files()
        if not paths:
            messagebox.showinfo("Download", "Select one or more files first.")
            return
        if getattr(self, "disk_download_busy", False):
            messagebox.showinfo("Download", "A disk file download is already running.")
            return
        if self.transfer_cancel_event is not None:
            messagebox.showinfo("Download", "Another download is already running.")
            return
        if len(paths) == 1:
            dest = filedialog.asksaveasfilename(initialfile=posixpath.basename(paths[0]))
            if not dest:
                return
            jobs = [(paths[0], dest)]
        else:
            folder = filedialog.askdirectory(title=f"Save {len(paths)} files into...")
            if not folder:
                return
            jobs = [(p, self.unique_local(os.path.join(folder, posixpath.basename(p)))) for p in paths]

        self.disk_download_busy = True
        count = len(jobs)
        event = self.begin_transfer(f"Downloading {count} selected file(s)...")

        def fn():
            return self.transfer_files(jobs, event)

        def done(res, err):
            self.disk_download_busy = False
            if err:
                self.finish_transfer(event, f"Download failed: {err}", "err")
                self.set_status(f"✖ Download failed: {err}", "err")
                messagebox.showerror("Download failed", str(err))
                return
            completed, total, errors, cancelled = res
            destination = jobs[0][1] if count == 1 else os.path.dirname(jobs[0][1])
            msg = (f"Download cancelled after {completed}/{count} file(s)" if cancelled else
                   f"Downloaded {completed}/{count} file(s) ({self.human_size(total)}) to {destination}")
            self.finish_transfer(event, msg, "warn" if errors or cancelled else "ok")
            if errors:
                messagebox.showwarning("Some downloads failed", "\n".join(errors[:8]))

        self.bg(fn, done, f"Downloading {count} selected file(s)...")

    def disk_delete_selected(self):
        paths = self.disk_selected_files()
        if not paths:
            messagebox.showinfo("Delete", "Select one or more files first.")
            return
        if any(not p.startswith("/") or p == "/" for p in paths):
            messagebox.showerror("Delete", "The selection contains an invalid file path.")
            return
        shown = "\n".join(paths[:6]) + (f"\n... and {len(paths) - 6} more" if len(paths) > 6 else "")
        system_prefixes = ("/usr/", "/bin/", "/sbin/", "/lib", "/etc/", "/boot/", "/opt/", "/var/lib/", "/root/")
        if any(p.startswith(system_prefixes) for p in paths):
            # system / database files: a plain yes-no is too easy to click through
            if not self.confirm_typed("Delete system files",
                                      f"The selection contains system or application files (databases, packages, "
                                      f"configuration). Deleting them can break the server.\n\n{shown}", "DELETE"):
                return
        elif not messagebox.askyesno("Confirm delete",
                                     f"Permanently delete {len(paths)} file(s)?\n\n{shown}", icon="warning"):
            return

        cmd = "rm -f -- " + " ".join(shlex.quote(path) for path in paths)
        self.do_cmd(cmd, f"{len(paths)} file(s) deleted", then=self.disk_refresh,
                    busy=f"Deleting {len(paths)} file(s)...")

    # =============================================================== MAIL
    def build_mail(self, parent):
        ru = self.language == "ru"
        self.header(parent, "Mail" if not ru else "Почта",
                    "Postfix / Exim queue and DNS authentication records" if not ru else
                    "Очередь Postfix / Exim и записи SPF/DKIM/DMARC")
        self.toolbar(parent, [
            ("↻ Refresh", self.mail_refresh, "Accent.TButton"),
            ("▶ Resend selected", self.mail_resend),
            ("🗑 Delete selected", self.mail_delete, "Danger.TButton"),
        ], pady=(6, 8))
        accounts_head = ttk.Frame(parent)
        accounts_head.pack(fill="x", padx=26, pady=(4, 4))
        ttk.Label(accounts_head, text="Email accounts" if not ru else "Почтовые адреса",
                  style="Head.TLabel").pack(side="left")
        self.mail_webmail_url = self.mail_webmail_address()
        self.mail_webmail_link = ttk.Label(accounts_head, text=self.mail_webmail_url, cursor="hand2",
                                           foreground=self.T["accent"])
        self.mail_webmail_link.pack(side="left", padx=(14, 6))
        self.mail_webmail_link.bind("<Button-1>", lambda _e: self.mail_open_webmail())
        ttk.Button(accounts_head, text="Open webmail" if not ru else "Открыть webmail",
                   command=self.mail_open_webmail).pack(side="right")
        self.mail_accounts_tv = self.table(
            parent, [("owner", "User" if not ru else "Пользователь", 220, "w"),
                     ("email", "Email address" if not ru else "Почтовый адрес", 540, "w")],
            pady=(0, 6), height=5)
        self.mail_accounts_tv.bind("<Double-1>", lambda _e: self.mail_open_webmail())

        ttk.Label(parent, text="Message queue" if not ru else "Очередь сообщений",
                  style="Head.TLabel").pack(anchor="w", padx=26, pady=(4, 4))
        self.mail_tv = self.table(parent, [("id", "Queue ID", 180, "w"), ("sender", "Sender", 280, "w"),
                                            ("status", "Status", 560, "w")], pady=(0, 8), height=6)
        top = ttk.Frame(parent)
        top.pack(fill="x", padx=24, pady=(2, 6))
        ttk.Label(top, text="Domain:").pack(side="left")
        self.mail_domain = tk.StringVar()
        ttk.Entry(top, textvariable=self.mail_domain, width=28).pack(side="left", padx=(8, 12))
        ttk.Label(top, text="DKIM selector:").pack(side="left")
        self.mail_selector = tk.StringVar(value="default")
        ttk.Entry(top, textvariable=self.mail_selector, width=16).pack(side="left", padx=(8, 12))
        ttk.Button(top, text="Check DNS", style="Accent.TButton", command=self.mail_dns_check).pack(side="left")
        ttk.Button(top, text="Generate records", command=self.mail_dns_generate).pack(side="left", padx=(6, 0))
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, padx=24, pady=(0, 16))
        self.mail_log = tk.Text(frame, font=self.tfont, wrap="word", state="disabled", bd=0,
                                highlightthickness=0, padx=10, pady=8)
        sb = ttk.Scrollbar(frame, command=self.mail_log.yview)
        self.mail_log.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.mail_log.pack(side="left", fill="both", expand=True)

    def mail_webmail_address(self):
        host = getattr(self, "conn_host", "").strip().strip("[]")
        if ":" in host:
            host = f"[{host}]"
        return f"https://{host}:8888/webmail"

    def mail_open_webmail(self):
        url = self.mail_webmail_address()
        if not getattr(self, "conn_host", "").strip():
            messagebox.showerror("Webmail", "The connected server address is unavailable.")
            return
        if not webbrowser.open(url):
            messagebox.showerror("Webmail", f"Could not open the webmail URL:\n{url}")

    def mail_write(self, text):
        self.mail_log.config(state="normal")
        self.mail_log.delete("1.0", "end")
        self.mail_log.insert("1.0", text)
        self.mail_log.config(state="disabled")

    def mail_refresh(self):
        def fn():
            out, err, rc = self.run_priv(
                "if command -v postqueue >/dev/null 2>&1; then echo 'MAIL_ENGINE=postfix'; postqueue -p; "
                "elif command -v exim >/dev/null 2>&1; then echo 'MAIL_ENGINE=exim'; exim -bp; "
                "else echo 'NO_MAIL_SERVER'; fi")
            logs, _e, _r = self.run_priv(
                "for f in /var/log/mail.log /var/log/mail.err /var/log/maillog; do "
                "[ -r \"$f\" ] && tail -n 250 \"$f\"; done; "
                "journalctl -u postfix -u exim4 -u exim --no-pager -n 250 2>/dev/null")
            accounts, _e, _r = self.run_priv(
                "{ for base in /var/www/*/data/mail /var/vmail /var/mail/vhosts "
                "/home/*/mail /home/*/imap /var/qmail/mailnames; do "
                "[ -d \"$base\" ] || continue; "
                "find -L \"$base\" -mindepth 2 -maxdepth 2 -type d -printf '%P\\n' 2>/dev/null | "
                "while IFS= read -r entry; do "
                "domain=${entry%%/*}; account=${entry#*/}; "
                "case \"$account\" in */*|'') continue;; esac; "
                "case \"$domain\" in *.*) "
                "case \"$base\" in /var/www/*/data/mail) owner=${base#/var/www/}; owner=${owner%%/*};; "
                "/home/*/mail|/home/*/imap) owner=${base#/home/}; owner=${owner%%/*};; "
                "*) owner=$(stat -c %U \"$base/$entry\" 2>/dev/null || echo virtual);; esac; "
                "case \"$account\" in *@*) email=$account;; *) email=$account@$domain;; esac; "
                "printf '%s\\t%s\\n' \"$owner\" \"$email\";; esac; "
                "done; done; "
                "for passwd in /etc/virtual/*/passwd /home/*/etc/*/passwd; do "
                "[ -f \"$passwd\" ] || continue; "
                "case \"$passwd\" in "
                "/etc/virtual/*/passwd) domain=${passwd#/etc/virtual/}; domain=${domain%/passwd}; "
                "owner=$(head -n1 \"/etc/virtual/$domain/owners\" 2>/dev/null || echo DirectAdmin);; "
                "/home/*/etc/*/passwd) rest=${passwd#/home/}; owner=${rest%%/*}; "
                "rest=${rest#*/etc/}; domain=${rest%/passwd};; esac; "
                "awk -F: '$1 !~ /^#/ && $1 != \"\" {print $1}' \"$passwd\" | "
                "while IFS= read -r account; do "
                "case \"$account\" in *@*) email=$account;; *) email=$account@$domain;; esac; "
                "printf '%s\\t%s\\n' \"$owner\" \"$email\"; done; done; "
                "if command -v doveadm >/dev/null 2>&1; then "
                "doveadm user -A 2>/dev/null | awk '$1 ~ /@/ {print \"Dovecot\\t\" $1}'; fi; } | sort -fu")
            return out, logs, accounts

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            queue, logs, accounts = res
            email_rows = []
            seen_accounts = set()
            for line in accounts.splitlines():
                owner, sep, email = line.partition("\t")
                email = email.strip()
                if (sep and re.match(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
                                     r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$", email)
                        and email.lower() not in seen_accounts):
                    seen_accounts.add(email.lower())
                    email_rows.append((owner.strip(), email))
            self.fill(self.mail_accounts_tv, email_rows)
            engine = "postfix" if "MAIL_ENGINE=postfix" in queue else "exim" if "MAIL_ENGINE=exim" in queue else ""
            queue = "\n".join(line for line in queue.splitlines()
                              if not line.startswith("MAIL_ENGINE=") and line != "NO_MAIL_SERVER")
            rows = self.parse_mail_queue(engine, queue)
            self.fill(self.mail_tv, rows)
            self.mail_queue_engine = engine
            text = logs.strip() or "(No mail logs found)"
            self.mail_write(text)
            if email_rows:
                self.set_status(f"{len(email_rows)} email account(s); {len(rows)} queued message(s)", "ok")
            else:
                self.set_status("No email accounts found in common mail stores or Dovecot userdb", "warn")

        self.bg(fn, done, "Reading mail queue...")

    @staticmethod
    def parse_mail_queue(engine, text):
        """-> [(queue_id, sender, status)] from `postqueue -p` or `exim -bp` output."""
        rows = []  # each: [id, sender, details, recipients]
        for raw in text.splitlines():
            if not raw.strip() or raw.startswith("-Queue ID-") or raw.startswith("--"):
                continue
            if engine == "postfix":
                m = re.match(r"^([0-9A-Za-z]{6,})([*!]?)\s+(\d+)\s+(\w{3}\s+\w{3}\s+\d+\s+[\d:]+)\s+(\S.*)$", raw)
                if m:
                    flag = {"*": "active", "!": "on hold"}.get(m.group(2), "queued")
                    rows.append([m.group(1), m.group(5).strip(), f"{flag} · {m.group(4)} · {m.group(3)} B", [], ""])
                elif rows and raw[:1].isspace():
                    line = raw.strip()
                    if line.startswith("("):
                        rows[-1][4] = line.strip("()")
                    else:
                        rows[-1][3].append(line)
            else:  # exim
                m = re.match(r"^\s*(\S+)\s+(\S+)\s+([0-9A-Za-z]{6}-[0-9A-Za-z]{6,11}-[0-9A-Za-z]{2,4})\s+"
                             r"<([^>]*)>\s*(.*)$", raw)
                if m:
                    extra = " · frozen" if "frozen" in m.group(5) else ""
                    rows.append([m.group(3), m.group(4) or "<>", f"age {m.group(1)} · {m.group(2)}{extra}", [], ""])
                elif rows and raw[:1].isspace():
                    rows[-1][3].append(raw.strip())
        result = []
        for qid, sender, details, rcpts, reason in rows:
            status = details
            if rcpts:
                status += " → " + ", ".join(rcpts[:3]) + (f" (+{len(rcpts) - 3})" if len(rcpts) > 3 else "")
            if reason:
                status += f" · {reason}"
            result.append((qid, sender, status))
        return result

    def mail_resend(self):
        v = self.selected_values(self.mail_tv)
        if not v:
            messagebox.showinfo("Mail", "Select a queued message first.")
            return
        queue_id = v[0]
        if not re.match(r"^[A-Za-z0-9.-]+$", queue_id):
            return
        cmd = ("postqueue -i " + shlex.quote(queue_id) if
               getattr(self, "mail_queue_engine", "") == "postfix" else
               "exim -M " + shlex.quote(queue_id))
        self.do_cmd(cmd, f"{queue_id} queued for delivery", then=self.mail_refresh)

    def mail_delete(self):
        v = self.selected_values(self.mail_tv)
        if not v:
            messagebox.showinfo("Mail", "Select a queued message first.")
            return
        queue_id = v[0]
        if not re.match(r"^[A-Za-z0-9.-]+$", queue_id):
            return
        if not messagebox.askyesno("Delete queued mail", f"Delete queue item {queue_id}?"):
            return
        cmd = ("postsuper -d " + shlex.quote(queue_id) if
               getattr(self, "mail_queue_engine", "") == "postfix" else
               "exim -Mrm " + shlex.quote(queue_id))
        self.do_cmd(cmd, f"{queue_id} deleted", then=self.mail_refresh)

    def mail_dns_check(self):
        domain = self.mail_domain.get().strip().rstrip(".")
        selector = self.mail_selector.get().strip()
        if not re.match(r"^(?=.{1,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$",
                        domain):
            messagebox.showerror("Mail", "Enter a valid domain.")
            return
        if not re.match(r"^[A-Za-z0-9-]+$", selector):
            messagebox.showerror("Mail", "Enter a valid DKIM selector.")
            return

        def fn():
            names = [
                ("SPF", domain),
                ("DMARC", "_dmarc." + domain),
                ("DKIM", selector + "._domainkey." + domain),
            ]
            lines = []
            marker = {"SPF": "v=spf1", "DMARC": "v=DMARC1", "DKIM": "p="}
            for label, name in names:
                out, err, rc = self.run_priv(
                    "dig +short TXT " + shlex.quote(name) + " 2>/dev/null || "
                    "host -t TXT " + shlex.quote(name) + " 2>/dev/null")
                found = [ln for ln in out.splitlines() if marker[label].lower() in ln.lower()]
                if found:
                    lines.append(f"✓ {label}  ({name})")
                    lines.extend("    " + ln.strip() for ln in found)
                else:
                    lines.append(f"✗ {label}  ({name})  - not found" +
                                 ("" if out.strip() else "  (or dig/host is not installed on the server)"))
            return "\n".join(lines)

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            self.mail_write(res)
            self.set_status("SPF, DKIM and DMARC DNS records checked", "ok")

        self.bg(fn, done, "Checking DNS records...")

    def mail_dns_generate(self):
        domain = self.mail_domain.get().strip().rstrip(".")
        selector = self.mail_selector.get().strip()
        if not re.match(r"^(?=.{1,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$",
                        domain):
            messagebox.showerror("Mail", "Enter a valid domain.")
            return
        if not re.match(r"^[A-Za-z0-9-]+$", selector):
            messagebox.showerror("Mail", "Enter a valid DKIM selector.")
            return

        def fn():
            records = {}
            for label, name in (("SPF", domain), ("DMARC", "_dmarc." + domain),
                                ("DKIM", selector + "._domainkey." + domain)):
                out, _err, _rc = self.run_priv(
                    "if command -v dig >/dev/null 2>&1; then dig +short TXT " +
                    shlex.quote(name) + "; else echo '__NO_DIG__'; fi")
                records[label] = out.strip()

            key_text, _err, _rc = self.run_priv(
                "for base in /etc/opendkim/keys /etc/dkimkeys /var/lib/dkim /etc/mail/dkim; do "
                "[ -d \"$base\" ] || continue; "
                "find -L \"$base\" -type f -path " +
                shlex.quote("*/" + domain + "/" + selector + ".txt") +
                " -print -quit 2>/dev/null; done | head -n1")
            key_data = ""
            key_path = key_text.strip()
            if key_path:
                key_data, _err, _rc = self.run_priv("cat -- " + shlex.quote(key_path))

            zone, _err, _rc = self.run_priv(
                "if command -v named-checkconf >/dev/null 2>&1; then "
                "named-checkconf -p 2>/dev/null | grep -F " +
                shlex.quote('zone "' + domain + '"') +
                " | head -n1; fi")
            return records, key_data, zone.strip()

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            records, key_data, zone = res
            lines = []
            existing_spf = records["SPF"]
            if existing_spf and "__NO_DIG__" not in existing_spf:
                spf_found = [line for line in existing_spf.splitlines() if "v=spf1" in line]
            else:
                spf_found = []
            if spf_found:
                lines.extend(["SPF already exists; keep it and merge senders if needed:",
                              f"{domain} TXT {spf_found[0]}"])
            else:
                lines.extend(["Suggested SPF (generic; add any external sender include before ~all):",
                              f'{domain} TXT "v=spf1 a mx ~all"'])

            if records["DMARC"] and "__NO_DIG__" not in records["DMARC"]:
                lines.extend(["DMARC already exists:", f"_dmarc.{domain} TXT {records['DMARC']}"])
            else:
                lines.extend(["Suggested DMARC (monitor-only policy):",
                              f'_dmarc.{domain} TXT "v=DMARC1; p=none; rua=mailto:postmaster@{domain}"'])

            key_parts = re.findall(r'"([^"]*)"', key_data)
            key_record = "".join(key_parts) if key_parts else key_data
            key_match = re.search(r"(?:^|;)\s*p=([A-Za-z0-9+/=]+)", key_record)
            dkim_name = f"{selector}._domainkey.{domain}"
            if records["DKIM"] and "__NO_DIG__" not in records["DKIM"]:
                lines.extend(["DKIM already exists:", f"{dkim_name} TXT {records['DKIM']}"])
            elif key_match:
                lines.extend(["DKIM record from the server's existing public key:",
                              f'{dkim_name} TXT "v=DKIM1; k=rsa; p={key_match.group(1)}"'])
            else:
                lines.extend(["DKIM cannot be generated safely yet: no matching public key was found for "
                              f"selector '{selector}'. Configure a DKIM signing key first; do not publish a "
                              "placeholder key."])

            if zone:
                lines.append(f"Local BIND zone detected: {zone}. No DNS changes were made.")
            else:
                lines.append("No local BIND zone detected. Add these records in the domain's DNS provider; "
                             "external DNS changes are not made automatically.")
            self.mail_write("\n".join(lines))
            self.set_status("Suggested DNS records generated; no DNS was changed", "warn")

        self.bg(fn, done, "Generating email DNS records...")

    # =========================================================== PROCESSES
    def build_processes(self, parent):
        ru = self.language == "ru"
        self.header(parent, "Processes" if not ru else "Процессы",
                    "CPU and memory usage" if not ru else "Использование CPU и памяти")
        self.toolbar(parent, [("↻ Refresh", self.processes_refresh, "Accent.TButton"),
                              ("■ Terminate selected", self.processes_terminate, "Danger.TButton")],
                     pady=(6, 8))
        self.processes_tv = self.table(parent, [("pid", "PID", 90, "e"), ("user", "User", 180, "w"),
                                                ("cpu", "CPU %", 100, "e"), ("mem", "Memory %", 110, "e"),
                                                ("stat", "State", 100, "w"), ("command", "Command", 760, "w")],
                                       pady=(0, 14))

    def processes_refresh(self):
        def fn():
            # args already starts with the program name; the filter hides Panelless' own `ps` (it was always row 1)
            out, err, rc = self.run_priv(
                "ps -eo pid=,user=,%cpu=,%mem=,stat=,args= --sort=-%cpu | grep -v -e 'ps -eo pid=,user=' -e 'user=$2; cpu=' | head -100 | "
                "awk '{pid=$1; user=$2; cpu=$3; mem=$4; stat=$5; $1=$2=$3=$4=$5=\"\"; sub(/^ +/,\"\"); "
                "print pid \"\\t\" user \"\\t\" cpu \"\\t\" mem \"\\t\" stat \"\\t\" $0}'")
            return out

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            rows = []
            for line in res.splitlines():
                cols = line.split("\t", 5)
                if len(cols) >= 6:
                    rows.append((cols[0], cols[1], cols[2], cols[3], cols[4], cols[5].strip()))
            self.fill(self.processes_tv, rows)
            self.set_status(f"{len(rows)} processes", "ok")

        self.bg(fn, done, "Reading processes...")

    def processes_terminate(self):
        v = self.selected_values(self.processes_tv)
        if not v:
            messagebox.showinfo("Processes", "Select a process first.")
            return
        pid = v[0]
        if not pid.isdigit():
            return
        if int(pid) <= 1:
            messagebox.showerror("Processes", "PID 1 is the init system and cannot be terminated.")
            return
        r = self.form("Terminate process", [("signal", "Signal", "TERM", "choice",
                                             ["TERM", "KILL", "INT", "HUP"])],
                      ok_text="Terminate", danger=True)
        if not r:
            return
        self.do_cmd(f"kill -{r['signal']} {int(pid)}", f"Signal {r['signal']} sent to PID {pid}",
                    then=self.processes_refresh)

    # ==================================================================== SSL
    def build_ssl(self, parent):
        self.header(parent, "SSL Certificates", "Checks the certificate each site really serves on port 443")
        self.toolbar(parent, [("Check all sites", self.ssl_check_all, "Accent.TButton"),
                              ("Check selected", self.ssl_check_selected)])
        self.ssl_tv = self.table(parent, [("domain", "Domain", 280, "w"), ("exp", "Expires", 150, "center"),
                                          ("days", "Days left", 90, "center"), ("issuer", "Issuer", 260, "w"),
                                          ("state", "Status", 190, "w")])

    def ssl_init(self):
        def then():
            doms = sorted({n.split()[0] for n in self.sites if DOMAIN_RE.match(n.split()[0])})
            self.fill(self.ssl_tv, [(d, "—", "—", "—", "not checked") for d in doms])
            self.set_status(f"{len(doms)} domains. Click “Check all sites”.", "ok")

        self.load_sites(then=then)

    def ssl_check(self, domain):
        out, _e, _r = self.run_priv(
            f"timeout 10 openssl s_client -servername {shlex.quote(domain)} -connect {shlex.quote(domain)}:443 "
            f"</dev/null 2>/dev/null | openssl x509 -noout -enddate -issuer 2>/dev/null", timeout=30)
        m = re.search(r"notAfter=(.+)", out)
        if not m:
            return (domain, "—", "—", "—", "no HTTPS / unreachable"), "bad"
        raw = m.group(1).strip().replace(" GMT", "")
        try:
            end = dt.datetime.strptime(re.sub(r"\s+", " ", raw), "%b %d %H:%M:%S %Y")
        except ValueError:
            return (domain, raw, "?", "?", "unreadable date"), "warn"
        days = (end - dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)).days
        im = re.search(r"issuer=.*?(?:CN\s*=\s*|O\s*=\s*)([^,/\n]+)", out)
        issuer = im.group(1).strip() if im else "?"
        state = "expired" if days < 0 else "renew soon" if days < 14 else "expiring" if days < 30 else "OK"
        tag = "bad" if days < 14 else "warn" if days < 30 else "ok"
        return (domain, end.strftime("%Y-%m-%d"), str(days), issuer, state), tag

    def ssl_run(self, domains):
        def fn():
            for d in domains:
                self.post(lambda d=d: self.set_status(f"Checking {d} ..."))
                row, tag = self.ssl_check(d)
                self.post(lambda row=row, tag=tag: self.ssl_update_row(row, tag))
            return len(domains)

        self.bg(fn, lambda res, err: self.set_status(f"✖ {err}" if err else f"✓ Checked {res} domain(s)",
                                                     "err" if err else "ok"))

    def ssl_update_row(self, row, tag):
        for iid in self.ssl_tv.get_children():
            if self.ssl_tv.item(iid, "values")[0] == row[0]:
                self.ssl_tv.item(iid, values=row, tags=(tag,))
                return

    def ssl_check_all(self):
        self.ssl_run([self.ssl_tv.item(i, "values")[0] for i in self.ssl_tv.get_children()])

    def ssl_check_selected(self):
        v = self.selected_values(self.ssl_tv)
        if v:
            self.ssl_run([v[0]])
        else:
            messagebox.showinfo("SSL", "Select a domain first.")

    # =================================================================== LOGS
    def build_logs(self, parent):
        head = self.header(parent, "Logs", "Read and filter log files, or follow them live")
        bar = ttk.Frame(parent)
        bar.pack(fill="x", padx=24, pady=(6, 6))
        self.v_log_file = tk.StringVar()
        self.log_combo = ttk.Combobox(bar, textvariable=self.v_log_file, state="readonly", width=52)
        self.log_combo.pack(side="left")
        self.log_combo.bind("<<ComboboxSelected>>", lambda e: self.logs_refresh())
        ttk.Label(bar, text="Lines:").pack(side="left", padx=(12, 4))
        self.v_log_n = tk.StringVar(value="300")
        ttk.Combobox(bar, textvariable=self.v_log_n, values=["100", "300", "1000", "3000"], width=6,
                     state="readonly").pack(side="left")
        ttk.Label(bar, text="Filter:").pack(side="left", padx=(12, 4))
        self.v_log_grep = tk.StringVar()
        ent = ttk.Entry(bar, textvariable=self.v_log_grep, width=22)
        ent.pack(side="left")
        ent.bind("<Return>", lambda e: self.logs_refresh())
        ttk.Button(bar, text="↻ Refresh", command=self.logs_refresh, style="Accent.TButton").pack(side="left", padx=8)
        self.v_log_follow = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Follow (every 3 s)", variable=self.v_log_follow).pack(side="left", padx=6)
        self.log_mode = ("file", None)
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, padx=24, pady=(0, 16))
        self.logs_text = tk.Text(frame, font=self.tfont, wrap="none", state="disabled", bd=0, highlightthickness=0,
                                 padx=10, pady=8)
        ys = ttk.Scrollbar(frame, command=self.logs_text.yview)
        xs = ttk.Scrollbar(frame, orient="horizontal", command=self.logs_text.xview)
        self.logs_text.config(yscrollcommand=ys.set, xscrollcommand=xs.set)
        ys.pack(side="right", fill="y")
        xs.pack(side="bottom", fill="x")
        self.logs_text.pack(side="left", fill="both", expand=True)

    def logs_init(self):
        def fn():
            out, _e, _r = self.run_priv(
                "ls -1 /var/log/nginx/*.log /var/log/apache2/*.log /var/log/mysql/*.log /var/log/mariadb/*.log "
                "/var/log/fastpanel2/*.log /var/log/syslog /var/log/auth.log /var/log/fail2ban.log /var/log/ufw.log "
                "/var/www/*/logs/* /var/www/*/data/logs/* 2>/dev/null | sort -u")
            return [l.strip() for l in out.splitlines() if l.strip()]

        def done(res, err):
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            self.log_combo.config(values=res)
            if res and not self.v_log_file.get():
                pref = next((x for x in res if x.endswith("nginx/error.log")), res[0])
                self.v_log_file.set(pref)
                self.logs_refresh()

        self.bg(fn, done, "Looking for log files...")

    def logs_set_journal(self, unit):
        self.log_mode = ("journal", unit)
        self.v_log_file.set(f"journalctl -u {unit}")
        self.logs_refresh()

    def logs_refresh(self):
        if self.logs_busy:
            return
        mode, unit = self.log_mode
        if mode == "journal" and self.v_log_file.get().startswith("journalctl"):
            src = f"journalctl -u {shlex.quote(unit)} --no-pager -n {int(self.v_log_n.get())}"
        else:
            self.log_mode = ("file", None)
            f = self.v_log_file.get()
            if not f:
                return
            src = f"tail -n {int(self.v_log_n.get())} -- {shlex.quote(f)}"
        pat = self.v_log_grep.get().strip()
        cmd = src + (f" | grep -iF -- {shlex.quote(pat)}" if pat else "")
        self.logs_busy = True

        def fn():
            out, err, rc = self.run_priv(cmd, timeout=60)
            return out if (rc == 0 or out) else (err or "(empty)")

        def done(res, err):
            self.logs_busy = False
            if err:
                self.set_status(f"✖ {err}", "err")
                return
            t = self.logs_text
            t.config(state="normal")
            t.delete("1.0", "end")
            for line in res.splitlines()[-3000:]:
                low = line.lower()
                tag = "err" if any(k in low for k in ("error", "fail", "crit", "denied", "fatal")) else \
                    "warn" if "warn" in low else ()
                t.insert("end", line + "\n", tag)
            t.config(state="disabled")
            t.see("end")
            self.set_status(f"Log updated {time.strftime('%H:%M:%S')}", "ok")

        self.bg(fn, done)

    def logs_tick(self):
        if self.current_page == "logs" and self.ssh:
            if self.v_log_follow.get():
                self.logs_refresh()
            self.schedule("logs_job", 3000, self.logs_tick)

    # =============================================================== TERMINAL
    def build_terminal(self, parent):
        ru = self.language == "ru"
        head = self.header(parent, "Терминал" if ru else "Terminal",
                           "Интерактивный SSH-терминал с поддержкой PTY (nano, top и интерактивные команды)" if ru
                           else "Interactive SSH terminal with PTY support (nano, top, sudo, and interactive commands)")
        ttk.Button(head, text="↻ Переподключить" if ru else "↻ Reconnect",
                   command=self.term_restart).pack(side="right")
        ttk.Button(head, text="Очистить экран" if ru else "Clear screen",
                   command=self.term_clear).pack(side="right", padx=(0, 6))
        self.term_info = ttk.Label(parent, text="Открывается интерактивная оболочка..." if ru
                                   else "Opening interactive shell...", style="Muted.TLabel")
        self.term_info.pack(anchor="w", padx=26, pady=(0, 4))
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, padx=24, pady=(6, 6))
        self.term_out = tk.Text(frame, font=self.tfont, wrap="none", bd=0, highlightthickness=0,
                                padx=10, pady=8, insertwidth=2, undo=False)
        ys = ttk.Scrollbar(frame, command=self.term_out.yview)
        xs = ttk.Scrollbar(frame, orient="horizontal", command=self.term_out.xview)
        self.term_out.config(yscrollcommand=ys.set, xscrollcommand=xs.set)
        ys.pack(side="right", fill="y")
        xs.pack(side="bottom", fill="x")
        self.term_out.pack(side="left", fill="both", expand=True)
        self.term_out.bind("<KeyPress>", self.term_keypress)
        self.term_out.bind("<Control-Shift-c>", self.term_copy)
        self.term_out.bind("<Control-Shift-C>", self.term_copy)
        self.term_out.bind("<Control-Shift-v>", self.term_paste)
        self.term_out.bind("<Control-Shift-V>", self.term_paste)
        self.term_out.bind("<<Paste>>", self.term_paste)
        self.term_out.bind("<Configure>", self.term_resize)
        self.term_out.bind("<Button-1>", lambda _e: self.term_out.focus_set(), add="+")
        self.term_tags = set()
        self.term_font_cache = {}
        self.term_out.tag_configure("terminal_default", foreground=self.T["term_fg"],
                                    background=self.T["term_bg"])
        if self.term_channel is not None and not self.term_channel.closed:  # kept alive across a rebuild
            self.term_info.config(text=("Интерактивная оболочка root (sudo)" if self.language == "ru"
                                        else "Interactive root shell (sudo)")
                                  if (self.has_sudo and not self.is_root) else
                                  (f"Интерактивная оболочка: {self.login_user}" if self.language == "ru"
                                   else f"Interactive shell: {self.login_user}"))
            self.after(150, lambda: self.term_render(self.term_snapshot(), self.term_channel))
        else:
            self.term_start()

    def term_focus(self):
        self.term_out.focus_set()
        if self.term_channel is not None and not self.term_channel.closed:
            self.term_render(self.term_snapshot(), self.term_channel)
        elif not self.term_starting:
            self.term_start()

    def term_clear(self):
        self.term_send("\x0c")

    def term_dimensions(self):
        width = max(1, self.term_out.winfo_width() - 24)
        height = max(1, self.term_out.winfo_height() - 20)
        char_width = max(1, self.tfont.measure("M"))
        line_height = max(1, self.tfont.metrics("linespace"))
        cols = max(40, min(240, width // char_width))
        rows = max(12, min(80, height // line_height))
        if width <= 2 or height <= 2:
            return 100, 30
        return cols, rows

    def term_start(self):
        if self.term_starting or (self.term_channel is not None and not self.term_channel.closed):
            return
        if not self.ssh or not self.ssh.get_transport() or not self.ssh.get_transport().is_active():
            self.term_info.config(text="SSH-соединение не активно." if self.language == "ru"
                                  else "SSH connection is not active.")
            return
        if pyte is None:
            self.term_info.config(text="Install the terminal emulator:  pip install pyte")
            return
        self.term_starting = True
        self.term_info.config(text="Открывается интерактивный PTY..." if self.language == "ru"
                              else "Opening interactive PTY...")
        cols, rows = self.term_dimensions()

        def open_shell():
            channel = self.ssh.get_transport().open_session(timeout=20)
            try:
                channel.get_pty(term="xterm-256color", width=cols, height=rows)
                if self.is_root:
                    command = 'exec "${SHELL:-/bin/bash}" -l'
                    prompt = password = ""
                elif self.has_sudo and self.sudo_pw:
                    prompt = "__PANELLESS_SUDO_PROMPT__"
                    command = f"sudo -S -k -p {shlex.quote(prompt)} -s"
                    password = self.sudo_pw
                elif self.has_sudo:
                    prompt = password = ""
                    command = "sudo -n -s"
                else:
                    prompt = password = ""
                    command = 'exec "${SHELL:-/bin/bash}" -l'
                channel.exec_command(command)
                screen = pyte.HistoryScreen(cols, rows, history=1000)
                stream = pyte.Stream(screen)
                self.post(lambda: self.term_connected(channel, screen, stream, prompt, password))
            except Exception:
                channel.close()
                raise

        def done(_res=None, err=None):
            if err:
                self.term_starting = False
                if self.language == "ru":
                    self.term_info.config(text=f"Не удалось открыть интерактивный терминал: {err}")
                    self.set_status(f"✖ Ошибка подключения терминала: {err}", "err")
                else:
                    self.term_info.config(text=f"Could not open interactive terminal: {err}")
                    self.set_status(f"✖ Terminal connection failed: {err}", "err")

        threading.Thread(
            target=lambda: self._term_open_worker(open_shell, done), daemon=True).start()

    def _term_open_worker(self, open_shell, done):
        try:
            open_shell()
        except Exception as e:
            self.post(lambda e=e: done(err=e))

    def term_connected(self, channel, screen, stream, prompt, password):
        self.term_starting = False
        self.term_channel = channel
        self.term_screen = screen
        self.term_stream = stream
        self.term_stop_event = threading.Event()
        self.term_last_size = (screen.columns, screen.lines)
        self.term_sudo_prompt = prompt
        self.term_sudo_password = password
        if self.language == "ru":
            self.term_info.config(text=(f"Интерактивная оболочка: {self.login_user}"
                                        if self.is_root or not self.has_sudo
                                        else "Интерактивная оболочка root (sudo)"))
        else:
            self.term_info.config(text=(f"Interactive shell: {self.login_user}" if self.is_root or not self.has_sudo
                                        else "Interactive root shell (sudo)"))
        self.term_render(self.term_snapshot(), channel)
        self.term_out.focus_set()
        self.term_reader_thread = threading.Thread(
            target=self.term_reader, args=(channel, screen, stream, self.term_stop_event), daemon=True)
        self.term_reader_thread.start()
        self.set_status("Интерактивный SSH-терминал подключен" if self.language == "ru"
                        else "Interactive SSH terminal connected", "ok")

    def term_snapshot(self, screen=None):
        with self.term_lock:
            if screen is None:
                screen = self.term_screen
            if screen is None:
                return None
            rows = []
            for y in range(screen.lines):
                row = screen.buffer[y]
                runs, last_style, text = [], None, []
                for x in range(screen.columns):
                    cell = row[x]
                    style = (cell.fg, cell.bg, cell.bold, cell.underscore, cell.italics,
                             cell.strikethrough, cell.reverse)
                    if last_style is not None and style != last_style:
                        runs.append(("".join(text), last_style))
                        text = []
                    text.append(cell.data or " ")
                    last_style = style
                if text:
                    runs.append(("".join(text), last_style))
                rows.append(tuple(runs))
            cursor = (screen.cursor.x, screen.cursor.y, screen.cursor.hidden)
            return tuple(rows), cursor

    def term_reader(self, channel, screen, stream, stop_event):
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        prompt = self.term_sudo_prompt
        password = self.term_sudo_password
        prompt_pending = bool(prompt and password)
        prompt_buffer = ""
        while not stop_event.is_set() and not channel.closed:
            try:
                if channel.recv_ready():
                    data = channel.recv(32768)
                    if not data:
                        break
                    text = decoder.decode(data)
                    if prompt_pending:
                        prompt_buffer += text
                        match = prompt_buffer.find(prompt)
                        if match >= 0:
                            text = prompt_buffer[:match] + prompt_buffer[match + len(prompt):]
                            prompt_buffer = ""
                            prompt_pending = False
                            channel.sendall((password + "\n").encode("utf-8"))
                        else:
                            keep = 0
                            for size in range(1, min(len(prompt), len(prompt_buffer)) + 1):
                                if prompt_buffer.endswith(prompt[:size]):
                                    keep = size
                            text = prompt_buffer[:-keep] if keep else prompt_buffer
                            prompt_buffer = prompt_buffer[-keep:] if keep else ""
                    if text:
                        with self.term_lock:
                            stream.feed(text)
                            snapshot = self.term_snapshot(screen)
                        self.post(lambda snapshot=snapshot, channel=channel:
                                  self.term_render(snapshot, channel))
                else:
                    if channel.exit_status_ready():
                        break
                    stop_event.wait(0.02)
            except Exception as e:
                if not stop_event.is_set():
                    self.post(lambda e=e, channel=channel: self.term_reader_error(channel, e))
                break
        self.post(lambda channel=channel: self.term_reader_finished(channel))

    def term_reader_error(self, channel, error):
        if self.term_channel is channel:
            if self.language == "ru":
                self.term_info.config(text=f"Ошибка чтения терминала: {error}")
                self.set_status(f"✖ Ошибка чтения терминала: {error}", "err")
            else:
                self.term_info.config(text=f"Terminal read failed: {error}")
                self.set_status(f"✖ Terminal read failed: {error}", "err")

    def term_reader_finished(self, channel):
        if self.term_channel is channel:
            self.term_channel = None
            if self.language == "ru":
                self.term_info.config(text="Терминал отключен. Нажмите «Переподключить», чтобы открыть новую оболочку.")
                self.set_status("Интерактивный терминал отключен", "warn")
            else:
                self.term_info.config(text="Terminal disconnected. Choose Reconnect to open a new shell.")
                self.set_status("Interactive terminal disconnected", "warn")

    def term_color(self, color):
        if color == "default":
            return None
        named = {
            "black": "#000000", "red": "#cd0000", "green": "#00cd00", "brown": "#cdcd00",
            "blue": "#0000ee", "magenta": "#cd00cd", "cyan": "#00cdcd", "white": "#e5e5e5",
            "brightblack": "#7f7f7f", "brightred": "#ff0000", "brightgreen": "#00ff00",
            "brightyellow": "#ffff00", "brightblue": "#5c5cff", "brightmagenta": "#ff00ff",
            "brightcyan": "#00ffff", "brightwhite": "#ffffff",
        }
        if color in named:
            return named[color]
        if color.startswith("#") and len(color) == 7:
            return color
        if color.isdigit():
            value = int(color)
            palette = ["#000000", "#800000", "#008000", "#808000", "#000080", "#800080",
                       "#008080", "#c0c0c0", "#808080", "#ff0000", "#00ff00", "#ffff00",
                       "#0000ff", "#ff00ff", "#00ffff", "#ffffff"]
            if value < 16:
                return palette[value]
            if value < 232:
                value -= 16
                levels = (0, 95, 135, 175, 215, 255)
                return "#{:02x}{:02x}{:02x}".format(
                    levels[value // 36], levels[(value // 6) % 6], levels[value % 6])
            if value < 256:
                shade = 8 + (value - 232) * 10
                return "#{0:02x}{0:02x}{0:02x}".format(shade)
        return None

    def term_style_tag(self, style):
        fg, bg, bold, underline, italics, strike, reverse = style
        if reverse:
            fg, bg = bg, fg
        key = (fg, bg, bold, underline, italics, strike)
        tag = "term_" + "_".join(str(part) for part in key)
        if tag not in self.term_tags:
            options = {}
            foreground = self.term_color(fg)
            background = self.term_color(bg)
            if foreground:
                options["foreground"] = foreground
            if background:
                options["background"] = background
            if bold or italics:
                font_key = (bold, italics)
                if font_key not in self.term_font_cache:
                    actual = self.tfont.actual()
                    self.term_font_cache[font_key] = tkfont.Font(
                        family=actual["family"], size=actual["size"],
                        weight="bold" if bold else "normal",
                        slant="italic" if italics else "roman")
                options["font"] = self.term_font_cache[font_key]
            if underline:
                options["underline"] = True
            if strike:
                options["overstrike"] = True
            self.term_out.tag_configure(tag, **options)
            self.term_tags.add(tag)
        return tag

    def term_render(self, snapshot, channel=None):
        if snapshot is None or not hasattr(self, "term_out"):
            return
        if channel is not None and self.term_channel is not channel:
            return
        rows, cursor = snapshot
        self.term_out.delete("1.0", "end")
        for y, row in enumerate(rows):
            for text, style in row:
                self.term_out.insert("end", text, self.term_style_tag(style))
            if y < len(rows) - 1:
                self.term_out.insert("end", "\n")
        x, y, hidden = cursor
        self.term_out.mark_set("insert", f"{min(y, len(rows) - 1) + 1}.{x}")
        self.term_out.config(insertontime=0 if hidden else 600)

    def term_send(self, text):
        channel = self.term_channel
        if channel is None or channel.closed:
            return
        try:
            channel.sendall(text.encode("utf-8"))
        except Exception as e:
            self.term_reader_error(channel, e)

    def term_keypress(self, event):
        state = event.state
        ctrl, shift = bool(state & 0x4), bool(state & 0x1)
        key = event.keysym
        if ctrl and shift and key.lower() == "c":
            return self.term_copy(event)
        if ctrl and shift and key.lower() == "v":
            return self.term_paste(event)
        if ctrl:
            control_keys = {
                "bracketleft": "\x1b", "backslash": "\x1c", "bracketright": "\x1d",
                "asciicircum": "\x1e", "underscore": "\x1f", "question": "\x7f",
            }
            if key.lower() == "space":
                self.term_send("\x00")
            elif len(key) == 1 and "a" <= key.lower() <= "z":
                self.term_send(chr(ord(key.lower()) - ord("a") + 1))
            elif key in control_keys:
                self.term_send(control_keys[key])
            return "break"
        sequences = {
            "Return": "\r", "KP_Enter": "\r", "BackSpace": "\x7f", "Tab": "\t",
            "Escape": "\x1b", "Up": "\x1b[A", "Down": "\x1b[B", "Right": "\x1b[C", "Left": "\x1b[D",
            "Home": "\x1b[H", "End": "\x1b[F", "Insert": "\x1b[2~", "Delete": "\x1b[3~",
            "Prior": "\x1b[5~", "Next": "\x1b[6~", "F1": "\x1bOP", "F2": "\x1bOQ",
            "F3": "\x1bOR", "F4": "\x1bOS", "F5": "\x1b[15~", "F6": "\x1b[17~",
            "F7": "\x1b[18~", "F8": "\x1b[19~", "F9": "\x1b[20~", "F10": "\x1b[21~",
            "F11": "\x1b[23~", "F12": "\x1b[24~",
        }
        if key in sequences:
            self.term_send(sequences[key])
        elif event.char and event.char >= " ":
            self.term_send(event.char)
        return "break"

    def term_copy(self, _event=None):
        try:
            selected = self.term_out.get("sel.first", "sel.last")
        except tk.TclError:
            return "break"
        self.clipboard_clear()
        self.clipboard_append(selected)
        return "break"

    def term_paste(self, _event=None):
        try:
            text = self.clipboard_get()
        except tk.TclError:
            return "break"
        self.term_send(text.replace("\r\n", "\n").replace("\n", "\r"))
        return "break"

    def term_resize(self, event):
        channel, screen = self.term_channel, self.term_screen
        if channel is None or channel.closed or screen is None:
            return
        cols, rows = self.term_dimensions()
        if (cols, rows) == self.term_last_size:
            return
        try:
            with self.term_lock:
                screen.resize(lines=rows, columns=cols)
                self.term_last_size = (cols, rows)
                snapshot = self.term_snapshot(screen)
            channel.resize_pty(width=cols, height=rows)
            self.term_render(snapshot, channel)
        except Exception as e:
            self.term_reader_error(channel, e)

    def term_restart(self):
        self.term_disconnect()
        self.term_start()

    def term_disconnect(self):
        stop_event, channel = self.term_stop_event, self.term_channel
        if stop_event:
            stop_event.set()
        self.term_channel = None
        if channel:
            try:
                channel.close()
            except Exception:
                pass
        self.term_screen = self.term_stream = None
        self.term_starting = False
        if getattr(self, "term_info", None):
            try:
                self.term_info.config(text="Терминал отключен." if self.language == "ru"
                                      else "Terminal disconnected.")
            except tk.TclError:
                pass

    # ================================================================== close
    def on_close(self):
        dirty = [p for p, i in self.tabs.items() if i["dirty"]]
        if dirty and not messagebox.askyesno("Exit", f"{len(dirty)} file(s) have unsaved changes. Exit anyway?"):
            return
        for path in list(self.media_windows):
            self.close_media_viewer(path)
        self.remove_my_cnf()
        self.sudo_pw = ""
        self.term_disconnect()
        try:
            self.sftp.close()
            self.ssh.close()
        except Exception:
            pass
        self.destroy()


if __name__ == "__main__":
    App().mainloop()