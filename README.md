# NaaEats
Sistem pemesanan restoran (Flask, SQLite, Docker).

## Menjalankan
1. `copy .env.example .env`, lalu isi semua nilai (password minimal 8 karakter, tanpa tanda kutip).
2. `docker build -t naaeats .`
3. `docker run -d --name naaeats -p 5000:5000 --env-file .env -v naadata:/app/data naaeats`
4. Buka http://localhost:5000

Username: admin, kasir, customer. Password sesuai isi `.env`.
