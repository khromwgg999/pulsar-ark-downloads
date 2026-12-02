# Независимое GUI-ревью

Сценарий `review.gd` использует настоящую маршрутизацию `Viewport.push_input`.
`spy.gd` записывает намерения на границе нижнего транспорта; серверное принятие
не подменяется и проверяется отдельно постоянным HUD HTTP-сценарием.

`integration-review-before-map.json` сохраняет воспроизведение обрезки мини-карты
до исправления. Итог в `integration-review.json`:28 проверок пройдены; три профиля
мини-карты доступны целиком. `source_sha256.json` относится к финальному повтору.

Для воспроизведения: скопировать текущий аддон в addons/pulsarark_visuals
временного проекта, два GDScript в корень, публичный ControlsValidationSession
snapshot в snapshot.json. Пути результата задаются самим harness.
Это headless-проверка геометрии и GUI, не PNG/Android/physical-touch.
