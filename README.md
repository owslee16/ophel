# Ophel для omp

Пакет для агента [omp](https://github.com/can1357/oh-my-pi): навыки студии Ophel, свежая документация библиотек и
подключение моделей Ophel. Проще всего поставить всё сразу на сайте — https://ophellabs.space.

Вручную, если omp уже есть:

```
omp plugin marketplace add owslee16/ophel
omp plugin install ophel@ophel
omp config set marketplace.autoUpdate auto
```

Модели Ophel подключаются после входа на сайте. Без них пакет даёт навыки и документацию.

Выпуск новой версии: поднять `version` в `.omp-plugin/marketplace.json`, `plugins/ophel/package.json` и
`plugins/ophel/.claude-plugin/plugin.json`, `python3 tools/check.py`, тег `vX.Y.Z`. Установленный omp подтянет её сам.
