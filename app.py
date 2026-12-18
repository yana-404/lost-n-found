import os
import bcrypt
import uuid
from urllib.parse import unquote
from functools import wraps
from flask import (
    Flask, render_template, request,
    redirect, url_for, flash, session, jsonify
)

from dotenv import load_dotenv
from database import supabase


# =====================================
# KONFIGURASI FLASK
# =====================================

load_dotenv()

app = Flask(__name__)

app.secret_key = os.getenv("FLASK_SECRET_KEY")

if not app.secret_key:
    raise ValueError("FLASK_SECRET_KEY belum diatur!")


# =====================================
# LOGIN REQUIRED
# =====================================

def login_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if "user_id" not in session:
            flash("Silakan login terlebih dahulu!")
            return redirect(url_for("login"))

        return function(*args, **kwargs)

    return wrapper


# =====================================
# HALAMAN LOGIN
# =====================================

@app.route("/", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        npm = request.form.get(
            "npm", ""
        ).strip()

        password = request.form.get(
            "password", ""
        )

        if not npm or not password:
            flash("NPM dan password wajib diisi!")
            return redirect(url_for("login"))

        try:

            result = (
                supabase.table("profiles")
                .select("id, npm, username, password_hash")
                .eq("npm", npm)
                .limit(1)
                .execute()
            )

            users = result.data

            if not users:
                flash("NPM atau password salah!")
                return redirect(url_for("login"))

            user = users[0]

            password_valid = bcrypt.checkpw(
                password.encode("utf-8"),
                user["password_hash"].encode("utf-8")
            )

            if not password_valid:
                flash("NPM atau password salah!")
                return redirect(url_for("login"))

            # Membuat session pengguna
            session.clear()

            session["user_id"] = user["id"]
            session["username"] = user["username"]

            flash("Login berhasil!")

            return redirect(url_for("home"))

        except Exception as e:

            print("ERROR LOGIN:", repr(e))

            flash("Terjadi kesalahan saat login.")

    return render_template("login.html")


# =====================================
# HALAMAN REGISTER
# =====================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        npm = request.form.get(
            "npm", ""
        ).strip()

        username = request.form.get(
            "username", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        )

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if not all([npm, username, password, confirm_password]):
            flash("Semua kolom wajib diisi!")
            return redirect(url_for("register"))

        if password != confirm_password:
            flash("Konfirmasi password tidak cocok!")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash("Password minimal 8 karakter!")
            return redirect(url_for("register"))

        if len(username) > 50 or len(npm) > 30:
            flash("Username atau NPM terlalu panjang!")
            return redirect(url_for("register"))

        try:

            # Hash password
            password_hash = bcrypt.hashpw(
                password.encode("utf-8"),
                bcrypt.gensalt()
            ).decode("utf-8")

            # Simpan ke Supabase
            supabase.table("profiles").insert({
                "npm": npm,
                "username": username,
                "password_hash": password_hash
            }).execute()

            flash("Pendaftaran berhasil! Silakan login.", "success")

            return redirect(url_for("login"))

        except Exception as e:

            print("ERROR REGISTER:", repr(e))

            flash("Pendaftaran gagal. NPM atau username mungkin sudah digunakan.")

    return render_template("register.html")


# =====================================
# HALAMAN BERANDA SEMENTARA
# =====================================
@app.route("/home")
@login_required
def home():

    kategori = request.args.get("kategori")

    try:
        # Mengambil laporan beserta avatar pemilik laporan
        query = (
            supabase.table("reports")
            .select("*, profiles(username, npm, avatar_url)")
            .neq("status", "selesai")
            .order("created_at", desc=True)
        )

        if kategori in ["kehilangan", "penemuan"]:
            query = query.eq("category", kategori)
        else:
            kategori = None

        result = query.limit(9).execute()
        reports = result.data or []

        # Mengambil avatar pengguna yang sedang login
        user_result = (
            supabase.table("profiles")
            .select("avatar_url")
            .eq("id", session["user_id"])
            .limit(1)
            .execute()
        )

        current_user = user_result.data[0] if user_result.data else {}

    except Exception as e:
        print("ERROR BERANDA:", repr(e))
        reports = []
        current_user = {}

    return render_template(
        "home.html",
        username=session["username"].title(),
        reports=reports,
        kategori=kategori,
        current_avatar=current_user.get("avatar_url")
    )



# =====================================
# API NOTIFIKASI
# =====================================

