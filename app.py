from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify, send_from_directory, send_file, abort
import os
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass
import pandas as pd
from werkzeug.utils import secure_filename
import re
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from sqlalchemy.sql import func
from flask_wtf.csrf import CSRFProtect
from functools import wraps
from flask_wtf import FlaskForm
import base64
import io
from PIL import Image
import random
from flask_migrate import Migrate
import json
import time
from collections import namedtuple
from sqlalchemy.exc import IntegrityError
import cloudinary
import cloudinary.uploader
from cloudinary_config import *  # 导入 Cloudinary 配置
from collections import defaultdict
import requests
from io import BytesIO

app = Flask(__name__)
app.secret_key = 'your_secret_key'  # 用于 flash 消息和 session

# 配置 CSRF 保护
csrf = CSRFProtect(app)
app.config['WTF_CSRF_TIME_LIMIT'] = 10800  # CSRF 令牌有效期设置为3小时
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=3)  # 会话有效期设置为3小时

# 配置会话为永久性的，这样可以延长会话的有效期
@app.before_request
def make_session_permanent():
    session.permanent = True

# 配置 Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# 配置数据库
database_url = os.environ.get('DATABASE_URL')
if database_url and database_url.startswith('postgres://'):
    database_url = database_url.replace('postgres://', 'postgresql://', 1)

if not database_url:
    # 如果没有设置环境变量，使用默认的SQLite配置（用于本地开发）
    base_dir = os.path.abspath(os.path.dirname(__file__))
    database_url = f'sqlite:///{os.path.join(base_dir, "instance", "quiz.db")}'

app.config['SQLALCHEMY_DATABASE_URI'] = database_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# 延迟初始化 SQLAlchemy，避免 debug reloader 下 _app_engines KeyError（诊断端注册/登录等）
db = SQLAlchemy()
db.init_app(app)

# 配置文件上传
UPLOAD_FOLDER = 'uploads'  # 修改为不带 static 前缀的路径
ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
ALLOWED_PDF_EXTENSIONS = {'pdf'}
ALLOWED_EXCEL_EXTENSIONS = {'xlsx', 'xls'}

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 128 * 1024 * 1024  # 允许一次上传多张图片；单张仍按接口校验 10MB

# 诊断模块预留配置（subscription scaffolding，当前不启用）
app.config['BILLING_ENABLED'] = os.environ.get('BILLING_ENABLED', 'false').lower() == 'true'
app.config['STRIPE_WEBHOOK_SECRET'] = os.environ.get('STRIPE_WEBHOOK_SECRET', '')
app.config['DIAG_SHOW_HELP_BUTTON'] = False  # 未来开启帮助入口
app.config['DIAG_OFFICIAL_WEBSITE_URL'] = os.environ.get('DIAG_OFFICIAL_WEBSITE_URL', '')  # 诊断系统顶栏「官网」入口链接，空则模板内用 #

# 确保上传目录存在
os.makedirs(os.path.join('static', UPLOAD_FOLDER, 'exams'), exist_ok=True)
os.makedirs(os.path.join('static', UPLOAD_FOLDER, 'explanations'), exist_ok=True)

migrate = Migrate(app, db)

def create_default_admin():
    """创建默认管理员账户（如果不存在）"""
    admin = User.query.filter_by(username='admin').first()
    if not admin:
        admin = User(
            username='admin',
            email='admin@example.com',
            password='admin123',  # 请在首次登录后立即修改此密码
            is_admin=True,
            is_active=True
        )
        db.session.add(admin)
        try:
            db.session.commit()
            print("默认管理员账户已创建")
        except Exception as e:
            db.session.rollback()
            print(f"创建默认管理员账户失败: {str(e)}")

@app.before_first_request
def initialize_app():
    """在第一次请求之前初始化应用"""
    create_default_admin()

# 确保所有表存在并创建默认数据
def init_db():
    with app.app_context():
        try:
            print("开始数据库初始化...")
            
            # 先尝试删除所有表，然后重新创建
            db.drop_all()
            db.create_all()
            print("数据库表创建成功")
            
            # 检查是否需要创建默认数据
            admin = User.query.filter_by(is_admin=True).first()
            if not admin:
                print("创建默认管理员账号...")
                # 创建默认班级
                default_class = Class(
                    name='默认班级',
                    description='系统默认班级',
                    is_active=True
                )
                db.session.add(default_class)
                db.session.flush()  # 获取default_class的ID
                
                # 创建管理员账号
                admin = User(
                    username='admin',
                    email='admin@example.com',
                    password='admin123',
                    is_active=True,
                    is_admin=True,
                    class_id=default_class.id
                )
                db.session.add(admin)
                db.session.commit()
                print("默认数据创建成功！")
            else:
                print("管理员账号已存在，跳过创建默认数据。")
        except Exception as e:
            print(f"数据库初始化出错: {str(e)}")
            # 如果出错，强制重新创建数据库
            print("强制重新创建数据库...")
            db.drop_all()
            db.create_all()
            print("数据库重新创建成功")
            
            # 重新创建默认数据
            try:
                default_class = Class(
                    name='默认班级',
                    description='系统默认班级',
                    is_active=True
                )
                db.session.add(default_class)
                db.session.flush()
                
                admin = User(
                    username='admin',
                    email='admin@example.com',
                    password='admin123',
                    is_active=True,
                    is_admin=True,
                    class_id=default_class.id
                )
                db.session.add(admin)
                db.session.commit()
                print("默认数据重新创建成功！")
            except Exception as e2:
                print(f"重新创建默认数据失败: {str(e2)}")
                db.session.rollback()

# 课程和班级的多对多关联表
lesson_class_association = db.Table('lesson_class_association',
    db.Column('lesson_id', db.Integer, db.ForeignKey('lesson.id'), primary_key=True),
    db.Column('class_id', db.Integer, db.ForeignKey('class.id'), primary_key=True)
)

# 定义班级模型
class Class(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True)  # 班级名称
    description = db.Column(db.String(200))  # 班级描述
    is_active = db.Column(db.Boolean, default=True)  # 是否激活
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    users = db.relationship('User', backref='class', lazy=True)
    lessons = db.relationship('Lesson', secondary=lesson_class_association, backref='classes', lazy=True)

# 定义课程模型
class Lesson(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)  # 课程标题
    description = db.Column(db.String(200))  # 课程描述
    is_active = db.Column(db.Boolean, default=False)  # 是否当前显示
    video_url = db.Column(db.Text)  # 视频回放链接（Text：避免长链接被截断导致错乱）
    # 管理员上传的知识点笔记（单图 URL）；空则学生端不显示「知识点」按钮
    kp_notes_image_url = db.Column(db.String(512), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    questions = db.relationship('Question', backref='lesson', lazy=True)

# 试卷文件模型
class ExamFile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    path = db.Column(db.String(255), nullable=False)
    lesson_id = db.Column(db.Integer, db.ForeignKey('lesson.id'), nullable=False)
    page_number = db.Column(db.Integer, nullable=False)  # 页码
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    lesson = db.relationship('Lesson', backref=db.backref('exam_files', lazy=True))

# 解析文件模型
class ExplanationFile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    path = db.Column(db.String(255), nullable=False)
    lesson_id = db.Column(db.Integer, db.ForeignKey('lesson.id'), nullable=False)
    page_number = db.Column(db.Integer, nullable=False)  # 页码
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    lesson = db.relationship('Lesson', backref=db.backref('explanation_files', lazy=True))

# 定义题目模型
class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    lesson_id = db.Column(db.Integer, db.ForeignKey('lesson.id'), nullable=False)
    question_number = db.Column(db.Integer, nullable=False)  # 题号
    type = db.Column(db.String(10), nullable=False)  # 题目类型：choice（选择题）、fill（填空题）或proof（证明题）
    answer = db.Column(db.String(100), nullable=False)  # 正确答案
    content = db.Column(db.String(500))  # 移除nullable=False约束
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('lesson_id', 'question_number', name='unique_question_number'),
    )

# 徽章从 Lv0 起。升到下一级需要的达标次数 = 当前等级 + 1（Lv0→Lv1 要 1 次，Lv1→Lv2 要 2 次……）
BADGE_PASS_RATE = 80
BADGES = (
    {"level": 0, "name": "Sprout", "icon": "🌱", "encouragement": "Ready to start your journey!"},
    {"level": 1, "name": "Little Worm", "icon": "🐛", "encouragement": "Nice start!"},
    {"level": 2, "name": "Butterfly", "icon": "🦋", "encouragement": "Keep it up!"},
    {"level": 3, "name": "Python", "icon": "🐍", "encouragement": "You're growing stronger!"},
    {"level": 4, "name": "Wolf", "icon": "🐺", "encouragement": "Skills are shining!"},
    {"level": 5, "name": "Tiger", "icon": "🐯", "encouragement": "You've leveled up!"},
    {"level": 6, "name": "Dragon", "icon": "🐲", "encouragement": "On your way to greatness!"},
    {"level": 7, "name": "Mini Monster", "icon": "👾", "encouragement": "Powerful progress!"},
    {"level": 8, "name": "Big Monster", "icon": "👹", "encouragement": "Shining bright!"},
    {"level": 9, "name": "Beast", "icon": "🦖", "encouragement": "Excellence unlocked!"},
    {"level": 10, "name": "Dragon", "icon": "🐉", "encouragement": "Next stop: the weird ones!"},
    {"level": 11, "name": "Sock Goblin", "icon": "🧦", "encouragement": "One sock, infinite chaos!"},
    {"level": 12, "name": "Pickle Wizard", "icon": "🥒", "encouragement": "Brined in brilliance!"},
    {"level": 13, "name": "Moon Potato", "icon": "🥔", "encouragement": "Orbiting the snack drawer!"},
    {"level": 14, "name": "Disco Slug", "icon": "🐌", "encouragement": "Slow steps, loud sparkles!"},
    {"level": 15, "name": "Cactus Pirate", "icon": "🌵", "encouragement": "Spiky and unstoppable!"},
    {"level": 16, "name": "Bubble Kraken", "icon": "🫧", "encouragement": "Tentacles of tiny bubbles!"},
    {"level": 17, "name": "Noodle Phoenix", "icon": "🍜", "encouragement": "Reborn from the broth!"},
    {"level": 18, "name": "Cosmic Dumpling", "icon": "🥟", "encouragement": "Folded across galaxies!"},
    {"level": 19, "name": "Thunder Turnip", "icon": "🥬", "encouragement": "Rooted, then electrified!"},
    {"level": 20, "name": "Chaos Unicorn", "icon": "🦄", "encouragement": "The ladder ends in glitter!"},
)
_BADGE_BY_LEVEL = {badge["level"]: badge for badge in BADGES}
BADGE_MAX_LEVEL = BADGES[-1]["level"]


def _badge_entry(level):
    try:
        level = int(level or 0)
    except (TypeError, ValueError):
        level = 0
    return _BADGE_BY_LEVEL.get(level, BADGES[0])


def _badge_info_for(level, progress, achievements):
    badge = _badge_entry(level)
    level = badge["level"]
    progress = max(0, int(progress or 0))
    if level >= BADGE_MAX_LEVEL:
        needed = 0
        remaining = 0
        percent = 100
        next_display_name = None
        next_level_at = None
    else:
        needed = level + 1
        remaining = max(0, needed - progress)
        percent = min(100, round(progress * 100 / needed)) if needed else 0
        next_badge = _badge_entry(level + 1)
        next_display_name = f"Lv{next_badge['level']} {next_badge['name']}"
        next_level_at = next_badge["level"]
    return {
        "current_level": level,
        "level_label": f"Lv{level}",
        "name": badge["name"],
        "display_name": f"Lv{level} {badge['name']}",
        "icon": badge["icon"],
        "achievements": int(achievements or 0),
        "progress": progress if level < BADGE_MAX_LEVEL else needed,
        "needed": needed,
        "next_achievements_needed": remaining,
        "progress_percent": percent,
        "next_level_at": next_level_at,
        "next_display_name": next_display_name,
        "encouragement": badge["encouragement"],
    }


def record_homework_badge(user, correct_rate):
    """正确率达到 80% 记 1 次达标。当前等级再攒够「等级 + 1」次就升一级。"""
    try:
        rate = float(correct_rate or 0)
    except (TypeError, ValueError):
        return None
    if rate < BADGE_PASS_RATE:
        return None
    user.achievement_count = (user.achievement_count or 0) + 1
    if (user.badge_level or 0) >= BADGE_MAX_LEVEL:
        return None
    user.badge_progress = (user.badge_progress or 0) + 1
    reached = None
    while (user.badge_level or 0) < BADGE_MAX_LEVEL:
        need = (user.badge_level or 0) + 1
        if (user.badge_progress or 0) < need:
            break
        user.badge_progress -= need
        user.badge_level = (user.badge_level or 0) + 1
        reached = user.badge_level
    return reached


# 定义用户模型
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(120), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    is_admin = db.Column(db.Boolean, default=False)
    class_id = db.Column(db.Integer, db.ForeignKey('class.id'))
    achievement_count = db.Column(db.Integer, default=0)  # 达标次数（80%以上正确率）
    badge_level = db.Column(db.Integer, default=0)  # 徽章等级，从 Lv0 起
    badge_progress = db.Column(db.Integer, default=0)  # 当前等级已累计的达标次数
    report_link = db.Column(db.String(500), nullable=True)  # 课堂智能报告链接
    # 家长邮箱：用于未交作业提醒；可与账号 email 相同，允许多个孩子共用同一家长邮箱
    parent_email = db.Column(db.String(120), nullable=True, index=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def notify_email(self):
        """提醒优先用家长邮箱，其次非占位账号邮箱。"""
        parent = (self.parent_email or '').strip()
        if parent and not _is_placeholder_email(parent):
            return parent
        account = (self.email or '').strip()
        if account and not _is_placeholder_email(account):
            return account
        return ''
    
    # 一对多关系
    answers = db.relationship('UserAnswer', backref='user', lazy=True, cascade="all, delete-orphan")
    quiz_history = db.relationship('QuizHistory', backref='user', lazy=True, cascade="all, delete-orphan")

    def get_id(self):
        return str(self.id)
    
    @property
    def badge_info(self):
        return _badge_info_for(self.badge_level, self.badge_progress, self.achievement_count)


class AppSetting(db.Model):
    """站点配置。学生端页面版本存在这里，重启后仍然有效。"""
    __tablename__ = 'app_setting'
    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.String(255), nullable=False)


STUDENT_THEME_KEY = 'student_page_theme'
STUDENT_THEME_ORIGINAL = 'original'
STUDENT_THEME_V1 = 'v1'
STUDENT_THEME_COLOR = 'color'
LOGIN_THEME_KEY = 'login_page_theme'
LOGIN_THEME_ORIGINAL = 'original'
LOGIN_THEME_V1 = 'v1'
ADMIN_THEME_KEY = 'admin_page_theme'
ADMIN_THEME_ORIGINAL = 'original'
ADMIN_THEME_V1 = 'v1'
_app_setting_ready = False


def _ensure_app_setting_table():
    global _app_setting_ready
    if _app_setting_ready:
        return
    try:
        db.create_all()
        row = AppSetting.query.get(STUDENT_THEME_KEY)
        if row is None:
            db.session.add(AppSetting(key=STUDENT_THEME_KEY, value=STUDENT_THEME_ORIGINAL))
        login_row = AppSetting.query.get(LOGIN_THEME_KEY)
        if login_row is None:
            db.session.add(AppSetting(key=LOGIN_THEME_KEY, value=LOGIN_THEME_ORIGINAL))
        db.session.commit()
        _app_setting_ready = True
    except Exception:
        db.session.rollback()


def get_student_page_theme():
    _ensure_app_setting_table()
    try:
        row = AppSetting.query.get(STUDENT_THEME_KEY)
        if row and row.value == STUDENT_THEME_V1:
            return STUDENT_THEME_V1
        if row and row.value == STUDENT_THEME_COLOR:
            return STUDENT_THEME_COLOR
    except Exception:
        db.session.rollback()
    return STUDENT_THEME_ORIGINAL


def get_login_page_theme():
    _ensure_app_setting_table()
    try:
        row = AppSetting.query.get(LOGIN_THEME_KEY)
        if row and row.value == LOGIN_THEME_V1:
            return LOGIN_THEME_V1
    except Exception:
        db.session.rollback()
    return LOGIN_THEME_ORIGINAL


def get_admin_page_theme():
    """后台页面版本：original（默认，原版）/ v1（设计版1）。没有设置记录时一律按原版。"""
    _ensure_app_setting_table()
    try:
        row = AppSetting.query.get(ADMIN_THEME_KEY)
        if row and row.value == ADMIN_THEME_V1:
            return ADMIN_THEME_V1
    except Exception:
        db.session.rollback()
    return ADMIN_THEME_ORIGINAL


def _admin_theme_for_request():
    """只有 /admin 下的页面才需要后台版本；其它页面不多查一次库。"""
    try:
        if request.path.startswith('/admin'):
            return get_admin_page_theme()
    except RuntimeError:
        pass
    return ADMIN_THEME_ORIGINAL


def student_template(name):
    theme = get_student_page_theme()
    if theme == STUDENT_THEME_V1:
        return f'student_v1/{name}'
    if theme == STUDENT_THEME_COLOR:
        return f'student_color/{name}'
    return f'student/{name}'


def get_dashboard_section():
    section = (request.args.get('section') or 'home').strip()
    if section not in ('home', 'current', 'history', 'profile'):
        return 'home'
    return section


@app.context_processor
def inject_student_page_theme():
    return {
        'student_page_theme': get_student_page_theme(),
        'login_page_theme': get_login_page_theme(),
        'admin_page_theme': _admin_theme_for_request(),
    }

# 用户答题记录模型
class UserAnswer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    lesson_id = db.Column(db.Integer, db.ForeignKey('lesson.id'), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey('question.id'), nullable=False)
    quiz_history_id = db.Column(db.Integer, db.ForeignKey('quiz_history.id'), nullable=False)
    answer = db.Column(db.Text, nullable=True)  # 使用Text类型支持更长的答案
    is_correct = db.Column(db.Boolean, default=False)
    time_spent = db.Column(db.Integer, nullable=True, default=0)  # 该题用时（秒）
    created_at = db.Column(db.DateTime, default=datetime.now)

    question = db.relationship('Question', backref='user_answers')
    quiz_history = db.relationship('QuizHistory', backref='answers')

    @property
    def pace_label(self):
        """按用时给出速度标签。"""
        return _question_pace_label(self.time_spent)

    @property
    def pace_key(self):
        info = _question_pace_info(self.time_spent)
        return info['key'] if info else 'unknown'

# 定义答题历史记录模型
class QuizHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    lesson_id = db.Column(db.Integer, db.ForeignKey('lesson.id'), nullable=False)
    total_questions = db.Column(db.Integer, nullable=False)
    correct_answers = db.Column(db.Integer, nullable=False)
    time_spent = db.Column(db.Integer, nullable=False)  # 答题用时（秒）
    completed_at = db.Column(db.DateTime, default=datetime.utcnow)
    # in_progress = 未交卷草稿；completed = 已正式提交
    status = db.Column(db.String(20), nullable=False, default='completed')
    
    # 移除 user = db.relationship('User', backref='quiz_history', lazy=True)
    lesson = db.relationship('Lesson', backref='quiz_history', lazy=True)

    @property
    def is_completed(self):
        return (self.status or 'completed') == 'completed'

    @property
    def is_in_progress(self):
        return (self.status or 'completed') == 'in_progress'
    
    @property
    def correct_rate(self):
        return (self.correct_answers / self.total_questions * 100) if self.total_questions > 0 else 0


def _quiz_completed_filter():
    """兼容旧数据：status 为空时视为已完成。"""
    return db.or_(
        QuizHistory.status == 'completed',
        QuizHistory.status.is_(None),
        QuizHistory.status == '',
    )


def _get_completed_quiz(user_id, lesson_id):
    return (
        QuizHistory.query.filter_by(user_id=user_id, lesson_id=lesson_id)
        .filter(_quiz_completed_filter())
        .order_by(QuizHistory.completed_at.asc())
        .first()
    )


def _get_in_progress_quiz(user_id, lesson_id):
    return (
        QuizHistory.query.filter_by(
            user_id=user_id, lesson_id=lesson_id, status='in_progress'
        )
        .order_by(QuizHistory.completed_at.desc())
        .first()
    )


def _recent_30d_completion_stats(user_id):
    """最近30天正式提交次数；星数最多4颗，0次返回警示标记。"""
    since = datetime.now() - timedelta(days=30)
    count = (
        QuizHistory.query.filter_by(user_id=user_id)
        .filter(_quiz_completed_filter())
        .filter(QuizHistory.completed_at >= since)
        .count()
    )
    return {
        'count': count,
        'stars': min(count, 4),
        'show_warning': count == 0,
    }


def _is_placeholder_email(email):
    e = (email or '').strip().lower()
    if not e or '@' not in e:
        return True
    return e.endswith('@example.com') or e.endswith('@email.com') or e.endswith('@test.com')


def _normalize_email(email):
    return (email or '').strip().lower()


