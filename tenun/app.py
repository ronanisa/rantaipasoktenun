"""Aplikasi Sistem Rantai Pasok & Kalkulasi Nilai Tambah Wastra Tenun Lombok (berdasarkan SRS)."""
import io, os, json, hashlib, urllib.parse
from datetime import date, datetime, timedelta
import pandas as pd
import streamlit as st
import core as C

st.set_page_config(page_title="Rantai Pasok Tenun Lombok", page_icon="🧵", layout="wide")

CSS = """
<style>
html, body, [class*="css"], .stMarkdown p, label, .stTextInput input, .stNumberInput input,
.stSelectbox div, .stTextArea textarea, .stButton button, .stDataFrame { font-size: 16pt !important; }
h1 { font-size: 30pt !important; } h2 { font-size: 24pt !important; } h3 { font-size: 20pt !important; }
.stButton button, .stFormSubmitButton button { min-height: 3rem; font-weight: 600; }
[data-testid="stMetricValue"] { font-size: 24pt !important; }
</style>
"""

def base_url():
    try:
        return st.secrets.get("TENUN_BASE_URL", os.environ.get("TENUN_BASE_URL", "http://localhost:8501"))
    except Exception:
        return os.environ.get("TENUN_BASE_URL", "http://localhost:8501")

def df(rows_, cols=None):
    d = pd.DataFrame(rows_)
    return d[cols] if cols and not d.empty else d

def tampil(rows_, cols=None, kosong="Belum ada data."):
    if not rows_:
        st.info(kosong)
    else:
        st.dataframe(df(rows_, cols), hide_index=True)

def daftar_batch(user):
    sql = """SELECT b.*, u.nama penenun_nama FROM batch b LEFT JOIN users u ON u.username=b.penenun"""
    if user["peran"] == "Pengrajin":  # N-REQ-2.1
        return C.rows(sql + " WHERE b.penenun=? ORDER BY b.id DESC", (user["username"],))
    return C.rows(sql + " ORDER BY b.id DESC")

def pilih_batch(user, key):
    bs = daftar_batch(user)
    if not bs:
        st.info("Belum ada batch produksi. Buat batch di tab 'Batch' pada halaman Produksi & VSM.")
        return None
    pilihan = {f"{b['kode']} — {b['motif']} ({b['penenun_nama'] or b['penenun']})": b for b in bs}
    return pilihan[st.selectbox("Pilih batch", list(pilihan), key=key)]

# =================== Halaman publik: verifikasi QR ===================
def halaman_verifikasi_publik(kode, sig_param=""):
    st.title("🔍 Verifikasi Keaslian Wastra Tenun")
    cert = C.rows("SELECT * FROM sertifikat WHERE kode=?", (kode,))
    if not cert:
        st.error("❌ Kode sertifikat tidak ditemukan. Produk ini tidak dapat diverifikasi.")
        return
    cert = cert[0]
    payload = json.loads(cert["payload"])
    sah = C.verifikasi(payload, cert["signature"]) and (not sig_param or cert["signature"].startswith(sig_param))
    if sah:
        st.success("✅ Tanda tangan digital (SHA-256) VALID — label ini asli dan data tidak diubah.")
    else:
        st.error("❌ Tanda tangan digital TIDAK VALID — label mungkin dipalsukan atau datanya diubah.")
    st.subheader(f"Motif {payload['motif']}")
    c1, c2 = st.columns(2)
    c1.markdown(f"**Penenun:** {payload['penenun']}  \n**Sentra:** {payload['sentra']}  \n**Kualitas:** {payload['kualitas']}")
    c2.markdown(f"**Benang:** {payload['benang']}  \n**Pewarna:** {payload['pewarna']}  \n**Jam kerja aktif:** {payload['jam_aktif']:.1f} jam")
    st.markdown(f"**Filosofi motif:** {payload['filosofi']}")
    st.caption(f"{payload['hak_cipta']} · Diterbitkan {payload['terbit']} · Kode {cert['kode']}")

# =================== Dashboard ===================
def halaman_dashboard(user):
    st.title("🧵 Sistem Rantai Pasok Wastra Tenun Lombok")
    st.caption("Sentra Sukarare, Lombok Tengah — keterkaitan dengan pemasok benang Bali")
    n = lambda sql: C.rows(sql)[0]["n"] or 0
    a, b, c, d = st.columns(4)
    a.metric("Batch produksi", n("SELECT COUNT(*) n FROM batch"))
    b.metric("Batch berjalan", n("SELECT COUNT(*) n FROM batch WHERE status='Berjalan'"))
    c.metric("Pre-order", n("SELECT COUNT(*) n FROM preorder"))
    d.metric("Total DP diterima", C.rp(n("SELECT SUM(dp) n FROM preorder")))
    st.subheader("Ketimpangan rasio surplus antar aktor (temuan riset pada SRS)")
    st.bar_chart(pd.DataFrame({"Rasio surplus (%)": C.BENCH_SURPLUS}))
    st.markdown("Pengrajin mencatat **rasio nilai tambah bruto 68,26%**, tetapi hanya **8,17%** tersisa sebagai surplus usaha "
                "(84,27% nilai tambah terserap upah tenaga kerja, 3,77% penyusutan, 11,96% surplus). "
                "Target aplikasi: rasio surplus pengrajin **di atas 15%**.")
    if user["peran"] == "Administrator Koperasi":
        if st.button("Muat data contoh"):
            st.success("Data contoh dimuat.") if C.seed_demo() else st.warning("Data sudah ada; data contoh tidak ditambahkan.")