@app.route("/api/notifikasi")
@login_required
def api_notifikasi():

    try:
        result = (
            supabase.table("notifications")
            .select("*")
            .eq("recipient_id", session["user_id"])
            .order("created_at", desc=True)
            .limit(30)
            .execute()
        )

        notifications = result.data or []

        unread_count = sum(
            1 for notif in notifications
            if not notif["is_read"]
        )

        return jsonify({
            "success": True,
            "notifications": notifications,
            "unread_count": unread_count
        })

    except Exception as e:
        print("ERROR AMBIL NOTIFIKASI:", repr(e))

        return jsonify({
            "success": False,
            "message": "Gagal mengambil notifikasi."
        }), 500


@app.route("/api/notifikasi/<int:notification_id>/baca", methods=["POST"])
@login_required
def baca_notifikasi(notification_id):

    try:
        result = (
            supabase.table("notifications")
            .update({"is_read": True})
            .eq("id", notification_id)
            .eq("recipient_id", session["user_id"])
            .execute()
        )

        if not result.data:
            return jsonify({
                "success": False,
                "message": "Notifikasi tidak ditemukan."
            }), 404

        return jsonify({
            "success": True,
            "message": "Notifikasi sudah dibaca."
        })

    except Exception as e:
        print("ERROR BACA NOTIFIKASI:", repr(e))

        return jsonify({
            "success": False,
            "message": "Gagal memperbarui notifikasi."
        }), 500


# =====================================
# MEMBUAT LAPORAN BARU
# =====================================

@app.route("/buat-laporan", methods=["GET", "POST"])
@login_required
def buat_laporan():

    

    if request.method == "POST":

        category = request.form.get(
            "category", ""
        ).strip()

        item_name = request.form.get(
            "item_name", ""
        ).strip()

        location = request.form.get(
            "location", ""
        ).strip()

        description = request.form.get(
            "description", ""
        ).strip()

        # Mengambil foto dari form
        image_file = request.files.get("image")

        # Memastikan foto dipilih
        if not image_file or image_file.filename == "":
            flash("Foto barang wajib diunggah!")
            return redirect(url_for("buat_laporan"))

        # Memeriksa format foto
        if image_file.mimetype not in ["image/jpeg", "image/png"]:
            flash("Format foto harus JPG, JPEG, atau PNG!")
            return redirect(url_for("buat_laporan"))

        # Memeriksa ukuran foto maksimal 2 MB
        image_data = image_file.read()

        if len(image_data) > 2 * 1024 * 1024:
            flash("Ukuran foto maksimal 2 MB!")
            return redirect(url_for("buat_laporan"))

        if not all([
            category,
            item_name,
            location,
            description
        ]):
            flash("Semua kolom wajib diisi!")
            return redirect(url_for("buat_laporan"))

        if category not in ["kehilangan", "penemuan"]:
            flash("Jenis laporan tidak valid!")
            return redirect(url_for("buat_laporan"))

        try:
            # 1. Upload foto ke Supabase Storage
            file_extension = (
                "jpg" if image_file.mimetype == "image/jpeg"
                else "png"
            )

            image_path = f"reports/{uuid.uuid4().hex}.{file_extension}"

            supabase.storage.from_("report-images").upload(
                image_path,
                image_data,
                {
                    "content-type": image_file.mimetype,
                    "upsert": "false"
                }
            )

            # Ambil URL publik foto
            image_url = supabase.storage.from_(
                "report-images"
            ).get_public_url(image_path)

            # 1. Simpan laporan dan ambil ID laporan
            report_result = (
                supabase.table("reports")
                .insert({
                    "user_id": session["user_id"],
                    "item_name": item_name,
                    "category": category,
                    "description": description,
                    "location": location,
                    "status": "aktif",
                    "image_url": image_url
                })
                .select("id")
                .execute()
            )

            report_id = report_result.data[0]["id"]

            # 2. Ambil semua pengguna selain pembuat laporan
            users_result = (
                supabase.table("profiles")
                .select("id")
                .neq("id", session["user_id"])
                .execute()
            )

            # 3. Siapkan notifikasi untuk setiap pengguna
            notification_rows = []

            jenis_laporan = (
                "kehilangan"
                if category == "kehilangan"
                else "penemuan"
            )

            for user in users_result.data or []:
                notification_rows.append({
                    "recipient_id": user["id"],
                    "sender_id": session["user_id"],
                    "report_id": report_id,
                    "type": "new_report",
                    "message": (
                        f"{session['username']} telah membuat "
                        f"laporan {jenis_laporan}"
                    )
                })

            # 4. Simpan notifikasi ke Supabase
            if notification_rows:
                try:
                    supabase.table("notifications").insert(
                        notification_rows
                    ).execute()
                except Exception as notif_error:
                    print(
                        "ERROR NOTIFIKASI LAPORAN:",
                        repr(notif_error)
                    )

            flash("Laporan berhasil dibuat!")
            return redirect(url_for("home"))

        except Exception as e:
            print("ERROR BUAT LAPORAN:", repr(e))
            flash("Laporan gagal disimpan. Silakan coba lagi.")


        # Ambil foto profil terbaru pengguna yang sedang login
    try:
        user_result = (
            supabase.table("profiles")
            .select("avatar_url")
            .eq("id", session["user_id"])
            .limit(1)
            .execute()
        )

        current_user = user_result.data[0] if user_result.data else {}

    except Exception as e:
        print("ERROR AMBIL AVATAR BUAT LAPORAN:", repr(e))
        current_user = {}

    return render_template(
        "buat_laporan.html",
        username=session["username"],
        current_avatar=current_user.get("avatar_url")
    )



