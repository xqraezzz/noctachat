import os, sqlite3, time, urllib.parse
from flask import Flask, render_template, request, redirect, session, jsonify
import psycopg2
import psycopg2.extras
app = Flask(__name__)
app.secret_key = "noctachat_secreto_123"
DATABASE_URL = os.environ.get("DATABASE_URL")
USE_PG = bool(DATABASE_URL)
OWNER_USERNAME = "cain"
def get_db():
    if USE_PG:
        return psycopg2.connect(DATABASE_URL, sslmode="require", cursor_factory=psycopg2.extras.RealDictCursor)
    conn = sqlite3.connect("nocta.db")
    conn.row_factory = sqlite3.Row
    return conn
def ex(conn, sql, params=()):
    cur = conn.cursor()
    if USE_PG:
        sql = sql.replace("?", "%s")
    cur.execute(sql, params)
    return cur
def init_db():
    conn = get_db()
    if USE_PG:
        id_mensajes = "id SERIAL PRIMARY KEY"
        id_reportes = "id SERIAL PRIMARY KEY"
    else:
        id_mensajes = "id INTEGER PRIMARY KEY AUTOINCREMENT"
        id_reportes = "id INTEGER PRIMARY KEY AUTOINCREMENT"
    ex(conn, "CREATE TABLE IF NOT EXISTS usuarios (usuario TEXT PRIMARY KEY, clave TEXT)")
    ex(conn, f"CREATE TABLE IF NOT EXISTS mensajes ({id_mensajes}, sala TEXT, usuario TEXT, texto TEXT, hora TEXT)")
    ex(conn, "CREATE TABLE IF NOT EXISTS grupos (nombre TEXT PRIMARY KEY, creador TEXT)")
    ex(conn, "CREATE TABLE IF NOT EXISTS grupo_miembros (grupo TEXT, usuario TEXT, PRIMARY KEY (grupo, usuario))")
    ex(conn, "CREATE TABLE IF NOT EXISTS salas (nombre TEXT PRIMARY KEY)")
    ex(conn, "CREATE TABLE IF NOT EXISTS amistades (usuario1 TEXT, usuario2 TEXT, PRIMARY KEY (usuario1, usuario2))")
    ex(conn, "CREATE TABLE IF NOT EXISTS solicitudes (de TEXT, para TEXT, PRIMARY KEY (de, para))")
    ex(conn, "CREATE TABLE IF NOT EXISTS bloqueados (yo TEXT, bloqueado TEXT, PRIMARY KEY (yo, bloqueado))")
    ex(conn, f"CREATE TABLE IF NOT EXISTS reportes ({id_reportes}, de TEXT, contra TEXT, motivo TEXT, fecha TEXT)")
    ex(conn, "CREATE TABLE IF NOT EXISTS perfiles (usuario TEXT PRIMARY KEY, bio TEXT, color TEXT, emoji TEXT, estado TEXT, foto_url TEXT, banner TEXT)")
    ex(conn, "CREATE TABLE IF NOT EXISTS roles (usuario TEXT PRIMARY KEY, rol TEXT)")
    ex(conn, "CREATE TABLE IF NOT EXISTS baneos (usuario TEXT PRIMARY KEY, tipo TEXT, hasta REAL, motivo TEXT, por TEXT)")
    conn.commit()
    for col, tipo in [("estado","TEXT"),("foto_url","TEXT"),("banner","TEXT")]:
        try:
            ex(conn, f"ALTER TABLE perfiles ADD COLUMN {col} {tipo}")
            conn.commit()
        except Exception:
            conn.rollback()
    conn.close()
init_db()
def get_rol(usuario):
    if usuario == OWNER_USERNAME:
        return "owner"
    conn = get_db()
    r = ex(conn, "SELECT rol FROM roles WHERE usuario=?", (usuario,)).fetchone()
    conn.close()
    if r:
        return r["rol"]
    return "user"
def get_all_roles():
    conn = get_db()
    filas = ex(conn, "SELECT usuario, rol FROM roles").fetchall()
    conn.close()
    d = {r["usuario"]: r["rol"] for r in filas}
    d[OWNER_USERNAME] = "owner"
    return d