# =================== Modul 1: Pengadaan ===================
def halaman_pengadaan(user):
    st.title("📦 Pengadaan & Logistik Bahan Baku")
    t1, t2, t3 = st.tabs(["Master Bahan", "Logistik Bali–Lombok", "Pembelian Kolektif"])
    with t1:  # F-REQ-1.1
        tampil(C.rows("SELECT kategori, nama, satuan, harga_min, harga_max, stok FROM bahan ORDER BY kategori, nama"))
        st.caption("Harga 0 = belum diisi (mis. sutra dan pewarna tidak punya harga acuan di SRS).")
        with st.form("f_bahan"):
            c = st.columns(3)
            kat = c[0].selectbox("Kategori", ["Benang", "Pewarna Alami", "Pewarna Sintetis"])
            nama = c[1].text_input("Nama bahan")
            sat = c[2].text_input("Satuan", value="unit")
            c = st.columns(3)
            hmin = c[0].number_input("Harga min (Rp)", min_value=0, value=0, step=500)
            hmax = c[1].number_input("Harga maks (Rp)", min_value=0, value=0, step=500)
            stok = c[2].number_input("Stok", min_value=0.0, value=0.0)
            if st.form_submit_button("Simpan / perbarui bahan") and nama.strip():
                C.run("""INSERT INTO bahan(kategori,nama,satuan,harga_min,harga_max,stok) VALUES(?,?,?,?,?,?)
                         ON CONFLICT(nama) DO UPDATE SET kategori=excluded.kategori, satuan=excluded.satuan,
                         harga_min=excluded.harga_min, harga_max=excluded.harga_max, stok=excluded.stok""",
                      (kat, nama.strip(), sat, hmin, hmax, stok))
                st.success("Tersimpan."); st.rerun()
    with t2:  # F-REQ-1.2
        bahan = [r["nama"] for r in C.rows("SELECT nama FROM bahan ORDER BY nama")]
        with st.form("f_kirim"):
            c = st.columns(3)
            tgl = c[0].date_input("Tanggal kirim", value=date.today())
            bh = c[1].selectbox("Bahan", bahan)
            kg = c[2].number_input("Berat (kg)", min_value=0.0, value=1.0)
            c = st.columns(3)
            biaya = c[0].number_input("Biaya kirim per kg (Rp)", min_value=0, value=17000, step=500)
            pem = c[1].text_input("Pemasok", value=user["nama"] if user["peran"] == "Pemasok" else "")
            byr = c[2].selectbox("Status pembayaran", ["DP dibayar", "Cash before shipment (lunas)", "Belum dibayar"])
            cat = st.text_input("Catatan")
            if st.form_submit_button("Catat pengiriman"):
                if not 17000 <= biaya <= 17500:
                    st.warning("Biaya di luar kisaran acuan SRS (Rp17.000–Rp17.500/kg); tetap dicatat.")
                C.run("INSERT INTO pengiriman(tanggal,bahan,berat_kg,biaya_per_kg,pemasok,status_bayar,status_kirim,eta,catatan) VALUES(?,?,?,?,?,?,?,?,?)",
                      (str(tgl), bh, kg, biaya, pem, byr, "Dalam perjalanan", str(tgl + timedelta(days=3)), cat))
                st.success("Pengiriman dicatat (estimasi tiba 3 hari)."); st.rerun()
        kirim = C.rows("SELECT * FROM pengiriman ORDER BY id DESC")
        for k in kirim:
            k["total_biaya_kirim"] = C.rp(k["berat_kg"] * k["biaya_per_kg"])
        tampil(kirim, ["id", "tanggal", "bahan", "berat_kg", "biaya_per_kg", "total_biaya_kirim", "pemasok", "status_bayar", "status_kirim", "eta"])
        if kirim:
            c = st.columns([1, 2])
            pid = c[0].selectbox("Ubah status pengiriman ID", [k["id"] for k in kirim])
            st_new = c[1].selectbox("Status baru", ["Dalam perjalanan", "Tiba di Lombok", "Dibatalkan"])
            if st.button("Perbarui status"):
                C.run("UPDATE pengiriman SET status_kirim=? WHERE id=?", (st_new, pid))
                if st_new == "Tiba di Lombok":
                    r = C.rows("SELECT bahan, berat_kg FROM pengiriman WHERE id=?", (pid,))[0]
                    C.run("UPDATE bahan SET stok=stok+? WHERE nama=?", (r["berat_kg"], r["bahan"]))
                st.rerun()
    with t3:  # F-REQ-1.3
        bahan = [r["nama"] for r in C.rows("SELECT nama FROM bahan ORDER BY nama")]
        with st.form("f_kolektif"):
            c = st.columns(3)
            kel = c[0].text_input("Kelompok", value="Lumbung Sengsek")
            bh = c[1].selectbox("Bahan", bahan, key="kol_bhn")
            qty = c[2].number_input("Total jumlah", min_value=0.0, value=10.0)
            c = st.columns(3)
            hn = c[0].number_input("Harga normal/unit (Rp)", min_value=0, value=3500, step=250)
            hk = c[1].number_input("Harga kolektif/unit (Rp)", min_value=0, value=3250, step=250)
            ang = c[2].text_input("Anggota peserta (pisah koma)")
            if st.form_submit_button("Catat pembelian kolektif"):
                C.run("INSERT INTO pembelian_kolektif(tanggal,kelompok,bahan,qty,harga_normal,harga_kolektif,anggota) VALUES(?,?,?,?,?,?,?)",
                      (str(date.today()), kel, bh, qty, hn, hk, ang))
                st.rerun()
        kol = C.rows("SELECT * FROM pembelian_kolektif ORDER BY id DESC")
        for k in kol:
            k["penghematan"] = C.rp((k["harga_normal"] - k["harga_kolektif"]) * k["qty"])
        tampil(kol, ["tanggal", "kelompok", "bahan", "qty", "harga_normal", "harga_kolektif", "penghematan", "anggota"])