def _student_unfinished_lesson_count(user):
    """统计学生在所属班级中，已激活但尚未正式提交的作业数。"""
    if not user or not user.class_id:
        return 0
    user_class = Class.query.get(user.class_id)
    if not user_class:
        return 0
    lessons = Lesson.query.filter_by(is_active=True).all()
    user_lessons = [lesson for lesson in lessons if user_class in (lesson.classes or [])]
    finished_ids = {
        qh.lesson_id
        for qh in QuizHistory.query.filter_by(user_id=user.id).filter(_quiz_completed_filter()).all()
    }
    return len([l for l in user_lessons if l.id not in finished_ids])


def _send_plain_email(to_email, subject, body):
    """发送纯文本邮件。优先 Resend API，其次 SMTP。未配置时返回错误信息。"""
    to_email = _normalize_email(to_email)
    if _is_placeholder_email(to_email):
        return False, '无效邮箱'

    resend_key = (os.environ.get('RESEND_API_KEY') or '').strip()
    sender = (
        os.environ.get('MAIL_DEFAULT_SENDER')
        or os.environ.get('MAIL_FROM')
        or 'Burning Math <onboarding@resend.dev>'
    ).strip()

    if resend_key:
        try:
            resp = requests.post(
                'https://api.resend.com/emails',
                headers={
                    'Authorization': f'Bearer {resend_key}',
                    'Content-Type': 'application/json',
                },
                json={
                    'from': sender,
                    'to': [to_email],
                    'subject': subject,
                    'text': body,
                },
                timeout=20,
            )
            if resp.status_code in (200, 201):
                return True, 'ok'
            return False, f'Resend错误: {resp.status_code} {resp.text[:200]}'
        except Exception as e:
            return False, f'Resend异常: {e}'

    mail_server = (os.environ.get('MAIL_SERVER') or '').strip()
    mail_user = (os.environ.get('MAIL_USERNAME') or '').strip()
    mail_pass = (os.environ.get('MAIL_PASSWORD') or '').strip()
    if not mail_server or not mail_user or not mail_pass:
        return False, '未配置邮件服务（请设置 RESEND_API_KEY 或 MAIL_SERVER/MAIL_USERNAME/MAIL_PASSWORD）'

    import smtplib
    from email.mime.text import MIMEText

    port = int(os.environ.get('MAIL_PORT') or 587)
    use_tls = (os.environ.get('MAIL_USE_TLS', 'true') or 'true').lower() != 'false'
    msg = MIMEText(body, 'plain', 'utf-8')
    msg['Subject'] = subject
    msg['From'] = sender if '<' in sender else (f'Burning Math <{mail_user}>' if sender == mail_user or not sender else sender)
    msg['To'] = to_email
    try:
        with smtplib.SMTP(mail_server, port, timeout=20) as server:
            if use_tls:
                server.starttls()
            server.login(mail_user, mail_pass)
            server.sendmail(mail_user, [to_email], msg.as_string())
        return True, 'ok'
    except Exception as e:
        return False, f'SMTP异常: {e}'


def send_weekly_homework_reminders(force=False):
    """
    给有未交作业且已填家长邮箱的学生发提醒。
    force=True 时忽略“是否周五17点”的时间窗检查。
    """
    import pytz

    tz_name = os.environ.get('HOMEWORK_REMINDER_TZ', 'America/Vancouver')
    try:
        tz = pytz.timezone(tz_name)
    except Exception:
        tz = pytz.timezone('America/Vancouver')
    now_local = datetime.now(tz)

    if not force:
        # 仅周五 17:00-17:59 触发（配合每小时 cron）
        if now_local.weekday() != 4 or now_local.hour != 17:
            return {
                'skipped': True,
                'reason': f'非提醒窗口（当前本地 {now_local.strftime("%A %H:%M")} {tz_name}）',
                'sent': 0,
                'failed': 0,
                'targets': 0,
            }

    subject = '作业提醒：本周烧脑数学作业未完成'
    students = User.query.filter_by(is_admin=False, is_active=True).all()
    sent = 0
    failed = 0
    skipped = 0
    details = []

    for user in students:
        unfinished = _student_unfinished_lesson_count(user)
        to_email = user.notify_email
        if unfinished <= 0:
            skipped += 1
            continue
        if not to_email:
            skipped += 1
            details.append({'user': user.username, 'status': 'no_email', 'unfinished': unfinished})
            continue

        body = (
            f'您好，\n\n'
            f'学生 {user.username}：本周烧脑数学的作业未完成，请让孩子及时完成作业哦！\n'
            f'当前未完成作业：{unfinished} 份。\n\n'
            f'Burning Math Academy\n'
        )
        ok, msg = _send_plain_email(to_email, subject, body)
        if ok:
            sent += 1
            details.append({'user': user.username, 'email': to_email, 'status': 'sent', 'unfinished': unfinished})
        else:
            failed += 1
            details.append({'user': user.username, 'email': to_email, 'status': 'failed', 'error': msg, 'unfinished': unfinished})

    result = {
        'skipped_window': False,
        'local_time': now_local.strftime('%Y-%m-%d %H:%M %Z'),
        'targets_considered': len(students),
        'sent': sent,
        'failed': failed,
        'skipped': skipped,
        'details': details[:50],
    }
    print(f'[homework-reminder] {result}')
    return result


def _question_pace_label(seconds):
    """按秒数返回速度标签。"""
    info = _question_pace_info(seconds)
    return info['label'] if info else None


def _question_pace_info(seconds):
    """按秒数返回 {label, key}；用于展示与样式。"""
    if seconds is None:
        return None
    try:
        sec = int(seconds)
    except (TypeError, ValueError):
        return None
    if sec < 0:
        return None
    minutes = sec / 60.0
    if minutes < 1:
        return {'label': '极快', 'key': 'very-fast'}
    if minutes < 3:
        return {'label': '快', 'key': 'fast'}
    if minutes < 5:
        return {'label': '较快', 'key': 'fairly-fast'}
    if minutes < 8:
        return {'label': '略慢', 'key': 'a-bit-slow'}
    return {'label': '很慢', 'key': 'slow'}


def _parse_question_time_spent(raw):
    try:
        value = int(raw or 0)
    except (TypeError, ValueError):
        value = 0
    return max(0, value)


def _collect_homework_answers_payload(questions):
    """从 JSON 或 form 中收集作业答案。返回 {question_id: {'answer','idk','time_spent'}}"""
    payload = request.get_json(silent=True)
    answers = {}
    if isinstance(payload, dict) and isinstance(payload.get('answers'), dict):
        raw = payload['answers']
        for q in questions:
            item = raw.get(str(q.id), raw.get(q.id, {})) or {}
            if isinstance(item, dict):
                idk = bool(item.get('idk'))
                value = (item.get('value') or item.get('answer') or '').strip()
                time_spent = _parse_question_time_spent(
                    item.get('time_spent', item.get('time'))
                )
            else:
                idk = False
                value = str(item or '').strip()
                time_spent = 0
            answers[q.id] = {
                'answer': 'IDK' if idk else value,
                'idk': idk,
                'time_spent': time_spent,
            }
        return answers

    for q in questions:
        idk = request.form.get(f'answer_{q.id}_idk') == 'IDK'
        value = (request.form.get(f'answer_{q.id}', '') or '').strip()
        time_spent = _parse_question_time_spent(
            request.form.get(f'question_time_{q.id}', 0)
        )
        answers[q.id] = {
            'answer': 'IDK' if idk else value,
            'idk': idk,
            'time_spent': time_spent,
        }
    return answers


def _upsert_draft_answers(quiz_history, questions, answer_map):
    """写入/更新草稿答案（不判分）。"""
    existing = {
        ua.question_id: ua
        for ua in UserAnswer.query.filter_by(quiz_history_id=quiz_history.id).all()
    }
    for q in questions:
        item = answer_map.get(q.id) or {'answer': '', 'idk': False, 'time_spent': 0}
        answer_text = item.get('answer') or ''
        time_spent = _parse_question_time_spent(item.get('time_spent'))
        ua = existing.get(q.id)
        if ua is None:
            ua = UserAnswer(
                user_id=quiz_history.user_id,
                lesson_id=quiz_history.lesson_id,
                question_id=q.id,
                quiz_history_id=quiz_history.id,
                answer=answer_text,
                is_correct=False,
                time_spent=time_spent,
            )
            db.session.add(ua)
        else:
            ua.answer = answer_text
            ua.is_correct = False
            ua.time_spent = time_spent


# ========== 诊断模块独立表（diag_ 前缀，不影响现有业务）==========
class DiagUser(db.Model):
    __tablename__ = 'diag_users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    # 预留：未来邮箱找回
    email = db.Column(db.String(255), nullable=True)
    email_verified = db.Column(db.Boolean, default=False, nullable=False)
    # 注册学员补充信息（可选，默认不影响旧账号）
    birth_year = db.Column(db.Integer, nullable=True)  # 出生年份
    school = db.Column(db.String(255), nullable=True)  # 学校
    province = db.Column(db.String(32), nullable=True, default='BC')  # 地区（省/州），默认 BC


class DiagPasswordResetToken(db.Model):
    """预留：密码重置 token，当前不启用 UI"""
    __tablename__ = 'diag_password_reset_tokens'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('diag_users.id', ondelete='CASCADE'), nullable=False)
    token = db.Column(db.String(64), unique=True, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('DiagUser', backref=db.backref('reset_tokens', lazy=True))


class DiagSubscription(db.Model):
    """预留：订阅状态，默认 allow_all，未来收费时启用"""
    __tablename__ = 'diag_subscriptions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('diag_users.id', ondelete='CASCADE'), nullable=False)
    plan = db.Column(db.String(32), nullable=False, default='legacy_active')  # free/trial/pro/legacy_active
    status = db.Column(db.String(32), nullable=False, default='active')  # active/trialing/past_due/canceled/none
    current_period_end = db.Column(db.DateTime, nullable=True)
    provider = db.Column(db.String(32), nullable=True)  # stripe
    provider_customer_id = db.Column(db.String(255), nullable=True)
    provider_subscription_id = db.Column(db.String(255), nullable=True)
    entitlements_json = db.Column(db.Text, nullable=True)  # 功能开关 JSON
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    user = db.relationship('DiagUser', backref=db.backref('subscriptions', lazy=True))


class DiagSupportTicket(db.Model):
    """预留：客服工单，当前无 UI"""
    __tablename__ = 'diag_support_tickets'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('diag_users.id', ondelete='CASCADE'), nullable=False)
    category = db.Column(db.String(64), nullable=True)
    message = db.Column(db.Text, nullable=False)
    attachment_url = db.Column(db.String(512), nullable=True)
    status = db.Column(db.String(32), nullable=False, default='open')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('DiagUser', backref=db.backref('support_tickets', lazy=True))


class DiagAuthAudit(db.Model):
    """预留：登录审计，当前不启用同时在线限制"""
    __tablename__ = 'diag_auth_audit'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('diag_users.id', ondelete='CASCADE'), nullable=False)
    event = db.Column(db.String(32), nullable=False)  # login/logout
    ip = db.Column(db.String(64), nullable=True)
    user_agent = db.Column(db.String(512), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('DiagUser', backref=db.backref('auth_audits', lazy=True))


class DiagSession(db.Model):
    __tablename__ = 'diag_sessions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('diag_users.id'), nullable=False)
    token = db.Column(db.String(64), unique=True, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('DiagUser', backref=db.backref('sessions', lazy=True))


class DiagGuestStudent(db.Model):
    """公开测评入口：无注册账号的测评学员（仅 diagnostic 表）。"""
    __tablename__ = 'diag_guest_students'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    grade = db.Column(db.String(8), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class DiagGuestSession(db.Model):
    """访客会话：cookie token 绑定 diag_guest_students。"""
    __tablename__ = 'diag_guest_sessions'
    id = db.Column(db.Integer, primary_key=True)
    guest_student_id = db.Column(db.Integer, db.ForeignKey('diag_guest_students.id', ondelete='CASCADE'), nullable=False)
    token = db.Column(db.String(64), unique=True, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    guest_student = db.relationship('DiagGuestStudent', backref=db.backref('sessions', lazy=True))


class DiagCompetition(db.Model):
    __tablename__ = 'diag_competitions'
    id = db.Column(db.Integer, primary_key=True)
    subject = db.Column(db.String(80), nullable=True, default='')   # 学科，如：数学竞赛
    category = db.Column(db.String(80), nullable=True, default='')  # 竞赛大类，如：Waterloo
    name = db.Column(db.String(120), nullable=False)                # 具体竞赛，如：Gauss7 2025
    # 分段分值 JSON：[{"start":1,"end":10,"points":5},{"start":11,"end":20,"points":6}]，题号 1-based，未设则每题 1 分
    score_scheme = db.Column(db.Text, nullable=True)
    blank_bonus = db.Column(db.Integer, nullable=True, default=0)  # 空题加分值，未作答每题加几分，默认 0


class DiagExam(db.Model):
    __tablename__ = 'diag_exams'
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey('diag_competitions.id'), nullable=False)
    title = db.Column(db.String(255), nullable=False)
    year = db.Column(db.Integer, nullable=True)  # 年份，如 2025
    time_limit_sec = db.Column(db.Integer, nullable=True)
    is_published = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    # 1=G1–G6, 2=G7–G9, 3=G10–G12 分级诊断卷；空表示普通竞赛卷
    diag_placement_level = db.Column(db.Integer, nullable=True)
    competition = db.relationship('DiagCompetition', backref=db.backref('exams', lazy=True))


class DiagQuestion(db.Model):
    __tablename__ = 'diag_questions'
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey('diag_competitions.id'), nullable=False)
    stem_text = db.Column(db.Text, nullable=False)
    stem_image_url = db.Column(db.String(512), nullable=True)  # 题干图片（粘贴上传）
    choices_json = db.Column(db.Text, nullable=True)
    answer_key = db.Column(db.String(20), nullable=True)
    solution_text = db.Column(db.Text, nullable=True)
    solution_image_url = db.Column(db.String(512), nullable=True)  # 解析图片（粘贴上传）
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    competition = db.relationship('DiagCompetition', backref=db.backref('questions', lazy=True))


class DiagExamQuestion(db.Model):
    __tablename__ = 'diag_exam_questions'
    exam_id = db.Column(db.Integer, db.ForeignKey('diag_exams.id'), primary_key=True)
    question_id = db.Column(db.Integer, db.ForeignKey('diag_questions.id'), primary_key=True)
    q_index = db.Column(db.Integer, nullable=False)
    exam = db.relationship('DiagExam', backref=db.backref('exam_questions', lazy=True))
    question = db.relationship('DiagQuestion', backref=db.backref('exam_links', lazy=True))


class DiagAttempt(db.Model):
    __tablename__ = 'diag_attempts'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('diag_users.id'), nullable=True)
    guest_student_id = db.Column(db.Integer, db.ForeignKey('diag_guest_students.id', ondelete='SET NULL'), nullable=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('diag_exams.id'), nullable=False)
    status = db.Column(db.String(20), default='in_progress')
    started_at = db.Column(db.DateTime, default=datetime.utcnow)
    finished_at = db.Column(db.DateTime, nullable=True)
    total_time_ms = db.Column(db.BigInteger, default=0)
    placement_level = db.Column(db.Integer, nullable=True)
    guest_grade = db.Column(db.String(16), nullable=True)
    share_token = db.Column(db.String(64), unique=True, nullable=True)
    user = db.relationship('DiagUser', backref=db.backref('attempts', lazy=True))
    guest_student = db.relationship('DiagGuestStudent', backref=db.backref('attempts', lazy=True))
    exam = db.relationship('DiagExam', backref=db.backref('attempts', lazy=True))


class DiagnosticBenchmarkSample(db.Model):
    """诊断系统参考样本分布（冷启动/真实样本）。仅 diagnostic 使用，不影响作业网站。"""
    __tablename__ = 'diagnostic_benchmark_samples'
    id = db.Column(db.Integer, primary_key=True)
    contest_key = db.Column(db.String(64), nullable=False, index=True)
    score = db.Column(db.Float, nullable=False)
    max_score = db.Column(db.Float, nullable=False)
    source_type = db.Column(db.String(20), nullable=False, default='seed')  # 'seed' | 'real'
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class DiagAttemptAnswer(db.Model):
    __tablename__ = 'diag_attempt_answers'
    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey('diag_attempts.id'), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey('diag_questions.id'), nullable=False)
    answer = db.Column(db.String(50), nullable=True)
    is_correct = db.Column(db.Boolean, nullable=True)
    time_spent_ms = db.Column(db.BigInteger, default=0)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    attempt = db.relationship('DiagAttempt', backref=db.backref('answers', lazy=True))
    question = db.relationship('DiagQuestion', backref=db.backref('attempt_answers', lazy=True))


class DiagKnowledgePoint(db.Model):
    __tablename__ = 'diag_knowledge_points'
    kp_id = db.Column(db.String(64), primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey('diag_competitions.id'), nullable=False)
    name_en = db.Column(db.String(120), nullable=True)
    name_cn = db.Column(db.String(120), nullable=True)
    parent_kp_id = db.Column(db.String(64), nullable=True)
    competition = db.relationship('DiagCompetition', backref=db.backref('knowledge_points', lazy=True))


class DiagQuestionTag(db.Model):
    __tablename__ = 'diag_question_tags'
    question_id = db.Column(db.Integer, db.ForeignKey('diag_questions.id'), primary_key=True)
    kp_id = db.Column(db.String(64), primary_key=True)
    weight = db.Column(db.Float, default=1.0)
    manual_override = db.Column(db.Boolean, default=False)
    question = db.relationship('DiagQuestion', backref=db.backref('tags', lazy=True))


class DiagBankQuestion(db.Model):
    __tablename__ = 'diag_bank_questions'
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey('diag_competitions.id'), nullable=False)
    stem_text = db.Column(db.Text, nullable=False)
    choices_json = db.Column(db.Text, nullable=True)
    answer_key = db.Column(db.String(20), nullable=True)
    solution_text = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    competition = db.relationship('DiagCompetition', backref=db.backref('bank_questions', lazy=True))


class DiagBankQuestionTag(db.Model):
    __tablename__ = 'diag_bank_question_tags'
    bank_question_id = db.Column(db.Integer, db.ForeignKey('diag_bank_questions.id'), primary_key=True)
    kp_id = db.Column(db.String(64), primary_key=True)
    weight = db.Column(db.Float, default=1.0)
    bank_question = db.relationship('DiagBankQuestion', backref=db.backref('tags', lazy=True))


class DiagQuestionBankLink(db.Model):
    __tablename__ = 'diag_question_bank_links'
    question_id = db.Column(db.Integer, db.ForeignKey('diag_questions.id'), primary_key=True)
    bank_question_id = db.Column(db.Integer, db.ForeignKey('diag_bank_questions.id'), primary_key=True)
    link_order = db.Column(db.Integer, nullable=False)
    question = db.relationship('DiagQuestion', backref=db.backref('bank_links', lazy=True))
    bank_question = db.relationship('DiagBankQuestion', backref=db.backref('diagnostic_links', lazy=True))


class DiagQuestionAnswer(db.Model):
    """CSV 导入的每题答案与解析（按 exam+q_index 匹配）"""
    __tablename__ = 'diag_question_answers'
    exam_id = db.Column(db.Integer, db.ForeignKey('diag_exams.id', ondelete='CASCADE'), primary_key=True)
    q_index = db.Column(db.Integer, primary_key=True)
    correct_answer = db.Column(db.String(50), nullable=True)
    solution_explain = db.Column(db.Text, nullable=True)
    answer_format = db.Column(db.String(20), nullable=True)
    reserved_1 = db.Column(db.String(255), nullable=True)  # needs_image 时存 "1"
    reserved_2 = db.Column(db.String(255), nullable=True)
    reserved_3 = db.Column(db.String(255), nullable=True)
    extra_json = db.Column(db.Text, nullable=True)
    exam = db.relationship('DiagExam', backref=db.backref('imported_answers', lazy=True))


class DiagQuestionKp(db.Model):
    """CSV 导入的每题知识点（自由文本）"""
    __tablename__ = 'diag_question_kp'
    exam_id = db.Column(db.Integer, db.ForeignKey('diag_exams.id', ondelete='CASCADE'), primary_key=True)
    q_index = db.Column(db.Integer, primary_key=True)
    kp_primary = db.Column(db.String(120), nullable=True)
    kp_secondary = db.Column(db.Text, nullable=True)
    reserved_1 = db.Column(db.String(255), nullable=True)
    reserved_2 = db.Column(db.String(255), nullable=True)
    reserved_3 = db.Column(db.String(255), nullable=True)
    extra_json = db.Column(db.Text, nullable=True)
    exam = db.relationship('DiagExam', backref=db.backref('imported_kp', lazy=True))


class DiagQuestionPracticeItem(db.Model):
    """CSV 导入的错题练习集（每题 5-8 道）"""
    __tablename__ = 'diag_question_practice_items'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('diag_exams.id', ondelete='CASCADE'), nullable=False)
    q_index = db.Column(db.Integer, nullable=False)
    item_index = db.Column(db.Integer, nullable=False)
    stem = db.Column(db.Text, nullable=False)
    choices = db.Column(db.Text, nullable=True)
    answer = db.Column(db.String(50), nullable=True)
    explain = db.Column(db.Text, nullable=True)
    source = db.Column(db.String(32), nullable=True)
    reserved_1 = db.Column(db.String(255), nullable=True)
    reserved_2 = db.Column(db.String(255), nullable=True)
    reserved_3 = db.Column(db.String(255), nullable=True)
    extra_json = db.Column(db.Text, nullable=True)
    exam = db.relationship('DiagExam', backref=db.backref('practice_items_imported', lazy=True))


