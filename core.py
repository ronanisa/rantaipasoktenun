"""Logika bisnis + database (SQLite) untuk Aplikasi Rantai Pasok Wastra Tenun Lombok.
Modul ini tidak bergantung pada Streamlit sehingga mudah diuji."""
import sqlite3, hashlib, hmac, os, json, math, urllib.parse
from contextlib import closing
from datetime import date, datetime

DB_PATH = os.environ.get("TENUN_DB", "tenun.db")
SECRET = os.environ.get("TENUN_SECRET", "GANTI-RAHASIA-INI-DI-PRODUKSI")

# ---------- Konstanta dari SRS ----------
TAHAPAN = [  # (nama, keterangan SRS, batas wajar jam aktif min, max)
    ("Ngane", "3–4 jam", 3, 4),
    ("Isi Suri", "1 jam", 1, 1),
    ("Begulung", "30 menit", 0.5, 0.5),
    ("Pemotifan", "30 menit – 1 hari kerja", 0.5, 8),
    ("Bergun", "30–60 menit", 0.5, 1),
    ("Menenun", "720 jam (2 minggu – 3 bulan)", 0, 870),
    ("Penjahitan/Finishing", "10–30 menit", 1 / 6, 0.5),
]
KUALITAS = {  # F-REQ-3.3 (harga acuan)
    "Kain Sutra Premium (per set)": 3_500_000,
    "Full Marsis (per set)": 3_000_000,
    "Kain Marsis Standard (per set)": 2_500_000,
    "Kain Katun (per set)": 1_000_000,
    "Selewok (per lembar)": 500_000,
}
JENIS_TUNGGU = ["Tidak ada", "Antrean pemotif", "Kegiatan sosial/adat", "Lainnya"]
DP_MIN = 0.25
INVESTASI_ATBM = 1_500_000
TARGET_DISTRIBUSI = {"Penerimaan Barang": 30.25, "Penyimpanan Stok": 2.0, "Pengiriman ke Konsumen": 4.625}
BENCH_SURPLUS = {"Pengrajin": 8.17, "Pengecer": 11.51, "Pemasok": 24.23, "Distributor": 26.82}

ROLES = ["Pemasok", "Pengrajin", "Pemotif", "Penjahit", "Distributor", "Pengecer", "Administrator Koperasi"]
HALAMAN = ["Dashboard", "Pengadaan & Logistik", "Produksi & VSM", "HPP & Nilai Tambah",
           "Katalog & Sertifikat", "Pre-Order & Distribusi", "Kelembagaan"]
AKSES = {  # sesuai Tabel 1 SRS
    "Pemasok": ["Dashboard", "Pengadaan & Logistik"],
    "Pengrajin": ["Dashboard", "Pengadaan & Logistik", "Produksi & VSM", "HPP & Nilai Tambah", "Katalog & Sertifikat"],
    "Pemotif": ["Dashboard", "Produksi & VSM"],
    "Penjahit": ["Dashboard", "Produksi & VSM"],
    "Distributor": ["Dashboard", "Pre-Order & Distribusi"],
    "Pengecer": ["Dashboard", "Katalog & Sertifikat", "Pre-Order & Distribusi"],
    "Administrator Koperasi": HALAMAN,
}
AKSES_BIAYA = {"Pengrajin", "Administrator Koperasi"}  # N-REQ-2.1

# ---------- Rumus ----------
def hpp(benang, pewarna, jasa_pemotif, jasa_jahit, penyusutan):
    """F-REQ-3.1: Total HPP = benang + pewarna + jasa pemotif + jasa jahit + penyusutan ATBM."""
    return benang + pewarna + jasa_pemotif + jasa_jahit + penyusutan

def penyusutan_per_set(investasi=INVESTASI_ATBM, umur_tahun=5, set_per_tahun=6):
    """Garis lurus tanpa nilai sisa. Umur & produksi per tahun = ASUMSI (tidak ada di SRS)."""
    total = max(1, umur_tahun * set_per_tahun)
    return investasi / total