def esta_baneado(usuario):
    if usuario == OWNER_USERNAME:
        return None
    conn = get_db()
    r = ex(conn, "SELECT * FROM baneos WHERE usuario=?", (usuario,)).fetchone()
    conn.close()
    if not r:
        return None
    if r["tipo"] == "perma":
        return r
    try:
        if r["hasta"] and float(r["hasta"]) > time.time():
            return r
        if r["hasta"] and float(r["hasta"]) <= time.time():
            conn2 = get_db()
            ex(conn2, "DELETE FROM baneos WHERE usuario=?", (usuario,))
            conn2.commit()
            conn2.close()
            return None
    except Exception:
        return None
    return None
def puede_borrar_mensaje(yo, autor_mensaje):
    if yo == autor_mensaje:
        return True
    rol = get_rol(yo)
    if rol in ("owner", "admin", "mod"):
        if autor_mensaje == OWNER_USERNAME:
            return False
        if rol == "mod" and get_rol(autor_mensaje) in ("admin", "owner"):
            return False
        return True
    return False
def mis_grupos(usuario):
    conn = get_db()
    filas = ex(conn, "SELECT grupo FROM grupo_miembros WHERE usuario=?", (usuario,)).fetchall()
    conn.close()
    return [r["grupo"] for r in filas]
def mis_amigos_list(usuario):
    conn = get_db()
    filas = ex(conn, "SELECT usuario2 FROM amistades WHERE usuario1=?", (usuario,)).fetchall()
    conn.close()
    return [r["usuario2"] for r in filas]
def get_perfil(usuario):
    conn = get_db()
    p = ex(conn, "SELECT * FROM perfiles WHERE usuario=?", (usuario,)).fetchone()
    n_amigos = len(ex(conn, "SELECT usuario2 FROM amistades WHERE usuario1=?", (usuario,)).fetchall())
    n_grupos = len(ex(conn, "SELECT grupo FROM grupo_miembros WHERE usuario=?", (usuario,)).fetchall())
    conn.close()
    base = {"usuario": usuario, "bio": "Sin bio todavía", "color": "#7c3aed", "emoji": "🌙", "estado": "En línea", "foto_url": "", "banner": "#1a1a2e", "n_amigos": n_amigos, "n_grupos": n_grupos, "rol": get_rol(usuario)}
    if p:
        try:
            base["bio"] = p["bio"] or base["bio"]
            base["color"] = p["color"] or base["color"]
            base["emoji"] = p["emoji"] or base["emoji"]
            base["estado"] = p["estado"] or base["estado"]
            base["foto_url"] = p["foto_url"] or ""
            base["banner"] = p["banner"] or base["banner"]
        except Exception:
            pass
    return base
def get_all_perfiles():
    conn = get_db()
    filas = ex(conn, "SELECT * FROM perfiles").fetchall()
    conn.close()
    d = {}
    for r in filas:
        try:
            d[r["usuario"]] = {"color": r["color"] or "#7c3aed", "emoji": r["emoji"] or "🌙", "foto_url": r["foto_url"] or "", "estado": r["estado"] or "En línea"}
        except Exception:
            pass
    return d
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = request.form.get("usuario", "").strip()
        c = request.form.get("clave", "")
        b = esta_baneado(u)
        if b:
            if b["tipo"] == "perma":
                return "⛔ Estás baneado permanentemente de NoctaChat. <a href='/login'>Volver</a>"
            else:
                return "⏳ Estás suspendido. Vuelve más tarde. <a href='/login'>Volver</a>"
        conn = get_db()
        fila = ex(conn, "SELECT * FROM usuarios WHERE usuario=? AND clave=?", (u, c)).fetchone()
        conn.close()
        if fila:
            session["usuario"] = u
            return redirect("/global")
        return "Usuario o contraseña incorrectos. <a href='/login'>Volver</a>"
    return render_template("login.html")