class DiagExamQuestionPracticeConfig(db.Model):
    """CSV 导入的每题默认练习数量"""
    __tablename__ = 'diag_exam_question_practice_config'
    exam_id = db.Column(db.Integer, db.ForeignKey('diag_exams.id', ondelete='CASCADE'), primary_key=True)
    q_index = db.Column(db.Integer, primary_key=True)
    practice_count_default = db.Column(db.Integer, nullable=False, default=3)
    reserved_1 = db.Column(db.String(255), nullable=True)
    reserved_2 = db.Column(db.String(255), nullable=True)
    reserved_3 = db.Column(db.String(255), nullable=True)
    extra_json = db.Column(db.Text, nullable=True)
    exam = db.relationship('DiagExam', backref=db.backref('practice_config_imported', lazy=True))


class DiagQuestionPracticeConfig(db.Model):
    __tablename__ = 'diag_question_practice_config'
    question_id = db.Column(db.Integer, db.ForeignKey('diag_questions.id'), primary_key=True)
    is_capstone = db.Column(db.Boolean, default=False)
    practice_mode = db.Column(db.String(64), default='bank_by_kp')
    random_count = db.Column(db.Integer, default=3)
    homework_assignment_id = db.Column(db.Integer, nullable=True)
    curated_homework_question_ids = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    question = db.relationship('DiagQuestion', backref=db.backref('practice_config', uselist=False), lazy=True)


