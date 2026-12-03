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
    c.execute("ALTER TABLE asistencias ADD COLUMN IF NOT EXISTS visible_inicio BOOLEAN DEFAULT TRUE")
    conn.commit()
    c.close()
    conn.close()

iniciar_bd()

def evaluar_turno_y_estado(hora_actual: time, turno: str) -> str:
    if turno == "Tarde":
        return "Puntual" if hora_actual <= time(13, 5, 59) else "Tardanza"
    return "Puntual" if hora_actual <= time(7, 45, 59) else "Tardanza"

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
def crear_usuario_api(datos: dict):
    clave_nueva = (datos.get("clave") or "").strip()
    if (len(clave_nueva) < 8 or
        not re.search(r"[A-Z]", clave_nueva) or
        not re.search(r"[a-z]", clave_nueva) or
        not re.search(r"[^A-Za-z0-9]", clave_nueva)):
        return {"ok": False, "mensaje": "La contraseña debe tener mínimo 8 caracteres, una mayúscula, una minúscula y un carácter especial."}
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
def listar_asistencias(fecha: str = "", grado: str = "", turno: str = ""):
    conn = get_db()
    c = conn.cursor()
    sql = """
        SELECT ast.id,
               TO_CHAR(ast.fecha, 'YYYY-MM-DD') AS fecha,
               TO_CHAR(ast.hora_entrada, 'HH24:MI:SS') AS hora,
               COALESCE(TO_CHAR(ast.hora_salida, 'HH24:MI:SS'), '--:--:--') AS hora_salida,
               e.codigo_qr AS codigo,
               e.apellidos || ', ' || e.nombres AS nombre,
               COALESCE(a.grado || ' ' || a.seccion, '') AS grado,
               COALESCE(a.seccion, '') AS seccion,
               ast.estado
        FROM asistencias ast
        JOIN estudiantes e ON ast.estudiante_id = e.id
        LEFT JOIN aulas a ON e.aula_id = a.id
        WHERE COALESCE(ast.visible_inicio, TRUE) = TRUE
    """
    params = []
    if fecha.strip():
        sql += " AND ast.fecha = %s"
        params.append(fecha.strip())
    if grado.strip():
        sql += " AND UPPER(COALESCE(a.grado || ' ' || a.seccion, '')) LIKE %s"
        params.append("%" + grado.strip().upper() + "%")
    if turno.strip().lower() == "mañana":
        sql += " AND UPPER(TRIM(COALESCE(a.seccion, ''))) IN ('A','B','C')"
    elif turno.strip().lower() == "tarde":
        sql += " AND UPPER(TRIM(COALESCE(a.seccion, ''))) IN ('D','E','F')"

    sql += " ORDER BY ast.fecha DESC, ast.hora_entrada DESC LIMIT 500"
    c.execute(sql, tuple(params))
    filas = c.fetchall()
    c.close()
    conn.close()
    return {"ok": True, "registros": filas}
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
            "SELECT id, hora_ingreso, hora_salida, estado FROM asistencias WHERE estudiante_id = %s AND fecha = %s AND COALESCE(visible_inicio, TRUE) = TRUE",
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
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT rol FROM usuarios WHERE usuario = %s AND activo = TRUE", (solicitante,))
    usr = c.fetchone()
    if not usr:
        c.close()
        conn.close()
        return {"ok": False, "mensaje": "Usuario no autorizado."}

    es_admin = (solicitante == "MikeSanchez" or usr["rol"] == "Administrador")

    if tipo == "salida":
        c.execute("SELECT fecha, hora_salida FROM asistencias WHERE id = %s", (asistencia_id,))
        reg = c.fetchone()
        if not reg or not reg["hora_salida"]:
            c.close()
            conn.close()
            return {"ok": False, "mensaje": "El registro no tiene salida marcada."}

        if not es_admin:
            ahora_peru = datetime.now(ZoneInfo("America/Lima")).replace(tzinfo=None)
            dt_salida = datetime.combine(reg["fecha"], reg["hora_salida"])
            if (ahora_peru - dt_salida).total_seconds() > 21600:
                c.close()
                conn.close()
                return {"ok": False, "mensaje": "Tiempo agotado: pasaron más de 6 horas desde la salida. Solo el administrador puede borrarla."}

        c.execute(
            "UPDATE asistencias SET hora_salida = NULL, "
            "observacion = SPLIT_PART(COALESCE(observacion, ''), ' | Salida:', 1) "
            "WHERE id = %s RETURNING id",
            (asistencia_id,)
        )
        conn.commit()
        c.close()
        conn.close()
        return {"ok": True, "mensaje": "Salida eliminada. El ingreso del alumno se mantiene."}
    else:
        if not es_admin:
            c.close()
            conn.close()
            return {"ok": False, "mensaje": "Solo el administrador MikeSanchez puede ocultar registros."}
        c.execute("UPDATE asistencias SET visible_inicio = FALSE WHERE id = %s RETURNING id", (asistencia_id,))
        oculto = c.fetchone()
        conn.commit()
        c.close()
        conn.close()
        if not oculto:
            return {"ok": False, "mensaje": "No se encontró el registro."}
        return {"ok": True, "mensaje": "Registro ocultado de la vista (se conserva respaldado en la base de datos)."}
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
        "version": "3.5",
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



