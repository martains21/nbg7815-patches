# Резервное копирование Zyxel Armor G5

Все команды выполняются **на компьютере** в Bash (macOS, Linux или WSL).
Замените адрес на свой. При первом подключении сверьте отпечаток ключа SSH
с доверенным источником. При смене среды загрузки он может измениться.
Для каждого запуска используйте новый каталог на зашифрованном диске вне
репозитория. Архивы содержат пароли, закрытые ключи и данные устройства.
Не загружайте их в GitHub, чаты или облачные журналы.

## Настройки и список пакетов

В работающем OpenWrt откройте **System → Backup / Flash Firmware → Generate archive**.
Для восстановления на совместимой версии выберите **Upload archive**.
Штатный sysupgrade сохраняет файлы по правилам OpenWrt. Для добавления
своих файлов используйте /etc/sysupgrade.conf. Состав можно проверить
командой ниже. В нашей сборке настройки вентилятора, RGB и CPU лежат
в /etc/config/nbg7815, Wi-Fi в /etc/config/wireless, сеть в /etc/config/network.
Модуль Bluetooth добавляет /etc/bluetooth/ к списку сохранения.

Для выгрузки вместе со списком установленных пакетов выполните блок целиком.
Список пакетов не содержит их исполняемые файлы и не переустанавливает их.

```bash
(
  set -eu
  umask 077
  router=root@192.168.1.1
  mkdir settings-g5
  cd settings-g5
  ssh -T "$router" 'sysupgrade -l' > files.txt
  ssh -T "$router" 'sysupgrade -k -b -' > settings.tar.gz.part
  gzip -t settings.tar.gz.part
  tar -tzf settings.tar.gz.part > contents.txt
  mv settings.tar.gz.part settings.tar.gz
  echo "Готово. Сверьте contents.txt с нужными настройками."
)
```

Сохраните настройки **до** перехода в initramfs. Временная система
не видит сохранённую конфигурацию так же, как установленная.

## Образ пользовательской области eMMC

Команда читает весь /dev/mmcblk0 вместе с GPT и обоими слотами прошивки.
Она не включает отдельную SPI NOR, аппаратные boot-разделы eMMC или RPMB.
Для согласованного снимка загрузите подходящий initramfs в ОЗУ, без записи
на устройство. Подключитесь по кабелю. Убедитесь, что eMMC не используется
монтированиями, loop-устройствами, swap или другими процессами.
Проверьте вывод следующей команды и свободное место на компьютере
(рекомендуется не менее 5 ГиБ). Если есть сомнения, остановитесь.

```bash
ssh -T root@192.168.1.1 'cat /tmp/sysinfo/board_name /proc/partitions /proc/mounts /proc/swaps; losetup -a'
```

Для передачи используйте SSH без псевдотерминала. Файл создаётся сразу
на компьютере. Временный файл на роутере и USB-накопитель не нужны.
Повторное чтение с роутера проверяет SHA256 и может занять несколько минут.

```bash
(
  set -eu
  umask 077
  router=root@192.168.1.1
  mkdir emmc-g5
  cd emmc-g5
  sectors=$(ssh -T "$router" '
    set -e
    test "$(cat /tmp/sysinfo/board_name)" = zyxel,nbg7815
    test "$(cat /sys/block/mmcblk0/device/type)" = MMC
    test -b /dev/mmcblk0
    grep -Eq "^[^ ]+ / (tmpfs|rootfs|ramfs) " /proc/mounts
    if grep -Eq "mmcblk0|/dev/loop| /overlay " /proc/mounts /proc/swaps; then exit 1; fi
    cat /sys/block/mmcblk0/size')
  case "$sectors" in ''|*[!0-9]*) exit 1 ;; esac
  test "$sectors" -gt 0
  ssh -T "$router" 'cat /dev/mmcblk0' > emmc.img.part
  test "$(wc -c < emmc.img.part)" -eq "$((sectors * 512))"
  ssh -T "$router" 'sha256sum /dev/mmcblk0' > source.sha256
  read -r hash device < source.sha256
  test "$device" = /dev/mmcblk0
  printf '%s  emmc.img.part\n' "$hash" > check.sha256
  if command -v sha256sum >/dev/null; then sha256sum -c check.sha256
  else shasum -a 256 -c check.sha256; fi
  mv emmc.img.part emmc.img
  printf '%s  emmc.img\n' "$hash" > SHA256SUMS
  echo "Проверено. Сохраните emmc.img и SHA256SUMS."
)
```

При обрыве, несовпадении размера или хеша образ с расширением .part
не пригоден для восстановления. Не прошивайте сырой дамп через LuCI.

## SPI NOR и калибровка

В той же временной среде отдельно сохраните доступные разделы SPI NOR.
Имена берутся из /proc/mtd именно вашего устройства. Включая 0:art,
0:bootconfig и загрузчики, они относятся к конкретному экземпляру.
Это копии экспортированных MTD-разделов. Между ними могут оставаться
промежутки, поэтому простой склейкой получить образ всего чипа нельзя.

```bash
(
  set -eu
  umask 077
  router=root@192.168.1.1
  mkdir spi-g5
  cd spi-g5
  ssh -T "$router" 'cat /proc/mtd' > partitions.txt
  grep -q '"0:art"' partitions.txt
  while read -r name size erase label; do
    case "$name" in mtd[0-9]*:) ;; *) continue ;; esac
    part=${name%:}
    [[ "$part" =~ ^mtd[0-9]+$ && "$size" =~ ^[0-9a-fA-F]+$ ]] || exit 1
    ssh -nT "$router" "cat /dev/${part}ro" > "$part.bin.part"
    test "$(wc -c < "$part.bin.part")" -eq "$((16#$size))"
    mv "$part.bin.part" "$part.bin"
  done < partitions.txt
  if command -v sha256sum >/dev/null; then sha256sum *.bin > SHA256SUMS
  else shasum -a 256 *.bin > SHA256SUMS; fi
)
```

Не записывайте эти разделы на другой роутер. Восстановление GPT,
загрузчика или калибровки требует проверки конкретного устройства.
