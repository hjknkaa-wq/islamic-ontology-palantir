# Islamic Ontology Palantir – Harness

## Tujuan
- Menggabungkan proyek-proyek Islam open source (Quranic Arabic Corpus, SemanticHadith-V2, hadith-json, tafsir_api, korpus fiqh) menjadi satu knowledge graph terpadu.
- Tidak membangun dataset dari nol; hanya normalisasi, konversi, dan perluasan.
- Menggunakan GraphRAG untuk tanya jawab berbasis bukti dengan chain-of-evidence.

## Aturan Khusus Agent
1. WAJIB selalu mencari apakah sudah ada library/dataset/proyek Islam open source sebelum menulis modul baru.
2. Prefer: fork + modifikasi + adaptor, bukan reimplementasi.
3. Setiap modul ingestion harus menuliskan di header file:
   - sumber open source apa yang dipakai (URL + lisensi).
4. Untuk Hadits:
   - Utamakan menggunakan ontologi & pipeline dari SemanticHadith-V2.
5. Untuk Quran:
   - Gunakan Quranic Arabic Corpus & ontologi Quran yang ada.
6. Untuk Tafsir:
   - Gunakan dan modifikasi spa5k/tafsir_api.
7. Untuk Fiqh:
   - Gunakan korpus fiqh open source, ekstraksi rule dengan LLM, tapi semua output WAJIB punya referensi teks sumber.