from flask import Flask, render_template, request, redirect, session, send_file
import mysql.connector
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
import io
from datetime import datetime

app = Flask(__name__)
app.secret_key = "secretkey"

# ---------------- MySQL Connection ----------------
db = mysql.connector.connect(
    host="localhost",
    user="root",
    password="root",
    database="hospital_management_system_02"
)
cursor = db.cursor(dictionary=True)

# ---------------- HOME ----------------
@app.route('/')
def home():
    return redirect('/login')

# ---------------- REGISTER ----------------
@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        role = request.form['role']

        cursor.execute(
            "INSERT INTO users (name,email,password,role) VALUES (%s,%s,%s,%s)",
            (name,email,password,role)
        )
        db.commit()
        user_id = cursor.lastrowid

        if role == 'patient':
            cursor.execute("""
                INSERT INTO patients (patient_id, age, gender, phone, address)
                VALUES (%s,%s,%s,%s,%s)
            """, (
                user_id,
                request.form['age'],
                request.form['gender'],
                request.form['phone'],
                request.form['address']
            ))

        elif role == 'doctor':
            cursor.execute("""
                INSERT INTO doctors 
                (doctor_id, specialization, experience, consultation_fee, work_days, start_hour, end_hour)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
            """, (
                user_id,
                request.form['specialization'],
                request.form['experience'],
                request.form['consultation_fee'],
                request.form.get('work_days', 'Mon-Fri'),
                int(request.form.get('start_hour', 9)),
                int(request.form.get('end_hour', 17))
            ))

        db.commit()
        return redirect('/login')

    return render_template('register.html')

# ---------------- LOGIN ----------------
@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        cursor.execute(
            "SELECT * FROM users WHERE email=%s AND password=%s",
            (request.form['email'], request.form['password'])
        )
        user = cursor.fetchone()

        if user:
            session['user_id'] = user['user_id']
            session['role'] = user['role']
            return redirect('/' + user['role'])

    return render_template('login.html')

# ---------------- PATIENT DASHBOARD ----------------
@app.route('/patient')
def patient():
    if session.get('role') != 'patient':
        return redirect('/login')

    cursor.execute("""
        SELECT a.appointment_id,
               a.appointment_date,
               a.status,
               u.name AS doctor_name,
               d.specialization,
               m.diagnosis,
               f.feedback_id AS feedback_given   -- ✅ FIXED

        FROM appointments a
        JOIN users u ON a.doctor_id = u.user_id
        JOIN doctors d ON d.doctor_id = u.user_id

        LEFT JOIN medical_records m 
        ON a.appointment_id = m.appointment_id

        LEFT JOIN feedback f 
        ON a.appointment_id = f.appointment_id

        WHERE a.patient_id = %s
    """, (session['user_id'],))

    appointments = cursor.fetchall()

    cursor.execute("""
        SELECT d.doctor_id,
               u.name,
               d.specialization,
               d.work_days,
               d.start_hour,
               d.end_hour
        FROM doctors d
        JOIN users u ON d.doctor_id = u.user_id
    """)

    doctors = cursor.fetchall()

    return render_template(
        'patient_dashboard.html',
        appointments=appointments,
        doctors=doctors
    )

