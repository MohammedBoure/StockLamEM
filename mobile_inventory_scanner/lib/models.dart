// mobile_inventory_scanner/lib/models.dart

class DesktopDevice {
  const DesktopDevice({
    required this.name,
    required this.id,
    required this.baseUrl,
  });

  final String name;
  final String id;
  final String baseUrl;
}

class ScanEntry {
  const ScanEntry({
    required this.barcode,
    required this.message,
    required this.time,
  });

  final String barcode;
  final String message;
  final DateTime time;
}

class AuthUser {
  const AuthUser({
    required this.userId,
    required this.username,
    required this.fullName,
    required this.role,
  });

  factory AuthUser.fromJson(Map<String, dynamic> json) {
    return AuthUser(
      userId: (json['user_id'] as num?)?.toInt() ?? 0,
      username: json['username'] as String? ?? '',
      fullName: json['full_name'] as String? ?? json['username'] as String? ?? 'Utilisateur',
      role: json['role'] as String? ?? 'Technician',
    );
  }

  Map<String, dynamic> toJson() => {
        'user_id': userId,
        'username': username,
        'full_name': fullName,
        'role': role,
      };

  final int userId;
  final String username;
  final String fullName;
  final String role;
}

class SavedAccount {
  const SavedAccount({
    required this.id,
    required this.serverUrl,
    required this.serverName,
    required this.username,
    required this.password,
    required this.userId,
    required this.fullName,
    required this.role,
    required this.savedAt,
  });

  factory SavedAccount.fromJson(Map<String, dynamic> json) {
    return SavedAccount(
      id: json['id'] as String? ?? '',
      serverUrl: json['server_url'] as String? ?? '',
      serverName: json['server_name'] as String? ?? 'StockLam PC',
      username: json['username'] as String? ?? '',
      password: json['password'] as String? ?? '',
      userId: (json['user_id'] as num?)?.toInt() ?? 0,
      fullName: json['full_name'] as String? ?? '',
      role: json['role'] as String? ?? 'Technician',
      savedAt: DateTime.tryParse(json['saved_at'] as String? ?? '') ?? DateTime.now(),
    );
  }

  Map<String, dynamic> toJson() => {
        'id': id,
        'server_url': serverUrl,
        'server_name': serverName,
        'username': username,
        'password': password,
        'user_id': userId,
        'full_name': fullName,
        'role': role,
        'saved_at': savedAt.toIso8601String(),
      };

  final String id;
  final String serverUrl;
  final String serverName;
  final String username;
  final String password;
  final int userId;
  final String fullName;
  final String role;
  final DateTime savedAt;
}

class OrderSessionItem {
  const OrderSessionItem({
    required this.productId,
    required this.name,
    required this.ref,
    required this.quantity,
    required this.unitPriceTtc,
    required this.lineTotal,
  });

  factory OrderSessionItem.fromJson(Map<String, dynamic> json) {
    return OrderSessionItem(
      productId: (json['product_id'] as num?)?.toInt() ?? 0,
      name: json['name'] as String? ?? '',
      ref: json['ref'] as String? ?? '---',
      quantity: (json['quantity'] as num?)?.toInt() ?? 1,
      unitPriceTtc: (json['unit_price_ttc'] as num?)?.toDouble() ?? 0.0,
      lineTotal: (json['line_total'] as num?)?.toDouble() ?? 0.0,
    );
  }

  final int productId;
  final String name;
  final String ref;
  final int quantity;
  final double unitPriceTtc;
  final double lineTotal;
}

class OrderSession {
  const OrderSession({
    required this.sessionId,
    required this.label,
    this.clientId,
    this.clientName = '',
    this.clientPhone = '',
    this.clientAddress = '',
    this.deliveryAddress = '',
    required this.itemCount,
    required this.totalTtc,
    required this.isActive,
    required this.createdBy,
    this.selectedBondType = 'BON_C',
    this.deliveryDetails,
    required this.items,
  });