class DiagPracticeSet(db.Model):
    __tablename__ = 'diag_practice_sets'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('diag_users.id'), nullable=True)
    guest_student_id = db.Column(db.Integer, db.ForeignKey('diag_guest_students.id', ondelete='SET NULL'), nullable=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey('diag_attempts.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('DiagUser', backref=db.backref('practice_sets', lazy=True))
    guest_student = db.relationship('DiagGuestStudent', backref=db.backref('practice_sets', lazy=True))
    attempt = db.relationship('DiagAttempt', backref=db.backref('practice_sets', lazy=True))


class DiagPracticeSetItem(db.Model):
    __tablename__ = 'diag_practice_set_items'
    id = db.Column(db.Integer, primary_key=True)
    practice_set_id = db.Column(db.Integer, db.ForeignKey('diag_practice_sets.id'), nullable=False)
    source_type = db.Column(db.String(16), nullable=False)
    source_question_id = db.Column(db.Integer, nullable=False)
    q_index = db.Column(db.Integer, nullable=False)
    practice_set = db.relationship('DiagPracticeSet', backref=db.backref('items', lazy=True))


class DiagPracticeAttempt(db.Model):
    """练习包提交记录：每个练习包每人只能提交一次，再进入显示已完成与得分"""
    __tablename__ = 'diag_practice_attempts'
    id = db.Column(db.Integer, primary_key=True)
    practice_set_id = db.Column(db.Integer, db.ForeignKey('diag_practice_sets.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('diag_users.id'), nullable=True)
    guest_student_id = db.Column(db.Integer, db.ForeignKey('diag_guest_students.id', ondelete='SET NULL'), nullable=True)
    answers_json = db.Column(db.Text, nullable=True)  # {"item_id": "A", ...}
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow)
    practice_set = db.relationship('DiagPracticeSet', backref=db.backref('attempts', lazy=True))
    user = db.relationship('DiagUser', backref=db.backref('practice_attempts', lazy=True))
    guest_student = db.relationship('DiagGuestStudent', backref=db.backref('practice_attempts', lazy=True))


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            flash('请先登录')
            return redirect(url_for('login'))
        if not current_user.is_admin:
            flash('需要管理员权限')
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/')
def index():
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('student_dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        print(f"尝试登录: 用户名 = {username}")  # 添加日志
        
        user = User.query.filter_by(username=username).first()
        if user:
            print(f"找到用户: {user.username}, 激活状态: {user.is_active}")  # 添加日志
            if user.password == password:
                if not user.is_active:
                    flash('账号未激活，请联系管理员')
                    return redirect(url_for('login'))
                login_user(user)
                print(f"用户 {username} 登录成功")  # 添加日志
                flash('登录成功！')
                return redirect(url_for('index'))
            else:
                print(f"密码错误: {username}")  # 添加日志
                flash('密码错误')
        else:
            print(f"用户不存在: {username}")  # 添加日志
            flash('用户名不存在')
    if get_login_page_theme() == LOGIN_THEME_V1:
        return render_template('login_v1.html')
    return render_template('login.html')


@app.route('/login/page-version')
def login_page_version():
    """登录页未登录也可读取当前登录页版本，不返回其他后台设置。"""
    return jsonify({'login_page_theme': get_login_page_theme()})

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        class_id = request.form['class_id']
        parent_email = _normalize_email(request.form.get('parent_email') or request.form.get('email'))
        
        if password != confirm_password:
            flash('两次输入的密码不一致')
            return redirect(url_for('register'))

        if _is_placeholder_email(parent_email):
            flash('请填写有效的家长邮箱，用于作业提醒')
            return redirect(url_for('register'))
        
        if User.query.filter_by(username=username).first():
            flash('用户名已存在')
            return redirect(url_for('register'))

        # 账号 email 仍需唯一：优先用家长邮箱，冲突则回退占位邮箱
        account_email = parent_email
        if User.query.filter_by(email=account_email).first():
            account_email = f"{username}@example.com"
            # 极少数用户名冲突时再加后缀
            if User.query.filter_by(email=account_email).first():
                account_email = f"{username}.{int(time.time())}@example.com"
        
        new_user = User(
            username=username,
            email=account_email,
            parent_email=parent_email,
            password=password,
            class_id=class_id,
            is_active=True  # 默认设置为激活状态
        )
        db.session.add(new_user)
        db.session.commit()
        
        flash('注册成功！请登录')
        return redirect(url_for('login'))
    
    classes = Class.query.filter_by(is_active=True).all()
    if get_login_page_theme() == LOGIN_THEME_V1:
        return render_template('register_v1.html', classes=classes)
    return render_template('register.html', classes=classes)

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('已退出登录')
    return redirect(url_for('login'))

@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    # 获取统计数据
    total_students = User.query.filter_by(is_admin=False).count()
    total_lessons = Lesson.query.count()
    total_classes = Class.query.count()

    # 分页参数
    page = request.args.get('page', 1, type=int)
    per_page = 50

    # 查询总数（仅已正式提交）
    total_activities = db.session.query(QuizHistory).filter(_quiz_completed_filter()).count()
    total_pages = (total_activities + per_page - 1) // per_page

    # 获取最近活动（分页）
    recent_activities = db.session.query(
        QuizHistory,
        User.id.label('student_id'),
        User.username.label('student_name'),
        Lesson.title.label('lesson_title')
    ).join(
        User, QuizHistory.user_id == User.id
    ).join(
        Lesson, QuizHistory.lesson_id == Lesson.id
    ).filter(
        _quiz_completed_filter()
    ).order_by(
        QuizHistory.completed_at.desc()
    ).offset((page - 1) * per_page).limit(per_page).all()

    # 处理活动数据
    activities = []
    for activity in recent_activities:
        activities.append({
            'completed_at': activity.QuizHistory.completed_at,
            'student_id': activity.student_id,
            'student_name': activity.student_name,
            'lesson_title': activity.lesson_title,
            'correct_rate': round(activity.QuizHistory.correct_answers * 100 / activity.QuizHistory.total_questions, 1)
        })

    return render_template('admin/dashboard.html',
                         total_students=total_students,
                         total_lessons=total_lessons,
                         total_classes=total_classes,
                         recent_activities=activities,
                         page=page,
                         total_pages=total_pages,
                         student_page_theme=get_student_page_theme())


@app.route('/admin/settings/student-theme', methods=['POST'])
@admin_required
def admin_set_student_theme():
    theme = (request.form.get('student_page_theme') or '').strip()
    if theme not in (STUDENT_THEME_ORIGINAL, STUDENT_THEME_V1, STUDENT_THEME_COLOR):
        flash('无效的学生端页面版本', 'error')
        return redirect(url_for('admin_lessons'))
    _ensure_app_setting_table()
    row = AppSetting.query.get(STUDENT_THEME_KEY)
    if row is None:
        row = AppSetting(key=STUDENT_THEME_KEY, value=theme)
        db.session.add(row)
    else:
        row.value = theme
    db.session.commit()
    flash('学生端页面版本已更新，学生刷新后即可看到', 'success')
    return redirect(url_for('admin_lessons'))


@app.route('/admin/settings/login-theme', methods=['POST'])
@admin_required
def admin_set_login_theme():
    theme = (request.form.get('login_page_theme') or '').strip()
    if theme not in (LOGIN_THEME_ORIGINAL, LOGIN_THEME_V1):
        flash('无效的登录页版本', 'error')
        return redirect(url_for('admin_lessons'))
    _ensure_app_setting_table()
    row = AppSetting.query.get(LOGIN_THEME_KEY)
    if row is None:
        row = AppSetting(key=LOGIN_THEME_KEY, value=theme)
        db.session.add(row)
    else:
        row.value = theme
    db.session.commit()
    flash('登录注册页版本已更新，刷新登录或注册页即可看到', 'success')
    return redirect(url_for('admin_lessons'))


def _admin_theme_redirect_target():
    """切换版本后回到刚才所在的后台页面；next 不合法时回课程管理。"""
    target = (request.form.get('next') or '').strip()
    if (target.startswith('/admin/') and not target.startswith('//') and '\\' not in target
            and not target.startswith('/admin/settings/')):
        try:
            app.url_map.bind('localhost').match(target.split('?')[0], method='GET')
            return target
        except Exception:
            pass
    return url_for('admin_lessons')


@app.route('/admin/settings/admin-theme', methods=['POST'])
@admin_required
def admin_set_admin_theme():
    theme = (request.form.get('admin_page_theme') or '').strip()
    if theme not in (ADMIN_THEME_ORIGINAL, ADMIN_THEME_V1):
        flash('无效的后台页面版本', 'error')
        return redirect(url_for('admin_lessons'))
    _ensure_app_setting_table()
    row = AppSetting.query.get(ADMIN_THEME_KEY)
    if row is None:
        row = AppSetting(key=ADMIN_THEME_KEY, value=theme)
        db.session.add(row)
    else:
        row.value = theme
    db.session.commit()
    flash('后台页面版本已更新', 'success')
    return redirect(_admin_theme_redirect_target())

@app.route('/admin/users')
@app.route('/admin/users/<int:class_id>')
@admin_required
def admin_users(class_id=None):
    # 获取所有管理员用户
    admin_users = User.query.filter_by(is_admin=True).all()
    
    # 获取所有班级
    classes = Class.query.all()
    
    # 获取非管理员用户，根据班级ID筛选
    if class_id:
        students = User.query.filter_by(
            class_id=class_id,
            is_admin=False
        ).all()
        students.sort(key=lambda student: (
            -(student.badge_level or 0),
            -(student.achievement_count or 0),
            (student.username or '').lower(),
        ))
        class_users = {Class.query.get(class_id): students}
    else:
        # 如果没有指定班级，获取所有班级的用户
        class_users = {}
        for class_ in classes:
            students = User.query.filter_by(
                class_id=class_.id,
                is_admin=False
            ).all()
            students.sort(key=lambda student: (
                -(student.badge_level or 0),
                -(student.achievement_count or 0),
                (student.username or '').lower(),
            ))
            class_users[class_] = students
    
    # 统计每个学生未完成作业数（仅正式提交算完成）
    unfinished_count = defaultdict(int)
    for class_, students in class_users.items():
        for user in students:
            unfinished_count[user.id] = _student_unfinished_lesson_count(user)
    
    return render_template('admin/users.html', 
                         admin_users=admin_users,
                         class_users=class_users,
                         classes=classes,
                         current_class_id=class_id,
                         unfinished_count=unfinished_count)

@app.route('/admin/user/<int:user_id>/toggle', methods=['POST'])
@admin_required
def toggle_user_status(user_id):
    user = User.query.get_or_404(user_id)
    # 防止管理员被禁用
    if user.is_admin:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': '不能禁用管理员'})
        return redirect(url_for('admin_users'))
    user.is_active = not user.is_active
    db.session.commit()
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': True, 'is_active': user.is_active})
    return redirect(url_for('admin_users'))

@app.route('/admin/user/<int:user_id>/delete', methods=['POST'])
@admin_required
def delete_user(user_id):
    user = User.query.get_or_404(user_id)
    
    # 防止管理员被删除
    if user.is_admin:
        return redirect(url_for('admin_users'))
    
    db.session.delete(user)
    db.session.commit()
    return redirect(url_for('admin_users'))

@app.route('/admin/classes')
@admin_required
def admin_classes():
    classes = Class.query.all()
    return render_template('admin/classes.html', classes=classes)

@app.route('/admin/class/add', methods=['POST'])
@admin_required
def add_class():
    name = request.form.get('name')
    description = request.form.get('description')
    
    if not name:
        flash('班级名称不能为空')
        return redirect(url_for('admin_classes'))
    
    if Class.query.filter_by(name=name).first():
        flash('班级名称已存在')
        return redirect(url_for('admin_classes'))
    
    new_class = Class(name=name, description=description)
    db.session.add(new_class)
    db.session.commit()
    
    flash('班级添加成功')
    return redirect(url_for('admin_classes'))

@app.route('/admin/class/<int:class_id>/toggle', methods=['POST'])
@admin_required
def toggle_class_status(class_id):
    class_ = Class.query.get_or_404(class_id)
    class_.is_active = not class_.is_active
    db.session.commit()
    flash(f'班级 {class_.name} 状态已更新')
    return redirect(url_for('admin_classes'))

@app.route('/admin/class/<int:class_id>/delete', methods=['POST'])
@admin_required
def delete_class(class_id):
    try:
        class_ = Class.query.get_or_404(class_id)
        
        # 只删除非管理员用户
        User.query.filter_by(class_id=class_id, is_admin=False).delete()
        
        # 删除班级和课程的关联（通过关联表）
        db.session.execute(lesson_class_association.delete().where(
            lesson_class_association.c.class_id == class_id
        ))
        
        # 删除班级
        db.session.delete(class_)
        db.session.commit()
        
        flash(f'班级 {class_.name} 及其所有非管理员用户已删除', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'删除失败：{str(e)}', 'error')
        print(f"删除班级时出错: {str(e)}")  # 添加日志
    
    return redirect(url_for('admin_classes'))

@app.route('/admin/class/<int:class_id>/edit', methods=['POST'])
@admin_required
def edit_class(class_id):
    class_ = Class.query.get_or_404(class_id)
    
    # 获取表单数据
    name = request.form.get('name')
    description = request.form.get('description')
    
    if not name:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': '班级名称不能为空'})
        flash('班级名称不能为空')
        return redirect(url_for('admin_classes'))
    
    # 检查名称是否已存在（排除当前班级）
    existing_class = Class.query.filter(Class.name == name, Class.id != class_id).first()
    if existing_class:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': '班级名称已存在'})
        flash('班级名称已存在')
        return redirect(url_for('admin_classes'))
    
    # 更新班级信息
    class_.name = name
    class_.description = description
    
    try:
        db.session.commit()
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': True, 'msg': '班级更新成功'})
        flash('班级更新成功')
    except Exception as e:
        db.session.rollback()
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': f'更新失败：{str(e)}'})
        flash(f'更新失败：{str(e)}')
    
    return redirect(url_for('admin_classes'))

@app.route('/admin/lessons')
@admin_required
def admin_lessons():
    lessons = Lesson.query.order_by(Lesson.created_at.desc()).all()
    classes = Class.query.all()
    return render_template('admin/lessons.html', lessons=lessons, classes=classes)

@app.route('/admin/lesson/add', methods=['POST'])
@admin_required
def add_lesson():
    title = request.form.get('title')
    description = request.form.get('description')
    class_ids = request.form.getlist('class_ids')  # 修改这里
    
    if not title or not class_ids:
        return redirect(url_for('admin_lessons'))
    
    # 创建新课程
    new_lesson = Lesson(
        title=title,
        description=description,
        is_active=False
    )
    
    # 添加班级关联
    for class_id in class_ids:
        class_ = Class.query.get(class_id)
        if class_:
            new_lesson.classes.append(class_)
    
    try:
        db.session.add(new_lesson)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
    
    return redirect(url_for('admin_lessons'))

@app.route('/admin/lesson/<int:lesson_id>/toggle', methods=['POST'])
@admin_required
def toggle_lesson_status(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    
    # 直接切换当前课程的状态
    lesson.is_active = not lesson.is_active
    db.session.commit()
    
    # 检查是否是AJAX请求
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({
            'success': True,
            'is_active': lesson.is_active,
            'message': f'课程 {lesson.title} {{ "已激活" if lesson.is_active else "已停用" }}'
        })
    
    return redirect(url_for('admin_lessons'))

@app.route('/admin/lesson/<int:lesson_id>/delete', methods=['POST'])
@admin_required
def delete_lesson(lesson_id):
    try:
        print(f"开始删除课程 ID: {lesson_id}")  # 调试日志
        lesson = Lesson.query.get_or_404(lesson_id)
        print(f"找到课程: {lesson.title}")  # 调试日志
        
        # 首先删除与课程相关的所有答题记录
        UserAnswer.query.filter_by(lesson_id=lesson_id).delete()
        print("删除了答题记录")  # 调试日志
        
        # 然后删除考试记录
        QuizHistory.query.filter_by(lesson_id=lesson_id).delete()
        print("删除了考试记录")  # 调试日志
        
        # 删除与课程相关的所有试卷文件
        exam_files = ExamFile.query.filter_by(lesson_id=lesson_id).all()
        print(f"找到 {len(exam_files)} 个试卷文件")  # 调试日志
        for file in exam_files:
            try:
                # 删除物理文件（如果是本地存储的话）
                file_path = os.path.join('static', file.path)
                print(f"尝试删除文件: {file_path}")  # 调试日志
                if os.path.exists(file_path):
                    os.remove(file_path)
                    print(f"成功删除文件: {file_path}")  # 调试日志
            except Exception as e:
                print(f"删除文件失败: {str(e)}")  # 记录文件删除错误但继续执行
        
        # 删除数据库中的试卷文件记录
        ExamFile.query.filter_by(lesson_id=lesson_id).delete()
        print("删除了试卷文件记录")  # 调试日志

        # 删除与课程相关的所有解析文件
        explanation_files = ExplanationFile.query.filter_by(lesson_id=lesson_id).all()
        print(f"找到 {len(explanation_files)} 个解析文件")  # 调试日志
        for file in explanation_files:
            try:
                # 删除物理文件（如果是本地存储的话）
                file_path = os.path.join('static', file.path)
                print(f"尝试删除解析文件: {file_path}")  # 调试日志
                if os.path.exists(file_path):
                    os.remove(file_path)
                    print(f"成功删除解析文件: {file_path}")  # 调试日志
            except Exception as e:
                print(f"删除解析文件失败: {str(e)}")  # 记录文件删除错误但继续执行
        
        # 删除数据库中的解析文件记录
        ExplanationFile.query.filter_by(lesson_id=lesson_id).delete()
        print("删除了解析文件记录")  # 调试日志
        
        # 删除与课程相关的所有问题
        Question.query.filter_by(lesson_id=lesson_id).delete()
        print("删除了题目记录")  # 调试日志
        
        # 删除课程和班级的关联
        lesson.classes = []
        print("删除了课程和班级的关联")  # 调试日志
        
        # 最后删除课程本身
        db.session.delete(lesson)
        db.session.commit()
        print("成功删除课程")  # 调试日志
        
        return redirect(url_for('admin_lessons'))
        
    except Exception as e:
        db.session.rollback()
        error_msg = str(e)
        print(f"删除课程时出错: {error_msg}")  # 调试日志
        return redirect(url_for('admin_lessons'))

@app.route('/admin/lesson/<int:lesson_id>/questions')
@admin_required
def manage_questions(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    questions = Question.query.filter_by(lesson_id=lesson_id).all()
    exam_files = ExamFile.query.filter_by(lesson_id=lesson_id).order_by(ExamFile.page_number).all()
    explanation_files = ExplanationFile.query.filter_by(lesson_id=lesson_id).order_by(ExplanationFile.page_number).all()
    return render_template('admin/questions.html', 
                         lesson=lesson, 
                         questions=questions,
                         exam_files=exam_files,
                         explanation_files=explanation_files)

@app.route('/student/dashboard')
@login_required
def student_dashboard():
    # 仅统计已正式提交的作业；草稿不算完成
    quiz_history = (
        QuizHistory.query.filter_by(user_id=current_user.id)
        .filter(_quiz_completed_filter())
        .all()
    )
    _auto_upgrade_fill_grades(quiz_history)

    # 计算总测验数和平均正确率
    total_quizzes = len(quiz_history)
    if total_quizzes > 0:
        total_correct_rate = round(sum(quiz.correct_rate for quiz in quiz_history) / total_quizzes)
    else:
        total_correct_rate = 0
    
    # 获取历史课程数据（仅已提交）
    history_data = db.session.query(Lesson, QuizHistory)\
        .join(QuizHistory, Lesson.id == QuizHistory.lesson_id)\
        .filter(QuizHistory.user_id == current_user.id)\
        .filter(_quiz_completed_filter())\
        .order_by(QuizHistory.completed_at.desc())\
        .all()
    
    # 获取已完成的课程ID列表
    completed_lesson_ids = [quiz.lesson_id for quiz in quiz_history]
    in_progress_lesson_ids = {
        q.lesson_id
        for q in QuizHistory.query.filter_by(
            user_id=current_user.id, status='in_progress'
        ).all()
    }
    
    # 获取当前可用的课程（激活状态且未完成的课程）
    # 修改这里：使用多对多关联查询
    available_lessons = Lesson.query.join(
        lesson_class_association,
        Lesson.id == lesson_class_association.c.lesson_id
    ).filter(
        lesson_class_association.c.class_id == current_user.class_id,
        Lesson.is_active == True,
        ~Lesson.id.in_(completed_lesson_ids) if completed_lesson_ids else True
    ).all()
    
    # 准备趋势图数据
    trend_data = []
    for quiz in quiz_history:
        lesson = Lesson.query.get(quiz.lesson_id)
        
        # 计算该课程的班级平均正确率（仅已提交）
        class_avg = db.session.query(func.avg(QuizHistory.correct_answers * 100.0 / QuizHistory.total_questions))\
            .filter(QuizHistory.lesson_id == quiz.lesson_id,
                   QuizHistory.user_id != current_user.id)\
            .filter(_quiz_completed_filter())\
            .scalar() or 0
        
        trend_data.append({
            'date': quiz.completed_at.strftime('%Y-%m-%d'),
            'correct_rate': round(quiz.correct_rate),  # 取整
            'class_avg': round(class_avg),  # 取整
            'lesson_title': lesson.title if lesson else 'Unknown'
        })
    
    return render_template(student_template('dashboard.html'),
                         total_quizzes=total_quizzes,
                         average_correct_rate=total_correct_rate,
                         history_data=history_data,
                         trend_data=json.dumps(trend_data),
                         lessons=available_lessons,
                         in_progress_lesson_ids=in_progress_lesson_ids,
                         recent_30d=_recent_30d_completion_stats(current_user.id),
                         dashboard_section=get_dashboard_section())

@app.route('/admin/lesson/<int:lesson_id>/kp_notes', methods=['POST'])
@admin_required
def upload_lesson_kp_notes(lesson_id):
    """上传单个课程的知识点笔记图片（写入 Cloudinary URL）。"""
    lesson = Lesson.query.get_or_404(lesson_id)
    file = request.files.get('kp_notes_image')
    if not file or not file.filename:
        flash('请选择图片文件', 'error')
        return redirect(url_for('admin_lessons'))
    ext_ok = allowed_file(file.filename, ALLOWED_IMAGE_EXTENSIONS)
    if not ext_ok:
        flash('仅支持 png / jpg / jpeg / gif 图片', 'error')
        return redirect(url_for('admin_lessons'))
    url = upload_to_cloudinary(file, resource_type='image')
    if not url:
        flash('上传失败，请稍后重试', 'error')
        return redirect(url_for('admin_lessons'))
    lesson.kp_notes_image_url = url
    db.session.commit()
    flash('知识点笔记已保存', 'success')
    return redirect(url_for('admin_lessons'))

@app.route('/admin/lesson/<int:lesson_id>/kp_notes/clear', methods=['POST'])
@admin_required
def clear_lesson_kp_notes(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    lesson.kp_notes_image_url = None
    db.session.commit()
    flash('已清除知识点笔记', 'info')
    return redirect(url_for('admin_lessons'))

@app.route('/student/lesson/<int:lesson_id>/kp_notes')
@login_required
def student_lesson_kp_notes(lesson_id):
    """学生查看知识点笔记图（须属于该生班级关联课程）；管理员可随时预览。"""
    lesson = Lesson.query.get_or_404(lesson_id)
    if not (lesson.kp_notes_image_url or '').strip():
        flash('暂无知识点笔记', 'warning')
        return redirect(url_for('student_dashboard'))
    if getattr(current_user, 'is_admin', False):
        return render_template('student/kp_notes_image.html',
                               lesson_title=lesson.title,
                               image_url=lesson.kp_notes_image_url.strip())
    user_class = Class.query.get(current_user.class_id)
    if not user_class or user_class not in lesson.classes:
        flash('无权查看该内容', 'error')
        return redirect(url_for('student_dashboard'))
    return render_template('student/kp_notes_image.html',
                           lesson_title=lesson.title,
                           image_url=lesson.kp_notes_image_url.strip())

@app.route('/admin/lesson/<int:lesson_id>/edit', methods=['POST'])
@admin_required
def edit_lesson(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    
    # 获取表单数据
    title = request.form.get('title')
    description = request.form.get('description')
    class_ids = request.form.getlist('class_ids')  # 注意这里使用class_ids而不是class_id
    
    if not title or not class_ids:
        return redirect(url_for('admin_lessons'))
    
    # 更新课程信息
    lesson.title = title
    lesson.description = description
    
    # 更新班级关联
    lesson.classes = []  # 清除现有关联
    for class_id in class_ids:
        class_ = Class.query.get(class_id)
        if class_:
            lesson.classes.append(class_)
    
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
    
    return redirect(url_for('admin_lessons'))

@app.route('/admin/lesson/<int:lesson_id>/upload_exam')
@admin_required
def upload_exam(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    exam_files = ExamFile.query.filter_by(lesson_id=lesson_id).order_by(ExamFile.page_number).all()
    return render_template('admin/upload_exam.html', 
                         lesson=lesson,
                         exam_files=exam_files)

@app.route('/student/quiz/start/<int:lesson_id>')
@login_required
def start_quiz(lesson_id):
    user = current_user
    lesson = Lesson.query.get_or_404(lesson_id)
    print(f"开始答题 - 课程ID: {lesson_id}, 课程名称: {lesson.title}")

    # 验证课程是否属于用户班级且已激活
    user_class = Class.query.get(user.class_id)
    if user_class not in lesson.classes or not lesson.is_active:
        flash('无法访问该课程')
        return redirect(url_for('student_dashboard'))

    # 已正式提交则不可再答；有草稿则可继续
    existing_quiz = _get_completed_quiz(user.id, lesson_id)
    if existing_quiz:
        flash('你已经完成过这个课程的答题，不能重复答题', 'warning')
        return redirect(url_for('view_history', lesson_id=lesson_id))

    draft_quiz = _get_in_progress_quiz(user.id, lesson_id)

    # 检查课程是否有题目
    questions = Question.query.filter_by(lesson_id=lesson_id).order_by(Question.question_number).all()
    print(f"题目数量: {len(questions)}")
    for q in questions:
        print(f"题号: {q.question_number}, 类型: {q.type}, 答案: {q.answer}")

    # 给每个题目加默认字数限制（如200字）
    for q in questions:
        if not hasattr(q, 'word_limit') or q.word_limit is None:
            q.word_limit = 200

    if not questions:
        flash('该课程还没有题目，请等待教师上传题目')
        return redirect(url_for('student_dashboard'))

    # 获取试题文件
    exam_files = ExamFile.query.filter_by(lesson_id=lesson_id).order_by(ExamFile.page_number).all()
    print(f"试题文件数量: {len(exam_files)}")
    for f in exam_files:
        print(f"文件ID: {f.id}, 页码: {f.page_number}, 路径: {f.path}")

    if not exam_files:
        flash('该课程还没有上传试卷，请等待教师上传试卷')
        return redirect(url_for('student_dashboard'))

    # 获取解析文件
    explanation_files = ExplanationFile.query.filter_by(lesson_id=lesson_id).order_by(ExplanationFile.page_number).all()
    print(f"解析文件数量: {len(explanation_files)}")

    # 创建一个空的表单用于CSRF保护
    form = FlaskForm()

    saved_answers = {}
    saved_time_spent = 0
    if draft_quiz:
        saved_time_spent = draft_quiz.time_spent or 0
        for ua in UserAnswer.query.filter_by(quiz_history_id=draft_quiz.id).all():
            ans = ua.answer or ''
            saved_answers[str(ua.question_id)] = {
                'value': '' if ans.upper() == 'IDK' else ans,
                'idk': ans.upper() == 'IDK',
                'time_spent': int(ua.time_spent or 0),
            }

    return render_template(student_template('quiz.html'),
                         lesson=lesson,
                         questions=questions,
                         exam_files=exam_files,
                         explanation_files=explanation_files,
                         form=form,
                         saved_answers=saved_answers,
                         saved_time_spent=saved_time_spent,
                         has_draft=bool(draft_quiz))

def _homework_image_maps(lesson_id):
    """按题号取试题图、解析图 URL。"""
    exam_by_page = {
        f.page_number: f.path
        for f in ExamFile.query.filter_by(lesson_id=lesson_id).all()
        if f.path
    }
    expl_by_page = {
        f.page_number: f.path
        for f in ExplanationFile.query.filter_by(lesson_id=lesson_id).all()
        if f.path
    }
    return exam_by_page, expl_by_page


def _grade_homework_question(question, user_answer, exam_by_page=None, expl_by_page=None):
    """
    作业单题判分：先规则，规则判错或解答题时用 GPT（对照标准答案 + 试题/解析图）。
    空答/IDK 返回 False。
    """
    from ai_grading import maybe_upgrade_with_ai, ai_grading_available, fill_answers_match

    ans = (user_answer or '').strip()
    if not ans or ans.upper() == 'IDK':
        return False

    exam_by_page = exam_by_page or {}
    expl_by_page = expl_by_page or {}
    qnum = question.question_number
    image_urls = [u for u in (exam_by_page.get(qnum), expl_by_page.get(qnum)) if u]
    solution_text = getattr(question, 'explanation', None) or ''
    stem = question.content or ''
    key = question.answer or ''

    if question.type == 'proof':
        if ai_grading_available():
            ok = maybe_upgrade_with_ai(
                None,
                student_answer=ans,
                correct_answer=key,
                solution=solution_text,
                stem=stem,
                question_type='proof',
                image_urls=image_urls,
                force=True,
            )
            return True if ok is None else bool(ok)
        return True

    if question.type == 'choice':
        is_correct = ans.upper() == key.upper()
    else:
        is_correct = fill_answers_match(ans, key)

    if is_correct:
        return True

    upgraded = maybe_upgrade_with_ai(
        False,
        student_answer=ans,
        correct_answer=key,
        solution=solution_text,
        stem=stem,
        question_type=question.type or 'fill',
        image_urls=image_urls,
    )
    return bool(upgraded) if upgraded is not None else False


def _auto_upgrade_fill_grades(quiz_histories):
    """
    打开记录时自动纠正：用当前填空规则把误判为错的题改成对（只升不降）。
    例如 13 与 13km。不调用 GPT，不点按钮。
    """
    from ai_grading import fill_answers_match

    if not quiz_histories:
        return 0
    if not isinstance(quiz_histories, (list, tuple)):
        quiz_histories = [quiz_histories]

    changed = 0
    touched = []
    for qh in quiz_histories:
        if qh is None:
            continue
        answers = UserAnswer.query.filter_by(quiz_history_id=qh.id).all()
        for ua in answers:
            if ua.is_correct:
                continue
            q = ua.question
            if not q or (q.type or 'fill') == 'choice' or q.type == 'proof':
                continue
            raw = (ua.answer or '').strip()
            if not raw or raw.upper() == 'IDK':
                continue
            if fill_answers_match(raw, q.answer or ''):
                ua.is_correct = True
                changed += 1
                touched.append(qh)
        if qh in touched:
            qh.correct_answers = UserAnswer.query.filter_by(
                quiz_history_id=qh.id, is_correct=True
            ).count()
    if changed:
        db.session.commit()
    return changed


@app.route('/student/lesson/<int:lesson_id>/save_progress', methods=['POST'])
@login_required
def save_quiz_progress(lesson_id):
    """自动/手动保存作业草稿，下次可继续作答。"""
    try:
        lesson = Lesson.query.get_or_404(lesson_id)
        user_class = Class.query.get(current_user.class_id)
        if user_class not in lesson.classes or not lesson.is_active:
            return jsonify({'success': False, 'message': '无法访问该课程'}), 403

        if _get_completed_quiz(current_user.id, lesson_id):
            return jsonify({'success': False, 'message': '该作业已提交，无法再保存草稿'}), 400

        questions = Question.query.filter_by(lesson_id=lesson_id).order_by(Question.question_number).all()
        if not questions:
            return jsonify({'success': False, 'message': '未找到题目'}), 400

        payload = request.get_json(silent=True) or {}
        try:
            time_spent = int(payload.get('time_spent', request.form.get('time_spent', 0)) or 0)
        except (TypeError, ValueError):
            time_spent = 0
        time_spent = max(0, time_spent)

        answer_map = _collect_homework_answers_payload(questions)
        draft = _get_in_progress_quiz(current_user.id, lesson_id)
        if draft is None:
            draft = QuizHistory(
                user_id=current_user.id,
                lesson_id=lesson_id,
                total_questions=len(questions),
                correct_answers=0,
                time_spent=time_spent,
                completed_at=datetime.now(),
                status='in_progress',
            )
            db.session.add(draft)
            db.session.flush()
        else:
            draft.total_questions = len(questions)
            draft.time_spent = time_spent
            draft.completed_at = datetime.now()

        _upsert_draft_answers(draft, questions, answer_map)
        db.session.commit()

        answered = sum(
            1 for item in answer_map.values()
            if item.get('idk') or (item.get('answer') or '').strip()
        )
        return jsonify({
            'success': True,
            'message': '已保存进度',
            'answered': answered,
            'total': len(questions),
            'time_spent': time_spent,
            'saved_at': draft.completed_at.strftime('%H:%M:%S'),
        })
    except Exception as e:
        db.session.rollback()
        print(f"Error in save_quiz_progress: {str(e)}")
        return jsonify({'success': False, 'message': '保存失败，请稍后重试'}), 500


@app.route('/student/lesson/<int:lesson_id>/submit_quiz', methods=['POST'])
@login_required
def submit_quiz(lesson_id):
    try:
        # 检查是否已经完成过这个课程的答题（只允许一次）
        existing_quiz = _get_completed_quiz(current_user.id, lesson_id)

        if existing_quiz:
            flash('你已经完成过这个课程的答题，不能重复提交', 'warning')
            return redirect(url_for('view_history', lesson_id=lesson_id))

        # 获取所有题目
        questions = Question.query.filter_by(lesson_id=lesson_id).order_by(Question.question_number).all()
        if not questions:
            flash('未找到题目', 'error')
            return redirect(url_for('student_dashboard'))

        # 获取答题用时
        time_spent = int(request.form.get('time_spent', 0))

        # 复用草稿记录，或新建正式记录
        quiz_history = _get_in_progress_quiz(current_user.id, lesson_id)
        if quiz_history is None:
            quiz_history = QuizHistory(
                user_id=current_user.id,
                lesson_id=lesson_id,
                total_questions=len(questions),
                correct_answers=0,
                time_spent=time_spent,
                completed_at=datetime.now(),
                status='completed',
            )
            db.session.add(quiz_history)
            db.session.flush()
        else:
            quiz_history.total_questions = len(questions)
            quiz_history.time_spent = time_spent
            quiz_history.completed_at = datetime.now()
            quiz_history.status = 'completed'
            UserAnswer.query.filter_by(quiz_history_id=quiz_history.id).delete()
            db.session.flush()

        correct_count = 0
        exam_by_page, expl_by_page = _homework_image_maps(lesson_id)
        answer_map = _collect_homework_answers_payload(questions)

        # 处理每个题目的答案
        for question in questions:
            item = answer_map.get(question.id) or {'answer': '', 'idk': False, 'time_spent': 0}
            idk_answer = bool(item.get('idk'))
            user_answer = (item.get('answer') or '').strip()
            q_time = _parse_question_time_spent(item.get('time_spent'))
            if idk_answer:
                user_answer = 'IDK'

            # 如果选择了"不会做"或没有提交答案，标记为未作答
            if idk_answer or not user_answer or user_answer.upper() == 'IDK':
                answer_record = UserAnswer(
                    user_id=current_user.id,
                    lesson_id=lesson_id,
                    question_id=question.id,
                    quiz_history_id=quiz_history.id,
                    answer='IDK' if idk_answer or (user_answer or '').upper() == 'IDK' else '',
                    is_correct=False,
                    time_spent=q_time,
                )
                db.session.add(answer_record)
                continue

            is_correct = _grade_homework_question(
                question, user_answer, exam_by_page, expl_by_page
            )

            # 创建用户答案记录
            answer_record = UserAnswer(
                user_id=current_user.id,
                lesson_id=lesson_id,
                question_id=question.id,
                quiz_history_id=quiz_history.id,
                answer=user_answer,
                is_correct=is_correct,
                time_spent=q_time,
            )
            db.session.add(answer_record)

            if is_correct:
                correct_count += 1

        # 更新答题历史的正确题目数
        quiz_history.correct_answers = correct_count
        quiz_history.status = 'completed'

        # 计算正确率
        correct_rate = (correct_count / len(questions)) * 100

        reached = record_homework_badge(current_user, correct_rate)
        if reached is not None:
            info = current_user.badge_info
            flash(f'恭喜！你已经升级到 {info["display_name"]} {info["icon"]}', 'success')

        db.session.commit()

        flash('答题完成！', 'success')
        return redirect(url_for('view_history', lesson_id=lesson_id))

    except Exception as e:
        db.session.rollback()
        print(f"Error in submit_quiz: {str(e)}")
        flash('提交答案时出错', 'error')
        return redirect(url_for('student_dashboard'))

@app.route('/admin/question/<int:lesson_id>/add', methods=['POST'])
@admin_required
def add_question(lesson_id):
    content = request.form.get('content')
    answer = request.form.get('answer')
    explanation = request.form.get('explanation')
    
    if not content or not answer:
        flash('题目内容和正确答案不能为空')
        return redirect(url_for('manage_questions', lesson_id=lesson_id))
    
    if answer not in ['A', 'B', 'C', 'D']:
        flash('正确答案必须是A、B、C或D')
        return redirect(url_for('manage_questions', lesson_id=lesson_id))
    
    new_question = Question(
        content=content,
        answer=answer,
        explanation=explanation,
        lesson_id=lesson_id
    )
    db.session.add(new_question)
    db.session.commit()
    
    flash('题目添加成功')
    return redirect(url_for('manage_questions', lesson_id=lesson_id))

@app.route('/admin/question/<int:question_id>/edit', methods=['POST'])
@admin_required
def edit_question(question_id):
    question = Question.query.get_or_404(question_id)
    
    # 获取表单数据
    content = request.form.get('content')
    answer = request.form.get('answer')
    explanation = request.form.get('explanation')
    
    if not content or not answer:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': '题目内容和答案不能为空'})
        flash('题目内容和答案不能为空')
        return redirect(url_for('manage_questions', lesson_id=question.lesson_id))
    
    # 验证答案格式
    if question.type == 'choice' and answer not in ['A', 'B', 'C', 'D']:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': '选择题答案必须是A、B、C或D'})
        flash('选择题答案必须是A、B、C或D')
        return redirect(url_for('manage_questions', lesson_id=question.lesson_id))
    
    try:
        question.content = content
        question.answer = answer
        question.explanation = explanation
        db.session.commit()
        
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': True, 'msg': '题目更新成功'})
        flash('题目更新成功')
    except Exception as e:
        db.session.rollback()
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': f'更新失败：{str(e)}'})
        flash(f'更新失败：{str(e)}')
    
    return redirect(url_for('manage_questions', lesson_id=question.lesson_id))

@app.route('/admin/question/<int:question_id>/delete', methods=['POST'])
@admin_required
def delete_question(question_id):
    question = Question.query.get_or_404(question_id)
    lesson_id = question.lesson_id
    db.session.delete(question)
    db.session.commit()
    
    flash('题目删除成功')
    return redirect(url_for('manage_questions', lesson_id=lesson_id))

@app.route('/admin/question/<int:lesson_id>/import', methods=['POST'])
@admin_required
def import_questions(lesson_id):
    if 'file' not in request.files:
        flash('没有选择文件', 'error')
        return redirect(url_for('manage_questions', lesson_id=lesson_id))
    
    file = request.files['file']
    if file.filename == '':
        flash('没有选择文件', 'error')
        return redirect(url_for('manage_questions', lesson_id=lesson_id))
    
    if not file.filename.endswith(tuple(ALLOWED_EXCEL_EXTENSIONS)):
        flash('只支持Excel文件（.xlsx或.xls）', 'error')
        return redirect(url_for('manage_questions', lesson_id=lesson_id))
    
    try:
        df = pd.read_excel(file)
        success_count = 0
        error_count = 0
        
        for _, row in df.iterrows():
            try:
                if pd.notna(row[0]) and pd.notna(row[1]):  # 确保题号和答案不为空
                    question_number = int(row[0])
                    answer = str(row[1]).strip().upper()
                    content = str(row[2]) if len(row) > 2 and pd.notna(row[2]) else "题目内容待补充"
                    explanation = str(row[3]) if len(row) > 3 and pd.notna(row[3]) else None
                    
                    # 根据答案判断题目类型
                    question_type = 'choice' if answer in ['A', 'B', 'C', 'D'] else 'fill'
                    
                    # 查找是否已存在该题号的题目
                    question = Question.query.filter_by(
                        lesson_id=lesson_id,
                        question_number=question_number
                    ).first()
                    
                    if question:
                        # 更新现有题目
                        question.type = question_type
                        question.answer = answer
                        question.content = content
                        question.explanation = explanation
                    else:
                        # 创建新题目
                        question = Question(
                            lesson_id=lesson_id,
                            question_number=question_number,
                            type=question_type,
                            answer=answer,
                            content=content,
                            explanation=explanation
                        )
                        db.session.add(question)
                    
                    success_count += 1
            except Exception as e:
                error_count += 1
                print(f"导入题目时出错: {str(e)}")
                continue
        
        db.session.commit()
        flash_message = f'成功导入{success_count}道题目'
        if error_count > 0:
            flash_message += f'，{error_count}道题目导入失败'
        flash(flash_message, 'success' if error_count == 0 else 'warning')
    except Exception as e:
        flash(f'导入失败：{str(e)}', 'error')
    
    return redirect(url_for('manage_questions', lesson_id=lesson_id))

@app.route('/student/lesson/<int:lesson_id>/history')
@login_required
def view_history(lesson_id):
    from flask_login import current_user
    user_id = request.args.get('user_id', type=int)
    # 如果是管理员且传了user_id参数，则查指定学生，否则查当前用户
    is_admin_view = hasattr(current_user, 'is_admin') and current_user.is_admin and user_id
    if hasattr(current_user, 'is_admin') and current_user.is_admin and user_id:
        target_user_id = user_id
    else:
        target_user_id = current_user.id

    lesson = Lesson.query.get_or_404(lesson_id)
    quiz_history = (
        QuizHistory.query.filter_by(
            user_id=target_user_id,
            lesson_id=lesson_id
        )
        .filter(_quiz_completed_filter())
        .order_by(QuizHistory.completed_at.desc())
        .all()
    )
    if quiz_history:
        latest_quiz = quiz_history[0]
        _auto_upgrade_fill_grades(quiz_history)
        # 固定按题号顺序返回，避免管理员改对/改错后页面重新加载出现题目顺序抖动
        latest_answers = (
            UserAnswer.query.filter_by(quiz_history_id=latest_quiz.id)
            .join(Question, Question.id == UserAnswer.question_id)
            .order_by(Question.question_number.asc())
            .all()
        )
        latest_questions = [answer.question for answer in latest_answers]
        exam_files = ExamFile.query.filter_by(lesson_id=lesson_id).order_by(ExamFile.page_number).all()
        explanation_files = ExplanationFile.query.filter_by(lesson_id=lesson_id).order_by(ExplanationFile.page_number).all()
        return render_template(student_template('quiz_history.html'),
                             lesson=lesson,
                             quiz_history=quiz_history,
                             latest_questions=latest_questions,
                             latest_answers=latest_answers,
                             exam_files=exam_files,
                             explanation_files=explanation_files,
                             is_admin_view=is_admin_view)
    else:
        if not lesson.is_active:
            flash('该课程当前未激活，且您没有历史答题记录。', 'warning')
            return redirect(url_for('student_dashboard'))
        flash('还没有答题记录', 'info')
        return render_template(student_template('quiz_history.html'), lesson=lesson, quiz_history=None, is_admin_view=is_admin_view)

@app.route('/student/quiz/detail/<int:history_id>')
@login_required
def quiz_detail(history_id):
    user = current_user
    quiz_history = QuizHistory.query.get_or_404(history_id)
    
    # 验证历史记录是否属于当前用户
    if quiz_history.user_id != user.id:
        flash('无权访问该记录')
        return redirect(url_for('student_dashboard'))

    _auto_upgrade_fill_grades(quiz_history)
    
    # 获取该次答题的所有答案
    user_answers = UserAnswer.query.filter_by(
        user_id=user.id,
        lesson_id=quiz_history.lesson_id,
        created_at=quiz_history.completed_at
    ).order_by(UserAnswer.question_id).all()
    
    # 获取所有问题
    questions = Question.query.filter_by(
        lesson_id=quiz_history.lesson_id
    ).order_by(Question.question_number).all()
    
    # 获取试卷文件
    exam_files = ExamFile.query.filter_by(
        lesson_id=quiz_history.lesson_id
    ).order_by(ExamFile.page_number).all()
    
    # 获取解析文件
    explanation_files = ExplanationFile.query.filter_by(
        lesson_id=quiz_history.lesson_id
    ).order_by(ExplanationFile.page_number).all()
    
    # 创建问题和答案的映射（使用提交时写入的判分结果，含 GPT 判分）
    question_answers = {}
    for answer in user_answers:
        question = Question.query.get(answer.question_id)
        if question:
            question_answers[question] = {
                'selected_answer': answer.answer,
                'is_correct': answer.is_correct
            }
    
    return render_template('student/detail.html',
                         quiz_history=quiz_history,
                         question_answers=question_answers,
                         exam_files=exam_files,
                         explanation_files=explanation_files)

def allowed_file(filename, allowed_extensions):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_extensions

# 文件处理函数
def save_uploaded_file(file, allowed_extensions):
    if file and file.filename != '' and allowed_file(file.filename, allowed_extensions):
        # 确保上传目录存在
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
        # 生成安全的文件名
        filename = secure_filename(file.filename)
        # 添加时间戳避免文件名冲突
        filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{filename}"
        # 保存文件
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        return filename
    return None

# 试卷管理相关路由
@app.route('/admin/lesson/<int:lesson_id>/manage_exam')
@admin_required
def manage_exam(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    exam_files = ExamFile.query.filter_by(lesson_id=lesson_id).all()
    questions = Question.query.filter_by(lesson_id=lesson_id).all()
    explanation_files = ExplanationFile.query.filter_by(lesson_id=lesson_id).all()
    return render_template('admin/manage_exam.html', 
                         lesson=lesson, 
                         exam_files=exam_files,
                         questions=questions,
                         explanation_files=explanation_files)

@app.route('/admin/lesson/<int:lesson_id>/question_stats')
@admin_required
def question_stats(lesson_id):
    """题目得分率统计页面"""
    lesson = Lesson.query.get_or_404(lesson_id)
    questions = Question.query.filter_by(lesson_id=lesson_id).order_by(Question.question_number).all()
    
    quiz_histories = (
        QuizHistory.query.filter_by(lesson_id=lesson_id)
        .filter(_quiz_completed_filter())
        .all()
    )
    _auto_upgrade_fill_grades(quiz_histories)
    completed_history_ids = {qh.id for qh in quiz_histories}
    
    # 统计每道题的得分率
    question_stats = []
    for question in questions:
        # 获取这道题的所有答题记录（仅已提交）
        user_answers = [
            ua for ua in UserAnswer.query.filter_by(
                lesson_id=lesson_id,
                question_id=question.id
            ).all()
            if ua.quiz_history_id in completed_history_ids
        ]
        
        total_attempts = len(user_answers)
        correct_attempts = len([ua for ua in user_answers if ua.is_correct])
        
        # 计算得分率
        success_rate = (correct_attempts / total_attempts * 100) if total_attempts > 0 else 0
        
        question_stats.append({
            'question_number': question.question_number,
            'type': question.type,
            'total_attempts': total_attempts,
            'correct_attempts': correct_attempts,
            'success_rate': round(success_rate, 2),
            'answer': question.answer
        })
    
    return render_template('admin/question_stats.html', 
                         lesson=lesson, 
                         question_stats=question_stats)

@app.route('/admin/lesson/<int:lesson_id>/question_stats_data')
@admin_required
def question_stats_data(lesson_id):
    """返回题目得分率数据的JSON接口"""
    lesson = Lesson.query.get_or_404(lesson_id)
    questions = Question.query.filter_by(lesson_id=lesson_id).order_by(Question.question_number).all()
    completed_history_ids = {
        qh.id
        for qh in QuizHistory.query.filter_by(lesson_id=lesson_id).filter(_quiz_completed_filter()).all()
    }
    
    # 统计每道题的得分率（仅已提交）
    question_stats = []
    for question in questions:
        # 获取这道题的所有答题记录
        user_answers = [
            ua for ua in UserAnswer.query.filter_by(
                lesson_id=lesson_id,
                question_id=question.id
            ).all()
            if ua.quiz_history_id in completed_history_ids
        ]
        
        total_attempts = len(user_answers)
        correct_attempts = len([ua for ua in user_answers if ua.is_correct])
        
        # 计算得分率
        success_rate = (correct_attempts / total_attempts * 100) if total_attempts > 0 else 0
        
        question_stats.append({
            'question_number': question.question_number,
            'type': question.type,
            'total_attempts': total_attempts,
            'correct_attempts': correct_attempts,
            'success_rate': round(success_rate, 2),
            'answer': question.answer
        })
    
    return jsonify(question_stats)

def upload_to_cloudinary(file_data, resource_type='image'):
    """上传文件到 Cloudinary 并返回 URL（无 print，避免 Windows 控制台编码错误）"""
    try:
        if isinstance(file_data, str) and file_data.startswith('data:image'):
            result = cloudinary.uploader.upload(
                file_data,
                resource_type=resource_type
            )
        else:
            result = cloudinary.uploader.upload(
                file_data,
                resource_type=resource_type
            )
        if 'secure_url' in result:
            return result['secure_url']
        return None
    except Exception:
        return None

@app.route('/admin/lesson/<int:lesson_id>/upload_exam_files', methods=['POST'])
@admin_required
def upload_exam_files(lesson_id):
    try:
        lesson = Lesson.query.get_or_404(lesson_id)
        if 'files[]' not in request.files:
            flash('没有选择文件', 'error')
            return redirect(url_for('manage_questions', lesson_id=lesson_id))
        
        files = request.files.getlist('files[]')
        print(f"收到{len(files)}个文件上传请求")
        
        # 获取当前最大页码
        max_page = db.session.query(func.max(ExamFile.page_number)).filter_by(lesson_id=lesson_id).scalar() or 0
        
        success_count = 0
        for file in files:
            if file and allowed_file(file.filename, ALLOWED_PDF_EXTENSIONS.union(ALLOWED_IMAGE_EXTENSIONS)):
                try:
                    # 生成安全的文件名
                    original_filename = secure_filename(file.filename)
                    filename = f"{lesson_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{original_filename}"
                    
                    # 上传到 Cloudinary
                    cloudinary_url = upload_to_cloudinary(file)
                    if not cloudinary_url:
                        raise Exception("Cloudinary 上传失败")
                    
                    # 创建试卷文件记录
                    exam_file = ExamFile(
                        filename=filename,
                        path=cloudinary_url,  # 使用 Cloudinary URL
                        lesson_id=lesson_id,
                        page_number=max_page + 1 + success_count
                    )
                    db.session.add(exam_file)
                    success_count += 1
                    
                except Exception as e:
                    print(f"上传失败: {str(e)}")
                    flash(f'文件 {file.filename} 上传失败：{str(e)}', 'error')
                    continue
        
        if success_count > 0:
            try:
                db.session.commit()
                flash(f'成功上传{success_count}个文件', 'success')
            except Exception as e:
                db.session.rollback()
                print(f"保存到数据库失败: {str(e)}")
                flash('保存文件记录失败，请重试', 'error')
        
        return redirect(url_for('manage_questions', lesson_id=lesson_id))
        
    except Exception as e:
        print(f"文件上传过程出错: {str(e)}")
        flash('文件上传过程出错，请重试', 'error')
        return redirect(url_for('manage_questions', lesson_id=lesson_id))

@app.route('/admin/exam_file/<int:file_id>/delete', methods=['POST'])
@admin_required
def delete_exam_file(file_id):
    exam_file = ExamFile.query.get_or_404(file_id)
    lesson_id = exam_file.lesson_id
    
    try:
        # 构建完整的文件路径
        file_path = os.path.join('static', exam_file.path)
        if os.path.exists(file_path):
            os.remove(file_path)
        
        # 删除数据库记录
        db.session.delete(exam_file)
        db.session.commit()
        flash('文件删除成功', 'success')
    except Exception as e:
        print(f"删除文件失败: {str(e)}")
        flash('文件删除失败', 'error')
        
    return redirect(url_for('manage_questions', lesson_id=lesson_id))

@app.route('/admin/lesson/<int:lesson_id>/import_answers', methods=['POST'])
@admin_required
def import_answers(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    if 'file' not in request.files:
        flash('没有选择文件', 'error')
        return redirect(url_for('manage_exam', lesson_id=lesson_id))
    
    file = request.files['file']
    if file and file.filename.endswith('.xlsx'):
        try:
            df = pd.read_excel(file)
            for _, row in df.iterrows():
                question = Question(
                    lesson_id=lesson_id,
                    question_text=row['题目'],
                    correct_answer=row['答案'],
                    points=row['分值']
                )
                db.session.add(question)
            db.session.commit()
            flash('答案导入成功', 'success')
        except Exception as e:
            db.session.rollback()
            flash('答案导入失败', 'error')
    else:
        flash('请上传Excel文件', 'error')
        
    return redirect(url_for('manage_exam', lesson_id=lesson_id))

@app.route('/admin/lesson/<int:lesson_id>/upload_explanation_files', methods=['POST'])
@admin_required
def upload_explanation_files(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    if 'files[]' not in request.files:
        flash('没有选择文件', 'error')
        return redirect(url_for('manage_questions', lesson_id=lesson_id))
    
    files = request.files.getlist('files[]')
    print(f"收到{len(files)}个解析文件上传请求")
    
    # 获取当前最大页码
    max_page = db.session.query(func.max(ExplanationFile.page_number)).filter_by(lesson_id=lesson_id).scalar() or 0
    
    success_count = 0
    try:
        for file in files:
            if file and allowed_file(file.filename, ALLOWED_PDF_EXTENSIONS):
                try:
                    # 生成安全的文件名
                    original_filename = secure_filename(file.filename)
                    filename = f"{lesson_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{original_filename}"
                    
                    # 上传到 Cloudinary
                    cloudinary_url = upload_to_cloudinary(file)
                    if not cloudinary_url:
                        raise Exception("Cloudinary 上传失败")
                    
                    # 创建解析文件记录
                    explanation_file = ExplanationFile(
                        filename=filename,
                        path=cloudinary_url,  # 使用 Cloudinary URL
                        lesson_id=lesson_id,
                        page_number=max_page + 1 + success_count
                    )
                    db.session.add(explanation_file)
                    success_count += 1
                    
                except Exception as e:
                    print(f"上传解析文件失败: {str(e)}")
                    flash(f'文件 {file.filename} 上传失败：{str(e)}', 'error')
                    continue
        
        if success_count > 0:
            try:
                db.session.commit()
                flash(f'成功上传{success_count}个解析文件', 'success')
            except Exception as e:
                db.session.rollback()
                print(f"保存到数据库失败: {str(e)}")
                flash('保存文件记录失败，请重试', 'error')
    except Exception as e:
        print(f"文件上传过程出错: {str(e)}")
        flash('文件上传过程出错，请重试', 'error')
    
    return redirect(url_for('manage_questions', lesson_id=lesson_id))

@app.route('/admin/explanation_file/<int:file_id>/delete', methods=['POST'])
@admin_required
def delete_explanation_file(file_id):
    explanation_file = ExplanationFile.query.get_or_404(file_id)
    lesson_id = explanation_file.lesson_id
    
    try:
        # 构建完整的文件路径
        file_path = os.path.join('static', explanation_file.path)
        if os.path.exists(file_path):
            os.remove(file_path)
            
        # 删除数据库记录
        db.session.delete(explanation_file)
        db.session.commit()
        flash('解析文件删除成功', 'success')
    except Exception as e:
        print(f"删除文件失败: {str(e)}")
        flash('解析文件删除失败', 'error')
        
    return redirect(url_for('manage_questions', lesson_id=lesson_id))

@app.route('/uploads/<path:filename>')
def serve_upload(filename):
    """上传文件服务"""
    try:
        # 构建可能的文件路径
        paths_to_try = [
            os.path.join(app.static_folder, 'uploads', filename),  # 标准路径
            os.path.join(app.static_folder, filename),  # 完整路径
            os.path.join('uploads', filename),  # 相对路径
            filename  # 原始路径
        ]
        
        # 尝试所有可能的路径
        for path in paths_to_try:
            print(f"尝试访问路径: {path}")  # 添加调试日志
            if os.path.exists(path):
                dir_path = os.path.dirname(path)
                base_name = os.path.basename(path)
                print(f"找到文件: {path}")  # 添加调试日志
                return send_from_directory(dir_path, base_name)
        
        # 如果所有路径都不存在，记录错误并返回404
        print(f"文件不存在，尝试过以下路径: {paths_to_try}")
        return f"文件不存在，尝试过以下路径: {paths_to_try}", 404
        
    except Exception as e:
        print(f"访问文件出错: {str(e)}")
        return f"访问文件出错: {str(e)}", 500

@app.route('/static/<path:filename>')
def serve_static(filename):
    """处理静态文件请求"""
    # 如果是完整的URL（包括错误格式的URL），提取实际的URL并重定向
    if 'https://' in filename or 'http://' in filename:
        # 处理错误格式的URL（包含/static/前缀的情况）
        if filename.startswith('https://') or filename.startswith('http://'):
            actual_url = filename
        else:
            # 从路径中提取实际的URL
            actual_url = filename[filename.find('http'):]
        return redirect(actual_url)
        
    try:
        return send_from_directory(app.static_folder, filename)
    except Exception as e:
        print(f"静态文件访问错误: {str(e)}")
        abort(404)

@app.route('/admin/lesson/<int:lesson_id>/add_questions', methods=['POST'])
@admin_required
def add_questions(lesson_id):
    try:
        print("开始添加题目...")  # 调试日志
        
        # 验证CSRF令牌
        if not request.form.get('csrf_token'):
            raise ValueError('CSRF验证失败')
            
        # 获取所有答案
        answers = request.form.getlist('answers[]')
        print(f"收到的答案数量: {len(answers)}")  # 调试日志
        
        if not answers:
            flash('没有收到答案数据', 'error')
            return redirect(url_for('manage_questions', lesson_id=lesson_id))
        
        # 开启数据库事务
        success_count = 0
        error_messages = []
        
        # 获取当前课程的最大题号
        max_number = db.session.query(func.max(Question.question_number))\
            .filter_by(lesson_id=lesson_id)\
            .scalar() or 0
        
        print(f"当前最大题号: {max_number}")  # 调试日志
        
        # 批量添加新题目
        for i, answer in enumerate(answers, 1):
            try:
                question_number = max_number + i
                answer = answer.strip().upper() if answer else ''  # 转换为大写并去除空白
                print(f"处理第{question_number}题答案: {answer}")  # 调试日志
                
                # 根据答案判断题目类型
                if not answer:  # 空答案表示证明题
                    question_type = 'proof'
                    answer = '证明题'
                elif answer in ['A', 'B', 'C', 'D', 'E']:  # ABCDE表示选择题
                    question_type = 'choice'
                else:  # 其他情况为填空题
                    question_type = 'fill'
                
                print(f"题目类型: {question_type}")  # 调试日志
                
                # 检查题号是否已存在
                existing_question = Question.query.filter_by(
                    lesson_id=lesson_id,
                    question_number=question_number
                ).first()
                
                if existing_question:
                    error_messages.append(f"第{question_number}题已存在")
                    continue
                
                # 创建新题目
                question = Question(
                    lesson_id=lesson_id,
                    question_number=question_number,
                    type=question_type,
                    answer=answer,
                    content=f"第{question_number}题"  # 添加默认内容
                )
                db.session.add(question)
                success_count += 1
                print(f"成功添加题目，题号: {question_number}")  # 调试日志
                
            except Exception as e:
                error_messages.append(f"第{question_number}题添加失败: {str(e)}")
                print(f"添加题目失败: {str(e)}")  # 调试日志
                continue
        
        if success_count > 0:
            try:
                db.session.commit()
                flash(f'成功添加{success_count}道题目', 'success')
                if error_messages:
                    flash('部分题目添加失败：' + '; '.join(error_messages), 'warning')
            except Exception as e:
                db.session.rollback()
                flash(f'保存题目失败：{str(e)}', 'error')
                print(f"保存到数据库失败: {str(e)}")  # 调试日志
        else:
            flash('所有题目添加失败：' + '; '.join(error_messages), 'error')
        
    except Exception as e:
        db.session.rollback()
        print(f"系统错误: {str(e)}")  # 调试日志
        flash(f'添加题目失败：系统错误 - {str(e)}', 'error')
    
    return redirect(url_for('manage_questions', lesson_id=lesson_id))

@app.route('/admin/lesson/<int:lesson_id>/upload_individual_exam_files', methods=['POST'])
@admin_required
def upload_individual_exam_files(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    
    try:
        # 获取Base64图片数据
        image_data = request.form.get('file')
        if not image_data or not image_data.startswith('data:image'):
            flash('无效的图片数据', 'error')
            return redirect(url_for('manage_questions', lesson_id=lesson_id))
        
        # 获取当前最大页码
        max_page = db.session.query(func.max(ExamFile.page_number)).filter_by(lesson_id=lesson_id).scalar() or 0
        
        # 生成文件名
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        random_suffix = random.randint(1000, 9999)
        filename = f"{lesson_id}_{timestamp}_{random_suffix}.png"
        
        # 上传到 Cloudinary
        cloudinary_url = upload_to_cloudinary(image_data)
        if not cloudinary_url:
            raise Exception("Cloudinary 上传失败")
        
        # 创建试卷文件记录
        exam_file = ExamFile(
            filename=filename,
            path=cloudinary_url,  # 使用 Cloudinary URL
            lesson_id=lesson_id,
            page_number=max_page + 1
        )
        db.session.add(exam_file)
        db.session.commit()
        
        flash('试题上传成功', 'success')
        
    except Exception as e:
        db.session.rollback()
        print(f"上传失败: {str(e)}")
        flash(f'图片上传失败：{str(e)}', 'error')
    
    return redirect(url_for('manage_questions', lesson_id=lesson_id))

@app.route('/admin/lesson/<int:lesson_id>/upload_individual_explanation_files', methods=['POST'])
@admin_required
def upload_individual_explanation_files(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    
    try:
        # 获取Base64图片数据
        image_data = request.form.get('file')
        if not image_data or not image_data.startswith('data:image'):
            flash('无效的图片数据', 'error')
            return redirect(url_for('manage_questions', lesson_id=lesson_id))
        
        # 获取当前最大页码
        max_page = db.session.query(func.max(ExplanationFile.page_number)).filter_by(lesson_id=lesson_id).scalar() or 0
        
        # 生成文件名
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        random_suffix = random.randint(1000, 9999)
        filename = f"{lesson_id}_{timestamp}_{random_suffix}.png"
        
        # 上传到 Cloudinary
        cloudinary_url = upload_to_cloudinary(image_data)
        if not cloudinary_url:
            raise Exception("Cloudinary 上传失败")
        
        # 创建解析文件记录
        explanation_file = ExplanationFile(
            filename=filename,
            path=cloudinary_url,  # 使用 Cloudinary URL
            lesson_id=lesson_id,
            page_number=max_page + 1
        )
        db.session.add(explanation_file)
        db.session.commit()
        
        flash('解析上传成功', 'success')
        
    except Exception as e:
        db.session.rollback()
        print(f"上传失败: {str(e)}")
        flash(f'图片上传失败：{str(e)}', 'error')
    
    return redirect(url_for('manage_questions', lesson_id=lesson_id))

@app.route('/admin/lesson/<int:lesson_id>/upload_batch_exam_files', methods=['POST'])
@admin_required
def upload_batch_exam_files(lesson_id):
    """批量上传试题图片，避免并发导致的page_number重复问题"""
    lesson = Lesson.query.get_or_404(lesson_id)
    
    try:
        # 获取所有Base64图片数据
        image_files = request.form.getlist('files[]')
        if not image_files:
            return jsonify({'success': False, 'message': '没有接收到图片数据'}), 400
        
        # 获取当前最大页码（只查询一次）
        max_page = db.session.query(func.max(ExamFile.page_number)).filter_by(lesson_id=lesson_id).scalar() or 0
        
        success_count = 0
        failed_count = 0
        
        # 按顺序处理所有图片
        for index, image_data in enumerate(image_files):
            try:
                if not image_data or not image_data.startswith('data:image'):
                    print(f"跳过无效的图片数据，索引: {index}")
                    failed_count += 1
                    continue
                
                # 生成文件名
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
                random_suffix = random.randint(1000, 9999)
                filename = f"{lesson_id}_{timestamp}_{random_suffix}.png"
                
                # 上传到 Cloudinary
                cloudinary_url = upload_to_cloudinary(image_data)
                if not cloudinary_url:
                    print(f"Cloudinary 上传失败，索引: {index}")
                    failed_count += 1
                    continue
                
                # 创建试卷文件记录，使用递增的页码
                exam_file = ExamFile(
                    filename=filename,
                    path=cloudinary_url,
                    lesson_id=lesson_id,
                    page_number=max_page + index + 1  # 确保页码连续且唯一
                )
                db.session.add(exam_file)
                success_count += 1
                
            except Exception as e:
                print(f"处理图片失败，索引 {index}: {str(e)}")
                failed_count += 1
                continue
        
        # 一次性提交所有成功的记录
        if success_count > 0:
            db.session.commit()
            print(f"批量上传成功: {success_count} 张图片")
        
        if failed_count > 0:
            print(f"部分上传失败: {failed_count} 张图片")
        
        return jsonify({
            'success': True,
            'message': f'成功上传 {success_count} 张图片' + (f'，{failed_count} 张失败' if failed_count > 0 else ''),
            'success_count': success_count,
            'failed_count': failed_count
        })
        
    except Exception as e:
        db.session.rollback()
        print(f"批量上传失败: {str(e)}")
        return jsonify({'success': False, 'message': f'上传失败：{str(e)}'}), 500

@app.route('/admin/lesson/<int:lesson_id>/upload_batch_explanation_files', methods=['POST'])
@admin_required
def upload_batch_explanation_files(lesson_id):
    """批量上传解析图片，避免并发导致的page_number重复问题"""
    lesson = Lesson.query.get_or_404(lesson_id)
    
    try:
        # 获取所有Base64图片数据
        image_files = request.form.getlist('files[]')
        if not image_files:
            return jsonify({'success': False, 'message': '没有接收到图片数据'}), 400
        
        # 获取当前最大页码（只查询一次）
        max_page = db.session.query(func.max(ExplanationFile.page_number)).filter_by(lesson_id=lesson_id).scalar() or 0
        
        success_count = 0
        failed_count = 0
        
        # 按顺序处理所有图片
        for index, image_data in enumerate(image_files):
            try:
                if not image_data or not image_data.startswith('data:image'):
                    print(f"跳过无效的图片数据，索引: {index}")
                    failed_count += 1
                    continue
                
                # 生成文件名
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
                random_suffix = random.randint(1000, 9999)
                filename = f"{lesson_id}_{timestamp}_{random_suffix}.png"
                
                # 上传到 Cloudinary
                cloudinary_url = upload_to_cloudinary(image_data)
                if not cloudinary_url:
                    print(f"Cloudinary 上传失败，索引: {index}")
                    failed_count += 1
                    continue
                
                # 创建解析文件记录，使用递增的页码
                explanation_file = ExplanationFile(
                    filename=filename,
                    path=cloudinary_url,
                    lesson_id=lesson_id,
                    page_number=max_page + index + 1  # 确保页码连续且唯一
                )
                db.session.add(explanation_file)
                success_count += 1
                
            except Exception as e:
                print(f"处理图片失败，索引 {index}: {str(e)}")
                failed_count += 1
                continue
        
        # 一次性提交所有成功的记录
        if success_count > 0:
            db.session.commit()
            print(f"批量上传成功: {success_count} 张图片")
        
        if failed_count > 0:
            print(f"部分上传失败: {failed_count} 张图片")
        
        return jsonify({
            'success': True,
            'message': f'成功上传 {success_count} 张图片' + (f'，{failed_count} 张失败' if failed_count > 0 else ''),
            'success_count': success_count,
            'failed_count': failed_count
        })
        
    except Exception as e:
        db.session.rollback()
        print(f"批量上传失败: {str(e)}")
        return jsonify({'success': False, 'message': f'上传失败：{str(e)}'}), 500


FILE_UPLOAD_IMAGE_EXTS = {'png', 'jpg', 'jpeg', 'webp', 'gif'}
FILE_UPLOAD_IMAGE_MIMES = {'image/png', 'image/jpeg', 'image/jpg', 'image/webp', 'image/gif'}
FILE_UPLOAD_MAX_BYTES = 10 * 1024 * 1024


def _admin_api_guard():
    """新增上传接口的管理员校验：未登录或非管理员直接拒绝。"""
    if not current_user.is_authenticated:
        return jsonify({'success': False, 'message': '请先登录'}), 401
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': '需要管理员权限'}), 403
    return None


def _natural_filename_key(filename):
    name = os.path.basename(filename or '')
    parts = re.split(r'(\d+)', name)
    key = []
    for part in parts:
        if part.isdigit():
            key.append((0, int(part)))
        else:
            key.append((1, part.lower()))
    return key


def _filename_question_number(filename):
    base = os.path.splitext(os.path.basename(filename or ''))[0]
    nums = re.findall(r'\d+', base)
    if not nums:
        return None
    try:
        number = int(nums[-1])
    except ValueError:
        return None
    return number if number >= 1 else None


def _guess_image_mime(filename, mime):
    mime = (mime or '').lower()
    if mime in FILE_UPLOAD_IMAGE_MIMES:
        return 'image/jpeg' if mime == 'image/jpg' else mime
    ext = filename.rsplit('.', 1)[-1].lower() if filename and '.' in filename else ''
    mapping = {
        'png': 'image/png',
        'jpg': 'image/jpeg',
        'jpeg': 'image/jpeg',
        'webp': 'image/webp',
        'gif': 'image/gif',
    }
    return mapping.get(ext, 'image/png')


def _validate_upload_image(file_storage):
    filename = (file_storage.filename or '').strip()
    if not filename:
        return None, '未选择文件'
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if ext not in FILE_UPLOAD_IMAGE_EXTS:
        return None, f'「{filename}」不是允许的图片类型，仅支持 png/jpg/jpeg/webp/gif'
    stream = file_storage.stream
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(0)
    if size <= 0:
        return None, f'「{filename}」是空文件'
    if size > FILE_UPLOAD_MAX_BYTES:
        return None, f'「{filename}」超过 10MB 上限'
    mime = (file_storage.mimetype or '').lower()
    if mime and mime not in FILE_UPLOAD_IMAGE_MIMES and mime != 'application/octet-stream':
        return None, f'「{filename}」的文件类型无效，仅支持图片'
    return {
        'filename': filename,
        'ext': ext,
        'size': size,
        'mime': _guess_image_mime(filename, mime),
    }, None


def _file_to_paste_data_url(file_storage, mime):
    """把文件转成与粘贴上传相同的 data URL，再走同一套 Cloudinary 保存。"""
    raw = file_storage.read()
    file_storage.stream.seek(0)
    encoded = base64.b64encode(raw).decode('ascii')
    return f'data:{mime};base64,{encoded}'


def _assign_upload_question_numbers(files, explicit_numbers=None):
    if explicit_numbers and len(explicit_numbers) == len(files):
        assigned = []
        for number, file_storage in zip(explicit_numbers, files):
            try:
                question_number = int(number)
            except (TypeError, ValueError):
                question_number = 0
            assigned.append((question_number, file_storage))
        return assigned

    ordered = sorted(files, key=lambda item: _natural_filename_key(item.filename))
    extracted = [_filename_question_number(item.filename) for item in ordered]
    if extracted and all(n is not None for n in extracted) and len(set(extracted)) == len(extracted):
        return list(zip(extracted, ordered))
    return [(index + 1, item) for index, item in enumerate(ordered)]


def _ensure_question_for_image(lesson_id, question_number):
    question = Question.query.filter_by(lesson_id=lesson_id, question_number=question_number).first()
    if question:
        return question
    question = Question(
        lesson_id=lesson_id,
        question_number=question_number,
        type='proof',
        answer='',
        content=f'第{question_number}题',
    )
    db.session.add(question)
    return question


def _upsert_exam_file(lesson_id, page_number, filename, cloudinary_url):
    exam_file = ExamFile.query.filter_by(lesson_id=lesson_id, page_number=page_number).order_by(ExamFile.id).first()
    if exam_file:
        exam_file.filename = filename
        exam_file.path = cloudinary_url
        return exam_file
    exam_file = ExamFile(
        filename=filename,
        path=cloudinary_url,
        lesson_id=lesson_id,
        page_number=page_number,
    )
    db.session.add(exam_file)
    return exam_file


def _upsert_explanation_file(lesson_id, page_number, filename, cloudinary_url):
    explanation_file = ExplanationFile.query.filter_by(
        lesson_id=lesson_id, page_number=page_number
    ).order_by(ExplanationFile.id).first()
    if explanation_file:
        explanation_file.filename = filename
        explanation_file.path = cloudinary_url
        return explanation_file
    explanation_file = ExplanationFile(
        filename=filename,
        path=cloudinary_url,
        lesson_id=lesson_id,
        page_number=page_number,
    )
    db.session.add(explanation_file)
    return explanation_file


def _save_mapped_lesson_images(lesson_id, files, explicit_numbers, kind):
    assigned = _assign_upload_question_numbers(files, explicit_numbers)
    numbers = [number for number, _ in assigned]
    if any(number < 1 for number in numbers):
        return {
            'success': False,
            'message': '题号无效，请检查文件名或调整顺序后重试',
            'success_count': 0,
            'failed': [{'filename': '', 'reason': '题号无效'}],
        }, 400
    if len(set(numbers)) != len(numbers):
        return {
            'success': False,
            'message': '有多张图片对应同一题号，请调整文件名或顺序后重试',
            'success_count': 0,
            'failed': [{'filename': '', 'reason': '题号重复'}],
        }, 400

    success_items = []
    failed_items = []
    for question_number, file_storage in assigned:
        info, error = _validate_upload_image(file_storage)
        filename = (file_storage.filename or '').strip() or f'第{question_number}题'
        if error:
            failed_items.append({'filename': filename, 'reason': error, 'question_number': question_number})
            continue
        try:
            data_url = _file_to_paste_data_url(file_storage, info['mime'])
            cloudinary_url = upload_to_cloudinary(data_url)
            if not cloudinary_url:
                failed_items.append({
                    'filename': filename,
                    'reason': '图片保存失败，请稍后重试',
                    'question_number': question_number,
                })
                continue
            stored_name = f"{lesson_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{random.randint(1000, 9999)}.png"
            if kind == 'exam':
                _ensure_question_for_image(lesson_id, question_number)
                saved = _upsert_exam_file(lesson_id, question_number, stored_name, cloudinary_url)
            else:
                saved = _upsert_explanation_file(lesson_id, question_number, stored_name, cloudinary_url)
            db.session.flush()
            success_items.append({
                'filename': filename,
                'question_number': question_number,
                'file_id': saved.id,
                'path': cloudinary_url,
            })
        except Exception as exc:
            failed_items.append({
                'filename': filename,
                'reason': f'上传失败：{exc}',
                'question_number': question_number,
            })

    if success_items:
        db.session.commit()
    else:
        db.session.rollback()

    success_count = len(success_items)
    failed_count = len(failed_items)
    if success_count and not failed_count:
        message = f'成功上传 {success_count} 张图片'
    elif success_count:
        details = '；'.join(f"{item['filename']}（{item['reason']}）" for item in failed_items)
        message = f'成功上传 {success_count} 张，失败 {failed_count} 张：{details}'
    else:
        details = '；'.join(f"{item['filename']}（{item['reason']}）" for item in failed_items) or '没有可上传的图片'
        message = f'上传失败：{details}'

    return {
        'success': success_count > 0,
        'message': message,
        'success_count': success_count,
        'failed_count': failed_count,
        'success_items': success_items,
        'failed': failed_items,
    }, (200 if success_count > 0 else 400)


def _move_lesson_image(model, lesson_id, file_id, direction):
    files = model.query.filter_by(lesson_id=lesson_id).order_by(model.page_number, model.id).all()
    current = next((item for item in files if item.id == file_id), None)
    if not current:
        return False, '找不到这张图片'
    ordered_numbers = [item.page_number for item in files]
    try:
        index = next(i for i, item in enumerate(files) if item.id == file_id)
    except StopIteration:
        return False, '找不到这张图片'
    if direction == 'up':
        if index == 0:
            return False, '已经是第一张，不能再上移'
        neighbor = files[index - 1]
    elif direction == 'down':
        if index == len(files) - 1:
            return False, '已经是最后一张，不能再下移'
        neighbor = files[index + 1]
    else:
        return False, '无效的移动方向'
    current.page_number, neighbor.page_number = neighbor.page_number, current.page_number
    db.session.commit()
    return True, '顺序已更新'


@app.route('/admin/lesson/<int:lesson_id>/upload_exam_image_files', methods=['POST'])
def upload_exam_image_files(lesson_id):
    """文件上传试题图：按文件名/题号挂到对应题目，保留原粘贴接口。"""
    guard = _admin_api_guard()
    if guard:
        return guard
    Lesson.query.get_or_404(lesson_id)
    files = request.files.getlist('files[]') or request.files.getlist('files')
    files = [item for item in files if item and item.filename]
    if not files:
        return jsonify({'success': False, 'message': '没有选择图片文件'}), 400
    explicit_numbers = request.form.getlist('question_numbers[]') or request.form.getlist('question_numbers')
    try:
        payload, status = _save_mapped_lesson_images(
            lesson_id,
            files,
            explicit_numbers if explicit_numbers else None,
            'exam',
        )
        return jsonify(payload), status
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'上传失败：{exc}'}), 500


@app.route('/admin/lesson/<int:lesson_id>/upload_explanation_image_files', methods=['POST'])
def upload_explanation_image_files(lesson_id):
    """文件上传解析图：按文件名/题号挂到对应题目，保留原粘贴接口。"""
    guard = _admin_api_guard()
    if guard:
        return guard
    Lesson.query.get_or_404(lesson_id)
    files = request.files.getlist('files[]') or request.files.getlist('files')
    files = [item for item in files if item and item.filename]
    if not files:
        return jsonify({'success': False, 'message': '没有选择图片文件'}), 400
    explicit_numbers = request.form.getlist('question_numbers[]') or request.form.getlist('question_numbers')
    try:
        payload, status = _save_mapped_lesson_images(
            lesson_id,
            files,
            explicit_numbers if explicit_numbers else None,
            'explanation',
        )
        return jsonify(payload), status
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'上传失败：{exc}'}), 500


@app.route('/admin/lesson/<int:lesson_id>/exam_file/<int:file_id>/replace', methods=['POST'])
def replace_exam_image_file(lesson_id, file_id):
    guard = _admin_api_guard()
    if guard:
        return guard
    exam_file = ExamFile.query.get_or_404(file_id)
    if exam_file.lesson_id != lesson_id:
        return jsonify({'success': False, 'message': '这张图片不属于当前课程'}), 400
    file_storage = request.files.get('file')
    if not file_storage:
        return jsonify({'success': False, 'message': '没有选择替换图片'}), 400
    info, error = _validate_upload_image(file_storage)
    if error:
        return jsonify({'success': False, 'message': error}), 400
    try:
        data_url = _file_to_paste_data_url(file_storage, info['mime'])
        cloudinary_url = upload_to_cloudinary(data_url)
        if not cloudinary_url:
            return jsonify({'success': False, 'message': '图片保存失败，请稍后重试'}), 500
        exam_file.filename = f"{lesson_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{random.randint(1000, 9999)}.png"
        exam_file.path = cloudinary_url
        db.session.commit()
        return jsonify({
            'success': True,
            'message': f'第 {exam_file.page_number} 题试题图已替换',
            'path': cloudinary_url,
        })
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'替换失败：{exc}'}), 500


@app.route('/admin/lesson/<int:lesson_id>/explanation_file/<int:file_id>/replace', methods=['POST'])
def replace_explanation_image_file(lesson_id, file_id):
    guard = _admin_api_guard()
    if guard:
        return guard
    explanation_file = ExplanationFile.query.get_or_404(file_id)
    if explanation_file.lesson_id != lesson_id:
        return jsonify({'success': False, 'message': '这张图片不属于当前课程'}), 400
    file_storage = request.files.get('file')
    if not file_storage:
        return jsonify({'success': False, 'message': '没有选择替换图片'}), 400
    info, error = _validate_upload_image(file_storage)
    if error:
        return jsonify({'success': False, 'message': error}), 400
    try:
        data_url = _file_to_paste_data_url(file_storage, info['mime'])
        cloudinary_url = upload_to_cloudinary(data_url)
        if not cloudinary_url:
            return jsonify({'success': False, 'message': '图片保存失败，请稍后重试'}), 500
        explanation_file.filename = f"{lesson_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{random.randint(1000, 9999)}.png"
        explanation_file.path = cloudinary_url
        db.session.commit()
        return jsonify({
            'success': True,
            'message': f'第 {explanation_file.page_number} 题解析图已替换',
            'path': cloudinary_url,
        })
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'替换失败：{exc}'}), 500


@app.route('/admin/lesson/<int:lesson_id>/exam_file/<int:file_id>/move', methods=['POST'])
def move_exam_image_file(lesson_id, file_id):
    guard = _admin_api_guard()
    if guard:
        return guard
    exam_file = ExamFile.query.get_or_404(file_id)
    if exam_file.lesson_id != lesson_id:
        return jsonify({'success': False, 'message': '这张图片不属于当前课程'}), 400
    direction = (request.form.get('direction') or '').strip()
    try:
        ok, message = _move_lesson_image(ExamFile, lesson_id, file_id, direction)
        return jsonify({'success': ok, 'message': message}), (200 if ok else 400)
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'调整顺序失败：{exc}'}), 500


@app.route('/admin/lesson/<int:lesson_id>/explanation_file/<int:file_id>/move', methods=['POST'])
def move_explanation_image_file(lesson_id, file_id):
    guard = _admin_api_guard()
    if guard:
        return guard
    explanation_file = ExplanationFile.query.get_or_404(file_id)
    if explanation_file.lesson_id != lesson_id:
        return jsonify({'success': False, 'message': '这张图片不属于当前课程'}), 400
    direction = (request.form.get('direction') or '').strip()
    try:
        ok, message = _move_lesson_image(ExplanationFile, lesson_id, file_id, direction)
        return jsonify({'success': ok, 'message': message}), (200 if ok else 400)
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'调整顺序失败：{exc}'}), 500


@app.route('/admin/lesson/<int:lesson_id>/update_existing_answers', methods=['POST'])
def update_existing_answers(lesson_id):
    """更新当前课程已有题目的答案，不改动原有“新增题目答案”保存接口。"""
    guard = _admin_api_guard()
    if guard:
        return guard
    Lesson.query.get_or_404(lesson_id)
    question_ids = request.form.getlist('question_ids[]')
    answers = request.form.getlist('answers[]')
    if not question_ids or len(question_ids) != len(answers):
        return jsonify({'success': False, 'message': '答案数据不完整'}), 400
    try:
        updated = 0
        for question_id, answer in zip(question_ids, answers):
            question = Question.query.filter_by(id=int(question_id), lesson_id=lesson_id).first()
            if not question:
                continue
            normalized = (answer or '').strip()
            upper = normalized.upper()
            if not normalized:
                question.type = 'proof'
                question.answer = ''
            elif upper in ['A', 'B', 'C', 'D', 'E']:
                question.type = 'choice'
                question.answer = upper
            elif normalized == '证明题':
                question.type = 'proof'
                question.answer = '证明题'
            else:
                question.type = 'fill'
                question.answer = upper
            updated += 1
        db.session.commit()
        return jsonify({'success': True, 'message': f'已保存 {updated} 道题的答案', 'updated': updated})
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'保存答案失败：{exc}'}), 500


