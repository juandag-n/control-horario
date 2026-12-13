from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

class Usuario(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    password_plano = db.Column(db.String(100)) # <-- NUEVO: Para que el admin vea la clave
    rol = db.Column(db.String(20), nullable=False, default='trabajador')
    activo = db.Column(db.Boolean, default=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
        self.password_plano = password # <-- Guardamos la clave en texto plano

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class RegistroHorario(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuario.id'), nullable=False)
    fecha = db.Column(db.Date, nullable=False, default=datetime.utcnow().date)
    hora_entrada = db.Column(db.DateTime)
    hora_salida = db.Column(db.DateTime)
    horas_extras = db.Column(db.Float, default=0.0)

class Mensaje(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    emisor_id = db.Column(db.Integer, db.ForeignKey('usuario.id'))
    receptor_id = db.Column(db.Integer, db.ForeignKey('usuario.id'))
    tipo = db.Column(db.String(20), nullable=False)
    contenido = db.Column(db.Text, nullable=False)
    leido = db.Column(db.Boolean, default=False)
    fecha = db.Column(db.DateTime, default=datetime.utcnow)

class Incapacidad(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuario.id'), nullable=False)
    archivo = db.Column(db.String(300), nullable=False)
    fecha_subida = db.Column(db.DateTime, default=datetime.utcnow)

# NUEVA TABLA: Para guardar la hora de ingreso y salida configurada
class Configuracion(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    hora_entrada = db.Column(db.String(5), default='08:00')
    hora_salida = db.Column(db.String(5), default='16:00')
