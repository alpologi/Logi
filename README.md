# Logi — Windows 10/11 Optimizasyon, Performans & Sürücü Kontrol Paneli

**Logi**, Windows 10 ve Windows 11 için kurulum gerektirmeyen, tamamen çevrimdışı çalışan, açık kaynaklı, **TR / EN çift dilli** ve tek tıkla geri alınabilir sistem optimizasyon, gecikme (input lag) azaltma ve sürücü bakım aracıdır.

> **English:** Portable, zero-install, 100% offline & open-source Windows 10/11 latency optimization and driver maintenance panel with built-in **TR / EN** language toggle and 100% reversible controls.
>
> **Creator:** [Alpologi (@ceddstark)](https://x.com/ceddstark)
<img width="1580" height="1074" alt="Screenshot 2026-12-16 212849" src="https://github.com/user-attachments/assets/472f8e76-4eac-448c-8396-d1330204efa4" />
<img width="1580" height="1108" alt="Screenshot 2026-12-16 212911" src="https://github.com/user-attachments/assets/0885c2fc-0f1e-4ed8-9742-21f6a4ca3ff6" />
<img width="1567" height="1098" alt="Screenshot 2026-12-16 212900" src="https://github.com/user-attachments/assets/e2222b90-7d43-4b29-8f92-e6c594388405" />




---

## İndirme Seçenekleri (Releases)

| Sürüm | Açıklama |
|---|---|
| **`Logi-Portable.zip`** *(Önerilen)* | Klasörlü taşınabilir sürüm. Arşivden çıkarıp anında çalıştırabilirsiniz; en hızlı açılış deneyimini sunar. |
| **`Logi.exe`** | Tek dosya taşınabilir sürüm. Kurulum yapmadan doğrudan çift tıklayarak kullanabilirsiniz. |
| **Kaynak Koddan Çalıştırma** | Python kuruluysa `main.py` dosyasını inceleyip doğrudan çalıştırabilirsiniz. |

---

## Öne Çıkan Özellikler

- **%100 Çevrimdışı ve Açık Kaynak:** Tüm Windows kayıt defteri, servis, güç planı ve temizlik işlemleri tek bir okunabilir Python dosyasında (`main.py`) açıkça yer alır. Sıfır telemetri, sıfır arka plan ağ isteği.
- **Gerçekçi Performans Yaklaşımı:** Donanım değişmedikçe yazılımsal ayarlar ortalama FPS'yi mucizevi biçimde yükseltmez; Logi arka plan yükünü ve sistem kesintilerini azaltarak **frametime tutarlılığı**, **daha akıcı oyun deneyimi (daha az stutter)** ve **daha düşük sistem / giriş gecikmesi (input lag)** hedefler.
- **Tamamen Geri Alınabilir:** Her ayarı tek tek kapatabilir veya **"Varsayılana Dön"** butonuyla tüm sistemi Windows varsayılanlarına döndürebilirsiniz.
- **Donanım ve Oyun Dostu:** Xbox ve Bluetooth servislerine kesinlikle dokunulmaz.
- **TR / EN Dil Desteği & Profil Yedekleme:** Tek tıkla Türkçe/İngilizce geçiş yapabilir, ayarlarınızı `export_profile.json` olarak yedekleyip format sonrası geri yükleyebilirsiniz.

---

## Modüller

1. **Group Policy İlkeleri:** QoS bant genişliği rezervasyonu, arka plan UWP uygulamaları, telemetri, Windows Update manuel onay, Windows Update sürücü engelleme, WER kapatma (+ arka planda `gpupdate /force`).
2. **Minimal Servis Optimizasyonu:** `DiagTrack`, `dmwappushservice`, `SysMain`, `WSearch` *(isteğe bağlı)*, `WerSvc`, `RemoteRegistry`, `Spooler` *(donanım bağımlı)*, `MapsBroker`, `RetailDemo`.
3. **Performans & Giriş Gecikmesi (Input Lag):** GameDVR kapatma *(Xbox Game Bar korunur)*, **Windows Fare İvmesini canlı kapatma (`SPI_SETMOUSE`)**, MMCSS `SystemResponsiveness`, `NetworkThrottlingIndex`, Hibernation, `MenuShowDelay`, Windows 11 klasik sağ tık menüsü, Başlat Menüsü Web/Bing araması.
4. **Güç Planı & Zamanlanmış Görevler:** Ultimate Performance güç planı ve arka plan telemetri/bakım görevleri.
5. **DDU, Güvenli Mod & Sürücü Merkezi:** Tek tıkla Güvenli Mod (Minimal) giriş/çıkış, resmi AMD/NVIDIA sürücü bağlantıları, DDU başlatıcı, Geçici Dosya + isteğe bağlı DirectX Shader Cache (`D3DSCache`) temizleyici.

---

## Kaynak Koddan Çalıştırma ve Kendi Derlemeniz

```bash
git clone https://github.com/alpologi/Logi.git
cd Logi
pip install -r requirements.txt
python main.py
```

Kendi bilgisayarınızda `Logi.exe`, `Logi-Portable.zip` ve `SHA256SUMS.txt` üretmek için `build.bat` dosyasını çalıştırabilirsiniz.

### Opsiyonel: DDU Entegrasyonu
Resmi [Wagnardsoft DDU](https://www.wagnardsoft.com/) dosyalarını `Logi.exe` ile aynı klasörde `DDU\Display Driver Uninstaller.exe` yoluna koyduğunuzda uygulama DDU'yu otomatik algılar.

---

## SHA-256 Doğrulama

İndirdiğiniz dosyanın Release sayfasındaki `SHA256SUMS.txt` özetiyle eşleştiğini PowerShell'de doğrulayabilirsiniz:

```powershell
Get-FileHash .\Logi-Portable.zip -Algorithm SHA256
Get-FileHash .\Logi.exe -Algorithm SHA256
```

---

## Lisans

Bu proje [MIT Lisansı](LICENSE) altında açık kaynak olarak sunulmaktadır.

---

### Not: Tek Dosya `.exe` Hakkında
Logi ücretsiz, açık kaynaklı ve ticari bir dijital imza sertifikası olmadan PyInstaller ile paketlenmiş bir Python uygulamasıdır. Tek dosya (`Logi.exe`) sürümü açılışta kendi Python bileşenlerini geçici klasöre çıkardığı için bazı sistemlerde Windows SmartScreen veya otomatik güvenlik taramaları imzasız uygulama uyarısı gösterebilir. Böyle bir uyarıyla karşılaşmamak için **`Logi-Portable.zip`** sürümünü kullanabilir ya da kaynak koddan (`python main.py`) doğrudan çalıştırabilirsiniz.
