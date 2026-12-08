# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""El ciclo del agente: el modelo responde o pide herramientas; se ejecutan (con permiso si cambian algo) y se le
devuelven los resultados, hasta que termina. Corre en un hilo aparte: la interfaz recibe todo por eventos.

Eventos (tipo, datos):
  estado        {'texto'}                         qué está pasando (arrancando, pensando, reintento...)
  texto         {'texto'}                         respuesta del agente
  herramienta   {'id', 'nombre', 'argumentos'}    empieza una herramienta
  resultado     {'id', 'nombre', 'texto', 'imagenes', 'error', 'segundos'}
  uso           {'contexto', 'ventana', 'exacta', 'entrada', 'salida', 'modelo', 'limites', 'planes'} (ver uso.py)
  error         {'texto'}
  fin           {'uso'}
"""

from __future__ import annotations

import json
import threading
import time

from . import herramientas as H
from . import proveedores as P
from . import uso as U

REGLAS = """Eres el asistente de Chaski GIS by AndeanX dentro de QGIS. Trabajas con herramientas reales sobre el
proyecto abierto y los datos de la PC del usuario.
- Responde en el idioma del usuario (español por defecto), breve y claro, sin relleno.
- Usa las herramientas en lugar de explicar cómo hacerlo a mano, salvo que te pidan la explicación.
- Antes de un trabajo largo, di en una línea qué vas a hacer. Al final, resume qué hiciste y dónde quedó cada archivo.
- Después de cambiar el mapa o un layout, revisa el resultado (qgis_ver_mapa o qgis_ver_layout) y corrige lo que falle.
- No inventes datos, rutas, capas ni fuentes: si algo no existe, dilo y ofrece opciones. Cita la fuente de los datos.
- Nunca sobrescribas datos del usuario: los resultados van a archivos nuevos.
- Si un pedido necesita herramientas que no tienes cargadas, actívalas con chaski_activar_herramientas."""


class Agente:
    def __init__(
        self,
        proveedor: P.Proveedor,
        modelo: str,
        fuente: H.Fuente,
        eventos,
        clave: str = "",
        base: str | None = None,
        modo: str = "ligero",  # "ligero" o "completo"
        permisos: str = "cambios",  # "cambios", "siempre" o "nunca"
        aprobar=None,  # función(nombre, argumentos) -> bool; bloquea hasta que el usuario decide
        vision: bool = True,
        contexto: bool = True,
        max_pasos: int = 30,
        reglas: str | None = None,  # otras reglas (p. ej. las de la ventana de ArcGIS)
        grupos: tuple | None = None,  # grupos de herramientas activos al inicio en el modo ligero
        nota_contexto=None,  # función que describe el proyecto abierto (por defecto, el de QGIS)
    ):
        self.proveedor, self.modelo, self.fuente = proveedor, modelo, fuente
        self.reglas, self.grupos = reglas or REGLAS, tuple(grupos or H.LIGERO)
        self.nota_contexto = nota_contexto or H.contexto_qgis
        self.eventos, self.clave, self.base = eventos, clave, base
        self.modo, self.permisos, self.aprobar = modo, permisos, aprobar
        self.vision, self.contexto, self.max_pasos = vision, contexto, max_pasos
        self.historial: list[dict] = []
        self.activos: set[str] = set(self.grupos)
        self.permitidas_sesion: set[str] = set()
        self.probados: set[str] = set()  # modelos que fallaron en esta sesión
        self._cancelar = threading.Event()
        self.ocupado = False

    # ----------------------------------------------------------------------------------------------- público
    def cancelar(self):
        self._cancelar.set()

    def cancelado(self) -> bool:
        return self._cancelar.is_set()

    def reiniciar(self):
        self.historial.clear()
        self.activos = set(self.grupos)

    def enviar(self, texto: str, imagenes: list[dict] | None = None):
        """Procesa un mensaje del usuario hasta la respuesta final. Pensado para correr en un hilo."""
        self._cancelar.clear()
        self.ocupado = True
        uso_total: dict = {}
        try:
            self.fuente.iniciar(lambda t: self._ev("estado", texto=t))
            nota = self.nota_contexto() if self.contexto else ""
            contenido = f"{texto}\n\n[Contexto actual] {nota}" if nota else texto
            self.historial.append({"role": "user", "content": contenido, "imagenes": imagenes or []})
            for paso in range(self.max_pasos):
                if self.cancelado():
                    self._ev("estado", texto="Detenido")
                    return
                self._ev("estado", texto="Pensando…" if paso == 0 else f"Pensando… (paso {paso + 1})")
                msg = self._completar()
                uso = msg.pop("uso", None) or {}
                for k, v in uso.items():
                    if isinstance(v, (int, float)):
                        uso_total[k] = uso_total.get(k, 0) + v
                self._informar_uso(uso, msg.pop("limites", None))
                msg.pop("fin", None)
                self.historial.append(msg)
                if msg.get("content"):
                    self._ev("texto", texto=msg["content"])
                if not msg.get("tool_calls"):
                    return
                for tc in msg["tool_calls"]:
                    if self.cancelado():
                        self._responder(tc, "El usuario detuvo el trabajo antes de esta herramienta.", error=True)
                        continue
                    self._ejecutar(tc)
            self._ev("estado", texto="")
            self._ev("texto", texto=f"(Llegué al límite de {self.max_pasos} pasos. Escribe «continúa» para seguir.)")
        except P.ErrorProveedor as e:
            self._ev("error", texto=str(e))
        except H.ErrorMCP as e:
            self._ev("error", texto=f"Problema con el servidor de Chaski GIS: {e}")
        except Exception as e:  # noqa: BLE001
            self._ev("error", texto=f"{type(e).__name__}: {e}")
        finally:
            self._cerrar_llamadas_pendientes()
            self.ocupado = False
            self._ev("fin", uso=uso_total)

    # ------------------------------------------------------------------------------------------------ interno
    def _completar(self) -> dict:
        def pedir():
            return P.completar(
                self.proveedor,
                self.clave,
                self.modelo,
                self._sistema(),
                self._historial_compacto(),
                self._herramientas(),
                base=self.base,
                vision=self.vision,
                avisar=lambda t: self._ev("estado", texto=t),
                cancelado=self.cancelado,
            )

        try:
            return pedir()
        except P.ErrorProveedor as e:
            texto = f"{e} {e.detalle}".lower()
            hay_imagenes = any(m.get("imagenes") for m in self.historial)
            if (
                self.vision
                and hay_imagenes
                and e.codigo in (400, 413, 415, 422)
                and any(x in texto for x in ("image", "imagen", "vision", "multimodal", "content type", "image_url"))
            ):
                # modelo sin visión (muchos gratis): sigue sin imágenes en lugar de cortar el trabajo
                self.vision = False
                self._ev("aviso", texto="Este modelo no acepta imágenes: sigo sin mostrarle las capturas del mapa.")
                return pedir()
            otro = self._modelo_alternativo(e)
            if not otro:
                raise
            antes, self.modelo = self.modelo, otro
            motivo = {404: "ya no está disponible", 429: "agotó su cuota gratis"}.get(e.codigo, "está saturado")
            self._ev("aviso", texto=f"El modelo {antes} {motivo}: sigo con {otro}.")
            self._ev("modelo", modelo=otro)
            return self._completar()

    def _modelo_alternativo(self, e) -> str | None:
        """Otro modelo del mismo proveedor cuando el elegido no existe (404), agotó su cuota (429) o está saturado
        (5xx) aun después de los reintentos. Primero los recomendados, luego los que el proveedor ofrece hoy."""
        if e.codigo not in (404, 429, 500, 502, 503, 504, 529) or len(self.probados) >= 4:
            return None
        self.probados.add(self.modelo)
        candidatos = list(self.proveedor.modelos)
        if e.codigo == 404 or not candidatos:
            try:
                vivos = P.listar_modelos(self.proveedor, self.clave, self.base, timeout=10)
                candidatos += [m for m in vivos if m not in candidatos][:8]
            except Exception:  # noqa: BLE001
                pass
        return next((m for m in candidatos if m not in self.probados), None)

    def _informar_uso(self, uso: dict, limites: dict | None):
        """Evento «uso» para el indicador: lo que ocupa ahora la conversación y lo que gastó esta vuelta."""
        ent, sal = U.entrada(uso), U.salida(uso)
        if not (ent or sal or limites):
            return
        tokens, exacta = U.ventana(self.modelo)
        self._ev("uso", modelo=self.modelo, contexto=ent + sal if ent else None, ventana=tokens, exacta=exacta,
                 entrada=ent, salida=sal, limites=limites or {})  # fmt: skip

    def _ev(self, tipo, **datos):
        try:
            self.eventos(tipo, datos)
        except Exception:  # noqa: BLE001
            pass  # la interfaz nunca debe tumbar al agente

    def _sistema(self) -> str:
        partes = [self.reglas]
        if self.fuente.instrucciones:
            partes.append("Guía de Chaski GIS:\n" + self.fuente.instrucciones)
        if not self.fuente.completo:
            partes.append(
                "Modo QGIS directo: solo tienes las herramientas de QGIS. Para datos de la web, ráster sin QGIS o "
                "ArcGIS, dile al usuario que active el servidor completo de Chaski GIS en Ajustes."
            )
        return "\n\n".join(partes)

    def _herramientas(self) -> list[dict]:
        todas = self.fuente.lista()
        if self.modo == "completo" or not self.fuente.completo:
            return [H.preparar(h) for h in todas]
        disponibles = {H.grupo(h["name"]) for h in todas}
        elegidas = [H.preparar(h, compacta=True) for h in todas if H.grupo(h["name"]) in self.activos]
        faltan = disponibles - self.activos
        return elegidas + ([H.herramienta_meta(faltan)] if faltan else [])

    def _historial_compacto(self) -> list[dict]:
        """Para ahorrar tokens: resultados viejos recortados y solo la última imagen."""
        ultimo_usuario = max((i for i, m in enumerate(self.historial) if m["role"] == "user"), default=0)
        ultima_img = max((i for i, m in enumerate(self.historial) if m.get("imagenes")), default=-1)
        salida = []
        for i, m in enumerate(self.historial):
            m = dict(m)
            if m.get("imagenes") and i != ultima_img:
                m["imagenes"] = []
            if m["role"] == "tool" and i < ultimo_usuario and len(m["content"]) > 600:
                m["content"] = m["content"][:600] + " […]"
            salida.append(m)
        return salida

    def _necesita_permiso(self, nombre: str, anot: dict) -> bool:
        if self.permisos == "nunca" or nombre in self.permitidas_sesion or nombre == H.META:
            return False
        if self.permisos == "siempre":
            return not anot.get("readOnlyHint", False)
        return bool(anot.get("destructiveHint")) or nombre in ("qgis_python", "arcgis_python")

    def _ejecutar(self, tc: dict):
        nombre = tc["function"]["name"]
        try:
            args = json.loads(tc["function"].get("arguments") or "{}")
            if not isinstance(args, dict):
                raise ValueError("los argumentos deben ser un objeto")
        except ValueError as e:
            self._responder(tc, f"Argumentos JSON inválidos ({e}). Vuelve a llamar la herramienta con JSON válido.", error=True)
            return
        if nombre == H.META:
            pedidos = {g for g in args.get("grupos") or [] if isinstance(g, str)}
            validos = pedidos & set(H.GRUPOS)
            self.activos |= validos
            self._ev("estado", texto="Herramientas activadas: " + ", ".join(sorted(validos)) if validos else "")
            self._responder(tc, f"Listo: grupos activos ahora {', '.join(sorted(self.activos))}. Ya puedes usarlas.")
            return
        info = {h["name"]: h for h in self.fuente.lista()}.get(nombre)
        if info is None:
            parecidas = [n for n in (h["name"] for h in self.fuente.lista()) if n.split("_")[0] == nombre.split("_")[0]][:8]
            self._responder(tc, f"La herramienta '{nombre}' no existe. Algunas disponibles: {', '.join(parecidas)}", error=True)
            return
        if H.grupo(nombre) not in self.activos and self.modo != "completo" and self.fuente.completo:
            self.activos.add(H.grupo(nombre))  # la pidió por su nombre: se activa su grupo para la próxima vuelta
        if self._necesita_permiso(nombre, info.get("annotations") or {}):
            decision = self.aprobar(nombre, args) if self.aprobar else "si"
            if decision == "siempre":
                self.permitidas_sesion.add(nombre)
            elif decision != "si":
                self._responder(tc, "El usuario no autorizó esta acción. Pregúntale cómo quiere seguir.", error=True)
                return
        ident = tc["id"]
        self._ev("herramienta", id=ident, nombre=nombre, argumentos=args)
        t0 = time.monotonic()
        try:
            r = H.normalizar(self.fuente.llamar(nombre, args))
        except Exception as e:  # noqa: BLE001
            r = {"texto": f"{type(e).__name__}: {e}", "imagenes": [], "error": True}
        self._ev("resultado", id=ident, nombre=nombre, segundos=time.monotonic() - t0, **r)
        self._responder(tc, r["texto"], error=r["error"], imagenes=r["imagenes"])

    def _responder(self, tc, texto, error=False, imagenes=None):
        self.historial.append(
            {
                "role": "tool",
                "tool_call_id": tc["id"],
                "name": tc["function"]["name"],
                "content": texto,
                "error": error,
                "imagenes": imagenes or [],
            }
        )

    def _cerrar_llamadas_pendientes(self):
        """Si algo cortó el ciclo a medias, toda llamada sin respuesta recibe una: si no, la API rechaza el historial."""
        respondidas = {m.get("tool_call_id") for m in self.historial if m["role"] == "tool"}
        for m in list(self.historial):
            for tc in m.get("tool_calls") or []:
                if tc["id"] not in respondidas:
                    self._responder(tc, "No se ejecutó (el trabajo se detuvo).", error=True)
                    respondidas.add(tc["id"])
