# Template Spreadsheet

Folder ini menyimpan satu workbook intake: Pabrik_Konten_Phase_1_Intake.xlsx. Gunakan workbook tersebut sebagai sumber untuk membuat atau memperbarui Google Sheet intake.

Workbook lokal ini bukan bagian runtime aplikasi. Integrasi live berjalan melalui Apps Script di integrations/google_sheets/ dan endpoint backend; runtime tidak membaca file Excel dari folder ini.

File tersembunyi dengan awalan ~$ adalah lock sementara yang dibuat Excel saat workbook sedang terbuka. Jangan hapus lock tersebut ketika workbook masih dibuka; Excel akan menghapusnya saat workbook ditutup.
