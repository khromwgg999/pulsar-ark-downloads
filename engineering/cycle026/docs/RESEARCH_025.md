# Применённые источники — управление Godot

Дата обращения: 2 декабря 2026. Локальная проверка: Godot 4.7.2.
Версия оригинального клиента остаётся неизвестной. Ссылки `stable` изменяются;
при переносе необходимо сверить API с фактической версией проекта.

| Первичный источник | Применённое решение | Проверка |
|---|---|---|
| [Using InputEvent](https://docs.godotengine.org/en/stable/tutorials/inputs/inputevent.html) | GUI получает локальные действия через `_gui_input`; глобальное наблюдение пальцев не поглощает события. Shortcuts игнорируют редактирование текста. | HUD не отправляет старый мировой приказ, оба порядка HUD/map multitouch, text focus |
| [InputEventScreenTouch](https://docs.godotengine.org/en/stable/classes/class_inputeventscreentouch.html) | Учитывать `index`, `pressed`, `canceled`; завершать лишь известный жест. | canceled, неизвестный release, несколько пальцев |
| [InputEvent](https://docs.godotengine.org/en/stable/classes/class_inputevent.html) | Одинаково фильтровать `DEVICE_ID_EMULATION` в 2D и 3D. | Реальная мышь с эмулированными touch/drag, отсутствие двойного приказа |
| [Camera3D](https://docs.godotengine.org/en/stable/classes/class_camera3d.html) | Ground picking использует origin+normal луча; рамка проецирует видимые модели через `unproject_position` и учитывает размеры SubViewport. | Выбор после pan/zoom, собственная промежуточная модель выбирает актуальную клетку |
| [InputEventScreenDrag](https://docs.godotengine.org/en/stable/classes/class_inputeventscreendrag.html) | Координаты попадания берутся в пространстве соответствующего viewport. Не смешивать screen-relative чувствительность с local picking. | Поле/viewport разного размера; отмена при resize |
| [Using Viewports](https://docs.godotengine.org/en/stable/tutorials/rendering/viewports.html) | Миникарта остаётся лёгким 2D Control из авторизованного снимка; дополнительного 3D прохода нет. | Повтор снимка сохраняет текстуру и поверхность |

Линейная интерполяция своих уже полученных шагов и консервативный snap противника
— проектное решение для текущей клеточной симуляции, а не готовая механика RTS
из документации движка. Оно проверяется отдельно от графической приёмки.

Переход на новые плагины, движок или платные сервисы для данного среза не нужен.
Применены существующий личный навык Pulsar Ark Production и проектные инструкции
Godot Engineering, Mobile RTS selection and formation commands, Mobile Performance.
