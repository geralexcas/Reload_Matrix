from sqlalchemy.orm import Session
from typing import List, Optional
import logging
from app.models.sql.repair import RepairOrder, RepairItem, Technician, Warranty
from app.models.sql.invoicing import Invoice, InvoiceItem
from app.models.sql import company as company_model
from app.models.sql import partners as partner_model
from app.schemas import repair as rep_schema
from app.schemas import invoicing as inv_schema
from app.schemas.payment import POSPayment  # Se asume que existe o crearé un base model
from decimal import Decimal
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class RepairService:
    def __init__(self, db: Session):
        self.db = db

    def generate_repair_number(self, company_id: int) -> str:
        """
        Generates the next repair order number using the InvoiceResolution table with row-level locking.
        Uses resolution_type='REPAIR'.

        ponytail: el contador de InvoiceResolution es la fuente de verdad, pero como
        cortafuego ante resoluciones desincronizadas (p.ej. creadas con current_number=1
        cuando ya existen órdenes REP-00000001 de otras empresas) calculamos el
        máximo número ya usado para esta empresa y tomamos max(contador, max_existente+1).
        """
        from app.models.sql.invoicing import InvoiceResolution
        from sqlalchemy import func as sa_func

        # Find the active resolution for repairs, locking it for update
        resolution = (
            self.db.query(InvoiceResolution)
            .filter(
                InvoiceResolution.company_id == company_id,
                InvoiceResolution.resolution_type == "REPAIR",
                InvoiceResolution.is_active == True
            )
            .with_for_update()
            .first()
        )

        if not resolution:
            resolution = InvoiceResolution(
                company_id=company_id,
                resolution_type="REPAIR",
                prefix="REP-",
                start_number=1,
                current_number=1,
                is_active=True
            )
            self.db.add(resolution)
            self.db.flush()

        # Cortafuego: sincronizar el contador con el máximo número ya persistido
        # para esta empresa, evitando colisiones con órdenes previas.
        prefix_len = len(resolution.prefix)
        max_existing_row = (
            self.db.query(sa_func.max(RepairOrder.order_number))
            .filter(RepairOrder.company_id == company_id)
            .first()
        )
        max_existing = 0
        if max_existing_row and max_existing_row[0]:
            num_str = max_existing_row[0] or ""
            if num_str.startswith(resolution.prefix):
                try:
                    max_existing = int(num_str[prefix_len:])
                except ValueError:
                    max_existing = 0

        if resolution.current_number <= max_existing:
            resolution.current_number = max_existing + 1
            logger.warning(
                "Reparando resolución REPAIR company_id=%s: current_number estaba "
                "desincronizado (<= %d), ajustado a %d",
                company_id,
                max_existing,
                resolution.current_number,
            )

        # Generate the next number
        next_number = resolution.current_number
        formatted_number = f"{resolution.prefix}{next_number:08d}"

        # Increment the sequence
        resolution.current_number += 1
        self.db.flush()

        logger.info(
            "Generated repair number %s for company_id=%s, next will be %d",
            formatted_number,
            company_id,
            resolution.current_number,
        )

        return formatted_number

    def _get_partner_or_fail(self, partner_id: int, company_id: int):
        """Valida que el partner exista y pertenezca a la empresa."""
        partner = (
            self.db.query(partner_model.Partner)
            .filter(
                partner_model.Partner.id == partner_id,
                partner_model.Partner.company_id == company_id,
            )
            .first()
        )
        if not partner:
            raise ValueError(
                "El cliente no fue encontrado o no pertenece a esta empresa"
            )
        return partner

    # Technician methods
    def create_technician(
        self, technician: rep_schema.TechnicianCreate, company_id: int, commit: bool = False
    ) -> Technician:
        db_tech = Technician(**technician.model_dump(), company_id=company_id)
        self.db.add(db_tech)
        self.db.flush()
        if commit:
            self.db.commit()
        self.db.refresh(db_tech)
        return db_tech

    def get_technicians(
        self, company_id: int, skip: int = 0, limit: int = 100
    ) -> List[dict]:
        from app.models.sql.user import User
        
        logger.debug("Getting technicians for company_id=%s", company_id)
        
        users = (
            self.db.query(User)
            .filter(User.company_id == company_id, User.role == "TECNICO")
            .offset(skip)
            .limit(limit)
            .all()
        )
        
        logger.debug("Found %d users with role TECNICO", len(users))
        
        # Format for TechnicianResponse schema
        technician_list = []
        for u in users:
            name_parts = (u.full_name or u.username).split(" ")
            first_name = name_parts[0]
            last_name = " ".join(name_parts[1:]) if len(name_parts) > 1 else ""
            
            # Use basic ISO format for dates to avoid serialization issues
            technician_list.append({
                "id": u.id,
                "first_name": first_name,
                "last_name": last_name,
                "employee_id": u.username,
                "specialty": "Técnico General",
                "is_active": u.is_active,
                "company_id": u.company_id,
                "created_at": u.created_at,
                "updated_at": u.updated_at
            })
        logger.debug("Returning %d formatted technicians", len(technician_list))
        return technician_list

    def get_technician_by_id(
        self, technician_id: int, company_id: int
    ) -> Optional[Technician]:
        return (
            self.db.query(Technician)
            .filter(
                Technician.id == technician_id,
                Technician.company_id == company_id,
            )
            .first()
        )

    def update_technician(
        self,
        technician_id: int,
        technician: rep_schema.TechnicianCreate,
        company_id: int,
        commit: bool = False,
    ) -> Optional[Technician]:
        db_tech = self.get_technician_by_id(technician_id, company_id)
        if db_tech:
            for key, value in technician.model_dump().items():
                setattr(db_tech, key, value)
            self.db.flush()
            if commit:
                self.db.commit()
            self.db.refresh(db_tech)
        return db_tech

    def delete_technician(self, technician_id: int, company_id: int, commit: bool = False) -> bool:
        db_tech = self.get_technician_by_id(technician_id, company_id)
        if db_tech:
            self.db.delete(db_tech)
            if commit:
                self.db.commit()
            return True
        return False

    # Repair Order methods
    def create_repair_order(
        self, repair_order: rep_schema.RepairOrderCreate, company_id: int, commit: bool = False
    ) -> RepairOrder:
        self._get_partner_or_fail(repair_order.partner_id, company_id)
        ro_data = repair_order.model_dump()
        if not ro_data.get("order_number") or ro_data["order_number"].startswith("REP-17"):
            ro_data["order_number"] = self.generate_repair_number(company_id)
            
        db_ro = RepairOrder(**ro_data, company_id=company_id)
        self.db.add(db_ro)
        self.db.flush()
        if commit:
            self.db.commit()
        self.db.refresh(db_ro)
        return db_ro

    def create_repair_order_simple(
        self, repair_order: rep_schema.RepairOrderSimpleCreate, company_id: int, commit: bool = False
    ) -> RepairOrder:
        self._get_partner_or_fail(repair_order.partner_id, company_id)
        order_number = repair_order.order_number
        if not order_number or order_number.startswith("REP-17"):
            order_number = self.generate_repair_number(company_id)
            
        db_ro = RepairOrder(
            order_number=order_number,
            partner_id=repair_order.partner_id,
            technician_id=repair_order.technician_id,
            issue_date=repair_order.issue_date,
            expected_delivery_date=repair_order.expected_delivery_date,
            actual_delivery_date=repair_order.actual_delivery_date,
            problem_description=repair_order.problem_description,
            diagnosis=repair_order.diagnosis,
            service_notes=repair_order.service_notes,
            status=repair_order.status,
            warranty_applied=repair_order.warranty_applied,
            total_labor_cost=repair_order.total_labor_cost,
            total_parts_cost=repair_order.total_parts_cost,
            total_amount=repair_order.total_amount,
            company_id=company_id,
        )
        self.db.add(db_ro)
        self.db.flush()

        # Create primary repair item if device details are provided
        if repair_order.device_type or repair_order.brand or repair_order.model or repair_order.serial_number:
            db_ri = RepairItem(
                repair_order_id=db_ro.id,
                description=repair_order.device_type or "Dispositivo",
                brand=repair_order.brand,
                model=repair_order.model,
                serial_number=repair_order.serial_number,
                issue_reported=repair_order.problem_description,
                quantity=1,
                unit_cost=Decimal("0.00"),
                line_total=Decimal("0.00"),
                warranty_status="IN_WARRANTY" if repair_order.warranty_applied else "NO_WARRANTY"
            )
            self.db.add(db_ri)

        if commit:
            self.db.commit()
        self.db.refresh(db_ro)
        return db_ro

    def create_repair_order_with_items(
        self,
        repair_order_with_items: rep_schema.RepairOrderWithItemsCreate,
        company_id: int,
        commit: bool = False,
    ) -> RepairOrder:
        self._get_partner_or_fail(
            repair_order_with_items.partner_id, company_id
        )
        order_number = repair_order_with_items.order_number
        if not order_number or order_number.startswith("REP-17"):
            order_number = self.generate_repair_number(company_id)
            
        # Create the repair order
        db_ro = RepairOrder(
            order_number=order_number,
            partner_id=repair_order_with_items.partner_id,
            technician_id=repair_order_with_items.technician_id,
            issue_date=repair_order_with_items.issue_date,
            expected_delivery_date=repair_order_with_items.expected_delivery_date,
            actual_delivery_date=repair_order_with_items.actual_delivery_date,
            problem_description=repair_order_with_items.problem_description,
            diagnosis=repair_order_with_items.diagnosis,
            service_notes=repair_order_with_items.service_notes,
            status=repair_order_with_items.status,
            warranty_applied=repair_order_with_items.warranty_applied,
            total_labor_cost=Decimal("0.00"),  # Will be calculated from items
            total_parts_cost=Decimal("0.00"),  # Will be calculated from items
            total_amount=repair_order_with_items.total_amount,
            cufe=repair_order_with_items.cufe,
            xml_ubl=repair_order_with_items.xml_ubl,
            estado_dian=repair_order_with_items.estado_dian,
            motivo_rechazo=repair_order_with_items.motivo_rechazo,
            company_id=company_id,
        )
        self.db.add(db_ro)
        self.db.flush()  # To get the ID without committing

        # Create the repair order items
        total_labor_cost = Decimal("0.00")
        total_parts_cost = Decimal("0.00")

        for item in repair_order_with_items.items:
            db_ri = RepairItem(
                repair_order_id=db_ro.id,
                description=item.description,
                serial_number=item.serial_number,
                model=item.model,
                brand=item.brand,
                issue_reported=item.issue_reported,
                quantity=item.quantity,
                unit_cost=item.unit_cost,
                item_type=item.item_type, actual_cost=item.actual_cost,
                discount=item.discount,
                tax_rate=item.tax_rate,
                tax_amount=item.tax_amount,
                line_total=item.line_total,
                product_id=item.product_id,
                warranty_status=item.warranty_status,
                warranty_days=item.warranty_days,
            )
            self.db.add(db_ri)

            # Calculate costs based on warranty status
            if item.warranty_status == "NO_WARRANTY" and item.item_type != "CUSTODY":
                if item.item_type == "LABOR" or (not item.product_id and item.item_type != "PART"):
                    total_labor_cost += item.line_total
                else:
                    total_parts_cost += item.line_total

        # Update totals
        db_ro.total_labor_cost = (
            total_labor_cost  # This would need more detailed tracking
        )
        db_ro.total_parts_cost = total_parts_cost
        db_ro.total_amount = total_parts_cost + total_labor_cost
        self.db.flush()

        if commit:
            self.db.commit()
        self.db.refresh(db_ro)
        return db_ro

    def get_repair_orders(
        self, company_id: int, skip: int = 0, limit: int = 100
    ) -> List[RepairOrder]:
        from sqlalchemy.orm import joinedload
        return (
            self.db.query(RepairOrder)
            .options(joinedload(RepairOrder.partner))
            .filter(RepairOrder.company_id == company_id)
            .order_by(RepairOrder.created_at.desc())  # Most recent orders first
            .offset(skip)
            .limit(limit)
            .all()
        )

    def get_repair_order_by_id(
        self, repair_order_id: int, company_id: int, *, bloquear: bool = False
    ) -> Optional[RepairOrder]:
        consulta = self.db.query(RepairOrder).filter(
            RepairOrder.id == repair_order_id,
            RepairOrder.company_id == company_id,
        )
        if bloquear:
            consulta = consulta.populate_existing().with_for_update()
        return consulta.first()

    def get_repair_order_with_items(
        self, repair_order_id: int, company_id: int
    ) -> Optional[RepairOrder]:
        from sqlalchemy.orm import joinedload

        ro = (
            self.db.query(RepairOrder)
            .options(
                joinedload(RepairOrder.partner),
                joinedload(RepairOrder.technician),
            )
            .filter(
                RepairOrder.id == repair_order_id,
                RepairOrder.company_id == company_id,
            )
            .first()
        )
        return ro

    def update_repair_order(
        self,
        repair_order_id: int,
        repair_order: rep_schema.RepairOrderUpdate,
        company_id: int,
        commit: bool = False,
    ) -> Optional[RepairOrder]:
        db_ro = self.get_repair_order_by_id(repair_order_id, company_id)
        if db_ro:
            update_data = repair_order.model_dump(exclude_unset=True)
            for key, value in update_data.items():
                if value is not None:
                    setattr(db_ro, key, value)
            self.db.flush()
            if commit:
                self.db.commit()
            self.db.refresh(db_ro)
        return db_ro

    def delete_repair_order(self, repair_order_id: int, company_id: int, commit: bool = False) -> bool:
        db_ro = self.get_repair_order_by_id(repair_order_id, company_id)
        if db_ro:
            self.db.delete(db_ro)
            if commit:
                self.db.commit()
            return True
        return False

    def cancel_repair_order(self,repair_order_id,company_id,commit=False,*,refund=True,recover=True):
        from app.services.accounting_integrity import lock_company
        from app.services.invoicing_service import InvoicingService
        lock_company(self.db,company_id)
        order=self.get_repair_order_by_id(repair_order_id,company_id,bloquear=True)
        if not order: raise ValueError("Orden inexistente")
        if order.invoice_id:
            InvoicingService(self.db).cancel_invoice(order.invoice_id,company_id,commit=False,refund=refund,recover=recover)
        elif recover and order.status!="CANCELLED":
            from app.services.document_ledger import move,post
            from app.services.accounting_integrity import money
            for item in order.items:
                if item.product_id and item.consumed_quantity:
                    cost=money(item.actual_cost*item.consumed_quantity)
                    move(self.db,company_id,item.product_id,item.consumed_quantity,"REPAIR_RETURN",item.id,item.actual_cost,True)
                    post(self.db,company_id,f"REPAIR-RETURN-{item.id}",[("1140",cost),("6135",-cost)])
        order.status="CANCELLED"
        self.db.flush()
        if commit: self.db.commit()
        return order

    def create_repair_item(
        self,
        repair_item: rep_schema.RepairItemCreate,
        repair_order_id: int,
        company_id: int,
        commit: bool = False,
    ) -> RepairItem:
        # Verify repair order exists
        db_ro = self.get_repair_order_by_id(repair_order_id, company_id)
        if not db_ro:
            raise ValueError("Repair order not found")

        # Create the item
        db_ri = RepairItem(
            repair_order_id=repair_order_id,
            description=repair_item.description,
            serial_number=repair_item.serial_number,
            model=repair_item.model,
            brand=repair_item.brand,
            issue_reported=repair_item.issue_reported,
            quantity=repair_item.quantity,
            unit_cost=repair_item.unit_cost,
                item_type=repair_item.item_type, actual_cost=repair_item.actual_cost,
            discount=repair_item.discount,
            tax_rate=repair_item.tax_rate,
            tax_amount=repair_item.tax_amount,
            line_total=repair_item.line_total,
            product_id=repair_item.product_id,
            warranty_status=repair_item.warranty_status,
            warranty_days=repair_item.warranty_days,
        )
        self.db.add(db_ri)
        self.db.flush()

        # Update totals
        if repair_item.warranty_status == "NO_WARRANTY":
            if repair_item.product_id:
                db_ro.total_parts_cost += repair_item.line_total
            else:
                db_ro.total_labor_cost += repair_item.line_total
            db_ro.total_amount += repair_item.line_total

        if commit:
            self.db.commit()
        self.db.refresh(db_ri)
        return db_ri

    def delete_repair_item(
        self, item_id: int, repair_order_id: int, company_id: int, commit: bool = False
    ) -> bool:
        from app.models.sql.repair import RepairItem

        from app.services.accounting_integrity import lock_company
        lock_company(self.db,company_id)
        db_ro=self.get_repair_order_by_id(repair_order_id,company_id,bloquear=True)
        if not db_ro:
            return False
        item = (
            self.db.query(RepairItem)
            .filter(
                RepairItem.id == item_id, RepairItem.repair_order_id == repair_order_id
            )
            .first()
        )
        if not item:
            return False

        if item.consumed_quantity or db_ro.invoice_id:
            raise ValueError("El concepto tiene movimientos contables")
        if db_ro:
            # Update totals
            if item.warranty_status == "NO_WARRANTY":
                if item.product_id:
                    db_ro.total_parts_cost -= item.line_total
                else:
                    db_ro.total_labor_cost -= item.line_total
                db_ro.total_amount -= item.line_total

        self.db.delete(item)
        if commit:
            self.db.commit()
        return True

    def apply_warranty(
        self, repair_order_id: int, company_id: int, commit: bool = False
    ) -> Optional[RepairOrder]:
        """
        Apply warranty to a repair order - marks it as warranty work
        and prevents charging the customer for parts/labor
        """
        db_ro = self.get_repair_order_by_id(repair_order_id, company_id)
        if db_ro:
            db_ro.warranty_applied = True
            # When warranty is applied, the customer doesn't pay
            # but we still track costs internally
            db_ro.total_amount = Decimal("0.00")
            self.db.flush()
            if commit:
                self.db.commit()
            self.db.refresh(db_ro)
        return db_ro

    def consume_part(self, repair_order_id, item_id, company_id):
        from app.services.accounting_integrity import lock_company, money
        from app.services.document_ledger import move,post
        lock_company(self.db,company_id)
        order=self.get_repair_order_by_id(repair_order_id,company_id,bloquear=True)
        if not order or order.invoice_id or order.status=="CANCELLED":
            raise ValueError("Orden no disponible para consumo")
        line=next((i for i in order.items if i.id==item_id and i.product_id and i.item_type!="CUSTODY"),None)
        if not line: raise ValueError("Repuesto inexistente")
        if line.consumed_quantity: return order
        quantity=Decimal(line.quantity)
        unit=move(self.db,company_id,line.product_id,-quantity,"REPAIR_PART",line.id)
        cost=money(unit*quantity)
        post(self.db,company_id,f"REPAIR-PART-{line.id}",[("6135",cost),("1140",-cost)])
        line.actual_cost=unit
        line.consumed_quantity=quantity
        self.db.flush()
        return order

    def create_invoice_from_repair(self,repair_order_id,company_id,payment_data=None,commit=False):
        from app.services.accounting_integrity import lock_company
        from app.services.document_ledger import now
        from app.services.fiscal_rules import calculate,policy
        from app.services.invoicing_service import InvoicingService
        lock_company(self.db,company_id)
        order=self.get_repair_order_by_id(repair_order_id,company_id,bloquear=True)
        if not order: return None
        service=InvoicingService(self.db)
        if order.invoice_id:
            return service.get_invoice_by_id(order.invoice_id,company_id)
        when=now()
        profile=policy(self.db,company_id,when)
        lines=[]; origins=[]
        for item in sorted(order.items,key=lambda line:line.id):
            if item.item_type=="CUSTODY" or (not item.item_type and not item.product_id and not item.unit_cost):
                continue
            free=order.warranty_applied or item.warranty_status=="IN_WARRANTY"
            unit,discount,rate=(Decimal(0),)*3 if free else (item.unit_cost,item.discount,item.tax_rate)
            base,vat,_=calculate(item.quantity,unit,discount,rate,profile)
            lines.append(dict(description=item.description,quantity=item.quantity,unit_price=unit,
                discount=discount,tax_rate=rate,tax_amount=vat,line_total=base+vat,product_id=item.product_id,serial_number=item.serial_number))
            origins.append(item)
        if not lines: raise ValueError("Registre conceptos de servicio o repuestos")
        if payment_data and payment_data.payment_method=="CREDIT":
            payment_data=None
        data=inv_schema.InvoiceWithItemsCreate(invoice_type="SALE",partner_id=order.partner_id,issue_date=when,
            status="ISSUED",total_amount=sum(line["line_total"] for line in lines),repair_id=order.id,items=lines,
            tax_concept="SERVICIOS",is_paid=bool(payment_data and payment_data.is_paid),
            payment_method=payment_data.payment_method if payment_data else "CREDIT",
            payment_account_id=payment_data.payment_account_id if payment_data else None,
            amount_paid=payment_data.amount_paid if payment_data and payment_data.amount_paid else None,
            wallet_amount_applied=payment_data.wallet_amount_applied if payment_data else Decimal(0),
            as_advance=bool(payment_data and payment_data.as_advance))
        return service.create_invoice_with_items(data,company_id,commit=commit,repair_lines=origins)

    def create_warranty(
        self, warranty: rep_schema.WarrantyCreate, company_id: int, commit: bool = False
    ) -> Warranty:
        if warranty.start_date >= warranty.end_date:
            raise ValueError("End date must be after start date")

        db_ro = (
            self.db.query(RepairOrder)
            .filter(
                RepairOrder.id == warranty.repair_order_id,
                RepairOrder.company_id == company_id,
            )
            .first()
        )
        if not db_ro:
            raise ValueError("Repair order not found")

        if warranty.repair_item_id:
            db_ri = (
                self.db.query(RepairItem)
                .filter(
                    RepairItem.id == warranty.repair_item_id,
                    RepairItem.repair_order_id == warranty.repair_order_id,
                )
                .first()
            )
            if not db_ri:
                raise ValueError("Repair item not found in this repair order")

        db_warranty = Warranty(
            repair_order_id=warranty.repair_order_id,
            repair_item_id=warranty.repair_item_id,
            company_id=company_id,
            warranty_type=warranty.warranty_type,
            start_date=warranty.start_date,
            end_date=warranty.end_date,
            description=warranty.description,
            terms_and_conditions=warranty.terms_and_conditions,
            status="ACTIVE",
        )
        self.db.add(db_warranty)
        self.db.flush()
        if commit:
            self.db.commit()
        self.db.refresh(db_warranty)
        return db_warranty

    def get_warranties(
        self,
        company_id: int,
        skip: int = 0,
        limit: int = 100,
        status_filter: Optional[str] = None,
    ) -> List[Warranty]:
        query = self.db.query(Warranty).filter(Warranty.company_id == company_id)
        if status_filter:
            query = query.filter(Warranty.status == status_filter)
        return query.offset(skip).limit(limit).all()

    def get_warranty_by_id(
        self, warranty_id: int, company_id: int
    ) -> Optional[Warranty]:
        return (
            self.db.query(Warranty)
            .filter(
                Warranty.id == warranty_id,
                Warranty.company_id == company_id,
            )
            .first()
        )

    def get_warranties_by_repair_order(
        self, repair_order_id: int, company_id: int
    ) -> List[Warranty]:
        return (
            self.db.query(Warranty)
            .filter(
                Warranty.repair_order_id == repair_order_id,
                Warranty.company_id == company_id,
            )
            .all()
        )

    def update_warranty_status(
        self, warranty_id: int, company_id: int, status: str, commit: bool = False
    ) -> Optional[Warranty]:
        allowed = ["ACTIVE", "EXPIRED", "VOID", "CLAIMED"]
        if status not in allowed:
            raise ValueError(f"Status must be one of {allowed}")

        db_warranty = self.get_warranty_by_id(warranty_id, company_id)
        if db_warranty:
            db_warranty.status = status
            self.db.flush()
            if commit:
                self.db.commit()
            self.db.refresh(db_warranty)
        return db_warranty

    def file_warranty_claim(
        self,
        warranty_id: int,
        company_id: int,
        claim: rep_schema.WarrantyClaim,
        commit: bool = False,
    ) -> Optional[Warranty]:
        db_warranty = self.get_warranty_by_id(warranty_id, company_id)
        if not db_warranty:
            raise ValueError("Warranty not found")

        if db_warranty.status != "ACTIVE":
            raise ValueError("Warranty must be active to file a claim")

        end_date = db_warranty.end_date
        if end_date.tzinfo is None:
            # SQLite conserva los timestamps sin zona horaria.
            end_date = end_date.replace(tzinfo=timezone.utc)
        if end_date < datetime.now(timezone.utc):
            db_warranty.status = "EXPIRED"
            if commit:
                self.db.commit()
            raise ValueError("Warranty has expired")

        db_warranty.status = "CLAIMED"
        db_warranty.claim_date = datetime.now(timezone.utc)
        db_warranty.claim_description = claim.claim_description
        db_warranty.claim_resolution = claim.claim_resolution
        self.db.flush()
        if commit:
            self.db.commit()
        self.db.refresh(db_warranty)
        return db_warranty

    def check_expired_warranties(self, company_id: int, commit: bool = False) -> List[Warranty]:
        now = datetime.now(timezone.utc)
        expired = (
            self.db.query(Warranty)
            .filter(
                Warranty.company_id == company_id,
                Warranty.status == "ACTIVE",
                Warranty.end_date < now,
            )
            .all()
        )
        for w in expired:
            w.status = "EXPIRED"
        if expired and commit:
            self.db.commit()
        return expired

    def delete_warranty(self, warranty_id: int, company_id: int, commit: bool = False) -> bool:
        db_warranty = self.get_warranty_by_id(warranty_id, company_id)
        if db_warranty:
            self.db.delete(db_warranty)
            if commit:
                self.db.commit()
            return True
        return False