# =================== Modul 2: Produksi / VSM ===================
def halaman_produksi(user):
    st.title("🧶 Produksi & Value Stream Mapping")
    t1, t2, t3, t4 = st.tabs(["Batch", "Log Tahapan", "Analisis Lead Time", "Antrean Pemotif"])
    with t1:
        petugas = C.rows("SELECT username, nama FROM users WHERE peran='Pengrajin'")
        orders = [o for o in C.rows("SELECT * FROM preorder ORDER BY id") if C.dp_terpenuhi(o)]
        motifs = [m["nama"] for m in C.rows("SELECT nama FROM motif ORDER BY nama")]
        with st.form("f_batch"):
            c = st.columns(3)
            motif = c[0].selectbox("Motif", motifs) if motifs else c[0].text_input("Motif")
            kual = c[1].selectbox("Kualitas", list(C.KUALITAS))
            pnl = {p["nama"]: p["username"] for p in petugas}
            if user["peran"] == "Pengrajin":
                pen = user["username"]; c[2].text_input("Penenun", value=user["nama"], disabled=True)
            else:
                pen = pnl[c[2].selectbox("Penenun", list(pnl))] if pnl else ""
            ol = {"(tanpa pre-order)": None, **{f"{o['kode']} — {o['pembeli']}": o["id"] for o in orders}}
            oid = ol[st.selectbox("Hubungkan pre-order (DP ≥ 25% terpenuhi)", list(ol))]
            if st.form_submit_button("Buat batch"):
                kode = f"TNN-{date.today():%Y%m%d}-{C.rows('SELECT COUNT(*)+1 n FROM batch')[0]['n']:02d}"
                C.run("INSERT INTO batch(kode,dibuat,motif,kualitas,penenun,order_id) VALUES(?,?,?,?,?,?)",
                      (kode, str(date.today()), motif, kual, pen, oid))
                st.success(f"Batch {kode} dibuat."); st.rerun()
        bs = daftar_batch(user)
        tampil(bs, ["kode", "dibuat", "motif", "kualitas", "penenun_nama", "status"])
    with t2:  # F-REQ-2.1 / 2.3
        b = pilih_batch(user, "log_b")
        if b:
            order = C.rows("SELECT * FROM preorder WHERE id=?", (b["order_id"],))[0] if b["order_id"] else None
            with st.form("f_log"):
                c = st.columns(3)
                tah = c[0].selectbox("Tahapan", [t[0] for t in C.TAHAPAN])
                pel = c[1].text_input("Pelaksana", value=user["nama"])
                tgl = c[2].date_input("Tanggal", value=date.today())
                c = st.columns(3)
                aktif = c[0].number_input("Jam kerja aktif (PT)", min_value=0.0, value=0.0, step=0.5)
                tunggu = c[1].number_input("Jam menunggu (WT)", min_value=0.0, value=0.0, step=1.0)
                jenis = c[2].selectbox("Penyebab menunggu", C.JENIS_TUNGGU)
                cat = st.text_input("Catatan")
                if st.form_submit_button("Simpan log"):
                    if tah == "Ngane" and order and not C.dp_terpenuhi(order):
                        st.error("Ngane belum boleh dimulai: DP pre-order belum mencapai 25%.")
                    else:
                        info = next(t for t in C.TAHAPAN if t[0] == tah)
                        if aktif > info[3] and tah != "Menenun":
                            st.warning(f"Jam aktif melebihi kisaran wajar {info[1]}; tetap dicatat.")
                        C.run("INSERT INTO tahapan_log(batch_id,tahapan,tanggal,pelaksana,jam_aktif,jam_tunggu,jenis_tunggu,catatan) VALUES(?,?,?,?,?,?,?,?)",
                              (b["id"], tah, str(tgl), pel, aktif, tunggu, jenis if tunggu else "Tidak ada", cat))
                        st.success("Log tersimpan."); st.rerun()
            st.caption("Standar: " + " · ".join(f"{t[0]} {t[1]}" for t in C.TAHAPAN))
            tampil(C.rows("SELECT tahapan, tanggal, pelaksana, jam_aktif, jam_tunggu, jenis_tunggu, catatan FROM tahapan_log WHERE batch_id=? ORDER BY id", (b["id"],)))
    with t3:
        b = pilih_batch(user, "lt_b")
        if b:
            logs = C.rows("SELECT * FROM tahapan_log WHERE batch_id=?", (b["id"],))
            if logs:
                lt = C.lead_time(logs)
                c = st.columns(4)
                c[0].metric("Jam aktif (PT)", f"{lt['PT']:.1f}")
                c[1].metric("Jam tunggu (WT)", f"{lt['WT']:.1f}")
                c[2].metric("Lead time (LT=PT+WT)", f"{lt['LT']:.1f} jam")
                c[3].metric("Efisiensi kerja aktif", f"{lt['efisiensi']:.1f}%")
                st.caption(f"Waktu tunggu sosial/adat {lt['WT_sosial']:.1f} jam dipisahkan dan tidak menurunkan efisiensi kerja aktif.")
                per = df(logs).groupby("tahapan")[["jam_aktif", "jam_tunggu"]].sum().reindex([t[0] for t in C.TAHAPAN]).dropna(how="all")
                st.bar_chart(per)
                tunggu_terbesar = per["jam_tunggu"].idxmax()
                if per.loc[tunggu_terbesar, "jam_tunggu"] > 0:
                    st.info(f"Bottleneck waktu tunggu terbesar: **{tunggu_terbesar}** ({per.loc[tunggu_terbesar, 'jam_tunggu']:.0f} jam).")
            else:
                st.info("Belum ada log untuk batch ini.")
    with t4:  # F-REQ-2.2
        b = pilih_batch(user, "q_b")
        c = st.columns(2)
        if b and c[0].button("Masukkan ke antrean pemotifan"):
            C.run("INSERT INTO antrean_pemotif(batch_id,status,masuk) VALUES(?,?,?)", (b["id"], "Menunggu", datetime.now().isoformat(timespec="minutes")))
            st.rerun()
        if c[1].button("Jalankan dispatcher (alokasi otomatis)"):
            hasil = C.dispatcher()
            st.success(f"{len(hasil)} pekerjaan dialokasikan." if hasil else "Tidak ada pemotif bebas atau antrean kosong.")
            st.rerun()
        q = C.rows("""SELECT a.id, b.kode, b.motif, a.status, COALESCE(u.nama,'-') pemotif, a.masuk, a.mulai, a.selesai,
                      pe.nama penenun_nama, pe.kontak FROM antrean_pemotif a JOIN batch b ON b.id=a.batch_id
                      LEFT JOIN users u ON u.username=a.pemotif LEFT JOIN users pe ON pe.username=b.penenun ORDER BY a.id DESC""")
        if user["peran"] == "Pemotif":
            q = [x for x in q if x["pemotif"] == user["nama"]]
        tampil(q, ["id", "kode", "motif", "status", "pemotif", "masuk", "mulai", "selesai"], "Antrean kosong.")
        aktif = [x for x in q if x["status"] == "Dikerjakan"]
        if aktif:
            pil = {f"{x['kode']} — {x['pemotif']}": x for x in aktif}
            x = pil[st.selectbox("Tandai pemotifan selesai", list(pil))]
            if st.button("Selesai & siapkan notifikasi WhatsApp"):
                C.run("UPDATE antrean_pemotif SET status='Selesai', selesai=? WHERE id=?", (datetime.now().isoformat(timespec="minutes"), x["id"]))
                msg = f"Halo {x['penenun_nama']}, pemotifan batch {x['kode']} (motif {x['motif']}) sudah selesai. Silakan lanjut ke bergun/menenun."
                st.session_state["wa"] = C.wa_link(x["kontak"], msg)
                st.rerun()
        if st.session_state.get("wa"):
            st.link_button("📲 Kirim notifikasi WhatsApp ke penenun", st.session_state["wa"])

