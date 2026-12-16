# Состав сборки 1.1

| Каталог | Происхождение и изменения |
| --- | --- |
| engines/design | [Tallmann999/Game-Design-Analyzer-Decomposition-](https://github.com/Tallmann999/Game-Design-Analyzer-Decomposition-/tree/956f6cabfc3276c102efa73ccfd79dc4d374da33), версия инструмента 2.2.0. Сохранены Python-модули и шаблоны. В atlas.py добавлены необязательные вызовы для медиа, объектов Unity и полей конфигурации. |
| engines/video | [Tallmann999/Gameplay-video-analyzer](https://github.com/Tallmann999/Gameplay-video-analyzer/tree/41005b33f93e9d5cafa12e37462f36179755a26a/.agents/skills/videokonverter), модуль videokonverter с исходными сценариями, схемой и контрактом. |
| engines/roblox | Roblox Game Audit v2.0.0 со сборщиками и документацией. Включён учебный пример park-demo. Автоподбор профилей из общей папки отключён. |
| web | Собственный интерфейс для четырёх страниц. В просмотрщик встроен [Three.js 0.185.0](https://github.com/mrdoob/three.js/tree/r185) и его загрузчики. См. [лицензию MIT](web/THREE-LICENSE.txt). |
| studio, decompose.py, launcher.py, tests | Объединение результатов, обзор, экспорт и генерируемые учебные материалы. |

Исходные инструкции внутри engines относятся к своим отдельным инструментам. Используйте [общую инструкцию](README.md) для этой сборки. Общая лицензия на публикацию от имени владельца не назначена. Перед открытой публикацией владелец определяет условия для собственных материалов. Лицензии сторонних компонентов сохраняются.

- [Lune под Windows x64, уведомление и исходный код](engines/roblox/runtime/windows-x64/NOTICE.txt) и [MPL 2.0](engines/roblox/runtime/windows-x64/LICENSE.txt).
- [Лицензия XlsxWriter](engines/roblox/vendor/XlsxWriter-LICENSE.txt) и [метаданные](engines/roblox/vendor/XlsxWriter-METADATA.txt).
- Библиотеки из requirements.txt ставятся на машине пользователя с соответствующими лицензиями. Сама среда Python, FFmpeg, FFprobe, Whisper и веса распознавания в репозитории отсутствуют. Для пересборки просмотрщика esbuild устанавливается отдельно через package.json.
