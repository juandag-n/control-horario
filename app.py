import os
from datetime import datetime, time
from flask import Flask, render_template, request, redirect, url_for, flash
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.utils import secure_filename
from models import db, Usuario, RegistroHorario, Mensaje, Incapacidad, Configuracion

app = Flask(__name__)
app.config['SECRET_KEY'] = 'cambia-esta-clave-en-produccion'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///control.db'
app.config['UPLOAD_FOLDER'] = 'uploads'

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

@login_manager.user_loader
def load_user(user_id):
    return Usuario.query.get(int(user_id))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = Usuario.query.filter_by(username=request.form['username']).first()
        if user and user.check_password(request.form['password']) and user.activo:
            login_user(user)
            return redirect(url_for('dashboard'))
        flash('Credenciales incorrectas')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/')
@login_required
def dashboard():
    if current_user.rol == 'admin':
        return redirect(url_for('admin_dashboard'))
    return redirect(url_for('trabajador_dashboard'))

@app.route('/admin')
@login_required
def admin_dashboard():
    if current_user.rol != 'admin':
        return redirect(url_for('dashboard'))
    usuarios = Usuario.query.all()
    registros = RegistroHorario.query.order_by(RegistroHorario.fecha.desc()).limit(50).all()
    
    # Obtenemos la configuración del horario (si no existe, creamos una por defecto)
    horario = Configuracion.query.first()
    if not horario:
        horario = Configuracion(hora_entrada='08:00', hora_salida='16:00')
        db.session.add(horario)
        db.session.commit()

    return render_template('dashboard_admin.html', usuarios=usuarios, registros=registros, horario=horario)

@app.route('/trabajador')
@login_required
def trabajador_dashboard():
    if current_user.rol != 'trabajador':
        return redirect(url_for('dashboard'))
    hoy = datetime.utcnow().date()
    registro_hoy = RegistroHorario.query.filter_by(usuario_id=current_user.id, fecha=hoy).first()
    mensajes = Mensaje.query.filter_by(receptor_id=current_user.id, leido=False).order_by(Mensaje.fecha.desc()).all()
    from sqlalchemy import func
    total_extras = db.session.query(func.sum(RegistroHorario.horas_extras)).filter(RegistroHorario.usuario_id == current_user.id).scalar() or 0.0
    
    horario = Configuracion.query.first()
    
    return render_template('dashboard_trabajador.html', registro_hoy=registro_hoy, mensajes=mensajes, total_extras=round(total_extras, 2), horario=horario)

@app.route('/fichar_entrada')
@login_required
def fichar_entrada():
    if current_user.rol != 'trabajador':
        return redirect(url_for('dashboard'))
        
    ahora = datetime.now()
    
    # Lógica para leer la hora permitida desde la base de datos
    config = Configuracion.query.first()
    if config:
        h_ent, m_ent = map(int, config.hora_entrada.split(':'))
        hora_permitida = time(h_ent, m_ent)
        # Damos 15 minutos de margen después de la hora configurada
        hora_limite = time(h_ent, m_ent + 15 if m_ent + 15 < 60 else 59)
    else:
        hora_permitida = time(8, 0)
        hora_limite = time(8, 15)

    if not (hora_permitida <= ahora.time() <= hora_limite):
        flash('Esta no es la hora indicada para registrar la entrada.')
        return redirect(url_for('trabajador_dashboard'))
        
    hoy = ahora.date()
    if RegistroHorario.query.filter_by(usuario_id=current_user.id, fecha=hoy).first():
        flash('Ya registraste tu entrada hoy.')
        return redirect(url_for('trabajador_dashboard'))
        
    nuevo = RegistroHorario(usuario_id=current_user.id, fecha=hoy, hora_entrada=ahora)
    db.session.add(nuevo)
    db.session.commit()
    flash('Entrada registrada.')
    return redirect(url_for('trabajador_dashboard'))

@app.route('/fichar_salida')
@login_required
def fichar_salida():
    if current_user.rol != 'trabajador':
        return redirect(url_for('dashboard'))
    hoy = datetime.now().date()
    registro = RegistroHorario.query.filter_by(usuario_id=current_user.id, fecha=hoy).first()
    if not registro or not registro.hora_entrada:
        flash('Primero debes registrar tu entrada.')
        return redirect(url_for('trabajador_dashboard'))
    if registro.hora_salida:
        flash('Ya registraste tu salida hoy.')
        return redirect(url_for('trabajador_dashboard'))
        
    ahora = datetime.now()
    registro.hora_salida = ahora
    
    # Calculamos la duración real
    duracion = (ahora - registro.hora_entrada).total_seconds() / 3600
    
    # Calculamos las horas extras basadas en el horario configurado
    config = Configuracion.query.first()
    horas_jornada = 8 # Por defecto
    if config:
        h1, m1 = map(int, config.hora_entrada.split(':'))
        h2, m2 = map(int, config.hora_salida.split(':'))
        diff_min = (h2 * 60 + m2) - (h1 * 60 + m1)
        if diff_min < 0: diff_min += 24 * 60
        horas_jornada = diff_min / 60
        
    registro.horas_extras = max(0, duracion - horas_jornada)
    db.session.commit()
    
    flash(f'Salida registrada. Horas extras: {registro.horas_extras:.2f}h')
    return redirect(url_for('trabajador_dashboard'))