# =================== Modul 3: HPP & Hayami ===================
def halaman_hpp(user):
    st.title("💰 HPP & Nilai Tambah (Metode Hayami)")
    if user["peran"] not in C.AKSES_BIAYA:
        st.error("Data biaya dan margin hanya untuk pengrajin bersangkutan dan pengurus koperasi."); return
    b = pilih_batch(user, "h_b")
    if not b: return
    f = (C.rows("SELECT * FROM finansial WHERE batch_id=?", (b["id"],)) or [None])[0]
    acuan = C.KUALITAS.get(b["kualitas"], 0)
    g = lambda k, d: int(f[k]) if f else d
    with st.expander("Bantuan: hitung penyusutan ATBM (asumsi, bukan dari SRS)"):
        c = st.columns(3)
        umur = c[0].number_input("Umur ekonomis (tahun)", 1, 50, 5)
        spt = c[1].number_input("Set kain per tahun", 1, 100, 6)
        sus = C.penyusutan_per_set(C.INVESTASI_ATBM, umur, spt)
        c[2].metric("Penyusutan per set", C.rp(sus))
    st.subheader("Input biaya per batch")
    c = st.columns(4)
    harga = c[0].number_input("Harga jual per set (Rp)", 0, value=g("harga_jual", acuan), step=50000)
    qty = c[1].number_input("Jumlah set", 1, value=g("qty", 1))
    benang = c[2].number_input("Biaya benang", 0, value=g("benang", 0), step=1000)
    pewarna = c[3].number_input("Biaya pewarna", 0, value=g("pewarna", 0), step=1000)
    c = st.columns(4)
    pemotif = c[0].number_input("Jasa pemotif (35rb–100rb)", 0, value=g("jasa_pemotif", 0), step=5000)
    jahit = c[1].number_input("Jasa jahit (10rb–15rb)", 0, value=g("jasa_jahit", 0), step=1000)
    lain = c[2].number_input("Input antara lain (bergun, logistik)", 0, value=g("input_lain", 0), step=1000)
    upah = c[3].number_input("Imbalan tenaga kerja (U)", 0, value=g("upah", 0), step=10000)
    peny = st.number_input("Penyusutan ATBM per batch (D)", 0, value=g("penyusutan", int(sus)), step=1000)
    total_hpp = C.hpp(benang, pewarna, pemotif, jahit, peny)
    h = C.hayami(harga, qty, benang + pewarna, pemotif + jahit + lain, upah, peny)
    st.subheader("Hasil")
    c = st.columns(4)
    c[0].metric("Total HPP (F-REQ-3.1)", C.rp(total_hpp))
    c[1].metric("Nilai output R", C.rp(h["R"]))
    c[2].metric("Nilai tambah VA", C.rp(h["VA"]), f"RVA {h['RVA']:.2f}%")
    c[3].metric("Surplus S", C.rp(h["S"]), f"RS {h['RS']:.2f}%")
    if h["S"] <= 0: st.error("Surplus pengrajin nol/negatif pada harga ini.")
    elif h["RS"] < 15: st.warning("Rasio surplus di bawah target 15%.")
    else: st.success("Rasio surplus mencapai target ≥ 15%.")
    st.subheader("Rekomendasi harga jual (Fair Trade)")
    target = st.slider("Target rasio surplus (%)", 0, 40, 15) / 100
    rek = C.harga_rekomendasi(benang + pewarna, pemotif + jahit + lain, upah, peny, target)
    rek_per_set = {k: v / qty for k, v in rek.items()}
    c = st.columns(3)
    c[0].metric("Harga impas / set", C.rp(rek_per_set["impas"]))
    c[1].metric("Minimum surplus positif / set", C.rp(rek_per_set["positif_minimum"]))
    c[2].metric(f"Harga target RS {target:.0%} / set", C.rp(rek_per_set["target"]))
    st.caption(f"Harga acuan segmen '{b['kualitas']}': {C.rp(acuan)}.")
    if st.button("Simpan perhitungan batch ini"):
        C.run("INSERT OR REPLACE INTO finansial VALUES(?,?,?,?,?,?,?,?,?,?,?)",
              (b["id"], harga, qty, benang, pewarna, pemotif, jahit, lain, upah, peny, str(date.today())))
        st.success("Tersimpan.")