@app.route("/registro", methods=["GET", "POST"])
def registro():
    if request.method == "POST":
        u = request.form.get("usuario", "").strip()
        c = request.form.get("clave", "")
        if not u or not c:
            return "Faltan datos. <a href='/registro'>Volver</a>"
        if esta_baneado(u):
            return "⛔ Ese usuario está baneado. <a href='/registro'>Volver</a>"
        conn = get_db()
        existe = ex(conn, "SELECT * FROM usuarios WHERE usuario=?", (u,)).fetchone()
        if existe:
            conn.close()
            return "Ese usuario ya existe. <a href='/registro'>Volver</a>"
        ex(conn, "INSERT INTO usuarios VALUES (?,?)", (u, c))
        ex(conn, "INSERT INTO perfiles (usuario, bio, color, emoji, estado, foto_url, banner) VALUES (?,?,?,?,?,?,?) ON CONFLICT (usuario) DO NOTHING", (u, "Sin bio todavía", "#7c3aed", "🌙", "En línea", "", "#1a1a2e"))
        conn.commit()
        conn.close()
        session["usuario"] = u
        return redirect("/global")
    return render_template("registro.html")
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")
@app.route("/")
def index():
    if "usuario" not in session:
        return redirect("/login")
    return redirect("/global")
@app.route("/perfil")
def mi_perfil():
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    return render_template("perfil.html", usuario=yo, perfil=get_perfil(yo), es_mio=True, roles=get_all_roles(), mi_rol=get_rol(yo))
@app.route("/perfil/<nombre>")
def ver_perfil(nombre):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    return render_template("perfil.html", usuario=yo, perfil=get_perfil(nombre), es_mio=(nombre == yo), roles=get_all_roles(), mi_rol=get_rol(yo))
@app.route("/editar_perfil", methods=["GET", "POST"])
def editar_perfil():
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if request.method == "POST":
        bio = request.form.get("bio", "").strip()[:200]
        color = request.form.get("color", "#7c3aed")
        emoji = request.form.get("emoji", "🌙")
        estado = request.form.get("estado", "En línea")
        foto_url = request.form.get("foto_url", "").strip()[:500]
        banner = request.form.get("banner", "#1a1a2e")
        if foto_url and not foto_url.startswith("https://"):
            foto_url = ""
        conn = get_db()
        existe = ex(conn, "SELECT * FROM perfiles WHERE usuario=?", (yo,)).fetchone()
        if existe:
            ex(conn, "UPDATE perfiles SET bio=?, color=?, emoji=?, estado=?, foto_url=?, banner=? WHERE usuario=?", (bio, color, emoji, estado, foto_url, banner, yo))
        else:
            ex(conn, "INSERT INTO perfiles (usuario, bio, color, emoji, estado, foto_url, banner) VALUES (?,?,?,?,?,?,?)", (yo, bio, color, emoji, estado, foto_url, banner))
        conn.commit()
        conn.close()
        return redirect("/perfil")
    return render_template("editar_perfil.html", usuario=yo, perfil=get_perfil(yo))
@app.route("/global")
def global_page():
    if "usuario" not in session:
        return redirect("/login")
    return render_template("global.html", usuario=session["usuario"], perfiles=get_all_perfiles(), roles=get_all_roles(), mi_rol=get_rol(session["usuario"]), mi_perfil=get_perfil(session["usuario"]))
@app.route("/grupos")
def grupos():
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    return render_template("grupos.html", usuario=yo, grupos=mis_grupos(yo), perfiles=get_all_perfiles(), roles=get_all_roles(), mi_rol=get_rol(yo), mi_perfil=get_perfil(yo))
@app.route("/chats")
def chats():
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    return render_template("chats.html", usuario=yo, mis_amigos=mis_amigos_list(yo), perfiles=get_all_perfiles(), roles=get_all_roles(), mi_rol=get_rol(yo), mi_perfil=get_perfil(yo))
@app.route("/crear_grupo", methods=["GET", "POST"])
def crear_grupo():
    if "usuario" not in session:
        return redirect("/login")
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        yo = session["usuario"]
        if nombre:
            conn = get_db()
            ex(conn, "INSERT INTO grupos (nombre, creador) VALUES (?,?) ON CONFLICT (nombre) DO NOTHING", (nombre, yo))
            ex(conn, "INSERT INTO grupo_miembros (grupo, usuario) VALUES (?,?) ON CONFLICT (grupo, usuario) DO NOTHING", (nombre, yo))
            conn.commit()
            conn.close()
            return redirect("/grupo/" + urllib.parse.quote(nombre))
    return render_template("crear_grupo.html")
