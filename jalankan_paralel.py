"""Rupabumi: penjalan GitHub Actions paralel.
python jalankan_paralel.py persiapan  -> cache Overture, paket nasional/global, cache fase 2, 3, 4 dan 6 (diunggah untuk job provinsi)
python jalankan_paralel.py 63         -> semua fase untuk satu provinsi (kode BPS): fase 1, fase 2, fase 3, fase 4, fase 3B, fase 6
Tidak menulis nama atau email siapa pun ke file."""
import os, sys, shutil
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
OUT = os.environ.get('OUT_LOKAL', '/home/runner/out/Rupabumi_Dataset')
import rupabumi_dataset as r
r.CFG.update(OUT=OUT, CACHE='/home/runner/cache', WORK='/home/runner/work_tmp', SHP_PROV=['63'])
P = os.path.join

def fase2():
    g = {'__name__': 'rupabumi_fase2_uji', '__file__': P(HERE, 'rupabumi_fase2.py')}
    exec(compile(open(P(HERE, 'rupabumi_fase2.py')).read(), 'rupabumi_fase2.py', 'exec'), g)
    return g

mode = sys.argv[1]
if mode == 'persiapan':
    r.cek_ruang(); r.siapkan_cache(); r.nasional_global()
    g = fase2(); g['siapkan_fase2'](); g['muat_vektor'](); g['nasional_f2']()
    import rupabumi_fase3 as f3; f3.siapkan_fase3()
    import rupabumi_fase4 as f4; f4.siapkan_fase4()
    try:
        import rupabumi_fase6 as f6; f6.siapkan_fase6()
    except Exception as e: r.log('fase 6 sumber nasional gagal:', repr(e)[:200])
    for sub, nm in [('fase2', '_cache_fase2'), ('fase3', '_cache_fase3'), ('fase4', '_cache_fase4')]:
        src = P(r.CFG['CACHE'], sub)
        if os.path.isdir(src): shutil.copytree(src, P(OUT, nm), dirs_exist_ok=True)
    r.log('PERSIAPAN SELESAI')
else:
    kode = mode
    r.siapkan_cache()
    gagal1 = r.jalankan([kode], ('provinsi', 'kabkota'))
    if not os.path.exists(P(r.CFG['CACHE'], 'fase2', 'status_sumber.json')):
        r.log(f'PROVINSI {kode}: cache nasional fase 2 belum ada, fase 2-4 menunggu putaran berikutnya')
        sys.exit(0)
    os.environ['F2_HANYA_CACHE'] = '1'
    g = fase2(); g['siapkan_fase2'](); g['muat_vektor'](); g['nasional_f2'] = lambda: None
    gagal2 = g['jalankan_fase2']([kode], ('provinsi', 'kabkota'))
    import rupabumi_fase3 as f3
    gagal3 = f3.jalankan_fase3([kode])
    gagal4 = '-'
    if os.environ.get('FASE4', '1') == '1' and os.path.exists(P(r.CFG['CACHE'], 'fase4', 'status_sumber.json')):
        import rupabumi_fase4 as f4
        gagal4 = f4.jalankan_fase4([kode])
    else: r.log(f'PROVINSI {kode}: fase 4 ditunda (sumber sedang diperbaiki atau cache belum ada)')
    gagal3b = '-'
    if os.environ.get('FASE3B', '1') == '1':
        import rupabumi_fase3b as f3b
        gagal3b = f3b.jalankan_fase3b([kode])
    gagal6 = '-'
    if os.environ.get('FASE6', '1') == '1' and os.path.exists(P(r.CFG['CACHE'], 'fase4', 'f6', 'status_sumber.json')):
        import rupabumi_fase6 as f6
        gagal6 = f6.jalankan_fase6([kode])
    else: r.log(f'PROVINSI {kode}: fase 6 ditunda (cache sumber fase 6 belum ada)')
    r.log(f'PROVINSI {kode} SELESAI. Fase 3B gagal: {gagal3b or "-"}. Fase 6 gagal: {gagal6 or "-"}.')
    r.log(f'PROVINSI {kode} SELESAI. Gagal fase 1: {gagal1 or "-"}; fase 2: {gagal2 or "-"}; fase 3: {gagal3 or "-"}; fase 4: {gagal4 or "-"}')