# =================== Modul 4: Katalog & Sertifikat ===================
def qr_png(url):
    try:
        import qrcode
        buf = io.BytesIO(); qrcode.make(url).save(buf, format="PNG"); return buf.getvalue()
    except Exception:
        return None

def halaman_katalog(user):
    st.title("🎨 Katalog Motif & Sertifikat Autentisitas")
    t1, t2, t3 = st.tabs(["Katalog Motif", "Sertifikat QR", "Cek Kode"])
    with t1:
        ms = C.rows("SELECT * FROM motif ORDER BY nama")
        cols = st.columns(2)
        for i, m in enumerate(ms):
            with cols[i % 2].container(border=True):
                if m["foto"]: st.image(m["foto"], width=260)
                st.markdown(f"### {m['nama']}")
                st.write(m["filosofi"])
                st.caption(f"Pemotif: {m['pemotif'] or '-'} · Penenun: {m['penenun'] or '-'}")
        if user["peran"] in ("Pengrajin", "Administrator Koperasi"):
            with st.form("f_motif"):
                c = st.columns(3)
                nama = c[0].text_input("Nama motif"); pm = c[1].text_input("Pemotif"); pn = c[2].text_input("Penenun")
                fil = st.text_area("Filosofi / makna motif")
                foto = st.file_uploader("Foto motif", type=["png", "jpg", "jpeg"])
                if st.form_submit_button("Simpan motif") and nama.strip():
                    C.run("""INSERT INTO motif(nama,filosofi,pemotif,penenun,foto) VALUES(?,?,?,?,?)
                             ON CONFLICT(nama) DO UPDATE SET filosofi=excluded.filosofi, pemotif=excluded.pemotif,
                             penenun=excluded.penenun, foto=COALESCE(excluded.foto, motif.foto)""",
                          (nama.strip(), fil, pm, pn, foto.getvalue() if foto else None))
                    st.rerun()
    with t2:  # F-REQ-4.2
        if user["peran"] not in ("Pengrajin", "Administrator Koperasi", "Pengecer"):
            st.info("Hanya pengrajin, pengecer, dan admin yang dapat menerbitkan sertifikat.")
        else:
            b = pilih_batch(user, "c_b")
            if b:
                benang = [x["nama"] for x in C.rows("SELECT nama FROM bahan WHERE kategori='Benang'")]
                warna = [x["nama"] for x in C.rows("SELECT nama FROM bahan WHERE kategori LIKE 'Pewarna%'")]
                with st.form("f_cert"):
                    c = st.columns(3)
                    bn = c[0].selectbox("Jenis benang", benang)
                    pw = c[1].multiselect("Pewarna", warna)
                    sentra = c[2].text_input("Sentra", value="Sukarare, Lombok Tengah")
                    if st.form_submit_button("Terbitkan sertifikat QR"):
                        logs = C.rows("SELECT jam_aktif FROM tahapan_log WHERE batch_id=?", (b["id"],))
                        mt = (C.rows("SELECT filosofi FROM motif WHERE nama=?", (b["motif"],)) or [{"filosofi": "-"}])[0]
                        payload = {"batch": b["kode"], "motif": b["motif"], "kualitas": b["kualitas"],
                                   "penenun": b["penenun_nama"] or b["penenun"], "sentra": sentra, "benang": bn,
                                   "pewarna": ", ".join(pw) or "-", "jam_aktif": round(sum(l["jam_aktif"] for l in logs), 2),
                                   "filosofi": mt["filosofi"], "hak_cipta": "Hak cipta kolektif pengrajin tenun Sasak Lombok",
                                   "terbit": str(date.today())}
                        kode = "CERT-" + hashlib.sha256(f"{b['kode']}{datetime.now().isoformat()}".encode()).hexdigest()[:8].upper()
                        C.run("INSERT INTO sertifikat(kode,batch_id,payload,signature,dibuat) VALUES(?,?,?,?,?)",
                              (kode, b["id"], json.dumps(payload, ensure_ascii=False), C.tandatangani(payload), str(datetime.now())))
                        st.success(f"Sertifikat {kode} diterbitkan."); st.rerun()
            st.subheader("Sertifikat diterbitkan")
            url_base = st.text_input("URL aplikasi (untuk isi QR)", value=base_url())
            for s in C.rows("SELECT * FROM sertifikat ORDER BY id DESC LIMIT 20"):
                p = json.loads(s["payload"]); url = f"{url_base}?cert={s['kode']}&sig={s['signature'][:16]}"
                with st.container(border=True):
                    c = st.columns([1, 3])
                    img = qr_png(url)
                    if img: c[0].image(img, width=180); c[0].download_button("Unduh QR", img, f"{s['kode']}.png", "image/png", key="dl" + s["kode"])
                    else: c[0].caption("Pasang paket 'qrcode[pil]' untuk gambar QR.")
                    c[1].markdown(f"**{s['kode']}** — {p['motif']} · {p['penenun']}  \n{url}")
    with t3:
        kode = st.text_input("Masukkan kode sertifikat (CERT-XXXXXXXX)")
        if kode.strip(): halaman_verifikasi_publik(kode.strip())