# =====================================
# HALAMAN SEMUA LAPORAN
# =====================================

@app.route("/semua-laporan")
@login_required
def semua_laporan():

    try:
        # Mengambil seluruh laporan dari database
        result = (
            supabase.table("reports")
            .select("*, profiles(username, npm, avatar_url)")
            .neq("status", "selesai")
            .order("created_at", desc=True)
            .execute()
        )

        reports = result.data or []

        # Mengambil avatar pengguna yang sedang login
        user_result = (
            supabase.table("profiles")
            .select("avatar_url")
            .eq("id", session["user_id"])
            .limit(1)
            .execute()
        )

        current_user = user_result.data[0] if user_result.data else {}

    except Exception as e:
        print("ERROR SEMUA LAPORAN:", repr(e))
        reports = []
        current_user = {}

    return render_template(
        "semua_laporan.html",
        username=session["username"],
        reports=reports,
        current_avatar=current_user.get("avatar_url")
    )


# HALAMAN RIWAYAT LAPORAN
@app.route("/riwayat")
@login_required
def riwayat():
    kategori = request.args.get("kategori")

    try:
        query = (
            supabase.table("reports")
            .select("*, profiles(username, npm, avatar_url)")
            .eq("user_id", session["user_id"])
            .order("created_at", desc=True)
        )

        if kategori in ["kehilangan", "penemuan"]:
            query = query.eq("category", kategori)
        else:
            kategori = None

        result = query.execute()
        reports = result.data or []


    # Mengambil foto profil terbaru pengguna yang login
        user_result = (
            supabase.table("profiles")
            .select("avatar_url")
            .eq("id", session["user_id"])
            .limit(1)
            .execute()
        )

        current_user = user_result.data[0] if user_result.data else {}
    

    except Exception as e:
        print("ERROR RIWAYAT:", repr(e))
        reports = []
        current_user = {}
        flash("Gagal mengambil data riwayat.")
       

    return render_template(
        "riwayat.html",
        username=session["username"],
        reports=reports,
        kategori=kategori,
        current_avatar=current_user.get("avatar_url")
    )



# =====================================
# HALAMAN SEMUA RIWAYAT PENGGUNA
# =====================================

@app.route("/semua-riwayat")
@login_required
def semua_riwayat():

    try:
        result = (
            supabase.table("reports")
            .select("*, profiles(username, npm, avatar_url)")
            .eq("user_id", session["user_id"])
            .order("created_at", desc=True)
            .execute()
        )

        reports = result.data or []

        user_result = (
            supabase.table("profiles")
            .select("avatar_url")
            .eq("id", session["user_id"])
            .limit(1)
            .execute()
        )

        current_user = user_result.data[0] if user_result.data else {}

    except Exception as e:
        print("ERROR SEMUA RIWAYAT:", repr(e))
        reports = []
        current_user = {}
        flash("Gagal mengambil semua riwayat laporan.")

    return render_template(
        "semua_riwayat.html",
        username=session["username"],
        reports=reports,
        current_avatar=current_user.get("avatar_url")
    )

# =====================================
# HAPUS LAPORAN
# =====================================

