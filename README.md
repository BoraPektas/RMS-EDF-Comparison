# RMS ve EDF karşılaştırması

Bu repository'de gerçek zamanlı sistemlerde iki klasik zamanlama algoritması karşılaştırılmaktadır:

- **RMS (Rate-Monotonic Scheduling):** periyodu en kısa olan görev önce çalışır.
- **EDF (Earliest Deadline First):** teslim tarihi en yakın olan iş önce çalışır.

Amacımız, eski makalelerdeki iddiaları kendi deneylerimizle sınamak. Bunun için bilgisayarda çalışan bir
simülatör ve Arduino Uno uyumlu bir kart kullandık. İkisi de aynı RMS ve EDF kodunu çalıştırır.

![Uno üzerinde ölçülen çizelge](results/schedule.png)

*Kartta ölçülen çizelge. RMS'te Görev 2 bir kez geç kalıyor (kırmızı), EDF'te kimse geç kalmıyor.*

## Sonuçlar

| No | İddia | Sonuç |
| --- | --- | --- |
| 1 | RMS kendi kullanım sınırına kadar hiç geç kalmaz (Liu & Layland, 1973) | Doğrulandı |
| 2 | EDF %100 yüke kadar hiç geç kalmaz (Liu & Layland, 1973) | Doğrulandı |
| 3 | RMS ortalama %88 civarında yük kaldırır (Lehoczky vd., 1989) | Doğrulandı |
| 4 | EDF, RMS'ten az kesinti yapar (Buttazzo, 2005) | Doğrulandı |
| 5 | RMS kesintileri yükle artmaya devam eder (Buttazzo, 2005) | Doğrulandı |
| 6 | EDF kesintileri yüksek yükte azalır (Buttazzo, 2005) | Doğrulanmadı |
| 7 | Kesintiler görev sayısıyla önce artar, sonra azalır (Buttazzo, 2005) | Doğrulanmadı |
| 8 | EDF toplamda zaman kazandırır (Buttazzo, 2005) | Doğrulanmadı |
| 9 | Kalıcı aşırı yükte EDF her görevi yavaşlatır, RMS en düşük öncelikliyi durdurur (Buttazzo, 2005) | Doğrulandı |
| 10 | RMS'te geciken görev en uzun periyotlu olmayabilir (Buttazzo, 2005) | Doğrulandı |
| 11 | EDF'te tek bir yeni iş öncekilerin hepsini geciktirebilir (Buttazzo, 2011) | Doğrulandı |
| 12 | Uzayan bir iş EDF'te ortalama daha çok işi geciktirir (kendi sınamamız) | Doğrulanmadı |

Numaralar rapordaki Tablo 2 ile aynıdır. Bütün sayılar ve grafikler için projeyi indirip
`results/report.html` dosyasını tarayıcıda açın.

## Windows'ta kurulum

Kurulum bir kez yapılır. 64 bit Windows 10 (1809 veya üstü) ya da Windows 11 gerekir.