# ---------------- BOOK APPOINTMENT ----------------
# ---------------- BOOK APPOINTMENT ----------------
# ---------------- BOOK APPOINTMENT ----------------
@app.route('/book', methods=['POST'])
def book():
    if session.get('role') != 'patient':
        return redirect('/login')

    doctor_id = request.form['doctor_id']
    appointment_datetime = request.form['date']

    # Convert input to datetime
    appointment_dt = datetime.strptime(appointment_datetime, "%Y-%m-%dT%H:%M")

    # ❌ Prevent booking in the past
    if appointment_dt < datetime.now():
        return "❌ Cannot book appointment in the past"

    appointment_hour = appointment_dt.hour
    appointment_day = appointment_dt.strftime("%A").lower()

    # ---------------- Get Doctor Details ----------------
    cursor.execute("""
        SELECT start_hour, end_hour, work_days 
        FROM doctors 
        WHERE doctor_id=%s
    """, (doctor_id,))
    doctor = cursor.fetchone()

    if not doctor:
        return "Doctor not found"

    # ---------------- Day Validation ----------------
    doctor_days = [d.strip().lower() for d in doctor['work_days'].split(',')]
    if 'mon-fri' in doctor_days:
        allowed_days = ['monday','tuesday','wednesday','thursday','friday']
    else:
        day_map = {
            "mon": "monday","tue": "tuesday","wed": "wednesday",
            "thu": "thursday","fri": "friday","sat": "saturday","sun": "sunday"
        }
        allowed_days = [day_map.get(d, d) for d in doctor_days]

    if appointment_day not in allowed_days:
        return "❌ Doctor not available on this day"

    # ---------------- Helper: 12-hour format ----------------
    def format_hour(hour):
        suffix = "AM" if hour < 12 else "PM"
        h = hour if 1 <= hour <= 12 else hour - 12 if hour > 12 else 12
        return f"{h}:00 {suffix}"

    # ---------------- Time Validation ----------------
    if not (doctor['start_hour'] <= appointment_hour < doctor['end_hour']):
        return f"❌ Doctor available only between {format_hour(doctor['start_hour'])} and {format_hour(doctor['end_hour'])}"

    # ---------------- Get Already Booked Slots ----------------
    cursor.execute("""
        SELECT appointment_date FROM appointments
        WHERE doctor_id=%s AND status!='Cancelled'
    """, (doctor_id,))
    booked_times = cursor.fetchall()

    # Convert booked_times directly to datetime objects (no strptime)
    booked_slots = [b['appointment_date'] for b in booked_times]

    # Check for overlapping 30-minute slot
    slot_conflict = False
    for b in booked_slots:
        # Appointment duration = 30 minutes
        delta = abs((appointment_dt - b).total_seconds())
        if delta < 30 * 60:  # less than 30 minutes difference
            slot_conflict = True
            break

    if slot_conflict:
        return "❌ Slot already booked. Please choose another time."

    # ---------------- Insert Appointment ----------------
    cursor.execute("""
        INSERT INTO appointments (patient_id, doctor_id, appointment_date, status)
        VALUES (%s,%s,%s,'Pending')
    """, (session['user_id'], doctor_id, appointment_dt))

    db.commit()
    return redirect('/patient')
# ---------------- DOWNLOAD PDF ----------------
# ---------------- DOWNLOAD PRESCRIPTION (FINAL) ----------------
@app.route('/download_prescription/<int:id>')
def download_prescription(id):
    cursor.execute("""
        SELECT u.name AS patient_name, p.age, p.gender, 
               m.diagnosis, m.treatment, m.prescription,
               d.name AS doctor_name, doc.specialization
        FROM medical_records m
        JOIN appointments a ON m.appointment_id = a.appointment_id
        JOIN users u ON a.patient_id = u.user_id
        JOIN patients p ON p.patient_id = u.user_id
        JOIN doctors doc ON a.doctor_id = doc.doctor_id
        JOIN users d ON doc.doctor_id = d.user_id
        WHERE m.appointment_id=%s
    """, (id,))

    record = cursor.fetchone()

    if not record:
        return "No record found"

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter
    y = 750

    # ---------------- HEADER ----------------
    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawString(50, y, "🏥 Sunshine Hospital")

    pdf.setFont("Helvetica", 12)
    pdf.drawString(50, y-20, "123 Health St, Wellness City")
    pdf.drawString(50, y-35, "Contact: +91-9876543210")

    y -= 60
    pdf.line(50, y, 550, y)
    y -= 30

    # ---------------- DOCTOR & PATIENT ----------------
    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawString(50, y, "Doctor:")
    pdf.setFont("Helvetica", 12)
    pdf.drawString(150, y, f"{record['doctor_name']} ({record['specialization']})")
    y -= 20

    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawString(50, y, "Patient:")
    pdf.setFont("Helvetica", 12)
    pdf.drawString(
        150, y,
        f"{record['patient_name']} | Age: {record['age']} | Gender: {record['gender']}"
    )
    y -= 20

    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawString(50, y, "Date:")
    pdf.setFont("Helvetica", 12)
    pdf.drawString(150, y, datetime.now().strftime("%d-%b-%Y"))

    # Prescription ID (extra realism)
    pdf.drawString(350, y, f"Prescription ID: {id}")

    y -= 30
    pdf.line(50, y, 550, y)
    y -= 20

    # ---------------- SECTIONS ----------------
    from reportlab.lib.utils import simpleSplit

    def draw_section(title, text):
        nonlocal y
        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawString(50, y, title)
        y -= 18

        pdf.setFont("Helvetica", 12)
        lines = simpleSplit(text, "Helvetica", 12, 500)

        for line in lines:
            pdf.drawString(60, y, line)
            y -= 16

        y -= 10

    draw_section("Diagnosis:", record['diagnosis'] or "Not Available")
    draw_section("Treatment / Advice:", record['treatment'] or "Not Available")
    draw_section("℞ Prescription:", record['prescription'] or "Not Available")

    # ---------------- FOOTER ----------------
    y -= 30
    pdf.setFont("Helvetica-Oblique", 10)
    pdf.drawString(
        50, y,
        "🔹 This prescription is electronically generated. Get Well Soon!"
    )

    pdf.save()
    buffer.seek(0)

    return send_file(
        buffer,
        as_attachment=True,
        download_name="prescription.pdf",
        mimetype='application/pdf'
    )