@app.route("/riwayat/hapus/<int:report_id>", methods=["POST"])
@login_required
def hapus_laporan(report_id):

    try:
        # 1. Ambil laporan milik pengguna yang sedang login
        result = (
            supabase.table("reports")
            .select("id, image_url")
            .eq("id", report_id)
            .eq("user_id", session["user_id"])
            .limit(1)
            .execute()
        )

        if not result.data:
            flash("Laporan tidak ditemukan atau bukan milik kamu!")
            return redirect(url_for("riwayat"))

        report = result.data[0]
        image_url = report.get("image_url")

        # 2. Hapus notifikasi yang berkaitan dengan laporan
        try:
            supabase.table("notifications") \
                .delete() \
                .eq("report_id", report_id) \
                .execute()
        except Exception as notif_error:
            print("ERROR HAPUS NOTIFIKASI:", repr(notif_error))

        # 3. Hapus laporan dari database
        deleted = (
            supabase.table("reports")
            .delete()
            .eq("id", report_id)
            .eq("user_id", session["user_id"])
            .select("id")
            .execute()
        )

        if not deleted.data:
            flash("Laporan gagal dihapus dari database!")
            return redirect(url_for("riwayat"))

        # 4. Hapus foto dari Supabase Storage
        if image_url:
            marker = "/storage/v1/object/public/report-images/"

            if marker in image_url:
                image_path = unquote(
                    image_url.split(marker, 1)[1].split("?", 1)[0]
                )

                if image_path:
                    try:
                        supabase.storage.from_("report-images").remove(
                            [image_path]
                        )
                    except Exception as storage_error:
                        print("ERROR HAPUS FOTO:", repr(storage_error))
                        flash("Laporan terhapus, tetapi foto gagal dihapus.")
                        return redirect(url_for("riwayat"))

        flash("Laporan berhasil dihapus permanen!")

    except Exception as e:
        print("ERROR HAPUS LAPORAN:", repr(e))
        flash("Terjadi kesalahan saat menghapus laporan!")

    return redirect(url_for("riwayat"))


# =====================================
# API UBAH STATUS LAPORAN
# =====================================

@app.route("/api/riwayat/<int:report_id>/status", methods=["POST"])
@login_required
def ubah_status_laporan(report_id):

    try:
        # Pastikan laporan milik pengguna yang sedang login
        result = (
            supabase.table("reports")
            .update({"status": "selesai"})
            .eq("id", report_id)
            .eq("user_id", session["user_id"])
            .execute()
        )

        if not result.data:
            return jsonify({
                "success": False,
                "message": "Laporan tidak ditemukan."
            }), 404

        return jsonify({
            "success": True,
            "status": "selesai",
            "message": "Status laporan berhasil diperbarui."
        })

    except Exception as e:
        print("ERROR UBAH STATUS:", repr(e))

        return jsonify({
            "success": False,
            "message": "Gagal memperbarui status laporan."
        }), 500
    



# =====================================
# HALAMAN PESAN
# =====================================

@app.route("/pesan")
@login_required
def pesan():

    current_id = session["user_id"]
    selected_user_id = request.args.get("user_id", type=int)
    report_id = request.args.get("report_id", type=int)

    chat_report = None

    users = []
    current_user = {}
    unread_counts = {}

    try:
        # Ambil riwayat pesan pengguna yang sedang login
        message_result = (
            supabase.table("messages")
            .select("sender_id, receiver_id")
            .or_(
                f"sender_id.eq.{current_id},receiver_id.eq.{current_id}"
            )
            .execute()
        )

        # Kumpulkan ID pengguna yang pernah berinteraksi
        contact_ids = set()

        for message in message_result.data or []:
            sender = message["sender_id"]
            receiver = message["receiver_id"]

            if sender != current_id:
                contact_ids.add(sender)

            if receiver != current_id:
                contact_ids.add(receiver)

        # Jika dibuka dari tombol Hubungi,
        # masukkan pemilik laporan ke daftar kontak
        if selected_user_id and selected_user_id != current_id:
            contact_ids.add(selected_user_id)

        users = []

        # Ambil data profil kontak
        if contact_ids:
            result = (
                supabase.table("profiles")
                .select("id, username, npm, avatar_url")
                .in_("id", list(contact_ids))
                .order("username")
                .execute()
            )

            users = result.data or []

        # Hitung pesan yang belum dibaca
        unread_result = (
            supabase.table("messages")
            .select("sender_id")
            .eq("receiver_id", current_id)
            .eq("is_read", False)
            .execute()
        )

        for message in unread_result.data or []:
            sender_id = message["sender_id"]

            unread_counts[sender_id] = (
                unread_counts.get(sender_id, 0) + 1
            )

        # Ambil avatar pengguna yang login
        user_result = (
            supabase.table("profiles")
            .select("avatar_url")
            .eq("id", current_id)
            .limit(1)
            .execute()
        )

        current_user = user_result.data[0] if user_result.data else {}

          # Ambil informasi laporan yang sedang dibahas
        if report_id and selected_user_id:
            report_result = (
                supabase.table("reports")
                .select("id, item_name, category, location, image_url, user_id")
                .eq("id", report_id)
                .eq("user_id", selected_user_id)
                .limit(1)
                .execute()
            )

            chat_report = (
                report_result.data[0]
                if report_result.data else None
            )

        # Pastikan pengguna tujuan memang tersedia
        if selected_user_id not in [user["id"] for user in users]:
            selected_user_id = None

        # Buat percakapan baru jika belum pernah ada
        if selected_user_id:
            user1_id = min(current_id, selected_user_id)
            user2_id = max(current_id, selected_user_id)

            conversation_result = (
                supabase.table("conversations")
                .select("id")
                .eq("user1_id", user1_id)
                .eq("user2_id", user2_id)
                .limit(1)
                .execute()
            )

            # Hanya buat jika belum ada
            if not conversation_result.data:
                supabase.table("conversations").insert({
                    "user1_id": user1_id,
                    "user2_id": user2_id,
                    "status": "active"
                }).execute()


    except Exception as e:
        print("ERROR HALAMAN PESAN:", repr(e))
        users = []
        current_user = {}
        unread_counts = {}
        selected_user_id = None
        chat_report = None

        flash("Gagal mengambil data halaman pesan.")

    return render_template(
        "pesan.html",
        username=session["username"],
        users=users,
        current_avatar=current_user.get("avatar_url"),
        selected_user_id=selected_user_id,
        unread_counts=unread_counts,
        chat_report=chat_report
    )