def hayami(harga, qty, bahan_langsung, input_lain, upah, penyusutan):
    """F-REQ-3.2. B=bahan langsung, I=input antara lain, U=upah, D=penyusutan."""
    R = harga * qty
    VA = R - bahan_langsung - input_lain
    S = VA - upah - penyusutan
    return {"R": R, "VA": VA, "RVA": (VA / R * 100) if R else 0.0,
            "S": S, "RS": (S / R * 100) if R else 0.0}

def harga_rekomendasi(bahan_langsung, input_lain, upah, penyusutan, target_rs=0.15):
    """F-REQ-3.3: harga impas (S=0) dan harga dengan target rasio surplus."""
    biaya = bahan_langsung + input_lain + upah + penyusutan
    target_rs = min(max(target_rs, 0.0), 0.95)
    return {"impas": biaya, "positif_minimum": biaya + 1000,
            "target": math.ceil(biaya / (1 - target_rs) / 1000) * 1000}

def lead_time(logs):
    """F-REQ-2.3: LT = PT + WT; waktu tunggu sosial dipisah dari metrik efisiensi aktif."""
    pt = sum(l["jam_aktif"] for l in logs)
    wt = sum(l["jam_tunggu"] for l in logs)
    wt_sosial = sum(l["jam_tunggu"] for l in logs if l["jenis_tunggu"] == "Kegiatan sosial/adat")
    wt_operasional = wt - wt_sosial
    denom = pt + wt_operasional
    return {"PT": pt, "WT": wt, "LT": pt + wt, "WT_sosial": wt_sosial,
            "WT_operasional": wt_operasional, "efisiensi": (pt / denom * 100) if denom else 0.0}

def rp(x):
    return "Rp" + f"{int(round(x or 0)):,}".replace(",", ".")

def wa_link(nomor, pesan):
    n = "".join(ch for ch in (nomor or "") if ch.isdigit())
    if n.startswith("0"):
        n = "62" + n[1:]
    return f"https://wa.me/{n}?text={urllib.parse.quote(pesan)}"

# ---------- Sertifikat (N-REQ-2.2) ----------
def tandatangani(payload: dict) -> str:
    msg = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    return hmac.new(SECRET.encode(), msg, hashlib.sha256).hexdigest()

def verifikasi(payload: dict, sig: str) -> bool:
    return hmac.compare_digest(tandatangani(payload), sig or "")

def hash_pin(username, pin):
    return hashlib.sha256(f"{username}:{pin}".encode()).hexdigest()

# ---------- Database ----------
def conn():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c

def run(sql, params=()):
    with closing(conn()) as c:
        cur = c.execute(sql, params)
        c.commit()
        return cur.lastrowid

