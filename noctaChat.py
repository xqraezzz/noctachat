import os, sqlite3, time, urllib.parse
from flask import Flask, render_template, request, redirect, session, jsonify

app = Flask(__name__)
app.secret_key = "noctachat-secreto-123"

def get_db():
    conn = sqlite3.connect("nocta.db")
    conn.row_factory = sqlite3.Row
    return conn

def ex(conn, sql, params=()):
    cur = conn.cursor()
    cur.execute(sql, params)
    return cur

def init_db():
    conn = get_db()
    ex(conn, "CREATE TABLE IF NOT EXISTS usuarios (usuario TEXT PRIMARY KEY, clave TEXT)")
    ex(conn, "CREATE TABLE IF NOT EXISTS mensajes (sala TEXT, usuario TEXT, texto TEXT, hora REAL)")
    ex(conn, "CREATE TABLE IF NOT EXISTS grupos (nombre TEXT PRIMARY KEY, creador TEXT)")
    ex(conn, "CREATE TABLE IF NOT EXISTS grupo_miembros (grupo TEXT, usuario TEXT)")
    ex(conn, "CREATE TABLE IF NOT EXISTS salas (creador TEXT PRIMARY KEY, nombre TEXT)")
    ex(conn, "CREATE TABLE IF NOT EXISTS amigos (yo TEXT, amigo TEXT)")
    ex(conn, "CREATE TABLE IF NOT EXISTS solicitudes (de TEXT, para TEXT)")
    ex(conn, "CREATE TABLE IF NOT EXISTS bloqueados (yo TEXT, bloqueado TEXT)")
    ex(conn, "CREATE TABLE IF NOT EXISTS reportes (quien TEXT, por TEXT)")
    conn.commit()
    conn.close()
init_db()

def mis_grupos(usuario):
    conn = get_db()
    filas = ex(conn, "SELECT grupo FROM grupo_miembros WHERE usuario=?", (usuario,)).fetchall()
    conn.close()
    return [r["grupo"] for r in filas]

def mis_amigos_list(usuario):
    conn = get_db()
    filas = ex(conn, "SELECT amigo FROM amigos WHERE yo=?", (usuario,)).fetchall()
    conn.close()
    return [r["amigo"] for r in filas]

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = request.form.get("usuario", "").strip()
        c = request.form.get("clave", "")
        conn = get_db()
        fila = ex(conn, "SELECT * FROM usuarios WHERE usuario=? AND clave=?", (u, c)).fetchone()
        conn.close()
        if fila:
            session["usuario"] = u
            return redirect("/")
        return "Usuario o contraseña incorrectos. <a href='/login'>Volver</a>"
    return render_template("login.html")