@app.errorhandler(413)
def request_entity_too_large(error):
    message = '上传内容过大，单张图片不能超过 10MB'
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.path.startswith('/admin/lesson/'):
        return jsonify({'success': False, 'message': message}), 413
    flash(message, 'error')
    return redirect(request.referrer or url_for('admin_lessons'))


@app.route('/admin/badge_rules')
@admin_required
def badge_rules():
    catalog = []
    for badge in BADGES:
        level = badge["level"]
        catalog.append({
            **badge,
            "level_label": f"Lv{level}",
            "next_needed": None if level >= BADGE_MAX_LEVEL else level + 1,
        })
    return render_template('admin/badge_rules.html', badges=catalog)

@app.route('/admin/student/<int:user_id>/dashboard')
@admin_required
def student_dashboard_admin(user_id):
    # 获取学生用户
    student = User.query.get_or_404(user_id)
    if student.is_admin:
        flash('无法查看管理员的仪表盘')
        return redirect(url_for('admin_users'))
    
    # 获取该学生的已提交测验历史记录
    quiz_history = (
        QuizHistory.query.filter_by(user_id=student.id)
        .filter(_quiz_completed_filter())
        .all()
    )
    _auto_upgrade_fill_grades(quiz_history)
    
    # 计算总测验数和平均正确率
    total_quizzes = len(quiz_history)
    if total_quizzes > 0:
        total_correct_rate = round(sum(quiz.correct_rate for quiz in quiz_history) / total_quizzes)
    else:
        total_correct_rate = 0
    
    # 获取历史课程数据
    history_data = db.session.query(Lesson, QuizHistory)\
        .join(QuizHistory, Lesson.id == QuizHistory.lesson_id)\
        .filter(QuizHistory.user_id == student.id)\
        .filter(_quiz_completed_filter())\
        .order_by(QuizHistory.completed_at.desc())\
        .all()
    
    # 获取已完成的课程ID列表
    completed_lesson_ids = [quiz.lesson_id for quiz in quiz_history]
    in_progress_lesson_ids = {
        q.lesson_id
        for q in QuizHistory.query.filter_by(
            user_id=student.id, status='in_progress'
        ).all()
    }
    
    # 获取当前可用的课程（激活状态且未完成的课程）
    available_lessons = Lesson.query.join(
        lesson_class_association,
        Lesson.id == lesson_class_association.c.lesson_id
    ).filter(
        lesson_class_association.c.class_id == student.class_id,
        Lesson.is_active == True,
        ~Lesson.id.in_(completed_lesson_ids) if completed_lesson_ids else True
    ).all()
    
    # 准备趋势图数据
    trend_data = []
    for quiz in quiz_history:
        lesson = Lesson.query.get(quiz.lesson_id)
        
        # 计算该课程的班级平均正确率
        class_avg = db.session.query(func.avg(QuizHistory.correct_answers * 100.0 / QuizHistory.total_questions))\
            .filter(QuizHistory.lesson_id == quiz.lesson_id,
                   QuizHistory.user_id != student.id)\
            .filter(_quiz_completed_filter())\
            .scalar() or 0
        
        trend_data.append({
            'date': quiz.completed_at.strftime('%Y-%m-%d'),
            'correct_rate': round(quiz.correct_rate),  # 取整
            'class_avg': round(class_avg),  # 取整
            'lesson_title': lesson.title if lesson else 'Unknown'
        })
    
    return render_template(student_template('dashboard.html'),
                         current_user=student,  # 使用学生用户信息
                         total_quizzes=total_quizzes,
                         average_correct_rate=total_correct_rate,
                         history_data=history_data,
                         trend_data=json.dumps(trend_data),
                         lessons=available_lessons,
                         in_progress_lesson_ids=in_progress_lesson_ids,
                         recent_30d=_recent_30d_completion_stats(student.id),
                         dashboard_section=get_dashboard_section(),
                         is_admin_view=True)  # 标记这是管理员视图

