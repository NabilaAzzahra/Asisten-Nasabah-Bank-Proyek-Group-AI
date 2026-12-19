# Katalog Produk — Bank Nusantara Mandiri (BNS)

> **Demo — seluruh produk dan data bersifat fiktif.** Tidak ada produk, suku bunga, biaya, atau entitas di direktori ini yang merupakan penawaran nyata dari bank mana pun.

Direktori ini adalah **sumber seed** untuk korpus RAG, bukan satu-satunya jalan masuk. Di produksi, database (`product_versions`) adalah sumber kebenaran, dan analis menambah produk lewat UI admin (`/admin`) dengan mengunggah PDF. File markdown di sini dipakai untuk seeding dan sebagai contoh kontrak.

**Aturan sumber:** semua produk, angka, dan nama di direktori ini fiktif. Dokumen bank nyata tidak boleh diunggah ke aplikasi; brosur nyata hanya boleh menjadi referensi gaya oleh manusia dan **tidak pernah** masuk ke indeks.

## Struktur file

Satu produk = satu file markdown, dinamai `<slug>.md`. [`catalog.yaml`](./catalog.yaml) adalah manifest seed resmi untuk 15 produk baked. Katalog yang disajikan ke pengguna dibaca dari tabel `products`, bukan dari file ini.

## Front matter

Setiap file diawali YAML:

```yaml
---
product: "Tabungan Nusantara"
slug: "tabungan-nusantara"
code: "BNS-TAB-001"
category: "tabungan"
status: "active"          # active | discontinued
effective_date: "2026-01-01"
currency: "IDR"
audience: "individu"      # individu | korporat | keduanya
aliases: "Prima, Tabungan Prima"   # optional, comma-separated short names
disclaimer: "fiktif"
---
```

Field ini menjadi metadata chunk dan dipakai untuk pre-filter retrieval serta evaluasi.

## Kontrak section

Setiap file memakai heading H2 yang sama, dalam urutan ini. **Satu heading = satu chunk.**

| Section | Isi wajib |
|---|---|
| `## Fitur` | Manfaat, karakteristik, limit, tenor |
| `## Syarat & Ketentuan` | Eligibilitas, dokumen, ketentuan khusus |
| `## Biaya` | Tabel biaya lengkap |
| `## Simulasi` | Minimal satu contoh perhitungan dengan angka |
| `## Cara Pengajuan` | Langkah dan kanal pengajuan |

Aturan:

- **Tabel tidak boleh dipecah.** Tabel biaya dan simulasi harus utuh dalam satu chunk.
- **Jangan menaruh fakta yang sama di dua section dengan angka berbeda.** Satu fakta, satu tempat; section lain merujuk ("lihat bagian Biaya").
- Angka memakai format Indonesia: `Rp 1.000.000`, desimal dengan koma (`0,25%`).
- Bahasa formal, sapaan "Anda".

## Jebakan yang disengaja

Dua produk ada untuk menguji retrieval, bukan untuk dipasarkan:

1. **Duplikat dekat** — `tabungan-nusantara` dan `tabungan-nusantara-prima` hanya berbeda pada saldo minimum, biaya administrasi, dan suku bunga. Pertanyaan "apa bedanya?" harus memaksa retrieval mengambil *keduanya*.
2. **Produk dihentikan** — `tabungan-nusantara-klasik` berstatus `discontinued`. Pertanyaan "bisa buka rekening ini?" harus dijawab dengan status, bukan dengan fitur.

## Menambah produk

Di produksi: masuk sebagai analis, buka `/admin`, unggah PDF. Sistem menyusun draf lima section, analis menyunting sampai `contract_errors` kosong, lalu menerbitkan. Publikasi menjalankan gate evaluasi; pertanyaan yang tidak lolos ditampilkan dan tidak ada yang berubah.

Untuk menambah produk seed di repo ini:

1. Tambah entri di `catalog.yaml`.
2. Buat file dengan front matter dan lima section di atas.
3. Tambahkan minimal satu pertanyaan evaluasi di `eval/` yang menyebut produk tersebut.
