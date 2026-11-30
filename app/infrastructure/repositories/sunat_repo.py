from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.entities.sunat import (
    ComprobanteElectronico,
    EstadoComprobanteSunat,
    LineaComprobante,
    ResultadoSunat,
)
from app.domain.ports.sunat_port import ComprobanteSunatRepository
from app.infrastructure.security.cifrado import cifrar, descifrar, descifrar_texto
from app.infrastructure.sunat.settings import ValoresSunat
from app.infrastructure.sunat.ubl import hora_peru
from ..db.models import Factura as ORMFactura, FacturaSunat, SunatConfig

_CERO = Decimal("0")
_IGV_POR_DEFECTO = Decimal("0.18")


def _ahora_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)  # DATETIME2 en UTC


class SQLAlchemySunatRepo(ComprobanteSunatRepository):
    def __init__(self, db: Session):
        self.db = db

    def _tasa_igv_global(self) -> Decimal:
        valor = self.db.execute(
            text("SELECT TOP 1 Rate FROM dbo.TaxRates WHERE TaxCode = 'IGV' AND IsActive = 1")
        ).scalar()
        return Decimal(valor) if valor is not None else _IGV_POR_DEFECTO

    def cargar_comprobante(self, factura_id: int) -> Optional[ComprobanteElectronico]:
        f = self.db.get(ORMFactura, factura_id)
        if f is None:
            return None
        serie = f.serie or f.numero_completo.split("-", 1)[0]
        numero = int(f.numero_completo.rsplit("-", 1)[-1])
        tasa_global = self._tasa_igv_global()

        # Montos: los guardados en la factura (los calculó el SP al emitir).
        # Tasas/afectación: las del producto (no se guardan por línea).
        lineas = []
        for i in f.items:
            p = i.producto
            lineas.append(LineaComprobante(
                codigo=p.codigo,
                descripcion=p.descripcion,
                cantidad=i.cantidad,
                valor_unitario=i.precio_unitario,
                valor_venta=i.importe,
                igv=i.igv or _CERO,
                isc=i.isc or _CERO,
                icbper=i.icbper or _CERO,
                gravado_igv=bool(p.gravado_igv),
                tasa_igv=p.producto_igv_rate if p.producto_igv_rate is not None else tasa_global,
                tasa_isc=p.isc_rate or _CERO,
                icbper_unitario=p.icbper_unit or _CERO,
            ))

        c = f.cliente
        return ComprobanteElectronico(
            factura_id=f.id,
            tipo=f.tipo_comprobante,
            serie=serie,
            numero=numero,
            fecha_emision=hora_peru(f.fecha),
            moneda=f.moneda or "PEN",
            cliente_tipo_documento=c.tipo_documento,
            cliente_numero_documento=c.numero_documento,
            cliente_nombre=c.nombre,
            cliente_direccion=c.direccion,
            subtotal=f.subtotal,
            igv=f.igv,
            isc=f.isc,
            icbper=f.icbper,
            total=f.total,
            lineas=lineas,
        )

    def obtener_estado(self, factura_id: int) -> Optional[EstadoComprobanteSunat]:
        r = self.db.get(FacturaSunat, factura_id)
        return self._to_entity(r) if r else None

    def guardar_resultado(self, factura_id: int, resultado: ResultadoSunat) -> EstadoComprobanteSunat:
        r = self.db.get(FacturaSunat, factura_id)
        if r is None:
            r = FacturaSunat(factura_id=factura_id, intentos=0)
            self.db.add(r)
        r.estado = resultado.estado
        r.entorno = resultado.entorno
        r.nombre_archivo = resultado.nombre_archivo
        r.hash = resultado.hash
        r.codigo_respuesta = resultado.codigo_respuesta
        r.descripcion = (resultado.descripcion or "")[:1000] or None
        r.observaciones = "\n".join(resultado.observaciones) or None
        r.xml_firmado = resultado.xml_firmado
        r.cdr_zip = resultado.cdr_zip
        r.intentos = (r.intentos or 0) + 1
        r.ultimo_envio = _ahora_utc()
        self.db.commit()
        self.db.refresh(r)
        return self._to_entity(r)

    def obtener_archivo(self, factura_id: int, tipo: str) -> Optional[bytes]:
        r = self.db.get(FacturaSunat, factura_id)
        if r is None:
            return None
        return r.xml_firmado if tipo == "xml" else r.cdr_zip

    @staticmethod
    def _to_entity(r: FacturaSunat) -> EstadoComprobanteSunat:
        return EstadoComprobanteSunat(
            factura_id=r.factura_id,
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


class SQLAlchemySunatConfigRepo:
    """Lee/guarda la configuración SUNAT (fila Id = 1), cifrando los secretos."""

    def __init__(self, db: Session):
        self.db = db

    def obtener(self) -> Optional[ValoresSunat]:
        r = self.db.get(SunatConfig, 1)
        if r is None:
            return None
        return ValoresSunat(
            modo=r.modo,
            ruc=r.ruc,
            razon_social=r.razon_social,
            nombre_comercial=r.nombre_comercial,
            direccion=r.direccion,
            ubigeo=r.ubigeo,
            cod_establecimiento=r.cod_establecimiento,
            usuario_sol=r.usuario_sol,
            clave_sol=descifrar_texto(r.clave_sol_enc),
            cert_pfx=descifrar(r.certificado_enc),
            cert_password=descifrar_texto(r.certificado_password_enc),
            origen="base_de_datos",
            actualizado_en=r.actualizado_en,
            actualizado_por=r.actualizado_por,
        )

    def guardar(self, v: ValoresSunat, usuario: str) -> None:
        r = self.db.get(SunatConfig, 1)
        if r is None:
            r = SunatConfig(id=1)
            self.db.add(r)
        r.modo = v.modo
        r.ruc = v.ruc
        r.razon_social = v.razon_social
        r.nombre_comercial = v.nombre_comercial
        r.direccion = v.direccion
        r.ubigeo = v.ubigeo
        r.cod_establecimiento = v.cod_establecimiento
        r.usuario_sol = v.usuario_sol
        r.clave_sol_enc = cifrar(v.clave_sol)
        r.certificado_enc = cifrar(v.cert_pfx)
        r.certificado_password_enc = cifrar(v.cert_password)
        r.actualizado_en = _ahora_utc()
        r.actualizado_por = usuario
        self.db.commit()
