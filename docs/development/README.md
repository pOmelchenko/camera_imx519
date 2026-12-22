# Разработка подключения

Маршруты собраны по классу и конкретной плате:
[целевые платформы](../../target/README.md), [SBC](../../target/sbc/README.md),
[микроконтроллеры](../../target/mcu/README.md).
Команды, код и результаты конкретного подключения находятся в каталоге
его платформы. `docs/reference` содержит общий контракт камеры,
а `docs/vendor` — исходные документы.

## Статус работы

Разбор источников, сборка и проверка на устройстве фиксируются отдельно.
Для [Q6A](../../target/sbc/radxa_dragon_q6a/README.md) собраны оба модуля и проверены оверлеи на DTB ядра Radxa. [Протоколы CAM3](../guides/sbc/radxa_dragon_q6a.md) фиксируют 9/9 запусков RAW10 при 100 кГц и отдельную проверку потока при 400 кГц. Локальная сборка или наличие исходников зависимости
не доказывают получение изображения.

Для результата нужно указать:

- маркировку камеры, ревизию PCB, объектив, кабель и поконтактную схему;
- модель/ревизию хоста, разъём, ОС, ядро/SDK, boot firmware при необходимости;
- commit драйвера, device tree, userspace, tuning и нужные патчи;
- точные команды, фактический формат, crop, разрешение и частоту;
- первый кадр, экспозицию/gain/фокус, продолжительность потока, потери и ошибки;
- ограничения, способ восстановления конфигурации и следующие проверки.

После физической проверки инструкция помещается в
`docs/guides/sbc/<board>.md` или `docs/guides/mcu/<board>.md` и связывается
с кодом/патчами из `target`. Там описывается действующий рабочий путь.
Хронология остаётся в Git; даты и версии сохраняются у источников и результатов.
Тяжёлые кадры, логи, сборки и зависимости не входят в Git: здесь достаточно
компактного результата со ссылкой и хешем внешнего артефакта.

## Qualification issues

- Installed CAM3 profile · [#6](https://github.com/pOmelchenko/camera_imx519/issues/6)
- Additional focus modes · [#7](https://github.com/pOmelchenko/camera_imx519/issues/7)

Check the linked issues for scope, prerequisites and current decisions.
Only the documented test configuration carries a hardware result.

## Q6A autofocus pause

The [offline regression for #12](https://github.com/pOmelchenko/camera_imx519/issues/12)
builds the AF algorithm from the [runtime patches](../../target/sbc/radxa_dragon_q6a/libcamera)
with a host C++17 compiler and test doubles for the libcamera interfaces.
Run `python3 -m unittest discover -s tests -p test_af_pause.py -v` from the
repository root with Git and `c++` on PATH.

In continuous mode a deferred pause stays pending during the scan. The
frame that reports phase convergence must report both `Focused` and
`Paused`. The test checks that the lens stays put until `Resume` and
covers immediate pause and contrast fallback. Qualification on CAM3
remains in [#7](https://github.com/pOmelchenko/camera_imx519/issues/7).