# =====================================
# MEMBUKA INFORMASI PENGGUNA CHAT
# =====================================

@app.route("/chat/<int:user_id>")
@login_required
def chat(user_id):

    try:
        result = (
            supabase.table("profiles")
            .select("id, username, npm, avatar_url")
            .eq("id", user_id)
            .limit(1)
            .execute()
        )

        if not result.data:
            return jsonify({
                "success": False,
                "message": "Pengguna tidak ditemukan!"
            }), 404

        other_user = result.data[0]

        if other_user["id"] == session["user_id"]:
            return jsonify({
                "success": False,
                "message": "Tidak bisa membuka chat sendiri!"
            }), 403

        return jsonify({
            "success": True,
            "user": other_user
        })

    except Exception as e:
        print("ERROR CHAT:", repr(e))

        return jsonify({
            "success": False,
            "message": "Gagal membuka percakapan."
        }), 500


# =====================================
# API MENGAMBIL RIWAYAT PESAN
# =====================================

@app.route("/api/chat/<int:user_id>", methods=["GET"])
@login_required
def ambil_pesan(user_id):

    current_id = session["user_id"]

    try:
        # Pastikan penerima adalah pengguna yang terdaftar
        user_result = (
            supabase.table("profiles")
            .select("id")
            .eq("id", user_id)
            .limit(1)
            .execute()
        )

        if not user_result.data or user_id == current_id:
            return jsonify({
                "success": False,
                "message": "Pengguna tidak valid."
            }), 404

        # Ambil pesan yang dikirim pengguna login
        sent = (
            supabase.table("messages")
            .select("id, sender_id, receiver_id, message, created_at, is_read")
            .eq("sender_id", current_id)
            .eq("receiver_id", user_id)
            .execute()
        )

        # Ambil pesan yang diterima pengguna login
        received = (
            supabase.table("messages")
            .select("id, sender_id, receiver_id, message, created_at, is_read")
            .eq("sender_id", user_id)
            .eq("receiver_id", current_id)
            .execute()
        )

        messages = (sent.data or []) + (received.data or [])

        # Urutkan berdasarkan waktu pengiriman
        messages.sort(key=lambda item: item.get("created_at") or "")

        return jsonify({
            "success": True,
            "messages": messages
        })

    except Exception as e:
        print("ERROR AMBIL PESAN:", repr(e))

        return jsonify({
            "success": False,
            "message": "Gagal mengambil riwayat pesan."
        }), 500



# =====================================
# API MENANDAI PESAN SUDAH DIBACA
# =====================================

@app.route("/api/chat/<int:user_id>/read", methods=["POST"])
@login_required
def tandai_pesan_dibaca(user_id):
    current_id = session["user_id"]

    if user_id == current_id:
        return jsonify({
            "success": False,
            "message": "Pengguna tidak valid."
        }), 400

    try:
        result = (
            supabase.table("messages")
            .update({"is_read": True})
            .eq("sender_id", user_id)
            .eq("receiver_id", current_id)
            .eq("is_read", False)
            .select("id")
            .execute()
        )

        return jsonify({
            "success": True,
            "updated": len(result.data or [])
        })

    except Exception as e:
        print("ERROR TANDAI PESAN DIBACA:", repr(e))
        return jsonify({
            "success": False,
            "message": "Gagal memperbarui status pesan."
        }), 500

