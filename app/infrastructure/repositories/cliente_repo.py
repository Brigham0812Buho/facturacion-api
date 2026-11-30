from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.domain.entities.cliente import Cliente
from app.domain.exceptions import ClienteDuplicadoError
from app.domain.ports.cliente_port import ClienteRepository
from ..db.models import Cliente as ORMCliente


class SQLAlchemyClienteRepo(ClienteRepository):
    def __init__(self, db: Session):
        self.db = db

    def create(self, cliente: Cliente) -> Cliente:
        o = ORMCliente(
            nombre=cliente.nombre,
            tipo_documento=cliente.tipo_documento,
            numero_documento=cliente.numero_documento,
            direccion=cliente.direccion,
            telefono=cliente.telefono,
            email=cliente.email,
        )
        self.db.add(o)
        try:
            self.db.commit()
        except IntegrityError as e:
            # Alta concurrente del mismo documento (índice UX_Customers_Document).
            self.db.rollback()
            raise ClienteDuplicadoError(
                f"Ya existe un cliente con {cliente.tipo_documento} {cliente.numero_documento}"
            ) from e
        self.db.refresh(o)
        return self._to_entity(o)

    def list(self):
        rows = self.db.query(ORMCliente).all()
        return [self._to_entity(r) for r in rows]

    def get(self, cliente_id: int):
        r = self.db.query(ORMCliente).filter(ORMCliente.id == cliente_id).first()
        return self._to_entity(r) if r else None

    def get_by_documento(self, tipo_documento: str, numero_documento: str):
        r = (
            self.db.query(ORMCliente)
            .filter(
                ORMCliente.tipo_documento == tipo_documento,
                ORMCliente.numero_documento == numero_documento,
            )
            .first()
        )
        return self._to_entity(r) if r else None

    @staticmethod
    def _to_entity(r: ORMCliente) -> Cliente:
        return Cliente(
            id=r.id,
            nombre=r.nombre,
            tipo_documento=r.tipo_documento,
            numero_documento=r.numero_documento,
            direccion=r.direccion,
            telefono=r.telefono,
            email=r.email,
        )