@app.route("/crear_sala", methods=["GET", "POST"])
def crear_sala():
    if "usuario" not in session:
        return redirect("/login")
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        if nombre:
            conn = get_db()
            ex(conn, "INSERT INTO salas (nombre) VALUES (?) ON CONFLICT (nombre) DO NOTHING", (nombre,))
            conn.commit()
            conn.close()
            return redirect(f"/sala/{nombre}")
    return render_template("crear_sala.html")
def chat_sala(sala_id, titulo, otro=None, tipo=None):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if esta_baneado(yo):
        return "⛔ Estás baneado / suspendido. <a href='/logout'>Salir</a>"
    conn = get_db()
    if request.method == "POST":
        texto = request.form.get("texto", "").strip()
        ahora = str(time.time())
        if texto and len(texto) <= 2000:
            ex(conn, "INSERT INTO mensajes (sala, usuario, texto, hora) VALUES (?,?,?,?)", (sala_id, yo, texto, ahora))
            conn.commit()
        conn.close()
        if tipo == "grupo":
            return redirect("/grupo/" + urllib.parse.quote(otro))
        if tipo == "sala":
            return redirect(f"/sala/{otro}")
        if sala_id == "general1":
            return redirect("/general1")
        if sala_id == "general2":
            return redirect("/general2")
        return redirect("/global")
    mensajes = ex(conn, "SELECT * FROM mensajes WHERE sala=? ORDER BY id ASC LIMIT 500", (sala_id,)).fetchall()
    conn.close()
    return render_template("chat.html", usuario=yo, titulo=titulo, mensajes=mensajes, otro=otro, tipo=tipo, grupos=mis_grupos(yo), mis_amigos=mis_amigos_list(yo), perfiles=get_all_perfiles(), mi_perfil=get_perfil(yo), roles=get_all_roles(), mi_rol=get_rol(yo))
@app.route("/api/mensajes/<path:sala_id>")
def api_mensajes(sala_id):
    if "usuario" not in session:
        return jsonify([])
    conn = get_db()
    sala_real = urllib.parse.unquote(sala_id)
    filas = ex(conn, "SELECT id, usuario, texto, hora FROM mensajes WHERE sala=? ORDER BY id ASC LIMIT 500", (sala_real,)).fetchall()
    conn.close()
    return jsonify([{"id": r["id"], "usuario": r["usuario"], "texto": r["texto"], "hora": r["hora"]} for r in filas])
@app.route("/general1", methods=["GET", "POST"])
def general1():
    return chat_sala("general1", "General 1")
@app.route("/general2", methods=["GET", "POST"])
def general2():
    return chat_sala("general2", "General 2")
@app.route("/grupo/<path:nombre>", methods=["GET", "POST"])
def grupo_chat(nombre):
    if "usuario" not in session:
        return redirect("/login")
    nombre = urllib.parse.unquote(nombre)
    yo = session["usuario"]
    conn = get_db()
    es_miembro = ex(conn, "SELECT * FROM grupo_miembros WHERE grupo=? AND usuario=?", (nombre, yo)).fetchone()
    if not es_miembro:
        ex(conn, "INSERT INTO grupo_miembros (grupo, usuario) VALUES (?,?) ON CONFLICT (grupo, usuario) DO NOTHING", (nombre, yo))
        conn.commit()
    conn.close()
    return chat_sala(f"grupo:{nombre}", f"Grupo: {nombre}", otro=nombre, tipo="grupo")
@app.route("/sala/<creador>", methods=["GET", "POST"])
def sala_chat(creador):
    if "usuario" not in session:
        return redirect("/login")
    return chat_sala(f"sala:{creador}", f"Sala de {creador}", otro=creador, tipo="sala")