@app.route("/registro", methods=["GET", "POST"])
def registro():
    if request.method == "POST":
        u = request.form.get("usuario", "").strip()
        c = request.form.get("clave", "")
        if not u or not c:
            return "Faltan datos. <a href='/registro'>Volver</a>"
        conn = get_db()
        existe = ex(conn, "SELECT * FROM usuarios WHERE usuario=?", (u,)).fetchone()
        if existe:
            conn.close()
            return "Ese usuario ya existe. <a href='/registro'>Volver</a>"
        ex(conn, "INSERT INTO usuarios VALUES (?,?)", (u, c))
        conn.commit()
        conn.close()
        session["usuario"] = u
        return redirect("/")
    return render_template("registro.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

@app.route("/")
def index():
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    salas_filas = ex(conn, "SELECT * FROM salas").fetchall()
    salas = {r["creador"]: {"nombre": r["nombre"]} for r in salas_filas}
    soli = ex(conn, "SELECT de FROM solicitudes WHERE para=?", (yo,)).fetchall()
    bloqueados = ex(conn, "SELECT bloqueado FROM bloqueados WHERE yo=?", (yo,)).fetchall()
    conn.close()
    return render_template("index.html", usuario=yo, grupos=mis_grupos(yo), salas=salas, mis_amigos=mis_amigos_list(yo), mis_solicitudes=[r["de"] for r in soli], bloqueados=[r["bloqueado"] for r in bloqueados])

@app.route("/crear_grupo", methods=["GET", "POST"])
def crear_grupo():
    if "usuario" not in session:
        return redirect("/login")
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        yo = session["usuario"]
        if nombre:
            conn = get_db()
            ex(conn, "INSERT OR IGNORE INTO grupos VALUES (?,?)", (nombre, yo))
            ex(conn, "INSERT OR IGNORE INTO grupo_miembros VALUES (?,?)", (nombre, yo))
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
        yo = session["usuario"]
        if nombre:
            conn = get_db()
            ex(conn, "INSERT OR REPLACE INTO salas VALUES (?,?)", (yo, nombre))
            conn.commit()
            conn.close()
            return redirect(f"/sala/{yo}")
    return render_template("crear_sala.html")

def chat_sala(sala_id, titulo, otro=None, tipo=None):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    if request.method == "POST":
        texto = request.form.get("texto", "").strip()
        ahora = time.time()
        # Ya no hay limite de 1.5s que borraba, y limite 2000 no 500
        if texto and len(texto) <= 2000:
            ex(conn, "INSERT INTO mensajes VALUES (?,?,?,?)", (sala_id, yo, texto, ahora))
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
        return redirect("/")
    mensajes = ex(conn, "SELECT * FROM mensajes WHERE sala=? ORDER BY hora ASC LIMIT 500", (sala_id,)).fetchall()
    conn.close()
    # Para que index y chat compartan la misma lista lateral
    return render_template("chat.html", usuario=yo, titulo=titulo, mensajes=mensajes, otro=otro, tipo=tipo, grupos=mis_grupos(yo), salas={}, mis_amigos=mis_amigos_list(yo))

@app.route("/api/mensajes/<path:sala_id>")
def api_mensajes(sala_id):
    if "usuario" not in session:
        return jsonify([])
    conn = get_db()
    # Decodificar sala_id para grupos con espacios
    sala_real = urllib.parse.unquote(sala_id)
    # Si viene como grupo:Nombre, convertir a grupo:Nombre
    filas = ex(conn, "SELECT usuario, texto, hora FROM mensajes WHERE sala=? ORDER BY hora ASC LIMIT 500", (sala_real,)).fetchall()
    conn.close()
    return jsonify([{"usuario": r["usuario"], "texto": r["texto"], "hora": r["hora"]} for r in filas])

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
        ex(conn, "INSERT INTO grupo_miembros VALUES (?,?)", (nombre, yo))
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
    conn = get_db()
    b1 = ex(conn, "SELECT * FROM bloqueados WHERE yo=? AND bloqueado=?", (yo, otro)).fetchone()
    b2 = ex(conn, "SELECT * FROM bloqueados WHERE yo=? AND bloqueado=?", (otro, yo)).fetchone()
    if b1 or b2:
        conn.close()
        return "Esta persona está bloqueada. <a href='/amigos'>Volver</a>"
    sala_id = "priv:" + "|".join(sorted([yo, otro]))
    if request.method == "POST":
        texto = request.form.get("texto", "").strip()
        ahora = time.time()
        if texto and len(texto) <= 2000:
            ex(conn, "INSERT INTO mensajes VALUES (?,?,?,?)", (sala_id, yo, texto, ahora))
            conn.commit()
        conn.close()
        return redirect(f"/privado/{otro}")
    mensajes = ex(conn, "SELECT * FROM mensajes WHERE sala=? ORDER BY hora ASC LIMIT 500", (sala_id,)).fetchall()
    conn.close()
    return render_template("chat.html", usuario=yo, titulo=f"Chat con {otro}", mensajes=mensajes, otro=otro, tipo="privado", grupos=mis_grupos(yo), salas={}, mis_amigos=mis_amigos_list(yo))

@app.route("/amigos")
def amigos():
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    usuarios = [r["usuario"] for r in ex(conn, "SELECT usuario FROM usuarios").fetchall()]
    soli = [r["de"] for r in ex(conn, "SELECT de FROM solicitudes WHERE para=?", (yo,)).fetchall()]
    bloqueados = [r["bloqueado"] for r in ex(conn, "SELECT bloqueado FROM bloqueados WHERE yo=?", (yo,)).fetchall()]
    conn.close()
    return render_template("amigos.html", usuario=yo, usuarios=usuarios, mis_amigos=mis_amigos_list(yo), mis_solicitudes=soli, bloqueados=bloqueados)

@app.route("/anadir/<quien>")
def anadir(quien):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if quien != yo:
        conn = get_db()
        ex(conn, "INSERT OR IGNORE INTO solicitudes VALUES (?,?)", (yo, quien))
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
    ex(conn, "INSERT OR IGNORE INTO amigos VALUES (?,?)", (yo, quien))
    ex(conn, "INSERT OR IGNORE INTO amigos VALUES (?,?)", (quien, yo))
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
    conn = get_db()
    ex(conn, "INSERT OR IGNORE INTO bloqueados VALUES (?,?)", (yo, quien))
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
    conn = get_db()
    ex(conn, "INSERT INTO reportes VALUES (?,?)", (quien, yo))
    conn.commit()
    conn.close()
    return redirect("/amigos")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)