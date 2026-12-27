# Прямое восстановление sysupgrade на второй диск

Это стенд для QEMU, в прошивку он не включается. Файлы `run.py` и `81_lab` предназначены только для одноразовой виртуальной машины. Не устанавливайте их на роутер.

Используются ядро, корневая система и пакет block-mount OpenWrt 25.12.7 для ARM64. Сценарий проверяет SHA-256 исходных файлов, собирает SquashFS и моделирует результат записи emmc.sh с выравниванием 64 КиБ. При запуске без сети виртуальная машина получает файловые образы слота и отдельного ext4. Работают штатные mount_root, block extroot, OverlayFS, fopivot и 80_mount_root. Стенд устанавливает патченную libfstools.so, скрипты модуля и патч 80_mount_root. Проверки физической геометрии заменены проверкой серийного номера виртуального диска. Вместо ожидания в аварийном режиме тест завершает виртуальную машину.

В тесте нет реальной GPT, загрузчика NBG7815, записи новой прошивки через sysupgrade и служб после preinit. Параметр fstools_ignore_partname=1 изолирует rootdisk от поиска разделов по PARTNAME. В сценарии rotate каталоги переименовываются на одном ext4. Два переименования не атомарны вместе. Сбой питания между ними здесь не моделируется.

## Повторение в Linux

Потребуются Python 3, QEMU для AArch64, squashfs-tools, e2fsprogs, curl, tar. Запускайте из корня репозитория без прав root. Временный каталог с входными файлами останется для повторных прогонов.

```sh
set -eu
lab=$(mktemp -d)
base=https://downloads.openwrt.org/releases/25.12.7/targets/armsr/armv8
for file in openwrt-25.12.7-armsr-armv8-generic-kernel.bin openwrt-25.12.7-armsr-armv8-generic-targz-rootfs.tar.gz packages/block-mount-2026.05.23~16718b6e-r1.apk; do
    curl -fsSL "$base/$file" -o "$lab/${file##*/}"
done
mkdir -p "$lab/disks" "$lab/mock/g5-data"
echo data-kept > "$lab/mock/g5-data/check"
truncate -s 96M "$lab/disks/empty.img"
mkfs.ext4 -q -F -U 11111111-2222-3333-4444-555555555555 -L overlay -d "$lab/mock" "$lab/disks/empty.img"
# Укажите путь к libfstools.so из сборки ARM64 musl с патчем
# modules/storage-fstools/990-nbg7815-direct.patch для fstools 16718b6e.
cp "$PATCHED_LIBFSTOOLS" "$lab/libfstools.so"
python3 verification/direct/run.py "$lab"
```

Восстановление проверяется по тестовому файлу в /etc и в фактическом upper, количеству распаковок, источнику /overlay, наличию старого файла и сохранности g5-data/check. Проверяются установка, обновление, повторная загрузка и сброс. Отдельно проверяется остановка при отсутствии диска, оставленном маркере прерывания, пропаже fstab, нечитаемом tar и ошибке извлечения. После rotate тест переносит отложенный каталог в previous-test, моделируя освобождение пути после S99.

Сценарии factory, resume и steady проверяют восстановление на loop, переход на внешний диск после одной перезагрузки и повторный запуск с него. Стенд моделирует результат записи GPT созданием маркера UUID и пустых каталогов на втором диске. Размер виртуального раздела уже окончательный, поэтому resize2fs заменён счётчиком, а rsync заменён cp -a. Тесты Linux отдельно проверяют запись GPT на образе и перенос с настоящим rsync.
