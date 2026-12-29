# database\__init__.py
from .base import Database
from .manufacturer_manager import ManufacturerManager
from .supplier_manager import SupplierManager
from .location_manager import LocationManager
from .waste_reason_manager import WasteReasonManager
from .product_manager import ProductManager
from .purchase_order_manager import PurchaseOrderManager
from .reception_log_manager import ReceptionLogManager
from .inventory_batch_manager import InventoryBatchManager
from .stock_movement_log_manager import StockMovementLogManager
from .statistics_manager import StatisticsManager
from .printer_manager import PrinterManager
from .product_family_manager import ProductFamilyManager
from .packaging_unit_manager import PackagingUnitManager
from .user_manager import UserManager
from .inventory_count_manager import InventoryCountManager
from .system_log_manager import SystemLogManager
from .company_settings_manager import CompanySettingsManager
from .system_logger import active_user_id

# Sales Modules
from .client_manager import ClientManager
from .sales_manager import SalesManager
from .cash_session_manager import CashSessionManager
from .pos_feature_manager import POSFeatureManager
from .serial_tracking_manager import SerialTrackingManager
from .bond_lifecycle_manager import BondLifecycleManager
from .sav_workflow_manager import SAVWorkflowManager
from .treasury_manager import TreasuryManager
from .decharge_manager import DechargeManager
from .transporter_manager import TransporterManager
from .commercial_document_manager import CommercialDocumentManager
class LabDataManager:

    def __init__(self, db_instance: Database):
        self.db = db_instance

        # 1. Master Data Managers
        self.manufacturers = ManufacturerManager(db_instance)
        self.suppliers = SupplierManager(db_instance)
        self.locations = LocationManager(db_instance)
        self.waste_reasons = WasteReasonManager(db_instance)
        self.families = ProductFamilyManager(db_instance)
        self.packaging_units = PackagingUnitManager(db_instance)

        # 2. Product Managers
        self.products = ProductManager(db_instance)

        # 3. Procurement Managers
        self.po = PurchaseOrderManager(db_instance)
        self.reception = ReceptionLogManager(db_instance)

        # 4. Inventory Managers (Logic core)
        self.batches = InventoryBatchManager(db_instance)
        self.movement = StockMovementLogManager(db_instance)

        # 5. Utilities & Reporting
        self.stats = StatisticsManager(db_instance)
        self.printer = PrinterManager(db_instance)

        self.users = UserManager(db_instance)


        self.inventory_counts = InventoryCountManager(db_instance)

        self.system_log = SystemLogManager(db_instance)
        self.company_settings = CompanySettingsManager(db_instance)

        # 6. Sales & Clients Managers
        self.clients = ClientManager(db_instance)
        self.sales = SalesManager(db_instance)
        # Extended POS services are layered on top of the existing sales
        # tables; they never replace the target application's managers.
        self.pos_features = POSFeatureManager(db_instance)
        self.cash_sessions = CashSessionManager(db_instance)
        self.serials = SerialTrackingManager(db_instance)
        self.bonds = BondLifecycleManager(db_instance)
        self.sav = SAVWorkflowManager(db_instance)
        self.treasury = TreasuryManager(db_instance)
        self.decharges = DechargeManager(db_instance)
        self.transporters = TransporterManager(db_instance)
        self.commercial_docs = CommercialDocumentManager(db_instance)