# =================== Modul 5: Pre-order & distribusi ===================
def halaman_preorder(user):
    st.title("🛒 Pre-Order, Distribusi & Pemasaran")
    t1, t2, t3 = st.tabs(["Pre-Order & DP", "Durasi Distribusi", "Pemasaran Omnichannel"])
    with t1:  # F-REQ-5.1
        with st.form("f_po"):
            c = st.columns(3)
            pembeli = c[0].text_input("Pembeli"); kontak = c[1].text_input("No. WhatsApp"); prod = c[2].selectbox("Produk", list(C.KUALITAS))
            c = st.columns(3)
            qty = c[0].number_input("Jumlah", 1, value=1)
            harga = c[1].number_input("Harga sepakat total (Rp)", 0, value=0, step=50000)
            dp = c[2].number_input("DP diterima (Rp)", 0, value=0, step=50000)
            if st.form_submit_button("Buat pre-order") and pembeli.strip():
                ok = harga > 0 and dp >= C.DP_MIN * harga
                kode = f"PO-{date.today():%Y%m%d}-{C.rows('SELECT COUNT(*)+1 n FROM preorder')[0]['n']:03d}"
                C.run("INSERT INTO preorder(kode,tanggal,pembeli,kontak,produk,qty,harga_sepakat,dp,status) VALUES(?,?,?,?,?,?,?,?,?)",
                      (kode, str(date.today()), pembeli, kontak, prod, qty, harga, dp, "DP Diterima" if ok else "Menunggu DP"))
                (st.success if ok else st.warning)(f"{kode} dibuat." + ("" if ok else f" DP minimum 25% = {C.rp(C.DP_MIN * harga)}; produksi (ngane) terkunci sampai DP terpenuhi."))
        po = C.rows("SELECT * FROM preorder ORDER BY id DESC")
        for o in po: o["dp_min_25%"] = C.rp(C.DP_MIN * o["harga_sepakat"])
        tampil(po, ["kode", "tanggal", "pembeli", "produk", "qty", "harga_sepakat", "dp", "dp_min_25%", "status"])
        if po:
            c = st.columns(3)
            pil = {o["kode"]: o for o in po}
            kd = c[0].selectbox("Pre-order", list(pil)); tambah = c[1].number_input("Tambah pembayaran (Rp)", 0, value=0, step=50000)
            stt = c[2].selectbox("Ubah status", ["(tetap)", "Produksi", "Siap Kirim", "Terkirim", "Dibatalkan"])
            if st.button("Perbarui pre-order"):
                o = pil[kd]; dp_baru = o["dp"] + tambah
                s = o["status"]
                if stt != "(tetap)": s = stt
                elif s == "Menunggu DP" and o["harga_sepakat"] > 0 and dp_baru >= C.DP_MIN * o["harga_sepakat"]: s = "DP Diterima"
                C.run("UPDATE preorder SET dp=?, status=? WHERE id=?", (dp_baru, s, o["id"])); st.rerun()
    with t2:  # F-REQ-5.2
        po = C.rows("SELECT id, kode, pembeli FROM preorder ORDER BY id DESC")
        if po:
            with st.form("f_dist"):
                pil = {f"{o['kode']} — {o['pembeli']}": o["id"] for o in po}
                sel = st.selectbox("Pre-order", list(pil)); c = st.columns(3)
                a = c[0].number_input("Penerimaan barang (hari)", 0.0, value=0.0, step=0.25)
                s = c[1].number_input("Penyimpanan stok (hari)", 0.0, value=0.0, step=0.25)
                k = c[2].number_input("Pengiriman ke konsumen (hari)", 0.0, value=0.0, step=0.25)
                if st.form_submit_button("Catat durasi"):
                    C.run("INSERT INTO distribusi_log(preorder_id,penerimaan,simpan,kirim,tanggal) VALUES(?,?,?,?,?)", (pil[sel], a, s, k, str(date.today()))); st.rerun()
        d = C.rows("SELECT * FROM distribusi_log")
        tgt = C.TARGET_DISTRIBUSI
        if d:
            avg = {"Penerimaan Barang": sum(x["penerimaan"] for x in d) / len(d), "Penyimpanan Stok": sum(x["simpan"] for x in d) / len(d),
                   "Pengiriman ke Konsumen": sum(x["kirim"] for x in d) / len(d)}
            st.bar_chart(pd.DataFrame({"Rata-rata aktual": avg, "Target SRS": tgt}))
            st.metric("Total siklus rata-rata (hari)", f"{sum(avg.values()):.2f}", f"target {sum(tgt.values()):.3f}", delta_color="inverse")
        else:
            st.info(f"Belum ada data. Target SRS: {', '.join(f'{k} {v} hari' for k, v in tgt.items())} (total {sum(tgt.values()):.3f} hari).")
    with t3:  # F-REQ-5.3 (versi tautan; belum API resmi)
        stok = C.rows("SELECT kualitas, COUNT(*) n FROM batch WHERE status='Berjalan' GROUP BY kualitas")
        st.write("Teks katalog siap bagikan ke WhatsApp/Facebook:")
        baris = [f"• {k}: acuan {C.rp(v)}" for k, v in C.KUALITAS.items()]
        pesan = "Wastra Tenun Sasak Sukarare — terbuka pre-order (DP 25%).\n" + "\n".join(baris) + f"\nKatalog: {base_url()}"
        st.code(pesan, language=None)
        c = st.columns(2)
        c[0].link_button("Bagikan via WhatsApp", f"https://wa.me/?text={urllib.parse.quote(pesan)}")
        c[1].link_button("Bagikan via Facebook", "https://www.facebook.com/sharer/sharer.php?u=" + urllib.parse.quote(base_url()))
        st.caption("Integrasi otomatis WhatsApp Business API / Facebook API / marketplace memerlukan akun & kredensial resmi (belum termasuk).")

