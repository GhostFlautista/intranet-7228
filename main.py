import os
import hashlib
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime, time
from zoneinfo import ZoneInfo
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATABASE_URL = os.environ.get("DATABASE_URL")

def get_db():
    return psycopg2.connect(DATABASE_URL, sslmode="require", cursor_factory=RealDictCursor)

def encriptar(clave: str) -> str:
    return hashlib.sha256(clave.encode("utf-8")).hexdigest()

def iniciar_bd():
    if not DATABASE_URL:
        return
    conn = get_db()
    c = conn.cursor()
    c.execute(
        "CREATE TABLE IF NOT EXISTS perfiles ("
        "usuario VARCHAR(50) PRIMARY KEY, nombre VARCHAR(150), dni VARCHAR(15), "
        "telefono VARCHAR(20), correo VARCHAR(120), direccion TEXT, foto TEXT)"
    )
    usuarios_base = [
        ("00000001", "Mike Sánchez", "MikeSanchez", encriptar("STEve123*"), "Administrador"),
        ("00000002", "Gonzalo Sembrera", "GonzaloSembrera", encriptar("GonzaSem123*"), "Auxiliar"),
        ("00000003", "Auxiliar de Turno", "auxiliar01", encriptar("Aux7228*"), "Auxiliar"),
        ("00000004", "Sr. Carlos Quispe (Apoderado)", "PadreQuispe", encriptar("Padre7228*"), "Apoderado")
    ]
    for dni, nombre, usr, clave, rol in usuarios_base:
        c.execute(
            "INSERT INTO usuarios (dni, nombre_completo, usuario, clave_hash, rol) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (usuario) DO NOTHING",
            (dni, nombre, usr, clave, rol)
        )
    conn.commit()
    c.close()
    conn.close()

iniciar_bd()

def evaluar_turno_y_estado(hora_actual: time, turno: str) -> str:
    if turno == "Tarde":
        return "Puntual" if hora_actual <= time(13, 5, 59) else "Tardanza"
    return "Puntual" if hora_actual <= time(8, 5, 59) else "Tardanza"

class LoginReq(BaseModel):
    usuario: str
    clave: str

class NuevoUsuarioReq(BaseModel):
    solicitante: str = ""
    usuario: str
    clave: str
    nombre: str
    rol: str
    dni: str = ""
    codigo_hijo: str = ""

class AsistenciaReq(BaseModel):
    codigo: str
    registrado_por: str = "Sistema"
    hora_reloj: str = ""
    turno: str = "Mañana"

class PerfilModel(BaseModel):
    usuario: str
    nombre: str = ""
    dni: str = ""
    telefono: str = ""
    correo: str = ""
    direccion: str = ""
    foto: str = ""

@app.get("/", response_class=HTMLResponse)
def ver_intranet():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()

@app.get("/escudo.png")
def ver_escudo():
    return FileResponse("escudo.png" if os.path.exists("escudo.png") else "escudo.jpg")

@app.get("/banner_navidad.jpg")
def ver_banner():
    return FileResponse("banner_navidad.jpg" if os.path.exists("banner_navidad.jpg") else "banner_navidad.png")

@app.get("/peruano_canadiense.jpg")
def ver_fondo_colegio():
    return FileResponse("peruano_canadiense.jpg")

@app.get("/fondo_app.jpg")
def ver_fondo_app():
    return FileResponse("fondo_app.jpg" if os.path.exists("fondo_app.jpg") else "fondo_app.png")

@app.get("/html5-qrcode.min.js")
def ver_libreria_qr():
    return FileResponse("html5-qrcode.min.js", media_type="application/javascript")

@app.get("/manifest.json")
def ver_manifest():
    return FileResponse("manifest.json", media_type="application/manifest+json")

@app.get("/sw.js")
def ver_sw():
    return FileResponse("sw.js", media_type="application/javascript")

@app.post("/api/login")
def login(datos: LoginReq):
    conn = get_db()
    c = conn.cursor()
    c.execute(
        "SELECT nombre_completo, rol FROM usuarios WHERE usuario = %s AND clave_hash = %s AND activo = TRUE",
        (datos.usuario, encriptar(datos.clave))
    )
    user = c.fetchone()
    c.close()
    conn.close()
    if not user:
        return {"ok": False, "mensaje": "Usuario o contraseña incorrectos."}
    rol_app = "Padre" if user["rol"] == "Apoderado" else user["rol"]
    return {"ok": True, "usuario": datos.usuario, "nombre": user["nombre_completo"], "rol": rol_app}

