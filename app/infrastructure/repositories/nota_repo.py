"""Persistencia de notas de crédito/débito y su estado SUNAT."""
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import Integer, cast, func
from sqlalchemy.orm import Session, joinedload

from app.domain.entities.nota import (
    FACTURA_ANULADA,
    FacturaParaNota,
    LineaFacturaParaNota,
    LineaNota,
    Nota,
    NotaElectronica,
)
from app.domain.entities.sunat import EstadoComprobanteSunat, ResultadoSunat
from app.domain.ports.nota_port import NotaRepository
from app.infrastructure.sunat.ubl import hora_peru
from ..db.models import (
    Factura as ORMFactura,
    NotaCreditoDebito as ORMNota,
    NotaCreditoDebitoItem as ORMNotaItem,
    NotaSunat as ORMNotaSunat,
)

_CERO = Decimal("0")


def _ahora_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class SQLAlchemyNotaRepo(NotaRepository):
    def __init__(self, db: Session):
        self.db = db

    def siguiente_numero(self, tipo: str, serie: str) -> str:
        maximo = (
            self.db.query(func.max(cast(ORMNota.numero, Integer)))
            .filter(ORMNota.tipo == tipo, ORMNota.serie == serie)
            .scalar()
        )
        return f"{(maximo or 0) + 1:08d}"

    def crear(self, nota: Nota, *, anular_factura: bool = False) -> Nota:
        if anular_factura:
            factura = self.db.get(ORMFactura, nota.factura_id)
            if factura is not None:
                factura.estado = FACTURA_ANULADA
        fila = ORMNota(
            factura_id=nota.factura_id,
            tipo=nota.tipo,
            serie=nota.serie,
            numero=nota.numero,
            moneda=nota.moneda,
            motivo_codigo=nota.motivo_codigo,
            motivo_descripcion=nota.motivo_descripcion,
            subtotal=nota.subtotal,
            igv=nota.igv,
            isc=nota.isc,
            icbper=nota.icbper,
            total=nota.total,
            estado=nota.estado,
            creado_por=nota.creado_por,
        )
        for linea in nota.lineas:
            fila.items.append(ORMNotaItem(
                producto_id=linea.producto_id,
                codigo=linea.codigo,
                descripcion=linea.descripcion,
                cantidad=linea.cantidad,
                valor_unitario=linea.valor_unitario,
                valor_venta=linea.valor_venta,
                igv=linea.igv,
                isc=linea.isc,
                icbper=linea.icbper,
                gravado_igv=linea.gravado_igv,
                tasa_igv=linea.tasa_igv,
                tasa_isc=linea.tasa_isc,
                icbper_unitario=linea.icbper_unitario,
            ))
        self.db.add(fila)
        self.db.commit()
        self.db.refresh(fila)
        return self._to_entity(fila)

    def get(self, nota_id: int) -> Optional[Nota]:
        fila = (
            self.db.query(ORMNota)
            .options(joinedload(ORMNota.items), joinedload(ORMNota.factura))
            .filter(ORMNota.id == nota_id)
            .first()
        )
        return self._to_entity(fila) if fila else None

    def listar_por_factura(self, factura_id: int) -> List[Nota]:
        filas = (
            self.db.query(ORMNota)
            .options(joinedload(ORMNota.items), joinedload(ORMNota.factura))
            .filter(ORMNota.factura_id == factura_id)
            .order_by(ORMNota.id.desc())
            .all()
        )
        return [self._to_entity(f) for f in filas]

    def factura_para_nota(self, factura_id: int) -> Optional[FacturaParaNota]:
        f = (
            self.db.query(ORMFactura)
            .options(joinedload(ORMFactura.items))
            .filter(ORMFactura.id == factura_id)
            .first()
        )
        if f is None:
            return None
        numero_completo = f.numero_completo or ""
        serie = f.serie or numero_completo.split("-", 1)[0]
        numero = numero_completo.rsplit("-", 1)[-1]
        lineas = []
        for i in f.items:
            p = i.producto
            lineas.append(LineaFacturaParaNota(
                producto_id=i.producto_id,
                codigo=p.codigo if p else "",
                descripcion=p.descripcion if p else "",
                cantidad=i.cantidad,
                valor_unitario=i.precio_unitario,
                importe=i.importe,
                igv=i.igv or _CERO,
                isc=i.isc or _CERO,
                icbper=i.icbper or _CERO,
                gravado_igv=bool(p.gravado_igv) if p else True,
                tasa_igv=(p.producto_igv_rate if p and p.producto_igv_rate is not None else Decimal("0.18")),
                tasa_isc=(p.isc_rate if p and p.isc_rate is not None else _CERO),
                icbper_unitario=(p.icbper_unit if p else _CERO),
            ))
        return FacturaParaNota(
            id=f.id,
            tipo_comprobante=f.tipo_comprobante,
            serie=serie,
            numero=numero,
            moneda=f.moneda or "PEN",
            total=f.total,
            lineas=lineas,
            estado=f.estado or "ISSUED",
        )

    def cargar_nota_electronica(self, nota_id: int) -> Optional[NotaElectronica]:
        n = (
            self.db.query(ORMNota)
            .options(joinedload(ORMNota.items), joinedload(ORMNota.factura))
            .filter(ORMNota.id == nota_id)
            .first()
        )
        if n is None:
            return None
        f: ORMFactura = n.factura
        c = f.cliente
        serie_factura = f.serie or f.numero_completo.split("-", 1)[0]
        numero_factura = f.numero_completo.rsplit("-", 1)[-1]

        return NotaElectronica(
            nota_id=n.id,
            tipo=n.tipo,
            serie=n.serie,
            numero=int(n.numero),
            fecha_emision=hora_peru(n.fecha),
            moneda=n.moneda or "PEN",
            motivo_codigo=n.motivo_codigo,
            motivo_descripcion=n.motivo_descripcion,
            factura_tipo=f.tipo_comprobante,
            factura_serie=serie_factura,
            factura_numero=numero_factura,
            cliente_tipo_documento=c.tipo_documento,
            cliente_numero_documento=c.numero_documento,
            cliente_nombre=c.nombre,
            cliente_direccion=c.direccion,
            subtotal=n.subtotal,
            igv=n.igv,
            isc=n.isc,
            icbper=n.icbper,
            total=n.total,
            lineas=[
                LineaNota(
                    producto_id=i.producto_id,
                    codigo=i.codigo,
                    descripcion=i.descripcion,
                    cantidad=i.cantidad,
                    valor_unitario=i.valor_unitario,
                    valor_venta=i.valor_venta,
                    igv=i.igv,
                    isc=i.isc,
                    icbper=i.icbper,
                    gravado_igv=bool(i.gravado_igv),
                    tasa_igv=i.tasa_igv,
                    tasa_isc=i.tasa_isc,
                    icbper_unitario=i.icbper_unitario,
                )
                for i in n.items
            ],
        )

    def obtener_estado(self, nota_id: int) -> Optional[EstadoComprobanteSunat]:
        fila = self.db.get(ORMNotaSunat, nota_id)
        return self._to_estado(fila) if fila else None

    def guardar_resultado(self, nota_id: int, resultado: ResultadoSunat) -> EstadoComprobanteSunat:
        fila = self.db.get(ORMNotaSunat, nota_id)
        if fila is None:
            fila = ORMNotaSunat(nota_id=nota_id, intentos=0)
            self.db.add(fila)
        fila.estado = resultado.estado
        fila.entorno = resultado.entorno
        fila.nombre_archivo = resultado.nombre_archivo
        fila.hash = resultado.hash
        fila.codigo_respuesta = resultado.codigo_respuesta
        fila.descripcion = (resultado.descripcion or "")[:1000] or None
        fila.observaciones = "\n".join(resultado.observaciones) or None
        fila.xml_firmado = resultado.xml_firmado
        fila.cdr_zip = resultado.cdr_zip
        fila.intentos = (fila.intentos or 0) + 1
        fila.ultimo_envio = _ahora_utc()
        self.db.commit()
        self.db.refresh(fila)
        return self._to_estado(fila)

    def obtener_archivo(self, nota_id: int, tipo: str) -> Optional[bytes]:
        fila = self.db.get(ORMNotaSunat, nota_id)
        if fila is None:
            return None
        return fila.xml_firmado if tipo == "xml" else fila.cdr_zip

    @staticmethod
    def _to_entity(n: ORMNota) -> Nota:
        return Nota(
            id=n.id,
            factura_id=n.factura_id,
            tipo=n.tipo,
            serie=n.serie,
            numero=n.numero,
            fecha=n.fecha,
            moneda=n.moneda,
            motivo_codigo=n.motivo_codigo,
            motivo_descripcion=n.motivo_descripcion,
            subtotal=n.subtotal,
            igv=n.igv,
            isc=n.isc,
            icbper=n.icbper,
            total=n.total,
            estado=n.estado,
            numero_factura=n.factura.numero_completo if n.factura else None,
            cliente_nombre=n.factura.cliente.nombre if n.factura and n.factura.cliente else None,
            creado_por=n.creado_por,
            lineas=[
                LineaNota(
                    producto_id=i.producto_id,
                    codigo=i.codigo,
                    descripcion=i.descripcion,
                    cantidad=i.cantidad,
                    valor_unitario=i.valor_unitario,
                    valor_venta=i.valor_venta,
                    igv=i.igv,
                    isc=i.isc,
                    icbper=i.icbper,
                    gravado_igv=bool(i.gravado_igv),
                    tasa_igv=i.tasa_igv,
                    tasa_isc=i.tasa_isc,
                    icbper_unitario=i.icbper_unitario,
                )
                for i in n.items
            ],
        )

    @staticmethod
    def _to_estado(r: ORMNotaSunat) -> EstadoComprobanteSunat:
        return EstadoComprobanteSunat(
            factura_id=r.nota_id,
            estado=r.estado,
            entorno=r.entorno,
            nombre_archivo=r.nombre_archivo,
            hash=r.hash,
            codigo_respuesta=r.codigo_respuesta,
            descripcion=r.descripcion,
            observaciones=[o for o in (r.observaciones or "").split("\n") if o],
            intentos=r.intentos or 0,
            ultimo_envio=r.ultimo_envio,
            tiene_xml=r.xml_firmado is not None,
            tiene_cdr=r.cdr_zip is not None,
        )