# ---------------- GIVE FEEDBACK ----------------
@app.route('/give_feedback/<int:id>', methods=['GET','POST'])
def give_feedback(id):

    if request.method == 'POST':
        rating = request.form['rating']
        comment = request.form['comment']

        cursor.execute("""
            INSERT INTO feedback (appointment_id, patient_id, doctor_id, comment, rating)
            SELECT appointment_id, patient_id, doctor_id, %s, %s
            FROM appointments
            WHERE appointment_id=%s
        """, (comment, rating, id))

        db.commit()
        return redirect('/patient')

    return render_template('give_feedback.html')
# ---------------- CANCEL ----------------
@app.route('/cancel/<int:id>')
def cancel(id):
    cursor.execute("""
        UPDATE appointments SET status='Cancelled'
        WHERE appointment_id=%s AND patient_id=%s
    """, (id, session['user_id']))
    db.commit()
    return redirect('/patient')

# ---------------- DOCTOR ----------------
@app.route('/doctor')
def doctor():
    cursor.execute("""
        SELECT a.appointment_id,a.appointment_date,a.status,u.name AS patient_name
        FROM appointments a
        JOIN users u ON a.patient_id=u.user_id
        WHERE a.doctor_id=%s
    """, (session['user_id'],))
    return render_template('doctor_dashboard.html',
                           appointments=cursor.fetchall())

# ---------------- ADD RECORD ----------------
# ---------------- ADD RECORD ----------------
@app.route('/add_record/<int:id>', methods=['GET','POST'])
def add_record(id):
    if request.method == 'POST':

        # ---------------- Save medical record ----------------
        cursor.execute("""
            INSERT INTO medical_records (appointment_id, diagnosis, treatment, prescription)
            VALUES (%s,%s,%s,%s)
        """, (
            id,
            request.form['diagnosis'],
            request.form['treatment'],
            request.form['prescription']
        ))

        # ---------------- Mark appointment completed ----------------
        cursor.execute("""
            UPDATE appointments 
            SET status='Completed' 
            WHERE appointment_id=%s
        """, (id,))

        # ---------------- Get doctor fee ----------------
        cursor.execute("""
            SELECT d.consultation_fee
            FROM appointments a
            JOIN doctors d ON a.doctor_id = d.doctor_id
            WHERE a.appointment_id=%s
        """, (id,))
        fee = cursor.fetchone()['consultation_fee']

        # ---------------- Insert billing only if not exists ----------------
        cursor.execute("""
            SELECT * FROM billing WHERE appointment_id=%s
        """, (id,))
        if not cursor.fetchone():
            cursor.execute("""
                INSERT INTO billing (appointment_id, amount, payment_status)
                VALUES (%s, %s, 'Paid')
            """, (id, fee))

        db.commit()
        return redirect('/doctor')

    return render_template('add_record.html')

# ---------------- ADMIN ----------------
@app.route('/admin')
def admin():

    # USERS
    cursor.execute("SELECT * FROM users")
    users = cursor.fetchall()

    # DOCTORS
    cursor.execute("""
        SELECT u.user_id, u.name, d.specialization, d.experience, d.consultation_fee
        FROM doctors d
        JOIN users u ON d.doctor_id = u.user_id
    """)
    doctors = cursor.fetchall()

    # PATIENTS
    cursor.execute("""
        SELECT u.user_id, u.name, p.age, p.gender, p.phone
        FROM patients p
        JOIN users u ON p.patient_id = u.user_id
    """)
    patients = cursor.fetchall()

    # APPOINTMENTS (WITH NAMES)
    cursor.execute("""
        SELECT a.appointment_id, 
               p.name AS patient_name, 
               d.name AS doctor_name,
               a.appointment_date, 
               a.status
        FROM appointments a
        JOIN users p ON a.patient_id = p.user_id
        JOIN users d ON a.doctor_id = d.user_id
    """)
    appointments = cursor.fetchall()

    # BILLING (if exists)
    cursor.execute("SELECT * FROM billing")
    billing = cursor.fetchall()

    # FEEDBACK (WITH NAMES)
    cursor.execute("""
        SELECT f.feedback_id,
               p.name AS patient_name,
               d.name AS doctor_name,
               f.rating,
               f.comment
        FROM feedback f
        JOIN users p ON f.patient_id = p.user_id
        JOIN users d ON f.doctor_id = d.user_id
    """)
    feedback = cursor.fetchall()   # ✅ NAME MUST MATCH HTML

    return render_template('admin_dashboard.html',
                           users=users,
                           doctors=doctors,
                           patients=patients,
                           appointments=appointments,
                           billing=billing,
                           feedback=feedback)

# ---------------- LOGOUT ----------------
@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')

# ---------------- RUN ----------------
if __name__ == '__main__':
    app.run(debug=True)