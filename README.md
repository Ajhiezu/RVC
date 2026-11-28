# Hu Tao Voice Converter

Aplikasi konversi suara lokal menggunakan model RVC v2, dengan Web UI berbasis FastAPI dan CLI. Audio diproses per potongan (*chunk*) secara berurutan. Hasil dapat disimpan sebagai WAV, MP3, atau keduanya.

Konfigurasi bawaan memakai CPU. Kecepatan dan penggunaan RAM bergantung pada perangkat, model, metode F0, dan panjang audio.

## Persiapan

- Windows 10/11 64-bit, sesuai launcher `run.bat`.
- Python 3.10 beserta Python Launcher (`py`).
- FFmpeg dan FFprobe tersedia di `PATH`.
- Model suara RVC v2 (`.pth`) dan indeks (`.index`, opsional).
- Internet untuk instalasi dependensi dan penyiapan bobot pendukung engine jika diperlukan.

Jalankan perintah berikut di PowerShell dari folder proyek. Python virtual environment dipanggil langsung sehingga tidak perlu mengubah execution policy PowerShell.

```powershell
py -3.10 --version
ffmpeg -version
ffprobe -version
```

## Instalasi pertama kali

### 1. Buat virtual environment dan pasang dependensi

```powershell
py -3.10 -m venv venv
.\venv\Scripts\python.exe -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m pip check
```

Pasang PyTorch CPU secara terpisah sebelum `requirements.txt`, sesuai alur setup di `run.bat`. Dependensi proyek belum dikunci ke versi pasti; jika instalasi mengalami konflik, periksa kecocokan paket dari pesan error pip.

### 2. Siapkan konfigurasi

Jika `.env` belum ada, salin template:

```powershell
Copy-Item .env.example .env
```

Jika `.env` sudah ada, edit tanpa menimpanya. Konfigurasi dibaca oleh `app/config.py`; environment variable pada proses memiliki prioritas atas `.env`.

### 3. Siapkan model

File model tidak disertakan dalam repository. Letakkan model lokal sesuai struktur bawaan berikut, atau ubah `MODEL_PATH` dan `INDEX_PATH` di `.env`:

```text
Hu_Tao_V2_48000Hz_Magio_Crepe/
  HuTao48000_e399_s12369 L28.pth
  added_IVF1826_Flat_nprobe_1_HuTao48000_v2.index
```

Contoh konfigurasi untuk model lain:

```dotenv
MODEL_PATH="models/karakter/model.pth"
INDEX_PATH="models/karakter/model.index"
```

Model `.pth` wajib tersedia. Indeks bersifat opsional: jika tidak ditemukan, adapter memakai `index_rate=0`. CLI juga menyediakan `--no-index`. Bobot pendukung engine untuk ekstraksi fitur atau F0 mungkin perlu disiapkan terpisah; folder model karakter saja belum membuktikan seluruh aset tersedia.

## Menjalankan Web UI

```powershell
.\venv\Scripts\python.exe app\main.py
```

Buka browser secara manual:

- Web UI: <http://127.0.0.1:8000>
- Dokumentasi API: <http://127.0.0.1:8000/api/docs>
- Status server dan keberadaan model: <http://127.0.0.1:8000/api/health>

Unggah audio, atur parameter, mulai konversi, lalu unduh hasil setelah selesai. Tekan `Ctrl+C` di terminal untuk menghentikan server. Jika `API_PORT` diubah, sesuaikan port pada URL.

Pemrosesan audio berlangsung lokal. Web UI memakai Google Fonts sehingga browser dapat meminta font melalui internet. Konversi offline memerlukan seluruh dependensi dan bobot engine sudah tersedia.

## Menjalankan CLI

Simpan rekaman sendiri di `input/` (buat folder jika belum tersedia), lalu jalankan:

```powershell
# Konversi dengan konfigurasi bawaan
.\venv\Scripts\python.exe scripts\convert.py input\suara.wav

# Naikkan pitch 12 semitone (satu oktaf)
.\venv\Scripts\python.exe scripts\convert.py input\suara.wav --pitch 12

# Chunk 15 detik dan hasil MP3 saja
.\venv\Scripts\python.exe scripts\convert.py input\suara.mp3 --chunk-duration 15 --format mp3

# Tanpa indeks, memakai nama hasil sendiri
.\venv\Scripts\python.exe scripts\convert.py input\suara.wav --no-index --output-name hasil_saya

# Bantuan dan konfigurasi aktif
.\venv\Scripts\python.exe scripts\convert.py --help
.\venv\Scripts\python.exe scripts\convert.py --show-config
```

Hasil tersimpan di `output/`, kecuali `OUTPUT_DIR` diubah. Folder input, output, temp, dan log dibuat otomatis saat konfigurasi dimuat.

## Launcher Windows

Sebagai alternatif, jalankan dari root proyek:

```powershell
.\run.bat
.\run.bat api
.\run.bat cli input\suara.wav
```

Tanpa argumen, launcher menampilkan menu Web UI, CLI, setup dependensi, dan keluar. Jika virtual environment belum ada, launcher mencoba menjalankan setup. Penyiapan `.env`, model, dan FFmpeg tetap perlu dilakukan sesuai langkah di atas.

## Konfigurasi utama

Nilai berikut adalah default kode dan `.env.example`. Flag CLI dapat mengganti parameter untuk satu konversi.

