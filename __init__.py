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


def _ensure_schema_columns():
	"""Add missing columns for upgraded installs."""
	inspector = inspect(db.engine)

	droplet_columns = {col["name"] for col in inspector.get_columns("droplet")}
	user_columns = {col["name"] for col in inspector.get_columns("user")}
	statements = []

	if "container_runtime_profile" not in droplet_columns:
		statements.append(
			"ALTER TABLE droplet ADD COLUMN container_runtime_profile VARCHAR(32)"
		)
	if "container_home_path" not in droplet_columns:
		statements.append(
			"ALTER TABLE droplet ADD COLUMN container_home_path VARCHAR(255)"
		)
	if "container_extra_options" not in droplet_columns:
		statements.append(
			"ALTER TABLE droplet ADD COLUMN container_extra_options TEXT"
		)
	if "container_sudo_nopasswd" not in droplet_columns:
		statements.append(
			"ALTER TABLE droplet ADD COLUMN container_sudo_nopasswd BOOLEAN DEFAULT 0"
		)

	if "usertype" not in user_columns:
		statements.append(
			"ALTER TABLE \"user\" ADD COLUMN usertype VARCHAR(20) NOT NULL DEFAULT 'Internal'"
		)
	if "protected" not in user_columns:
		statements.append(
			"ALTER TABLE \"user\" ADD COLUMN protected BOOLEAN NOT NULL DEFAULT 0"
		)

	if "container_network" not in droplet_columns:
		statements.append(
			"ALTER TABLE droplet ADD COLUMN container_network VARCHAR(255)"
		)
	if "restricted_groups" not in droplet_columns:
		statements.append(
			"ALTER TABLE droplet ADD COLUMN restricted_groups VARCHAR(255)"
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
	_ensure_schema_columns()
	from utils.setup import initialize_app
	from flask import current_app
	initialize_app(current_app)