@app.route('/subir_incapacidad', methods=['POST'])
@login_required
def subir_incapacidad():
    if current_user.rol != 'trabajador':
        return redirect(url_for('dashboard'))
    archivo = request.files.get('archivo')
    if not archivo or archivo.filename == '':
        flash('No seleccionaste archivo.')
        return redirect(url_for('trabajador_dashboard'))
    filename = secure_filename(archivo.filename)
    nombre_final = f"{current_user.id}_{filename}"
    ruta = os.path.join(app.config['UPLOAD_FOLDER'], nombre_final)
    archivo.save(ruta)
    nueva = Incapacidad(usuario_id=current_user.id, archivo=nombre_final)
    db.session.add(nueva)
    db.session.commit()
    flash('Archivo subido.')
    return redirect(url_for('trabajador_dashboard'))

@app.route('/admin/enviar_mensaje', methods=['POST'])
@login_required
def enviar_mensaje():
    if current_user.rol != 'admin':
        return redirect(url_for('dashboard'))
    receptor_id = int(request.form['receptor_id'])
    tipo = request.form['tipo']
    contenido = request.form['contenido']
    if tipo not in ('aviso', 'llamado_atencion'):
        flash('Tipo inválido.')
        return redirect(url_for('admin_dashboard'))
    msg = Mensaje(emisor_id=current_user.id, receptor_id=receptor_id, tipo=tipo, contenido=contenido)
    db.session.add(msg)
    db.session.commit()
    flash('Mensaje enviado.')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/ajustar_horario/<int:registro_id>', methods=['POST'])
@login_required
def ajustar_horario(registro_id):
    if current_user.rol != 'admin':
        return redirect(url_for('dashboard'))
    registro = RegistroHorario.query.get_or_404(registro_id)
    entrada_str = request.form.get('hora_entrada')
    salida_str = request.form.get('hora_salida')
    if entrada_str:
        registro.hora_entrada = datetime.strptime(entrada_str, '%H:%M').replace(year=registro.fecha.year, month=registro.fecha.month, day=registro.fecha.day)
    if salida_str and registro.hora_entrada:
        registro.hora_salida = datetime.strptime(salida_str, '%H:%M').replace(year=registro.fecha.year, month=registro.fecha.month, day=registro.fecha.day)
        duracion = (registro.hora_salida - registro.hora_entrada).total_seconds() / 3600
        registro.horas_extras = max(0, duracion - 8)
    db.session.commit()
    flash('Registro ajustado.')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/crear_trabajador', methods=['POST'])
@login_required
def crear_trabajador():
    if current_user.rol != 'admin':
        return redirect(url_for('dashboard'))
    username = request.form['username']
    password = request.form['password']
    if Usuario.query.filter_by(username=username).first():
        flash('Ese usuario ya existe.')
        return redirect(url_for('admin_dashboard'))
    nuevo = Usuario(username=username, rol='trabajador')
    nuevo.set_password(password)
    db.session.add(nuevo)
    db.session.commit()
    flash(f'Trabajador "{username}" creado.')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/eliminar_trabajador/<int:usuario_id>', methods=['POST'])
@login_required
def eliminar_trabajador(usuario_id):
    if current_user.rol != 'admin':
        return redirect(url_for('dashboard'))
    
    trabajador = Usuario.query.get_or_404(usuario_id)
    
    if trabajador.rol == 'admin':
        flash('No puedes eliminar a un administrador.')
        return redirect(url_for('admin_dashboard'))
        
    try:
        RegistroHorario.query.filter_by(usuario_id=usuario_id).delete()
        Mensaje.query.filter((Mensaje.emisor_id == usuario_id) | (Mensaje.receptor_id == usuario_id)).delete()
        Incapacidad.query.filter_by(usuario_id=usuario_id).delete()
        db.session.delete(trabajador)
        db.session.commit()
        flash(f'Trabajador "{trabajador.username}" eliminado correctamente.')
    except Exception as e:
        db.session.rollback()
        flash(f'Error al eliminar: {str(e)}')
        
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/cambiar_password/<int:usuario_id>', methods=['POST'])
@login_required
def cambiar_password(usuario_id):
    if current_user.rol != 'admin':
        return redirect(url_for('dashboard'))
    
    trabajador = Usuario.query.get_or_404(usuario_id)
    nueva_password = request.form.get('nueva_password')
    
    if not nueva_password or len(nueva_password) < 4:
        flash('La contraseña debe tener al menos 4 caracteres.')
        return redirect(url_for('admin_dashboard'))
        
    trabajador.set_password(nueva_password)
    db.session.commit()
    flash(f'Contraseña de "{trabajador.username}" actualizada a: {nueva_password}')
    return redirect(url_for('admin_dashboard'))

# NUEVA RUTA: Para guardar la configuración del horario
@app.route('/admin/actualizar_horario', methods=['POST'])
@login_required
def actualizar_horario():
    if current_user.rol != 'admin':
        return redirect(url_for('dashboard'))
    
    hora_entrada = request.form.get('hora_entrada')
    hora_salida = request.form.get('hora_salida')
    
    config = Configuracion.query.first()
    if not config:
        config = Configuracion()
        db.session.add(config)
        
    config.hora_entrada = hora_entrada
    config.hora_salida = hora_salida
    db.session.commit()
    
    flash('Horario de jornada actualizado correctamente.')
    return redirect(url_for('admin_dashboard'))

def init_db():
    with app.app_context():
        db.create_all()
        if not Usuario.query.filter_by(username='admin').first():
            admin = Usuario(username='admin', rol='admin')
            admin.set_password('admin123')
            db.session.add(admin)
            db.session.commit()

init_db()

if __name__ == '__main__':
    app.run(debug=True)