@app.route('/student/wrong_questions')
@login_required
def wrong_questions():
    user_id = request.args.get('user_id', type=int)
    is_admin_view = bool(getattr(current_user, 'is_admin', False) and user_id)
    if is_admin_view:
        student = User.query.get_or_404(user_id)
        if student.is_admin:
            flash('无法查看管理员的错题本')
            return redirect(url_for('admin_users'))
        target_user = student
    else:
        target_user = current_user

    # 获取用户所有的错题记录
    wrong_answers = (db.session.query(
        UserAnswer, Question, Lesson, QuizHistory
    ).join(
        Question, UserAnswer.question_id == Question.id
    ).join(
        Lesson, Question.lesson_id == Lesson.id
    ).join(
        QuizHistory, UserAnswer.quiz_history_id == QuizHistory.id
    ).filter(
        UserAnswer.user_id == target_user.id,
        UserAnswer.is_correct == False,
        _quiz_completed_filter(),
    ).order_by(
        Lesson.id,
        Question.question_number
    ).all())

    # 获取包含错题的课程列表
    lessons = list(set(wa.Lesson for wa in wrong_answers))
    lessons.sort(key=lambda x: x.id)

    # 获取每个错题对应的试卷和解析图片
    images = {}
    for wa in wrong_answers:
        lesson_id = wa.Lesson.id
        question_number = wa.Question.question_number
        key = (lesson_id, question_number)
        
        if key not in images:
            # 获取对应的试卷图片
            exam_file = ExamFile.query.filter_by(
                lesson_id=lesson_id,
                page_number=question_number
            ).first()
            
            # 获取对应的解析图片
            explanation_file = ExplanationFile.query.filter_by(
                lesson_id=lesson_id,
                page_number=question_number
            ).first()
            
            images[key] = {
                'exam': exam_file.path if exam_file else None,
                'explanation': explanation_file.path if explanation_file else None
            }

    return render_template(
        student_template('wrong_questions.html'),
        current_user=target_user,
        wrong_answers=wrong_answers,
        lessons=lessons,
        images=images,
        is_admin_view=is_admin_view
    )