@app.route("/privado/<otro>", methods=["GET", "POST"])
def privado(otro):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if esta_baneado(yo):
        return "⛔ Estás baneado / suspendido. <a href='/logout'>Salir</a>"
    conn = get_db()
    b1 = ex(conn, "SELECT * FROM bloqueados WHERE yo=? AND bloqueado=?", (yo, otro)).fetchone()
    b2 = ex(conn, "SELECT * FROM bloqueados WHERE yo=? AND bloqueado=?", (otro, yo)).fetchone()
    if b1 or b2:
        conn.close()
        return "Esta persona está bloqueada. <a href='/amigos'>Volver</a>"
    sala_id = "priv:" + "|".join(sorted([yo, otro]))
    if request.method == "POST":
        texto = request.form.get("texto", "").strip()
        ahora = str(time.time())
        if texto and len(texto) <= 2000:
            ex(conn, "INSERT INTO mensajes (sala, usuario, texto, hora) VALUES (?,?,?,?)", (sala_id, yo, texto, ahora))
            conn.commit()
        conn.close()
        return redirect(f"/privado/{otro}")
    mensajes = ex(conn, "SELECT * FROM mensajes WHERE sala=? ORDER BY id ASC LIMIT 500", (sala_id,)).fetchall()
    conn.close()
    return render_template("chat.html", usuario=yo, titulo=f"Chat con {otro}", mensajes=mensajes, otro=otro, tipo="privado", grupos=mis_grupos(yo), mis_amigos=mis_amigos_list(yo), perfiles=get_all_perfiles(), mi_perfil=get_perfil(yo), roles=get_all_roles(), mi_rol=get_rol(yo))
@app.route("/mensaje/<int:mid>/borrar")
def borrar_mensaje(mid):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    m = ex(conn, "SELECT * FROM mensajes WHERE id=?", (mid,)).fetchone()
    if not m:
        conn.close()
        return redirect("/global")
    if not puede_borrar_mensaje(yo, m["usuario"]):
        conn.close()
        return "No puedes borrar este mensaje. <a href='/global'>Volver</a>"
    sala = m["sala"]
    ex(conn, "DELETE FROM mensajes WHERE id=?", (mid,))
    conn.commit()
    conn.close()
    if sala.startswith("grupo:"):
        return redirect("/grupo/" + urllib.parse.quote(sala[6:]))
    if sala.startswith("priv:"):
        partes = sala[5:].split("|")
        otro = partes[0] if partes[1] == yo else partes[1]
        return redirect(f"/privado/{otro}")
    if sala.startswith("sala:"):
        return redirect(f"/sala/{sala[5:]}")
    if sala == "general1":
        return redirect("/general1")
    if sala == "general2":
        return redirect("/general2")
    return redirect("/global")
@app.route("/mensaje/<int:mid>/editar", methods=["GET", "POST"])
def editar_mensaje(mid):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    m = ex(conn, "SELECT * FROM mensajes WHERE id=?", (mid,)).fetchone()
    if not m or m["usuario"] != yo:
        conn.close()
        return "Solo puedes editar tus mensajes. <a href='/global'>Volver</a>"
    if request.method == "POST":
        nuevo = request.form.get("texto", "").strip()[:2000]
        if nuevo:
            ex(conn, "UPDATE mensajes SET texto=? WHERE id=?", (nuevo, mid))
            conn.commit()
        sala = m["sala"]
        conn.close()
        if sala.startswith("grupo:"):
            return redirect("/grupo/" + urllib.parse.quote(sala[6:]))
        if sala.startswith("priv:"):
            partes = sala[5:].split("|")
            otro = partes[0] if partes[1] == yo else partes[1]
            return redirect(f"/privado/{otro}")
        if sala.startswith("sala:"):
            return redirect(f"/sala/{sala[5:]}")
        if sala == "general1":
            return redirect("/general1")
        if sala == "general2":
            return redirect("/general2")
        return redirect("/global")
    conn.close()
    return f'''<body style="background:#0b0b14;color:#fff;font-family:Arial;padding:20px"><h2>✏️ Editar mensaje</h2><form method="POST"><textarea name="texto" style="width:100%;height:100px;background:#1c1c33;color:#fff;border:none;border-radius:12px;padding:12px;font-size:16px">{m["texto"]}</textarea><br><br><button style="background:#7c3aed;color:#fff;border:none;padding:12px 20px;border-radius:12px;font-weight:bold">Guardar</button> <a href="/global" style="color:#c4b5fd">Cancelar</a></form></body>'''