# =================== Modul 6: Kelembagaan ===================
def halaman_kelembagaan(user):
    st.title("🤝 Tata Kelola Kelembagaan & Pembiayaan Komunitas")
    t1, t2 = st.tabs(["Iuran & Modal Barang", "Pelatihan & Regenerasi"])
    with t1:  # F-REQ-6.1
        with st.form("f_iuran"):
            c = st.columns(4)
            kel = c[0].text_input("Kelompok", value="Lumbung Sengsek"); ang = c[1].text_input("Anggota")
            jns = c[2].selectbox("Jenis", ["Iuran bulanan", "Selendang (modal awal)", "Lainnya"])
            jml = c[3].number_input("Jumlah (Rp / 1 lembar = nilai)", 0, value=5000, step=1000)
            ket = st.text_input("Keterangan")
            if st.form_submit_button("Catat kontribusi") and ang.strip():
                C.run("INSERT INTO iuran(tanggal,kelompok,anggota,jenis,jumlah,keterangan) VALUES(?,?,?,?,?,?)", (str(date.today()), kel, ang, jns, jml, ket)); st.rerun()
        ir = C.rows("SELECT * FROM iuran ORDER BY id DESC")
        c = st.columns(2)
        c[0].metric("Total iuran uang", C.rp(sum(i["jumlah"] for i in ir if i["jenis"] != "Selendang (modal awal)")))
        c[1].metric("Selendang terkumpul", sum(1 for i in ir if i["jenis"] == "Selendang (modal awal)"))
        tampil(ir, ["tanggal", "kelompok", "anggota", "jenis", "jumlah", "keterangan"])
    with t2:  # F-REQ-6.2
        with st.form("f_latih"):
            c = st.columns(3)
            prog = c[0].text_input("Program pelatihan"); lem = c[1].selectbox("Lembaga", ["Gema Alam", "Oxfam Australia", "BUMDes", "Lainnya"])
            tgl = c[2].date_input("Tanggal", value=date.today()); c = st.columns(3)
            pes = c[0].number_input("Jumlah peserta", 0, value=0); muda = c[1].number_input("Di antaranya penenun muda", 0, value=0)
            ket = c[2].text_input("Keterangan")
            if st.form_submit_button("Catat program") and prog.strip():
                C.run("INSERT INTO pelatihan(tanggal,program,lembaga,peserta,penenun_muda,keterangan) VALUES(?,?,?,?,?,?)", (str(tgl), prog, lem, pes, muda, ket)); st.rerun()
        tampil(C.rows("SELECT tanggal, program, lembaga, peserta, penenun_muda, keterangan FROM pelatihan ORDER BY id DESC"))
        st.subheader("Transfer pengetahuan ke generasi muda")
        with st.form("f_reg"):
            c = st.columns(4)
            men = c[0].text_input("Mentor (penenun senior)"); mur = c[1].text_input("Murid (penenun muda)")
            ket = c[2].text_input("Keterampilan"); stt = c[3].selectbox("Status", ["Belajar", "Mahir sebagian", "Mandiri"])
            if st.form_submit_button("Catat") and men.strip() and mur.strip():
                C.run("INSERT INTO regenerasi(tanggal,mentor,murid,keterampilan,status) VALUES(?,?,?,?,?)", (str(date.today()), men, mur, ket, stt)); st.rerun()
        tampil(C.rows("SELECT tanggal, mentor, murid, keterampilan, status FROM regenerasi ORDER BY id DESC"))