  factory OrderSession.fromJson(Map<String, dynamic> json) {
    final rawItems = json['items'] as List<dynamic>? ?? [];
    final rawDelivery = json['delivery_details'];
    return OrderSession(
      sessionId: json['session_id'] as String? ?? '',
      label: json['label'] as String? ?? '',
      clientId: (json['client_id'] as num?)?.toInt(),
      clientName: json['client_name'] as String? ?? '',
      clientPhone: json['client_phone'] as String? ?? '',
      clientAddress: json['client_address'] as String? ?? '',
      deliveryAddress: json['delivery_address'] as String? ?? '',
      itemCount: (json['item_count'] as num?)?.toInt() ?? 0,
      totalTtc: (json['total_ttc'] as num?)?.toDouble() ?? 0.0,
      isActive: json['is_active'] as bool? ?? false,
      createdBy: json['created_by'] as String? ?? '',
      selectedBondType: (json['selected_bond_type'] as String?) ?? 'BON_C',
      deliveryDetails: rawDelivery is Map<String, dynamic> ? rawDelivery : null,
      items: rawItems
          .map((e) => OrderSessionItem.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }

  bool get isWithDelivery =>
      deliveryDetails != null &&
      deliveryDetails!['delivery_mode'] == 'WITH_DELIVERY';

  String get deliverySummary {
    if (!isWithDelivery) return '';
    final payer = deliveryDetails!['delivery_cost_payer'] == 'MAGASIN'
        ? 'Magasin'
        : 'Client';
    final st = deliveryDetails!['delivery_schedule_type'];
    final sched = st == 'ON_CALL'
        ? 'Sur appel client'
        : (st == 'ON_STORE_CALL'
            ? 'Appel magasin'
            : (deliveryDetails!['delivery_requested_display'] as String? ?? ''));
    return [payer, if (sched.isNotEmpty) sched].join(' • ');
  }

  final String sessionId;
  final String label;
  final int? clientId;
  final String clientName;
  final String clientPhone;
  final String clientAddress;
  final String deliveryAddress;
  final int itemCount;
  final double totalTtc;
  final bool isActive;
  final String createdBy;
  final String selectedBondType;
  final Map<String, dynamic>? deliveryDetails;
  final List<OrderSessionItem> items;
}

class OrderClient {
  const OrderClient({
    required this.clientId,
    required this.fullName,
    required this.phone,
    this.address = '',
    this.city = '',
    required this.priceTier,
  });

  factory OrderClient.fromJson(Map<String, dynamic> json) {
    return OrderClient(
      clientId: (json['client_id'] as num?)?.toInt() ?? 1,
      fullName: json['full_name'] as String? ?? 'Client Divers',
      phone: json['phone'] as String? ?? '',
      address: json['address'] as String? ?? '',
      city: json['city'] as String? ?? '',
      priceTier: json['price_tier'] as String? ?? 'Prix_1',
    );
  }

  final int clientId;
  final String fullName;
  final String phone;
  final String address;
  final String city;
  final String priceTier;
}

class OrderCatalogProduct {
  const OrderCatalogProduct({
    required this.productId,
    required this.productName,
    required this.brandMark,
    required this.ref,
    required this.colorFinish,
    required this.availableQty,
    required this.price1,
    required this.price2,
    required this.price3,
    required this.barcode,
  });

  factory OrderCatalogProduct.fromJson(Map<String, dynamic> json) {
    return OrderCatalogProduct(
      productId: (json['product_id'] as num?)?.toInt() ?? 0,
      productName: json['product_name'] as String? ?? '',
      brandMark: json['brand_mark'] as String? ?? '',
      ref: json['ref'] as String? ?? '---',
      colorFinish: json['color_finish'] as String? ?? 'Standard',
      availableQty: (json['available_qty'] as num?)?.toInt() ?? 0,
      price1: (json['price_1'] as num?)?.toDouble() ?? 0.0,
      price2: (json['price_2'] as num?)?.toDouble() ?? 0.0,
      price3: (json['price_3'] as num?)?.toDouble() ?? 0.0,
      barcode: json['barcode'] as String? ?? '',
    );
  }

  final int productId;
  final String productName;
  final String brandMark;
  final String ref;
  final String colorFinish;
  final int availableQty;
  final double price1;
  final double price2;
  final double price3;
  final String barcode;
}

class DispatchTransporter {
  const DispatchTransporter({
    required this.transporterId,
    required this.fullName,
    this.phone = '',
    this.vehicleInfo = '',
    this.zoneArea = '',
  });

  factory DispatchTransporter.fromJson(Map<String, dynamic> json) {
    return DispatchTransporter(
      transporterId: (json['transporter_id'] as num?)?.toInt() ?? 0,
      fullName: json['full_name'] as String? ?? '',
      phone: json['phone'] as String? ?? '',
      vehicleInfo: json['vehicle_info'] as String? ?? '',
      zoneArea: json['zone_area'] as String? ?? '',
    );
  }

  final int transporterId;
  final String fullName;
  final String phone;
  final String vehicleInfo;
  final String zoneArea;
}

class DispatchBonLine {
  const DispatchBonLine({
    required this.productId,
    required this.productName,
    this.barcode = '',
    this.primaryRef = '',
    this.brandMark = '',
    this.colorFinish = '',
    required this.quantityOrdered,
    required this.quantityDispatched,
    required this.unitPriceTtc,
  });

  factory DispatchBonLine.fromJson(Map<String, dynamic> json) {
    return DispatchBonLine(
      productId: (json['product_id'] as num?)?.toInt() ?? 0,
      productName: json['product_name'] as String? ?? '',
      barcode: json['barcode'] as String? ?? '',
      primaryRef: json['primary_ref'] as String? ?? '',
      brandMark: json['brand_mark'] as String? ?? '',
      colorFinish: json['color_finish'] as String? ?? '',
      quantityOrdered: (json['quantity_ordered'] as num?)?.toInt() ?? 0,
      quantityDispatched: (json['quantity_dispatched'] as num?)?.toInt() ?? 0,
      unitPriceTtc: (json['unit_price_ttc'] as num?)?.toDouble() ?? 0.0,
    );
  }

  final int productId;
  final String productName;
  final String barcode;
  final String primaryRef;
  final String brandMark;
  final String colorFinish;
  final int quantityOrdered;
  final int quantityDispatched;
  final double unitPriceTtc;
}

class DispatchBon {
  const DispatchBon({
    required this.orderId,
    required this.orderNumber,
    required this.bondType,
    required this.clientName,
    this.clientPhone = '',
    this.deliveryLocation = '',
    this.deliveryMode = 'WITHOUT_DELIVERY',
    this.deliveryCostPayer = '',
    this.deliveryScheduleType = '',
    this.deliveryRequestedAt = '',
    this.deliveryPhone = '',
    this.deliveryNotes = '',
    this.orderDate = '',
    required this.totalTtc,
    required this.totalOrderedQty,
    required this.totalDispatchedQty,
    required this.exitStatus,
    this.exitBondId,
    this.exitBondNumber = '',
    this.exitDocType = '',
    this.gatePassCode = '',
    this.transporterId,
    this.transporterName = '',
    this.transporterPhone = '',
    this.lines = const [],
  });

  factory DispatchBon.fromJson(Map<String, dynamic> json) {
    final rawLines = json['lines'] as List<dynamic>? ?? const [];
    return DispatchBon(
      orderId: (json['order_id'] as num?)?.toInt() ?? 0,
      orderNumber: json['order_number'] as String? ?? '',
      bondType: json['bond_type'] as String? ?? 'BON_C',
      clientName: json['client_name'] as String? ?? 'Client Comptoir',
      clientPhone: json['client_phone'] as String? ?? '',
      deliveryLocation: json['delivery_location'] as String? ?? '',
      deliveryMode: json['delivery_mode'] as String? ?? 'WITHOUT_DELIVERY',
      deliveryCostPayer: json['delivery_cost_payer'] as String? ?? '',
      deliveryScheduleType: json['delivery_schedule_type'] as String? ?? '',
      deliveryRequestedAt: json['delivery_requested_at'] as String? ?? '',
      deliveryPhone: json['delivery_phone'] as String? ?? '',
      deliveryNotes: json['delivery_notes'] as String? ?? '',
      orderDate: json['order_date'] as String? ?? '',
      totalTtc: (json['total_ttc'] as num?)?.toDouble() ?? 0.0,
      totalOrderedQty: (json['total_ordered_qty'] as num?)?.toInt() ?? 0,
      totalDispatchedQty: (json['total_dispatched_qty'] as num?)?.toInt() ?? 0,
      exitStatus: json['exit_status'] as String? ?? 'PENDING_EXIT',
      exitBondId: (json['exit_bond_id'] as num?)?.toInt(),
      exitBondNumber: json['exit_bond_number'] as String? ?? '',
      exitDocType: json['exit_doc_type'] as String? ?? '',
      gatePassCode: json['gate_pass_code'] as String? ?? '',
      transporterId: (json['transporter_id'] as num?)?.toInt(),
      transporterName: json['transporter_name'] as String? ?? '',
      transporterPhone: json['transporter_phone'] as String? ?? '',
      lines: rawLines
          .map((e) => DispatchBonLine.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }

  bool get isCompleted => exitStatus == 'VALIDATED_EXIT';
  bool get isWithDelivery => deliveryMode.toUpperCase() == 'WITH_DELIVERY';

  String get deliveryDetailsSummary {
    if (!isWithDelivery) return '';
    final payer = deliveryCostPayer.toUpperCase() == 'MAGASIN' ? 'Magasin' : 'Client';
    final sched = switch (deliveryScheduleType.toUpperCase()) {
      'ON_CALL' => 'Sur appel client',
      'ON_STORE_CALL' => 'Appel magasin',
      _ => deliveryRequestedAt.length > 16
          ? deliveryRequestedAt.substring(0, 16)
          : deliveryRequestedAt,
    };
    final parts = <String>[
      'Livraison ($payer)',
      if (sched.isNotEmpty) sched,
      if (deliveryLocation.isNotEmpty) deliveryLocation,
      if (deliveryPhone.isNotEmpty && deliveryPhone != clientPhone) deliveryPhone,
    ];
    return parts.join(' • ');
  }

  final int orderId;
  final String orderNumber;
  final String bondType;
  final String clientName;
  final String clientPhone;
  final String deliveryLocation;
  final String deliveryMode;
  final String deliveryCostPayer;
  final String deliveryScheduleType;
  final String deliveryRequestedAt;
  final String deliveryPhone;
  final String deliveryNotes;
  final String orderDate;
  final double totalTtc;
  final int totalOrderedQty;
  final int totalDispatchedQty;
  final String exitStatus;
  final int? exitBondId;
  final String exitBondNumber;
  final String exitDocType;
  final String gatePassCode;
  final int? transporterId;
  final String transporterName;
  final String transporterPhone;
  final List<DispatchBonLine> lines;
}

class DispatchQueueData {
  const DispatchQueueData({
    required this.orders,
    required this.transporters,
  });

  final List<DispatchBon> orders;
  final List<DispatchTransporter> transporters;
}

