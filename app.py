from datetime import datetime
from functools import wraps
import os
from dotenv import load_dotenv
from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key")

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(BASE_DIR, "portfolio.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["UPLOAD_FOLDER"] = os.path.join(BASE_DIR, "static", "uploads")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
ALLOWED_RESUME_EXTENSIONS = {"pdf"}

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "ChangeMe123!")

db = SQLAlchemy(app)


class Admin(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(128), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)


class Portfolio(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(128), nullable=False)
    role = db.Column(db.String(256), nullable=False)
    about = db.Column(db.Text, nullable=False)
    summary = db.Column(db.Text, nullable=False)
    email = db.Column(db.String(256), nullable=False)
    phone = db.Column(db.String(64), nullable=True)
    location = db.Column(db.String(128), nullable=True)
    github_url = db.Column(db.String(256), nullable=True)
    linkedin_url = db.Column(db.String(256), nullable=True)
    profile_image = db.Column(db.String(256), nullable=True)
    resume_filename = db.Column(db.String(256), nullable=True)


class Skill(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(128), nullable=False)
    category = db.Column(db.String(128), nullable=True)


class Project(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(256), nullable=False)
    description = db.Column(db.Text, nullable=False)
    tech_csv = db.Column(db.String(512), nullable=True)
    github = db.Column(db.String(512), nullable=True)
    demo = db.Column(db.String(512), nullable=True)

    @property
    def tech_list(self):
        if not self.tech_csv:
            return []
        return [item.strip() for item in self.tech_csv.split(",") if item.strip()]