@app.post("/api/usuarios")
def crear_usuario(datos: NuevoUsuarioReq):
    if datos.solicitante != "MikeSanchez":
        return {"ok": False, "mensaje": "Solo el administrador puede crear usuarios."}
    conn = get_db()
    c = conn.cursor()
    rol_bd = "Apoderado" if datos.rol == "Padre" else datos.rol
    dni_val = datos.dni.strip() if datos.dni.strip() else datos.usuario[:15]
    try:
        c.execute(
            "INSERT INTO usuarios (dni, nombre_completo, usuario, clave_hash, rol) VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (dni_val, datos.nombre, datos.usuario, encriptar(datos.clave), rol_bd)
        )
        apoderado_id = c.fetchone()["id"]
        if rol_bd == "Apoderado" and datos.codigo_hijo.strip():
            for cod_h in datos.codigo_hijo.split(","):
                cod_limpio = cod_h.strip()
                if cod_limpio:
                    c.execute("SELECT id FROM estudiantes WHERE codigo_qr = %s OR dni = %s", (cod_limpio, cod_limpio))
                    est = c.fetchone()
                    if est:
                        c.execute(
                            "INSERT INTO apoderado_estudiante (apoderado_id, estudiante_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                            (apoderado_id, est["id"])
                        )
        conn.commit()
        return {"ok": True, "mensaje": f"Usuario {datos.usuario} ({datos.rol}) creado correctamente"}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "mensaje": f"Error: {str(e)}"}
    finally:
        c.close()
        conn.close()

@app.get("/api/asistencias")
def listar_asistencias():
    conn = get_db()
    c = conn.cursor()
    c.execute(
        "SELECT ast.id, e.codigo_qr AS codigo, "
        "e.apellidos || ', ' || e.nombres AS nombre, "
        "COALESCE(a.grado || ' ' || a.seccion, 'Sin aula') AS grado, "
        "ast.fecha::text AS fecha, "
        "ast.hora_ingreso::text AS hora, "
        "COALESCE(ast.hora_salida::text, '--:--:--') AS hora_salida, "
        "ast.estado || COALESCE(' (' || ast.observacion || ')', '') AS estado "
        "FROM asistencias ast "
        "JOIN estudiantes e ON ast.estudiante_id = e.id "
        "LEFT JOIN aulas a ON e.aula_id = a.id "
        "ORDER BY ast.fecha DESC, ast.hora_ingreso DESC"
    )
    filas = c.fetchall()
    c.close()
    conn.close()
    return {"ok": True, "registros": [dict(f) for f in filas]}