@app.route("/amigos")
def amigos():
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    usuarios = [r["usuario"] for r in ex(conn, "SELECT usuario FROM usuarios").fetchall()]
    soli = [r["de"] for r in ex(conn, "SELECT de FROM solicitudes WHERE para=?", (yo,)).fetchall()]
    soli_enviadas = [r["para"] for r in ex(conn, "SELECT para FROM solicitudes WHERE de=?", (yo,)).fetchall()]
    bloqueados = [r["bloqueado"] for r in ex(conn, "SELECT bloqueado FROM bloqueados WHERE yo=?", (yo,)).fetchall()]
    conn.close()
    return render_template("amigos.html", usuario=yo, usuarios=usuarios, mis_amigos=mis_amigos_list(yo), mis_solicitudes=soli, solicitudes_enviadas=soli_enviadas, bloqueados=bloqueados, perfiles=get_all_perfiles(), roles=get_all_roles(), mi_rol=get_rol(yo), mi_perfil=get_perfil(yo))
@app.route("/anadir/<quien>")
def anadir(quien):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if quien != yo and quien != OWNER_USERNAME:
        conn = get_db()
        ex(conn, "INSERT INTO solicitudes (de, para) VALUES (?,?) ON CONFLICT (de, para) DO NOTHING", (yo, quien))
        conn.commit()
        conn.close()
    return redirect("/amigos")
@app.route("/aceptar/<quien>")
def aceptar(quien):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    ex(conn, "DELETE FROM solicitudes WHERE de=? AND para=?", (quien, yo))
    ex(conn, "INSERT INTO amistades (usuario1, usuario2) VALUES (?,?) ON CONFLICT (usuario1, usuario2) DO NOTHING", (yo, quien))
    ex(conn, "INSERT INTO amistades (usuario1, usuario2) VALUES (?,?) ON CONFLICT (usuario1, usuario2) DO NOTHING", (quien, yo))
    conn.commit()
    conn.close()
    return redirect("/amigos")
@app.route("/rechazar/<quien>")
def rechazar(quien):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    ex(conn, "DELETE FROM solicitudes WHERE de=? AND para=?", (quien, yo))
    conn.commit()
    conn.close()
    return redirect("/amigos")
@app.route("/bloquear/<quien>")
def bloquear(quien):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if quien == OWNER_USERNAME:
        return "No puedes bloquear al dueño. <a href='/amigos'>Volver</a>"
    conn = get_db()
    ex(conn, "INSERT INTO bloqueados (yo, bloqueado) VALUES (?,?) ON CONFLICT (yo, bloqueado) DO NOTHING", (yo, quien))
    conn.commit()
    conn.close()
    return redirect("/amigos")
@app.route("/desbloquear/<quien>")
def desbloquear(quien):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    ex(conn, "DELETE FROM bloqueados WHERE yo=? AND bloqueado=?", (yo, quien))
    conn.commit()
    conn.close()
    return redirect("/amigos")
@app.route("/reportar/<quien>")
def reportar(quien):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if quien == OWNER_USERNAME:
        return "No puedes reportar al dueño. <a href='/amigos'>Volver</a>"
    conn = get_db()
    ex(conn, "INSERT INTO reportes (de, contra, motivo, fecha) VALUES (?,?,?,?)", (yo, quien, "reportado", str(time.time())))
    conn.commit()
    conn.close()
    return redirect("/amigos")
@app.route("/grupo/<path:nombre>/invitar", methods=["GET", "POST"])
def invitar_grupo(nombre):
    if "usuario" not in session:
        return redirect("/login")
    nombre = urllib.parse.unquote(nombre)
    yo = session["usuario"]
    conn = get_db()
    es_miembro = ex(conn, "SELECT * FROM grupo_miembros WHERE grupo=? AND usuario=?", (nombre, yo)).fetchone()
    if not es_miembro:
        conn.close()
        return redirect(f"/grupo/{urllib.parse.quote(nombre)}")
    if request.method == "POST":
        invitado = request.form.get("invitado", "").strip()
        if invitado and invitado != yo:
            ex(conn, "INSERT INTO grupo_miembros (grupo, usuario) VALUES (?,?) ON CONFLICT (grupo, usuario) DO NOTHING", (nombre, invitado))
            conn.commit()
        conn.close()
        return redirect(f"/grupo/{urllib.parse.quote(nombre)}")
    todos = [r["usuario"] for r in ex(conn, "SELECT usuario FROM usuarios").fetchall()]
    miembros = [r["usuario"] for r in ex(conn, "SELECT usuario FROM grupo_miembros WHERE grupo=?", (nombre,)).fetchall()]
    conn.close()
    no_miembros = [u for u in todos if u not in miembros]
    return render_template("invitar_grupo.html", usuario=yo, grupo=nombre, usuarios=no_miembros, miembros=miembros, perfiles=get_all_perfiles(), roles=get_all_roles())