# =====================================
# API MENGIRIM PESAN
# =====================================

@app.route("/api/chat/<int:user_id>", methods=["POST"])
@login_required
def kirim_pesan(user_id):

    current_id = session["user_id"]

    try:
        data = request.get_json(silent=True) or {}
        message_text = data.get("message", "").strip()

        if not message_text:
            return jsonify({
                "success": False,
                "message": "Pesan tidak boleh kosong."
            }), 400

        if len(message_text) > 2000:
            return jsonify({
                "success": False,
                "message": "Pesan maksimal 2000 karakter."
            }), 400

        if user_id == current_id:
            return jsonify({
                "success": False,
                "message": "Tidak bisa mengirim pesan ke diri sendiri."
            }), 400

        # Pastikan penerima terdaftar
        user_result = (
            supabase.table("profiles")
            .select("id")
            .eq("id", user_id)
            .limit(1)
            .execute()
        )

        if not user_result.data:
            return jsonify({
                "success": False,
                "message": "Pengguna tidak ditemukan."
            }), 404

        # Cek apakah ini percakapan pertama
        pesan_lama = (
            supabase.table("messages")
            .select("id")
            .eq("sender_id", current_id)
            .eq("receiver_id", user_id)
            .limit(1)
            .execute()
        )

        pesan_balik = (
            supabase.table("messages")
            .select("id")
            .eq("sender_id", user_id)
            .eq("receiver_id", current_id)
            .limit(1)
            .execute()
        )

        jenis_notifikasi = (
            "first_response"
            if not pesan_lama.data and not pesan_balik.data
            else "new_message"
        )

        # Simpan pesan ke Supabase
        result = (
            supabase.table("messages")
           .insert({
                "sender_id": current_id,
                "receiver_id": user_id,
                "message": message_text,
                "is_read": False
            })
            .execute()
        )

        if not result.data:
            return jsonify({
                "success": False,
                "message": "Pesan gagal disimpan."
            }), 500

        # Buat notifikasi untuk penerima
        try:
            supabase.table("notifications").insert({
                "recipient_id": user_id,
                "sender_id": current_id,
                "report_id": None,
                "type": jenis_notifikasi,
                "message": "Kamu menerima pesan baru."
            }).execute()

        except Exception as notif_error:
            print("ERROR NOTIFIKASI CHAT:", repr(notif_error))

        return jsonify({
            "success": True,
            "message": result.data[0]
        })

    except Exception as e:
        print("ERROR KIRIM PESAN:", repr(e))

        return jsonify({
            "success": False,
            "message": "Terjadi kesalahan saat mengirim pesan."
        }), 500

# =====================================
# API STATUS PERCAKAPAN
# =====================================

def get_conversation_users(current_id, other_id):
    return {
        "user1_id": min(current_id, other_id),
        "user2_id": max(current_id, other_id)
    }



@app.route("/api/conversation/<int:user_id>/finish", methods=["POST"])
@login_required
def finish_conversation(user_id):
    current_id = session["user_id"]

    if user_id == current_id:
        return jsonify({
            "success": False,
            "message": "Pengguna tidak valid."
        }), 400

    try:
        users = get_conversation_users(current_id, user_id)

        # Cari data percakapan terlebih dahulu
        conversation = (
            supabase.table("conversations")
            .select("id, status")
            .eq("user1_id", users["user1_id"])
            .eq("user2_id", users["user2_id"])
            .limit(1)
            .execute()
        )

        # Jika belum ada, langsung buat sebagai selesai
        if not conversation.data:
            supabase.table("conversations").insert({
                "user1_id": users["user1_id"],
                "user2_id": users["user2_id"],
                "status": "finished",
                "ended_by": current_id
            }).execute()

        # Jika sudah ada dan masih aktif, ubah menjadi selesai
        elif conversation.data[0]["status"] == "active":
            supabase.table("conversations").update({
                "status": "finished",
                "ended_by": current_id
            }).eq(
                "id", conversation.data[0]["id"]
            ).execute()

        else:
            return jsonify({"success": True})

        # Kirim notifikasi kepada pengguna lain
        supabase.table("notifications").insert({
            "recipient_id": user_id,
            "sender_id": current_id,
            "report_id": None,
            "type": "conversation_finished",
            "message": f"{session['username']} telah menyelesaikan obrolan."
        }).execute()

        return jsonify({"success": True})

    except Exception as e:
        print("ERROR SELESAIKAN CHAT:", repr(e))
        return jsonify({
            "success": False,
            "message": "Gagal menyelesaikan obrolan."
        }), 500