@app.route('/admin/lesson/<int:lesson_id>/upload_video', methods=['POST'])
@admin_required
def upload_video(lesson_id):
    """按 lesson_id 绑定回放链接；表单必须带该课程的固定 action，禁止依赖前端改 URL。"""
    lesson = Lesson.query.get_or_404(lesson_id)
    action = (request.form.get('action') or 'save').strip().lower()

    if action == 'clear':
        try:
            lesson.video_url = None
            db.session.commit()
            flash(f'已清除「{lesson.title}」的回放链接', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'清除失败：{str(e)}', 'error')
        return redirect(url_for('admin_lessons'))

    video_url = (request.form.get('video_url') or '').strip()
    if not video_url:
        flash('视频链接不能为空', 'error')
        return redirect(url_for('admin_lessons'))

    # 简单校验：必须是 http(s) 链接，避免误粘贴文本
    if not (video_url.startswith('http://') or video_url.startswith('https://')):
        flash('请填写以 http:// 或 https:// 开头的完整视频链接', 'error')
        return redirect(url_for('admin_lessons'))

    try:
        lesson.video_url = video_url
        db.session.commit()
        flash(f'「{lesson.title}」回放链接已更新', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'更新失败：{str(e)}', 'error')

    return redirect(url_for('admin_lessons'))


@app.route('/lesson/<int:lesson_id>/replay')
@login_required
def lesson_replay(lesson_id):
    """管理端与学生端统一入口：始终按 lesson_id 读取当前绑定的回放，避免各处硬编码 URL 不一致。"""
    lesson = Lesson.query.get_or_404(lesson_id)
    if not lesson.video_url:
        flash('该课程暂无回放', 'error')
        if current_user.is_admin:
            return redirect(url_for('admin_lessons'))
        return redirect(url_for('student_dashboard'))

    if not current_user.is_admin:
        user_class = Class.query.get(current_user.class_id) if current_user.class_id else None
        in_class = bool(user_class and user_class in (lesson.classes or []))
        has_history = QuizHistory.query.filter_by(
            user_id=current_user.id, lesson_id=lesson_id
        ).first() is not None
        if not in_class and not has_history:
            abort(403)

    return redirect(lesson.video_url)

@app.route('/admin/user/add', methods=['POST'])
@admin_required
def add_user():
    username = request.form.get('username')
    email = request.form.get('email')
    password = request.form.get('password')
    role = request.form.get('role')
    class_ids = request.form.getlist('classes')  # 获取多个班级ID
    
    if not username or not email or not password:
        return redirect(url_for('admin_users'))
    
    if User.query.filter_by(username=username).first():
        return redirect(url_for('admin_users'))
    
    if User.query.filter_by(email=email).first():
        return redirect(url_for('admin_users'))
    
    # 创建新用户（后台添加时的邮箱同时作为家长邮箱，用于作业提醒）
    parent_email = _normalize_email(email)
    new_user = User(
        username=username,
        email=email,
        parent_email=None if _is_placeholder_email(parent_email) else parent_email,
        password=password,
        is_active=True
    )
    
    # 设置用户角色
    if role == 'admin':
        new_user.is_admin = True
    elif role == 'student' and class_ids:
        # 如果是学生，添加班级关联
        for class_id in class_ids:
            class_ = Class.query.get(class_id)
            if class_:
                new_user.classes.append(class_)
    
    try:
        db.session.add(new_user)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
    
    return redirect(url_for('admin_users'))

@app.route('/debug/static/<path:filename>')
def debug_static(filename):
    """调试静态文件访问"""
    try:
        # 检查文件是否存在
        file_path = os.path.join(app.static_folder, filename)
        if os.path.exists(file_path):
            return {
                'status': 'success',
                'exists': True,
                'absolute_path': file_path,
                'relative_path': filename,
                'file_size': os.path.getsize(file_path)
            }
        else:
            return {
                'status': 'error',
                'exists': False,
                'attempted_path': file_path
            }
    except Exception as e:
        return {
            'status': 'error',
            'error': str(e)
        }

@app.route('/admin/fix_file_paths')
@admin_required
def fix_file_paths():
    """修复数据库中的文件路径"""
    try:
        # 获取所有试卷文件记录
        exam_files = ExamFile.query.all()
        fixed_count = 0
        
        for file in exam_files:
            # 检查文件是否存在
            current_path = os.path.join('static', file.path)
            if not os.path.exists(current_path):
                # 尝试在uploads/exams目录中查找文件
                filename = os.path.basename(file.path)
                new_path = f'uploads/exams/{filename}'
                new_full_path = os.path.join('static', new_path)
                
                if os.path.exists(new_full_path):
                    # 更新数据库中的路径
                    file.path = new_path
                    fixed_count += 1
        
        if fixed_count > 0:
            db.session.commit()
            flash(f'成功修复 {fixed_count} 个文件路径', 'success')
        else:
            flash('没有需要修复的文件路径', 'info')
            
    except Exception as e:
        db.session.rollback()
        flash(f'修复文件路径时出错：{str(e)}', 'error')
    
    return redirect(url_for('admin_lessons'))

@app.route('/admin/fix_render_paths')
@admin_required
def fix_render_paths():
    """修复 Render 端数据库中的文件路径"""
    try:
        # 获取所有试卷文件记录
        exam_files = ExamFile.query.all()
        fixed_count = 0
        
        for file in exam_files:
            # 检查并修正文件路径
            current_path = file.path
            filename = os.path.basename(current_path)
            
            # 确保路径格式正确
            if not current_path.startswith('uploads/'):
                # 如果路径以 static/ 开头，移除它
                if current_path.startswith('static/'):
                    current_path = current_path[7:]
                # 如果路径不包含 uploads/，添加它
                if not current_path.startswith('uploads/'):
                    current_path = f'uploads/exams/{filename}'
                
                # 更新数据库记录
                file.path = current_path
                fixed_count += 1
                print(f"修复文件路径: {file.path} -> {current_path}")
        
        if fixed_count > 0:
            db.session.commit()
            flash(f'成功修复 {fixed_count} 个文件路径', 'success')
        else:
            flash('没有需要修复的文件路径', 'info')
            
    except Exception as e:
        db.session.rollback()
        flash(f'修复文件路径时出错：{str(e)}', 'error')
        print(f"修复文件路径时出错: {str(e)}")
    
    return redirect(url_for('admin_lessons'))

@app.route('/admin/fix_db_paths')
@admin_required
def fix_db_paths():
    """修复数据库中的文件路径记录"""
    try:
        # 获取所有试卷文件记录
        exam_files = ExamFile.query.all()
        explanation_files = ExplanationFile.query.all()
        
        exam_fixed = 0
        explanation_fixed = 0
        
        # 修复试卷文件路径
        for file in exam_files:
            if 'uploads/uploads/' in file.path:
                file.path = file.path.replace('uploads/uploads/', 'uploads/')
                exam_fixed += 1
        
        # 修复解析文件路径
        for file in explanation_files:
            if 'uploads/uploads/' in file.path:
                file.path = file.path.replace('uploads/uploads/', 'uploads/')
                explanation_fixed += 1
        
        if exam_fixed > 0 or explanation_fixed > 0:
            db.session.commit()
            flash(f'成功修复 {exam_fixed} 个试卷文件和 {explanation_fixed} 个解析文件的路径', 'success')
        else:
            flash('没有需要修复的文件路径', 'info')
        
        return redirect(url_for('admin_lessons'))
        
    except Exception as e:
        flash(f'修复文件路径时出错：{str(e)}', 'error')
        return redirect(url_for('admin_lessons'))

@app.route('/debug/check_file/<path:filename>')
def debug_check_file(filename):
    """检查特定文件的访问情况"""
    try:
        # 构建所有可能的路径
        possible_paths = [
            os.path.join(app.static_folder, 'uploads', 'exams', filename),
            os.path.join(app.static_folder, 'uploads', filename),
            os.path.join(app.static_folder, filename),
            filename
        ]
        
        results = []
        for path in possible_paths:
            result = {
                'path': path,
                'exists': os.path.exists(path),
                'is_file': os.path.isfile(path) if os.path.exists(path) else False,
                'size': os.path.getsize(path) if os.path.exists(path) else None,
                'absolute_path': os.path.abspath(path)
            }
            results.append(result)
            
        # 检查数据库中的记录
        exam_file = ExamFile.query.filter(
            ExamFile.path.like(f'%{filename}')
        ).first()
        
        db_info = None
        if exam_file:
            db_info = {
                'id': exam_file.id,
                'filename': exam_file.filename,
                'path': exam_file.path,
                'lesson_id': exam_file.lesson_id
            }
        
        return {
            'filename': filename,
            'static_folder': app.static_folder,
            'paths_checked': results,
            'database_record': db_info
        }
        
    except Exception as e:
        return {
            'error': str(e),
            'filename': filename
        }

@app.route('/debug/file_paths')
def debug_file_paths():
    """调试文件路径问题"""
    try:
        # 获取所有试卷和解析文件记录
        exam_files = ExamFile.query.all()
        explanation_files = ExplanationFile.query.all()
        
        results = {
            'exam_files': [],
            'explanation_files': [],
            'static_folder': app.static_folder,
            'upload_folder': UPLOAD_FOLDER
        }
        
        # 检查试卷文件
        for file in exam_files:
            file_info = {
                'id': file.id,
                'filename': file.filename,
                'stored_path': file.path,
                'lesson_id': file.lesson_id,
                'page_number': file.page_number
            }
            
            # 检查不同的可能路径
            possible_paths = [
                os.path.join(app.static_folder, file.path),
                os.path.join(app.static_folder, 'uploads', file.filename),
                os.path.join('static', file.path)
            ]
            
            file_info['path_checks'] = [
                {
                    'path': path,
                    'exists': os.path.exists(path),
                    'is_file': os.path.isfile(path) if os.path.exists(path) else False
                }
                for path in possible_paths
            ]
            
            results['exam_files'].append(file_info)
        
        # 检查解析文件
        for file in explanation_files:
            file_info = {
                'id': file.id,
                'filename': file.filename,
                'stored_path': file.path,
                'lesson_id': file.lesson_id,
                'page_number': file.page_number
            }
            
            # 检查不同的可能路径
            possible_paths = [
                os.path.join(app.static_folder, file.path),
                os.path.join(app.static_folder, 'uploads', file.filename),
                os.path.join('static', file.path)
            ]
            
            file_info['path_checks'] = [
                {
                    'path': path,
                    'exists': os.path.exists(path),
                    'is_file': os.path.isfile(path) if os.path.exists(path) else False
                }
                for path in possible_paths
            ]
            
            results['explanation_files'].append(file_info)
        
        return jsonify(results)
        
    except Exception as e:
        return jsonify({
            'error': str(e)
        }), 500

# 清理历史数据：只保留每个学生每门课的第一次答题记录，其余全部删除
def clean_duplicate_quiz_history():
    from sqlalchemy import and_
    all_histories = QuizHistory.query.order_by(QuizHistory.user_id, QuizHistory.lesson_id, QuizHistory.completed_at.asc()).all()
    seen = set()
    to_delete = []
    for qh in all_histories:
        key = (qh.user_id, qh.lesson_id)
        if key in seen:
            to_delete.append(qh)
        else:
            seen.add(key)
    for qh in to_delete:
        # 删除相关的 UserAnswer
        UserAnswer.query.filter_by(quiz_history_id=qh.id).delete()
        db.session.delete(qh)
    db.session.commit()

@app.route('/admin/mark_answer/<int:user_answer_id>', methods=['POST'])
@admin_required
def mark_answer(user_answer_id):
    user_answer = UserAnswer.query.get_or_404(user_answer_id)
    is_correct_str = request.form.get('is_correct', 'false')
    is_correct = str(is_correct_str).lower() == 'true'
    user_answer.is_correct = is_correct

    # 重新统计该次作业的正确题数
    quiz_history = QuizHistory.query.get(user_answer.quiz_history_id)
    quiz_history.correct_answers = UserAnswer.query.filter_by(
        quiz_history_id=quiz_history.id, is_correct=True
    ).count()
    db.session.commit()
    flash('判定已修改', 'success')
    return redirect(request.referrer or url_for('admin_dashboard'))


@app.route('/admin/quiz_history/<int:quiz_history_id>/ai_regrade', methods=['POST'])
@admin_required
def ai_regrade_quiz(quiz_history_id):
    """管理员对已提交作业用 GPT 重判（主要用于写法不同被误判为错的题）。"""
    from ai_grading import ai_grading_available

    if not ai_grading_available():
        flash('未配置 OPENAI_API_KEY，无法使用 AI 重判', 'error')
        return redirect(request.referrer or url_for('admin_dashboard'))

    quiz_history = QuizHistory.query.get_or_404(quiz_history_id)
    answers = (
        UserAnswer.query.filter_by(quiz_history_id=quiz_history.id)
        .join(Question, Question.id == UserAnswer.question_id)
        .order_by(Question.question_number.asc())
        .all()
    )
    exam_by_page, expl_by_page = _homework_image_maps(quiz_history.lesson_id)
    changed = 0
    for ua in answers:
        q = ua.question
        if not q:
            continue
        raw = (ua.answer or '').strip()
        if not raw or raw.upper() == 'IDK':
            if ua.is_correct:
                ua.is_correct = False
                changed += 1
            continue
        # 已判对的选择题/填空题跳过（省费用）；解答题与判错题重判
        if ua.is_correct and q.type != 'proof':
            continue
        new_ok = _grade_homework_question(q, raw, exam_by_page, expl_by_page)
        if bool(ua.is_correct) != bool(new_ok):
            ua.is_correct = new_ok
            changed += 1

    quiz_history.correct_answers = UserAnswer.query.filter_by(
        quiz_history_id=quiz_history.id, is_correct=True
    ).count()
    db.session.commit()
    flash(f'AI 重判完成，更新了 {changed} 题判定', 'success')
    return redirect(request.referrer or url_for(
        'view_history', lesson_id=quiz_history.lesson_id, user_id=quiz_history.user_id
    ))


def _can_access_user_answer(user_answer):
    """本人或管理员可访问该答题记录。"""
    if not current_user.is_authenticated:
        return False
    if getattr(current_user, 'is_admin', False):
        return True
    return user_answer.user_id == current_user.id