@app.route("/grupo/<path:nombre>/invitar/<quien>")
def invitar_uno(nombre, quien):
    if "usuario" not in session:
        return redirect("/login")
    nombre = urllib.parse.unquote(nombre)
    yo = session["usuario"]
    conn = get_db()
    es_miembro = ex(conn, "SELECT * FROM grupo_miembros WHERE grupo=? AND usuario=?", (nombre, yo)).fetchone()
    if not es_miembro:
        conn.close()
        return redirect(f"/grupo/{urllib.parse.quote(nombre)}")
    if quien != yo:
        ex(conn, "INSERT INTO grupo_miembros (grupo, usuario) VALUES (?,?) ON CONFLICT (grupo, usuario) DO NOTHING", (nombre, quien))
        conn.commit()
    conn.close()
    return redirect(f"/grupo/{urllib.parse.quote(nombre)}/invitar")
@app.route("/grupo/<path:nombre>/salir")
def salir_grupo(nombre):
    if "usuario" not in session:
        return redirect("/login")
    nombre = urllib.parse.unquote(nombre)
    yo = session["usuario"]
    conn = get_db()
    ex(conn, "DELETE FROM grupo_miembros WHERE grupo=? AND usuario=?", (nombre, yo))
    conn.commit()
    conn.close()
    return redirect("/grupos")
@app.route("/admin")
def admin_panel():
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if get_rol(yo) not in ("owner", "admin"):
        return "No tienes permiso. <a href='/global'>Volver</a>"
    conn = get_db()
    usuarios = [r["usuario"] for r in ex(conn, "SELECT usuario FROM usuarios").fetchall()]
    baneos = {r["usuario"]: r for r in ex(conn, "SELECT * FROM baneos").fetchall()}
    reportes = ex(conn, "SELECT * FROM reportes ORDER BY id DESC LIMIT 50").fetchall()
    conn.close()
    return render_template("admin.html", usuario=yo, mi_rol=get_rol(yo), usuarios=usuarios, roles=get_all_roles(), baneos=baneos, reportes=reportes, perfiles=get_all_perfiles(), owner=OWNER_USERNAME)
@app.route("/admin/dar_rol/<quien>/<rol>")
def dar_rol(quien, rol):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if get_rol(yo) != "owner":
        return "Solo el dueño puede dar roles. <a href='/admin'>Volver</a>"
    if quien == OWNER_USERNAME or rol not in ("admin", "mod", "user"):
        return redirect("/admin")
    conn = get_db()
    if rol == "user":
        ex(conn, "DELETE FROM roles WHERE usuario=?", (quien,))
    else:
        ex(conn, "INSERT INTO roles (usuario, rol) VALUES (?,?) ON CONFLICT (usuario) DO UPDATE SET rol=excluded.rol", (quien, rol))
    conn.commit()
    conn.close()
    return redirect("/admin")
@app.route("/admin/ban/<quien>")
def ban_perma(quien):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if get_rol(yo) not in ("owner", "admin"):
        return "No tienes permiso."
    if quien == OWNER_USERNAME or (get_rol(quien) == "admin" and get_rol(yo) != "owner"):
        return "No puedes banear a esta persona. <a href='/admin'>Volver</a>"
    conn = get_db()
    ex(conn, "INSERT INTO baneos (usuario, tipo, hasta, motivo, por) VALUES (?,?,?,?,?) ON CONFLICT (usuario) DO UPDATE SET tipo=excluded.tipo, hasta=excluded.hasta, motivo=excluded.motivo, por=excluded.por", (quien, "perma", 9999999999, "Perma ban", yo))
    conn.commit()
    conn.close()
    return redirect("/admin")