@app.get("/api/resumen-asistencia")
def resumen_asistencia():
    ahora_peru = datetime.now(ZoneInfo("America/Lima"))
    fecha_hoy = ahora_peru.date()
    conn = get_db()
    c = conn.cursor()

    c.execute("""
        SELECT
            COUNT(*) AS total_general,
            COUNT(*) FILTER (WHERE RIGHT(UPPER(TRIM(COALESCE(a.seccion, ''))), 1) IN ('A','B','C')) AS total_manana,
            COUNT(*) FILTER (WHERE RIGHT(UPPER(TRIM(COALESCE(a.seccion, ''))), 1) IN ('D','E','F')) AS total_tarde
        FROM estudiantes e
        LEFT JOIN aulas a ON e.aula_id = a.id
    """)
    totales = c.fetchone() or {}

    c.execute("""
        SELECT
            COUNT(DISTINCT ast.estudiante_id) FILTER (WHERE ast.estado = 'Puntual') AS puntuales,
            COUNT(DISTINCT ast.estudiante_id) FILTER (WHERE ast.estado LIKE 'Tardanza%%') AS tardanzas,
            COUNT(DISTINCT ast.estudiante_id) AS reg_total,
            COUNT(DISTINCT ast.estudiante_id) FILTER (WHERE RIGHT(UPPER(TRIM(COALESCE(a.seccion, ''))), 1) IN ('A','B','C')) AS reg_manana,
            COUNT(DISTINCT ast.estudiante_id) FILTER (WHERE RIGHT(UPPER(TRIM(COALESCE(a.seccion, ''))), 1) IN ('D','E','F')) AS reg_tarde
        FROM asistencias ast
        JOIN estudiantes e ON ast.estudiante_id = e.id
        LEFT JOIN aulas a ON e.aula_id = a.id
        WHERE ast.fecha = %s AND COALESCE(ast.visible_inicio, TRUE) = TRUE
    """, (fecha_hoy,))
    hoy = c.fetchone() or {}

    tot_gen = int(totales.get("total_general") or 0)
    tot_man = int(totales.get("total_manana") or 0)
    tot_tar = int(totales.get("total_tarde") or 0)

    # Si todas las secciones estuvieran sin clasificar, asignar total_general a mañana para no mostrar 0
    if tot_gen > 0 and tot_man == 0 and tot_tar == 0:
        tot_man = tot_gen

    reg_gen = int(hoy.get("reg_total") or 0)
    reg_man = int(hoy.get("reg_manana") or 0)
    reg_tar = int(hoy.get("reg_tarde") or 0)

    f_tot = max(0, tot_gen - reg_gen)
    f_man = max(0, tot_man - reg_man)
    f_tar = max(0, tot_tar - reg_tar)

    c.close()
    conn.close()

    return {
        "ok": True,
        "fecha": str(fecha_hoy),
        "puntuales": int(hoy.get("puntuales") or 0),
        "tardanzas": int(hoy.get("tardanzas") or 0),
        "faltas": f_tot,
        "faltas_total": f_tot,
        "faltas_manana": f_man,
        "faltas_tarde": f_tar
    }
@app.get("/api/faltas")
def listar_faltas_hoy(turno: str = "", grado: str = ""):
    ahora_peru = datetime.now(ZoneInfo("America/Lima"))
    fecha_hoy = ahora_peru.date()
    conn = get_db()
    c = conn.cursor()
    sql = """
        SELECT e.id,
               e.codigo_qr AS codigo,
               e.apellidos || ', ' || e.nombres AS nombre,
               COALESCE(a.grado || ' ' || a.seccion, '') AS grado,
               COALESCE(a.seccion, '') AS seccion
        FROM estudiantes e
        LEFT JOIN aulas a ON e.aula_id = a.id
        WHERE e.id NOT IN (
            SELECT DISTINCT ast.estudiante_id
            FROM asistencias ast
            WHERE ast.fecha = %s AND COALESCE(ast.visible_inicio, TRUE) = TRUE
        )
    """
    params = [fecha_hoy]
    if turno.strip().lower() in ("mañana", "manana"):
        sql += " AND UPPER(TRIM(COALESCE(a.seccion, ''))) IN ('A','B','C')"
    elif turno.strip().lower() == "tarde":
        sql += " AND UPPER(TRIM(COALESCE(a.seccion, ''))) IN ('D','E','F')"
    if grado.strip():
        sql += " AND UPPER(COALESCE(a.grado || ' ' || a.seccion, '')) LIKE %s"
        params.append("%" + grado.strip().upper() + "%")

    sql += " ORDER BY a.grado, a.seccion, e.apellidos, e.nombres"
    c.execute(sql, tuple(params))
    filas = c.fetchall()
    c.close()
    conn.close()
    return {"ok": True, "fecha": str(fecha_hoy), "faltas": filas}