def _tutor_context_for_answer(user_answer):
    """组装导学上下文；无权或不存在返回 (None, error_response)。"""
    q = user_answer.question
    if not q:
        return None, (jsonify({'ok': False, 'reply': '该题需要询问老师答疑', 'can_teach': False, 'done': True}), 404)
    exam_by_page, expl_by_page = _homework_image_maps(user_answer.lesson_id)
    qnum = q.question_number
    image_urls = [u for u in (exam_by_page.get(qnum), expl_by_page.get(qnum)) if u]
    ctx = {
        'question_type': q.type or 'fill',
        'stem': q.content or '',
        'correct_answer': q.answer or '',
        'student_answer': user_answer.answer or '',
        'was_correct': bool(user_answer.is_correct) if user_answer.is_correct is not None else None,
        'image_urls': image_urls,
        'qnum': qnum,
    }
    return ctx, None


@app.route('/student/ai_tutor/start', methods=['POST'])
@login_required
def ai_tutor_start():
    from ai_tutor import tutor_available, start_tutor, MAX_STUDENT_TURNS, TEACHER_FALLBACK

    data = request.get_json(silent=True) or {}
    answer_id = data.get('user_answer_id') or request.form.get('user_answer_id', type=int)
    try:
        answer_id = int(answer_id)
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'reply': TEACHER_FALLBACK, 'can_teach': False, 'done': True}), 400

    ua = UserAnswer.query.get_or_404(answer_id)
    if not _can_access_user_answer(ua):
        return jsonify({'ok': False, 'reply': '无权访问', 'can_teach': False, 'done': True}), 403

    if not tutor_available():
        return jsonify({
            'ok': False,
            'reply': TEACHER_FALLBACK,
            'can_teach': False,
            'done': True,
            'turns_used': 0,
            'turns_max': MAX_STUDENT_TURNS,
        })

    ctx, err = _tutor_context_for_answer(ua)
    if err:
        return err

    result = start_tutor(
        question_type=ctx['question_type'],
        stem=ctx['stem'],
        correct_answer=ctx['correct_answer'],
        student_answer=ctx['student_answer'],
        was_correct=ctx['was_correct'],
        image_urls=ctx['image_urls'],
    )
    return jsonify({
        'ok': result.get('ok', False),
        'reply': result.get('reply') or TEACHER_FALLBACK,
        'can_teach': bool(result.get('can_teach')),
        'done': bool(result.get('done')),
        'turns_used': 0,
        'turns_max': MAX_STUDENT_TURNS,
        'qnum': ctx['qnum'],
    })


@app.route('/student/ai_tutor/chat', methods=['POST'])
@login_required
def ai_tutor_chat():
    from ai_tutor import tutor_available, continue_tutor, MAX_STUDENT_TURNS, TEACHER_FALLBACK

    data = request.get_json(silent=True) or {}
    answer_id = data.get('user_answer_id')
    try:
        answer_id = int(answer_id)
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'reply': TEACHER_FALLBACK, 'can_teach': False, 'done': True}), 400

    student_message = (data.get('student_message') or '').strip()
    history = data.get('messages') or []
    if not isinstance(history, list):
        history = []

    ua = UserAnswer.query.get_or_404(answer_id)
    if not _can_access_user_answer(ua):
        return jsonify({'ok': False, 'reply': '无权访问', 'can_teach': False, 'done': True}), 403

    # 学生发言次数 = history 中 user 条数 + 本条
    prior_user = sum(1 for h in history if isinstance(h, dict) and h.get('role') == 'user')
    turns_used = prior_user + 1
    if turns_used > MAX_STUDENT_TURNS:
        return jsonify({
            'ok': False,
            'reply': '本课导学回合已用完。' + TEACHER_FALLBACK,
            'can_teach': False,
            'done': True,
            'turns_used': MAX_STUDENT_TURNS,
            'turns_max': MAX_STUDENT_TURNS,
        })

    if not tutor_available():
        return jsonify({
            'ok': False,
            'reply': TEACHER_FALLBACK,
            'can_teach': False,
            'done': True,
            'turns_used': turns_used,
            'turns_max': MAX_STUDENT_TURNS,
        })

    ctx, err = _tutor_context_for_answer(ua)
    if err:
        return err

    clean_history = []
    for h in history:
        if not isinstance(h, dict):
            continue
        role = h.get('role')
        content = (h.get('content') or '').strip()
        if role in ('assistant', 'user') and content:
            clean_history.append({'role': role, 'content': content})

    result = continue_tutor(
        question_type=ctx['question_type'],
        stem=ctx['stem'],
        correct_answer=ctx['correct_answer'],
        student_answer=ctx['student_answer'],
        was_correct=ctx['was_correct'],
        image_urls=ctx['image_urls'],
        history=clean_history,
        student_message=student_message,
        student_turns_used=turns_used,
    )
    return jsonify({
        'ok': result.get('ok', False),
        'reply': result.get('reply') or TEACHER_FALLBACK,
        'can_teach': bool(result.get('can_teach')),
        'done': bool(result.get('done')),
        'turns_used': turns_used,
        'turns_max': MAX_STUDENT_TURNS,
        'qnum': ctx['qnum'],
    })


class CoursewareFile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    lesson_id = db.Column(db.Integer, db.ForeignKey('lesson.id'), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    path = db.Column(db.String(255), nullable=False)
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)
    lesson = db.relationship('Lesson', backref=db.backref('courseware_files', lazy=True))

@app.route('/admin/lesson/<int:lesson_id>/upload_courseware', methods=['POST'])
@admin_required
def upload_courseware(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    file = request.files.get('courseware')
    ext = os.path.splitext((file.filename if file else '') or '')[1].lower()
    if not file or ext not in ('.ppt', '.pptx', '.pdf'):
        flash('请上传 PPT 或 PDF 文件', 'error')
        return redirect(url_for('admin_lessons'))
    filename = secure_filename(file.filename)
    # 上传到 Cloudinary
    result = cloudinary.uploader.upload(
        file,
        resource_type='raw',
        folder=f"courseware/{lesson_id}/"
    )
    courseware = CoursewareFile(
        lesson_id=lesson_id,
        filename=filename,
        path=result['secure_url']
    )
    db.session.add(courseware)
    db.session.commit()
    flash('课件上传成功', 'success')
    return redirect(url_for('admin_lessons'))

@app.route('/admin/lesson/<int:lesson_id>/courseware')
@admin_required
def view_lesson_courseware(lesson_id):
    """管理员查看某课程下已上传的课件列表，可下载或继续上传。"""
    lesson = Lesson.query.get_or_404(lesson_id)
    files = lesson.courseware_files or []
    return render_template('admin/lesson_courseware.html', lesson=lesson, courseware_files=files)

@app.route('/courseware/<int:courseware_id>/download')
@login_required
def download_courseware(courseware_id):
    courseware = CoursewareFile.query.get_or_404(courseware_id)
    # 从 Cloudinary 拉取文件内容
    response = requests.get(courseware.path)
    file_stream = BytesIO(response.content)
    # 用 send_file 返回，自动带上原始文件名
    return send_file(
        file_stream,
        as_attachment=True,
        download_name=courseware.filename  # Flask 2.0+ 推荐用 download_name
    )

@app.route('/admin/user/<int:user_id>', methods=['GET'])
@admin_required
def get_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.is_admin:
        return jsonify({'success': False, 'msg': '不能编辑管理员账户'}), 400
    return jsonify({
        'success': True,
        'id': user.id,
        'username': user.username,
        'class_id': user.class_id,
        'parent_email': user.parent_email or '',
        'report_link': user.report_link or '',
        'password': user.password or '',
    })


@app.route('/admin/user/<int:user_id>/edit', methods=['POST'])
@admin_required
def edit_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.is_admin:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': '不能编辑管理员账户'})
        flash('不能编辑管理员账户', 'error')
        return redirect(url_for('admin_users'))

    username = request.form.get('username')
    class_id = request.form.get('class_id')
    report_link = (request.form.get('report_link') or '').strip() or None
    parent_email_raw = request.form.get('parent_email') or request.form.get('email')
    parent_email = _normalize_email(parent_email_raw) if (parent_email_raw or '').strip() else None
    password = request.form.get('password')
    if password is not None:
        password = password.strip()

    if not username or not class_id:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': '用户名和班级不能为空'})
        flash('用户名和班级不能为空', 'error')
        return redirect(url_for('admin_users'))

    if password is not None and not password:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': '密码不能为空'})
        flash('密码不能为空', 'error')
        return redirect(url_for('admin_users'))

    if password is not None and len(password) > 120:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': '密码长度不能超过120位'})
        flash('密码长度不能超过120位', 'error')
        return redirect(url_for('admin_users'))

    if parent_email and _is_placeholder_email(parent_email):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': '请填写有效的家长邮箱'})
        flash('请填写有效的家长邮箱', 'error')
        return redirect(url_for('admin_users'))

    # 检查用户名是否已存在（排除当前用户）
    existing_user = User.query.filter(User.username == username, User.id != user_id).first()
    if existing_user:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': '用户名已存在'})
        flash('用户名已存在', 'error')
        return redirect(url_for('admin_users'))

    user.username = username
    user.class_id = class_id
    user.report_link = report_link
    user.parent_email = parent_email
    if password:
        user.password = password
    
    try:
        db.session.commit()
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({
                'success': True,
                'msg': '用户信息更新成功',
                'parent_email': user.parent_email or '',
                'display_email': user.notify_email or user.email or '',
            })
        flash('用户信息更新成功', 'success')
    except Exception as e:
        db.session.rollback()
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': f'更新失败: {e}'})
        flash(f'更新失败: {e}', 'error')

    return redirect(url_for('admin_users'))

def _lesson_completion_groups(lesson):
    """班级里的学生分成已完成、未完成。未完成不含已停用账号。"""
    seen = {}
    for c in lesson.classes:
        for student in c.users:
            seen[student.id] = student
    students = list(seen.values())
    completed_histories = (
        QuizHistory.query.filter_by(lesson_id=lesson.id)
        .filter(_quiz_completed_filter())
        .all()
    )
    _auto_upgrade_fill_grades(completed_histories)
    completed_user_ids = {h.user_id for h in completed_histories}
    completed = [s for s in students if s.id in completed_user_ids]
    not_completed = [
        s for s in students
        if s.id not in completed_user_ids and getattr(s, 'is_active', True)
    ]
    return completed, not_completed, completed_histories


def _first_completed_quiz_by_user(histories):
    """每个学生只保留最早一次已提交记录，和成绩页口径一致。"""
    chosen = {}
    for history in histories:
        current = chosen.get(history.user_id)
        if current is None:
            chosen[history.user_id] = history
            continue
        current_at = current.completed_at or datetime.min
        history_at = history.completed_at or datetime.min
        if history_at < current_at or (history_at == current_at and history.id < current.id):
            chosen[history.user_id] = history
    return chosen


def _answer_attempt_status(raw):
    """空答和「不会做」不算实际作答。"""
    text = (raw or '').strip()
    if not text:
        return 'blank', '未作答'
    if text.upper() == 'IDK':
        return 'idk', '不会做'
    return 'answered', text


def _format_percent(part, whole):
    if not whole:
        return None
    value = round(part * 100.0 / whole, 1)
    if value == int(value):
        return str(int(value))
    return f'{value:.1f}'


@app.route('/admin/lesson/<int:lesson_id>/students')
@admin_required
def lesson_students(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    completed, not_completed, completed_histories = _lesson_completion_groups(lesson)

    # 统计每个已完成学生的得分
    completed_scores = []
    for student in completed:
        # 只取该生第一次完成该课程的记录
        quiz = _get_completed_quiz(student.id, lesson_id)
        if quiz:
            score = round(quiz.correct_answers / quiz.total_questions * 100, 1) if quiz.total_questions > 0 else 0
            completed_scores.append({
                'student': student,
                'score': score
            })
    # 按得分降序排序
    completed_scores.sort(key=lambda x: x['score'], reverse=True)

    # 统计题目得分率（仅已提交）
    questions = Question.query.filter_by(lesson_id=lesson_id).order_by(Question.question_number).all()
    completed_history_ids = {h.id for h in completed_histories}
    question_stats = []
    for question in questions:
        user_answers = [
            ua for ua in UserAnswer.query.filter_by(
                lesson_id=lesson_id,
                question_id=question.id
            ).all()
            if ua.quiz_history_id in completed_history_ids
        ]
        total_attempts = len(user_answers)
        correct_attempts = len([ua for ua in user_answers if ua.is_correct])
        success_rate = (correct_attempts / total_attempts * 100) if total_attempts > 0 else 0
        question_stats.append({
            'question_number': question.question_number,
            'type': question.type,
            'total_attempts': total_attempts,
            'correct_attempts': correct_attempts,
            'success_rate': round(success_rate, 2),
            'answer': question.answer
        })

    return render_template('admin/students.html', lesson=lesson, completed_scores=completed_scores, not_completed=not_completed, question_stats=question_stats)


@app.route('/admin/lesson/<int:lesson_id>/question/<int:question_number>')
@admin_required
def admin_lesson_question_detail(lesson_id, question_number):
    """单题：题干、解析，以及答对、答错（含未作答）、未交作业名单。"""
    lesson = Lesson.query.get_or_404(lesson_id)
    question = Question.query.filter_by(
        lesson_id=lesson_id,
        question_number=question_number,
    ).first_or_404()

    completed, not_completed, completed_histories = _lesson_completion_groups(lesson)
    quiz_by_user = _first_completed_quiz_by_user(completed_histories)
    quiz_ids = [quiz.id for quiz in quiz_by_user.values()]
    answer_by_quiz = {}
    if quiz_ids:
        for user_answer in UserAnswer.query.filter(
            UserAnswer.question_id == question.id,
            UserAnswer.quiz_history_id.in_(quiz_ids),
        ).all():
            previous = answer_by_quiz.get(user_answer.quiz_history_id)
            if previous is None or user_answer.id > previous.id:
                answer_by_quiz[user_answer.quiz_history_id] = user_answer

    correct_students = []
    wrong_students = []
    answered_count = 0
    for student in sorted(completed, key=lambda s: (s.username or '').lower()):
        quiz = quiz_by_user.get(student.id)
        user_answer = answer_by_quiz.get(quiz.id) if quiz else None
        status, label = _answer_attempt_status(user_answer.answer if user_answer else None)
        row = {
            'id': student.id,
            'username': student.username,
            'status': status,
            'answer': label,
        }
        if user_answer and user_answer.is_correct:
            correct_students.append(row)
        else:
            if status == 'answered':
                row['status'] = 'wrong'
            wrong_students.append(row)
        if status == 'answered':
            answered_count += 1

    assigned_count = len(completed) + len(not_completed)
    correct_count = sum(1 for row in correct_students if row['status'] == 'answered')
    exam_images = [
        f.path for f in ExamFile.query.filter_by(
            lesson_id=lesson_id,
            page_number=question.question_number,
        ).order_by(ExamFile.id).all()
        if f.path
    ]
    explanation_images = [
        f.path for f in ExplanationFile.query.filter_by(
            lesson_id=lesson_id,
            page_number=question.question_number,
        ).order_by(ExplanationFile.id).all()
        if f.path
    ]
    not_completed_rows = [
        {'id': student.id, 'username': student.username}
        for student in sorted(not_completed, key=lambda s: (s.username or '').lower())
    ]

    return render_template(
        'admin/lesson_question_detail.html',
        lesson=lesson,
        question=question,
        exam_images=exam_images,
        explanation_images=explanation_images,
        correct_students=correct_students,
        wrong_students=wrong_students,
        not_completed=not_completed_rows,
        answered_count=answered_count,
        assigned_count=assigned_count,
        completed_count=len(completed),
        correct_count=correct_count,
        answer_rate=_format_percent(answered_count, assigned_count) or '0',
        correct_rate=_format_percent(correct_count, answered_count),
    )


@app.route('/admin/lesson/<int:lesson_id>/student/<int:user_id>/reset', methods=['POST'])
@admin_required
def admin_reset_student_lesson_status(lesson_id, user_id):
    """将指定学生在该 lesson 的完成状态重置为未完成。"""
    lesson = Lesson.query.get_or_404(lesson_id)
    user = User.query.get_or_404(user_id)

    quiz_histories = QuizHistory.query.filter_by(
        lesson_id=lesson_id,
        user_id=user_id
    ).all()

    if not quiz_histories:
        flash(f'{user.username} 当前没有该作业的完成记录。', 'info')
        return redirect(url_for('lesson_students', lesson_id=lesson_id))

    deleted_answers = 0
    deleted_quizzes = 0
    for qh in quiz_histories:
        deleted_answers += UserAnswer.query.filter_by(quiz_history_id=qh.id).delete()
        db.session.delete(qh)
        deleted_quizzes += 1

    db.session.commit()
    flash(
        f'已重置 {user.username} 在《{lesson.title}》的作业状态（删除 {deleted_quizzes} 条作业记录，{deleted_answers} 条答题记录）。',
        'success'
    )
    return redirect(url_for('lesson_students', lesson_id=lesson_id))


@app.route('/admin/lesson/<int:lesson_id>/question/<int:question_number>/mark_all_correct', methods=['POST'])
@admin_required
def admin_mark_all_question_correct(lesson_id, question_number):
    """
    将某道题在该 lesson 下的所有 UserAnswer 置为正确，
    并同步重算每个受影响学生（QuizHistory）的 correct_answers，从而更新总分/正确率。
    """
    question = Question.query.filter_by(lesson_id=lesson_id, question_number=question_number).first()
    if not question:
        return jsonify({'success': False, 'msg': '未找到该题'}), 404

    user_answers = UserAnswer.query.filter_by(
        lesson_id=lesson_id,
        question_id=question.id
    ).all()

    if not user_answers:
        return jsonify({'success': False, 'msg': '该题暂无答题记录，无法纠正。'}), 404

    affected_quiz_ids = set()
    changed_count = 0
    for ua in user_answers:
        if not ua.is_correct:
            ua.is_correct = True
            changed_count += 1
        affected_quiz_ids.add(ua.quiz_history_id)

    # 重算每个受影响 QuizHistory 的 correct_answers
    for qh_id in affected_quiz_ids:
        qh = QuizHistory.query.get(qh_id)
        if not qh:
            continue
        qh.correct_answers = UserAnswer.query.filter_by(
            quiz_history_id=qh_id,
            is_correct=True
        ).count()

    db.session.commit()

    return jsonify({
        'success': True,
        'msg': '已将该题标记为全员正确',
        'question_number': question_number,
        'changed_answers': changed_count,
        'affected_quiz_histories': len(affected_quiz_ids),
    })

@app.route('/admin/reminders/homework', methods=['POST'])
@admin_required
def admin_send_homework_reminders():
    """管理员手动立即发送未交作业提醒（忽略周五时间窗）。"""
    result = send_weekly_homework_reminders(force=True)
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': True, 'result': result})
    flash(
        f"提醒发送完成：成功 {result.get('sent', 0)}，失败 {result.get('failed', 0)}，跳过 {result.get('skipped', 0)}",
        'success'
    )
    return redirect(url_for('admin_users'))


@app.route('/cron/weekly-homework-reminder', methods=['GET', 'POST'])
@csrf.exempt
def cron_weekly_homework_reminder():
    """
    定时任务入口：每周五本地 17 点发送未交作业提醒。
    鉴权：CRON_SECRET（query token / header X-Cron-Secret）。
    """
    expected = (os.environ.get('CRON_SECRET') or '').strip()
    provided = (
        request.args.get('token')
        or request.headers.get('X-Cron-Secret')
        or request.headers.get('Authorization', '').replace('Bearer ', '')
    ).strip()
    if not expected or provided != expected:
        return jsonify({'success': False, 'message': 'unauthorized'}), 401

    force = (request.args.get('force') or '').lower() in ('1', 'true', 'yes')
    result = send_weekly_homework_reminders(force=force)
    return jsonify({'success': True, 'result': result})


# 诊断模块蓝图（独立路由与表，不影响现有业务）
from diagnostic.routes import diagnostic_bp
from diagnostic.admin_routes import diagnostic_admin_bp
from diagnostic.billing import billing_bp
app.register_blueprint(diagnostic_bp, url_prefix='/diagnostic')
app.register_blueprint(diagnostic_admin_bp)
app.register_blueprint(billing_bp)

if __name__ == '__main__':
    # init_db()  # 注释掉自动初始化，避免每次启动都清空数据
    with app.app_context():
        import subprocess
        r = subprocess.run(['flask', 'db', 'upgrade'], capture_output=True, text=True, env={**os.environ, 'FLASK_APP': 'app.py'})
        if r.returncode != 0:
            # 迁移失败时 stamp 回初始版本后重试（处理表已存在但版本不同步）
            subprocess.run(['flask', 'db', 'stamp', 'b4fefe386c31'], check=False, env={**os.environ, 'FLASK_APP': 'app.py'})
            r = subprocess.run(['flask', 'db', 'upgrade'], capture_output=True, text=True, env={**os.environ, 'FLASK_APP': 'app.py'})
        if r.returncode != 0:
            print('DB upgrade 失败:', r.stderr or r.stdout)
            raise SystemExit(1)
        clean_duplicate_quiz_history()  # 自动清理重复答题记录
    app.run(debug=True, host='0.0.0.0', port=5000) 