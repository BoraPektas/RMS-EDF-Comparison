# RMS ve EDF karşılaştırması

Gerçek zamanlı sistemlerde iki klasik zamanlama algoritmasını karşılaştırıyoruz:

- **RMS (Rate-Monotonic Scheduling):** periyodu en kısa olan görev önce çalışır.
- **EDF (Earliest Deadline First):** teslim tarihi en yakın olan iş önce çalışır.

Amacımız, eski makalelerdeki iddiaları kendi deneylerimizle sınamak. Bunun için bilgisayarda çalışan bir
simülatör ve Arduino Uno uyumlu bir kart kullanıyoruz. İkisi de aynı RMS ve EDF kodunu çalıştırır.

![Uno üzerinde ölçülen çizelge](results/schedule.png)

*Kartta ölçülen çizelge. RMS'te Görev 2 bir kez geç kalıyor (kırmızı), EDF'de kimse geç kalmıyor.*

## Sonuçlar

| İddia | Sonuç |
| --- | --- |
| RMS belirli bir yüke, EDF ise %100 yüke kadar hiç geç kalmaz (Liu ve Layland, 1973) | Doğrulandı |
| RMS ortalama %88 civarında yük kaldırır (Lehoczky vd., 1989) | Doğrulandı |
| EDF, RMS'ten daha az kesinti yapar (Buttazzo, 2005) | Doğrulandı |
| Yük artınca RMS kesintileri artmaya devam eder (Buttazzo, 2005) | Doğrulandı |
| Yüksek yükte EDF kesintileri azalır (Buttazzo, 2005) | Doğrulanmadı |
| Görev sayısı çok olunca kesintiler azalır (Buttazzo, 2005) | Doğrulanmadı |
| EDF toplamda zaman kazandırır (Buttazzo, 2005) | Doğrulanmadı |
| Aşırı yükte EDF her görevi yavaşlatır, RMS ise en düşük öncelikli görevi durdurur (Buttazzo, 2005) | Doğrulandı |
| Domino etkisi: EDF'de yeni gelen tek bir iş, öncekilerin hepsini geciktirebilir (Buttazzo, 2011) | Doğrulandı |

Sayılar ve grafikler `results/report_tr.html` dosyasında. Dosyayı indirip tarayıcıda açın.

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
| `make experiments` | Deneyleri tam boyutta yapar. En az 10 dakika sürer | Hayır |
| `make verdicts` | Kayıtlı sayılardan sonuç sayfasını yeniden üretir | Hayır |

- **`make demo`** bitince `build\demo\report.html` dosyasını çift tıklayarak açın. Bu komut `results`
  klasörüne dokunmaz, istediğiniz kadar çalıştırabilirsiniz.
- **`make experiments`** ve **`make verdicts`**, `results` klasöründeki dosyaların üzerine yazar.
  `report_tr.html` yalnızca elle güncellenir.

### Arduino deneyi

1. Kartı USB ile bağlayın.
2. **Aygıt Yöneticisi → Bağlantı Noktaları (COM ve LPT)** altında port adını bulun, örneğin `COM3`.
3. Arduino IDE veya seri monitör açıksa kapatın. Portu aynı anda tek program kullanabilir.
4. Kendi port adınızla çalıştırın:

```
make uno PORT=COM3
```

RMS ve EDF için birer `OK` satırı görmelisiniz. Kartın çıktısı `uno.txt` dosyasına yazılır, çizelgesi
`build\uno.png` dosyasında çizilir.

Bu komut, kartta yüklü olan programın yerine bizimkini yükler.

## Sorun çıkarsa

| Sorun | Çözüm |
| --- | --- |
| `command not found` | Yanlış terminal açık olabilir. Pencere başlığında **UCRT64** yazmalı. Yazıyorsa 5. adımı tekrarlayın |
| `No rule to make target` | Proje klasöründe değilsiniz. `cd` komutunu çalıştırın |
| Aygıt Yöneticisi'nde port yok | Önce başka bir USB kablosu deneyin, bazıları yalnızca şarj eder. Sonra CH340 sürücüsünü kurun |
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

## Kendi görevlerinizi deneyin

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

Sayıları değiştirip sonucu önceden tahmin etmeye çalışın.

## Klasörler

| Yer | İçinde ne var? |
| --- | --- |
| `Atmega/RMS`, `Atmega/EDF`, `Atmega/scheduler.c` | İki algoritma. Projenin özü burası |
| `Atmega/Kernel` | Algoritmaları kartta çalıştıran küçük çekirdek ve Arduino deneyi |
| `Simulator` | Algoritmaları bilgisayarda çalıştıran simülatör |
| `TestTools` | Deneyler, sonuç kontrolü, çizimler ve testler |
| `results` | Deneylerin sayıları, grafikleri ve sonuç sayfaları |
| `SPEC.md` | Kurallar ve dosya biçimleri (İngilizce) |

## Lisans

GNU GPL v3. Ayrıntılar `LICENSE` dosyasında.