class Experience(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    role = db.Column(db.String(256), nullable=False)
    company = db.Column(db.String(256), nullable=False)
    period = db.Column(db.String(128), nullable=True)
    desc = db.Column(db.Text, nullable=True)


class Education(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    degree = db.Column(db.String(256), nullable=False)
    school = db.Column(db.String(256), nullable=False)
    period = db.Column(db.String(128), nullable=True)
    desc = db.Column(db.Text, nullable=True)


class Certification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(256), nullable=False)


class SocialLink(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    platform = db.Column(db.String(128), nullable=False)
    url = db.Column(db.String(512), nullable=False)
    icon = db.Column(db.String(128), nullable=True)


def allowed_file(filename, allowed):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in allowed


def save_upload(file_storage, allowed_extensions, prefix):
    if not file_storage or not file_storage.filename:
        return None
    if not allowed_file(file_storage.filename, allowed_extensions):
        return None
    filename = secure_filename(file_storage.filename)
    timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
    result_filename = f"{prefix}_{timestamp}_{filename}"
    path = os.path.join(app.config["UPLOAD_FOLDER"], result_filename)
    file_storage.save(path)
    return result_filename


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if not session.get("admin_logged_in"):
            return redirect(url_for("login"))
        return view(**kwargs)

    return wrapped_view


def platform_icon(platform):
    mapping = {
        "github": "fab fa-github",
        "linkedin": "fab fa-linkedin-in",
        "twitter": "fab fa-twitter",
        "email": "fas fa-envelope",
        "mail": "fas fa-envelope",
        "website": "fas fa-link",
    }
    return mapping.get(platform.lower(), "fas fa-link")


app.jinja_env.globals.update(platform_icon=platform_icon)


def parse_lines(text):
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def sync_skills(skills_text):
    db.session.query(Skill).delete()
    for line in parse_lines(skills_text):
        if "|" in line:
            name, category = [item.strip() for item in line.split("|", 1)]
        else:
            name, category = line.strip(), ""
        db.session.add(Skill(name=name, category=category))


def sync_projects(projects_text):
    db.session.query(Project).delete()
    for raw in projects_text.split("\n\n"):
        line = raw.strip()
        if not line:
            continue
        parts = [item.strip() for item in line.split("|")]
        if len(parts) < 5:
            continue
        title, description, github, demo, tech_csv = parts[:5]
        db.session.add(
            Project(
                title=title,
                description=description,
                github=github,
                demo=demo,
                tech_csv=tech_csv,
            )
        )


def sync_experience(text):
    db.session.query(Experience).delete()
    for line in parse_lines(text):
        parts = [item.strip() for item in line.split("|", 3)]
        if len(parts) < 2:
            continue
        role = parts[0]
        company = parts[1]
        period = parts[2] if len(parts) > 2 else ""
        desc = parts[3] if len(parts) > 3 else ""
        db.session.add(Experience(role=role, company=company, period=period, desc=desc))


def sync_education(text):
    db.session.query(Education).delete()
    for line in parse_lines(text):
        parts = [item.strip() for item in line.split("|", 3)]
        if len(parts) < 2:
            continue
        degree = parts[0]
        school = parts[1]
        period = parts[2] if len(parts) > 2 else ""
        desc = parts[3] if len(parts) > 3 else ""
        db.session.add(Education(degree=degree, school=school, period=period, desc=desc))


def sync_certifications(text):
    db.session.query(Certification).delete()
    for line in parse_lines(text):
        db.session.add(Certification(name=line))


def sync_social_links(text):
    db.session.query(SocialLink).delete()
    for line in parse_lines(text):
        parts = [item.strip() for item in line.split("|", 2)]
        if len(parts) < 2:
            continue
        platform = parts[0]
        url = parts[1]
        icon = parts[2] if len(parts) > 2 else ""
        db.session.add(SocialLink(platform=platform, url=url, icon=icon))


def create_default_content():
    if not Admin.query.first():
        db.session.add(
            Admin(
                username=ADMIN_USERNAME,
                password_hash=generate_password_hash(ADMIN_PASSWORD),
            )
        )

    portfolio = Portfolio.query.first()
    if not portfolio:
        portfolio = Portfolio(
            name="Nirmitha G P",
            role="AI/ML Developer | Fresher",
            about=(
                "I'm a recent B.E graduate in Computer Science (AI & ML) actively seeking "
                "opportunities as a Software Engineer or AI/ML Developer. Through academic "
                "projects and internships, I've built a strong foundation in Python, machine "
                "learning, deep learning, NLP, and full-stack development."
            ),
            summary=(
                "I'm passionate about solving real-world problems with AI and writing "
                "clean, scalable code. I'm looking for a role where I can learn, contribute, "
                "and grow alongside experienced engineers while building products that matter."
            ),
            email="nirmithagp2022@gmail.com",
            phone="",
            location="India",
            github_url="https://github.com/nirmithagp",
            linkedin_url="https://www.linkedin.com/in/nirmitha-g-p-8685632a0",
        )
        db.session.add(portfolio)

    if Skill.query.count() == 0:
        default_skills = [
            ("Python", "languages"),
            ("FastAPI", "backend"),
            ("Flask", "backend"),
            ("Django", "backend"),
            ("PostgreSQL", "backend"),
            ("Machine Learning", "ai"),
            ("Deep Learning", "ai"),
            ("NLP", "ai"),
            ("LangChain", "ai"),
            ("CrewAI", "ai"),
            ("Git & GitHub", "tools"),
            ("HTML, CSS, JavaScript", "frontend"),
        ]
        for name, category in default_skills:
            db.session.add(Skill(name=name, category=category))

    if Project.query.count() == 0:
        default_projects = [
            (
                "AI Resume Screening System",
                "An intelligent resume screening system that uses NLP and machine learning to automatically parse, analyze, and rank resumes against job descriptions. Features skill extraction, experience matching, and candidate scoring.",
                "Python,NLP,Scikit-learn,FastAPI,PostgreSQL",
                "https://github.com/nirmithagp/Legal_Summariser",
                "",
            ),
            (
                "Loan Recommendation Engine for Farmers",
                "A ML-powered recommendation system that analyzes farmer profiles, crop patterns, and historical data to suggest optimal loan products from various financial institutions.",
                "Machine Learning,Python,Pandas,Flask,PostgreSQL",
                "https://github.com/nirmithagp/farmer_Loan_recommender",
                "",
            ),
            (
                "flashCard Generator Streamlit App",
                "Built an AI-powered Flashcard Generator using Streamlit that automatically extracts key concepts from uploaded PDF documents. The application generates question-and-answer flashcards to simplify learning and improve knowledge retention.",
                "Python,Streamlit,NLP,PDF Processing",
                "https://github.com/nirmithagp/flashCard_generator_streamlit",
                "",
            ),
            (
                "AI Legal Assistant using RAG",
                "A Retrieval-Augmented Generation system that helps legal professionals quickly search case laws, draft documents, and get AI-powered insights from a curated legal document database.",
                "LangChain,CrewAI,Python,OpenAI,ChromaDB",
                "https://github.com/nirmithagp/Legal_Summariser",
                "https://example.com",
            ),
            (
                "Recipe and Meal Tracker Using Django",
                "Developed a Django-based meal tracking application that allows users to add, manage, and organize recipes and daily meals. The system helps users monitor their food intake through an easy-to-use interface with recipe and meal management features.",
                "Django,Python,PostgreSQL,HTML/CSS",
                "https://github.com/nirmithagp/Recipe_Meal_Planner_Django",
                "",
            ),
        ]
        for title, description, tech_csv, github, demo in default_projects:
            db.session.add(
                Project(
                    title=title,
                    description=description,
                    tech_csv=tech_csv,
                    github=github,
                    demo=demo,
                )
            )

    if Experience.query.count() == 0:
        db.session.add(
            Experience(
                role="Android App developer intern",
                company="MindMatrix",
                period="2026 [feb-may]",
                desc="Worked on building applications using Android Studio and Kotlin and JetpackCompose.",
            )
        )
        db.session.add(
            Experience(
                role="Python Full Stack Intern",
                company="Kodnest",
                period="",
                desc="Built REST APIs using FastAPI and Django. Developed data processing scripts and contributed to PostgreSQL database design and optimization.",
            )
        )

    if Education.query.count() == 0:
        db.session.add(
            Education(
                degree="B.E in AI & ML",
                school="Visveshwaraya Technological University",
                period="2022 - 2026",
                desc="CGPA: 9.03/10. Coursework in Machine Learning, Deep Learning, NLP, Data Structures, Algorithms, and Software Engineering. Actively participated in hackathons and open-source contributions.",
            )
        )

    if Certification.query.count() == 0:
        default_certs = [
            "Python - GFG",
            "Introduction to SQL – Simplilearn",
            "Introduction to Agents - Hugging face",
            "Intermediate to ML - Kaggle",
            "Django - GFG",
        ]
        for name in default_certs:
            db.session.add(Certification(name=name))

    if SocialLink.query.count() == 0:
        db.session.add(
            SocialLink(
                platform="GitHub",
                url="https://github.com/nirmithagp",
                icon="fab fa-github",
            )
        )
        db.session.add(
            SocialLink(
                platform="LinkedIn",
                url="https://www.linkedin.com/in/nirmitha-g-p-8685632a0",
                icon="fab fa-linkedin-in",
            )
        )
        db.session.add(
            SocialLink(
                platform="Email",
                url="mailto:nirmithagp2022@gmail.com",
                icon="fas fa-envelope",
            )
        )

    db.session.commit()


def get_portfolio():
    portfolio = Portfolio.query.first()
    if not portfolio:
        create_default_content()
        portfolio = Portfolio.query.first()
    return portfolio


@app.route("/")
def index():
    portfolio = get_portfolio()
    return render_template(
        "index.html",
        portfolio=portfolio,
        skills=Skill.query.all(),
        projects=Project.query.order_by(Project.id.desc()).all(),
        experience=Experience.query.order_by(Experience.id.desc()).all(),
        education=Education.query.order_by(Education.id.desc()).all(),
        certifications=Certification.query.all(),
        social_links=SocialLink.query.all(),
        current_year=datetime.utcnow().year,
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_logged_in"):
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin = Admin.query.filter_by(username=username).first()

        if admin and check_password_hash(admin.password_hash, password):
            session["admin_logged_in"] = True
            return redirect(url_for("admin_dashboard"))

        flash("Invalid username or password.", "error")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.pop("admin_logged_in", None)
    return redirect(url_for("login"))


@app.route("/admin", methods=["GET", "POST"])
@login_required
def admin_dashboard():
    portfolio = get_portfolio()
    message = None

    if request.method == "POST":
        portfolio.name = request.form.get("name", portfolio.name).strip()
        portfolio.role = request.form.get("role", portfolio.role).strip()
        portfolio.about = request.form.get("about", portfolio.about).strip()
        portfolio.summary = request.form.get("summary", portfolio.summary).strip()
        portfolio.email = request.form.get("email", portfolio.email).strip()
        portfolio.phone = request.form.get("phone", portfolio.phone).strip()
        portfolio.location = request.form.get("location", portfolio.location).strip()
        portfolio.github_url = request.form.get("github_url", portfolio.github_url).strip()
        portfolio.linkedin_url = request.form.get("linkedin_url", portfolio.linkedin_url).strip()

        skills_text = request.form.get("skills_text", "")
        projects_text = request.form.get("projects_text", "")
        experience_text = request.form.get("experience_text", "")
        education_text = request.form.get("education_text", "")
        certifications_text = request.form.get("certifications_text", "")
        social_links_text = request.form.get("social_links_text", "")

        sync_skills(skills_text)
        sync_projects(projects_text)
        sync_experience(experience_text)
        sync_education(education_text)
        sync_certifications(certifications_text)
        sync_social_links(social_links_text)

        resume_file = request.files.get("resume_file")
        profile_image = request.files.get("profile_image")

        if resume_file and resume_file.filename:
            resume_filename = save_upload(resume_file, ALLOWED_RESUME_EXTENSIONS, "resume")
            if resume_filename:
                portfolio.resume_filename = resume_filename
            else:
                flash("Resume must be a PDF file.", "error")

        if profile_image and profile_image.filename:
            profile_filename = save_upload(profile_image, ALLOWED_IMAGE_EXTENSIONS, "profile")
            if profile_filename:
                portfolio.profile_image = profile_filename
            else:
                flash("Profile image must be a supported image file.", "error")

        db.session.commit()
        flash("Portfolio updated successfully.", "success")
        return redirect(url_for("admin_dashboard"))

    return render_template(
        "dashboard.html",
        portfolio=portfolio,
        skills_text="\n".join(f"{item.name}|{item.category or ''}" for item in Skill.query.order_by(Skill.id).all()),
        projects_text="\n\n".join(
            f"{project.title}|{project.description}|{project.github or ''}|{project.demo or ''}|{','.join(project.tech_list)}"
            for project in Project.query.order_by(Project.id).all()
        ),
        experience_text="\n".join(
            f"{item.role}|{item.company}|{item.period or ''}|{item.desc or ''}" for item in Experience.query.order_by(Experience.id).all()
        ),
        education_text="\n".join(
            f"{item.degree}|{item.school}|{item.period or ''}|{item.desc or ''}" for item in Education.query.order_by(Education.id).all()
        ),
        certifications_text="\n".join(item.name for item in Certification.query.order_by(Certification.id).all()),
        social_links_text="\n".join(
            f"{item.platform}|{item.url}|{item.icon or ''}" for item in SocialLink.query.order_by(SocialLink.id).all()
        ),
    )


@app.route("/resume")
def view_resume():
    portfolio = get_portfolio()
    if portfolio.resume_filename:
        return redirect(url_for("static", filename=f"uploads/{portfolio.resume_filename}"))
    return redirect(url_for("index"))


@app.route("/download_resume")
def download_resume():
    portfolio = get_portfolio()
    if portfolio.resume_filename:
        return send_from_directory(
            app.config["UPLOAD_FOLDER"], portfolio.resume_filename, as_attachment=True, download_name="resume.pdf"
        )
    return redirect(url_for("index"))


@app.route("/contact", methods=["POST"])
def contact():
    data = request.get_json()
    name = data.get("name")
    email = data.get("email")
    message = data.get("message")
    if not all([name, email, message]):
        return jsonify({"error": "All fields are required"}), 400
    return jsonify({"message": "Message received successfully! I'll get back to you soon."}), 200


with app.app_context():
    db.create_all()
    create_default_content()


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
