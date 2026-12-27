# Dijalankan oleh GitHub Actions. Sama dengan sel notebook Colab, tetapi OUT di disk runner;
# zip diunggah ke Drive oleh rclone (lihat workflow). Wilayah yang punya SELESAI*.txt dilewati.
import os, sys
OUT = os.environ.get('OUT_LOKAL', '/home/runner/out/Rupabumi_Dataset')
import rupabumi_dataset as r
r.CFG.update(OUT=OUT, CACHE='/home/runner/cache', WORK='/home/runner/work_tmp', SHP_PROV=['63'])
PROVINSI = 'semua'
TINGKAT = ('provinsi', 'kabkota')
r.cek_ruang()
r.siapkan_cache()
r.nasional_global()
gagal = r.jalankan(PROVINSI, TINGKAT)
r.log('PROSES UTAMA SELESAI. Gagal:', gagal if gagal else 'tidak ada')
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rupabumi_fase2.py')).read())
if not gagal and not globals().get('gagal_fase2'):
    open(os.path.join(OUT, '_SELESAI_ACTIONS.txt'), 'w').write('utama dan fase 2 selesai\n')
    r.log('SEMUA SELESAI')