**1. Projeyi indirin.** GitHub sayfasında **Code → Download ZIP** seçin. ZIP dosyasını `C:\` içine
çıkarın. Klasör `C:\RMS-EDF-Comparison-main` olmalı. Klasör yolunda boşluk veya Türkçe karakter olmasın.

**2. MSYS2'yi kurun.** [msys2.org](https://www.msys2.org) adresinden indirip varsayılan ayarlarla kurun.
MSYS2, Linux araçlarını Windows'ta çalıştırır.

**3. UCRT64 terminalini açın.** Başlat menüsünde **MSYS2 UCRT64** yazın. Diğer MSYS2 terminalleri çalışmaz.

**4. MSYS2'yi güncelleyin:**

```
pacman -Syu
```

Soru sorarsa Enter'a basın. Terminal kapanırsa yeniden açıp aynı komutu bir kez daha çalıştırın.

**5. Gerekli programları kurun.** Bu tek bir satırdır. Terminale yapıştırmak için Shift+Insert kullanın:

```
pacman -S --needed make mingw-w64-ucrt-x86_64-{gcc,avr-gcc,avr-libc,avrdude,python,python-numpy,python-matplotlib,python-pyserial}
```

**6. Deneyin.** Proje klasörüne girip testleri çalıştırın:

```
cd /c/RMS-EDF-Comparison-main
make test
```

Dört kez `OK` görüyorsanız kurulum tamam.

## Çalıştırma

Terminali her açtığınızda önce `cd /c/RMS-EDF-Comparison-main` ile proje klasörüne girin.

| Komut | Ne yapar? | Kart gerekir mi? |
| --- | --- | --- |
| `make test` | Programlarımızın doğru çalıştığını sınar | Hayır |
| `make demo` | Bütün simülatör deneylerini küçük boyutta yapar | Hayır |
| `make uno PORT=COM3` | Arduino deneyini yapar ve sonucu kontrol eder | **Evet** |
| `make show-uno PORT=COM3` | Örneği kartta çalıştırır, çizelgeyi terminalde gösterir | **Evet** |
| `make show-sim` | Aynı örneği simülatörde çalıştırır ve aynı biçimde gösterir | Hayır |
| `make experiments` | Deneyleri tam boyutta yapar. En az 10 dakika sürer | Hayır |
| `make verdicts` | Kayıtlı sayılardan sonuç sayfasını yeniden üretir | Hayır |

- **`make demo`** bitince `build\demo\report.html` dosyasını çift tıklayarak açın. Bu komut `results`
  klasörüne dokunmaz, istediğiniz kadar çalıştırabilirsiniz.
- **`make experiments`** ve **`make verdicts`**, `results` klasöründeki dosyaların üzerine yazar.

### Arduino deneyi

1. Kartı USB ile bağlayın.
2. **Aygıt Yöneticisi → Bağlantı Noktaları (COM ve LPT)** altında port adını bulun, örneğin `COM3`. (Eğer COM olarak göremezseniz sorunlar kısmına bakınız)
3. Arduino IDE veya seri monitör açıksa kapatın. Portu aynı anda tek program kullanabilir.
4. Kendi port adınızla çalıştırın:

```
make uno PORT=COM3
```

RMS ve EDF için birer `OK` satırı görmelisiniz. Kartın çıktısı `uno.txt` dosyasına yazılır, çizelgesi
`build\uno.png` dosyasında çizilir.

Bu komut, kartta yüklü olan programın yerine bizimkini yükler. Ekranda görünen saat çevrimi sayıları
`avr-gcc` sürümüne bağlıdır. Rapordakiler 16.2.0 sürümüyle ölçüldü. Çizelge ise sürüme göre değişmez.

### Kart ile simülatörü karşılaştırma

İki terminal açıp alt alta yerleştirin. Terminaller en az 80 karakter
genişliğinde olmalı. Üsttekinde kartı, alttakinde simülatörü çalıştırın:

```
make show-uno PORT=COM3
```

```
make show-sim
```

İkisi de aynı örneği çalıştırır ve çizelgeyi terminalde renkli olarak gösterir. İki resim aynı olmalıdır.
Bu komutlar yalnızca gösterim içindir, sonucu denetlemez ve `uno.txt` dosyasını değiştirmez.

## Sorunlar

| Sorun | Çözüm |
| --- | --- |
| `command not found` | Yanlış terminal açık olabilir. Pencere başlığında **UCRT64** yazmalı. Yazıyorsa 5. adımı tekrarlayın |
| `No rule to make target` | Proje klasöründe değilsiniz. `cd` komutunu çalıştırın |
| Aygıt Yöneticisi'nde port yok | Önce başka bir USB kablosu deneyin, bazıları yalnızca şarj eder. Sonra CH340 (https://www.wch-ic.com/downloads/CH341SER_ZIP.html) sürücüsünü kurun |
| Port açılamıyor | Port adını kontrol edin, portu kullanan diğer programları kapatın |
| Karta yükleme başarısız | `make uno PORT=COM3 BAUD=57600` deneyin. Bazı uyumlu kartlar bu hızı kullanır |
| `the board did not finish` | Kartı çıkarıp takın ve yeniden deneyin. Eski `uno.txt` korunur |

## Linux'ta kurulum

`gcc`, `make`, `avr-gcc`, `avr-libc`, `avrdude` ve Python için `numpy`, `matplotlib`, `pyserial` gerekir.
Arch Linux'ta:

```
sudo pacman -S --needed gcc make avr-gcc avr-libc avrdude python-numpy python-matplotlib python-pyserial
```

Komutlar aynıdır. Port adı genellikle `/dev/ttyUSB0` olur ve bu ad varsayılandır, yani `make uno` yeterlidir.

## Kendi tasksetlerinizi hazırlama

`deneme.taskset` adında bir metin dosyası oluşturun:

```
horizon 35
task 1 2 5
task 2 4 7
```

`task 1 2 5`, 1 numaralı görevin 2 tick sürdüğünü ve 5 tick'te bir geldiğini söyler. `horizon`, deneyin kaç
tick süreceğidir. Çalıştırın ve çizin:

```
build/simulator RMS deneme.taskset rms.trace
build/simulator EDF deneme.taskset edf.trace
python3 TestTools/draw_schedule.py deneme.png rms.trace edf.trace
```

Sayıları değiştirip sonucu önceden tahmin etmeye çalışın. Dosyaya şu satırlar da eklenebilir:

| Satır | Anlamı |
| --- | --- |
| `once 3 10 2 5` | 3 numaralı iş yalnızca bir kez, 10. tick'te gelir, 2 tick sürer ve 5 tick içinde bitmelidir |
| `overrun 1 2 3` | 1 numaralı görevin 2. işi 3 tick fazla sürer |

Numaralar sırayla gitmelidir: önce `task`, sonra `once`, en son `overrun` satırları yazılır. `#` ile başlayan
satırlar açıklamadır.

## Dizin yapısı

| Yer | İçeriği |
| --- | --- |
| `Atmega/RMS`, `Atmega/EDF`, `Atmega/scheduler.c` | İki seçim algoritması. |
| `Atmega/Kernel` | Algoritmaları kartta çalıştıran küçük çekirdek ve Arduino deneyi |
| `Simulator` | Algoritmaları bilgisayarda çalıştıran simülatör |
| `TestTools` | Deneyler, sonuç kontrolü, çizimler ve testler |
| `results` | Deneylerin ham sayıları, grafikleri ve sonuç sayfası (`report.html`) |
| `uno.txt` | Karttan alınan son ölçüm |

Zamanlama kuralları `Simulator/simulator.c` ve `Atmega/scheduler.h` dosyalarının başında yazar.

## Üyeler

032490028 - Bora Pektaş
032490029 - Taylan Özer    