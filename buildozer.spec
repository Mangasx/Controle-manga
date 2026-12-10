[app]
title = Manga Controle Universal
package.name = mangauniversal
package.domain = br.manga
source.dir = .
source.include_exts = py
version = 1.0
requirements = python3,websocket-client
icon.filename = %(source.dir)s/icon.png
orientation = portrait
fullscreen = 0
p4a.bootstrap = webview
p4a.port = 8000
p4a.branch = v2024.01.21
android.ndk = 25b
android.api = 33
android.permissions = INTERNET
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True

[buildozer]
log_level = 2
