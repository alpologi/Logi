# Logi — Windows 10/11 Optimizasyon, Performans & Sürücü Kontrol Paneli

**Logi**, Windows 10 ve Windows 11 için kurulum gerektirmeyen, tamamen çevrimdışı çalışan, açık kaynaklı, **TR / EN çift dilli** ve tek tıkla geri alınabilir sistem optimizasyon, gecikme (input lag) azaltma ve sürücü bakım aracıdır.

> **English:** Portable, zero-install, 100% offline & open-source Windows 10/11 latency optimization and driver maintenance panel with built-in **TR / EN** language toggle and 100% reversible controls.
>
> **Creator:** [Alpologi (@ceddstark)](https://x.com/ceddstark)

<img width="1731" height="1380" alt="Screenshot 2026-12-16 222321" src="https://github.com/user-attachments/assets/75628ccb-3ce4-4042-a975-48e3e8b794cc" />

<img width="1654" height="1388" alt="Screenshot 2026-12-16 222337" src="https://github.com/user-attachments/assets/8b3ffef6-db2c-423c-a80d-e3be42b8c125" />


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
- **Tamamen Geri Alınabilir & Geri Yükleme Noktası:** Değişiklik öncesi tek tıkla Windows Sistem Geri Yükleme Noktası oluşturabilir, her ayarı tek tek kapatabilir veya **"Varsayılana Dön"** ile tüm sistemi Windows varsayılanlarına döndürebilirsiniz.
- **3 Kademeli Akıllı Profil (`Mini` · `Tavsiye` · `Gelişmiş`):** **Mini** (12 ayar · pil ve günlük kullanım dostu), **Tavsiye** (33 ayar · dengeli oyun/gecikme, İleri Düzey & Yazıcı & Arama korunur) veya **Gelişmiş** (38 ayar · İleri Düzey sistem korumaları dahil, onaylı) seçeneklerinden birini seçip tek tıkla uygulayabilirsiniz. Xbox ve Bluetooth servislerine kesinlikle dokunulmaz.
- **Arka Plan Kontrolü, TR / EN Dil & Profil Yedekleme:** Arka planda (sistem tepsisinde) çalışma modunu tek butonla açıp kapatabilir, Türkçe/İngilizce geçiş yapabilir ve ayarlarınızı `export_profile.json` olarak yedekleyebilirsiniz.

---

## Modüller

1. **Group Policy İlkeleri:** QoS bant genişliği, arka plan UWP uygulamaları, telemetri, Windows Update manuel onay ve sürücü engelleme, WER, Etkinlik Geçmişi, önerilen/reklam uygulama kurulumu, P2P güncelleme paylaşımı (Delivery Optimization), Görev Çubuğu Widget/Haberler, sistem geneli konum servisi *(Advanced)*.
2. **Minimal Servis Optimizasyonu:** `DiagTrack`, `dmwappushservice`, `SysMain`, `WSearch` *(isteğe bağlı)*, `WerSvc`, `RemoteRegistry`, `Spooler` *(donanım bağımlı)*, `MapsBroker`, `RetailDemo`.
3. **Performans & Giriş Gecikmesi (Input Lag):** GameDVR kapatma *(Xbox Game Bar korunur)*, canlı fare ivmesi kapatma (`SPI_SETMOUSE`), MMCSS `SystemResponsiveness`, `NetworkThrottlingIndex`, Hibernation, `MenuShowDelay`, Windows 11 klasik sağ tık menüsü, Başlat Web/Bing araması, Görev Çubuğundan sağ tıkla hızlı görev sonlandırma, Dosya Gezgini otomatik klasör tipi taraması, Başlat/Ayarlar tanıtım önerileri; ayrıca *Advanced* olarak donanım eşlikçi uygulama engeli, anakart WPBT engeli ve otomatik BitLocker engeli.
4. **Güç Planı & Zamanlanmış Görevler:** Ultimate Performance güç planı ve arka plan telemetri/bakım görevleri.
5. **DDU, Güvenli Mod & Sürücü Merkezi:** Tek tıkla Güvenli Mod (Minimal) giriş/çıkış, resmi AMD/NVIDIA sürücü bağlantıları, DDU başlatıcı, Geçici Dosya + isteğe bağlı DirectX Shader Cache (`D3DSCache`) temizleyici ve Windows Disk Temizleme (`cleanmgr`).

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