@app.post("/api/asistencia")
def registrar_asistencia(datos: AsistenciaReq):
    ahora_peru = datetime.now(ZoneInfo("America/Lima"))
    fecha_actual = ahora_peru.date()
    try:
        hora_actual = datetime.strptime(datos.hora_reloj.strip(), "%H:%M:%S").time()
    except Exception:
        hora_actual = ahora_peru.time().replace(microsecond=0)

    hora_str = hora_actual.strftime("%H:%M:%S")
    codigo_buscado = datos.codigo.strip()

    conn = get_db()
    c = conn.cursor()
    c.execute(
        "SELECT e.id, e.codigo_qr, e.apellidos || ', ' || e.nombres AS nombre_completo, "
        "COALESCE(a.grado || ' ' || a.seccion || ' - ' || a.nivel, 'Sin aula') AS aula "
        "FROM estudiantes e LEFT JOIN aulas a ON e.aula_id = a.id "
        "WHERE e.codigo_qr = %s OR e.dni = %s",
        (codigo_buscado, codigo_buscado)
    )
    alumno = c.fetchone()

    if not alumno:
        c.close()
        conn.close()
        return {"ok": False, "mensaje": f"Código QR o DNI no registrado: {codigo_buscado}"}

    c.execute("SELECT id FROM usuarios WHERE usuario = %s", (datos.registrado_por,))
    reg_usr = c.fetchone()
    reg_id = reg_usr["id"] if reg_usr else None

    try:
        # Verificar si el alumno ya tiene registro hoy
        c.execute(
            "SELECT id, hora_ingreso, hora_salida, estado FROM asistencias WHERE estudiante_id = %s AND fecha = %s",
            (alumno["id"], fecha_actual)
        )
        reg_hoy = c.fetchone()

        # CASO A: Primer escaneo del día -> Registrar ENTRADA
        if not reg_hoy:
            estado = evaluar_turno_y_estado(hora_actual, datos.turno)
            c.execute(
                "INSERT INTO asistencias (estudiante_id, fecha, hora_ingreso, estado, registrado_por, observacion) "
                "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (alumno["id"], fecha_actual, hora_actual, estado, reg_id, f"Turno {datos.turno}")
            )
            nuevo_id = c.fetchone()["id"]
            conn.commit()
            return {
                "ok": True,
                "id": nuevo_id,
                "codigo": alumno["codigo_qr"],
                "nombre": alumno["nombre_completo"],
                "grado": alumno["aula"],
                "hora": hora_str,
                "estado": f"ENTRADA - {estado} (Turno {datos.turno})"
            }

        # CASO B: Ya tiene ENTRADA y SALIDA -> Bloqueado hasta mañana
        if reg_hoy["hora_salida"] is not None:
            return {
                "ok": False,
                "mensaje": f"Bloqueado hasta mañana: {alumno['nombre_completo']} ya registró entrada ({reg_hoy['hora_ingreso']}) y salida ({reg_hoy['hora_salida']}) hoy."
            }

        # CASO C: Tiene ENTRADA pero aún no SALIDA -> Calcular si pasaron 30 minutos
        dt_ingreso = datetime.combine(fecha_actual, reg_hoy["hora_ingreso"])
        dt_actual = datetime.combine(fecha_actual, hora_actual)
        segundos_pasados = (dt_actual - dt_ingreso).total_seconds()

        if segundos_pasados < 1800:  # 1800 segundos = 30 minutos
            minutos_faltan = int((1800 - segundos_pasados) // 60) + 1
            return {
                "ok": False,
                "mensaje": f"QR bloqueado por seguridad: faltan {minutos_faltan} min para poder marcar salida de {alumno['nombre_completo']}."
            }

        # Pasaron >= 30 minutos -> Registrar SALIDA automáticamente y bloquear hasta mañana
        c.execute(
            "UPDATE asistencias SET hora_salida = %s, observacion = COALESCE(observacion, '') || ' | Salida: ' || %s WHERE id = %s",
            (hora_actual, hora_str, reg_hoy["id"])
        )
        conn.commit()
        return {
            "ok": True,
            "id": reg_hoy["id"],
            "codigo": alumno["codigo_qr"],
            "nombre": alumno["nombre_completo"],
            "grado": alumno["aula"],
            "hora": hora_str,
            "estado": f"SALIDA REGISTRADA ({hora_str}) - Bloqueado hasta mañana"
        }
    finally:
        c.close()
        conn.close()


@app.delete("/api/asistencia/{asistencia_id}")
def eliminar_asistencia(asistencia_id: int, solicitante: str = "", tipo: str = "todo"):
    if solicitante != "MikeSanchez":
        return {"ok": False, "mensaje": "Solo el administrador MikeSanchez puede eliminar registros."}
    conn = get_db()
    c = conn.cursor()
    if tipo == "salida":
        c.execute(
            "UPDATE asistencias SET hora_salida = NULL, "
            "observacion = SPLIT_PART(COALESCE(observacion, ''), ' | Salida:', 1) "
            "WHERE id = %s RETURNING id",
            (asistencia_id,)
        )
        act = c.fetchone()
        conn.commit()
        c.close()
        conn.close()
        if not act:
            return {"ok": False, "mensaje": "No se encontró el registro."}
        return {"ok": True, "mensaje": "Salida eliminada. El ingreso del alumno se mantiene."}
    else:
        c.execute("DELETE FROM asistencias WHERE id = %s RETURNING id", (asistencia_id,))
        borrado = c.fetchone()
        conn.commit()
        c.close()
        conn.close()
        if not borrado:
            return {"ok": False, "mensaje": "El registro no existe o ya fue eliminado."}
        return {"ok": True, "mensaje": "Registro completo eliminado de la base de datos."}

@app.get("/api/padre/asistencias/{usuario_padre}")
def obtener_asistencias_padre(usuario_padre: str):
    conn = get_db()
    c = conn.cursor()
    c.execute(
        "SELECT ast.id, e.codigo_qr AS codigo, e.apellidos || ', ' || e.nombres AS nombre, "
        "COALESCE(a.grado || ' ' || a.seccion, '') AS grado, "
        "ast.fecha::text AS fecha, ast.hora_ingreso::text AS hora, ast.estado "
        "FROM asistencias ast "
        "JOIN apoderado_estudiante ae ON ast.estudiante_id = ae.estudiante_id "
        "JOIN usuarios u ON ae.apoderado_id = u.id "
        "JOIN estudiantes e ON e.id = ast.estudiante_id "
        "LEFT JOIN aulas a ON e.aula_id = a.id "
        "WHERE u.usuario = %s ORDER BY ast.id DESC LIMIT 20",
        (usuario_padre,)
    )
    filas = c.fetchall()
    c.close()
    conn.close()
    return {"ok": True, "registros": [dict(f) for f in filas]}

@app.get("/api/version")
def verificar_version():
    return {
        "version": "3.4",
        "obligatoria": False,
        "mensaje": "Conectado a Neon PostgreSQL.",
        "url_apk": "https://github.com"
    }

@app.get("/api/perfil/{usuario}")
def obtener_perfil(usuario: str):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT nombre, dni, telefono, correo, direccion, foto FROM perfiles WHERE usuario = %s", (usuario,))
    fila = c.fetchone()
    if not fila:
        c.execute("SELECT nombre_completo, dni, telefono, correo FROM usuarios WHERE usuario = %s", (usuario,))
        u = c.fetchone()
        c.close()
        conn.close()
        return {
            "ok": True,
            "perfil": {
                "nombre": u["nombre_completo"] if u else "",
                "dni": u["dni"] if u else "",
                "telefono": u["telefono"] or "" if u else "",
                "correo": u["correo"] or "" if u else "",
                "direccion": "",
                "foto": ""
            }
        }
    c.close()
    conn.close()
    return {
        "ok": True,
        "perfil": {
            "nombre": fila["nombre"] or "",
            "dni": fila["dni"] or "",
            "telefono": fila["telefono"] or "",
            "correo": fila["correo"] or "",
            "direccion": fila["direccion"] or "",
            "foto": fila["foto"] or ""
        }
    }

@app.post("/api/perfil")
def guardar_perfil(datos: PerfilModel):
    conn = get_db()
    c = conn.cursor()
    c.execute(
        "INSERT INTO perfiles (usuario, nombre, dni, telefono, correo, direccion, foto) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (usuario) DO UPDATE SET "
        "nombre=EXCLUDED.nombre, dni=EXCLUDED.dni, telefono=EXCLUDED.telefono, "
        "correo=EXCLUDED.correo, direccion=EXCLUDED.direccion, foto=EXCLUDED.foto",
        (datos.usuario, datos.nombre, datos.dni, datos.telefono, datos.correo, datos.direccion, datos.foto)
    )
    conn.commit()
    c.close()
    conn.close()
    return {"ok": True, "mensaje": "Perfil actualizado"}

@app.delete("/api/asistencia/{asistencia_id}")
def eliminar_asistencia(asistencia_id: int, solicitante: str = "", tipo: str = "todo"):
    if solicitante != "MikeSanchez":
        return {"ok": False, "mensaje": "Solo el administrador MikeSanchez puede eliminar registros."}
    conn = get_db()
    c = conn.cursor()
    if tipo == "salida":
        c.execute(
            "UPDATE asistencias SET hora_salida = NULL, "
            "observacion = SPLIT_PART(COALESCE(observacion, ''), ' | Salida:', 1) "
            "WHERE id = %s RETURNING id",
            (asistencia_id,)
        )
        act = c.fetchone()
        conn.commit()
        c.close()
        conn.close()
        if not act:
            return {"ok": False, "mensaje": "No se encontró el registro."}
        return {"ok": True, "mensaje": "Salida eliminada. El ingreso del alumno se mantiene."}
    else:
        c.execute("DELETE FROM asistencias WHERE id = %s RETURNING id", (asistencia_id,))
        borrado = c.fetchone()
        conn.commit()
        c.close()
        conn.close()
        if not borrado:
            return {"ok": False, "mensaje": "El registro no existe o ya fue eliminado."}
        return {"ok": True, "mensaje": "Registro completo eliminado de la base de datos."}
