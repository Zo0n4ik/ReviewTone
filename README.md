# ReviewTone Agro в браузере

Сайт https://zo0n4ik.github.io/ReviewTone/ запускает Flask и SQLite внутри Web Worker через Pyodide. Файлы пользователя остаются в хранилище сайта в текущем профиле браузера. Демо и личные записи хранятся отдельно. Для переноса данных скачайте резервную копию в настройках. Очистка данных сайта удаляет записи.

Ветка main содержит исходный проект. Для сборки application.zip установите зависимости main в Python 3.13 и запустите python build.py с путём к папке проекта. Веса model.json соответствуют модели d00a04048820. Для локального запуска этой ветки используйте python -m http.server 8080 --bind 127.0.0.1 и http://127.0.0.1:8080/.

Данные WB Review Dataset, Hplss / ProphetSunboy, https://huggingface.co/datasets/Hplss/wb-review-dataset, выборка пищевых продуктов и производные данные по CC BY-NC-SA 4.0, https://creativecommons.org/licenses/by-nc-sa/4.0/. Учебное некоммерческое использование. Подробности в MODEL_REPORT.md основной ветки.

Runtime binaries from https://cdn.jsdelivr.net/pyodide/v0.29.3/full/ (Pyodide, MPL 2.0, source https://github.com/pyodide/pyodide/tree/0.29.3). Python package license files are included in application.zip. Python 3.13.2 https://docs.python.org/3.13/license.html. Includes OpenSSL software developed by the OpenSSL Project for use in the OpenSSL Toolkit https://www.openssl.org/ and cryptographic software written by Eric Young.