@app.route("/api/conversation/<int:user_id>/reopen", methods=["POST"])
@login_required
def reopen_conversation(user_id):
    current_id = session["user_id"]

    try:
        users = get_conversation_users(current_id, user_id)

        result = (
            supabase.table("conversations")
            .update({
                "status": "active",
                "ended_by": None
            })
            .eq("user1_id", users["user1_id"])
            .eq("user2_id", users["user2_id"])
            .eq("status", "finished")
            .eq("ended_by", current_id)
            .select("id")
            .execute()
        )

        if not result.data:
            return jsonify({
                "success": False,
                "message": "Obrolan tidak dapat dibuka kembali."
            }), 403

        supabase.table("notifications").insert({
            "recipient_id": user_id,
            "sender_id": current_id,
            "report_id": None,
            "type": "conversation_reopened",
            "message": f"{session['username']} membuka kembali obrolan."
        }).execute()

        return jsonify({"success": True})

    except Exception as e:
        print("ERROR BUKA KEMBALI CHAT:", repr(e))
        return jsonify({
            "success": False,
            "message": "Gagal membuka kembali obrolan."
        }), 500


@app.route("/api/conversation/<int:user_id>/status", methods=["GET"])
@login_required
def conversation_status(user_id):
    current_id = session["user_id"]

    if user_id == current_id:
        return jsonify({"success": False}), 400

    try:
        users = get_conversation_users(current_id, user_id)

        result = (
            supabase.table("conversations")
            .select("status, ended_by")
            .eq("user1_id", users["user1_id"])
            .eq("user2_id", users["user2_id"])
            .execute()
        )

        if not result.data:
            return jsonify({
                "success": True,
                "status": "not_found",
                "ended_by": None
            })

        conversation = result.data[0]

        return jsonify({
            "success": True,
            "status": conversation["status"],
            "ended_by": conversation["ended_by"]
        })

    except Exception as e:
        print("ERROR CEK STATUS CHAT:", repr(e))
        return jsonify({"success": False}), 500

    
@app.route("/api/conversation/<int:user_id>/delete", methods=["POST"])
@login_required
def delete_conversation(user_id):
    current_id = session["user_id"]

    if user_id == current_id:
        return jsonify({
            "success": False,
            "message": "Pengguna tidak valid."
        }), 400

    try:
        users = get_conversation_users(current_id, user_id)

        # Pastikan percakapan tersedia
        conversation = (
            supabase.table("conversations")
            .select("id")
            .eq("user1_id", users["user1_id"])
            .eq("user2_id", users["user2_id"])
            .execute()
        )

        if not conversation.data:
            return jsonify({
                "success": False,
                "message": "Percakapan tidak ditemukan."
            }), 404

        # Hapus pesan dari pengguna pertama ke kedua
        supabase.table("messages").delete() \
            .eq("sender_id", current_id) \
            .eq("receiver_id", user_id) \
            .execute()

        # Hapus pesan dari pengguna kedua ke pertama
        supabase.table("messages").delete() \
            .eq("sender_id", user_id) \
            .eq("receiver_id", current_id) \
            .execute()

        # Hapus data percakapan
        supabase.table("conversations").delete() \
            .eq("id", conversation.data[0]["id"]) \
            .execute()

        return jsonify({"success": True})

    except Exception as e:
        print("ERROR HAPUS CHAT:", repr(e))
        return jsonify({
            "success": False,
            "message": "Gagal menghapus obrolan."
        }), 500
    
# =====================================
# DETAIL LAPORAN
# =====================================

@app.route("/laporan/<int:report_id>")
@login_required
def detail_laporan(report_id):

    try:
        result = (
            supabase.table("reports")
            .select("*, profiles(username, npm, avatar_url)")
            .eq("id", report_id)
            .limit(1)
            .execute()
        )

        if not result.data:
            flash("Laporan tidak ditemukan!")
            return redirect(url_for("home"))

        report = result.data[0]

        return render_template(
            "detail_laporan.html",
            report=report,
            username=session["username"]
        )

    except Exception as e:
        print("ERROR DETAIL LAPORAN:", repr(e))
        flash("Gagal membuka detail laporan.")
        return redirect(url_for("home"))


# =====================================
# HALAMAN PROFIL
# =====================================

