from flask import Flask, render_template, request, redirect, session
import os

app = Flask(__name__)
app.secret_key = "noctachat-secreto-123"

DATABASE_URL = os.environ.get("DATABASE_URL")
IS_POSTGRES = bool(DATABASE_URL)

def get_db():
    if IS_POSTGRES:
        import psycopg2
        import psycopg2.extras
        conn = psycopg2.connect(DATABASE_URL)
        conn.cursor_factory = psycopg2.extras.RealDictCursor
        # Guardamos si es postgres para luego
        conn.is_postgres = True
        return conn
    else:
        import sqlite3
        conn = sqlite3.connect("noctachat.db")
        conn.row_factory = sqlite3.Row
        conn.is_postgres = False
        return conn

def q(sql):
    # Convierte los ? a %s si estamos en Postgres
    if IS_POSTGRES:
        return sql.replace("?", "%s")
    return sql

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS usuarios (nombre TEXT PRIMARY KEY, clave TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS mensajes_general (sala TEXT, usuario TEXT, texto TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS grupos (nombre TEXT PRIMARY KEY, creador TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS mensajes_grupo (grupo TEXT, usuario TEXT, texto TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS salas (creador TEXT PRIMARY KEY, nombre TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS mensajes_sala (creador TEXT, usuario TEXT, texto TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS amigos (yo TEXT, amigo TEXT, PRIMARY KEY(yo, amigo))")
    cur.execute("CREATE TABLE IF NOT EXISTS solicitudes (para TEXT, de TEXT, PRIMARY KEY(para, de))")
    cur.execute("CREATE TABLE IF NOT EXISTS privados (clave TEXT, usuario TEXT, texto TEXT)")
    conn.commit()
    cur.close()
    conn.close()

init_db()

def clave_privada(u1, u2):
    return "|".join(sorted([u1, u2]))

# Helper para que funcione igual en los dos
def ex(conn, sql, params=()):
    cur = conn.cursor()
    cur.execute(q(sql), params)
    return cur

@app.route("/")
def inicio():
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    grupos = ex(conn, "SELECT nombre FROM grupos").fetchall()
    salas = ex(conn, "SELECT * FROM salas").fetchall()
    mis_amigos = [r["amigo"] for r in ex(conn, "SELECT amigo FROM amigos WHERE yo=?", (yo,)).fetchall()]
    mis_solicitudes = [r["de"] for r in ex(conn, "SELECT de FROM solicitudes WHERE para=?", (yo,)).fetchall()]
    conn.close()
    grupos_dict = {r["nombre"]: {} for r in grupos}
    salas_dict = {r["creador"]: {"nombre": r["nombre"]} for r in salas}
    return render_template("index.html", usuario=yo, grupos=grupos_dict, salas=salas_dict, mis_amigos=mis_amigos, mis_solicitudes=mis_solicitudes)

@app.route("/registro", methods=["GET", "POST"])
def registro():
    if request.method == "POST":
        nombre = request.form.get("usuario")
        clave = request.form.get("clave")
        if not nombre or not clave:
            return "Faltan datos, vuelve atras"
        conn = get_db()
        existe = ex(conn, "SELECT * FROM usuarios WHERE nombre=?", (nombre,)).fetchone()
        if existe:
            conn.close()
            return "Ese usuario ya existe, vuelve atras"
        ex(conn, "INSERT INTO usuarios VALUES (?,?)", (nombre, clave))
        conn.commit()
        conn.close()
        session["usuario"] = nombre
        return redirect("/")
    return render_template("registro.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        nombre = request.form.get("usuario")
        clave = request.form.get("clave")
        conn = get_db()
        user = ex(conn, "SELECT * FROM usuarios WHERE nombre=? AND clave=?", (nombre, clave)).fetchone()
        conn.close()
        if user:
            session["usuario"] = nombre
            return redirect("/")
        return "Usuario o contrasena mal, vuelve atras"
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.pop("usuario", None)
    return redirect("/login")

@app.route("/general1", methods=["GET", "POST"])
def general1():
    return chat_general("general1", "General 1")

@app.route("/general2", methods=["GET", "POST"])
def general2():
    return chat_general("general2", "General 2")

def chat_general(sala, titulo):
    if "usuario" not in session:
        return redirect("/login")
    conn = get_db()
    if request.method == "POST":
        texto = request.form.get("mensaje")
        if texto:
            ex(conn, "INSERT INTO mensajes_general VALUES (?,?,?)", (sala, session["usuario"], texto))
            conn.commit()
        conn.close()
        return redirect(f"/{sala}")
    lista = ex(conn, "SELECT usuario, texto FROM mensajes_general WHERE sala=?", (sala,)).fetchall()
    conn.close()
    return render_template("chat.html", nombre=titulo, lista=lista, ruta=f"/{sala}", usuario=session["usuario"])

@app.route("/crear_grupo", methods=["GET", "POST"])
def crear_grupo():
    if "usuario" not in session:
        return redirect("/login")
    if request.method == "POST":
        nombre = request.form.get("nombre")
        conn = get_db()
        existe = ex(conn, "SELECT * FROM grupos WHERE nombre=?", (nombre,)).fetchone()
        if existe:
            conn.close()
            return "Ese grupo ya existe"
        ex(conn, "INSERT INTO grupos VALUES (?,?)", (nombre, session["usuario"]))
        conn.commit()
        conn.close()
        return redirect("/")
    return render_template("crear_grupo.html")

@app.route("/crear_sala", methods=["GET", "POST"])
def crear_sala():
    if "usuario" not in session:
        return redirect("/login")
    conn = get_db()
    existe = ex(conn, "SELECT * FROM salas WHERE creador=?", (session["usuario"],)).fetchone()
    if existe:
        conn.close()
        return "Ya tienes tu Sala Grande creada, solo puedes tener 1"
    if request.method == "POST":
        nombre = request.form.get("nombre")
        if nombre:
            ex(conn, "INSERT INTO salas VALUES (?,?)", (session["usuario"], nombre))
            conn.commit()
            conn.close()
            return redirect("/")
    conn.close()
    return render_template("crear_sala.html")

@app.route("/grupo/<nombre>", methods=["GET", "POST"])
def ver_grupo(nombre):
    if "usuario" not in session:
        return redirect("/login")
    conn = get_db()
    existe = ex(conn, "SELECT * FROM grupos WHERE nombre=?", (nombre,)).fetchone()
    if not existe:
        conn.close()
        return "Ese grupo no existe"
    if request.method == "POST":
        texto = request.form.get("mensaje")
        if texto:
            ex(conn, "INSERT INTO mensajes_grupo VALUES (?,?,?)", (nombre, session["usuario"], texto))
            conn.commit()
        conn.close()
        return redirect(f"/grupo/{nombre}")
    lista = ex(conn, "SELECT usuario, texto FROM mensajes_grupo WHERE grupo=?", (nombre,)).fetchall()
    conn.close()
    return render_template("chat.html", nombre=f"Grupo: {nombre}", lista=lista, ruta=f"/grupo/{nombre}", usuario=session["usuario"])

@app.route("/sala/<creador>", methods=["GET", "POST"])
def ver_sala(creador):
    if "usuario" not in session:
        return redirect("/login")
    conn = get_db()
    sala = ex(conn, "SELECT * FROM salas WHERE creador=?", (creador,)).fetchone()
    if not sala:
        conn.close()
        return "Esa sala no existe"
    if request.method == "POST":
        texto = request.form.get("mensaje")
        if texto:
            ex(conn, "INSERT INTO mensajes_sala VALUES (?,?,?)", (creador, session["usuario"], texto))
            conn.commit()
        conn.close()
        return redirect(f"/sala/{creador}")
    lista = ex(conn, "SELECT usuario, texto FROM mensajes_sala WHERE creador=?", (creador,)).fetchall()
    conn.close()
    return render_template("chat.html", nombre=f"Sala de {creador}: {sala['nombre']}", lista=lista, ruta=f"/sala/{creador}", usuario=session["usuario"])

@app.route("/amigos")
def ver_amigos():
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    mis_amigos = [r["amigo"] for r in ex(conn, "SELECT amigo FROM amigos WHERE yo=?", (yo,)).fetchall()]
    mis_solicitudes = [r["de"] for r in ex(conn, "SELECT de FROM solicitudes WHERE para=?", (yo,)).fetchall()]
    usuarios = [r["nombre"] for r in ex(conn, "SELECT nombre FROM usuarios").fetchall()]
    conn.close()
    return render_template("amigos.html", usuario=yo, mis_amigos=mis_amigos, mis_solicitudes=mis_solicitudes, usuarios=usuarios)

@app.route("/anadir/<nombre>")
def anadir_amigo(nombre):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    if nombre == yo:
        return "No te puedes anadir a ti mismo"
    conn = get_db()
    if not ex(conn, "SELECT * FROM usuarios WHERE nombre=?", (nombre,)).fetchone():
        conn.close()
        return "Ese usuario no existe"
    if ex(conn, "SELECT * FROM amigos WHERE yo=? AND amigo=?", (yo, nombre)).fetchone():
        conn.close()
        return "Ya sois amigos"
    if ex(conn, "SELECT * FROM solicitudes WHERE para=? AND de=?", (nombre, yo)).fetchone():
        conn.close()
        return "Ya le mandaste solicitud"
    ex(conn, "INSERT INTO solicitudes VALUES (?,?)", (nombre, yo))
    conn.commit()
    conn.close()
    return redirect("/amigos")

@app.route("/aceptar/<nombre>")
def aceptar_amigo(nombre):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    if ex(conn, "SELECT * FROM solicitudes WHERE para=? AND de=?", (yo, nombre)).fetchone():
        ex(conn, "DELETE FROM solicitudes WHERE para=? AND de=?", (yo, nombre))
        if IS_POSTGRES:
            ex(conn, "INSERT INTO amigos VALUES (?,?) ON CONFLICT DO NOTHING", (yo, nombre))
            ex(conn, "INSERT INTO amigos VALUES (?,?) ON CONFLICT DO NOTHING", (nombre, yo))
        else:
            ex(conn, "INSERT OR IGNORE INTO amigos VALUES (?,?)", (yo, nombre))
            ex(conn, "INSERT OR IGNORE INTO amigos VALUES (?,?)", (nombre, yo))
        conn.commit()
    conn.close()
    return redirect("/amigos")

@app.route("/rechazar/<nombre>")
def rechazar_amigo(nombre):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    ex(conn, "DELETE FROM solicitudes WHERE para=? AND de=?", (yo, nombre))
    conn.commit()
    conn.close()
    return redirect("/amigos")

@app.route("/privado/<otro>", methods=["GET", "POST"])
def privado(otro):
    if "usuario" not in session:
        return redirect("/login")
    yo = session["usuario"]
    conn = get_db()
    if not ex(conn, "SELECT * FROM amigos WHERE yo=? AND amigo=?", (yo, otro)).fetchone():
        conn.close()
        return "Solo puedes hablar en privado con tus amigos. Anadelo primero."
    clave = clave_privada(yo, otro)
    if request.method == "POST":
        texto = request.form.get("mensaje")
        if texto:
            ex(conn, "INSERT INTO privados VALUES (?,?,?)", (clave, yo, texto))
            conn.commit()
        conn.close()
        return redirect(f"/privado/{otro}")
    lista = ex(conn, "SELECT usuario, texto FROM privados WHERE clave=?", (clave,)).fetchall()
    conn.close()
    return render_template("chat.html", nombre=f"Privado con {otro}", lista=lista, ruta=f"/privado/{otro}", usuario=yo)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)