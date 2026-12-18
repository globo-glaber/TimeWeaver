import hmac
import secrets

from flask import Flask, abort, current_app, jsonify, request, session
from flask_sqlalchemy import SQLAlchemy
from config import Config

db = SQLAlchemy()
CSRF_SESSION_KEY = '_csrf_token'


def generate_csrf_token():
    token = session.get(CSRF_SESSION_KEY)
    if not token:
        token = secrets.token_hex(32)
        session[CSRF_SESSION_KEY] = token
    return token


def create_app(config_class=Config):
    app = Flask(__name__, template_folder='../templates', static_folder='../static')
    app.config.from_object(config_class)

    db.init_app(app)
    app.jinja_env.globals['csrf_token'] = generate_csrf_token

    @app.before_request
    def csrf_protect():
        if request.method != 'POST':
            return None
        if not current_app.config.get('CSRF_ENABLED', True):
            return None

        session_token = session.get(CSRF_SESSION_KEY)
        submitted_token = request.form.get('csrf_token') or request.headers.get('X-CSRFToken')

        if not session_token or not submitted_token or not hmac.compare_digest(str(session_token), str(submitted_token)):
            if request.path.startswith('/api/') or request.is_json:
                return jsonify({'success': False, 'error': 'Invalid or missing CSRF token'}), 403
            abort(403)

    from app.routes import bp as main_bp
    app.register_blueprint(main_bp)

    return app
