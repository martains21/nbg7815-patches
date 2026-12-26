# Производительность Zyxel NBG7815

Аудит исходников 0.8.0 на базе OpenWrt v25.12.7. Результатов измерений на физическом устройстве пока нет. Ссылки на main и nbg7815-update ведут на движущиеся ветки.

## Что влияет на скорость

* **WAN → LAN.** По [DTS](https://github.com/openwrt/openwrt/blob/v25.12.7/target/linux/qualcommax/files/arch/arm64/boot/dts/qcom/ipq8074-nbg7815.dts) WAN обслуживает QCA8081, порт 10g обслуживает AQR113C. В [стандартной конфигурации](https://github.com/openwrt/openwrt/blob/v25.12.7/target/linux/qualcommax/ipq807x/base-files/etc/board.d/02_network) 10g входит в LAN. Для теста 2,5 Гбит/с со стороны WAN нужен клиент на 10g с согласованной скоростью хотя бы 2,5 Гбит/с. Одиночный гигабитный LAN ограничит тест. Скорость линка не гарантирует такую же скорость NAT.
* **LAN → Wi-Fi.** Проводной сервер на 10g исключает гигабитный порт как ограничение. Для одного клиента сравните HE80 и HE160 на одинаковом канале с одним 5 ГГц радио. Для нескольких клиентов отдельно сравните вариант двух радио по 80 МГц. Смена компоновки может потребовать перенастройки Wi-Fi. Разница между режимами зависит от эфира и клиента.
* **IRQ и RPS.** [Служба smp_affinity](https://github.com/openwrt/openwrt/blob/v25.12.7/target/linux/qualcommax/ipq807x/base-files/etc/init.d/smp_affinity) отправляет четыре RX-прерывания Wi-Fi на CPU0–3, завершение передачи Wi-Fi на CPU1–3, EDMA на CPU3. Служба ищет первое совпадение по имени. Проверьте фактические счётчики под нагрузкой. Возможное узкое место на CPU3 пока гипотеза.
* **Очереди.** [Описание IPQ8074](https://github.com/openwrt/openwrt/blob/v25.12.7/target/linux/qualcommax/files/arch/arm64/boot/dts/qcom/ipq8074-ess.dtsi) задаёт по одному кольцу txdesc, txcmpl, rxfill и rxdesc. Программные очереди Linux и кольца контроллера отличаются. В [qca-nss-dp](https://github.com/openwrt/qca-nss-dp/blob/19c51af0c5be0afcbd57a9e0e50928759d7d08da/nss_dp_main.c#L581-L600) драйвер выбирает TX-очередь по текущему CPU. Ручные маски XPS не стоит вводить без подтверждения, что этот путь их использует. [Описание RPS и XPS в Linux](https://docs.kernel.org/networking/scaling.html).
* **Режимы распределения.** В 0.9.1 по умолчанию используется Adaptive. STEERING=auto с выключенной галочкой ADAPTIVE оставляет [штатный алгоритм](https://github.com/openwrt/openwrt/blob/v25.12.7/package/network/config/netifd/files/usr/libexec/network/packet-steering.uc). Если параметр отсутствует, скрипт распределяет работу автоматически. Явный 0 отключает RPS, 2 запрашивает все ядра для подходящих очередей. STEERING=all задаёт 2 только на новой сети. Проверьте фактические маски. Одна TCP-сессия не обязана задействовать все ядра.
* **Ускорение маршрутизации.** Штатный kmod-qca-nss-dp обслуживает Ethernet. Полный комплект NSS с ECM не включён. Для обычного NAT первым проверяйте стандартный Software flow offloading в LuCI. [Flowtable](https://docs.kernel.org/networking/nf_flowtable.html) сокращает путь подходящих пересылаемых соединений и меняет видимость пакетов в счётчиках. Проверьте правила, учёт, VPN, SQM и маршрутизацию по политикам отдельно. На время базового теста SQM отключите ускорение. Поддержка аппаратного nft offload для этого образа не подтверждена.
* **Частота.** [Конфигурация ядра](https://github.com/openwrt/openwrt/blob/v25.12.7/target/linux/qualcommax/config-6.12) уже выбирает schedutil. CPUFREQ=true открывает переключатель. Режим performance сравнивайте после прогрева с одинаковым профилем Balanced и закрытым шкафом.

## Сравнение сборок

| Источник | Наблюдение | Решение |
|---|---|---|
| [ddimension nbg7815-update](https://github.com/ddimension/openwrt/blob/nbg7815-update/package/network/config/netifd/files/usr/libexec/network/packet-steering.uc) и [OpenWrt main](https://github.com/openwrt/openwrt/blob/main/package/network/config/netifd/files/usr/libexec/network/packet-steering.uc) | Проверенные скрипты совпали. Учитывают эффективные CPU прерываний, RSS и NAPI. [После настройки IRQ](https://github.com/openwrt/openwrt/blob/main/target/linux/qualcommax/ipq807x/base-files/etc/init.d/smp_affinity) повторяют расчёт. | В 0.9.0 доступен через ADAPTIVE=true. Сначала проверить, видит ли скрипт общие EDMA IRQ через sysfs на 25.12.7. Сохранить привязку EDMA стабильной ветки. Режим 2 обходит автоматический выбор остальных CPU. |
| [asvio 25.12.7 NSS](https://github.com/asvio/nbg7815-nss/blob/f1ad3d1e77/nbg7815-config) и [sinancetinkaya 25.12 NSS](https://github.com/sinancetinkaya/nbg7815/blob/fbf17e6f4/configs/nbg7815.config) | NSS для Wi-Fi, специализированные компоненты SQM. Скрипты smp_affinity совпали с v25.12.7. У sinancetinkaya выбран ethtool-full. | NSS и его SQM оставить отдельной ветке. В 0.9.0 ethtool-full включён через ETHERNET_DIAG. |
| [asvio 25.12.7](https://github.com/asvio/nbg7815-nss/blob/f1ad3d1e77/package/firmware/ath11k-firmware/Makefile) и [sinancetinkaya](https://github.com/sinancetinkaya/nbg7815/blob/fbf17e6f4/package/firmware/ath11k-firmware/Makefile) | Для IPQ8074 указан testing 2.12-01460. В [asvio main NSS](https://github.com/asvio/nbg7815-nss/blob/82f5118bd/package/firmware/ath11k-firmware/Makefile) и [нашей базе](https://github.com/openwrt/openwrt/blob/v25.12.7/package/firmware/ath11k-firmware/Makefile) указан 2.9.0.1-02146. | Версию 2.12 проверять отдельным образом с тем же BDF. Сравнить HE160, несколько клиентов, повторное подключение и ошибки ath11k. Сам номер версии не доказывает прирост. |
| [shaggitza](https://github.com/shaggitza/nbg7815-nss-builds/tree/3565747dd) | schedutil, дополнительная частота 800 МГц и PWM. | Сохранить schedutil. 800 МГц имеет смысл исследовать для снижения нагрева в простое после отдельной проверки стабильности. |

## План проверки

1. Сохраните конфигурацию. Используйте два внешних компьютера. Для теста NAT разместите сервер на изолированной стороне WAN и инициируйте соединения с LAN, включая обратное направление iperf3 -R. Не открывайте порт на публичном WAN.
2. Зафиксируйте фактические скорости линков, ширину Wi-Fi, температуру, загрузку каждого CPU и счётчики прерываний до и во время теста. Для чтения на роутере подходят команды ниже. Параметр -n у штатного скрипта выводит план без записи.
3. Для каждого направления сделайте по три прогона по 30 секунд с одним и четырьмя TCP-потоками. Запишите медиану скорости, задержку p95 под нагрузкой, потери, ретрансляции и температуру. Отдельно проверьте лучший вариант под длительной нагрузкой.
4. На проводном NAT сравните штатный режим и программное ускорение, затем штатное распределение и режим 2 при каждом состоянии ускорения. На Wi-Fi сначала сравните ширину, затем распределение. Меняйте только один параметр за раз. [Пример команд iperf3](build.ru.md#проверка-wi-fi-и-производительности-с-080).
5. Если разница в пределах разброса повторов или ухудшились задержка, стабильность либо температура, оставьте исходный вариант. Не запускайте irqbalance параллельно с фиксированной привязкой без отдельного эксперимента.

```sh
nbg7815-diag
uci -q get network.@globals[0].packet_steering
uci -q get firewall.@defaults[0].flow_offloading
uci -q get firewall.@defaults[0].flow_offloading_hw
cat /proc/interrupts
cat /proc/softirqs
cat /proc/net/softnet_stat
/usr/libexec/network/packet-steering.uc -n
/usr/libexec/network/packet-steering.uc -n 2
```

Если установлен ethtool-full, дополнительно проверьте ethtool wan, ethtool 10g и счётчики ethtool -S для обоих портов. Доступность счётчиков зависит от драйвера.

[Андервольтинг IPQ8074 и восстановление после сбоя](voltage.ru.md)