| Variabel `.env` | Default | Fungsi / flag CLI |
| --- | --- | --- |
| `MODEL_PATH` | Model Hu Tao pada struktur di atas | Model RVC v2; `--model` |
| `INDEX_PATH` | Indeks Hu Tao pada struktur di atas | Indeks opsional; `--index` |
| `DEVICE` | `cpu` | Perangkat inferensi; `--device` |
| `CHUNK_DURATION` | `30` | Detik per potongan; `--chunk-duration` |
| `PITCH` | `0` | Semitone; `--pitch`, rentang API -12 sampai 12 |
| `F0_METHOD` | `rmvpe` | `rmvpe`, `harvest`, `crepe`, `pm`; `--f0-method` |
| `INDEX_RATE` | `0.75` | Pengaruh indeks, 0–1; `--index-rate` |
| `FILTER_RADIUS` | `3` | Radius filter, 1–7; `--filter-radius` |
| `RMS_MIX_RATE` | `0.25` | Campuran envelope volume, 0–1; `--rms-mix-rate` |
| `PROTECT` | `0.33` | Perlindungan konsonan, 0–0.5; `--protect` |
| `OUTPUT_FORMAT` | `both` | `wav`, `mp3`, `both`; `--format` |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8000` | Alamat server lokal |
| `INPUT_DIR` / `OUTPUT_DIR` | `input` / `output` | Lokasi audio masuk dan hasil |
| `TEMP_DIR` / `LOG_DIR` | `temp` / `logs` | Lokasi file sementara dan log |

Path relatif pada `.env` dihitung dari root proyek. Mulai dengan audio pendek untuk memastikan model dan engine bekerja sebelum mengolah rekaman panjang.

## Struktur proyek

```text
app/
  main.py                 # Server FastAPI dan penyajian frontend
  config.py               # Pembacaan konfigurasi .env
  api/                    # Endpoint dan validasi request
  services/               # Model, FFmpeg, pipeline, dan progress
  utils/                  # Logging dan error
frontend/index.html       # Web UI; tidak memerlukan build Node.js
scripts/convert.py        # CLI konversi
.env.example              # Template konfigurasi
.gitignore                # Pengecualian file lokal
requirements.txt          # Dependensi Python
run.bat                   # Launcher Windows
```

## File yang tidak diunggah ke GitHub

`.gitignore` mengecualikan:

- `.env` beserta variasi lokalnya, kredensial `.aws/`, dan file kunci/sertifikat privat. `.env.example` tetap disertakan.
- Virtual environment, bytecode, cache, hasil build, dan laporan coverage Python.
- Folder model `Hu_Tao_V2_48000Hz_Magio_Crepe/`, `models/`, `assets/`, serta bobot `.pth`, `.pt`, `.ckpt`, `.onnx`, `.safetensors`, dan `.index`.
- Audio pribadi, folder `input/`, `output/`, `temp/`, `tmp/`, serta `logs/`.
- Pengaturan editor, konfigurasi agen lokal, dan metadata sistem operasi.

Source code, frontend, dokumentasi, `requirements.txt`, launcher, dan template konfigurasi tetap dapat di-commit. Model dan rekaman perlu disiapkan kembali setelah clone. Jika path data di `.env` dipindah ke folder lain di dalam repository, tambahkan folder tersebut ke `.gitignore` juga.

Setelah repository Git diinisialisasi, tinjau isi sebelum commit:

```powershell
git status --short --untracked-files=all
git check-ignore -v .env venv/Scripts/python.exe input/suara.wav
git add --dry-run .
```

`.gitignore` hanya mencegah file yang belum dilacak masuk ke Git. Jika file pribadi sudah dilacak, lepaskan path yang sesuai dari index dengan `git rm --cached -- "path/file"` (tambahkan `-r` untuk folder), lalu tinjau perubahan. File lokal tetap ada, tetapi salinannya tidak terhapus dari riwayat commit. Jika kredensial pernah terunggah, cabut atau ganti kredensial tersebut.

## Pemecahan masalah

| Masalah | Langkah pemeriksaan |
| --- | --- |
| `py -3.10` tidak ditemukan | Pastikan Python 3.10 dan Python Launcher terpasang. |
| `ffmpeg` atau `ffprobe` tidak ditemukan | Tambahkan folder bin FFmpeg ke `PATH`, buka terminal baru, lalu cek versinya. |
| Model tidak ditemukan / HTTP 503 saat konversi | Periksa `MODEL_PATH`, nama file termasuk spasi, dan keberadaan model `.pth`. |
| Indeks tidak ditemukan | Periksa `INDEX_PATH` atau gunakan CLI `--no-index`. |
| Modul Python tidak ditemukan | Pakai `.\venv\Scripts\python.exe` dan pasang dependensi dengan interpreter tersebut. |
| Konflik versi saat instalasi | Jalankan pip check memakai Python venv dan baca konflik paket yang dilaporkan. |
| Port 8000 sedang dipakai | Ubah `API_PORT` di `.env`, lalu jalankan ulang server. |
| RAM terbatas | Coba `--chunk-duration 15` pada CLI atau kurangi durasi chunk di UI. |
| Server sehat tetapi konversi gagal | Health check memeriksa server dan keberadaan file, bukan keberhasilan inferensi. Baca `logs/app.log` dan uji audio pendek. |

Status job disimpan di memori proses. Setelah server dimulai ulang, status job sebelumnya tidak tersedia melalui API. File hasil yang sudah dibuat tetap dapat diperiksa di folder output.