def rows(sql, params=()):
    with closing(conn()) as c:
        return [dict(r) for r in c.execute(sql, params).fetchall()]

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY, nama TEXT, peran TEXT, pin_hash TEXT, kontak TEXT);
CREATE TABLE IF NOT EXISTS bahan(id INTEGER PRIMARY KEY, kategori TEXT, nama TEXT UNIQUE, satuan TEXT, harga_min INTEGER, harga_max INTEGER, stok REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS pengiriman(id INTEGER PRIMARY KEY, tanggal TEXT, bahan TEXT, berat_kg REAL, biaya_per_kg INTEGER, pemasok TEXT, status_bayar TEXT, status_kirim TEXT, eta TEXT, catatan TEXT);
CREATE TABLE IF NOT EXISTS pembelian_kolektif(id INTEGER PRIMARY KEY, tanggal TEXT, kelompok TEXT, bahan TEXT, qty REAL, harga_normal INTEGER, harga_kolektif INTEGER, anggota TEXT);
CREATE TABLE IF NOT EXISTS preorder(id INTEGER PRIMARY KEY, kode TEXT UNIQUE, tanggal TEXT, pembeli TEXT, kontak TEXT, produk TEXT, qty INTEGER, harga_sepakat INTEGER, dp INTEGER DEFAULT 0, status TEXT);
CREATE TABLE IF NOT EXISTS batch(id INTEGER PRIMARY KEY, kode TEXT UNIQUE, dibuat TEXT, motif TEXT, kualitas TEXT, penenun TEXT, order_id INTEGER, status TEXT DEFAULT 'Berjalan');
CREATE TABLE IF NOT EXISTS tahapan_log(id INTEGER PRIMARY KEY, batch_id INTEGER, tahapan TEXT, tanggal TEXT, pelaksana TEXT, jam_aktif REAL, jam_tunggu REAL, jenis_tunggu TEXT, catatan TEXT);
CREATE TABLE IF NOT EXISTS antrean_pemotif(id INTEGER PRIMARY KEY, batch_id INTEGER, pemotif TEXT, status TEXT, masuk TEXT, mulai TEXT, selesai TEXT);
CREATE TABLE IF NOT EXISTS finansial(batch_id INTEGER PRIMARY KEY, harga_jual INTEGER, qty INTEGER, benang INTEGER, pewarna INTEGER, jasa_pemotif INTEGER, jasa_jahit INTEGER, input_lain INTEGER, upah INTEGER, penyusutan INTEGER, diperbarui TEXT);
CREATE TABLE IF NOT EXISTS distribusi_log(id INTEGER PRIMARY KEY, preorder_id INTEGER, penerimaan REAL, simpan REAL, kirim REAL, tanggal TEXT);
CREATE TABLE IF NOT EXISTS motif(id INTEGER PRIMARY KEY, nama TEXT UNIQUE, filosofi TEXT, pemotif TEXT, penenun TEXT, foto BLOB);
CREATE TABLE IF NOT EXISTS sertifikat(id INTEGER PRIMARY KEY, kode TEXT UNIQUE, batch_id INTEGER, payload TEXT, signature TEXT, dibuat TEXT);
CREATE TABLE IF NOT EXISTS iuran(id INTEGER PRIMARY KEY, tanggal TEXT, kelompok TEXT, anggota TEXT, jenis TEXT, jumlah INTEGER, keterangan TEXT);
CREATE TABLE IF NOT EXISTS pelatihan(id INTEGER PRIMARY KEY, tanggal TEXT, program TEXT, lembaga TEXT, peserta INTEGER, penenun_muda INTEGER, keterangan TEXT);
CREATE TABLE IF NOT EXISTS regenerasi(id INTEGER PRIMARY KEY, tanggal TEXT, mentor TEXT, murid TEXT, keterampilan TEXT, status TEXT);
"""

def init_db():
    with closing(conn()) as c:
        c.executescript(SCHEMA)
        c.commit()
    if not rows("SELECT 1 FROM users LIMIT 1"):
        demo = [("admin", "Pengurus Lumbung Sengsek", "Administrator Koperasi", "081200000001"),
                ("pemasok", "Pemasok Benang Bali", "Pemasok", "081200000002"),
                ("penenun1", "Inaq Sari", "Pengrajin", "081200000003"),
                ("penenun2", "Inaq Rahmah", "Pengrajin", "081200000004"),
                ("pemotif1", "Amaq Jaya (Pemotif)", "Pemotif", "081200000005"),
                ("pemotif2", "Amaq Lalu (Pemotif)", "Pemotif", "081200000006"),
                ("penjahit1", "Inaq Penjahit", "Penjahit", "081200000007"),
                ("distributor", "Distributor Mataram", "Distributor", "081200000008"),
                ("pengecer", "Galeri Pengecer", "Pengecer", "081200000009")]
        for u, n, r, k in demo:
            run("INSERT INTO users VALUES(?,?,?,?,?)", (u, n, r, hash_pin(u, "1234"), k))
    if not rows("SELECT 1 FROM bahan LIMIT 1"):
        seed = [("Benang", "Benang Merch Size", "unit", 9000, 9000),
                ("Benang", "Benang Katun Bali", "unit", 3000, 3500),
                ("Benang", "Benang Kotak", "unit", 20500, 23000),
                ("Benang", "Benang Sutra", "unit", 0, 0)]
        seed += [("Pewarna Alami", n, "kg", 0, 0) for n in
                 ["Daun Ketapang", "Daun Mangga", "Daun Jambu", "Tarum (Indigo)", "Kulit Biji Asam"]]
        seed += [("Pewarna Sintetis", "Pewarna Sintetis", "kg", 0, 0)]
        for k, n, s, a, b in seed:
            run("INSERT INTO bahan(kategori,nama,satuan,harga_min,harga_max) VALUES(?,?,?,?,?)", (k, n, s, a, b))
    if not rows("SELECT 1 FROM motif LIMIT 1"):
        for n in ["Subah Nale", "Kembang Koma", "Selulut", "Ragi Genep"]:
            run("INSERT INTO motif(nama,filosofi,pemotif,penenun) VALUES(?,?,?,?)",
                (n, "Belum diisi — lengkapi bersama pemotif/penenun.", "", ""))

def dispatcher():
    """F-REQ-2.2: alokasikan antrean (urut pre-order/masuk) ke pemotif yang bebas."""
    menunggu = rows("""SELECT a.id, a.batch_id FROM antrean_pemotif a
        LEFT JOIN batch b ON b.id=a.batch_id LEFT JOIN preorder p ON p.id=b.order_id
        WHERE a.status='Menunggu' ORDER BY COALESCE(p.tanggal, a.masuk), a.id""")
    sibuk = {r["pemotif"] for r in rows("SELECT pemotif FROM antrean_pemotif WHERE status='Dikerjakan'")}
    bebas = [u["username"] for u in rows("SELECT username FROM users WHERE peran='Pemotif' ORDER BY nama")
             if u["username"] not in sibuk]
    hasil = []
    for job in menunggu:
        if not bebas:
            break
        p = bebas.pop(0)
        run("UPDATE antrean_pemotif SET pemotif=?, status='Dikerjakan', mulai=? WHERE id=?",
            (p, datetime.now().isoformat(timespec="minutes"), job["id"]))
        hasil.append((job["batch_id"], p))
    return hasil

def dp_terpenuhi(order):
    return bool(order) and order["harga_sepakat"] > 0 and order["dp"] >= DP_MIN * order["harga_sepakat"]

def seed_demo():
    """Data contoh agar dashboard tidak kosong."""
    if rows("SELECT 1 FROM batch LIMIT 1"):
        return False
    today = date.today().isoformat()
    oid = run("INSERT INTO preorder(kode,tanggal,pembeli,kontak,produk,qty,harga_sepakat,dp,status) VALUES(?,?,?,?,?,?,?,?,?)",
              ("PO-DEMO-001", today, "Galeri Contoh", "081234567890", "Kain Marsis Standard (per set)", 1, 2_500_000, 700_000, "DP Diterima"))
    b1 = run("INSERT INTO batch(kode,dibuat,motif,kualitas,penenun,order_id) VALUES(?,?,?,?,?,?)",
             ("TNN-DEMO-01", today, "Subah Nale", "Kain Marsis Standard (per set)", "penenun1", oid))
    b2 = run("INSERT INTO batch(kode,dibuat,motif,kualitas,penenun) VALUES(?,?,?,?,?)",
             ("TNN-DEMO-02", today, "Kembang Koma", "Kain Katun (per set)", "penenun2"))
    for bid, pel in ((b1, "Inaq Sari"), (b2, "Inaq Rahmah")):
        for t, a, w, j in [("Ngane", 3.5, 0, "Tidak ada"), ("Isi Suri", 1, 0, "Tidak ada"), ("Begulung", 0.5, 0, "Tidak ada"),
                           ("Pemotifan", 4, 168, "Antrean pemotif"), ("Bergun", 1, 0, "Tidak ada"),
                           ("Menenun", 720, 72 if bid == b1 else 0, "Kegiatan sosial/adat"),
                           ("Penjahitan/Finishing", 0.4, 0, "Tidak ada")]:
            run("INSERT INTO tahapan_log(batch_id,tahapan,tanggal,pelaksana,jam_aktif,jam_tunggu,jenis_tunggu,catatan) VALUES(?,?,?,?,?,?,?,?)",
                (bid, t, today, pel, a, w, j, "data contoh"))
    run("INSERT INTO finansial VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (b1, 2_500_000, 1, 600_000, 60_000, 75_000, 12_500, 0, 1_500_000, int(penyusutan_per_set()), today))
    for ang, jml in [("Inaq Sari", 5000), ("Inaq Rahmah", 5000)]:
        run("INSERT INTO iuran(tanggal,kelompok,anggota,jenis,jumlah,keterangan) VALUES(?,?,?,?,?,?)",
            (today, "Lumbung Sengsek", ang, "Iuran bulanan", jml, "data contoh"))
    return True
