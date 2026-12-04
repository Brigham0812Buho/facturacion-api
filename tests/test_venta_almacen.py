"""
Pruebas unitarias del servicio venta_almacen_service (doble verificación y
reversión de stock local). No necesitan SQL Server: usan mocks en memoria.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

import pytest

from app.domain.entities.almacen import EstadoVentaAlmacen, LineaAlmacen
from app.domain.entities.factura import Factura
from app.domain.entities.factura_item import FacturaItem, LineaFactura
from app.domain.entities.producto import Producto
from app.domain.exceptions import InsufficientStockError
from app.domain.ports.almacen_port import (
    AlmacenNoDisponibleError,
    AlmacenPort,
    AlmacenRechazoError,
    VentaAlmacenRepository,
)
from app.domain.ports.producto_port import ProductoRepository
from app.domain.services.venta_almacen_service import (
    registrar_venta_en_almacen,
    registrar_y_guardar,
    verificar_stock_en_almacen,
)


class ProductoRepoMock(ProductoRepository):
    def __init__(self, productos: dict[int, Producto]):
        self._productos = productos
        self.ajustes: list[tuple[int, int, str]] = []

    def create(self, producto: Producto) -> Producto:  # pragma: no cover
        raise NotImplementedError

    def list(self):  # pragma: no cover
        raise NotImplementedError

    def get(self, producto_id: int) -> Optional[Producto]:
        return self._productos.get(producto_id)

    def get_by_codigo(self, codigo: str):  # pragma: no cover
        raise NotImplementedError

    def get_by_almacen_ref(self, ref: str):  # pragma: no cover
        raise NotImplementedError

    def actualizar_desde_almacen(self, producto: Producto, motivo_stock: str):  # pragma: no cover
        raise NotImplementedError

    def ajustar_stock(self, producto_id: int, delta: int, motivo: str) -> Producto:
        self.ajustes.append((producto_id, delta, motivo))
        p = self._productos[producto_id]
        return Producto(
            id=p.id, codigo=p.codigo, descripcion=p.descripcion, precio=p.precio,
            stock=p.stock + delta, activo=p.activo, almacen_producto_ref=p.almacen_producto_ref,
            gravado_igv=p.gravado_igv, producto_igv_rate=p.producto_igv_rate,
            isc_rate=p.isc_rate, icbper_unit=p.icbper_unit, icbper_gravado=p.icbper_gravado,
        )


class VentaAlmacenRepoMock(VentaAlmacenRepository):
    def __init__(self):
        self.registros: dict[int, tuple[str, Optional[str], int]] = {}

    def obtener(self, factura_id: int):
        r = self.registros.get(factura_id)
        if r is None:
            return None
        from app.domain.entities.almacen import RegistroVentaAlmacen
        estado, mensaje, intentos = r
        return RegistroVentaAlmacen(
            factura_id=factura_id, estado=estado, mensaje=mensaje,
            intentos=intentos, ultimo_intento=datetime.now(timezone.utc),
        )

    def guardar(self, factura_id: int, estado: str, mensaje: str | None):
        prev = self.registros.get(factura_id)
        intentos = (prev[2] if prev else 0) + 1
        self.registros[factura_id] = (estado, mensaje, intentos)
        from app.domain.entities.almacen import RegistroVentaAlmacen
        return RegistroVentaAlmacen(
            factura_id=factura_id, estado=estado, mensaje=mensaje,
            intentos=intentos, ultimo_intento=datetime.now(timezone.utc),
        )


class AlmacenMock(AlmacenPort):
    """Almacén simulado simple para pruebas de servicio."""
    configurado = True
    simulado = False

    def __init__(self, stock: dict[str, int], fallar_con: Optional[Exception] = None):
        self._stock = dict(stock)
        self._fallar_con = fallar_con
        self.registradas: list[str] = []
        self.devoluciones: list = []
        self.verificaciones: int = 0

    def listar_productos(self):  # pragma: no cover
        raise NotImplementedError

    def verificar_stock(self, lineas):
        self.verificaciones += 1
        if self._fallar_con:
            raise self._fallar_con
        from app.domain.entities.almacen import DisponibilidadAlmacen, VerificacionStock
        return VerificacionStock([
            DisponibilidadAlmacen(ref=l.ref, solicitado=l.cantidad,
                                  disponible=self._stock.get(l.ref, 0))
            for l in lineas
        ])

    def registrar_venta(self, referencia: str, lineas):
        if self._fallar_con:
            raise self._fallar_con
        if referencia in self.registradas:  # idempotente por referencia, como almacen-api
            return
        for l in lineas:
            if self._stock.get(l.ref, 0) < l.cantidad:
                raise AlmacenRechazoError(
                    "INSUFFICIENT_STOCK",
                    f"Stock insuficiente para {l.ref}",
                )
        for l in lineas:
            self._stock[l.ref] -= l.cantidad
        self.registradas.append(referencia)

    def anular_venta(self, referencia: str):  # pragma: no cover
        raise NotImplementedError

    def devolver_venta(self, referencia: str, nota: str, lineas):
        if self._fallar_con:
            raise self._fallar_con
        for l in lineas:
            self._stock[l.ref] = self._stock.get(l.ref, 0) + l.cantidad
        self.devoluciones.append((referencia, nota, [(l.ref, l.cantidad) for l in lineas]))


def _producto(pid: int, ref: str, nombre: str) -> Producto:
    return Producto(
        id=pid, codigo=ref, descripcion=nombre, precio=Decimal("10"),
        stock=100, activo=1, almacen_producto_ref=ref,
        gravado_igv=1, producto_igv_rate=None, isc_rate=Decimal("0"),
        icbper_unit=Decimal("0"), icbper_gravado=0,
    )


def _factura(items: list[tuple[int, int]]) -> Factura:
    factura_items = [
        FacturaItem(
            producto_id=pid, cantidad=cantidad,
            precio_unitario=Decimal("10"), importe=Decimal("10") * cantidad,
            igv=Decimal("1.8") * cantidad, isc=Decimal("0"), icbper=Decimal("0"),
        )
        for pid, cantidad in items
    ]
    return Factura(
        id=1, cliente_id=1, fecha=None, moneda="PEN",
        tipo_comprobante="FACTURA", serie="F001", numero="00000001",
        numero_completo="F001-00000001", estado="ISSUED",
        subtotal=Decimal("0"), igv=Decimal("0"), isc=Decimal("0"),
        icbper=Decimal("0"), total=Decimal("0"), items=factura_items,
    )


def test_verificar_stock_alcanza():
    repo = ProductoRepoMock({1: _producto(1, "P-001", "Producto 1")})
    almacen = AlmacenMock({"P-001": 10})
    lineas = [LineaFactura(1, 5)]
    verificar_stock_en_almacen(repo, almacen, lineas)  # no debe lanzar
    assert almacen.verificaciones == 1


def test_verificar_stock_no_alcanza_lanza_409():
    repo = ProductoRepoMock({1: _producto(1, "P-001", "Producto 1")})
    almacen = AlmacenMock({"P-001": 2})
    lineas = [LineaFactura(1, 5)]
    with pytest.raises(InsufficientStockError):
        verificar_stock_en_almacen(repo, almacen, lineas)


def test_registrar_venta_doble_verificacion_revierte_stock_local():
    """
    Stock alcanza al verificar (antes de crear factura) pero no al registrar
    (doble verificación después). Revierte el stock local y deja RECHAZADA, sin
    lanzar: la factura ya existe y está numerada.
    """
    repo = ProductoRepoMock({1: _producto(1, "P-001", "Producto 1")})
    # Almacén con stock 0: la doble verificación en registrar_venta_en_almacen
    # no alcanza.
    almacen = AlmacenMock({"P-001": 0})
    ventas = VentaAlmacenRepoMock()
    factura = _factura([(1, 5)])

    reg = registrar_y_guardar(repo, almacen, ventas, factura)

    # Se revirtió el stock local (ajuste positivo)
    assert (1, 5, "REVERSION_ALMACEN_STOCK") in repo.ajustes
    # No se registró en Almacén
    assert almacen.registradas == []
    # Se guardó RECHAZADA para trazabilidad
    assert reg.estado == EstadoVentaAlmacen.RECHAZADA
    assert ventas.obtener(1).estado == EstadoVentaAlmacen.RECHAZADA


def test_registrar_venta_exito_descuenta_en_ambos():
    repo = ProductoRepoMock({1: _producto(1, "P-001", "Producto 1")})
    almacen = AlmacenMock({"P-001": 10})
    ventas = VentaAlmacenRepoMock()
    factura = _factura([(1, 3)])

    resultado = registrar_venta_en_almacen(repo, almacen, factura)
    assert resultado.estado == EstadoVentaAlmacen.REGISTRADA
    assert almacen._stock["P-001"] == 7  # 10 - 3
    assert almacen.registradas == ["F001-00000001"]
    # No hubo reversión (no hubo ajustes de stock local)
    assert repo.ajustes == []


def test_registrar_y_guardar_almacen_no_configurado():
    from app.infrastructure.almacen.cliente_http import AlmacenNoConfigurado
    repo = ProductoRepoMock({})
    almacen = AlmacenNoConfigurado()
    ventas = VentaAlmacenRepoMock()
    factura = _factura([])

    resultado = registrar_y_guardar(repo, almacen, ventas, factura)
    assert resultado.estado == EstadoVentaAlmacen.NO_APLICA
    assert "Almacén no configurado" in (resultado.mensaje or "")


def test_registrar_y_guardar_registro_previo_registrada_no_rellama():
    """
    Si ya hay un registro REGISTRADA, no se vuelve a llamar a Almacén.
    """
    repo = ProductoRepoMock({1: _producto(1, "P-001", "Producto 1")})
    almacen = AlmacenMock({"P-001": 10})
    ventas = VentaAlmacenRepoMock()
    ventas.guardar(1, EstadoVentaAlmacen.REGISTRADA, "ya estaba")
    factura = _factura([(1, 3)])

    resultado = registrar_y_guardar(repo, almacen, ventas, factura)
    assert resultado.estado == EstadoVentaAlmacen.REGISTRADA
    # Almacén no fue llamado (stock no cambió)
    assert almacen._stock["P-001"] == 10
    assert almacen.registradas == []


def test_almacen_no_disponible_devuelve_pendiente():
    repo = ProductoRepoMock({1: _producto(1, "P-001", "P-001")})
    almacen = AlmacenMock(
        {"P-001": 10},
        fallar_con=AlmacenNoDisponibleError("timeout"),
    )
    ventas = VentaAlmacenRepoMock()
    factura = _factura([(1, 3)])

    resultado = registrar_venta_en_almacen(repo, almacen, factura)
    assert resultado.estado == EstadoVentaAlmacen.PENDIENTE
    assert "reintenta" in (resultado.mensaje or "")


# ---------- Reintento idempotente ----------
def test_reintento_de_venta_pendiente_no_verifica_ni_revierte():
    """Almacén registró la venta pero la respuesta no llegó (PENDIENTE). El reintento no debe
    verificar stock (vería su propio descuento) ni revertir el stock local."""
    repo = ProductoRepoMock({1: _producto(1, "P-001", "Producto 1")})
    almacen = AlmacenMock({"P-001": 0})
    almacen.registradas.append("F001-00000001")  # ya descontada allá
    ventas = VentaAlmacenRepoMock()
    ventas.guardar(1, EstadoVentaAlmacen.PENDIENTE, "timeout")

    reg = registrar_y_guardar(repo, almacen, ventas, _factura([(1, 3)]))

    assert reg.estado == EstadoVentaAlmacen.REGISTRADA
    assert almacen.verificaciones == 0
    assert repo.ajustes == []


def test_venta_rechazada_es_final_y_no_revierte_dos_veces():
    repo = ProductoRepoMock({1: _producto(1, "P-001", "Producto 1")})
    almacen = AlmacenMock({"P-001": 0})
    ventas = VentaAlmacenRepoMock()
    factura = _factura([(1, 3)])

    primero = registrar_y_guardar(repo, almacen, ventas, factura)
    segundo = registrar_y_guardar(repo, almacen, ventas, factura)
    tercero = registrar_y_guardar(repo, almacen, ventas, factura)

    assert primero.estado == segundo.estado == tercero.estado == EstadoVentaAlmacen.RECHAZADA
    assert repo.ajustes == [(1, 3, "REVERSION_ALMACEN_STOCK")]  # una sola vez


def test_reintento_pendiente_que_almacen_rechaza_revierte_una_vez():
    repo = ProductoRepoMock({1: _producto(1, "P-001", "Producto 1")})
    almacen = AlmacenMock({"P-001": 0})  # no estaba registrada y ya no alcanza
    ventas = VentaAlmacenRepoMock()
    ventas.guardar(1, EstadoVentaAlmacen.PENDIENTE, "timeout")
    factura = _factura([(1, 3)])

    assert registrar_y_guardar(repo, almacen, ventas, factura).estado == EstadoVentaAlmacen.RECHAZADA
    registrar_y_guardar(repo, almacen, ventas, factura)
    assert repo.ajustes == [(1, 3, "REVERSION_ALMACEN_STOCK")]


# ---------- Devolución de stock por nota de crédito ----------
def _nota(motivo: str = "07", items: list[tuple[int, int]] = ((1, 2),), tipo: str = "CREDITO"):
    from app.domain.entities.nota import LineaNota, Nota

    lineas = [
        LineaNota(producto_id=pid, codigo=f"P-{pid:03d}", descripcion="x", cantidad=cant,
                  valor_unitario=Decimal("10"), valor_venta=Decimal("10") * cant, igv=Decimal("1.8") * cant,
                  isc=Decimal("0"), icbper=Decimal("0"), gravado_igv=True, tasa_igv=Decimal("0.18"),
                  tasa_isc=Decimal("0"), icbper_unitario=Decimal("0"))
        for pid, cant in items
    ]
    return Nota(id=7, factura_id=1, tipo=tipo, serie="FC01", numero="00000003", fecha=None, moneda="PEN",
                motivo_codigo=motivo, motivo_descripcion="x", subtotal=Decimal("0"), igv=Decimal("0"),
                isc=Decimal("0"), icbper=Decimal("0"), total=Decimal("0"), estado="EMITIDA", lineas=lineas)


def test_devolucion_por_item_vuelve_al_stock_local_y_al_almacen():
    from app.domain.services.venta_almacen_service import devolver_stock_por_nota

    repo = ProductoRepoMock({1: _producto(1, "P-001", "Producto 1")})
    almacen = AlmacenMock({"P-001": 5})
    ventas = VentaAlmacenRepoMock()
    ventas.guardar(1, EstadoVentaAlmacen.REGISTRADA, "ok")

    r = devolver_stock_por_nota(repo, almacen, ventas, _factura([(1, 3)]), _nota("07", [(1, 2)]))

    assert r.estado == EstadoVentaAlmacen.REGISTRADA
    assert repo.ajustes == [(1, 2, "NOTA_CREDITO FC01-00000003")]
    assert almacen.devoluciones == [("F001-00000001", "FC01-00000003", [("P-001", 2)])]


def test_devolucion_con_venta_rechazada_no_suma_stock_otra_vez():
    from app.domain.services.venta_almacen_service import devolver_stock_por_nota

    repo = ProductoRepoMock({1: _producto(1, "P-001", "Producto 1")})
    almacen = AlmacenMock({"P-001": 5})
    ventas = VentaAlmacenRepoMock()
    ventas.guardar(1, EstadoVentaAlmacen.RECHAZADA, "sin stock; stock local revertido")

    r = devolver_stock_por_nota(repo, almacen, ventas, _factura([(1, 3)]), _nota("01", [(1, 3)]))

    assert r.estado == EstadoVentaAlmacen.NO_APLICA
    assert repo.ajustes == []
    assert almacen.devoluciones == []


def test_devolucion_con_venta_pendiente_devuelve_local_y_deja_almacen_pendiente():
    from app.domain.services.venta_almacen_service import devolver_stock_por_nota

    repo = ProductoRepoMock({1: _producto(1, "P-001", "Producto 1")})
    almacen = AlmacenMock({"P-001": 5})
    ventas = VentaAlmacenRepoMock()
    ventas.guardar(1, EstadoVentaAlmacen.PENDIENTE, "timeout")

    r = devolver_stock_por_nota(repo, almacen, ventas, _factura([(1, 3)]), _nota("07", [(1, 1)]))

    assert r.estado == EstadoVentaAlmacen.PENDIENTE
    assert repo.ajustes == [(1, 1, "NOTA_CREDITO FC01-00000003")]
    assert almacen.devoluciones == []


@pytest.mark.parametrize("motivo, tipo", [("09", "CREDITO"), ("04", "CREDITO"), ("01", "DEBITO")])
def test_notas_que_no_devuelven_mercaderia_no_mueven_stock(motivo, tipo):
    from app.domain.services.venta_almacen_service import devolver_stock_por_nota

    repo = ProductoRepoMock({1: _producto(1, "P-001", "Producto 1")})
    almacen = AlmacenMock({"P-001": 5})
    ventas = VentaAlmacenRepoMock()
    ventas.guardar(1, EstadoVentaAlmacen.REGISTRADA, "ok")

    r = devolver_stock_por_nota(repo, almacen, ventas, _factura([(1, 3)]), _nota(motivo, [(1, 1)], tipo))

    assert r.estado == EstadoVentaAlmacen.NO_APLICA
    assert repo.ajustes == [] and almacen.devoluciones == []


# ---------- Almacén simulado ----------
def _linea(ref: str, cantidad: int):
    from app.domain.entities.almacen import LineaAlmacen
    return LineaAlmacen(ref, cantidad)


def test_almacen_simulado_devuelve_parcial_idempotente_y_sin_pasarse():
    from app.infrastructure.almacen.memoria import AlmacenMemoria

    a = AlmacenMemoria()
    inicial = a._stock["BEB-001"]
    a.registrar_venta("F001-1", [_linea("BEB-001", 5)])
    a.devolver_venta("F001-1", "FC01-1", [_linea("BEB-001", 2)])
    a.devolver_venta("F001-1", "FC01-1", [_linea("BEB-001", 2)])  # misma nota: no suma otra vez
    assert a._stock["BEB-001"] == inicial - 3

    with pytest.raises(AlmacenRechazoError):
        a.devolver_venta("F001-1", "FC01-2", [_linea("BEB-001", 4)])  # quedan 3 por devolver

    a.anular_venta("F001-1")  # reingresa solo lo que faltaba
    assert a._stock["BEB-001"] == inicial