@app.route("/admin/suspender/<quien>/<int:horas>")
def suspender(quien, horas):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    mi_rol = get_rol(yo)
    if mi_rol not in ("owner", "admin", "mod"):
        return "No tienes permiso."
    if quien == OWNER_USERNAME:
        return "No puedes suspender al dueño."
    if mi_rol == "mod" and horas > 4:
        horas = 4
    if mi_rol == "mod" and get_rol(quien) in ("admin", "owner"):
        return "Un mod no puede suspender a un admin."
    if mi_rol == "admin" and get_rol(quien) == "admin" and yo != OWNER_USERNAME:
        return "No puedes suspender a otro admin."
    conn = get_db()
    ex(conn, "INSERT INTO baneos (usuario, tipo, hasta, motivo, por) VALUES (?,?,?,?,?) ON CONFLICT (usuario) DO UPDATE SET tipo=excluded.tipo, hasta=excluded.hasta, motivo=excluded.motivo, por=excluded.por", (quien, "suspend", time.time() + horas*3600, f"Suspendido {horas}h", yo))
    conn.commit()
    conn.close()
    return redirect("/admin")
@app.route("/admin/desbanear/<quien>")
def desbanear(quien):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if get_rol(yo) not in ("owner", "admin"):
        return "No tienes permiso."
    conn = get_db()
    ex(conn, "DELETE FROM baneos WHERE usuario=?", (quien,))
    conn.commit()
    conn.close()
    return redirect("/admin")
@app.route("/admin/borrar_grupo/<path:nombre>")
def admin_borrar_grupo(nombre):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if get_rol(yo) not in ("owner", "admin"):
        return "No tienes permiso."
    nombre = urllib.parse.unquote(nombre)
    conn = get_db()
    ex(conn, "DELETE FROM grupo_miembros WHERE grupo=?", (nombre,))
    ex(conn, "DELETE FROM grupos WHERE nombre=?", (nombre,))
    ex(conn, "DELETE FROM mensajes WHERE sala=?", (f"grupo:{nombre}",))
    conn.commit()
    conn.close()
    return redirect("/admin")
@app.route("/admin/eliminar/<quien>")
def admin_eliminar_user(quien):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if get_rol(yo) != "owner":
        return "Solo el dueño puede eliminar usuarios. <a href='/admin'>Volver</a>"
    if quien == OWNER_USERNAME:
        return "No puedes eliminarte a ti mismo, eres el dueño. <a href='/admin'>Volver</a>"
    conn = get_db()
    ex(conn, "DELETE FROM usuarios WHERE usuario=?", (quien,))
    ex(conn, "DELETE FROM perfiles WHERE usuario=?", (quien,))
    ex(conn, "DELETE FROM roles WHERE usuario=?", (quien,))
    ex(conn, "DELETE FROM baneos WHERE usuario=?", (quien,))
    ex(conn, "DELETE FROM amistades WHERE usuario1=? OR usuario2=?", (quien, quien))
    ex(conn, "DELETE FROM solicitudes WHERE de=? OR para=?", (quien, quien))
    ex(conn, "DELETE FROM bloqueados WHERE yo=? OR bloqueado=?", (quien, quien))
    ex(conn, "DELETE FROM grupo_miembros WHERE usuario=?", (quien,))
    ex(conn, "DELETE FROM mensajes WHERE usuario=?", (quien,))
    ex(conn, "DELETE FROM reportes WHERE de=? OR contra=?", (quien, quien))
    conn.commit()
    conn.close()
    return redirect("/admin")
@app.route("/admin/backup")
def admin_backup():
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if get_rol(yo) != "owner":
        return "Solo el dueño puede hacer backup."
    import json
    from flask import Response
    conn = get_db()
    data = {}
    for tabla in ["usuarios","mensajes","grupos","grupo_miembros","salas","amistades","solicitudes","bloqueados","reportes","perfiles","roles","baneos"]:
        try:
            filas = ex(conn, f"SELECT * FROM {tabla}").fetchall()
            data[tabla] = [dict(r) for r in filas]
        except Exception:
            data[tabla] = []
    conn.close()
    txt = json.dumps(data, default=str, indent=2)
    return Response(txt, mimetype="application/json", headers={"Content-Disposition": "attachment; filename=noctachat_backup.json"})
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
