# Daftar sumber dataset GIS terbuka untuk katalog Rupabumi.
# Kolom: tema | nama | penyedia | url | lisensi | simpan (Ya/Tidak/Cek dulu/Tautkan saja) | cakupan | resolusi | format | periode | akses | catatan
# simpan: Ya = lisensi mengizinkan Rupabumi menyimpan dan membagikan salinan (dengan atribusi); Tautkan saja = arahkan ke sumber; Tidak = dilarang sebar ulang; Cek dulu = belum jelas.
R = r"""
Batas wilayah|Overture Divisions (provinsi, kab/kota, kecamatan, desa sebagian)|Overture Maps Foundation|https://docs.overturemaps.org/guides/divisions/|ODbL 1.0|Ya|Dunia|Vektor, skala bervariasi|GeoParquet|Rilis bulanan (2026-12-16.0)|Unduhan S3/Azure tanpa akun|Turunan OSM. Provinsi dan kab/kota lengkap, kecamatan dan desa belum lengkap.
Batas wilayah|OpenStreetMap batas administrasi (admin_level 4-7)|OpenStreetMap contributors|https://www.openstreetmap.org/|ODbL 1.0|Ya|Dunia|Vektor|PBF/OSM, GPKG via Geofabrik|Harian|Geofabrik, Overpass API, planet|Desa (admin_level 7) belum lengkap di banyak daerah.
Batas wilayah|Batas desa/kelurahan BIG (Batas Wilayah Kelurahan/Desa 1:10.000)|Badan Informasi Geospasial|https://tanahair.indonesia.go.id/|Syarat Ina-Geoportal|Tautkan saja|Indonesia|1:10.000 - 1:50.000|SHP/GDB|2019-2024|Ina-Geoportal (sebagian perlu akun)|Batas resmi paling lengkap. Syarat sebar ulang belum jelas, jadi Rupabumi hanya menautkan.
Batas wilayah|Peta RBI batas administrasi 1:25.000/1:50.000|Badan Informasi Geospasial|https://tanahair.indonesia.go.id/|Syarat Ina-Geoportal|Tautkan saja|Indonesia|1:25.000-1:250.000|SHP/GDB|Beragam|Ina-Geoportal|Unduh langsung dari BIG.
Batas wilayah|Kode dan nama wilayah Kepmendagri 300.2.2-2138 Tahun 2025|Kementerian Dalam Negeri|https://github.com/yonatanyl/KODE-WILAYAH-KEPMENDAGRI-2025|Dokumen publik pemerintah|Ya|Indonesia|Tabel (tanpa geometri)|CSV/PDF|2025|Unduhan|38 provinsi, 514 kab/kota, 7.285 kecamatan, 83.762 desa/kelurahan. Untuk mencocokkan kode wilayah.
Batas wilayah|HDX COD-AB Indonesia (ADM0-ADM4)|OCHA / BPS|https://data.humdata.org/dataset/cod-ab-idn|Tidak tertulis jelas di katalog|Cek dulu|Indonesia|Desa (ADM4)|SHP/GDB|2020|HDX tanpa akun|81.912 desa. Cek lisensi file sebelum dikemas ulang.
Batas wilayah|geoBoundaries Indonesia (gbOpen ADM1-ADM4)|William & Mary geoLab|https://www.geoboundaries.org/|Beda per file (sebagian CC BY 4.0)|Cek dulu|Indonesia|Vektor|SHP/GeoJSON|Beragam|API tanpa akun|Lisensi dicek per level.
Batas wilayah|GADM 4.1|GADM|https://gadm.org/license.html|Non-komersial, sebar ulang dilarang|Tidak|Dunia|Vektor|GPKG/SHP|4.1|Unduhan|Jangan dikemas ulang. Tautkan saja.
Batas wilayah|Natural Earth batas negara dan provinsi (1:10m)|Natural Earth|https://www.naturalearthdata.com/|Domain publik|Ya|Dunia|1:10 juta|SHP|5.x|Unduhan|Cocok untuk peta lokasi skala kecil dan inset.
Batas wilayah|Batas laut dan ZEE (Marine Regions)|Flanders Marine Institute|https://www.marineregions.org/|CC BY 4.0|Ya|Dunia|Vektor|SHP/GPKG|v12|Unduhan (isi formulir singkat)|Batas ZEE, laut teritorial 12 mil.
Batas wilayah|Batas DAS dan Sub DAS Indonesia|Kementerian Kehutanan (SIGAP)|https://sigap.menlhk.go.id/|Butuh izin tertulis sejak Sep 2026|Tidak|Indonesia|1:250.000|SHP|Beragam|Geoportal|Unduhan SHP SIGAP butuh izin tertulis. Tautkan saja.
Batas wilayah|Kawasan hutan dan fungsi kawasan|Kementerian Kehutanan (SIGAP)|https://sigap.menlhk.go.id/|Butuh izin tertulis|Tidak|Indonesia|1:250.000|SHP|Beragam|Geoportal|Tautkan saja.
Batas wilayah|Rencana Tata Ruang (RTRW/RDTR) GISTARU|Kementerian ATR/BPN|https://gistaru.atrbpn.go.id/|Syarat situs, tidak jelas|Tautkan saja|Indonesia|1:5.000-1:250.000|Peta web|Beragam|Peta web|Banyak RTRW hanya lihat, tidak unduh.
Batas wilayah|Kawasan konservasi dunia (WDPA)|UNEP-WCMC / IUCN|https://www.protectedplanet.net/|Syarat WDPA: non-komersial, tidak boleh sebar ulang|Tidak|Dunia|Vektor|SHP/GDB|Bulanan|Unduhan|Tautkan saja.
Jalan|Overture Transportation (jalan dan rel)|Overture Maps Foundation|https://docs.overturemaps.org/guides/transportation/|ODbL 1.0|Ya|Dunia|Vektor|GeoParquet|Bulanan|Unduhan S3 tanpa akun|Kelas jalan dari tag OSM, bukan status resmi.
Jalan|OpenStreetMap jalan (highway=*)|OpenStreetMap contributors|https://download.geofabrik.de/asia/indonesia.html|ODbL 1.0|Ya|Indonesia|Vektor|PBF/SHP|Harian|Geofabrik|Sumber utama data jalan terbuka.
Jalan|Jaringan jalan nasional dan provinsi PUPR (SIGI)|Kementerian PU|https://sigi.pu.go.id/|Syarat situs belum jelas|Tautkan saja|Indonesia|Vektor|Peta web/SHP|Beragam|Geoportal|Status jalan resmi.
Jalan|GRIP Global Roads Inventory|PBL Netherlands|https://www.globio.info/download-grip-dataset|Bebas dengan atribusi (cek syarat)|Cek dulu|Dunia|Vektor|SHP/GDB|2018|Unduhan|Jalan global terharmonisasi.
Transportasi|Bandara (OurAirports)|OurAirports|https://ourairports.com/data/|Domain publik|Ya|Dunia|Titik|CSV|Harian|Unduhan|Termasuk landasan pacu.
Transportasi|Pelabuhan dunia (World Port Index)|NGA (AS)|https://msi.nga.mil/Publications/WPI|Domain publik (pemerintah AS)|Ya|Dunia|Titik|CSV/SHP|Berkala|Unduhan|
Transportasi|Halte, stasiun, terminal (OSM public_transport)|OpenStreetMap contributors|https://www.openstreetmap.org/|ODbL 1.0|Ya|Dunia|Titik|PBF|Harian|Overpass/Geofabrik|
Transportasi|GTFS Transjakarta dan angkutan kota|Operator transportasi|https://transitfeeds.com/|Beda per operator|Cek dulu|Kota tertentu|Rute dan halte|GTFS|Beragam|Unduhan|
Bangunan|Overture Buildings (gabungan OSM, Google, Microsoft, Esri)|Overture Maps Foundation|https://docs.overturemaps.org/guides/buildings/|ODbL 1.0|Ya|Dunia|Poligon|GeoParquet|Bulanan|Unduhan S3 tanpa akun|Paling lengkap untuk Indonesia.
Bangunan|Google Open Buildings v3|Google Research|https://sites.research.google/open-buildings/|CC BY 4.0 atau ODbL (pilih)|Ya|Afrika, Asia Selatan/Tenggara, Amerika Latin|Poligon + skor|CSV/GeoParquet|2023|Unduhan GCS|Sudah termasuk di Overture.
Bangunan|Google Open Buildings 2.5D Temporal (tinggi dan tahun)|Google Research|https://sites.research.google/open-buildings/|CC BY 4.0|Ya|Global Selatan|Raster 4 m|GeoTIFF|2016-2023|Earth Engine / unduhan|Ketinggian bangunan per tahun.
Bangunan|Microsoft Global ML Building Footprints|Microsoft|https://github.com/microsoft/GlobalMLBuildingFootprints|ODbL 1.0|Ya|Dunia|Poligon|GeoJSONL|2022-2024|Unduhan|Sudah termasuk di Overture.
Bangunan|GHSL Built-up surface dan tinggi bangunan|EC JRC|https://human-settlement.emergency.copernicus.eu/|CC BY 4.0|Ya|Dunia|10-100 m|GeoTIFF|1975-2030|Unduhan|Luas terbangun per tahun.
Bangunan|World Settlement Footprint (WSF 2019, WSF Evolution)|DLR|https://geoservice.dlr.de/web/maps/eoc:wsf2019|CC BY 4.0|Ya|Dunia|10-30 m|GeoTIFF|1985-2019|Unduhan|
Fasum dan POI|Overture Places|Overture Maps Foundation|https://docs.overturemaps.org/guides/places/|CDLA Permissive 2.0|Ya|Dunia|Titik|GeoParquet|Bulanan|Unduhan S3 tanpa akun|3,4 juta tempat di kotak Indonesia.
Fasum dan POI|OpenStreetMap amenity/shop/tourism|OpenStreetMap contributors|https://www.openstreetmap.org/|ODbL 1.0|Ya|Dunia|Titik/poligon|PBF|Harian|Geofabrik/Overpass|
Fasum dan POI|Data Pokok Pendidikan (Dapodik) sekolah dengan koordinat|Kemendikdasmen|https://dapo.kemendikdasmen.go.id/|Data publik, syarat sebar ulang belum jelas|Tautkan saja|Indonesia|Titik|Tabel web|Semester|Web|Koordinat sekolah resmi.
Fasum dan POI|Referensi Data Kemendikbud (sekolah)|Kemendikdasmen|https://referensi.data.kemendikdasmen.go.id/|Data publik, syarat belum jelas|Tautkan saja|Indonesia|Titik|Web|Berkala|Web|
Fasum dan POI|Data fasilitas kesehatan (rumah sakit, puskesmas)|Kementerian Kesehatan|https://sirs.kemkes.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|Tabel/titik|Web|Berkala|Web|
Fasum dan POI|Healthsites.io|Global Healthsites Mapping Project|https://healthsites.io/|ODbL 1.0|Ya|Dunia|Titik|SHP/GeoJSON|Berkala|Unduhan (akun)|
Fasum dan POI|Data masjid (SIMAS)|Kementerian Agama|https://simas.kemenag.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|Tabel/titik|Web|Berkala|Web|
Fasum dan POI|Nama rupabumi (gazetir) Indonesia SINAR|Badan Informasi Geospasial|https://sinar.big.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|Titik|Web/CSV|Berkala|Web|Nama pulau, gunung, sungai baku.
Fasum dan POI|GeoNames|GeoNames|https://www.geonames.org/|CC BY 4.0|Ya|Dunia|Titik|TXT|Harian|Unduhan|Nama tempat dan koordinat.
Infrastruktur|Overture Base Infrastructure (jembatan, listrik, menara, dermaga)|Overture Maps Foundation|https://docs.overturemaps.org/guides/base/|ODbL 1.0|Ya|Dunia|Vektor|GeoParquet|Bulanan|Unduhan S3|
Infrastruktur|Pembangkit listrik dunia (Global Power Plant Database)|WRI|https://datasets.wri.org/dataset/globalpowerplantdatabase|CC BY 4.0|Ya|Dunia|Titik|CSV|2021|Unduhan|
Infrastruktur|Global Energy Monitor tracker (batubara, PLTU, tambang)|Global Energy Monitor|https://globalenergymonitor.org/|CC BY 4.0|Ya|Dunia|Titik|XLSX|Berkala|Unduhan (formulir)|Pernah dipakai untuk riset WALHI.
Infrastruktur|Jaringan listrik OSM (power=line)|OpenStreetMap contributors|https://www.openstreetmap.org/|ODbL 1.0|Ya|Dunia|Garis|PBF|Harian|Geofabrik|
Infrastruktur|Menara BTS dan sel (OpenCelliD)|Unwired Labs|https://opencellid.org/|CC BY-SA 4.0|Ya|Dunia|Titik|CSV|Harian|Unduhan (akun)|Lisensi share-alike.
Infrastruktur|Bendungan dunia (GOODD, GRanD)|GWSP / McGill|https://www.globaldamwatch.org/|CC BY 4.0|Cek dulu|Dunia|Titik/poligon|SHP|2019|Unduhan|
Infrastruktur|Kawasan industri dan tambang (OSM landuse=industrial/quarry)|OpenStreetMap contributors|https://www.openstreetmap.org/|ODbL 1.0|Ya|Dunia|Poligon|PBF|Harian|Geofabrik|
Infrastruktur|Area tambang global (Maus et al. 2022)|Maus et al., PANGAEA|https://doi.pangaea.de/10.1594/PANGAEA.942325|CC BY-SA 4.0|Ya|Dunia|Poligon|GPKG|2022|Unduhan|Tambang terbuka global, cocok untuk Kalimantan.
Infrastruktur|Wilayah izin usaha pertambangan (MODI/ESDM One Map)|Kementerian ESDM|https://geoportal.esdm.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|Poligon|Peta web|Berkala|Geoportal|
Sungai dan DAS|Overture Base Water (sungai, saluran, danau)|Overture Maps Foundation|https://docs.overturemaps.org/guides/base/|ODbL 1.0|Ya|Dunia|Vektor|GeoParquet|Bulanan|Unduhan S3|
Sungai dan DAS|OpenStreetMap waterway dan natural=water|OpenStreetMap contributors|https://www.openstreetmap.org/|ODbL 1.0|Ya|Dunia|Vektor|PBF|Harian|Geofabrik|
Sungai dan DAS|HydroSHEDS, HydroRIVERS, HydroBASINS|WWF / McGill|https://www.hydrosheds.org/|Syarat situs: bebas termasuk komersial dengan atribusi (v1.1 CC BY 4.0)|Cek dulu|Dunia|15 arcsec - 500 m|SHP/GeoTIFF|v1|Unduhan|Ada perbedaan syarat antar produk. Cek per produk.
Sungai dan DAS|MERIT Hydro (arah aliran, akumulasi)|Univ. Tokyo|https://global-hydrodynamics.github.io/MERIT_Hydro/|CC BY-NC 4.0 / ODbL (dua lisensi)|Cek dulu|Dunia|90 m|GeoTIFF|2019|Unduhan (formulir)|
Sungai dan DAS|Global River Widths (GRWL)|Allen & Pavelsky|https://zenodo.org/records/1297434|CC BY 4.0|Ya|Dunia|Garis 30 m|SHP|2018|Zenodo|Lebar sungai besar.
Sungai dan DAS|HydroLAKES (danau dunia)|WWF / McGill|https://www.hydrosheds.org/products/hydrolakes|Ikut syarat HydroSHEDS|Cek dulu|Dunia|Poligon|SHP|v1.0|Unduhan|Danau > 10 ha.
Sungai dan DAS|Batas DAS BPDAS (SIGAP)|Kementerian Kehutanan|https://sigap.menlhk.go.id/|Butuh izin tertulis|Tidak|Indonesia|1:250.000|SHP|Beragam|Geoportal|
Garis pantai|OSM coastline / land polygons|OpenStreetMap contributors (osmdata.openstreetmap.de)|https://osmdata.openstreetmap.de/data/land-polygons.html|ODbL 1.0|Ya|Dunia|Poligon|SHP|Harian|Unduhan|Garis pantai paling detail yang terbuka.
Garis pantai|Overture Base Land (daratan, pulau)|Overture Maps Foundation|https://docs.overturemaps.org/guides/base/|ODbL 1.0|Ya|Dunia|Poligon|GeoParquet|Bulanan|Unduhan S3|
Garis pantai|Garis pantai BIG (LPI)|Badan Informasi Geospasial|https://tanahair.indonesia.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|1:50.000|SHP|Beragam|Ina-Geoportal|
Garis pantai|Perubahan garis pantai global (Aqua Monitor / Global Shoreline)|Deltares / Luijendijk|https://aqua-monitor.appspot.com/|Cek syarat|Cek dulu|Dunia|Titik transek|CSV|1984-2016|Unduhan|Abrasi dan akresi.
Laut|GEBCO batimetri global|GEBCO / IHO-IOC|https://www.gebco.net/data-products/gridded-bathymetry-data|Domain publik|Ya|Dunia|15 arcsec (~450 m)|GeoTIFF/NetCDF|2025|Unduhan|
Laut|BATNAS batimetri nasional|Badan Informasi Geospasial|https://tanahair.indonesia.go.id/demnas/|Syarat belum jelas|Tautkan saja|Indonesia|6 arcsec (~180 m)|GeoTIFF|Berkala|Ina-Geoportal (akun)|
Laut|Global Mangrove Watch v3 (1996-2020)|GMW / Aberystwyth / JAXA|https://www.globalmangrovewatch.org/|CC BY 4.0|Ya|Dunia|25 m|SHP/GeoTIFF|1996-2020|Unduhan (Zenodo)|
Laut|Peta mangrove nasional (PMN)|Kementerian Kehutanan|https://sigap.menlhk.go.id/|Butuh izin tertulis|Tidak|Indonesia|1:50.000|SHP|2021-2024|Geoportal|
Laut|Allen Coral Atlas (terumbu karang dan habitat bentik)|Allen Coral Atlas|https://allencoralatlas.org/|CC BY 4.0|Ya|Tropis|5 m|GeoJSON/GPKG|2020-2024|Unduhan (akun)|
Laut|Padang lamun dan terumbu karang dunia (UNEP-WCMC)|UNEP-WCMC|https://data.unep-wcmc.org/|Syarat UNEP-WCMC (non-komersial)|Tidak|Dunia|Poligon|SHP|Beragam|Unduhan|
Laut|Suhu permukaan laut (NOAA OISST)|NOAA|https://www.ncei.noaa.gov/products/optimum-interpolation-sst|Domain publik|Ya|Dunia|0,25°|NetCDF|1981-sekarang|Unduhan|
Laut|Klorofil-a (NASA Ocean Color MODIS/VIIRS)|NASA|https://oceancolor.gsfc.nasa.gov/|Data NASA, bebas|Ya|Dunia|4 km|NetCDF|2002-sekarang|Unduhan (Earthdata)|
Laut|Pasang surut dan muka laut (Copernicus Marine)|Copernicus Marine Service|https://marine.copernicus.eu/|Lisensi Copernicus Marine (bebas dengan atribusi)|Ya|Dunia|Beragam|NetCDF|Beragam|Unduhan (akun)|
Laut|Lalu lintas kapal (Global Fishing Watch)|Global Fishing Watch|https://globalfishingwatch.org/datasets-and-code/|CC BY-NC 4.0|Tidak|Dunia|Grid|CSV|2012-sekarang|Unduhan (akun)|Non-komersial.
Ketinggian|Copernicus DEM GLO-30|ESA / Airbus|https://registry.opendata.aws/copernicus-dem/|Lisensi Copernicus DEM (bebas, wajib atribusi)|Ya|Dunia|30 m|COG GeoTIFF|2021|Unduhan S3 tanpa akun|
Ketinggian|Copernicus DEM GLO-90|ESA / Airbus|https://registry.opendata.aws/copernicus-dem/|Lisensi Copernicus DEM|Ya|Dunia|90 m|COG GeoTIFF|2021|Unduhan S3 tanpa akun|
Ketinggian|SRTM 1 arcsec|NASA / USGS|https://www.earthdata.nasa.gov/data/instruments/srtm|Domain publik|Ya|Dunia 60°LU-56°LS|30 m|HGT/GeoTIFF|2000|Earthdata (akun)|
Ketinggian|NASADEM|NASA|https://www.earthdata.nasa.gov/data/catalog/lpcloud-nasadem-hgt-001|Domain publik|Ya|Dunia|30 m|HGT|2020|Earthdata (akun)|
Ketinggian|ALOS World 3D 30 m (AW3D30)|JAXA|https://www.eorc.jaxa.jp/ALOS/en/aw3d30/|Syarat JAXA (bebas, atribusi)|Cek dulu|Dunia|30 m|GeoTIFF|v4|Unduhan (akun)|
Ketinggian|FABDEM (DEM tanpa pohon dan bangunan)|Univ. Bristol / Fathom|https://data.bris.ac.uk/data/dataset/s5hqmjcdj8yo2ibzi9b4ew3sn|CC BY-NC-SA 4.0|Tidak|Dunia|30 m|GeoTIFF|2023|Unduhan|Non-komersial, jadi tidak dikemas.
Ketinggian|DEMNAS BIG|Badan Informasi Geospasial|https://tanahair.indonesia.go.id/demnas/|Syarat belum jelas|Tautkan saja|Indonesia|8 m|GeoTIFF|Berkala|Ina-Geoportal (akun)|DEM paling detail yang terbuka untuk Indonesia.
Ketinggian|TanDEM-X 90 m|DLR|https://geoservice.dlr.de/web/dataguide/tdm90/|Lisensi DLR (riset, non-komersial)|Tidak|Dunia|90 m|GeoTIFF|2010-2015|Unduhan (akun)|
Ketinggian|Kontur, lereng, hillshade turunan Copernicus DEM|Rupabumi (turunan)|https://registry.opendata.aws/copernicus-dem/|Ikut lisensi Copernicus DEM|Ya|Indonesia|30 m|GPKG/GeoTIFF|2026|Dibuat Rupabumi|Dibuat otomatis per kab/kota.
Tutupan lahan|ESA WorldCover 10 m 2021 v200|ESA|https://esa-worldcover.org/|CC BY 4.0|Ya|Dunia|10 m|COG GeoTIFF|2020, 2021|Unduhan S3 tanpa akun|
Tutupan lahan|Esri Land Cover 10 m (Sentinel-2) 2017-2024|Esri / Impact Observatory|https://livingatlas.arcgis.com/landcoverexplorer/|CC BY 4.0|Ya|Dunia|10 m|GeoTIFF|2017-2024 tahunan|Unduhan|Seri tahunan.
Tutupan lahan|Dynamic World|Google / WRI|https://dynamicworld.app/|CC BY 4.0|Ya|Dunia|10 m|GeoTIFF|2015-sekarang|Earth Engine|Produksi via GEE gratis hanya non-komersial.
Tutupan lahan|MapBiomas Indonesia|MapBiomas Indonesia (Auriga dkk)|https://mapbiomas.nusantara.earth/|CC BY 4.0|Ya|Indonesia|30 m|GeoTIFF|2000-2022|Unduhan|Seri tahunan khusus Indonesia.
Tutupan lahan|Peta penutupan lahan nasional KLHK|Kementerian Kehutanan|https://sigap.menlhk.go.id/|Butuh izin tertulis|Tidak|Indonesia|1:250.000|SHP|1990-2024|Geoportal|
Tutupan lahan|Copernicus Global Land Cover 100 m (CGLS-LC100)|Copernicus Land Service|https://land.copernicus.eu/global/products/lc|Lisensi Copernicus (bebas)|Ya|Dunia|100 m|GeoTIFF|2015-2019|Unduhan|
Tutupan lahan|GLAD Global Land Cover and Land Use Change|UMD GLAD|https://glad.umd.edu/dataset/GLCLUC2020|CC BY 4.0|Ya|Dunia|30 m|GeoTIFF|2000-2020|Unduhan|
Tutupan lahan|Overture Base Land Use (permukiman, sawah, makam)|Overture Maps Foundation|https://docs.overturemaps.org/guides/base/|ODbL 1.0|Ya|Dunia|Poligon|GeoParquet|Bulanan|Unduhan S3|Hanya area yang dipetakan.
Tutupan lahan|Lahan sawah baku (LBS) Kementan/ATR|Kementan / ATR-BPN|https://satupeta.pertanian.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|1:5.000|Peta web|2019-2024|Peta web|
Tutupan lahan|Peta perkebunan sawit global (Descals et al.)|Descals et al. 2021|https://zenodo.org/records/4473715|CC BY 4.0|Ya|Dunia|10 m|GeoTIFF|2019|Zenodo|Sawit industri dan rakyat.
Tutupan lahan|Nusantara Atlas sawit dan pulp|TheTreeMap|https://nusantara-atlas.org/|Syarat situs|Cek dulu|Indonesia, Malaysia|Vektor|Peta web|Harian|Peta web|
Hutan|Hansen Global Forest Change 2000-2024 v1.12|UMD|https://storage.googleapis.com/earthenginepartners-hansen/GFC-2024-v1.12/download.html|CC BY 4.0|Ya|Dunia|30 m|GeoTIFF|2000-2024|Unduhan GCS tanpa akun|
Hutan|JRC Tropical Moist Forest (TMF)|EC JRC|https://forobs.jrc.ec.europa.eu/TMF|Lisensi Copernicus/JRC (bebas dengan atribusi)|Ya|Tropis|30 m|GeoTIFF|1990-2024|Unduhan|Deforestasi dan degradasi tahunan.
Hutan|Primary humid tropical forest 2001 (Turubanova)|UMD|https://glad.umd.edu/dataset/primary-forest-humid-tropics|CC BY 4.0|Ya|Tropis|30 m|GeoTIFF|2001|Unduhan|
Hutan|Tinggi kanopi global (Lang/ETH 2020, Meta-WRI 1 m)|ETH Zurich / Meta-WRI|https://langnico.github.io/globalcanopyheight/|CC BY 4.0|Ya|Dunia|10 m / 1 m|GeoTIFF|2020|Unduhan|
Hutan|Biomassa di atas tanah ESA CCI|ESA Climate Change Initiative|https://climate.esa.int/en/projects/biomass/|Lisensi ESA CCI (bebas)|Ya|Dunia|100 m|GeoTIFF|2010-2021|Unduhan|
Hutan|Peringatan deforestasi GLAD/RADD (Global Forest Watch)|WRI / Wageningen|https://www.globalforestwatch.org/|CC BY 4.0|Ya|Tropis|10-30 m|GeoTIFF|Mingguan|API/unduhan|
Gambut|Peta gambut Indonesia (Kementan BBSDLP 2019)|Kementan|https://bbsdlp.litbang.pertanian.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|1:50.000|SHP|2019|Web|
Gambut|Global Peatland Map (Global Peatlands Initiative)|UNEP|https://www.globalpeatlands.org/|Cek syarat|Cek dulu|Dunia|1 km|GeoTIFF|2022|Unduhan|
Gambut|Kesatuan Hidrologis Gambut (KHG) dan restorasi BRGM|BRGM / Kementerian Kehutanan|https://brgm.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|1:250.000|Peta web|Beragam|Peta web|
Gambut|Peatland extent Gumbricht (CIFOR tropical wetlands)|CIFOR|https://data.cifor.org/|CC BY 4.0|Cek dulu|Tropis|232 m|GeoTIFF|2017|Dataverse|
Tanah|SoilGrids 250 m v2.0|ISRIC|https://www.isric.org/explore/soilgrids|CC BY 4.0|Ya|Dunia|250 m|COG GeoTIFF|2020|WebDAV/WCS tanpa akun|pH, karbon organik, tekstur, dll.
Tanah|Harmonized World Soil Database v2.0|FAO / IIASA|https://www.fao.org/soils-portal/data-hub/|CC BY 4.0 (cek)|Cek dulu|Dunia|1 km|Raster + MDB|2023|Unduhan|
Tanah|Peta tanah semi-detail Kementan BBSDLP|Kementan|https://bbsdlp.litbang.pertanian.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|1:50.000|SHP|Beragam|Web|
Tanah|Peta erodibilitas tanah global (K-factor, ESDAC)|EC JRC ESDAC|https://esdac.jrc.ec.europa.eu/|Syarat ESDAC (non-komersial)|Tidak|Dunia|25 km|GeoTIFF|2017|Unduhan (formulir)|
Geologi|Peta geologi lembar 1:250.000|Badan Geologi ESDM|https://geologi.esdm.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|1:250.000|SHP/PDF|Beragam|Geoportal ESDM|
Geologi|GLiM litologi global|Hartmann & Moosdorf|https://www.geo.uni-hamburg.de/en/geologie/forschung/aquatische-geochemie/glim.html|CC BY 3.0|Ya|Dunia|1:3,75 juta|SHP|2012|PANGAEA|
Geologi|Sesar aktif (PuSGeN 2017 dan GEM Global Active Faults)|PuSGeN / GEM Foundation|https://github.com/GEMScienceTools/gem-global-active-faults|CC BY-SA 4.0 (GEM)|Ya|Dunia|Garis|GeoJSON|2019|Unduhan|
Geologi|Gunung api aktif (Smithsonian GVP)|Smithsonian Institution|https://volcano.si.edu/|Syarat Smithsonian (bebas dengan atribusi)|Cek dulu|Dunia|Titik|CSV|Berkala|Unduhan|
Geologi|Kawasan rawan bencana gunung api MAGMA|PVMBG|https://magma.esdm.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|Peta|PDF/peta web|Berkala|Web|
Bencana|InaRISK (bahaya banjir, longsor, gempa, tsunami, karhutla)|BNPB|https://inarisk.bnpb.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|Grid 100 m-1 km|Peta web/WMS|2016-2023|Web|
Bencana|DIBI data kejadian bencana|BNPB|https://dibi.bnpb.go.id/|Data publik|Tautkan saja|Indonesia|Tabel per kab/kota|XLSX|1815-sekarang|Web|Bisa digabung ke peta kab/kota dengan menyebut sumber.
Bencana|Katalog gempa USGS|USGS|https://earthquake.usgs.gov/earthquakes/search/|Domain publik|Ya|Dunia|Titik|CSV/GeoJSON|1900-sekarang|API tanpa akun|
Bencana|Katalog gempa BMKG|BMKG|https://www.bmkg.go.id/|Terbit ulang dan komersial butuh izin tertulis|Tautkan saja|Indonesia|Titik|Web|Real time|Web|
Bencana|Titik panas NASA FIRMS (MODIS, VIIRS)|NASA LANCE FIRMS|https://firms.modaps.eosdis.nasa.gov/|Data NASA, bebas, wajib sebut FIRMS|Ya|Dunia|375 m - 1 km|SHP/CSV|2000-sekarang|Unduhan (akun untuk API)|
Bencana|Area terbakar MODIS MCD64A1|NASA|https://lpdaac.usgs.gov/products/mcd64a1v061/|Data NASA, bebas|Ya|Dunia|500 m|HDF/GeoTIFF|2000-sekarang|Earthdata|
Bencana|Global Flood Database|Cloud to Street / Tellman|https://global-flood-database.cloudtostreet.ai/|CC BY-NC 4.0|Tidak|Dunia|250 m|GeoTIFF|2000-2018|Unduhan|Non-komersial.
Bencana|Bahaya banjir sungai JRC (return period)|EC JRC|https://data.jrc.ec.europa.eu/collection/id-0054|CC BY 4.0|Ya|Dunia|90 m|GeoTIFF|2024|Unduhan|
Bencana|Longsor global NASA (Global Landslide Catalog dan susceptibility)|NASA|https://gpm.nasa.gov/landslides/data.html|Data NASA, bebas|Ya|Dunia|1 km / titik|GeoTIFF/CSV|2007-sekarang|Unduhan|
Bencana|Tsunami historis NOAA NCEI|NOAA|https://www.ngdc.noaa.gov/hazard/tsu_db.shtml|Domain publik|Ya|Dunia|Titik|CSV|2100 SM-sekarang|Unduhan|
Bencana|Peta bahaya gempa (GEM Global Seismic Hazard)|GEM Foundation|https://www.globalquakemodel.org/product/global-seismic-hazard-map|CC BY-NC-SA 4.0|Tidak|Dunia|Grid|GeoTIFF|2023|Unduhan|
Bencana|Kekeringan (SPEI global)|CSIC|https://spei.csic.es/database.html|ODbL|Ya|Dunia|0,5°|NetCDF|1901-sekarang|Unduhan|
Air permukaan|JRC Global Surface Water v1.4 (kejadian, perubahan, musiman)|EC JRC / Google|https://global-surface-water.appspot.com/download|Bebas dengan atribusi EC JRC/Google|Ya|Dunia|30 m|GeoTIFF|1984-2021|Unduhan GCS tanpa akun|
Air permukaan|Rawa dan lahan basah global (GLWD v2)|WWF / McGill|https://www.hydrosheds.org/products/glwd|CC BY 4.0|Ya|Dunia|500 m|GeoTIFF|2024|Unduhan|
Iklim|CHIRPS curah hujan harian/bulanan|UCSB Climate Hazards Center|https://www.chc.ucsb.edu/data/chirps|Domain publik (CC0)|Ya|50°LU-50°LS|5 km|GeoTIFF|1981-sekarang|Unduhan tanpa akun|
Iklim|GPM IMERG curah hujan|NASA|https://gpm.nasa.gov/data/imerg|Data NASA, bebas|Ya|Dunia|10 km, 30 menit|NetCDF/GeoTIFF|2000-sekarang|Earthdata|
Iklim|ERA5 / ERA5-Land reanalisis|ECMWF / Copernicus C3S|https://cds.climate.copernicus.eu/|Lisensi Copernicus (bebas dengan atribusi)|Ya|Dunia|9-31 km|NetCDF/GRIB|1940-sekarang|CDS API (akun)|
Iklim|WorldClim 2.1 (iklim rata-rata dan proyeksi)|WorldClim|https://www.worldclim.org/|CC BY 4.0|Ya|Dunia|1 km|GeoTIFF|1970-2000, 2021-2100|Unduhan|
Iklim|CHELSA iklim 1 km|WSL|https://chelsa-climate.org/|CC0 / CC BY 4.0 (cek versi)|Cek dulu|Dunia|1 km|GeoTIFF|1981-2010|Unduhan|
Iklim|TerraClimate bulanan|Univ. Idaho|https://www.climatologylab.org/terraclimate.html|CC0|Ya|Dunia|4 km|NetCDF|1958-sekarang|Unduhan|
Iklim|Data stasiun BMKG (Data Online)|BMKG|https://dataonline.bmkg.go.id/|Terbit ulang dan komersial butuh izin tertulis|Tautkan saja|Indonesia|Stasiun|CSV|1981-sekarang|Web (akun)|
Iklim|Klasifikasi iklim Köppen-Geiger 1 km|Beck et al. 2023|https://www.gloh2o.org/koppen/|CC BY 4.0|Ya|Dunia|1 km|GeoTIFF|1901-2099|Unduhan|
Suhu|MODIS suhu permukaan tanah (MOD11A2)|NASA|https://lpdaac.usgs.gov/products/mod11a2v061/|Data NASA, bebas|Ya|Dunia|1 km|HDF/GeoTIFF|2000-sekarang|Earthdata|
Suhu|Landsat Collection 2 Level-2 suhu permukaan|USGS|https://www.usgs.gov/landsat-missions/landsat-collection-2-level-2-science-products|Domain publik|Ya|Dunia|30 m|GeoTIFF|1982-sekarang|EarthExplorer / AWS (requester pays)|
Suhu|Pulau panas perkotaan global (Yale SUHI)|Yale Center for Earth Observation|https://yceo.yale.edu/research/global-surface-uhi-explorer|Cek syarat|Cek dulu|Kota dunia|300 m|GeoTIFF|2003-2018|Unduhan|
Citra|Sentinel-2 L2A COG|ESA Copernicus / Element 84|https://registry.opendata.aws/sentinel-2-l2a-cogs/|Lisensi Copernicus Sentinel (bebas, atribusi)|Ya|Dunia|10 m|COG GeoTIFF|2017-sekarang|S3/STAC tanpa akun|
Citra|Sentinel-1 SAR GRD/RTC|ESA Copernicus|https://dataspace.copernicus.eu/|Lisensi Copernicus Sentinel|Ya|Dunia|10 m|GeoTIFF/SAFE|2014-sekarang|Copernicus Data Space (akun)|Tembus awan, cocok untuk banjir.
Citra|Landsat 5-9 Collection 2|USGS / NASA|https://www.usgs.gov/landsat-missions|Domain publik|Ya|Dunia|30 m|GeoTIFF|1984-sekarang|EarthExplorer (akun)|
Citra|Komposit Sentinel-2 tahunan tanpa awan (EOX Sentinel-2 cloudless)|EOX|https://s2maps.eu/|CC BY-NC-SA 4.0 (2018+); CC BY 4.0 (2016)|Cek dulu|Dunia|10 m|Ubin/GeoTIFF|2016-2024|Unduhan berbayar/ubin|
Citra|Planet NICFI basemap tropis|Planet / NICFI|https://www.planet.com/nicfi/|Lisensi NICFI (non-komersial, tidak boleh sebar ulang)|Tidak|Tropis|4,77 m|GeoTIFF|2015-2024|Akun|
Citra|Citra malam hari VIIRS (Black Marble, EOG)|NASA / Colorado School of Mines|https://eogdata.mines.edu/products/vnl/|CC BY 4.0|Ya|Dunia|500 m|GeoTIFF|2012-sekarang|Unduhan (akun)|
Citra|OpenAerialMap (foto udara dan drone terbuka)|HOT|https://openaerialmap.org/|CC BY 4.0 (umumnya, cek per citra)|Cek dulu|Titik-titik dunia|1-50 cm|GeoTIFF|Beragam|Unduhan|
Citra|NDVI Sentinel-2 dan MODIS (MOD13Q1)|NASA / Copernicus|https://lpdaac.usgs.gov/products/mod13q1v061/|Data NASA, bebas|Ya|Dunia|250 m|HDF/GeoTIFF|2000-sekarang|Earthdata|
Penduduk|Meta HRSL kepadatan penduduk 30 m (umum, anak, lansia, perempuan)|Meta / CIESIN|https://registry.opendata.aws/dataforgood-fb-hrsl/|CC BY 4.0|Ya|Dunia (sebagian besar)|30 m|COG GeoTIFF|2015-2020|Unduhan S3 tanpa akun|
Penduduk|WorldPop 100 m (2000-2020) dan Global2 (2015-2030)|WorldPop, Univ. Southampton|https://hub.worldpop.org/|CC BY 4.0|Ya|Dunia|100 m|GeoTIFF|2000-2030|Unduhan|
Penduduk|GHSL Population (GHS-POP)|EC JRC|https://human-settlement.emergency.copernicus.eu/download.php|CC BY 4.0|Ya|Dunia|100 m - 1 km|GeoTIFF|1975-2030|Unduhan|
Penduduk|LandScan Global|ORNL|https://landscan.ornl.gov/|CC BY 4.0 (sejak 2022)|Ya|Dunia|1 km|GeoTIFF|2000-2023|Unduhan (akun)|
Penduduk|Statistik BPS (jumlah penduduk per kab/kota, kecamatan)|Badan Pusat Statistik|https://www.bps.go.id/|Data publik, wajib sebut BPS|Ya|Indonesia|Tabel|XLSX|Tahunan|Web/API (akun untuk API)|Angka bisa digabung ke batas wilayah dengan menyebut BPS.
Penduduk|Kependudukan Dukcapil (DKB semester)|Kemendagri Dukcapil|https://gis.dukcapil.kemendagri.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|Desa|Peta web|Semester|Web|
Sosial ekonomi|Indeks kekayaan relatif (Meta RWI)|Meta Data for Good|https://dataforgood.facebook.com/dfg/tools/relative-wealth-index|CC BY-NC 4.0|Tidak|Negara berkembang|2,4 km|CSV|2021|HDX|Non-komersial.
Sosial ekonomi|Potensi Desa (Podes) agregat|BPS|https://www.bps.go.id/|Data publik (mikrodata berbayar)|Tautkan saja|Indonesia|Desa|Tabel|3 tahunan|Web|
Sosial ekonomi|Kemiskinan dan IPM per kab/kota|BPS|https://www.bps.go.id/|Data publik, sebut BPS|Ya|Indonesia|Kab/kota|XLSX|Tahunan|Web|
Sosial ekonomi|Waktu tempuh ke kota dan faskes (Malaria Atlas Project)|MAP / Oxford|https://malariaatlas.org/|CC BY 4.0|Ya|Dunia|1 km|GeoTIFF|2015-2020|Unduhan|
Sosial ekonomi|Konektivitas internet (Ookla open data)|Ookla|https://registry.opendata.aws/speedtest-global-performance/|CC BY-NC-SA 4.0|Tidak|Dunia|Ubin 600 m|Parquet|Kuartalan|S3 tanpa akun|Non-komersial.
Kesehatan|Prevalensi dan aksesibilitas fasilitas kesehatan (Healthsites, OSM)|Healthsites / OSM|https://healthsites.io/|ODbL 1.0|Ya|Dunia|Titik|SHP|Berkala|Unduhan|
Pertanian|Produktivitas dan luas panen (SPAM MapSPAM)|IFPRI|https://www.mapspam.info/|CC BY 4.0|Ya|Dunia|10 km|GeoTIFF|2010, 2020|Unduhan|
Pertanian|Peta lahan baku sawah (Kementan/ATR)|Kementan / ATR-BPN|https://satupeta.pertanian.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|Poligon|Peta web|Berkala|Web|
Pertanian|Statistik pertanian dan pangan per kab/kota|BPS / Kementan|https://www.bps.go.id/|Data publik, sebut sumber|Ya|Indonesia|Tabel|XLSX|Tahunan|Web|
Pertanian|Peta kesesuaian lahan global (GAEZ v4)|FAO / IIASA|https://gaez.fao.org/|CC BY-NC-SA 3.0 IGO|Tidak|Dunia|1-10 km|GeoTIFF|2021|Unduhan|
Keanekaragaman hayati|GBIF occurrence (kemunculan spesies)|GBIF|https://www.gbif.org/|CC0 / CC BY / CC BY-NC per dataset|Cek dulu|Dunia|Titik|CSV|Harian|API|
Keanekaragaman hayati|Peta sebaran spesies IUCN Red List|IUCN|https://www.iucnredlist.org/resources/spatial-data-download|Syarat IUCN, non-komersial|Tidak|Dunia|Poligon|SHP|Tahunan|Unduhan (akun)|
Keanekaragaman hayati|Key Biodiversity Areas|KBA Partnership|https://www.keybiodiversityareas.org/|Syarat KBA, non-komersial|Tidak|Dunia|Poligon|SHP|Tahunan|Unduhan (akun)|
Keanekaragaman hayati|Ekoregion dunia (RESOLVE 2017)|RESOLVE|https://ecoregions.appspot.com/|CC BY 4.0|Ya|Dunia|Poligon|SHP|2017|Unduhan|
Peta dasar|Natural Earth (fisik dan budaya, 1:10m-1:110m)|Natural Earth|https://www.naturalearthdata.com/|Domain publik|Ya|Dunia|1:10 juta|SHP/GPKG|5.1|Unduhan|
Peta dasar|OpenStreetMap ekstrak Indonesia (Geofabrik)|Geofabrik / OSM|https://download.geofabrik.de/asia/indonesia.html|ODbL 1.0|Ya|Indonesia|Vektor|PBF/SHP|Harian|Unduhan tanpa akun|Semua tema OSM sekaligus.
Peta dasar|Overture Maps seluruh tema|Overture Maps Foundation|https://overturemaps.org/download/|ODbL / CDLA Permissive 2.0|Ya|Dunia|Vektor|GeoParquet|Bulanan|S3/Azure tanpa akun|
Peta dasar|Alamat (Overture Addresses)|Overture Maps Foundation|https://docs.overturemaps.org/guides/addresses/|Beda per sumber alamat|Cek dulu|Sebagian negara|Titik|GeoParquet|Bulanan|S3|
Peta dasar|Peta RBI 1:25.000 dan 1:50.000 (semua tema)|Badan Informasi Geospasial|https://tanahair.indonesia.go.id/|Syarat belum jelas|Tautkan saja|Indonesia|1:25.000-1:250.000|SHP/GDB|Beragam|Ina-Geoportal (akun)|
Peta dasar|Satu Data Indonesia (dataset geospasial K/L)|Bappenas|https://data.go.id/|Beda per dataset (banyak CC BY)|Cek dulu|Indonesia|Beragam|CSV/SHP|Beragam|Web|
Peta dasar|Portal geospasial provinsi/kab (contoh: Geoportal Kalsel)|Pemda|https://geoportal.kalselprov.go.id/|Beda per portal|Cek dulu|Daerah|Beragam|SHP/WMS|Beragam|Web|
"""
