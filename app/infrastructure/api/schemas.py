from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


# ---------- Cliente ----------
class ClienteCreate(BaseModel):
    nombre: str
    tipo_documento: str = Field(default="RUC", pattern="^(RUC|DNI)$")
    numero_documento: Optional[str] = None
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    email: Optional[str] = None


class ClienteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nombre: str
    tipo_documento: str
    numero_documento: Optional[str] = None
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    email: Optional[str] = None


# ---------- Producto ----------
class ProductoCreate(BaseModel):
    codigo: Optional[str] = None
    descripcion: str
    precio: float = Field(gt=0)
    stock: int = Field(default=0, ge=0)
    gravado_igv: int = 1
    producto_igv_rate: Optional[float] = None
    isc_rate: float = 0.0
    icbper_unit: float = 0.0
    icbper_gravado: int = 1
    almacen_producto_ref: Optional[str] = None


class ProductoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    codigo: Optional[str] = None
    descripcion: str
    precio: float
    stock: int
    activo: int
    gravado_igv: int
    producto_igv_rate: Optional[float] = None
    isc_rate: float
    icbper_unit: float
    icbper_gravado: int
    almacen_producto_ref: Optional[str] = None


class AjusteStock(BaseModel):
    delta: int
    motivo: str = "AJUSTE"


# ---------- Factura ----------
class FacturaItemIn(BaseModel):
    producto_id: int
    cantidad: int = Field(gt=0)


class FacturaCreate(BaseModel):
    cliente_id: int
    tipo_comprobante: str = Field(default="FACTURA", pattern="^(FACTURA|BOLETA)$")
    items: List[FacturaItemIn]
    notas: Optional[str] = None


class FacturaItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    producto_id: int
    cantidad: int
    precio_unitario: float
    importe: float
    igv: float
    isc: float
    icbper: float


class FacturaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    cliente_id: int
    fecha: Optional[datetime] = None
    moneda: str
    tipo_comprobante: str
    serie: Optional[str] = None
    numero: Optional[str] = None
    numero_completo: Optional[str] = None
    estado: str
    subtotal: float
    igv: float
    isc: float
    icbper: float
    total: float
    items: List[FacturaItemOut]
    notas: Optional[str] = None
