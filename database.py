
import os
from dotenv import load_dotenv
from supabase import create_client

# Membaca konfigurasi .env
load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

# Memeriksa konfigurasi
if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError(
        "SUPABASE_URL atau SUPABASE_KEY belum diatur!"
    )

# Menghubungkan Python dengan Supabase
supabase = create_client(
    SUPABASE_URL,
    SUPABASE_KEY
)

print("Supabase client berhasil diinisialisasi!")
