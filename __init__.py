import os
from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_bcrypt import Bcrypt
from flask_login import LoginManager
from sqlalchemy import inspect, text

__version__ = "develop"

db = SQLAlchemy()
migrate = Migrate()
bcrypt = Bcrypt()
login_manager = LoginManager()
login_manager.login_view = '/'


def _ensure_droplet_runtime_columns():
	"""Add runtime-compatibility columns for upgraded installs."""
	inspector = inspect(db.engine)
	column_names = {column["name"] for column in inspector.get_columns("droplet")}
	statements = []

	if "container_runtime_profile" not in column_names:
		statements.append(
			"ALTER TABLE droplet ADD COLUMN container_runtime_profile VARCHAR(32)"
		)
	if "container_home_path" not in column_names:
		statements.append(
			"ALTER TABLE droplet ADD COLUMN container_home_path VARCHAR(255)"
		)
	if "container_extra_options" not in column_names:
		statements.append(
			"ALTER TABLE droplet ADD COLUMN container_extra_options TEXT"
		)
	if "container_sudo_nopasswd" not in column_names:
		statements.append(
			"ALTER TABLE droplet ADD COLUMN container_sudo_nopasswd BOOLEAN DEFAULT 0"
		)

	for statement in statements:
		db.session.execute(text(statement))

	if statements:
		db.session.commit()

def create_app(config=None):
	app = Flask(__name__)
	
	from config.config import configure_app
	configure_app(app, config)
	
	app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)
	db.init_app(app)
	migrate.init_app(app, db)
	bcrypt.init_app(app)
	login_manager.init_app(app)
	
	# Register blueprints
	from routes.auth import auth_bp
	from routes.admin import admin_bp
	from routes.droplet import droplet_bp
	
	app.register_blueprint(auth_bp)
	app.register_blueprint(admin_bp, url_prefix='/api/admin')
	app.register_blueprint(droplet_bp)
	
	@app.errorhandler(404)
	def page_not_found(e):
		from flask import render_template
		return render_template('404.html'), 404
	
	return app

def initialize_database_and_setup():
	db.create_all()
	_ensure_droplet_runtime_columns()
	from utils.setup import initialize_app
	from flask import current_app
	initialize_app(current_app)