# =================== Router ===================
PAGES = {"Dashboard": halaman_dashboard, "Pengadaan & Logistik": halaman_pengadaan, "Produksi & VSM": halaman_produksi,
         "HPP & Nilai Tambah": halaman_hpp, "Katalog & Sertifikat": halaman_katalog,
         "Pre-Order & Distribusi": halaman_preorder, "Kelembagaan": halaman_kelembagaan}

def login():
    st.sidebar.header("🧵 Masuk")
    if st.session_state.get("user"):
        u = st.session_state["user"]
        st.sidebar.success(f"{u['nama']}\n\n*{u['peran']}*")
        if st.sidebar.button("Keluar"):
            st.session_state["user"] = None; st.rerun()
        return u
    un = st.sidebar.text_input("Nama pengguna"); pin = st.sidebar.text_input("PIN", type="password")
    if st.sidebar.button("Masuk"):
        r = C.rows("SELECT * FROM users WHERE username=?", (un.strip(),))
        if r and r[0]["pin_hash"] == C.hash_pin(r[0]["username"], pin):
            st.session_state["user"] = r[0]; st.rerun()
        else:
            st.sidebar.error("Nama pengguna atau PIN salah.")
    if os.environ.get("TENUN_SHOW_DEMO", "1") == "1":
        with st.sidebar.expander("Akun demo (nonaktifkan di produksi)"):
            st.markdown("PIN semua akun: `1234`\n\n`admin`, `pemasok`, `penenun1`, `penenun2`, `pemotif1`, `pemotif2`, `penjahit1`, `distributor`, `pengecer`")
    return None

def main():
    C.init_db()
    st.markdown(CSS, unsafe_allow_html=True)
    qp = st.query_params
    if "cert" in qp:  # halaman publik hasil pindai QR (tanpa login)
        halaman_verifikasi_publik(qp["cert"], qp.get("sig", "")); return
    user = login()
    if not user:
        st.title("🧵 Sistem Rantai Pasok Wastra Tenun Lombok")
        st.info("Silakan masuk melalui panel kiri. Pembeli dapat memverifikasi produk dengan memindai QR pada label.")
        return
    menu = C.AKSES[user["peran"]]
    pilih = st.sidebar.radio("Menu", menu)
    PAGES[pilih](user)

if __name__ == "__main__":
    main()