@app.route("/profil", methods=["GET", "POST"])
@login_required
def profil():

    user_id = session["user_id"]

    # =====================================
    # SIMPAN PERUBAHAN PROFIL
    # =====================================

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        npm = request.form.get("npm", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip()

        if not username:
            flash("Nama tidak boleh kosong!")
            return redirect(url_for("profil"))

        if not npm:
            flash("NPM tidak boleh kosong!")
            return redirect(url_for("profil"))

        try:
            supabase.table("profiles").update({
                "username": username,
                "npm": npm,
                "phone": phone,
                "email": email
            }).eq("id", user_id).execute()

            # Perbarui nama di session
            session["username"] = username

            flash("Profil berhasil diperbarui!")
            return redirect(url_for("profil"))

        except Exception as e:
            print("ERROR UPDATE PROFIL:", repr(e))
            flash("Gagal memperbarui profil.")

    # =====================================
    # AMBIL DATA PROFIL
    # =====================================

    try:
        result = (
            supabase.table("profiles")
            .select("id, npm, username, phone, email, avatar_url")
            .eq("id", user_id)
            .limit(1)
            .execute()
        )

        if not result.data:
            flash("Data profil tidak ditemukan!")
            return redirect(url_for("home"))

        user = result.data[0]

    except Exception as e:
        print("ERROR PROFIL:", repr(e))
        flash("Gagal mengambil data profil.")
        return redirect(url_for("home"))

    return render_template(
        "profil.html",
        username=session["username"],
        user=user
    )



# =====================================
# HALAMAN PILIH AVATAR
# =====================================

@app.route("/avatar", methods=["GET", "POST"])
@login_required
def avatar():

    user_id = session["user_id"]

    daftar_avatar = [
        "avatar1.png",
        "avatar2.png",
        "avatar3.png",
        "avatar4.png",
        "avatar5.png",
        "avatar6.png",
        "avatar7.png",
        "avatar8.png"
    ]

    if request.method == "POST":

        avatar_pilihan = request.form.get("avatar")
        photo = request.files.get("photo")

        try:

            # =====================================
            # UPLOAD FOTO DARI PERANGKAT
            # =====================================

            if photo and photo.filename:

                allowed_types = {
                    "image/jpeg": "jpg",
                    "image/png": "png",
                    "image/webp": "webp"
                }

                if photo.mimetype not in allowed_types:
                    flash("Format foto harus JPG, PNG, atau WEBP!")
                    return redirect(url_for("avatar"))

                image_data = photo.read()

                if len(image_data) > 5 * 1024 * 1024:
                    flash("Ukuran foto maksimal 5 MB!")
                    return redirect(url_for("avatar"))

                extension = allowed_types[photo.mimetype]

                file_path = (
                    f"users/{user_id}/{uuid.uuid4().hex}.{extension}"
                )

                # Upload ke Supabase Storage
                supabase.storage.from_("avatars").upload(
                    file_path,
                    image_data,
                    {
                        "content-type": photo.mimetype,
                        "upsert": "false"
                    }
                )

                # Ambil URL publik
                avatar_url = supabase.storage.from_(
                    "avatars"
                ).get_public_url(file_path)

                # Simpan URL ke tabel profiles
                supabase.table("profiles").update({
                    "avatar_url": avatar_url
                }).eq("id", user_id).execute()

                flash("Foto profil berhasil diperbarui!")

                return redirect(url_for("profil"))

            # =====================================
            # PILIH AVATAR BAWAAN
            # =====================================

            if avatar_pilihan not in daftar_avatar:
                flash("Pilihan avatar tidak valid!")
                return redirect(url_for("avatar"))

            supabase.table("profiles").update({
                "avatar_url": avatar_pilihan
            }).eq("id", user_id).execute()

            flash("Avatar berhasil diperbarui!")
            return redirect(url_for("profil"))

        except Exception as e:
            print("ERROR UPDATE AVATAR:", repr(e))
            flash("Gagal memperbarui foto profil.")

    # =====================================
    # AMBIL AVATAR SAAT INI
    # =====================================

    try:
        result = (
            supabase.table("profiles")
            .select("avatar_url")
            .eq("id", user_id)
            .limit(1)
            .execute()
        )

        avatar_sekarang = (
            result.data[0]["avatar_url"]
            if result.data else None
        )

    except Exception as e:
        print("ERROR AMBIL AVATAR:", repr(e))
        avatar_sekarang = None

    return render_template(
        "avatar.html",
        username=session["username"],
        avatar_sekarang=avatar_sekarang,
        daftar_avatar=daftar_avatar
    )

# =====================================
# LOGOUT
# =====================================

@app.route("/logout")
@login_required
def logout():

    session.clear()

    flash("Kamu berhasil logout!")

    return redirect(url_for("login"))


# =====================================
# MENJALANKAN FLASK
# =====================================

if __name__ == "__main__":
    app.run(debug=True)