# === ENDPOINTS DE JUSTIFICACION DE ASISTENCIA ===
@app.get("/api/buscar-estudiantes")
def buscar_estudiantes_justificacion(q: str = ""):
    termino = q.strip()
    if len(termino) < 2:
        return {"ok": True, "estudiantes": []}
    conn = get_db()
    c = conn.cursor()
    like_q = f"%{termino.upper()}%"
    c.execute("""
        SELECT e.id,
               e.codigo_qr AS codigo,
               e.apellidos || ', ' || e.nombres AS nombre_completo,
               COALESCE(a.grado || ' ' || a.seccion, '') AS grado
        FROM estudiantes e
        LEFT JOIN aulas a ON e.aula_id = a.id
        WHERE UPPER(e.apellidos || ' ' || e.nombres) LIKE %s
           OR UPPER(e.nombres || ' ' || e.apellidos) LIKE %s
           OR UPPER(e.codigo_qr) LIKE %s
        ORDER BY e.apellidos, e.nombres
        LIMIT 15
    """, (like_q, like_q, like_q))
    filas = c.fetchall()
    c.close()
    conn.close()
    return {"ok": True, "estudiantes": filas}

@app.post("/api/justificaciones")
def registrar_justificacion_api(datos: dict):
    solicitante = (datos.get("solicitante") or "").strip()
    estudiante_id = datos.get("estudiante_id")
    motivo = (datos.get("motivo") or "").strip()
    archivo_nombre = (datos.get("archivo_nombre") or "").strip()
    archivo_tipo = (datos.get("archivo_tipo") or "").strip()
    archivo_data = (datos.get("archivo_data") or "").strip()
    fecha_just = (datos.get("fecha") or "").strip()

    if not estudiante_id or not motivo:
        return {"ok": False, "mensaje": "Debe seleccionar un alumno y escribir el motivo de la justificación."}

    ahora_peru = datetime.now(ZoneInfo("America/Lima"))
    fecha_obj = datetime.strptime(fecha_just, "%Y-%m-%d").date() if fecha_just else ahora_peru.date()

    conn = get_db()
    c = conn.cursor()

    # Verificar rol del solicitante
    c.execute("SELECT rol FROM usuarios WHERE usuario = %s", (solicitante,))
    u = c.fetchone()
    rol_sol = (u.get("rol") if isinstance(u, dict) else (u[0] if u else "")) or ""
    if solicitante != "MikeSanchez" and rol_sol not in ("Administrador", "Auxiliar"):
        c.close()
        conn.close()
        return {"ok": False, "mensaje": "No tiene permisos para registrar justificaciones."}

    c.execute("""
        CREATE TABLE IF NOT EXISTS justificaciones (
            id SERIAL PRIMARY KEY,
            estudiante_id INTEGER NOT NULL REFERENCES estudiantes(id),
            fecha DATE NOT NULL,
            motivo TEXT NOT NULL,
            archivo_nombre TEXT,
            archivo_tipo TEXT,
            archivo_data TEXT,
            registrado_por VARCHAR(100),
            creado_en TIMESTAMP DEFAULT NOW()
        )
    """)

    c.execute("""
        INSERT INTO justificaciones (estudiante_id, fecha, motivo, archivo_nombre, archivo_tipo, archivo_data, registrado_por)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id
    """, (estudiante_id, fecha_obj, motivo, archivo_nombre or None, archivo_tipo or None, archivo_data or None, solicitante))

    # Si el alumno ya tenía tardanza o registro ese día, actualizar su estado a Justificado
    c.execute("""
        UPDATE asistencias
        SET estado = 'Justificado'
        WHERE estudiante_id = %s AND fecha = %s
    """, (estudiante_id, fecha_obj))

    conn.commit()
    c.close()
    conn.close()
    return {"ok": True, "mensaje": "Justificación registrada correctamente."}
