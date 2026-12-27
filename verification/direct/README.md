# Прямое восстановление sysupgrade на второй диск

Это стенд для QEMU, в прошивку он не включается. Файлы `block` и `81_lab` предназначены только для одноразовой виртуальной машины. Не устанавливайте их на роутер.

Используются ядро, корневая система и пакет block-mount OpenWrt 25.12.7 для ARM64. Сценарий проверяет SHA-256 исходных файлов, собирает SquashFS и моделирует результат записи emmc.sh с выравниванием 64 КиБ. При запуске без сети виртуальная машина получает файловые образы слота и отдельного ext4. Работают штатные mount_root, block extroot, OverlayFS, fopivot и 80_mount_root. Перед вторым вызовом block extroot тестовая обёртка добавляет в пустой внутренний слой fstab с UUID второго диска. Для повторной загрузки используется уже записанный fstab.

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
python3 verification/direct/run.py "$lab"
```

Восстановление проверяется по тестовому файлу в /etc и в фактическом upper, количеству распаковок, источнику /overlay, наличию старого файла и сохранности g5-data/check. Сценарии reuse и lost воспроизводят нежелательное поведение. Их успешное завершение подтверждает наличие риска.
